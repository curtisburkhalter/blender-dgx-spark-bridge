"""Run with Blender --python. All bpy access stays on Blender's main thread."""

import base64
import hmac
import json
import math
import os
from pathlib import Path
import re
import select
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import bpy
from mathutils import Vector

SCENE_NAME = "Spark Studio - Synthetic Lamp"
COLLECTION_NAME = "Spark Demo Objects"
TOKEN = os.environ.get("BLENDER_BRIDGE_TOKEN", "")
OUTPUT_DIR = Path(os.getenv("BLENDER_OUTPUT_DIR", str(Path.home() / "Documents" / "SparkBlenderDemo")))
PARTS = ("Base", "Stem", "Arm", "Shade", "Diffuser", "Switch", "Floor")


def scene():
    result = bpy.data.scenes.get(SCENE_NAME)
    if result is None:
        raise ValueError("Demo scene is not built. Click Build scene first.")
    return result


def aim(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()


def srgb(value):
    return value / 12.92 if value < 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def set_material(part, color, metallic=0, roughness=0.45):
    if part not in (*PARTS, "Housing") or not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        raise ValueError("Choose a supported part and a six-digit hex color.")
    if not 0 <= metallic <= 1 or not 0.05 <= roughness <= 1:
        raise ValueError("Finish values are outside the allowed range.")
    current = scene()
    names = ("Base", "Stem", "Arm", "Shade") if part == "Housing" else (part,)
    rgba = tuple(srgb(int(color[i:i+2], 16) / 255) for i in (1, 3, 5)) + (1,)
    for name in names:
        obj = current.objects.get(name)
        if obj is None:
            raise ValueError(f"Part {name} is missing. Rebuild the demo scene.")
        material = bpy.data.materials.get("Spark " + name) or bpy.data.materials.new("Spark " + name)
        material.use_nodes = True
        bsdf = material.node_tree.nodes.get("Principled BSDF")
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Metallic"].default_value = metallic
        bsdf.inputs["Roughness"].default_value = roughness
        material.diffuse_color = rgba
        obj.data.materials.clear()
        obj.data.materials.append(material)
        obj["demo_color"] = color.upper()
        obj["demo_metallic"] = metallic
        obj["demo_roughness"] = roughness
    return {"changed": list(names), "color": color.upper(), "metallic": metallic, "roughness": roughness}


def set_camera(view="isometric"):
    positions = {"isometric": (4.1, -5, 3.4), "front": (0, -6, 2.5),
                 "side": (6, -0.3, 2.6), "detail": (2.7, -3.2, 3.3)}
    if view not in positions:
        raise ValueError("Unknown camera view.")
    current = scene()
    camera = current.objects["Demo Camera"]
    camera.location = positions[view]
    aim(camera, (0.25, 0, 1.65 if view == "detail" else 1.35))
    camera.data.type = "ORTHO"
    camera.data.ortho_scale = 3.0 if view == "detail" else 4.5
    current.camera = camera
    current["demo_view"] = view
    return {"view": view}


def set_lighting(preset="studio"):
    rigs = {
        "studio": ((1, 0.94, 0.85), 850, (0.69, 0.81, 1), 600, 0.2),
        "warm": ((1, 0.65, 0.35), 1000, (0.65, 0.78, 1), 250, 0.12),
        "dramatic": ((0.65, 0.82, 1), 1000, (1, 0.29, 0.12), 700, 0.025),
    }
    if preset not in rigs:
        raise ValueError("Unknown lighting preset.")
    current = scene()
    key_color, key_power, fill_color, fill_power, ambient = rigs[preset]
    for name, color, power in (("Key Light", key_color, key_power), ("Fill Light", fill_color, fill_power)):
        current.objects[name].data.color = color
        current.objects[name].data.energy = power
    current.world.node_tree.nodes["Background"].inputs["Strength"].default_value = ambient
    current["demo_lighting"] = preset
    return {"lighting": preset}


def choose_device(current):
    current.render.engine = "CYCLES"
    current.cycles.device = "CPU"
    device = "CPU (no supported GPU selected)"
    # Prefer the laptop RTX via OptiX. A CPU fallback is visible in every render result.
    addon = bpy.context.preferences.addons.get("cycles")
    if addon and os.getenv("BLENDER_FORCE_CPU", "0") != "1":
        prefs = addon.preferences
        for backend in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = backend
                prefs.get_devices()
                gpu_devices = [d for d in prefs.devices if d.type == backend]
                if not gpu_devices:
                    continue
                for candidate in prefs.devices:
                    candidate.use = candidate.type == backend
                current.cycles.device = "GPU"
                device = backend + " / " + ", ".join(d.name for d in gpu_devices)
                break
            except (TypeError, RuntimeError) as exc:
                print(f"Spark Studio: {backend} unavailable: {exc}", flush=True)
    current["demo_device"] = device
    return device


def build_demo_scene():
    old = bpy.data.scenes.get(SCENE_NAME)
    current = bpy.data.scenes.new(SCENE_NAME + " build")
    if bpy.context.window:
        bpy.context.window.scene = current
    else:
        raise ValueError("Blender has no active window context.")
    if old:
        old_objects = list(old.objects)
        bpy.data.scenes.remove(old)
        for obj in old_objects:
            if obj.users == 0:
                bpy.data.objects.remove(obj)
    current.name = SCENE_NAME
    current.world = bpy.data.worlds.get("Spark World") or bpy.data.worlds.new("Spark World")
    current.world.use_nodes = True
    current.view_settings.view_transform = "AgX"

    def cylinder(name, radius, depth, location, rotation=(0, 0, 0)):
        bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=radius, depth=depth, location=location, rotation=rotation)
        obj = bpy.context.object
        obj.name = name
        bevel = obj.modifiers.new("Soft product edges", "BEVEL")
        bevel.width = 0.035
        bevel.segments = 3
        for poly in obj.data.polygons:
            poly.use_smooth = True
        return obj

    cylinder("Base", 0.68, 0.16, (0, 0, 0.12))
    cylinder("Stem", 0.065, 1.9, (-0.28, 0, 1.1))
    cylinder("Arm", 0.055, 0.85, (0.1, 0, 2.06), (0, math.pi/2, 0))
    cylinder("Shade", 0.47, 0.34, (0.47, 0, 1.98))
    cylinder("Diffuser", 0.425, 0.025, (0.47, 0, 1.8))
    cylinder("Switch", 0.07, 0.04, (0.25, -0.29, 0.22))
    bpy.ops.mesh.primitive_plane_add(size=200)
    bpy.context.object.name = "Floor"
    bpy.ops.object.camera_add()
    bpy.context.object.name = "Demo Camera"
    for name, position, power, size in (
        ("Key Light", (2, -3, 5), 850, 4),
        ("Fill Light", (-3, -1, 3), 600, 3),
        ("Rim Light", (1, 3, 4), 900, 2),
    ):
        bpy.ops.object.light_add(type="AREA", location=position)
        light = bpy.context.object
        light.name = name
        light.data.energy = power
        light.data.shape = "DISK"
        light.data.size = size
        aim(light, (0, 0, 1.2))
    set_material("Housing", "#36554C", 0.65, 0.3)
    set_material("Diffuser", "#FFF0CE", 0, 0.5)
    set_material("Switch", "#20242A", 0.2, 0.4)
    set_material("Floor", "#B6BBC5", 0, 0.7)
    set_camera()
    set_lighting()
    choose_device(current)
    # Show the same camera view the presenter will render.
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
                area.spaces.active.clip_end = 300
                area.spaces.active.shading.type = "MATERIAL"
    return scene_info()


