"""
Time aratasi's render qualities against the untouched default settings, on this computer.

    set BLENDER_SYSTEM_SCRIPTS to a folder holding startup/ui_aratasi (not needed with an aratasi build)
    blender --background --factory-startup --python benchmark.py -- OUTPUT_FOLDER [CPU|GPU] [THREADS]

Renders the same small furniture scene each time and reports seconds, and how far
each picture is from the one the default settings make.
"""

import os
import sys
import time

import bpy
import numpy as np

from ui_aratasi import guide, lighting, materials, quality

arguments = sys.argv[sys.argv.index("--") + 1:]
OUT = arguments[0]
DEVICE = arguments[1] if len(arguments) > 1 else 'CPU'
THREADS = int(arguments[2]) if len(arguments) > 2 else 0


def build_scene():
    context = bpy.context
    scene = context.scene
    guide._make_chair(context)
    chair = context.view_layer.objects.active
    guide._round_edges(context)
    materials.assign(chair, materials.preset('OAK'))
    # Surfaces that are harder to render than painted wood.
    for name, key, place in (("Glass ball", 'GLASS', (0.55, -0.1, 0.18)), ("Steel ball", 'METAL', (-0.5, -0.25, 0.14))):
        bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=place[2], location=place)
        obj = context.active_object
        obj.name = name
        bpy.ops.object.shade_smooth()
        materials.assign(obj, materials.preset(key))
    lighting.apply_preset(context, 'SOFT')
    guide._add_floor(context)
    context.view_layer.update()
    lighting.add_framing_camera(context)
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720


def render(label):
    scene = bpy.context.scene
    scene.cycles.device = DEVICE
    if THREADS:
        scene.render.threads_mode = 'FIXED'
        scene.render.threads = THREADS
    path = os.path.join(OUT, "{:s}_{:s}.png".format(DEVICE.lower(), label))
    scene.render.filepath = path
    start = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    seconds = time.perf_counter() - start
    image = bpy.data.images.load(path, check_existing=False)
    pixels = np.empty(len(image.pixels), dtype=np.float32)
    image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    return seconds, pixels


def main():
    os.makedirs(OUT, exist_ok=True)
    bpy.ops.wm.read_factory_settings()
    if DEVICE == 'GPU':
        preferences = bpy.context.preferences.addons["cycles"].preferences
        for kind in ('OPTIX', 'CUDA', 'HIP', 'ONEAPI'):
            try:
                preferences.compute_device_type = kind
            except TypeError:
                continue
            preferences.refresh_devices()
            if any(d.type == kind for d in preferences.devices):
                for device in preferences.devices:
                    device.use = device.type == kind
                break
    build_scene()
    scene = bpy.context.scene

    # The defaults, read before any preset touches them.
    scene.render.engine = 'CYCLES'
    cycles = scene.cycles
    print("BENCH defaults: samples {:d}, noise threshold {:.3f}, denoise {}".format(
        cycles.samples, cycles.adaptive_threshold, cycles.use_denoising))
    baseline_seconds, baseline = render("default")
    print("BENCH {:s} default {:.1f} s".format(DEVICE, baseline_seconds))

    for level in ('BEST', 'GOOD', 'DRAFT'):
        quality.apply(scene, level)
        seconds, pixels = render(level.lower())
        line = "BENCH {:s} {:s} {:.1f} s, {:.1f} times as fast".format(
            DEVICE, level.lower(), seconds, baseline_seconds / seconds)
        if pixels.shape == baseline.shape:
            # Root mean square difference on the 0 to 255 scale of the saved picture.
            difference = float(np.sqrt(np.mean((pixels - baseline) ** 2))) * 255
            line += ", differs by {:.1f} of 255".format(difference)
        print(line)


main()
