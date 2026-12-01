"""Real HTTP + MCP subprocess + real Blender, with a deterministic model API fixture.

This verifies orchestration and actual Blender output; it does not measure LLM
quality or validate a GPU serving recipe. No cloud APIs or model weights are used.
"""

import base64
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

import httpx

ROOT = Path(__file__).resolve().parents[1]
MODEL = "integration-model-fixture"
REQUESTS = []
HTTP = httpx.Client(trust_env=False)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class ModelFixture(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.reply(200, {"data": [{"id": MODEL}]})

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        REQUESTS.append(payload)
        messages = payload["messages"]
        users = [m["content"] for m in messages if m["role"] == "user" and isinstance(m["content"], str)]
        prompt = users[-1] if users else "vision-check"
        if "HTTP_FAIL" in prompt:
            return self.reply(400, {"error": "fixture upstream failure"})
        if "SLOW" in prompt:
            time.sleep(1)
        tool_messages = [m for m in messages if m["role"] == "tool"]
        step = len(tool_messages)
        sequence = [
            ("scene_info", {}),
            ("set_material", {"part": "Housing", "color": "#C5CBD3", "metallic": 1, "roughness": 0.3}),
            ("set_camera", {"view": "front"}),
            ("render_preview", {"size": 128, "samples": 1}),
        ]
        if payload.get("tool_choice") == "required" or "LOOP" in prompt:
            sequence = [("scene_info", {})] * 20
        elif "BAD_TOOL" in prompt:
            sequence = [("execute_python", {"code": "not allowed"})]
        elif "BAD_ARGUMENT" in prompt:
            sequence = [("set_material", {"part": "Housing", "color": "not-a-color"})]
        elif "TOOL_FAILURE" in prompt:
            sequence = [("set_camera", {"view": "side"})]
        if step < len(sequence):
            name, args = sequence[step]
            arguments = "{invalid" if "BAD_JSON" in prompt else json.dumps(args)
            message = {"role": "assistant", "content": None, "tool_calls": [{
                "id": "fixture-" + str(step), "type": "function", "function": {"name": name, "arguments": arguments},
            }]}
            finish = "tool_calls"
        else:
            message = {"role": "assistant", "content": "Applied the aluminum finish and rendered the front view. Fixture response, not a real AI model."}
            finish = "stop"
        if "TOO_MANY" in prompt:
            message["tool_calls"] = message["tool_calls"] * 13
        if "OUTPUT_LIMIT" in prompt:
            finish = "length"
        self.reply(200, {"choices": [{"message": message, "finish_reason": finish}]})


def wait_url(url, process=None):
    deadline = time.monotonic() + 35
    while time.monotonic() < deadline:
        if process and process.poll() is not None:
            raise RuntimeError("Process exited; inspect test-output logs.")
        try:
            if HTTP.get(url, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.15)
    raise RuntimeError("Timed out waiting for " + url)


class Integration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not shutil.which("blender"):
            raise unittest.SkipTest("Blender executable is required for real graphics integration tests.")
        cls.temp = tempfile.TemporaryDirectory(prefix="spark-blender-test-")
        cls.tmp = Path(cls.temp.name)
        cls.token = secrets.token_urlsafe(32)
        cls.token_file = cls.tmp / "bridge-token"
        cls.token_file.write_text(cls.token)
        cls.output = ROOT / "test-output"
        cls.output.mkdir(exist_ok=True)
        cls.logs = []
        cls.blender_port, cls.app_port, cls.model_port = free_port(), free_port(), free_port()
        cls.bridge_url = f"http://127.0.0.1:{cls.blender_port}"
        cls.url = f"http://127.0.0.1:{cls.app_port}"
        cls.env = {**os.environ, "MODEL": MODEL, "VLLM_BASE_URL": f"http://127.0.0.1:{cls.model_port}/v1",
                   "BLENDER_URL": cls.bridge_url, "BLENDER_BRIDGE_PORT": str(cls.blender_port),
                   "BLENDER_BRIDGE_TOKEN": cls.token, "BLENDER_TOKEN_FILE": str(cls.token_file),
                   "BLENDER_OUTPUT_DIR": str(cls.tmp / "renders"), "BLENDER_FORCE_CPU": "1",
                   "BLENDER_DENOISE": "0", "VISION_ENABLED": "0"}
        cls.fixture = ThreadingHTTPServer(("127.0.0.1", cls.model_port), ModelFixture)
        cls.fixture_thread = threading.Thread(target=cls.fixture.serve_forever, daemon=True)
        cls.fixture_thread.start()
        cls.blender = cls.spawn(["blender", "-b", "--factory-startup", "-t", "2", "--python", "windows/blender_bridge.py"], "blender.log")
        wait_url(cls.bridge_url + "/health", cls.blender)
        cls.backend = cls.spawn([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(cls.app_port)], "backend.log")
        wait_url(cls.url + "/api/health", cls.backend)

    @classmethod
    def spawn(cls, args, log):
        stream = (cls.output / log).open("w")
        cls.logs.append(stream)
        return subprocess.Popen(args, env=cls.env, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)

    @classmethod
    def tearDownClass(cls):
        for process in (cls.backend, cls.blender):
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        cls.fixture.shutdown()
        cls.fixture.server_close()
        for log in cls.logs:
            log.close()
        cls.temp.cleanup()

    def post(self, path, body=None):
        return HTTP.post(self.url + path, json=body or {}, headers={"X-Demo-Request": "1"}, timeout=120)

    def events(self, path, body=None):
        response = self.post(path, body)
        self.assertEqual(response.status_code, 200, response.text[:1000])
        return [json.loads(line) for line in response.text.splitlines() if line]

    def bridge(self, operation, arguments=None):
        return HTTP.post(self.bridge_url + "/command", headers={"Authorization": "Bearer " + self.token},
                          json={"operation": operation, "arguments": arguments or {}}, timeout=120).json()

    def test_01_local_security_and_initial_status(self):
        self.assertEqual(HTTP.get(self.url + "/").status_code, 200)
        self.assertEqual(HTTP.post(self.url + "/api/chat", json={"message": "hi"}).status_code, 403)
        self.assertEqual(HTTP.post(self.url + "/api/chat", json={"message": "hi"}, headers={"X-Demo-Request": "1", "Origin": "https://example.com"}).status_code, 403)
        self.assertEqual(HTTP.get(self.url + "/", headers={"Host": "attacker.example"}).status_code, 400)
        self.assertEqual(HTTP.post(self.bridge_url + "/command", json={"operation": "scene_info"}).status_code, 401)
        self.assertFalse(self.bridge("execute_python")["ok"])
        state = HTTP.get(self.url + "/api/status").json()
        self.assertTrue(state["inference"]["ok"])
        self.assertFalse(state["blender"]["scene"]["built"])
        events = self.events("/api/action/guided")
        self.assertIn("Build scene", next(e["text"] for e in events if e["type"] == "error"))
        events = self.events("/api/chat", {"message": "TOOL_FAILURE"})
        self.assertIn("Build scene", events[-1]["text"])

    def test_02_build_and_rebuild_real_scene(self):
        for _ in range(2):
            events = self.events("/api/action/build_demo_scene")
            self.assertEqual(events[-1]["type"], "done", events)
            info = self.bridge("scene_info")["result"]
            self.assertTrue(info["built"])
            self.assertEqual({x["name"] for x in info["parts"]}, {"Base", "Stem", "Arm", "Shade", "Diffuser", "Switch", "Floor"})
            self.assertIn("CPU", info["device"])

    def test_03_agent_real_mcp_scene_edits_and_png(self):
        events = self.events("/api/chat", {"message": "Aluminum finish and front view"})
        self.assertEqual(events[-1]["type"], "done", events)
        tools = [e["tool"] for e in events if e["type"] == "tool_result"]
        self.assertEqual(tools, ["scene_info", "set_material", "set_camera", "render_preview"])
        preview = next(e for e in events if e["type"] == "preview")
        png = base64.b64decode(preview["data"])
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(int.from_bytes(png[16:20], "big"), 128)
        (self.output / "integration-render.png").write_bytes(png)
        info = self.bridge("scene_info")["result"]
        self.assertEqual(info["camera"], "front")
        self.assertEqual(next(p for p in info["parts"] if p["name"] == "Shade")["color"], "#C5CBD3")
        self.assertFalse(any(isinstance(m.get("content"), list) for m in REQUESTS[-1]["messages"]))
        session_id = next(e["session"] for e in events if e["type"] == "session")
        followup = self.events("/api/chat", {"message": "Keep aluminum", "session": session_id})
        self.assertEqual(followup[-1]["type"], "done")
        self.assertTrue(any(m.get("content") == "Aluminum finish and front view" for m in REQUESTS[-1]["messages"]))

    def test_04_guided_mode_and_save_are_real(self):
        events = self.events("/api/action/guided")
        self.assertEqual(events[-1]["type"], "done", events)
        self.assertIn("AI inference was bypassed", events[-1]["text"])
        image = next(e for e in events if e["type"] == "preview")
        (self.output / "guided-render.png").write_bytes(base64.b64decode(image["data"]))
        self.assertEqual(self.bridge("scene_info")["result"]["lighting"], "dramatic")
        events = self.events("/api/action/save_scene")
        self.assertEqual(events[-1]["type"], "done", events)
        saved = list((self.tmp / "renders").glob("*.blend"))
        self.assertEqual(len(saved), 1)
        self.assertGreater(saved[0].stat().st_size, 1000)

    def test_05_failure_modes_recover_and_loop_is_bounded(self):
        for prompt, needle in [("BAD_JSON", "malformed"), ("BAD_TOOL", "unavailable tool"),
                               ("BAD_ARGUMENT", "Error"), ("OUTPUT_LIMIT", "output limit"),
                               ("HTTP_FAIL", "HTTP 400"), ("LOOP", "planning limit"),
                               ("TOO_MANY", "tool-call limit")]:
            with self.subTest(prompt=prompt):
                before = len(REQUESTS)
                events = self.events("/api/chat", {"message": prompt})
                self.assertEqual(events[-1]["type"], "error", events)
                self.assertIn(needle, events[-1]["text"])
                self.assertLessEqual(len(REQUESTS) - before, 8)
                self.assertNotIn("Traceback", events[-1]["text"])
                self.assertFalse(HTTP.get(self.url + "/api/health").json()["busy"])
        self.assertEqual(self.post("/api/chat", {"message": " "}).status_code, 422)
        self.assertFalse(self.bridge("render_preview", {"size": 100000})["ok"])

    def test_06_concurrent_request_is_rejected(self):
        with ThreadPoolExecutor() as pool:
            future = pool.submit(self.events, "/api/chat", {"message": "SLOW"})
            for _ in range(30):
                if HTTP.get(self.url + "/api/health").json()["busy"]:
                    break
                time.sleep(0.05)
            self.assertEqual(self.post("/api/action/save_scene").status_code, 409)
            self.assertEqual(future.result()[-1]["type"], "done")

    def test_06b_browser_disconnect_releases_lock(self):
        with HTTP.stream("POST", self.url + "/api/chat", json={"message": "SLOW"},
                         headers={"X-Demo-Request": "1"}, timeout=15) as response:
            for line in response.iter_lines():
                if line:
                    break
        for _ in range(50):
            if not HTTP.get(self.url + "/api/health").json()["busy"]:
                return
            time.sleep(0.1)
        self.fail("Action lock was not released after the client disconnected.")

    def test_07_real_tool_and_vision_adapters(self):
        self.assertEqual(self.post("/api/check/tools").status_code, 200)
        self.assertEqual(self.post("/api/check/vision").status_code, 200)
        image = REQUESTS[-1]["messages"][0]["content"][1]["image_url"]["url"]
        self.assertTrue(image.startswith("data:image/png;base64,"))

    def test_08_vision_enabled_agent_sends_actual_render(self):
        self.backend.terminate()
        self.backend.wait(timeout=8)
        self.env["VISION_ENABLED"] = "1"
        type(self).backend = self.spawn([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.app_port)], "backend-vision.log")
        wait_url(self.url + "/api/health", self.backend)
        events = self.events("/api/chat", {"message": "Aluminum with visual feedback"})
        self.assertEqual(events[-1]["type"], "done", events)
        image_messages = [m for m in REQUESTS[-1]["messages"] if isinstance(m.get("content"), list)]
        self.assertEqual(len(image_messages), 1)
        self.assertIn("data:image/png;base64,", image_messages[0]["content"][1]["image_url"]["url"])

    def test_09_blender_disconnect_is_visible_and_recoverable(self):
        self.blender.terminate()
        self.blender.wait(timeout=8)
        events = self.events("/api/action/render_preview")
        self.assertEqual(events[-1]["type"], "error", events)
        self.assertIn("disconnected", events[-1]["text"])
        self.assertFalse(HTTP.get(self.url + "/api/health").json()["busy"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