def scene_info():
    current = bpy.data.scenes.get(SCENE_NAME)
    if current is None:
        return {"built": False, "message": "Click Build scene to create the synthetic desk lamp."}
    return {
        "built": True, "scene": current.name, "synthetic": True,
        "camera": current.get("demo_view"), "lighting": current.get("demo_lighting"),
        "device": current.get("demo_device"),
        "parts": [{"name": obj.name, "color": obj.get("demo_color"),
                   "metallic": obj.get("demo_metallic"), "roughness": obj.get("demo_roughness")}
                  for obj in current.objects if obj.type == "MESH"],
    }


def render_preview(size=768, samples=24):
    if type(size) is not int or not 128 <= size <= 1536 or type(samples) is not int or not 1 <= samples <= 128:
        raise ValueError("Render size must be 128–1536; samples must be 1–128.")
    current = scene()
    current.render.resolution_x = current.render.resolution_y = size
    current.render.resolution_percentage = 100
    current.render.image_settings.file_format = "PNG"
    current.cycles.samples = samples
    current.cycles.use_denoising = os.getenv("BLENDER_DENOISE", "1") == "1"
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output = OUTPUT_DIR / "preview.png"
    current.render.filepath = str(output)
    started = time.monotonic()
    bpy.ops.render.render(write_still=True, scene=current.name)
    return {"image_base64": base64.b64encode(output.read_bytes()).decode(),
            "device": current.get("demo_device"), "seconds": round(time.monotonic() - started, 2),
            "size": size, "samples": samples, "path": str(output)}


