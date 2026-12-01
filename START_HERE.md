# Start here

This demo pairs Nemotron on your Spark with Blender rendering on your Windows laptop. The sample workflow edits a synthetic desk lamp's materials, lighting and camera.

## Spark

Open this extracted folder on Spark:

```bash
chmod +x start.sh
./start.sh
```

If your vLLM recipe is already running on port 8000:

```bash
./start.sh --external-vllm
```

That existing recipe needs `--enable-auto-tool-choice --tool-call-parser qwen3_coder`. Startup checks real tool calling and reports failures before declaring readiness. Model loading on a first run can take substantial time.

## Windows

Install Blender 4.3+ and the Windows OpenSSH Client. Extract the same download on your laptop and open PowerShell in this folder. Use the exact command printed by Spark, for example:

```powershell
.\windows\start-blender.ps1 -SparkHost 192.168.1.50 -SparkUser curtburk
```

Substitute the actual Spark IP and SSH username. Verify the SSH fingerprint and sign in when prompted. Keep this terminal and the new Blender instance open. No Docker or Python install is needed on Windows.

Open **http://localhost:8081 on your laptop**. Click **Build scene**, then try:

> Make the housing brushed aluminum, keep studio lighting, and render an isometric view.

The device label should identify **OptiX / your RTX GPU**. A CPU label is a visible fallback and needs attention before a GPU demonstration.

## Before showing someone

- Confirm both connection indicators are green and the startup tool-call check passed.
- Warm up with Render preview and verify the RTX device label.
- Rehearse one real AI edit and one final render.
- Use **Guided demo · AI bypassed** to check real graphics/MCP connectivity without model inference. It is explicitly a fixed sequence, not a generated AI response.

**Validation limit:** real Blender integration tests passed in the build environment using CPU rendering and a deterministic model API fixture. The Windows launcher, Docker build, exact Nemotron image and RTX rendering require target validation. Browser automation was blocked by the missing browser executable/download restriction. Read [README.md](README.md) for prerequisites and troubleshooting, and [the review report](docs/DEMO_READINESS_REPORT.md) for evidence.

To stop: Ctrl+C in the Windows SSH launcher, save/close the demo Blender instance, then `./start.sh --stop` on Spark.
