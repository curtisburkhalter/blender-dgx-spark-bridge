"""The one network boundary between the Spark tools and Windows Blender."""

import os
from pathlib import Path

import httpx


def token():
    return Path(os.environ["BLENDER_TOKEN_FILE"]).read_text().strip()


async def command(operation: str, arguments: dict) -> dict:
    async with httpx.AsyncClient(timeout=httpx.Timeout(100, connect=3), trust_env=False) as client:
        try:
            response = await client.post(
                os.getenv("BLENDER_URL", "http://127.0.0.1:9876") + "/command",
                headers={"Authorization": "Bearer " + token()},
                json={"operation": operation, "arguments": arguments},
            )
        except httpx.TimeoutException as exc:
            raise RuntimeError("Blender timed out. A render may still be finishing; check Blender before retrying.") from exc
        except httpx.ConnectError as exc:
            raise RuntimeError("Blender is disconnected. Keep the Windows launcher open and check its SSH connection.") from exc
    if response.status_code == 401:
        raise RuntimeError("Blender access token differs. Restart the Windows launcher to retrieve the current token.")
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(payload.get("error", "Blender did not complete the action."))
    return payload["result"]
