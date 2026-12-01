## Spark Blender Studio

A proof of concept pairing Nemotron inference on DGX Spark with native Blender (v5.3.0) rendering on a Windows laptop. Launch the Spark services with ./start.sh, run one Windows launcher, then use the browser to direct a synthetic desk-lamp scene.

This is a personal demo, not an official NVIDIA or Blender product. It is not production-ready. 

## What you can demonstrate
- Change the lamp housing or individual parts' colors, metallic finish and roughness.
- Apply studio, warm or dramatic lighting.
- Frame isometric, front, side and detail camera views.
- Render real PNG previews and save a .blend file on the laptop.
- See MCP actions and measured Blender render times in the browser.
  The scene is synthetic and generated in code. Tools are deliberately restricted to this scene. This version does not generate arbitrary geometry, edit a customer's existing .blend files, run arbitrary Python, or call asset-generation/cloud services.
## Architecture
| Location | Process | Connection |
|---|---|---|
| DGX Spark | vLLM container | Loopback `127.0.0.1:8000` |
| DGX Spark | Web UI, agent, and official-SDK MCP server in one app container | Loopback `127.0.0.1:8081`; MCP uses stdio |
| Windows Laptop | Native Blender with the bundled, standard-library-only bridge | Loopback `127.0.0.1:9876` |
| Windows Laptop | OpenSSH client | Forwards local UI port 8081 to Spark; reverse-forwards Spark port 9876 to Blender |
| Windows Laptop | Browser | [http://localhost:8081](http://localhost:8081) |

## Prerequisites
### Spark
- Linux on Arm, NVIDIA driver and a working NVIDIA Container Toolkit.
- Docker Engine with Compose v2 supporting gpus: all (Compose 2.30+).
- Python 3, curl, and an SSH server reachable from the laptop; SSH TCP forwarding must be allowed.
- Sufficient free storage for the chosen container and model. First model download and kernel compilation can take substantial time; no fixed first-start time is promised.
- Your supplied vLLM image must support this Nemotron model, the recipe flags and qwen3_coder tool parsing. Its availability and GPU operation were not verified in the build environment.
### Windows laptop
- Windows 11, PowerShell 5.1 or newer, and OpenSSH Client (ssh in PowerShell). The laptop does not need an SSH server.
- Blender, version 5.3 or newer, with a current NVIDIA driver supporting that Blender version and your RTX GPU. Use an official Blender build with Cycles and denoising.
- This same extracted demo folder. The launcher uses only windows/start-blender.ps1 and windows/blender_bridge.py.
  
## First launch
### 1. Spark
Extract the download on Spark, open the spark-blender-studio folder, then:
chmod +x start.sh
./start.sh
The script creates .env with your home-directory Hugging Face cache, generates a private bridge token, builds the app, starts vLLM, waits for inference readiness and checks a real, read-only model tool call. It prints the Windows launcher command while the model is loading. Run it as your normal Docker-enabled user, not with sudo, so it uses the correct cache and private token.

The supplied inference command is preserved, with explicit container binding plus:
--enable-auto-tool-choice
--tool-call-parser qwen3_coder
The model, container tag, memory utilization and context limit are configurable in .env. The default cache path is detected from your Spark home directory. If your working cache is under a different account or directory, set HF_CACHE explicitly (for example, /home/<your-spark-user-name>/.cache/huggingface). No model weights are bundled.

Already running your recipe on port 8000? Use ./start.sh --external-vllm. The script leaves it running and starts only the app. That existing server must have the two tool-calling flags above. The app's configured MODEL must match /v1/models. The script never removes an unrelated container or tries to load another model over its memory.
### 2. Windows laptop
Extract the same download, open PowerShell in its spark-blender-studio folder, and run the command printed on Spark. Replace <your-spark-IP> and <your-spark-user-name> with your own values before running any command below:
.\windows\start-blender.ps1 -SparkHost <your-spark-IP> -SparkUser <your-spark-user-name>
Run the following in the same PowerShell window before launching. These were the additional Windows setup commands used during troubleshooting:
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
Unblock-File -LiteralPath ".\windows\start-blender.ps1"
.\windows\start-blender.ps1 -SparkHost <your-spark-IP> -SparkUser <your-spark-user-name>
The execution-policy setting applies only to this PowerShell process and disappears when the window closes. If your organization enforces a policy that blocks this, use its approved execution process.

The launcher finds Blender in C:\Program Files\Blender Foundation, retrieves the bridge token over SSH without printing it, opens a new factory-startup Blender instance, and establishes both encrypted tunnels. Verify the SSH fingerprint on first connection. SSH may request your password twice; an existing SSH key/agent avoids repeated prompts.

Custom install or SSH key:
.\windows\start-blender.ps1 -SparkHost <your-spark-IP> -SparkUser <your-spark-user-name> `
  -BlenderPath "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" `
  -IdentityFile "$env:USERPROFILE\.ssh\id_ed25519"
Keep the launcher terminal and the new Blender instance open. Your existing Blender work session is not reused or closed. No inbound Windows firewall rule or publicly exposed Blender port is needed.
I’d make the workaround a clearly separated alternative, put the SSH command in a code block, and use a table to compare the two browser addresses:

## Windows port conflict workaround

The Studio service on Spark uses port `8081` (previously `8080`). If VS Code is already forwarding local port `8081`, stop that forwarding in its **Ports** panel before starting the demo launcher.

### Option 1: Use the standard port

Keep the launcher’s SSH tunnel running and open [http://localhost:8081](http://localhost:8081) in your Windows browser.

### Option 2: Use port 18081 on Windows

After the launcher has opened Blender and loaded its bridge:

1. Keep Blender open.
2. Press **Ctrl+C** in the launcher’s PowerShell window to stop its SSH tunnel.
3. Start the alternate tunnel in PowerShell. Replace the placeholders with your Spark username and IP address:

```powershell
ssh -N -T `
  -o ExitOnForwardFailure=yes `
  -o ServerAliveInterval=15 `
  -L 127.0.0.1:18081:127.0.0.1:8081 `
  -R 127.0.0.1:9876:127.0.0.1:9876 `
  YOUR_SPARK_USERNAME@YOUR_SPARK_IP
```

Keep this terminal open. A silent terminal with a blinking cursor is expected: `-N -T` forwards the ports without opening a remote shell. This command starts the tunnels only; it does not launch Blender or load its bridge. Don’t run it while another tunnel is using reverse port `9876`.

Then open [http://localhost:18081](http://localhost:18081).

| Endpoint | Standard setup | Port 18081 workaround |
|---|---|---|
| Windows browser | `http://localhost:8081` | `http://localhost:18081` |
| Studio on Spark | `127.0.0.1:8081` | `127.0.0.1:8081` |
| Blender bridge on Windows | `127.0.0.1:9876` | `127.0.0.1:9876` |

### 3. Browser and one-time compatibility checks
Open http://localhost:8081 on the laptop, or http://localhost:18081 with the manual tunnel. Both connection indicators should be green. Click Build scene, then on Spark run:
./start.sh --check-tools
Startup also runs this check automatically. It makes a real model request and checks for a parsed scene_info call; it does not edit the scene. Then try:
Make the housing brushed aluminum, keep studio lighting, and render an isometric view.

Check that the activity feed shows actual tool calls and a render appears. The device label should name OPTIX / your RTX GPU or CUDA. If it reports CPU, the tool path works but the intended GPU demonstration has not passed. This is a required pre-presentation check, not a performance guarantee.
## Optional visual feedback
By default, Blender images appear in the UI, while Nemotron receives text tool results. This keeps the baseline independent of multimodal chat-template compatibility. To test sending actual renders to Nemotron:
./start.sh --check-vision
This renders a small image and checks whether your exact vLLM configuration accepts the image and returns a structured tool call. It verifies request compatibility, not visual reasoning accuracy. If it passes, set VISION_ENABLED=1 in .env and run ./start.sh again. Images will then be returned to the model after renders.

If it fails, keep vision disabled; text tools and UI previews remain usable. Your supplied --chat-template-content-format string is preserved, so multimodal handling is explicitly checked rather than assumed. Do not silently change a working serving recipe just to enable this optional path.
## Demo runbook
1. Start Spark, connect the Windows launcher, and check both indicators.
2. Click Build scene, then Render preview to warm up Blender and confirm the render device.
3. Run Check AI tools or ./start.sh --check-tools.
4. Ask for brushed aluminum with studio lighting and an isometric view.
5. Ask for a matte terracotta shade with warm lighting and a front view.
6. Ask for a dramatic close-up. Use Save .blend for a leave-behind.
   Guided demo · AI bypassed applies fixed aluminum/lighting/camera steps through the real MCP and Blender stack. It works without vLLM, is explicitly labeled, and never fabricates an AI response. Use it to rehearse the graphics path or identify which side of the system needs attention.
The UI displays completed renders, not a live viewport stream. The native Blender window shows the editable scene. Preview images are labeled stale when edits occur until a new render replaces them. Reset asks for confirmation and rebuilds only the synthetic scene. .blend saves are timestamped copies under %USERPROFILE%\Documents\SparkBlenderDemo; preview.png in that folder is overwritten by the next preview. Conversation context is in memory and disappears on app restart.

## Restart after closing Blender
Closing Blender stops its command bridge. Opening Blender normally does not reload the bridge. Spark services can keep running. If you stopped them, start them again on Spark:
./start.sh

If you are reusing an existing vLLM server, use:
./start.sh --external-vllm

1. Stop any existing SSH tunnel by pressing Ctrl+C in its PowerShell window. Close any remaining demo Blender instance before starting another.
2. Open PowerShell in the spark-blender-studio folder. Set your Spark IP and username, then launch Blender with the bridge:
    $SparkHost = "YOUR_SPARK_IP"
    $SparkUser = "YOUR_SPARK_USERNAME"
   
    Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
    Unblock-File -LiteralPath ".\windows\start-blender.ps1"
   
    .\windows\start-blender.ps1 `
      -SparkHost $SparkHost `
      -SparkUser $SparkUser `
      -BlenderPath "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe"
The execution-policy change lasts only for this PowerShell process. If an organization-enforced policy blocks it, use your approved process. Adjust -BlenderPath if Blender is installed elsewhere.
3. When Blender opens with its bridge loaded, keep Blender open. With the standard launcher tunnel, leave its PowerShell window running and open http://localhost:8081.
   For the 18081 workaround, press Ctrl+C in the launcher’s PowerShell window, then run this command in the same window:
    ssh -N -T `
      -o ExitOnForwardFailure=yes `
      -o ServerAliveInterval=15 `
      -L 127.0.0.1:18081:127.0.0.1:8081 `
      -R 127.0.0.1:9876:127.0.0.1:9876 `
      "${SparkUser}@${SparkHost}"
   
   Keep the terminal open. A silent blinking cursor is expected. The command uses the variables set in step 2. Do not run another SSH tunnel using reverse port 9876 at the same time.
4. With the workaround, open http://localhost:18081. Check that Blender is connected, then click Build scene and Render preview.
The launcher opens a factory-startup Blender session; it does not restore a saved .blend file. Save your work before closing Blender if you want to preserve it.
I’d split it into **Quick commands**, **Shutdown**, and **Troubleshooting**. Put related commands together in one code block, and use a table for symptoms and first checks.

## Controls and recovery

### Quick commands

| What you want to do | Command |
|---|---|
| Check container and connection status | `./start.sh --status` |
| Check model tool calling | `./start.sh --check-tools` |
| Check image input support | `./start.sh --check-vision` |
| Prepare local config without starting services | `./start.sh --prepare` |
| Stop this project’s containers | `./start.sh --stop` |

To inspect service logs:

```bash
docker compose logs --tail=100 studio
docker compose logs --tail=100 vllm
```

`--build` and `-d` are accepted, but both behaviors are already the default. Interrupting the startup wait leaves containers running. Repeated starts reuse Compose-managed containers and the model cache. If you use external vLLM, `--stop` leaves that container alone.

### End or reconnect the demo

To end the demo, press **Ctrl+C** in the Windows SSH launcher, save and close the demo Blender instance, then stop the Spark containers with `./start.sh --stop`.

If a tunnel fails, close the old demo Blender instance before restarting the Windows launcher.

### Troubleshooting

| Symptom | First check |
|---|---|
| Port 8000 is already occupied | Reuse the running server with `./start.sh --external-vllm`, or stop it before loading this model. |
| vLLM exits immediately | Check its logs for unsupported flags, image, or model errors. The supplied image has not been verified in the build environment. |
| vLLM runs out of memory | Check for another GPU container. If needed, reduce `MAX_MODEL_LEN` in `.env` and restart; revalidate the changed configuration. |
| UI is unreachable | Make sure Spark services are running, the Windows SSH launcher is open, and you’re using `http://localhost:8081`. |
| Blender is disconnected | Check the launcher, Blender’s system console, and whether SSH allows TCP forwarding. Keep port 9876 off the LAN. |
| A local or tunnel port is occupied | Close the previous launcher and demo Blender instance. On Spark, use `ss -ltnp` to identify the listener. |
| AI replies in prose without changing the scene | Run `./start.sh --check-tools`; confirm the parser flags and served model name. |
| GPU label says CPU | Check the NVIDIA driver and Blender’s **Preferences → System → Cycles Render Devices**. The bridge tries OptiX, then CUDA, and reports CPU fallback. Restart the launcher after fixing the driver. |
| An action fails or the connection drops during rendering | Check Blender before retrying. An edit or render may have completed; actions are not retried automatically. |
| The model reaches its output limit | Ask for one change at a time. Reasoning is disabled per request to keep demo actions short. |

## Reliability, security and limits
- One action at a time; up to eight model rounds and twelve tools per user request. Each model response is capped at 2,048 output tokens, with reasoning disabled and temperature 0.1. These are demo choices, not a measured quality optimum.
- Model timeout: 90 seconds per call; Blender bridge timeout: 100 seconds; overall request timeout: five minutes. Rendering blocks Blender while active. After a timeout, the render may still finish; check its state before repeating an edit.
- MCP validates tool schemas; Blender independently restricts operation names, scene parts, finish values, render size (128–1,536 pixels square), and samples (1–128). No shell/Python execution tool is exposed.
- The bridge token is generated on Spark with owner-only file permissions and sent to Blender over SSH. Do not copy it into the repo or screen-share it. .env is gitignored; .env.example contains no secrets.
- UI and vLLM are bound to loopback, and Blender listens only on loopback. SSH supplies authentication and encryption. This is for a trusted, single-user local demo, not a public or multi-tenant service; other local OS users are outside its isolation boundary.
- Tool/model output is rendered as text. Cross-origin browser mutations and unexpected Host headers are rejected. Scene/model content can still contain prompt injection; the agent prompt treats it as untrusted, and allowlisted tools reduce impact. This is not a complete prompt-injection defense.
- No cloud model/asset APIs are used. Initial dependency/model downloads require network access; --trust-remote-code allows code from the selected model repository, as in your supplied recipe. Review that source in accordance with your environment's policy.
- Direct and transitive Python dependencies are pinned in requirements.lock; direct dependencies are listed in requirements.txt. The vLLM tag is exactly your supplied tag, not an immutable digest. Capture a known-good digest after target validation if you need bit-for-bit repeatability.
I’d split the tests into two short paths, put each command sequence in its own code block, and keep the test coverage notes underneath.

## Tests

Run the integration tests with **Python 3.12** and Blender installed:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
python tests/integration.py
```

These tests launch Blender, the backend, and MCP subprocesses. The OpenAI-compatible model endpoint is the only deterministic fixture. Coverage includes scene state, PNG and `.blend` output, model arguments and errors, concurrency, loop limits, security boundaries, and optional image forwarding.

### Optional browser test

This requires **Playwright 1.62.0** and its Chromium browser:

```bash
pip install playwright==1.62.0
playwright install chromium
python tests/browser.py
```

Test renders run on CPU with denoising disabled because the available Linux Blender build lacks OpenImageDenoise. Windows uses the official Blender build with its normal denoising and OptiX/CUDA detection. See the review report for completed checks and requirements that still need target-machine validation.
## Before production use
- Add application-level identity, authorization and audit logs before any remote/shared hosting.
- Add per-user sessions, output ownership and stronger isolation of graphics operations.
- Validate model/image/driver/Blender combinations, pin known-good image digests, and measure model task success.
- Add cancellation and durable job state for long renders and network interruptions.
- Expand automated coverage and deployment controls for the chosen deployment environment.
## References
- NVIDIA model card and tool-calling examples
- Official MCP Python SDK
- Blender Python API
- Blender Cycles GPU rendering
- OpenSSH for Windows
- Docker host networking
