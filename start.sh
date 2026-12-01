#!/usr/bin/env bash
# Start on DGX Spark. The Windows launcher supplies the encrypted Blender connection.
set -Eeuo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"

usage() {
    cat <<'HELP'
Usage: ./start.sh [--build] [-d] [--external-vllm]
       ./start.sh --prepare | --status | --check-tools | --check-vision | --stop

Default: build/start in the background, then wait for inference readiness.
--prepare        Create local config and the private bridge token; start nothing.
--external-vllm  Reuse an existing server on Spark's port 8000; do not manage it.
--status         Show service state and app connections.
--check-tools    Make a real, read-only model tool-call compatibility request.
--check-vision   Send an actual Blender render to the model; build scene first.
--stop          Stop this project's containers; retain cache and Blender files.
HELP
}

mode=start
external=0
for arg in "$@"; do
    case "$arg" in
        --prepare|--status|--check-tools|--check-vision|--stop) mode=${arg#--} ;;
        --external-vllm) external=1 ;;
        --build|-d) ;; # Accepted for compatibility; both are the default.
        --help|-h) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done
command -v python3 >/dev/null || { echo "Python 3 is required on Spark." >&2; exit 1; }

if [[ "$mode" == prepare || "$mode" == start ]]; then
    python3 - <<'PY'
from pathlib import Path
import os
import secrets
config = Path.home() / '.config' / 'spark-blender-demo'
config.mkdir(mode=0o700, parents=True, exist_ok=True)
config.chmod(0o700)
token = config / 'bridge-token'
if not token.exists():
    fd = os.open(token, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        stream.write(secrets.token_urlsafe(32) + '\n')
token.chmod(0o600)
if len(token.read_text().strip()) < 32:
    raise SystemExit('Bridge token is invalid. Restore the private token file before starting.')
if not Path('.env').exists():
    example = Path('.env.example').read_text()
    example = example.replace('/home/curtburk/.cache/huggingface', str(Path.home() / '.cache/huggingface'))
    Path('.env').write_text(example)
    print('Created .env using your home-directory Hugging Face cache.')
print('Private bridge credentials are ready. No credentials were printed.')
PY
    if [[ "$mode" == prepare ]]; then
        echo "Next: ./start.sh, then run windows/start-blender.ps1 on your laptop."
        exit 0
    fi
fi

command -v curl >/dev/null || { echo "curl is required on Spark." >&2; exit 1; }
if [[ "$mode" == check-tools || "$mode" == check-vision ]]; then
    kind=${mode#check-}
    curl --fail-with-body --max-time 210 -sS -X POST -H 'X-Demo-Request: 1' "http://127.0.0.1:8081/api/check/$kind"
    echo
    exit 0
fi
command -v docker >/dev/null || { echo "Docker is required on Spark." >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is unavailable. Start the daemon and check your user's Docker permission." >&2; exit 1; }
docker compose version >/dev/null || { echo "Docker Compose v2 with GPU support is required." >&2; exit 1; }
if [[ "$mode" == stop ]]; then
    docker compose --profile inference down
    exit 0
fi
if [[ "$mode" == status ]]; then
    docker compose --profile inference ps
    curl --fail --max-time 8 -sS http://127.0.0.1:8081/api/status | python3 -m json.tool
    exit 0
fi
[[ "$(uname -s)" == Linux ]] || { echo "Run this script on your Linux DGX Spark." >&2; exit 1; }
docker compose --profile inference config --quiet

# Do not remove an unrelated inference container or consume its GPU memory.
if curl --fail --max-time 2 -s http://127.0.0.1:8000/health >/dev/null; then
    managed=$(docker compose --profile inference ps -q vllm)
    if [[ -z "$managed" && "$external" == 0 ]]; then
        echo "An existing server owns port 8000. It has been left running."
        echo "Use ./start.sh --external-vllm to reuse it (requires tool-calling flags)."
        exit 1
    fi
fi
if [[ "$external" == 0 ]]; then
    command -v nvidia-smi >/dev/null || { echo "NVIDIA driver tools are unavailable." >&2; exit 1; }
    nvidia-smi -L
    docker compose --profile inference up --build -d
else
    docker compose up --build -d studio
fi

SPARK_IP=${HOST_IP:-}
if [[ -z "$SPARK_IP" ]] && command -v ip >/dev/null; then
    SPARK_IP=$(ip route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") print $(i+1)}' || true)
fi
SPARK_IP=${SPARK_IP:-$(hostname -I | awk '{print $1}')}
cat <<INFO

============================================================
  Spark Blender Studio | Nemotron + native Windows Blender
============================================================
  Spark: ${SPARK_IP:-<spark-ip>}

  On your Windows laptop, open PowerShell in this demo folder:
  .\windows\start-blender.ps1 -SparkHost ${SPARK_IP:-<spark-ip>} -SparkUser $(id -un)

  Then open on the laptop: http://localhost:8081
  Keep the Windows launcher terminal open during the demo.
  Services bind to loopback; SSH carries both connections.
============================================================

Waiting for inference. First launch may download model weights
and compile kernels. Progress: docker compose logs -f vllm
INFO

deadline=$((SECONDS + 1800))
while ! curl --fail --max-time 3 -s http://127.0.0.1:8000/health >/dev/null; do
    if (( SECONDS >= deadline )); then
        echo "Inference did not become ready within 30 minutes. Services remain running."
        echo "Inspect: docker compose logs --tail=100 vllm"
        exit 1
    fi
    if [[ "$external" == 0 ]]; then
        state=$(docker inspect --format '{{.State.Status}}' "$(docker compose --profile inference ps -aq vllm)" 2>/dev/null || true)
        if [[ "$state" == exited || "$state" == dead ]]; then
            echo "vLLM exited. Check the image's support for this recipe and available GPU memory."
            docker compose logs --tail=60 vllm
            exit 1
        fi
    fi
    echo "  Model still loading. $(date +%H:%M:%S)"
    sleep 10
done
echo "Inference is responding. Checking the app and real model tool calling..."
app_deadline=$((SECONDS + 30))
while ! curl --fail --max-time 2 -s http://127.0.0.1:8081/api/health >/dev/null; do
    if (( SECONDS >= app_deadline )); then
        echo "The app is not responding. Inspect: docker compose logs --tail=100 studio"
        exit 1
    fi
    sleep 2
done
if ! curl --fail-with-body --max-time 120 -sS -X POST -H 'X-Demo-Request: 1' http://127.0.0.1:8081/api/check/tools; then
    echo
    echo "Tool-calling check failed. Services remain running. Inspect studio and vLLM logs."
    exit 1
fi
echo
echo "Spark is ready: the real model returned a structured, read-only tool call."
echo "The UI will show Blender connected after the Windows launcher is running."