def save_scene():
    scene()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    output = OUTPUT_DIR / ("spark-lamp-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + ".blend")
    # A copy leaves Blender's working filepath unchanged and never overwrites an existing customer file.
    bpy.ops.wm.save_as_mainfile(filepath=str(output), copy=True)
    return {"saved": str(output)}


OPERATIONS = {fn.__name__: fn for fn in (
    scene_info, build_demo_scene, set_material, set_camera, set_lighting, render_preview, save_scene,
)}


class Handler(BaseHTTPRequestHandler):
    timeout = 2

    def log_message(self, *args):
        pass

    def respond(self, status, payload):
        body = json.dumps(payload).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            print("Spark Studio: client disconnected; action may have completed.", flush=True)

    def do_GET(self):
        if self.path != "/health":
            return self.respond(404, {"ok": False})
        return self.respond(200, {"ok": True, "blender": bpy.app.version_string, "scene": scene_info()})

    def do_POST(self):
        if self.path != "/command":
            return self.respond(404, {"ok": False})
        if not hmac.compare_digest(self.headers.get("Authorization", ""), "Bearer " + TOKEN):
            return self.respond(401, {"ok": False, "error": "Unauthorized"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 16384:
                raise ValueError("Invalid request size.")
            request = json.loads(self.rfile.read(length))
            operation = request["operation"]
            if operation not in OPERATIONS:
                raise ValueError("Unsupported operation. Arbitrary Python execution is disabled.")
            result = OPERATIONS[operation](**request.get("arguments", {}))
            return self.respond(200, {"ok": True, "result": result})
        except Exception as exc:
            # Surface the actual error without sending a Python traceback to the demo UI.
            print(f"Spark Studio action failed: {type(exc).__name__}: {exc}", flush=True)
            return self.respond(200, {"ok": False, "error": str(exc)[:500]})


def main():
    if len(TOKEN) < 32:
        raise RuntimeError("Start Blender using windows/start-blender.ps1 so it receives its access token.")
    server = HTTPServer(("127.0.0.1", int(os.getenv("BLENDER_BRIDGE_PORT", "9876"))), Handler)
    print("Spark Studio: Blender bridge listening on loopback port " + str(server.server_port), flush=True)
    if bpy.app.background:
        # Used by the real-Blender integration test; handlers still run on the main thread.
        server.serve_forever(poll_interval=0.02)
    else:
        def tick():
            if select.select([server.socket], [], [], 0)[0]:
                server.handle_request()
            return 0.05
        bpy.app.timers.register(tick, first_interval=0.1, persistent=True)


if __name__ == "__main__":
    main()
