"""Bounded Blender tools. MCP framing and validation use the official SDK."""

import base64
import json
from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP, Image
from pydantic import Field

from app.bridge import command

mcp = FastMCP("Spark Blender Studio")
Part = Literal["Base", "Stem", "Arm", "Shade", "Diffuser", "Switch", "Floor", "Housing"]


@mcp.tool()
async def scene_info() -> dict:
    """Inspect current demo scene, materials, camera, lighting and render device."""
    return await command("scene_info", {})


@mcp.tool()
async def build_demo_scene() -> dict:
    """Build or reset the synthetic desk-lamp scene. Discards edits in this demo scene only."""
    return await command("build_demo_scene", {})


@mcp.tool()
async def set_material(
    part: Part,
    color: Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")],
    metallic: Annotated[float, Field(ge=0, le=1)] = 0,
    roughness: Annotated[float, Field(ge=0.05, le=1)] = 0.45,
) -> dict:
    """Set a part's sRGB hex color and finish. Housing means Base, Stem, Arm and Shade."""
    return await command("set_material", locals())


@mcp.tool()
async def set_lighting(preset: Literal["studio", "warm", "dramatic"]) -> dict:
    """Apply a fixed, repeatable studio, warm or dramatic lighting rig."""
    return await command("set_lighting", {"preset": preset})


@mcp.tool()
async def set_camera(view: Literal["isometric", "front", "side", "detail"]) -> dict:
    """Frame the product from an isometric, front, side or close-up detail camera."""
    return await command("set_camera", {"view": view})


@mcp.tool(structured_output=False)
async def render_preview(
    size: Annotated[int, Field(ge=128, le=1536)] = 768,
    samples: Annotated[int, Field(ge=1, le=128)] = 24,
) -> list:
    """Render a square PNG in Blender and return the actual image plus device and timing."""
    result = await command("render_preview", {"size": size, "samples": samples})
    image = Image(data=base64.b64decode(result.pop("image_base64")), format="png")
    return [json.dumps(result), image]


@mcp.tool()
async def save_scene() -> dict:
    """Save a timestamped .blend file to the laptop's dedicated demo output folder."""
    return await command("save_scene", {})


if __name__ == "__main__":
    mcp.run(transport="stdio")
