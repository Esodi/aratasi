# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Render Doctor: find what will make a render fail, look wrong or take too long,
say it in plain words and offer the fix.

Checks must stay cheap: they run on a timer while someone is working.
"""

import os
import time

import bpy
from mathutils import Vector

from . import hardware, lighting, state

_TRIANGLE_LIMITS = {"LIGHT": 600_000, "BALANCED": 3_000_000, "STRONG": 12_000_000}
_SLOW_SAMPLES = 1500
MEMORY_NEEDED = 1.5 * 2 ** 30

# The latest result, shown by the health bar.
issues = []
_image_sizes = {}
_last_scan = {"time": 0.0}


class Issue:
    __slots__ = ("key", "text", "fix_label", "objects")

    def __init__(self, key, text, fix_label, objects=()):
        self.key = key
        self.text = text
        self.fix_label = fix_label
        self.objects = tuple(objects)  # Names, for "Show me".


def _visible(scene, view_layer):
    return [obj for obj in scene.objects if not obj.hide_render and obj.visible_get(view_layer=view_layer)]


def _check_gpu(scene, _objects):
    if scene.render.engine != 'CYCLES' or not state.data["use_gpu"]:
        return None
    if hardware.gpu_enabled() and scene.cycles.device == 'GPU':
        return None
    if not hardware.find_gpu():
        return None
    return Issue("gpu", "Rendering would use the processor, not your graphics card", "Use graphics card")


def _check_camera(scene, objects):
    if scene.camera is not None or not any(obj.type == 'MESH' for obj in objects):
        return None
    return Issue("camera", "There is no camera, so there is no picture to take", "Add camera")


def _world_is_dark(world):
    if world is None:
        return True
    if world.node_tree is None:
        return max(world.color) < 0.02
    for node in world.node_tree.nodes:
        if node.type == 'BACKGROUND':
            strength = node.inputs["Strength"]
            color = node.inputs["Color"]
            if strength.is_linked or color.is_linked:
                return False
            return strength.default_value * max(color.default_value[:3]) < 0.02
    return False


def _has_glow(objects):
    for obj in objects:
        for slot in obj.material_slots:
            tree = slot.material and slot.material.node_tree
            if not tree:
                continue
            for node in tree.nodes:
                if node.type == 'EMISSION':
                    return True
                if node.type == 'BSDF_PRINCIPLED':
                    strength = node.inputs.get("Emission Strength")
                    if strength is not None and (strength.is_linked or strength.default_value > 0.0):
                        color = node.inputs.get("Emission Color")
                        if color is None or color.is_linked or max(color.default_value[:3]) > 0.0:
                            return True
    return False


def _check_light(scene, objects):
    if not any(obj.type == 'MESH' for obj in objects):
        return None
    if any(obj.type == 'LIGHT' and obj.data.energy > 0 for obj in objects):
        return None
    if not _world_is_dark(scene.world) or _has_glow(objects):
        return None
    return Issue("light", "Nothing lights the scene, so the picture will be black", "Add light")


def _missing_images():
    missing = []
    for image in bpy.data.images:
        if image.source not in {'FILE', 'SEQUENCE', 'MOVIE'} or image.packed_file or not image.users:
            continue
        if image.filepath and not os.path.exists(bpy.path.abspath(image.filepath, library=image.library)):
            missing.append(image)
    return missing


def _check_images(_scene, _objects):
    missing = _missing_images()
    if not missing:
        return None
    count = len(missing)
    text = "A picture file is missing and shows as magenta" if count == 1 else \
        "{:d} picture files are missing and show as magenta".format(count)
    return Issue("images", text, "Find files")


def texture_bytes():
    """Rough graphics memory needed by the pictures that are already loaded."""
    total = 0
    for image in bpy.data.images:
        if not image.users or not image.has_data:
            continue
        size = _image_sizes.get(image.name)
        if size is None:
            width, height = image.size
            size = width * height * (16 if image.is_float else 4) * 4 // 3  # With mip-maps.
            _image_sizes[image.name] = size
        total += size
    return total


def _check_texture_memory(scene, _objects):
    total_vram = hardware.vram_gb()
    if not total_vram or scene.render.engine != 'CYCLES' or scene.cycles.device != 'GPU':
        return None
    needed = texture_bytes() / 2**30
    if needed < total_vram * 0.6 or scene.cycles.texture_limit_render != 'OFF':
        return None
    return Issue(
        "textures",
        "Pictures need about {:.1f} GB of your {:.0f} GB of graphics memory".format(needed, total_vram),
        "Shrink for render",
    )


def _check_memory(scene, _objects):
    """A picture is worked out beside everything that is open. If the memory ends in the middle of it, aratasi closes."""
    left = hardware.bytes_left()
    if left > MEMORY_NEEDED or scene.render.use_simplify and scene.cycles.texture_limit_render in {'128', '256', '512', '1024'}:
        return None
    return Issue("memory", "Only {:.1f} GB of memory are left. Save, and close other programs before you make a picture".format(left / 2 ** 30), "Need less")


def estimate_triangles(objects, *, level_cap=None):
    """Triangles shown in the view, and the objects ordered by how many they add."""
    total = 0
    heaviest = []
    for obj in objects:
        if obj.type != 'MESH':
            continue
        # A face with n corners makes n - 2 triangles.
        count = max(len(obj.data.loops) - 2 * len(obj.data.polygons), 0)
        for modifier in obj.modifiers:
            if not modifier.show_viewport:
                continue
            if modifier.type in {'SUBSURF', 'MULTIRES'}:
                levels = modifier.levels if level_cap is None else min(modifier.levels, level_cap)
                count *= 4 ** levels
            elif modifier.type == 'ARRAY' and modifier.fit_type == 'FIXED_COUNT':
                count *= modifier.count
        total += count
        heaviest.append((count, obj.name))
    heaviest.sort(reverse=True)
    return total, heaviest


def _check_heavy(scene, objects):
    limit = _TRIANGLE_LIMITS[hardware.profile_name()]
    # Simplify already caps the subdivision levels shown in the view.
    cap = scene.render.simplify_subdivision if scene.render.use_simplify else None
    total, heaviest = estimate_triangles(objects, level_cap=cap)
    if total <= limit:
        return None
    return Issue(
        "heavy",
        "The view may feel slow: about {:.1f} million triangles".format(total / 1e6),
        "Lighten the view",
        [name for _, name in heaviest[:3]],
    )


def _check_samples(scene, _objects):
    if scene.render.engine != 'CYCLES' or scene.cycles.samples <= _SLOW_SAMPLES:
        return None
    return Issue(
        "samples",
        "Renders will be slow: {:d} samples is more than most pictures need".format(scene.cycles.samples),
        "Use Good quality",
    )


def _inside_mesh(obj, point, depsgraph):
    """True if ``point`` is inside the closed mesh, counted with a ray in two directions."""
    evaluated = obj.evaluated_get(depsgraph)
    matrix = obj.matrix_world
    inverse = matrix.inverted_safe()
    local = inverse @ point
    for direction in (Vector((0.0, 0.0, 1.0)), Vector((0.577, 0.577, -0.577))):
        origin = local.copy()
        hits = 0
        for _ in range(64):
            found, location, _normal, _index = evaluated.ray_cast(origin, direction)
            if not found:
                break
            hits += 1
            origin = location + direction * 1e-4
        if hits % 2 == 0:
            return False
    return True


def _bounds_contain(obj, point):
    local = obj.matrix_world.inverted_safe() @ point
    corners = [Vector(corner) for corner in obj.bound_box]
    return all(
        min(c[axis] for c in corners) < local[axis] < max(c[axis] for c in corners)
        for axis in range(3)
    )


def _check_light_inside(scene, objects):
    depsgraph = bpy.context.evaluated_depsgraph_get()
    meshes = [obj for obj in objects if obj.type == 'MESH' and len(obj.data.polygons) < 20_000]
    for light in (obj for obj in objects if obj.type == 'LIGHT' and obj.data.type != 'SUN' and "aratasi_effect" not in obj):  # What explodes shines from within.
        position = light.matrix_world.translation
        for mesh in meshes:
            if not _bounds_contain(mesh, position) or not _inside_mesh(mesh, position, depsgraph):
                continue
            # A camera inside the same mesh means it is a room, which is fine.
            camera = scene.camera
            if camera is not None and _bounds_contain(mesh, camera.matrix_world.translation):
                continue
            return Issue(
                "inside:" + light.name,
                "{:s} is inside {:s}, so its light cannot get out".format(light.name, mesh.name),
                "Move it above",
                [light.name, mesh.name],
            )
    return None


_CHECKS = (
    _check_images,
    _check_camera,
    _check_light,
    _check_light_inside,
    _check_gpu,
    _check_texture_memory,
    _check_memory,
    _check_samples,
    _check_heavy,
)


def scan(context):
    """Run every check and keep the result in :data:`issues`, most important first."""
    scene = context.scene
    view_layer = context.view_layer
    objects = _visible(scene, view_layer)
    found = []
    for check in _CHECKS:
        issue = check(scene, objects)
        if issue is not None:
            found.append(issue)
    changed = [(i.key, i.text) for i in found] != [(i.key, i.text) for i in issues]
    issues[:] = found
    _last_scan["time"] = time.monotonic()
    return changed


def fix(context, key):
    """Apply the fix for one issue. Returns a sentence saying what was done."""
    scene = context.scene
    if key == "gpu":
        state.put("use_gpu", True)
        hardware.enable_gpu()
        hardware.use_gpu_in_scene(scene)
        return "Rendering now uses your graphics card"
    if key == "camera":
        lighting.add_framing_camera(context)
        return "Added a camera that sees the whole scene"
    if key == "light":
        lighting.apply_preset(context, 'SOFT')
        return "Added soft studio light"
    if key == "images":
        bpy.ops.file.find_missing_files('INVOKE_DEFAULT')
        return "Choose the folder that holds the missing files"
    if key == "textures":
        scene.cycles.texture_limit_render = '2048'
        return "Pictures are limited to 2048 pixels while rendering"
    if key == "memory":
        scene.render.use_simplify = True
        scene.cycles.texture_limit_render = '1024'
        return "Pictures are limited to 1024 pixels while rendering. Closing other programs helps more"
    if key == "heavy":
        scene.render.use_simplify = True
        scene.render.simplify_subdivision = 1
        return "The view now shows less detail. Renders keep full detail"
    if key == "samples":
        from . import quality
        quality.apply(scene, 'GOOD')
        return "Render quality set to Good"
    if key.startswith("inside:"):
        light = scene.objects.get(key.partition(":")[2])
        issue = next((i for i in issues if i.key == key), None)
        if light is None or issue is None or len(issue.objects) < 2:
            return "That light has changed, look again"
        mesh = scene.objects.get(issue.objects[1])
        if mesh is None:
            return "That object has changed, look again"
        top = max((mesh.matrix_world @ Vector(corner)).z for corner in mesh.bound_box)
        world = light.matrix_world.translation.copy()
        world.z = top + max(mesh.dimensions) * 0.5
        matrix = light.matrix_world.copy()
        matrix.translation = world
        light.matrix_world = matrix
        return "Moved {:s} above {:s}".format(light.name, mesh.name)
    return "Nothing to fix"
