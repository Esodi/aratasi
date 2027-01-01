# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Pictures for the assistant to judge its work by: the camera, the sides of the
model, its wireframe, and the reference picture the person chose.

Nothing in the scene or the view is left changed.
"""

import base64
import contextlib
import math
import os

import bpy
import numpy as np
from mathutils import Euler, Vector

from .. import copies, doctor, hardware, lighting, materials, motion, project, quality, stages
from . import picture, pointing
from .base import ToolError, find, one_line, rounded, vector

_DIRECTIONS = {
    "FRONT": (0, -1, 0), "BACK": (0, 1, 0), "LEFT": (-1, 0, 0), "RIGHT": (1, 0, 0), "TOP": (0, 0, 1),
    "BOTTOM": (0, 0, -1), "CORNER": (0.7, -1, 0.6),
}
VIEWS = ("CAMERA", *_DIRECTIONS, "REFERENCE")
_WIDTH, _HEIGHT = 960, 720
_SEEN = {'MESH', 'CURVE', 'CURVES', 'SURFACE', 'FONT', 'META'}

# Chosen by the person with a file browser; the assistant can look but not choose.
reference = {"path": ""}


def _encoded(path):
    with open(path, "rb") as handle:
        return base64.b64encode(handle.read()).decode("ascii")


def _reference(which=None, args=None):
    from . import attach
    path = attach.path_of(which) if which not in (None, "") else attach.to_look_at()
    kind = project.kind_of(path)
    if not os.path.isfile(path):
        raise ToolError("the reference {:s} is no longer there".format(project.words_for(kind)))
    if kind == 'FILM':
        return _reel(path, args or {})
    if kind in {'MODEL', 'SCENE'}:
        from . import originals
        return originals.look(path, args or {})
    from . import papers
    said, title = "", one_line(os.path.basename(path))
    if papers.is_one(path):
        page = _page(args or {})
        path, count = papers.picture(path, page)
        said = "page {:d} of {:d} of the person's PDF {:s}".format(page, count, title)
    elif kind != 'PICTURE':
        raise ToolError("{:s} is not a picture".format(one_line(os.path.basename(path))))
    if args and args.get("region"):
        return _closer(path, args["region"], said or "the person's reference picture {:s}".format(title))
    image = bpy.data.images.load(path, check_existing=False)
    try:
        width, height = image.size
        if not width or not height:
            raise ToolError("the reference picture could not be read")
        if max(width, height) > 1536:
            factor = 1536 / max(width, height)
            image.scale(max(1, int(width * factor)), max(1, int(height * factor)))
        target = os.path.join(bpy.app.tempdir, "assistant_reference.png")
        image.filepath_raw = target
        image.file_format = 'PNG'
        image.save()
    finally:
        bpy.data.images.remove(image)
    return said or "the person's reference picture {:s}, {:d} by {:d}".format(title, width, height), _encoded(target)


def _closer(path, region, title):
    """A part of a picture, large, with rulers that count in shares of the whole picture."""
    if len(region) != 4:
        raise ToolError("region is [left, top, right, bottom], as shares of the picture from 0 to 1")
    left, top, right, bottom = (min(max(float(v), 0.0), 1.0) for v in region)
    if right - left < 0.005 or bottom - top < 0.005:
        raise ToolError("region is [left, top, right, bottom], as shares of the picture from 0 to 1: right has to be more than left, and bottom more than top")
    rows = pixels(path, 4096)
    high, wide = (bottom - top) * rows.shape[0], (right - left) * rows.shape[1]
    factor = 1180 / max(high, wide)
    high, wide = max(int(high * factor), 60), max(int(wide * factor), 60)
    margin, gap = 26, 64
    sheet = np.ones((high + margin, wide + gap, 4), np.float32)
    part = sheet[margin:, gap:, :3]
    part[:] = cut_out(rows, (left, top, right, bottom), wide, high)
    for low, span, many, down in ((left, right - left, wide, False), (top, bottom - top, high, True)):
        step = next(s for s in (0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2) if span / s <= 11 or s == 0.2)
        for number in range(math.ceil(low / step - 1e-6), int((low + span) / step + 1e-6) + 1):
            at = min(int((number * step - low) / span * many), many - 1)
            line = part[at] if down else part[:, at]
            line[:] = line * 0.55 + (0.0 if line.mean() > 0.45 else 0.45)
            text = "{:.{:d}f}".format(number * step, 3 if step < 0.01 else 2)
            if down:
                _write_number(sheet, text, 4, min(margin + at - 7, high + margin - 16))
            else:
                _write_number(sheet, text, min(gap + at - 6 * len(text), wide + gap - 12 * len(text)), 6)
    return "{:s}, from {:.3g} to {:.3g} of its width and {:.3g} to {:.3g} of its height. The rulers and lines count in shares of the whole picture, from its left and its top".format(
        title, left, right, top, bottom), encoded(sheet, "assistant_reference.png")


def cut_out(rows, region, wide, high):
    """The part [left, top, right, bottom] of a picture (shares of it) in ``wide`` by ``high`` pixels; what lies outside is grey."""
    left, top, right, bottom = region
    many = max(1, min(4, math.ceil(max((right - left) * rows.shape[1] / wide, (bottom - top) * rows.shape[0] / high))))
    x = (left + (np.arange(wide * many) + 0.5) / (wide * many) * (right - left)) * rows.shape[1] - 0.5
    y = (top + (np.arange(high * many) + 0.5) / (high * many) * (bottom - top)) * rows.shape[0] - 0.5
    a, b = np.clip(np.floor(x).astype(int), 0, rows.shape[1] - 1), np.clip(np.floor(y).astype(int), 0, rows.shape[0] - 1)
    a2, b2 = np.minimum(a + 1, rows.shape[1] - 1), np.minimum(b + 1, rows.shape[0] - 1)
    u, v = np.clip(x - a, 0, 1)[None, :, None], np.clip(y - b, 0, 1)[:, None, None]
    three = rows[:, :, :3]
    found = (three[b][:, a] * (1 - u) + three[b][:, a2] * u) * (1 - v) + (three[b2][:, a] * (1 - u) + three[b2][:, a2] * u) * v
    found[(y < -0.5) | (y > rows.shape[0] - 0.5)] = 0.5
    found[:, (x < -0.5) | (x > rows.shape[1] - 0.5)] = 0.5
    return found.reshape(high, many, wide, many, 3).mean(axis=(1, 3)) if many > 1 else found


_DIGITS = {  # Five rows of three dots each.
    "0": (7, 5, 5, 5, 7), "1": (2, 6, 2, 2, 7), "2": (7, 1, 7, 4, 7), "3": (7, 1, 7, 1, 7), "4": (5, 5, 7, 1, 1), "5": (7, 4, 7, 1, 7), "6": (7, 4, 7, 5, 7),
    "7": (7, 1, 1, 2, 2), "8": (7, 5, 7, 5, 7), "9": (7, 5, 7, 1, 7), ".": (0, 0, 0, 0, 2)}


def _write_number(rows, text, left, top, dot=3):
    for sign in text:
        for row, bits in enumerate(_DIGITS[sign]):
            for column in range(3):
                if bits >> (2 - column) & 1:
                    y, x = max(top + row * dot, 0), max(left + column * dot, 0)
                    rows[y:y + dot, x:x + dot, :3] = 0.0
        left += (4 if sign != "." else 3) * dot


def _page(args):
    return max(int(args.get("page") or args.get("frame") or 1), 1)


def _reel(path, args):
    """Moments of a film the person attached, in one picture."""
    from . import reels
    fact = reels.facts(path)
    many = int(np.clip(args.get("moments", 1 if "frame" in args and "last_frame" not in args else 6), 1, 12))
    first, last = int(np.clip(args.get("frame", 1), 1, fact.count)), int(np.clip(args.get("last_frame", fact.count), 1, fact.count))
    if last < first:
        raise ToolError("last_frame comes before frame. The film has frames 1 to {:d}".format(fact.count))
    numbers = [first] if many == 1 else sorted({int(round(n)) for n in np.linspace(first, last, many)})
    many = len(numbers)
    tall = fact.size[1] > fact.size[0] * 1.1
    columns = many if many < 3 or tall and many < 7 else 6 if tall else 2 if many == 4 else 3 if many < 10 else 4
    shown = reels.pictures(path, numbers, max(int((1280 if many > 1 else 1100) / columns * (0.7 if tall and many < 3 else 1)), 64))
    high, wide = shown[0].shape[:2]
    whole = np.ones((math.ceil(many / columns) * (high + 4) - 4, columns * (wide + 4) - 4, 4), np.float32)
    for i, rows in enumerate(shown):
        top, left = i // columns * (high + 4), i % columns * (wide + 4)
        whole[top:top + high, left:left + wide] = rows
    whole[..., 3] = 1
    return "the person's film {:s}, {:s}: frame{:s} {:s} of {:d}{:s}".format(
        fact.told(), "one picture of it" if many == 1 else "{:d} moments, row by row from the top left".format(many), "" if many == 1 else "s", ", ".join("{:d} ({:.2f} s)".format(n, (n - 1) / fact.rate) for n in numbers),
        fact.count, "" if many == 1 else ". For one of them larger give frame"), encoded(whole, "assistant_reference.png")


def _corners(objects=None):
    """The corners of the boxes around what is to be seen, in the scene."""
    context = bpy.context
    context.view_layer.update()
    objects = objects or [o for o in context.view_layer.objects if o.type in _SEEN and o.visible_get() and lighting.AROUND not in o] or \
        [o for o in context.view_layer.objects if o.get(lighting.AROUND) == "LAND" and o.visible_get()]
    found = []
    for obj in objects:
        if copies.TAG in obj:
            low, high = motion._bounds(obj)
            found += [Vector((x, y, z)) for x in (low.x, high.x) for y in (low.y, high.y) for z in (low.z, high.z)]
        else:
            found += [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    return found


def _fit(corners, direction, shape):
    """
    ``(centre, metres across)`` of a picture from ``direction`` that holds all ``corners`` with a little room around
    them. ``shape`` is how many times wider than high it is: a tower needs a wider picture than a wall.
    """
    if not corners:
        return Vector(), 2.0
    turned = direction.to_track_quat('Z', 'Y').to_matrix()
    flat = np.array([c[:] for c in corners], np.float64) @ np.array(turned, np.float64)
    low, high = flat.min(axis=0), flat.max(axis=0)
    wide, tall = (high - low)[:2]
    return turned @ Vector((low + high) / 2), max(wide, tall * shape, 1e-5) * 1.12


def _bounds(objects=None):
    """Centre and size of what is to be seen."""
    corners = _corners(objects)
    if not corners:
        return Vector(), 2.0
    low = Vector(min(c[i] for c in corners) for i in range(3))
    high = Vector(max(c[i] for c in corners) for i in range(3))
    return (low + high) / 2, max((high - low).length, 1e-5)


def _wireframe(path, direction, centre, size):
    """The viewport itself, turned to the side asked for and drawn as lines."""
    if bpy.app.background:
        raise ToolError("a wireframe picture needs the aratasi window")
    window = bpy.context.window or bpy.context.window_manager.windows[0]
    area = stages.view3d_area(window.screen)
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    view = space.region_3d
    old_view = (view.view_perspective, view.view_location.copy(), view.view_rotation.copy(), view.view_distance)
    old_shading, old_clip = space.shading.type, (space.clip_start, space.clip_end)
    with bpy.context.temp_override(window=window, area=area, region=region):
        try:
            view.view_perspective = 'ORTHO'
            view.view_rotation = direction.to_track_quat('Z', 'Y')
            view.view_location = centre
            view.view_distance = size * 1.4
            space.clip_start, space.clip_end = size * 1e-4, size * 100
            space.shading.type = 'WIREFRAME'
            view.update()
            bpy.ops.render.opengl(write_still=True, view_context=True)
        finally:
            space.shading.type = old_shading
            space.clip_start, space.clip_end = old_clip
            view.view_perspective, view.view_location, view.view_rotation, view.view_distance = old_view


@contextlib.contextmanager
def _kept():
    """Whatever is changed to take a picture is as it was afterwards. Gives a camera to place."""
    scene = bpy.context.scene
    render, output, shading = scene.render, scene.render.image_settings, scene.display.shading
    kept = [(render, name) for name in (
        "engine", "resolution_x", "resolution_y", "resolution_percentage", "filepath", "use_compositing", "use_sequencer", "film_transparent", "hair_type")]
    kept += [(output, "media_type"), (output, "file_format"), (scene, "camera"), (scene.display, "render_aa"), (scene.eevee, "taa_render_samples")]
    if hasattr(scene, "cycles"):
        kept += [(scene.cycles, name) for name in ("samples", "use_adaptive_sampling", "adaptive_threshold", "use_denoising", "time_limit", "device", "denoising_use_gpu", "texture_limit_render") if hasattr(scene.cycles, name)]
        kept += [(render, name) for name in ("use_simplify", "simplify_subdivision_render", "simplify_child_particles_render", "simplify_volumes")]
    kept += [(shading, name) for name in ("light", "color_type", "show_cavity", "cavity_type", "show_specular_highlight")]
    kept += [(marker, "camera") for marker in scene.timeline_markers if marker.camera is not None]
    kept = [(owner, name, getattr(owner, name)) for owner, name in kept]
    data = bpy.data.cameras.new("Assistant view")
    camera = bpy.data.objects.new("Assistant view", data)
    scene.collection.objects.link(camera)
    try:
        quality.previewing = True
        # Compositing is off so that a File Output node cannot write anywhere.
        render.use_compositing = render.use_sequencer = False
        render.hair_type = 'STRIP'  # As thin as it is, not at least one pixel wide: a small picture would show arms full of hair as black.
        output.media_type = 'IMAGE'
        output.file_format = 'PNG'
        shading.show_specular_highlight = False  # With it, metal is nearly black: there is nothing around it to mirror.
        data.type = 'ORTHO'
        yield camera
    finally:
        quality.previewing = False
        bpy.data.objects.remove(camera)
        bpy.data.cameras.remove(data)
        for owner, name, value in kept:
            setattr(owner, name, value)


def _seen():
    return [obj for obj in bpy.context.view_layer.objects if obj.type in _SEEN and obj.visible_get()]


def _textured(objects):
    """Whether something on these can only be seen with their real surfaces."""
    return any(materials.has_pictures(slot.material) for obj in objects for part in (obj, *obj.children_recursive) for slot in part.material_slots)


@contextlib.contextmanager
def _even_light():
    """Only for a picture to judge by: even light, whatever the scene is lit like, so that a night does not hide the work."""
    scene = bpy.context.scene
    lamps = [obj for obj in scene.objects if obj.type == 'LIGHT' and not obj.hide_render]
    around = [obj for obj in scene.objects if obj.get(lighting.AROUND) == "FOG" and not obj.hide_render]
    before, world = scene.world, bpy.data.worlds.new("Assistant light")
    world.use_nodes = True
    ground = next(node for node in world.node_tree.nodes if node.type == 'BACKGROUND')
    ground.inputs["Color"].default_value, ground.inputs["Strength"].default_value = (0.75, 0.78, 0.82, 1.0), 0.5
    lamp = bpy.data.objects.new("Assistant lamp", bpy.data.lights.new("Assistant lamp", 'SUN'))
    lamp.data.energy, lamp.data.angle, lamp.data.specular_factor = 2.6, 0.5, 0.3
    exposure, scene.view_settings.exposure = scene.view_settings.exposure, 0.0
    try:
        for obj in lamps + around:
            obj.hide_render = True
        scene.world = world
        scene.collection.objects.link(lamp)
        yield lamp
    finally:
        scene.view_settings.exposure = exposure
        scene.world = before
        bpy.data.worlds.remove(world)
        light = lamp.data
        bpy.data.objects.remove(lamp)
        bpy.data.lights.remove(light)
        for obj in lamps + around:
            obj.hide_render = False


def _aim(camera, direction, centre, span, size):
    """Look at ``centre`` from ``direction``, ``span`` metres across, from outside everything."""
    reach = max(_bounds(None)[1], size) * 4
    camera.data.ortho_scale = span
    camera.data.clip_start = min(0.1, reach / 1000)
    camera.data.clip_end = reach * 4 + 100
    camera.location = centre + direction * reach
    camera.rotation_euler = direction.to_track_quat('Z', 'Y').to_euler()
    for marker in bpy.context.scene.timeline_markers:  # The cuts of a film would switch back to its own cameras.
        marker.camera = None
    bpy.context.scene.camera = camera


def _stand(camera, eye, centre, span):
    """See ``centre`` as somebody does who stands at ``eye``, about ``span`` metres of it, or as through a usual lens."""
    away = centre - eye
    if away.length < 1e-4:
        raise ToolError("from is the place to look from; it cannot be the same as what is looked at")
    data = camera.data
    data.type = 'PERSP'
    data.lens = min(max(data.sensor_width * away.length / span, 10.0), 600.0) if span else 35.0
    data.clip_start = min(0.05, away.length / 200)
    camera.location = eye
    camera.rotation_euler = away.to_track_quat('-Z', 'Y').to_euler()


def _is_dark(scene):
    """Whether nothing gives light."""
    tree = scene.world.node_tree if scene.world else None
    sky = max((max(node.inputs["Color"].default_value[:3]) * node.inputs["Strength"].default_value if not node.inputs["Color"].is_linked else 1.0
               for node in tree.nodes if node.type == 'BACKGROUND'), default=1.0) if tree else 0.0
    glow = any(node.type == 'EMISSION' or node.type == 'BSDF_PRINCIPLED' and node.inputs["Emission Strength"].default_value > 0
               for material in bpy.data.materials if material.users and material.node_tree for node in material.node_tree.nodes)
    return sky <= 0.15 and not glow and not any(obj.type == 'LIGHT' and not obj.hide_render for obj in scene.objects)


@contextlib.contextmanager
def _lit(real):
    """In a scene without any light a picture would be black, and nothing could be judged by it."""
    scene = bpy.context.scene
    if not real or not _is_dark(scene):
        yield False
        return
    bpy.context.view_layer.update()  # The camera has only just been put where it is.
    data = bpy.data.lights.new("Assistant lamp", 'SUN')
    data.energy, data.angle, data.specular_factor = 4.5, 0.5, 0.2
    lamp = bpy.data.objects.new("Assistant lamp", data)
    scene.collection.objects.link(lamp)
    # From over the left shoulder of whoever looks.
    lamp.matrix_world = scene.camera.matrix_world @ Euler((-0.6, -0.5, 0.0)).to_matrix().to_4x4()
    fill = bpy.data.objects.new("Assistant fill", bpy.data.lights.new("Assistant fill", 'SUN'))
    fill.data.energy, fill.data.use_shadow, fill.data.specular_factor = 1.2, False, 0.0
    scene.collection.objects.link(fill)
    fill.matrix_world = scene.camera.matrix_world @ Euler((0.3, 0.8, 0.0)).to_matrix().to_4x4()
    try:
        yield True
    finally:
        for obj in (lamp, fill):
            light = obj.data
            bpy.data.objects.remove(obj)
            bpy.data.lights.remove(light)


@contextlib.contextmanager
def _photographed(alone):
    """
    For a picture as the finished one will be. Something that stands ``alone`` in a scene without light is put on a grey ground
    in a photographer's studio, which is gone afterwards.
    """
    scene = bpy.context.scene
    path = os.path.join(bpy.utils.system_resource('DATAFILES', path="studiolights"), "world", "studio.exr")
    if not _is_dark(scene) or not os.path.isfile(path):
        yield False
        return
    before, world = scene.world, bpy.data.worlds.new("Assistant studio")
    world.use_nodes = True
    ground = next(node for node in world.node_tree.nodes if node.type == 'BACKGROUND')
    around = world.node_tree.nodes.new('ShaderNodeTexEnvironment')
    around.image = bpy.data.images.load(path, check_existing=False)
    world.node_tree.links.new(around.outputs["Color"], ground.inputs["Color"])
    floor = None
    try:
        scene.world = world
        if alone:
            low = min(corner.z for corner in _corners(None))
            reach = _bounds(None)[1] * 30
            mesh = bpy.data.meshes.new("Assistant ground")
            mesh.from_pydata([(-reach, -reach, 0), (reach, -reach, 0), (reach, reach, 0), (-reach, reach, 0)], [], [(0, 1, 2, 3)])
            material = bpy.data.materials.new("Assistant ground")
            material.use_nodes = True
            shader = next(node for node in material.node_tree.nodes if node.type == 'BSDF_PRINCIPLED')
            shader.inputs["Base Color"].default_value, shader.inputs["Roughness"].default_value = (0.32, 0.32, 0.33, 1.0), 0.6
            mesh.materials.append(material)
            floor = bpy.data.objects.new("Assistant ground", mesh)
            floor.location = (*_bounds(None)[0][:2], low - 1e-4 * reach / 30)
            scene.collection.objects.link(floor)
        yield True
    finally:
        scene.world = before
        image = around.image
        bpy.data.worlds.remove(world)
        bpy.data.images.remove(image)
        if floor is not None:
            mesh, material = floor.data, floor.data.materials[0]
            bpy.data.objects.remove(floor)
            bpy.data.meshes.remove(mesh)
            bpy.data.materials.remove(material)


def _final(path, width, height):
    """The way the finished picture is worked out, with as many samples as judging it takes."""
    scene = bpy.context.scene
    if not hasattr(scene, "cycles"):
        return _taken(path, 'BLENDER_EEVEE', width, height)
    left = hardware.bytes_left()
    if left < doctor.MEMORY_NEEDED:
        raise ToolError("only {:.1f} GB of memory are left on this computer, and working out a finished picture could end the program and lose the work. Look with style RENDERED, which takes "
                        "far less, and tell the person to close other programs before the finished picture is made".format(left / 2 ** 30))
    cycles = scene.cycles
    hardware.use_gpu_in_scene(scene)
    slow = cycles.device != 'GPU'  # On the processor half as much is worked out, else looking takes longer than working.
    cycles.samples, cycles.use_adaptive_sampling, cycles.adaptive_threshold = 32 if slow else 64, True, 0.1 if slow else 0.05
    cycles.use_denoising, cycles.time_limit = True, 20.0 if slow else 40.0
    if slow:
        width, height = max(4, width * 4 // 5), max(4, height * 4 // 5)
    if len(bpy.data.images) > 7 and hasattr(cycles, "texture_limit_render"):
        # Loading many photographs at their full size takes longer than all the rest, and at this size nobody sees the difference.
        render = scene.render
        if not render.use_simplify:
            render.simplify_subdivision_render, render.simplify_child_particles_render, render.simplify_volumes = 6, 1.0, 1.0
            render.use_simplify = True
        if cycles.texture_limit_render in {'OFF', '4096', '8192'}:
            cycles.texture_limit_render = '2048' if left > 3 * doctor.MEMORY_NEEDED else '1024'
    return _taken(path, 'CYCLES', width, height)


def _photo():
    """The last picture the person attached, to compare with, or None."""
    from . import attach
    return next((path for path in reversed(attach.all_of()) if project.kind_of(path) == 'PICTURE' and os.path.isfile(path)), None)


def _beside(photo, path):
    """The photo on the left and the work on the right, equally high."""
    ours = pixels(path)
    theirs = pixels(photo, largest=ours.shape[0] * 2)
    high = ours.shape[0]
    wide = max(1, round(theirs.shape[1] * high / theirs.shape[0]))
    wide_kept = min(wide, ours.shape[1] * 3 // 2)
    rows = np.linspace(0, theirs.shape[0] - 1, high).round().astype(int)
    columns = np.linspace(0, theirs.shape[1] - 1, wide).round().astype(int)[(wide - wide_kept) // 2:][:wide_kept]
    gap = np.ones((high, 8, 4), np.float32)
    return encoded(np.concatenate((theirs[rows][:, columns], gap, ours), axis=1))


def _taken(path, engine, width, height):
    render = bpy.context.scene.render
    render.engine = engine
    render.resolution_x, render.resolution_y, render.resolution_percentage = width, height, 100
    render.filepath = path
    # Enough to judge by. What the user renders has as many as they chose; hair and soft shadows take seconds with those.
    eevee = bpy.context.scene.eevee
    eevee.taa_render_samples = min(eevee.taa_render_samples or 64, 32 if width > 700 else 16)
    # Where light is not worked out, fog would only make everything grey.
    fog = [o for o in bpy.context.scene.objects if o.get(lighting.AROUND) == "FOG" and not o.hide_render] \
        if engine == 'BLENDER_WORKBENCH' else []
    try:
        for obj in fog:
            obj.hide_render = True
        bpy.ops.render.render(write_still=True)
    finally:
        for obj in fog:
            obj.hide_render = False
    return path


_MOMENTS = 12
_SHEETS = ((1, 1, 1, 960, 720), (2, 2, 1, 640, 480), (4, 2, 2, 480, 360), (6, 3, 2, 427, 320), (9, 3, 3, 320, 240), (12, 4, 3, 320, 240))


def _film(args):
    """Several moments of what moves, in one picture."""
    scene = bpy.context.scene
    count = min(max(int(args["moments"]), 2), _MOMENTS)
    first, last = int(args.get("frame", scene.frame_start)), int(args.get("last_frame", scene.frame_end))
    if last <= first:
        raise ToolError("there is nothing between frame {:d} and {:d}; last_frame has to be later".format(first, last))
    frames = sorted({round(first + (last - first) * i / (count - 1)) for i in range(count)})
    _most, across, down, wide, high = next(sheet for sheet in _SHEETS if len(frames) <= sheet[0])
    view = args.get("view", "CAMERA")
    through = view == "CAMERA" and scene.camera is not None and not args.get("focus")
    style = args.get("style") or ("RENDERED" if through else "SOLID")
    if style == "WIREFRAME" or view == "REFERENCE":
        raise ToolError("moments go with style SOLID or RENDERED, and with a view of the scene")
    focus = find(args["focus"]) if args.get("focus") else None
    direction = Vector(_DIRECTIONS.get(view, (0.7, -1, 0.6))).normalized()
    keep = scene.frame_current
    sheet = np.zeros((down * high, across * wide, 4), np.float32)
    sheet[..., 3] = 1
    path = os.path.join(bpy.app.tempdir, "assistant_look.png")
    try:
        places, everything = [], []
        for frame in frames if not through else ():
            scene.frame_set(frame)
            corners = _corners([focus, *[c for c in focus.children_recursive if c.type in _SEEN]] if focus else None)
            places.append(_fit(corners, direction, wide / high))
            everything += corners
        if not through:
            whole = _fit(everything, direction, wide / high)
            span = args.get("width") or (max(span for _centre, span in places) * (1.15 if focus else 1) if focus else whole[1])
        with _kept() as camera:
            if through:
                factor = min(wide / max(scene.render.resolution_x, 1), high / max(scene.render.resolution_y, 1))
                wide_, high_ = (max(4, int(v * factor)) for v in (scene.render.resolution_x, scene.render.resolution_y))
            else:
                wide_, high_ = wide, high
            for i, frame in enumerate(frames):
                scene.frame_set(frame)
                if through:
                    lighting.see_all(scene, bpy.context.view_layer)
                else:
                    _aim(camera, direction, places[i][0] if focus else whole[0], span, span)
                    if focus:  # Nothing that stands before it hides it.
                        camera.data.clip_start = max((camera.location - places[i][0]).length - 0.75 * span, camera.data.clip_start)
                scene.render.use_compositing = style == "RENDERED" and through and picture.may_be_seen()
                with _lit(style == "RENDERED"):
                    _taken(path, 'BLENDER_EEVEE' if style == "RENDERED" else 'BLENDER_WORKBENCH', wide_, high_)
                shot = pixels(path)
                row, column = divmod(i, across)
                y, x = row * high + (high - shot.shape[0]) // 2, column * wide + (wide - shot.shape[1]) // 2
                sheet[y:y + shot.shape[0], x:x + shot.shape[1]] = shot
    finally:
        scene.frame_set(keep)
    for i in range(1, across):  # A line between two moments.
        sheet[:, i * wide - 1:i * wide + 1, :3] = 0.9
    for i in range(1, down):
        sheet[i * high - 1:i * high + 1, :, :3] = 0.9
    rate = scene.render.fps / scene.render.fps_base
    return "{:d} moments {:s}, to be read like a page, row by row: frames {:s} ({:.2g} s from first to last)".format(
        len(frames), "through the camera" if through else "from the {:s}, following {:s}".format(view.lower(), one_line(focus.name)) if focus else
        "from the {:s}".format(view.lower() if view != "CAMERA" else "corner"), ", ".join(map(str, frames)), (frames[-1] - frames[0]) / rate), encoded(sheet)


def look(args):
    """A picture, as ``(words, base64 PNG)``."""
    if args.get("view") == "REFERENCE":
        return _reference(args.get("reference"), args)
    if args.get("moments", 1) > 1:
        return _film(args)
    if "frame" in args:
        scene = bpy.context.scene
        keep = scene.frame_current
        try:
            scene.frame_set(int(args["frame"]))
            words, taken = look({key: value for key, value in args.items() if key not in {"frame", "last_frame", "moments"}})
            return "{:s}, at frame {:d}".format(words, int(args["frame"])), taken
        finally:
            scene.frame_set(keep)
    view = args.get("view", "CAMERA")
    focus = find(args["focus"]) if args.get("focus") else None
    if args.get("style") == "FINAL":
        return _finished(args, view, focus)
    # In the quick style rust and labels would be missing, and whoever looks would think that they are.
    surfaces = not args.get("style") and view != "CAMERA" and _textured([focus] if focus else _seen())
    eye = vector(args["from"], "from") if "from" in args else None
    if eye is not None and "around" not in args and focus is None:
        raise ToolError("from says where to stand; say also what to look at: around, a point, or focus, a name")
    style = args.get("style") or ("RENDERED" if view == "CAMERA" or surfaces or eye is not None else "SOLID")
    # A close look: around a point, or so many metres across.
    around = vector(args["around"], "around") if "around" in args else None
    width = args.get("width")
    if width is not None and width <= 0:
        raise ToolError("width must be more than zero")
    close = around is not None or width is not None
    path = os.path.join(bpy.app.tempdir, "assistant_look.png")
    scene = bpy.context.scene
    direction = Vector(_DIRECTIONS.get(view, (0.7, -1, 0.6))).normalized()
    seen = [focus] if focus else None
    size = _bounds(seen)[1]
    centre, span = _fit(_corners(seen), direction, _WIDTH / _HEIGHT)
    if around is not None:
        centre = around
    if width is not None:
        span = width
    elif around is not None:
        span = size * 0.25
    with _kept() as camera:
        wide, high = _WIDTH, _HEIGHT
        if view == "CAMERA" and scene.camera is not None and focus is None and not close:
            factor = min(1.0, _WIDTH / max(scene.render.resolution_x, 1))
            wide, high = (max(4, round(v * factor)) for v in (scene.render.resolution_x, scene.render.resolution_y))
            lighting.see_all(scene, bpy.context.view_layer)
        else:
            _aim(camera, direction, centre, span, size)
            if eye is not None:
                _stand(camera, eye, centre, width or (span if focus else None))
        # How it is taken, so that a place seen on it can be followed back into the scene. Lines drawn by the window have their own eye.
        number = None if style == "WIREFRAME" else pointing.remember(scene.camera, wide, high)
        if style == "WIREFRAME":
            scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = _WIDTH, _HEIGHT, 100
            scene.render.filepath = path
            _wireframe(path, direction, centre, span / 1.15)
        else:
            # What was done to the picture belongs to it, but only seen as the film is, and never where a node writes files.
            scene.render.use_compositing = view == "CAMERA" and style == "RENDERED" and focus is None and not close and picture.may_be_seen()
            with _lit(style == "RENDERED") as dark:
                _taken(path, 'BLENDER_EEVEE' if style == "RENDERED" else 'BLENDER_WORKBENCH', wide, high)
    words = "picture from {!s}".format(rounded(eye)) if eye is not None else "picture through the camera" if view == "CAMERA" else "picture from the {:s}".format(view.lower())
    if number is not None:
        words = "picture {:d}: {:s}".format(number, words)
    if args.get("rulers"):
        _ruled(path)
        words += ", with rulers in shares from its left and its top"
    if surfaces:
        words += ", with its textures (style SOLID shows the form alone)"
    if style != "WIREFRAME" and dark:
        words += ". Nothing lights the scene yet, so a lamp was held up for this picture only; set_lighting or add_light gives it real light"
    return words + (", as a wireframe" if style == "WIREFRAME" else ""), _encoded(path)


def _finished(args, view, focus):
    """The work as the finished picture will show it, beside a photo if the person attached one."""
    scene = bpy.context.scene
    path = os.path.join(bpy.app.tempdir, "assistant_look.png")
    around = vector(args["around"], "around") if "around" in args else None
    width = args.get("width")
    own = view == "CAMERA" and scene.camera is not None and focus is None and around is None and width is None and "from" not in args
    with _kept() as camera:
        wide, high = 800, 600
        if own:
            factor = min(1.0, 800 / max(scene.render.resolution_x, 1))
            wide, high = (max(4, round(v * factor)) for v in (scene.render.resolution_x, scene.render.resolution_y))
            lighting.see_all(scene, bpy.context.view_layer)
        else:
            direction = Vector(_DIRECTIONS.get(view, (0.7, -1, 0.45))).normalized()
            centre, span = _fit(_corners([focus] if focus else None), direction, wide / high)
            centre, span = around if around is not None else centre, width or (span if around is None else span * 0.25)
            _aim(camera, direction, centre, span, _bounds([focus] if focus else None)[1])
            # As through the lens of somebody who photographs such things.
            data = camera.data
            data.type, data.lens = 'PERSP', 85.0
            away = span * data.lens / data.sensor_width * 1.08
            camera.location = centre + direction * away
            data.clip_start = away / 500
            if "from" in args:
                if around is None and focus is None:
                    raise ToolError("from says where to stand; say also what to look at: around, a point, or focus, a name")
                _stand(camera, vector(args["from"], "from"), centre, width or (span if focus else None))
        # A room or a landscape has a ground of its own.
        size = _bounds(None)
        with _photographed(not own and size[1] < 6 and view not in {"BOTTOM"}) as studio:
            _final(path, wide, high)
    words = "the finished picture{:s}, small".format(" through the camera" if own else "")
    if studio:
        words += ". Nothing lights the scene yet, so for this picture only it stood in a photographer's studio"
    photo = _photo() if args.get("beside", True) else None
    if photo:
        return words + ". On the LEFT is the picture the person attached, on the RIGHT your work", _beside(photo, path)
    return words, _encoded(path)


# -----------------------------------------------------------------------------
# Pictures as numbers

def _ruled(path):
    """Lines at every tenth of a picture, numbered, written over it."""
    rows = pixels(path)
    high, wide = rows.shape[:2]
    for step in range(1, 10):
        share = step / 10
        for line in (rows[:, int(share * wide), :3], rows[int(share * high), :, :3]):
            line[:] = line * 0.6 + (0.0 if line.mean() > 0.45 else 0.4)
        _write_number(rows, "{:.1f}".format(share), int(share * wide) + 3, 4)
        _write_number(rows, "{:.1f}".format(share), 4, int(share * high) + 3)
    image = bpy.data.images.new("Assistant ruled", wide, high, alpha=True)
    try:
        image.pixels.foreach_set(np.ascontiguousarray(rows[::-1], dtype=np.float32).ravel())
        image.filepath_raw = path
        image.file_format = 'PNG'
        image.save()
    finally:
        bpy.data.images.remove(image)


def pixels(path, largest=None):
    """The picture as rows from the top, of red, green, blue and alpha."""
    image = bpy.data.images.load(path, check_existing=False)
    try:
        width, height = image.size
        if not width or not height:
            raise ToolError("the picture could not be read")
        if largest and max(width, height) > largest:
            factor = largest / max(width, height)
            image.scale(max(1, round(width * factor)), max(1, round(height * factor)))
            width, height = image.size
        flat = np.empty(width * height * image.channels, dtype=np.float32)
        image.pixels.foreach_get(flat)
        shaped = flat.reshape(height, width, image.channels)[::-1]
    finally:
        bpy.data.images.remove(image)
    if shaped.shape[2] < 4:
        full = np.ones((height, width, 4), dtype=np.float32)
        full[:, :, :3] = shaped[:, :, :3] if shaped.shape[2] >= 3 else shaped[:, :, :1]
        return full
    return shaped


def encoded(rows, name="assistant_sheet.png"):
    """Rows from the top as a PNG in base64."""
    height, width = rows.shape[:2]
    image = bpy.data.images.new("Assistant sheet", width, height, alpha=True)
    try:
        image.pixels.foreach_set(np.ascontiguousarray(rows[::-1], dtype=np.float32).ravel())
        path = os.path.join(bpy.app.tempdir, name)
        image.filepath_raw = path
        image.file_format = 'PNG'
        image.save()
    finally:
        bpy.data.images.remove(image)
    return _encoded(path)


SHEET = ("FRONT", "RIGHT", "TOP", "CORNER")


def sheet(names):
    """
    What was just made or changed, from four sides in one picture: ``(words, base64 PNG)``, or None if there is
    nothing to see. Grooves and edges are darkened, so that small forms show.
    """
    objects = [bpy.context.scene.objects.get(name) for name in names]
    objects = [obj for obj in objects if obj is not None and obj.type in _SEEN and obj.visible_get()]
    if not objects:
        return None
    size, corners = _bounds(objects)[1], _corners(objects)
    wide, high = 512, 384
    fits = [_fit(corners, Vector(_DIRECTIONS[view]).normalized(), wide / high) for view in SHEET]
    span = max(across for _centre, across in fits)  # The same for all four, so that they can be compared.
    whole = np.ones((high * 2 + 4, wide * 2 + 4, 4), dtype=np.float32)
    real = _textured(objects)
    with _kept() as camera:
        shading = bpy.context.scene.display.shading
        shading.light, shading.color_type, shading.show_cavity, shading.cavity_type = 'STUDIO', 'MATERIAL', True, 'BOTH'
        for i, view in enumerate(SHEET):
            _aim(camera, Vector(_DIRECTIONS[view]).normalized(), fits[i][0], span, size)
            path = os.path.join(bpy.app.tempdir, "assistant_sheet_{:d}.png".format(i))
            if real and view in {"FRONT", "CORNER"}:
                with _even_light() as lamp:
                    bpy.context.view_layer.update()
                    lamp.matrix_world = camera.matrix_world @ Euler((-0.6, -0.5, 0.0)).to_matrix().to_4x4()
                    path = _taken(path, 'BLENDER_EEVEE', wide, high)
            else:
                path = _taken(path, 'BLENDER_WORKBENCH', wide, high)
            top, left = (i // 2) * (high + 4), (i % 2) * (wide + 4)
            whole[top:top + high, left:left + wide] = pixels(path)
    whole[:, :, 3] = 1
    return ("PICTURE of the result, {:.3g} m across each: top left from the FRONT, top right from the RIGHT, bottom left from the TOP, "
            "bottom right from the CORNER.{:s} Look for what the numbers do not say: is it recognisable, does anything look wrong?".format(
                span, " FRONT and CORNER show its textures, the other two only its form." if real else "")), encoded(whole)


def _outline(rows, name):
    """Which pixels belong to the thing: by transparency, or by what differs from a plain background."""
    alpha = rows[:, :, 3]
    if (alpha < 0.5).mean() > 0.02:
        return alpha > 0.5
    rim = np.concatenate([rows[0], rows[-1], rows[:, 0], rows[:, -1]])[:, :3]
    ground = np.median(rim, axis=0)
    if (np.abs(rim - ground).max(axis=1) > 0.12).mean() > 0.25:
        raise ToolError("the background of {:s} is not plain, so its outline cannot be measured. Compare by eye: look with view "
                        "REFERENCE, then the same side of the model".format(name))
    return np.abs(rows[:, :, :3] - ground).max(axis=2) > 0.1


def _cut(mask, name, high=240):
    """The outline alone, ``high`` pixels high, and its width as a part of its height."""
    least = max(1, round(mask.shape[1] * 0.004))
    rows = np.flatnonzero(mask.sum(axis=1) >= least)
    columns = np.flatnonzero(mask.sum(axis=0) >= max(1, round(mask.shape[0] * 0.004)))
    if len(rows) < 8 or len(columns) < 2:
        raise ToolError("nothing stands out in {:s}".format(name))
    mask = mask[rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1]
    wide = max(1, round(high * mask.shape[1] / mask.shape[0]))
    down = np.minimum((np.arange(high) + 0.5) * mask.shape[0] / high, mask.shape[0] - 1).astype(int)
    across = np.minimum((np.arange(wide) + 0.5) * mask.shape[1] / wide, mask.shape[1] - 1).astype(int)
    return mask[down][:, across], mask.shape[1] / mask.shape[0]


def compare_picture(args):
    """
    Measure the model against a reference picture: both outlines at the same height, and how wide each is at every
    twentieth of it. Returns words and the two outlines over each other.
    """
    from . import attach
    from . import papers
    named = args.get("reference") not in (None, "") and any(papers.is_one(p) for p in attach.all_of())
    path = attach.path_of(args["reference"]) if named else ""
    path = path if papers.is_one(path) else attach.path_of(args.get("reference"), 'PICTURE')
    title = one_line(os.path.basename(path))
    if papers.is_one(path):
        path = papers.picture(path, _page(args))[0]
    view = args.get("view", "FRONT")
    objects = [find(name) for name in args.get("names") or ()] or [
        obj for obj in bpy.context.view_layer.objects if obj.type in _SEEN and obj.visible_get()]
    if not objects:
        raise ToolError("there is nothing in the scene to compare")
    wanted, wanted_shape = _cut(_outline(pixels(path, 1024), title), title)
    centre, size = _bounds(objects)
    chosen = set(objects) | {child for obj in objects for child in obj.children_recursive}
    hidden = [obj for obj in bpy.context.scene.objects if obj not in chosen and not obj.hide_render]
    with _kept() as camera:
        try:
            for obj in hidden:
                obj.hide_render = True
            bpy.context.scene.render.film_transparent = True
            _aim(camera, Vector(_DIRECTIONS[view]).normalized(), centre, size * 1.05, size)
            shot = pixels(_taken(os.path.join(bpy.app.tempdir, "assistant_outline.png"), 'BLENDER_WORKBENCH', 900, 900))
        finally:
            for obj in hidden:
                obj.hide_render = False
    mask = shot[:, :, 3] > 0.5
    found, found_shape = _cut(mask, "the model")
    tall = np.flatnonzero(mask.any(axis=1))
    metres = (tall[-1] - tall[0] + 1) / mask.shape[0] * size * 1.05  # Height of the model as seen.
    high, wide = wanted.shape[0], max(wanted.shape[1], found.shape[1])
    both = []
    for one in (wanted, found):
        room = np.zeros((high, wide), dtype=bool)
        left = (wide - one.shape[1]) // 2
        room[:, left:left + one.shape[1]] = one
        both.append(room)
    wanted, found = both
    same = (wanted & found).sum() / max((wanted | found).sum(), 1)
    runs, steps = [], 20  # Neighbouring heights that are wrong by the same are one line.
    for i in range(steps):
        row = min(int((i + 0.5) * high / steps), high - 1)
        spans = []
        for one in both:
            at = np.flatnonzero(one[max(0, row - 1):row + 2].any(axis=0))
            spans.append((at[-1] - at[0] + 1) / high if len(at) else 0.0)
        if abs(spans[0] - spans[1]) > 0.015:
            if runs and runs[-1][1] == i - 1 and max(abs(a - b) for a, b in zip(runs[-1][2], spans)) < 0.01:
                runs[-1][1] = i
            else:
                runs.append([i, i, spans])
    lines = [(abs(spans[0] - spans[1]), "from {:.0f} to {:.0f} % of the height, counted from the bottom: {:.3g} m wide, should be {:.3g} m".format(
        100 * (1 - (last + 1) / steps), 100 * (1 - first / steps), spans[1] * metres, spans[0] * metres)) for first, last, spans in runs]
    sketch = np.ones((high, wide * 3 + 40, 4), dtype=np.float32)
    for i, one in enumerate(both):
        sketch[:, i * (wide + 20):i * (wide + 20) + wide][one] = (0.25, 0.25, 0.25, 1)
    over = sketch[:, 2 * (wide + 20):2 * (wide + 20) + wide]
    over[wanted & found] = (0.75, 0.75, 0.75, 1)
    over[wanted & ~found] = (0.85, 0.15, 0.1, 1)
    over[found & ~wanted] = (0.1, 0.3, 0.9, 1)
    text = "The outline from the {:s} agrees with {:s} by {:.0f} %. Width to height: {:.3f}, in the picture {:.3f}.".format(
        view, title, same * 100, found_shape, wanted_shape)
    lines.sort(key=lambda line: -line[0])
    if lines:
        text += "\nDEVIATION from the picture, the largest first:\n- " + "\n- ".join(words for _by, words in lines[:8])
    return text + "\nThe picture shows the reference, the model, and both: red is missing in the model, blue is too much. This compares " \
        "outlines only, and only if the picture shows the same side without perspective.", encoded(np.repeat(np.repeat(sketch, 2, 0), 2, 1))
