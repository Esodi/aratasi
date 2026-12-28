# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Real film and what is made here in one picture.

The scene goes into the film: a camera is made that moves as the real one did, a ground that is not seen but takes the shadows of
what stands on it, and the film lies behind it all. Somebody filmed before a green cloth comes into the scene on a card, and any
film can run on a screen in it.
"""

import hashlib
import json
import math
import os

import bpy
import numpy as np
from mathutils import Matrix

from .. import lighting, materials, motion, project, weave
from . import breeze, bursts, files, filming, picture, reels, tracking
from .base import ToolError, find, one_line, vector

KEPT = "aratasi_film"  # On the scene: which film it is in, and how it was before.
TAG = "aratasi_footage"  # On what belongs to it: CAMERA, GROUND, CARD or SCREEN.
STAND_IN = "aratasi_stand_in"
CAMERA, GROUND = "Film camera", "Film ground"
KINDS = ('INTO_FILM', 'WHERE', 'STAND_IN', 'CUT_OUT', 'ON_SCREEN')
_LONGEST = 20.0  # Seconds that are taken if nobody says how many.
_WHITE = 0.8  # How much of the light the ground gives back on which the light is measured.


def known():
    """The film that the scene is in, as it was found out, or None."""
    return json.loads(bpy.context.scene.get(KEPT, "null"))


def _keep(row):
    bpy.context.scene[KEPT] = json.dumps(row)


def _path(text):
    """A film or picture: attached, or in the project."""
    path = files._attached(text) or files._entry(text).path
    if project.kind_of(path) not in {'FILM', 'PICTURE'}:
        raise ToolError("{:s} is no film. MP4, MOV, MKV, AVI and WEBM can be used, and pictures too".format(one_line(os.path.basename(path))))
    return path


def _of(tag):
    return [o for o in bpy.context.scene.objects if o.get(TAG) == tag]


def _forget(obj):
    data, actions = obj.data, [obj.animation_data.action if obj.animation_data else None]
    used = [slot.material for slot in obj.material_slots if slot.material is not None] if obj.type == 'MESH' else []
    if data is not None and data.animation_data:
        actions.append(data.animation_data.action)
    bpy.data.objects.remove(obj)
    if data is not None and not data.users:
        bpy.data.batch_remove([data])
    for material in used:
        if not material.users:
            pictures = [n.image for n in material.node_tree.nodes if n.type == 'TEX_IMAGE' and n.image is not None]
            actions.append(material.node_tree.animation_data.action if material.node_tree.animation_data else None)
            bpy.data.materials.remove(material)
            for image in pictures:
                if not image.users:
                    bpy.data.images.remove(image)
    for action in actions:
        if action is not None and not action.users:
            bpy.data.actions.remove(action)


# -----------------------------------------------------------------------------
# A film in a material

def _roll(w, path, fact, first, start, where):
    """The film as a texture that runs from frame ``first`` on, ``start`` seconds into it. Returns the node."""
    image = bpy.data.images.load(path, check_existing=True)
    node = w.node('ShaderNodeTexImage', (("Vector", where),))
    node.image, node.extension = image, 'EXTEND'
    if fact.photo:
        return node
    user, rate = node.image_user, bursts.rate()
    begin = int(round(start * fact.rate))
    user.frame_duration, user.frame_start, user.use_auto_refresh, user.use_cyclic = fact.count, int(first), True, False
    user.frame_offset = begin
    pace = fact.rate / rate
    if abs(pace - 1) > 0.002:  # A film of 30 pictures a second in one of 24 leaves some out.
        long_ = int((fact.count - begin) / pace)
        for frame, value in ((first, begin), (first + long_, begin + round(long_ * (pace - 1)))):
            user.frame_offset = int(value)
            user.keyframe_insert("frame_offset", frame=frame)
        for curve in breeze._bag_of(w.tree).fcurves:
            if curve.data_path.endswith("frame_offset"):
                for point in curve.keyframe_points:
                    point.interpolation = 'LINEAR'
    return node


def _level(w, much=1.0):
    """Things that show a film are as bright as the film, however the picture is brightened afterwards."""
    node = w.node('ShaderNodeValue')
    node.name = node.label = "Film light"
    node["much"] = much
    node.outputs[0].default_value = much * 2.0 ** -bpy.context.scene.view_settings.exposure
    return node.outputs[0]


# -----------------------------------------------------------------------------
# The ground, and the light on it

def _shadows(path, fact, row):
    """
    A material that is not seen by itself: it is dark where something keeps light away, and shows the ground of the film
    brighter where something shines on it.
    """
    material = bpy.data.materials.new(GROUND)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    w = weave.Weave(tree)
    white = w.out('ShaderNodeBsdfDiffuse', (("Color", (_WHITE, _WHITE, _WHITE, 1.0)),))
    light = w.node('ShaderNodeShaderToRGB', ((0, white),)).outputs[0]
    seen = w.node('ShaderNodeRGBToBW', ((0, light),)).outputs[0]
    whole = w.node('ShaderNodeValue')
    whole.name = whole.label = "Whole light"
    whole.outputs[0].default_value = 1.0
    share = w.math('DIVIDE', seen, whole.outputs[0])
    dark = w.math('MINIMUM', w.math('MAXIMUM', w.math('SUBTRACT', 0.985, share), 0.0), 1.0)
    more = w.math('MAXIMUM', w.math('SUBTRACT', share, 1.04), 0.0)
    window = w.node('ShaderNodeTexCoord').outputs["Window"]
    film = _roll(w, path, fact, bpy.context.scene.frame_start, row["start"], window)
    shines = w.node('ShaderNodeEmission', ((0, film.outputs[0]), (1, w.math('MULTIPLY', w.math('MINIMUM', more, 12.0), _level(w))))).outputs[0]
    hides = w.node('ShaderNodeMixShader', ((0, dark), (1, w.out('ShaderNodeBsdfTransparent')), (2, w.out('ShaderNodeEmission', ((0, (0, 0, 0, 1)), (1, 0.0)))))).outputs[0]
    w.node('ShaderNodeOutputMaterial', ((0, w.node('ShaderNodeAddShader', ((0, hides), (1, shines))).outputs[0]),), target='EEVEE')
    w.node('ShaderNodeOutputMaterial', ((0, white),), target='CYCLES')
    material.surface_render_method = 'BLENDED'
    material.diffuse_color = (0.5, 0.5, 0.5, 0.25)
    return material


def _ground(path, fact, row, cameras):
    """A level place around the way of the camera."""
    centre = cameras[:, :2, 3].mean(axis=0)
    wide = 60.0 + 2 * float(np.abs(cameras[:, :2, 3] - centre).max()) + 12 * row["height"]
    mesh = bpy.data.meshes.new(GROUND)
    corners = [(centre[0] + x * wide, centre[1] + y * wide, 0.0) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    mesh.from_pydata(corners, [], [(0, 1, 2, 3)])
    obj = bpy.data.objects.new(GROUND, mesh)
    obj[TAG], obj[lighting.FLOOR_TAG], obj[lighting.AROUND] = 'GROUND', True, "FILM GROUND"
    bpy.context.scene.collection.objects.link(obj)
    obj.is_shadow_catcher = True
    obj.hide_select = True
    obj.data.materials.append(_shadows(path, fact, row))
    return obj


def _suns():
    return [o for o in bpy.context.scene.objects if o.type == 'LIGHT' and o.data.type == 'SUN' and not o.hide_render]


def _signature():
    """What the light on the open ground comes from, as one text: if that changes, it is measured again."""
    scene, parts = bpy.context.scene, []
    for sun in sorted(_suns(), key=lambda o: o.name):
        parts.append((round(sun.data.energy, 4), [round(c, 3) for c in sun.data.color], [round(v, 3) for v in sun.matrix_world.to_quaternion()]))
    world = scene.world
    if world is not None and world.node_tree is not None:
        for node in world.node_tree.nodes:
            parts.append((node.bl_idname, [str(tuple(s.default_value) if hasattr(s.default_value, "__len__") else s.default_value)[:60] for s in node.inputs if hasattr(s, "default_value")]))
            parts += [(p, round(float(getattr(node, p)), 4)) for p in ("sun_elevation", "sun_rotation", "sun_intensity", "air_density", "aerosol_density", "altitude") if hasattr(node, p)]
        parts += [[(link.from_node.name, link.to_node.name) for link in world.node_tree.links]]
    return hashlib.sha1(json.dumps(parts, default=str).encode()).hexdigest()[:16]


def _light_on_open_ground():
    """How bright a grey ground is on which nothing throws a shadow: sun and sky only, not lamps."""
    scene = bpy.context.scene
    small = bpy.data.scenes.new("aratasi measuring")
    mesh = bpy.data.meshes.new("aratasi measuring")
    mesh.from_pydata([(-1, -1, 0), (1, -1, 0), (1, 1, 0), (-1, 1, 0)], [], [(0, 1, 2, 3)])
    grey = bpy.data.materials.new("aratasi measuring")
    grey.use_nodes = True
    grey.node_tree.nodes.clear()
    w = weave.Weave(grey.node_tree)
    w.node('ShaderNodeOutputMaterial', ((0, w.out('ShaderNodeBsdfDiffuse', (("Color", (_WHITE, _WHITE, _WHITE, 1.0)),))),))
    mesh.materials.append(grey)
    plate = bpy.data.objects.new("aratasi measuring", mesh)
    data = bpy.data.cameras.new("aratasi measuring")
    camera = bpy.data.objects.new("aratasi measuring eye", data)
    data.type, data.ortho_scale, camera.location = 'ORTHO', 0.2, (0, 0, 2)
    path = os.path.join(bpy.app.tempdir, "assistant_light.exr")
    try:
        small.world, small.camera = scene.world, camera
        for obj in (plate, camera, *_suns()):
            small.collection.objects.link(obj)
        render = small.render
        render.engine, render.resolution_x, render.resolution_y, render.resolution_percentage = 'BLENDER_EEVEE', 8, 8, 100
        render.use_compositing = render.use_sequencer = False
        render.image_settings.media_type = 'IMAGE'
        render.image_settings.file_format, render.image_settings.color_mode, render.image_settings.color_depth = 'OPEN_EXR', 'RGB', '32'
        render.filepath = path
        small.eevee.taa_render_samples = 16
        small.frame_set(scene.frame_current)
        with bpy.context.temp_override(scene=small, view_layer=small.view_layers[0]):
            bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(path, check_existing=False)
        try:
            rows = np.empty(image.size[0] * image.size[1] * 4, np.float32)
            image.pixels.foreach_get(rows)
        finally:
            bpy.data.images.remove(image)
        return max(float(np.median(reels.bright(rows.reshape(-1, 4)))), 1e-6)
    finally:
        bpy.data.scenes.remove(small)
        bpy.data.objects.remove(plate)
        bpy.data.objects.remove(camera)
        bpy.data.meshes.remove(mesh)
        bpy.data.cameras.remove(data)
        bpy.data.materials.remove(grey)
        if os.path.exists(path):
            os.remove(path)


def follow():
    """
    After anything was changed: things made here are as bright as if they stood in the film, and the ground knows how bright it
    is where nothing keeps the light away. Returns whether anything had to be done.
    """
    scene, row = bpy.context.scene, known()
    if row is None:
        _set_level()
        return False
    if not row["photo"] and scene.frame_end > row["count"]:  # Nothing is behind the scene after the last picture.
        scene.frame_end = row["count"]
    much = scene.aratasi.brightness
    sign = _signature() + ":{:.1f}".format(much)
    if row.get("sign") == sign:
        return False
    whole = _light_on_open_ground()
    row["sign"], row["whole"] = sign, whole
    if whole > 1e-4:
        scene.view_settings.exposure = float(np.clip(math.log2(row["target"] / whole * much / 100), -12, 12))
    _keep(row)
    for obj in _of('GROUND'):
        for slot in obj.material_slots:
            slot.material.node_tree.nodes["Whole light"].outputs[0].default_value = whole
    _set_level()
    scene.view_settings.view_transform, scene.view_settings.look = 'Standard', 'None'  # A light setup may bring its own.
    scene.render.film_transparent = True
    picture.build()
    return True


def _set_level():
    light = 2.0 ** -bpy.context.scene.view_settings.exposure
    for material in {slot.material for tag in ('GROUND', 'CARD', 'SCREEN') for o in _of(tag) for slot in o.material_slots if slot.material is not None}:
        node = material.node_tree.nodes.get("Film light")
        if node is not None and abs(node.outputs[0].default_value - node["much"] * light) > 1e-6:
            node.outputs[0].default_value = node["much"] * light


# -----------------------------------------------------------------------------
# The scene goes into a film

def _span(args, fact):
    """From which second on, and how many pictures."""
    start = float(args.get("start", 0.0))
    if fact.photo:
        return 0.0, int(round(float(args.get("seconds", 5.0)) * bursts.rate()))
    if not 0 <= start < fact.seconds - 0.1:
        raise ToolError("start is in seconds from the beginning of the film, which is {:.3g} s long".format(fact.seconds))
    left = fact.count - int(round(start * fact.rate))
    wanted = float(args.get("seconds", min(_LONGEST, left / fact.rate)))
    if wanted <= 0:
        raise ToolError("seconds must be more than zero")
    return start, max(min(left, int(round(wanted * fact.rate))), 2)


def _places(value, what, least=1):
    try:
        out = np.array([[float(a) for a in one] for one in value], float)
    except (TypeError, ValueError):
        out = np.zeros((0, 0))
    if out.ndim != 2 or out.shape[1] != 2 or len(out) < least or not np.isfinite(out).all() or out.min() < 0 or out.max() > 1:
        raise ToolError("{:s} are places in the picture, at least {:d}, each [from the left, from the top] as shares from 0 to 1: [0.5, 0.9] is in the middle near the lower edge".format(what, least))
    return out


def _filmed_by(row, solved):
    """The camera that moves like the real one."""
    scene = bpy.context.scene
    camera = next(iter(_of('CAMERA')), None)
    if camera is None:
        camera = bpy.data.objects.new(CAMERA, bpy.data.cameras.new(CAMERA))
        scene.collection.objects.link(camera)
    camera[TAG] = 'CAMERA'
    camera.animation_data_clear()
    data = camera.data
    data.type, data.sensor_fit, data.sensor_width, data.lens = 'PERSP', 'HORIZONTAL', 36.0, solved.lens
    data.shift_x = data.shift_y = 0.0
    data.dof.use_dof = False
    camera.rotation_mode = 'QUATERNION'
    camera.scale = 1, 1, 1
    before = None
    places, turns = [], []
    for matrix in solved.cameras:
        place, turn, _scale = Matrix(matrix.tolist()).decompose()
        if before is not None and before.dot(turn) < 0:
            turn.negate()
        before = turn
        places.append(place[:])
        turns.append(turn[:])
    camera.location, camera.rotation_quaternion = places[0], turns[0]
    if solved.kind == 'STILL':  # A key holds it where it is, also if somebody turns the view by accident.
        for path in ("location", "rotation_quaternion"):
            camera.keyframe_insert(path, frame=scene.frame_start)
    else:
        frames = list(range(scene.frame_start, scene.frame_start + len(places)))
        filming._save(camera, "location", frames, np.array(places), 0.0003 * row["height"])
        filming._save(camera, "rotation_quaternion", frames, np.array(turns), 0.00008)
    scene.camera = camera
    return camera


def _behind(camera, path, fact, row):
    """The film behind the scene while one works in it."""
    data = camera.data
    data.background_images.clear()
    back = data.background_images.new()
    data.show_background_images = True
    if fact.photo:
        back.source, back.image = 'IMAGE', bpy.data.images.load(path, check_existing=True)
    else:
        back.source, back.clip = 'MOVIE_CLIP', bpy.data.movieclips[row["clip"]]
        back.use_camera_clip = False
    back.alpha, back.frame_method, back.display_depth = 1.0, 'STRETCH', 'BACK'


def _bright_there(path, fact, start, count):
    """How bright a white thing would look in this film: a guess from how bright its lower half is, which is mostly ground."""
    numbers = [int(start * fact.rate) + n for n in (1, max(count // 2, 1), max(count - 1, 1))]
    shown = np.stack([reels.linear(p[..., :3]) for p in reels.pictures(path, numbers if not fact.photo else [1], 96)])
    light = reels.bright(shown)
    ground = float(np.median(light[:, light.shape[1] // 2:]))
    return float(np.clip(max(2.6 * ground, 0.55 * float(np.quantile(light, 0.97))), 0.03, 0.8))


def _into(args):
    scene = bpy.context.scene
    path = _path(args.get("file"))
    fact = reels.facts(path)
    if filming.shots():
        raise ToolError("this film has shots with cameras of their own, and a real film brings its own camera. Take the shots away first: film with remove")
    start, count = _span(args, fact)
    tall = float(args.get("camera_height", 1.6))
    if not 0.01 <= tall <= 5000:
        raise ToolError("camera_height is in metres above the ground: 1.6 is held by somebody who stands, 0.5 near the ground, 40 a drone")
    lens = args.get("lens")
    if lens is not None and not 8 <= lens <= 400:
        raise ToolError("lens is in millimetres as on a full frame camera, from 8 to 400: a phone has about 26")
    ground = _places(args["ground"], "ground", 3) if "ground" in args else None
    at = int(np.clip(int(args.get("frame", scene.frame_start)) - scene.frame_start, 0, count - 1))
    distance = None
    if "known" in args:
        ends = _places([args["known"].get("a"), args["known"].get("b")], "a and b of known", 2)
        metres = float(args["known"].get("metres", 0))
        if metres <= 0:
            raise ToolError("known needs metres, how far a and b are apart on the ground")
        distance = (ends[0], ends[1], metres)
    old = known()
    before = old["before"] if old else {
        "size": (scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage), "rate": (scene.render.fps, scene.render.fps_base),
        "frames": (scene.frame_start, scene.frame_end), "transform": scene.view_settings.view_transform, "look": scene.view_settings.look, "exposure": scene.view_settings.exposure,
        "transparent": scene.render.film_transparent, "camera": scene.camera.name if scene.camera else ""}
    # Work it out before anything is changed: it can fail.
    clip = None
    if not fact.photo:
        clip = bpy.data.movieclips.load(path, check_existing=False)
        clip.name = "Real film"
        clip.frame_start, clip.frame_offset = 1, int(round(start * fact.rate))
    try:
        if clip is None or args.get("camera") == 'STILL':
            solved = tracking.Solved('STILL', float(lens or 28.0), np.repeat(np.eye(4)[None], count, axis=0), np.zeros((0, 3)), np.zeros((0, count, 2)), 0.0, fact.size)
        else:
            solved = tracking.work_out(clip, count, lens)
        said = tracking.stand(solved, tall, args.get("horizon"), ground, at, distance)
    except Exception:
        if clip is not None:
            bpy.data.movieclips.remove(clip)
        raise
    if old:
        _take_out(old, keep_settings=True)
        _silence("Sound of the film")
    row = {"file": path, "name": fact.name, "photo": fact.photo, "clip": clip.name if clip else "", "start": start, "count": count, "kind": solved.kind, "lens": round(solved.lens, 3),
           "error": round(solved.error, 3), "height": float(solved.cameras[0, 2, 3]), "size": fact.size, "before": before}
    render, moved = scene.render, ""
    if not fact.photo:
        whole = round(fact.rate)
        moves = any(motion.fcurves(o) for o in scene.objects if o.type != 'CAMERA')
        if moves and abs(bursts.rate() - fact.rate) > 0.01:
            moved = " NOTE: the film has {:.4g} pictures a second and the scene had {:.4g}, so what already moved here is now {:s}.".format(
                fact.rate, bursts.rate(), "faster" if fact.rate > bursts.rate() else "slower")
        render.fps, render.fps_base = whole, whole / fact.rate
        scene.frame_start, scene.frame_end = 1, count
    elif scene.frame_end < 2:
        scene.frame_end = count
    render.resolution_x, render.resolution_y, render.resolution_percentage = fact.size[0] // 2 * 2, fact.size[1] // 2 * 2, 100
    render.pixel_aspect_x = render.pixel_aspect_y = 1.0
    render.film_transparent = True
    scene.view_settings.view_transform, scene.view_settings.look = 'Standard', 'None'
    camera = _filmed_by(row, solved)
    _behind(camera, path, fact, row)
    row["target"] = _bright_there(path, fact, start, count)
    row["check"] = _check(camera, count)
    _keep(row)
    _ground(path, fact, row, solved.cameras)
    picture.keep([{"kind": 'FILM'}] + [r for r in picture.listed() if r["kind"] != 'FILM'])
    lit = ""
    if not _suns() and not any(o.type == 'LIGHT' and not o.hide_render for o in scene.objects) or any(o.name == "Light" and o.type == 'LIGHT' for o in scene.objects):
        lit = " Nothing lights the scene as in the film yet."
    scene.frame_set(scene.frame_start)
    follow()
    picture.build()
    heard = ""
    if not fact.photo and args.get("sound", True):
        heard = _sound(path, start, count / fact.rate, "Sound of the film", scene.frame_start)
    sees, there = _spots(solved, 0), _standing(solved)
    way = float(np.linalg.norm(np.diff(solved.cameras[:, :3, 3], axis=0), axis=1).sum())
    how = {'MOVES': "the real camera goes {:.3g} m; its way was worked out from {:d} places, which fit within {:.2f} of a pixel".format(way, len(solved.points), solved.error),
           'TURNS': "the real camera only turns; that was worked out, and it fits within {:.2f} of a pixel".format(solved.error),
           'STILL': "the camera stands still" + ("" if fact.photo else " in this film") + (", its lens was taken as {:.0f} mm".format(solved.lens) if lens is None else "")}[solved.kind]
    poor = " WARNING: that is a poor fit, so things will slide over the ground. Try a part of the film with start and seconds, or give lens." if solved.error > 0.0022 * fact.size[0] else ""
    return ("the scene is in {:s} now, frames {:d} to {:d}: {:s}.{:s} {:s}. The ground is at z = 0 and takes shadows; the camera looks along +Y. On the ground: {:s}.{:s}{:s}{:s}{:s} Next: look at it, "
            "set_lighting DAY or OVERCAST (sun_from and sun_height so that shadows fall as in the film), then put things in at places that WHERE gives. set_camera and film are not for this scene.").format(
                fact.told(), scene.frame_start, scene.frame_end, how, poor, ". ".join(s[0].upper() + s[1:] for s in said), sees, there, moved, lit, heard)


def _spots(solved, frame):
    """Some places of the picture and where they are on the ground."""
    places = [(0.5, 0.95), (0.5, 0.75), (0.2, 0.75), (0.8, 0.75), (0.5, 0.6)]
    on = tracking.on_ground(solved, places, frame)
    return ", ".join("[{:g}, {:g}] of the picture is at [{:.2f}, {:.2f}, 0]".format(*p, *q[:2]) for p, q in zip(places, on) if np.isfinite(q[0])) or "nothing of it is seen"


def _standing(solved):
    """Where something stands in the film, as far as places were followed on it: things made here are always drawn in front of it."""
    high = solved.points[solved.points[:, 2] > 0.12 * solved.cameras[0, 2, 3]] if len(solved.points) else solved.points
    eye, groups = solved.cameras[0, :3, 3], []
    for point in high[np.argsort(np.linalg.norm(high - eye, axis=1))]:
        near = next((g for g in groups if np.linalg.norm(np.mean(g, axis=0)[:2] - point[:2]) < 0.16 * np.linalg.norm(point - eye)), None)
        groups.append([point]) if near is None else near.append(point)
    told = ["[{:.1f}, {:.1f}] (up to {:.1f} m)".format(*np.mean(g, axis=0)[:2], np.max(g, axis=0)[2]) for g in groups if len(g) >= 2][:8]
    return " Something stands in the film at about {:s}: put things in front of it, or a shape in its place with STAND_IN.".format(", ".join(told)) if told else ""


def _sound(path, start, seconds, title, first, who=""):
    """What was heard when it was filmed. With ``who`` it comes from that place."""
    from . import mixing, noises
    try:
        x = mixing.read(path)
    except ToolError:
        return ""
    x = x[int(start * noises.RATE):][:noises.count(seconds)]
    if len(x) < 0.1 * noises.RATE or np.abs(x).max() < 1e-4:
        return ""
    x = x.mean(axis=1) if who and x.ndim == 2 else x
    mixing.put(title, noises.fades(x, 0.005, 0.03), 'AROUND', first, {"kind": "FILE", "what": "what was heard when it was filmed", "volume": 100.0, "lift": 14.0, "who": who})
    mixing.balance()
    return " What was heard when it was filmed is in the film too."


def _silence(title):
    from . import mixing
    strip = mixing.named(title)
    if strip is not None:
        mixing.take_off(strip[0])
        mixing.balance()


def _check(camera, count):
    """A few places of the camera, to notice if somebody moves it."""
    scene = bpy.context.scene
    keep, out = scene.frame_current, []
    for frame in (1, (1 + count) // 2, count):
        scene.frame_set(frame)
        out.append([round(v, 5) for row in camera.matrix_world for v in row])
    scene.frame_set(keep)
    return [out, round(camera.data.lens, 3)]


def _take_out(row, keep_settings=False):
    scene = bpy.context.scene
    for tag in ('GROUND',) if keep_settings else ('GROUND', 'CAMERA'):
        for obj in _of(tag):
            _forget(obj)
    clip = bpy.data.movieclips.get(row["clip"])
    if clip is not None:
        for camera in _of('CAMERA'):
            camera.data.background_images.clear()
        picture.keep([r for r in picture.listed() if r["kind"] != 'FILM'])
        picture.build()
        bpy.data.movieclips.remove(clip)
    if keep_settings:
        return
    _silence("Sound of the film")
    del scene[KEPT]
    picture.keep([r for r in picture.listed() if r["kind"] != 'FILM'])
    for obj in scene.objects:
        if STAND_IN in obj:
            obj.is_holdout, obj.visible_shadow = False, True
            del obj[STAND_IN]
    b, render = row["before"], scene.render
    render.resolution_x, render.resolution_y, render.resolution_percentage = b["size"]
    render.fps, render.fps_base = b["rate"]
    scene.frame_start, scene.frame_end = b["frames"]
    scene.view_settings.view_transform, scene.view_settings.look = b["transform"], b["look"]
    scene.view_settings.exposure, render.film_transparent = b["exposure"], b["transparent"]
    scene.camera = scene.objects.get(b["camera"]) if b["camera"] else None
    picture.build()
    _set_level()


# -----------------------------------------------------------------------------
# Places, and what stands there in the film

def _now(frame):
    """The film camera at a frame, to look along."""
    scene, row = bpy.context.scene, known()
    if row is None or not _of('CAMERA'):
        raise ToolError("the scene is in no film yet. INTO_FILM with file comes first")
    keep = scene.frame_current
    try:
        scene.frame_set(frame)
        camera = _of('CAMERA')[0]
        return tracking.Solved(row["kind"], camera.data.lens, np.array(camera.matrix_world)[None], np.zeros((0, 3)), None, 0.0, row["size"])
    finally:
        scene.frame_set(keep)


def _where(args):
    scene = bpy.context.scene
    frame = int(args.get("frame", scene.frame_current))
    here, up = _now(frame), float(args.get("height", 0.0))
    if args.get("names"):
        lines = []
        for name in args["names"]:
            obj = find(name)
            keep = scene.frame_current
            scene.frame_set(frame)
            low, high = motion._bounds(obj) if obj.type != 'EMPTY' else (obj.matrix_world.translation,) * 2
            scene.frame_set(keep)
            corners = np.array([(x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])])
            seen = here.places(corners, 0)
            if not np.isfinite(seen).all():
                lines.append("{:s} is behind the camera".format(one_line(obj.name)))
                continue
            a, b = seen.min(axis=0), seen.max(axis=0)
            lines.append("{:s} is seen from {:.3f} to {:.3f} across and {:.3f} to {:.3f} down{:s}".format(
                one_line(obj.name), a[0], b[0], a[1], b[1], ", outside of the picture" if b[0] < 0 or b[1] < 0 or a[0] > 1 or a[1] > 1 else ""))
        return "at frame {:d}: {:s}".format(frame, "; ".join(lines))
    places = _places(args.get("places"), "places")
    eye, ways = here.rays(places, 0)
    on = tracking.meet(eye, ways, np.array((0.0, 0.0, 1.0)), up, 2000.0)
    lines = ["[{:g}, {:g}] is at {:s}".format(*p, "[{:.3f}, {:.3f}, {:g}], {:.3g} m from the camera".format(q[0], q[1], up, np.linalg.norm(q - eye)) if np.isfinite(q[0]) else
                                              "no place on it: it is the sky, or something that stands upright") for p, q in zip(places, on)]
    if len(on) == 2 and np.isfinite(on).all():
        lines.append("they are {:.3g} m apart".format(float(np.linalg.norm(on[0] - on[1]))))
    return "at frame {:d}, {:s}: {:s}".format(frame, "on the ground" if not up else "on a level place {:g} m above the ground".format(up), "; ".join(lines))


def _stand_in(args):
    names = args.get("names") or []
    if not names:
        raise ToolError("give names: simple shapes that you have put where walls, tables or cars stand in the film. They are not seen, but hide what is behind them")
    if known() is None:
        raise ToolError("the scene is in no film yet. INTO_FILM with file comes first")
    things = [find(name) for name in names]
    for obj in things:
        if args.get("remove"):
            obj.is_holdout = False
            obj.visible_shadow = True
            obj.pop(STAND_IN, None)
        else:
            if obj.type != 'MESH':
                raise ToolError("{:s} is no shape that could hide anything".format(one_line(obj.name)))
            obj.is_holdout, obj[STAND_IN] = True, True
            obj.visible_shadow = False  # What it stands for throws its own, which is in the film.
    words = ", ".join(one_line(o.name) for o in things)
    return "{:s} {:s} seen again".format(words, "is" if len(things) == 1 else "are") if args.get("remove") else (
        "{:s} {:s} not seen now: the film shows there, and what is behind is hidden. Compare their edges with the film: look with style WIREFRAME and with RENDERED".format(words, "is" if len(things) == 1 else "are"))


# -----------------------------------------------------------------------------
# Somebody filmed before a green cloth, and films on screens

def _cloth(shown, color):
    """Which of the three colours the cloth has, and how strong: ``(channel, how much more of it than of the others)``."""
    if color is not None:
        found = np.array(color)
    else:
        rim = np.concatenate([np.concatenate([p[:max(len(p) // 12, 1)].reshape(-1, 3), p[:, :max(p.shape[1] // 16, 1)].reshape(-1, 3), p[:, -max(p.shape[1] // 16, 1):].reshape(-1, 3)]) for p in shown])
        found = np.median(rim, axis=0)
    channel = int(found.argmax())
    more = float(found[channel] - np.delete(found, channel).max())
    # A blue sky over a street is no cloth: that has to be nearly everywhere around.
    plain = color is not None or (rim[:, channel] - np.delete(rim, channel, axis=1).max(axis=1) > 0.5 * more).mean() > 0.7
    if channel == 0 or more < 0.3 * found[channel] or found[channel] < 0.02 or not plain:
        raise ToolError("the background of this film is not one plain green or blue, so nobody can be cut out of it. If the cloth does not reach the edges, give color, its #RRGGBB. Otherwise "
                        "put the scene into the film with INTO_FILM instead")
    return channel, more


def _card_material(name, path, fact, first, start, channel, more, much):
    material = bpy.data.materials.new(name)
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    w = weave.Weave(tree)
    film = _roll(w, path, fact, first, start, w.node('ShaderNodeTexCoord').outputs["UV"])
    color = film.outputs[0]
    if channel is not None:
        parts = w.node('ShaderNodeSeparateColor', ((0, color),)).outputs
        others = w.math('MAXIMUM', *[parts[i] for i in range(3) if i != channel])
        solid = w.math('SUBTRACT', 1.0, w.ramp(w.math('SUBTRACT', parts[channel], others), 0.1 * more, 0.5 * more))
        clean = [parts[0], parts[1], parts[2]]
        clean[channel] = w.math('MINIMUM', parts[channel], others)  # The green light that the cloth throws on hair and shoulders.
        color = w.node('ShaderNodeCombineColor', tuple(enumerate(clean))).outputs[0]
    else:
        solid = film.outputs[1]
    shown = w.node('ShaderNodeEmission', ((0, color), (1, _level(w, much)))).outputs[0]
    out = w.node('ShaderNodeMixShader', ((0, solid), (1, w.out('ShaderNodeBsdfTransparent')), (2, shown))).outputs[0]
    w.node('ShaderNodeOutputMaterial', ((0, out),))
    material.surface_render_method = 'DITHERED'
    material.use_transparent_shadow = True
    return material


def _card(name, corners, uv, material, tag):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(c) for c in corners], [], [(0, 1, 2, 3)])
    layer = mesh.uv_layers.new(name="Film")
    layer.data.foreach_set("uv", np.array(uv, np.float32).ravel())
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    obj[TAG] = tag
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _title(fact, wanted, word):
    name = one_line(wanted or os.path.splitext(fact.name)[0])[:50] or word
    old = bpy.context.scene.objects.get(name)
    if old is not None and old.get(TAG) in {'CARD', 'SCREEN'}:
        _forget(old)
    return name


def _cut_out(args):
    scene = bpy.context.scene
    path = _path(args.get("file"))
    fact = reels.facts(path)
    start, count = _span(args, fact)
    first, high = int(args.get("first_frame", scene.frame_start)), float(args.get("height", 1.72))
    if not 0.001 <= high <= 1000:
        raise ToolError("height is how tall the person or thing in the film is, in metres")
    numbers = sorted({int(start * fact.rate) + 1 + int(n) for n in np.linspace(0, count - 1, 5)}) if not fact.photo else [1]
    shown = [reels.linear(p[..., :3]) for p in reels.pictures(path, numbers, 320)]
    through = fact.photo and float(reels.pictures(path, [1], 64)[0][0, :, 3].mean()) < 0.5
    channel, more = (None, 0.0) if through else _cloth(shown, materials.hex_color(args["color"])[:3] if args.get("color") else None)
    if through:
        solid = np.stack([p[..., 3] for p in reels.pictures(path, [1], 320)])
    else:
        solid = np.stack([1 - np.clip((p[..., channel] - np.delete(p, channel, axis=2).max(axis=2) - 0.1 * more) / (0.4 * more), 0, 1) for p in shown])
    rows, across = (solid > 0.5).mean(axis=2) > 0.008, (solid > 0.5).mean(axis=1) > 0.008
    if not rows.any() or (solid > 0.5).mean() > 0.9:
        raise ToolError("nobody was found in front of the cloth; is the whole picture of one colour?" if not rows.any() else "almost nothing of this film is cloth, so nothing can be cut out")
    tall = solid.shape[1]
    tops, feet = [np.flatnonzero(r)[0] / tall for r in rows if r.any()], [(np.flatnonzero(r)[-1] + 1) / tall for r in rows if r.any()]
    top, foot = float(np.median(tops)), float(np.median(feet))
    metres = high / max(foot - top, 0.02)  # Of the whole height of the picture.
    # The card is as large as whatever is seen at any time, and a little larger.
    seen = np.flatnonzero(across.any(axis=0)) / across.shape[1]
    left, right = max(float(seen[0]) - 0.03, 0.0), min(float(seen[-1]) + 0.04, 1.0)
    upper, lower = max(min(tops) - 0.03, 0.0), min(max(feet) + 0.01, 1.0)
    wide = metres * fact.size[0] / fact.size[1]
    middle = (left + right) / 2
    name = _title(fact, args.get("name"), "Cut out")
    x, z = [(left - middle) * wide, (right - middle) * wide], [(foot - lower) * metres, (foot - upper) * metres]
    material = _card_material(name, path, fact, first, start, channel, more, float(args.get("brightness", 100)) / 100)
    obj = _card(name, [(x[0], 0, z[0]), (x[1], 0, z[0]), (x[1], 0, z[1]), (x[0], 0, z[1])], [(left, 1 - lower), (right, 1 - lower), (right, 1 - upper), (left, 1 - upper)], material, 'CARD')
    obj.location = vector(args["location"], "location") if "location" in args else (0, 0, 0)
    if scene.camera is not None:
        turn = obj.constraints.new('LOCKED_TRACK')
        turn.name, turn.target, turn.track_axis, turn.lock_axis = "Faces the camera", scene.camera, 'TRACK_NEGATIVE_Y', 'LOCK_Z'
    long_ = int(count / fact.rate * bursts.rate()) if not fact.photo else 0
    longer = ""
    if long_ and first + long_ - 1 > scene.frame_end and known() is None:
        scene.frame_end = first + long_ - 1
        longer = " The film now goes to frame {:d}.".format(scene.frame_end)
    cut = " WARNING: the lower edge of the film cuts through them, so stand them behind something or show them only from above there." if max(feet) > 0.985 else ""
    follow()
    heard = _sound(path, start, count / fact.rate, "Sound of " + one_line(name), first, obj.name) if long_ and args.get("sound", True) else ""
    return ("{:s} is cut out of {:s}, {:.3g} m tall, and stands at [{:.2f}, {:.2f}, {:.2f}] on a card {:.3g} m wide that turns to the camera{:s}.{:s}{:s}{:s} It keeps the light it was filmed in: "
            "brightness and the light of the scene should fit it. Keep the camera at about the height it was filmed from, and do not go around it.").format(
                one_line(name), fact.told(), high, *obj.location, obj.dimensions.x, ", from frame {:d} to {:d}".format(first, first + long_ - 1) if long_ else "", longer, cut, heard)


def _flat_side(obj):
    """The largest flat side of a thing that stands upright, towards the camera if there is a choice: ``(middle, right, up, out, width, height)`` in the world."""
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(graph)
    mesh = evaluated.to_mesh()
    try:
        matrix = np.array(obj.matrix_world)
        points = np.empty(len(mesh.vertices) * 3, np.float64)
        mesh.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        mesh.calc_loop_triangles()
        corners = np.empty(len(mesh.loop_triangles) * 3, np.int32)
        mesh.loop_triangles.foreach_get("vertices", corners)
    finally:
        evaluated.to_mesh_clear()
    if not len(corners):
        raise ToolError("{:s} has no side that a film could be shown on".format(one_line(obj.name)))
    corners = corners.reshape(-1, 3)
    a, b, c = (points[corners[:, i]] for i in range(3))
    n = np.cross(b - a, c - a)
    area = np.linalg.norm(n, axis=1)
    n = n / np.maximum(area, 1e-12)[:, None]
    n = n * np.sign(np.linalg.det(matrix[:3, :3]))
    camera = bpy.context.scene.camera
    eye = np.array(camera.matrix_world.translation) if camera is not None else np.array((0.0, -1e3, 0.0))
    best, found = 0.0, None
    size = float(np.ptp(points, axis=0).max())
    for i in np.argsort(-area)[:60]:
        same = (n @ n[i] > 0.999) & (np.abs((a - a[i]) @ n[i]) < 0.004 * size)
        to = eye - a[same].mean(axis=0)
        score = area[same].sum() * (0.25 if abs(n[i][2]) > 0.75 else 1.0) * (1.0 if to @ n[i] > 0 else 0.35)
        if score > best:
            best, found = score, (n[i], np.unique(corners[same]))
    out, used = found
    up = np.array((0.0, 0.0, 1.0)) if abs(out[2]) < 0.75 else np.array((0.0, 1.0, 0.0))
    up = up - out * (up @ out)
    up /= np.linalg.norm(up)
    right = np.cross(up, out)
    flat = points[used]
    u, v = flat @ right, flat @ up
    middle = right * (u.min() + u.max()) / 2 + up * (v.min() + v.max()) / 2 + out * float((flat @ out).mean())
    return middle, right, up, out, float(np.ptp(u)), float(np.ptp(v)), size


def _on_screen(args):
    scene = bpy.context.scene
    if len(args.get("names") or []) != 1:
        raise ToolError("give names with one thing: the television, wall, phone or window that the film is shown on")
    obj = find(args["names"][0])
    if obj.type not in {'MESH', 'CURVE', 'FONT', 'SURFACE'}:
        raise ToolError("{:s} has no side that a film could be shown on".format(one_line(obj.name)))
    path = _path(args.get("file"))
    fact = reels.facts(path)
    start, count = _span(args, fact)
    first = int(args.get("first_frame", scene.frame_start))
    middle, right, up, out, wide, high, size = _flat_side(obj)
    if min(wide, high) < 1e-6:
        raise ToolError("{:s} has no flat side that a film could be shown on".format(one_line(obj.name)))
    # As much of the film as fits the form of the side: what is left over is cut off, as on a real screen that is filled.
    shape, form = fact.size[0] / fact.size[1], wide / high
    a, b = (form / shape / 2, 0.5) if form < shape else (0.5, shape / form / 2)
    uv = [(0.5 - a, 0.5 - b), (0.5 + a, 0.5 - b), (0.5 + a, 0.5 + b), (0.5 - a, 0.5 + b)]
    name = _title(fact, args.get("name") or "Film on " + obj.name, "Film")
    material = _card_material(name, path, fact, first, start, None, 0.0, float(args.get("brightness", 100)) / 100)
    lift = middle + out * max(0.0015 * size, 1e-5)
    corners = [lift + right * x * wide / 2 + up * y * high / 2 for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    inverse = np.array(obj.matrix_world.inverted())
    card = _card(name, [inverse[:3, :3] @ c + inverse[:3, 3] for c in corners], uv, material, 'SCREEN')
    card.parent = obj
    card.visible_shadow = False
    bpy.context.view_layer.update()
    follow()
    cut = 1 - 2 * a if a < 0.5 else 1 - 2 * b
    return "{:s} runs on {:s}, {:.3g} by {:.3g} m, on the side towards {:s}{:s}. It moves along with it.{:s}".format(
        fact.told(), one_line(obj.name), wide, high, _side(out), "" if fact.photo else ", from frame {:d}".format(first),
        " {:.0f} % of the film is cut off {:s}, because the side has another form.".format(100 * cut, "at the sides" if a < 0.5 else "above and below") if cut > 0.03 else "")


def _side(out):
    axis = int(np.abs(out).argmax())
    return ("-+"[int(out[axis] > 0)] + "XYZ"[axis])


# -----------------------------------------------------------------------------
# What others ask

def faults():
    """What does not fit any more: ``{what: text}``."""
    row, found = known(), {}
    if row is None:
        return found
    scene, cameras = bpy.context.scene, _of('CAMERA')
    if not cameras or scene.camera != cameras[0]:
        found["Film camera"] = "The scene is in the film {:s}, but it is not seen through its camera any more, so nothing fits the film. Call real_film INTO_FILM again, or with remove.".format(row["name"])
    elif _check(cameras[0], row["count"]) != row["check"]:
        found["Film camera"] = "The camera was moved or its lens changed, so things here do not stay where they are in the film {:s}. Call real_film INTO_FILM again with the same file.".format(row["name"])
    if not os.path.isfile(row["file"]):
        found["Real film"] = "The film {:s} is no longer where it was, so there is nothing behind the scene.".format(row["name"])
    return found


def refuse(what):
    """The camera of a real film is not to be moved."""
    row = known()
    if row is not None:
        raise ToolError("the scene is in the film {:s}, and its camera moves exactly as the real one did, so {:s} would tear them apart. Move the things instead, or take the film out: "
                        "real_film INTO_FILM with remove".format(row["name"], what))


def listing():
    row, lines = known(), []
    if row is not None:
        lines.append("The scene is in the real film {:s} ({:s}): camera {!r}, ground at z = 0".format(
            row["name"], {'MOVES': "its camera moves", 'TURNS': "its camera turns", 'STILL': "its camera stands"}[row["kind"]], CAMERA))
        hidden = [one_line(o.name) for o in bpy.context.scene.objects if STAND_IN in o]
        if hidden:
            lines.append("Not seen, they stand for things in the film: " + ", ".join(hidden))
    return lines


def real_film(args):
    """The tool ``real_film``."""
    kind = args.get("kind")
    if kind not in KINDS:
        raise ToolError("say which kind: {:s}".format(", ".join(KINDS)))
    if args.get("remove") and kind == 'INTO_FILM':
        row = known()
        if row is None:
            raise ToolError("the scene is in no film")
        _take_out(row)
        return "the scene is out of {:s} again, with the camera, size and length it had before".format(row["name"])
    if args.get("remove") and kind in {'CUT_OUT', 'ON_SCREEN'}:
        tag, wanted = {'CUT_OUT': 'CARD', 'ON_SCREEN': 'SCREEN'}[kind], {str(n).lower() for n in [args.get("name"), *(args.get("names") or [])] if n}
        gone = [o for o in _of(tag) if not wanted or o.name.lower() in wanted or o.parent is not None and o.parent.name.lower() in wanted]
        if not gone:
            raise ToolError("there is none of that name. There are: {:s}".format(", ".join(one_line(o.name) for o in _of(tag)) or "none"))
        names = [one_line(o.name) for o in gone]
        for obj in gone:
            _silence("Sound of " + one_line(obj.name))
            _forget(obj)
        return "took {:s} away".format(", ".join(names))
    if kind in {'INTO_FILM', 'CUT_OUT', 'ON_SCREEN'} and not args.get("file"):
        raise ToolError("give file: the name or number of an attached film or picture, or a name from list_files")
    return {'INTO_FILM': _into, 'WHERE': _where, 'STAND_IN': _stand_in, 'CUT_OUT': _cut_out, 'ON_SCREEN': _on_screen}[kind](args)


def asks(args):
    """Whether a file needs a yes: not if the person attached it or pointed at it."""
    from . import dressing
    return bool(args.get("file")) and dressing.asks({"files": [args["file"]]})
