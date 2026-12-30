# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What a step really did, measured, beside what it was meant to do.

Every step that may change something runs inside :class:`Watch`. The scene is measured
before and after, whether the step worked or not. What the step asked for (a size, a
place, a colour, a number of frames) is turned into expected values, which are compared
with the measured ones. The model is told right away, in the result of the step itself:

    MEASURED: what changed, with numbers
    DEVIATION: each value that is not what was asked for, and by how much

Nothing here asks the model anything or trusts what it says about its own work.
"""

import hashlib
import math
import re

import bpy
import numpy
from mathutils import Euler, Vector

from .. import copies, desk, lighting, materials, motion
from . import acting, breaking, bursts, commands, effects, footage, picture, precision, skeleton
from .base import ToolError, figure, find, one_line, touch

_LINES = 10  # Changed things told one by one.
_MANY_POINTS = 2_000_000  # In the whole scene. Above this, shapes are compared by their number of points.

# What can be compared, for expectations a model writes itself. All in metres and scene directions unless it says otherwise.
QUANTITIES = (
    'x', 'y', 'z', 'width', 'depth', 'height', 'bottom', 'top', 'left', 'right', 'front', 'back', 'points', 'faces', 'hole', 'gap')


# -----------------------------------------------------------------------------
# What there is

def _shape_mark(obj, exact):
    """Changes when the points of a mesh do."""
    if obj.type != 'MESH':
        return None
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    mesh = obj.data
    if not exact:
        return len(mesh.vertices), len(mesh.polygons), b""
    points = numpy.empty(len(mesh.vertices) * 3, dtype=numpy.float32)
    mesh.vertices.foreach_get("co", points)
    return len(mesh.vertices), len(mesh.polygons), hashlib.blake2b(points.tobytes(), digest_size=8).digest()


def _look(material):
    """The plain values of a material. Those that a texture decides are left out."""
    if material is None or material.node_tree is None:
        return {}
    found = {}
    for key, name in (("colour", "Base Color"), ("roughness", "Roughness"), ("metallic", "Metallic"), ("glow", "Emission Strength")):
        socket = materials.own_socket(material, name)
        if socket is not None:
            value = socket.default_value
            found[key] = tuple(round(v, 4) for v in value[:3]) if key == "colour" else round(value, 4)
    return found


def snapshot():
    """What is in the scene, by name, to compare with later."""
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    exact = sum(len(o.data.vertices) for o in scene.objects if o.type == 'MESH') <= _MANY_POINTS
    found = {}
    for obj in scene.objects:
        if lighting.FLOOR_TAG in obj or bursts.TAG in obj:  # Of an effect and its hundreds of pieces its own answer tells.
            continue
        low, high = motion._bounds(obj)
        light = obj.data if obj.type == 'LIGHT' else None
        found[obj.name] = {
            "type": obj.type, "low": low, "high": high, "at": obj.matrix_world.translation.copy(), "size": high - low,
            "own": high - low if copies.TAG in obj else obj.dimensions.copy(), "turn": obj.matrix_world.to_quaternion(), "angles": obj.rotation_euler.copy(),
            "mark": _shape_mark(obj, exact), "poses": motion.pose_frames(obj), "led": goes_along(obj),
            "materials": [slot.material.name for slot in obj.material_slots if slot.material and "aratasi_inside" not in slot.material],  # Not what is inside a mouth.
            "looks": [_look(slot.material) for slot in obj.material_slots if slot.material and "aratasi_inside" not in slot.material],
            "modifiers": [modifier.type for modifier in obj.modifiers],
            "tied": obj.parent.name if obj.parent else "", "shown": obj.visible_get() and not obj.hide_render,
            "light": (round(light.energy, 4), tuple(round(v, 4) for v in light.color)) if light else None}
    return found


def _setting():
    scene = bpy.context.scene
    return {
        "camera": scene.camera.name if scene.camera else "none", "lens": round(scene.camera.data.lens, 3)
        if scene.camera and scene.camera.type == 'CAMERA' else 0, "frames": (scene.frame_start, scene.frame_end),
        "picture size": (scene.render.resolution_x, scene.render.resolution_y), "renderer": scene.render.engine}


def carried(obj):
    """Whether something else decides where ``obj`` is, so that its place cannot be judged."""
    return bool(obj.constraints or obj.rigid_body or motion.pose_frames(obj) or (obj.animation_data and obj.animation_data.drivers)
                or (obj.parent and (obj.parent_type != 'OBJECT' or obj.parent.type == 'ARMATURE')))


def goes_along(obj):
    """Whether it moves with something that moves, so that its place is only that of this moment."""
    while obj is not None:
        if carried(obj):
            return True
        obj = obj.parent
    return False


def _near(one, other, size):
    # Only what comes from how numbers are stored is let through: about seven digits, counted from the middle of the scene.
    return (one - other).length <= max(size, one.length, other.length) * 4e-6 + (min(1e-5, size * 1e-4) if size else 1e-5)


def moved(old, new):
    """Whether something is elsewhere or of another size than it was."""
    size = max(old["size"].length, new["size"].length)
    return not (_near(old["low"], new["low"], size) and _near(old["high"], new["high"], size))


def lost_footing(before, now, changed):
    """
    What stood on something before one of the two was changed, and does not any more:
    ``(name, what it stood on, how far it is above it)``. What went elsewhere on purpose, so that it is no longer
    over the same thing, is left out.
    """
    changed = set(changed)

    def over(a, b):
        edge = touch(min(max(a["size"]), max(b["size"])), 1e-4)
        return all(a["low"][i] < b["high"][i] - edge and b["low"][i] < a["high"][i] - edge for i in (0, 1))

    solid = [n for n in now if n in before and now[n]["type"] == 'MESH' and not before[n]["led"] and not now[n]["led"]]
    found = []
    if not changed.intersection(solid):
        return []
    tops = numpy.array([before[n]["high"].z for n in solid])
    for name in solid:
        old, new = before[name], now[name]
        near = touch(max(old["size"]))
        for other in (solid[i] for i in numpy.nonzero(numpy.abs(tops - old["low"].z) <= near)[0]):
            if other == name or not {name, other} & changed:
                continue
            if over(old, before[other]) and over(new, now[other]):
                gap = new["low"].z - now[other]["high"].z
                if abs(gap) > near:
                    found.append((name, other, gap))
                break
        else:
            resized = (old["own"] - new["own"]).length > touch(max(old["size"]), 1e-4)
            if name in changed and resized and abs(old["low"].z) < near < abs(new["low"].z):
                found.append((name, "the floor", new["low"].z))
    return found


# -----------------------------------------------------------------------------
# What changed, in words

def _number(value):
    return figure(value)


def _numbers(values):
    return "[" + ", ".join(_number(v) for v in values) + "]"


def _show(value):
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, (int, float)):
        return _number(value)
    if isinstance(value, (tuple, list, Vector)):
        return "[" + ", ".join(_show(v) for v in value) + "]"
    return one_line(value)


def turned(item):
    """Whether something is turned so that it takes up other measures in the scene than it has itself."""
    return item["type"] in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'} and max(item["own"]) > 0 and (item["own"] - item["size"]).length > 0.01 * max(item["own"])


def _altered(old, new, same_time):
    """How one thing differs, as a list of words."""
    parts = []
    if same_time or not (old["led"] or new["led"]):
        size = max(old["size"].length, new["size"].length)
        if not _near(old["own"], new["own"], size):  # Its own measures, which the tools take too, and not those of the box around it.
            parts.append("size {:s} -> {:s}".format(_numbers(old["own"]), _numbers(new["own"])))
        elif not _near(old["size"], new["size"], size) and not (turned(old) or turned(new)):
            parts.append("size {:s} -> {:s}".format(_numbers(old["size"]), _numbers(new["size"])))
        if turned(new) and not _near(old["size"], new["size"], size):
            parts.append("as it is turned, it takes up {:s}".format(_numbers(new["size"])))
        if moved(old, new):
            parts.append("now from z {:s} to z {:s}, middle {:s} -> {:s}".format(
                _number(new["low"].z), _number(new["high"].z),
                _numbers((old["low"] + old["high"]) / 2), _numbers((new["low"] + new["high"]) / 2)))
        angle = math.degrees(old["turn"].rotation_difference(new["turn"]).angle)
        angle = min(angle, 360 - angle)
        if angle > 0.05:
            parts.append("turned by {:s} degrees".format(_number(round(angle, 2))))
    if old["mark"] != new["mark"]:
        parts.append("shape changed" + (", {:d} -> {:d} points".format(old["mark"][0], new["mark"][0])
                                        if old["mark"] and new["mark"] and old["mark"][0] != new["mark"][0] else ""))
    if old["materials"] != new["materials"]:
        parts.append("material {:s}".format(", ".join(one_line(m) for m in new["materials"][:4]) or "none"))
    elif old["looks"] != new["looks"]:
        for before, after in zip(old["looks"], new["looks"]):
            parts += ["{:s} {:s} -> {:s}".format(key, _show(before.get(key, "from a texture")), _show(after.get(key, "from a texture")))
                      for key in ("colour", "roughness", "metallic", "glow") if before.get(key) != after.get(key)]
    if old["modifiers"] != new["modifiers"]:
        parts.append("modifiers " + (", ".join(new["modifiers"]) or "none"))
    if old["poses"] != new["poses"]:
        parts.append("poses " + motion.told(new["poses"]) if new["poses"] else "no movement any more")
    if old["tied"] != new["tied"]:
        parts.append("tied to " + one_line(new["tied"]) if new["tied"] else "no longer tied to anything")
    if old["shown"] != new["shown"]:
        parts.append("shown" if new["shown"] else "hidden")
    if old["light"] != new["light"]:
        parts.append("light {:s} -> {:s}".format(_show(old["light"]), _show(new["light"])))
    return parts


def _new(item):
    text = "new, "
    if item["type"] in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}:
        text += "size {:s}, {:s}from z {:s} to z {:s}, middle {:s}".format(
            _numbers(item["own"] if turned(item) else item["size"]), "turned, so it takes up {:s}, ".format(_numbers(item["size"])) if turned(item) else "",
            _number(item["low"].z), _number(item["high"].z), _numbers((item["low"] + item["high"]) / 2))
    else:
        text += "{:s} at {:s}".format(item["type"].lower(), _numbers(item["at"]))
    return text


# -----------------------------------------------------------------------------
# What was expected

class Expected:
    """One value a step should lead to, and how to read what it came to."""

    def __init__(self, thing, quantity, value, read, *, near=None):
        self.thing, self.quantity, self.value, self.read = thing, quantity, value, read
        self.near = near

    def size(self):
        """How big the thing is that this is about: what is exact enough for a house is not for a ring."""
        obj = bpy.context.scene.objects.get(self.thing) if isinstance(self.thing, str) else None
        return max(obj.dimensions) if obj is not None and obj.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'} else 0.0

    def measured(self):
        """``(value, whether it is as expected)``."""
        try:
            found = self.read()
        except (KeyError, IndexError, AttributeError, ReferenceError, TypeError, ValueError, ToolError):
            return "missing", False
        return found, agree(self.value, found, self.near, self.size())


def agree(expected, found, near=None, size=0.0):
    if isinstance(expected, (tuple, list, Vector)):
        return isinstance(found, (tuple, list, Vector)) and len(expected) == len(found) and all(
            agree(a, b, near, size) for a, b in zip(expected, found))
    if isinstance(expected, bool) or isinstance(found, bool) or not isinstance(expected, (int, float)):
        return expected == found
    if not isinstance(found, (int, float)):
        return False
    # However exact somebody wants it: coordinates are stored with about seven digits, and nobody sees a hundredth of a millimetre.
    finest = max(min(1e-5, size * 1e-4) if size else 1e-5, abs(expected) * 2e-6)
    return abs(expected - found) <= max(
        near if near is not None else max(min(2e-4, size * 2e-3) if size else 2e-4, abs(expected) * 2e-3), finest)


def sentence(expected, found):
    text = "{:s}: expected {:s}, measured {:s}".format(
        " ".join(one_line(part) for part in (expected.thing, expected.quantity) if part), _show(expected.value), _show(found))
    if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (expected.value, found)):
        away = abs(found - expected.value)
        # The difference of two numbers is no more exact than they are.
        text += " ({:s} too {:s})".format(_number(round(away, 5) or away if max(abs(found), abs(expected.value)) >= 0.01 else away),
                                          "much" if found > expected.value else "little")
    return text


def _obj(name):
    return bpy.context.scene.objects[name]


def quantity(name, what, other=""):
    """One measured value of a thing."""
    obj = find(name)
    if what in 'xyz':
        return obj.matrix_world.translation["xyz".index(what)]
    if what in {'points', 'faces'}:
        if obj.type != 'MESH':
            raise ToolError("{:s} has no {:s} to count".format(obj.name, what))
        if obj.mode == 'EDIT':
            obj.update_from_editmode()
        return len(obj.data.vertices if what == 'points' else obj.data.polygons)
    if what == 'hole':
        return precision.hole(obj) or 0.0
    low, high = precision.bounds(obj)
    if what == 'gap':
        a, b = precision.bounds(find(other))
        return max(max(low[i] - b[i], a[i] - high[i]) for i in range(3))
    size = high - low
    return {'width': size.x, 'depth': size.y, 'height': size.z, 'left': low.x, 'right': high.x, 'front': low.y, 'back': high.y,
            'bottom': low.z, 'top': high.z}[what]


def _at_frame(name, frame, read):
    scene = bpy.context.scene
    keep = scene.frame_current
    try:
        scene.frame_set(frame)
        return read(_obj(name))
    finally:
        scene.frame_set(keep)


def _degrees_off(turn, name):
    angle = math.degrees(turn.rotation_difference(_obj(name).matrix_world.to_quaternion()).angle)
    return min(angle, 360 - angle)


def written(expect):
    """Expectations a model wrote itself."""
    found = []
    for item in expect or ():
        name, what, other = str(item["name"]), item["what"], str(item.get("other", ""))
        found.append(Expected(name, what + (" to " + other if what == 'gap' else ""), float(item["value"]),
                              lambda name=name, what=what, other=other: quantity(name, what, other), near=item.get("tolerance")))
    return found


def _longest(hair):
    data = hair.data
    flat = numpy.empty(len(data.points) * 3, dtype=numpy.float32)
    data.points.foreach_get("position", flat)
    strands = flat.reshape(len(data.curves), -1, 3)
    return float(numpy.linalg.norm(numpy.diff(strands, axis=1), axis=2).sum(axis=1).max()) * hair.matrix_world.median_scale


def _wanted(name, args, before, new):
    """What a step asked for. ``new`` is the name of the thing it made, if it made one."""
    found = []

    def want(thing, what, value, read, near=None):
        found.append(Expected(thing, what, value, read, near=near))

    def place(thing, value):
        for i, axis in enumerate("xyz"):
            want(thing, axis, float(value[i]), lambda i=i: _obj(thing).matrix_world.translation[i])

    def size(thing, value):
        for i, side in enumerate(("width", "depth", "height")):
            if value[i] > 0:
                want(thing, "own " + side if _turned(thing) else side, float(value[i]), lambda i=i: _obj(thing).dimensions[i])

    def turned_to(thing, euler):
        # Compared as a turn: the same one can be written with other angles.
        want(thing, "degrees away from the turn asked for", 0.0, lambda turn=euler.to_quaternion(): _degrees_off(turn, thing), near=0.1)

    if name in {"add_object", "create_mesh", "create_surface", "add_light"}:
        if not new:
            want(args.get("name", "the new thing"), "was made", True, lambda: False)
            return found
        # Of something whose points were given far from the middle of the scene, the place says where it is, and not its points.
        off = _obj(new).data.get("aratasi_middle") if name in {"create_mesh", "create_surface"} else None
        place(new, [a + b for a, b in zip(args.get("location", (0, 0, 0)), off or (0, 0, 0))])
    if name == "add_person":
        thing = args.get("name") or "Person"
        want(thing, "height", float(args.get("height", 1.75 if args["kind"] == 'MAN' else 1.63)), lambda: _obj(thing).dimensions.z)
        place(thing, args.get("location", (0, 0, 0)))
    elif name == "form_body":
        thing = args.get("name") or args.get("like", "Body").replace("_", " ").capitalize()
        if "height" in args and not args.get("like") and bpy.context.scene.objects.get(thing) is None:
            want(thing, "height", float(args["height"]), lambda: _obj(thing).dimensions.z, near=float(args["height"]) * 0.03)
        elif bpy.context.scene.objects.get(thing) is None:
            want(thing, "was made", True, lambda: bpy.context.scene.objects.get(thing) is not None)
    elif name == "add_hair":
        thing = "{:s} {:s}".format(args["name"], args["kind"].lower())
        if "count" in args:
            want(thing, "strands", int(args["count"]), lambda: len(_obj(thing).data.curves))
        if "length" in args:
            want(thing, "length of the longest strand", float(args["length"]), lambda: _longest(_obj(thing)), near=float(args["length"]) * 0.05)
    elif name == "add_object":
        if "size" in args and args["shape"] != 'EMPTY':
            size(new, args["size"])
        if args.get("hole") and args["shape"] in {'TORUS', 'CYLINDER'}:
            want(new, "hole", float(args["hole"]), lambda: precision.hole(_obj(new)) or 0.0, near=float(args["hole"]) * 5e-3)
        if "rotation" in args:
            turned_to(new, Euler([math.radians(a) for a in args["rotation"]]))
    elif name == "create_mesh":
        want(new, "points", len(args["vertices"]), lambda: len(_obj(new).data.vertices))
        want(new, "faces", len(args["faces"]), lambda: len(_obj(new).data.polygons))
    elif name == "create_surface" and args.get("profile"):
        heights = [float(point[1]) for point in args["profile"] if len(point) > 1 and isinstance(point[1], (int, float))]
        if len(heights) == len(args["profile"]):
            want(new, "height", max(heights) - min(heights), lambda: _obj(new).dimensions.z)
    elif name == "add_light":
        if "power" in args:
            want(new, "power", float(args["power"]), lambda: _obj(new).data.energy)
    elif name == "update_object":
        thing = args.get("new_name") or args["name"]
        if args.get("new_name"):
            want(args["name"], "is called", thing, lambda: thing if thing in bpy.context.scene.objects else "something else")
        old = before.get(args["name"])
        if old is None:
            return found
        resized = "size" in args or "scale_by" in args
        step = args.get("move_by", (0, 0, 0))
        if "size" in args:
            factors = args.get("scale_by", (1, 1, 1))
            size(thing, [s * f for s, f in zip(args["size"], factors)])
        elif "scale_by" in args:
            size(thing, [s * abs(f) for s, f in zip(old["own"], args["scale_by"])])
        if "location" in args:
            place(thing, [a + b for a, b in zip(args["location"], step)])
        elif resized and not {"rotation", "rotate_by"} & set(args):
            keep = args.get("keep", 'BOTTOM')
            was = {'BOTTOM': old["low"].z, 'TOP': old["high"].z, 'CENTER': (old["low"].z + old["high"].z) / 2}[keep] + step[2]
            want(thing, {'BOTTOM': "bottom", 'TOP': "top", 'CENTER': "middle"}[keep] + " z", was, lambda: {
                'BOTTOM': quantity(thing, 'bottom'), 'TOP': quantity(thing, 'top'),
                'CENTER': (quantity(thing, 'bottom') + quantity(thing, 'top')) / 2}[keep])
        elif "move_by" in args and not resized:
            place(thing, [a + b for a, b in zip(old["at"], step)])
        if not old["tied"]:
            if "rotation" in args:
                turned_to(thing, Euler([math.radians(a + b) for a, b in zip(args["rotation"], args.get("rotate_by", (0, 0, 0)))]))
            elif "rotate_by" in args and _obj(thing).rotation_mode == 'XYZ':
                turned_to(thing, Euler([a + math.radians(b) for a, b in zip(old["angles"], args["rotate_by"])]))
        if "visible" in args:
            want(thing, "is shown", args["visible"], lambda: not _obj(thing).hide_render and not _obj(thing).hide_get())
    elif name == "place":
        for i, axis in enumerate("xyz"):
            if axis not in args:
                continue
            rule = args[axis]
            against = args.get("against")
            goal = rule.get("offset", 0.0)
            if against:
                goal += precision._side(*precision.bounds(find(against)), rule.get("theirs", 'CENTER'), i)
            side = rule.get("mine", 'CENTER')
            want(args["name"], "{:s} side in {:s}".format(side.lower(), axis), goal,
                 lambda i=i, side=side: precision._side(*precision.bounds(find(args["name"])), side, i))
    elif name == "add_modifier":
        count = before[args["name"]]["modifiers"].count(args["kind"]) + 1 if args["name"] in before else 1
        want(args["name"], args["kind"].lower() + " modifiers", count,
             lambda: [m.type for m in _obj(args["name"]).modifiers].count(args["kind"]))
    elif name == "delete_objects":
        for thing in dict.fromkeys(args["names"]):
            want(thing, "is gone", True, lambda thing=thing: thing not in bpy.context.scene.objects)
    elif name == "set_material":
        for thing in dict.fromkeys(args["names"]):
            want(thing, "has a material", True, lambda thing=thing: _obj(thing).active_material is not None)
            if "color" in args and "preset" not in args:
                look = {"colour": tuple(materials.hex_color(args["color"])[:3])}
                look.update({key: float(args[key]) for key in ("roughness", "metallic", "glow") if key in args})
                for key, value in look.items():
                    want(thing, key, value, lambda thing=thing, key=key: _look(_obj(thing).active_material)[key], near=2e-3)
    elif name == "weather":
        from . import aging
        off = args.get("remove") or args.get("amount") == 0
        for obj in aging._things(args["names"]):
            for kind in [args["kind"]] if args.get("kind") else []:
                want(obj.name, "has " + aging._WORDS[kind], not off, lambda obj=obj.name, kind=kind: any(kind in aging.layers_of(slot.material) for slot in _obj(obj).material_slots))
    elif name == "use_textures":
        from . import dressing
        for thing in dict.fromkeys(args["names"]):
            want(thing, "has these pictures", True, lambda thing=thing: any(slot.material is not None and dressing._SET in slot.material for slot in _obj(thing).material_slots))
    elif name == "add_label" and not args.get("remove"):
        from . import labels
        before_ = set(labels.known(_obj(args["name"]).data)) if _obj(args["name"]) is not None and _obj(args["name"]).type == 'MESH' else set()

        def share():
            names = labels.known(_obj(args["name"]).data)
            last = [v for k, v in names.items() if k not in before_] or list(names.values())
            return last[-1]["lies"] if last else 0.0
        want(args["name"], "share of the label that lies on it", 1.0, share, near=0.05)
    elif name == "bake_textures" and args.get("apply", True):
        for thing in dict.fromkeys(args["names"]):
            want(thing, "wears finished pictures", True, lambda thing=thing: _obj(thing).active_material is not None and any(
                n.bl_idname == 'ShaderNodeUVMap' and n.uv_map == "Baked" for n in _obj(thing).active_material.node_tree.nodes))
    elif name == "set_lighting":
        want("", "lamps in the scene", True, lambda: any(o.type == 'LIGHT' and o.data.energy > 0 for o in bpy.context.scene.objects))
    elif name == "set_camera":
        camera = bpy.context.scene.camera
        if camera is None:
            want("", "a camera", True, lambda: False)
            return found
        if "location" in args:
            place(camera.name, args["location"])
        if "lens" in args:
            want(camera.name, "lens", float(args["lens"]), lambda: camera.data.lens)
    elif name == "set_render":
        for key, attribute in (("width", "resolution_x"), ("height", "resolution_y")):
            if key in args:
                want("picture", key, int(args[key]), lambda attribute=attribute: getattr(bpy.context.scene.render, attribute))
    elif name == "set_settings":
        for change in args.get("changes") or ():
            path, value = change["path"], change.get("value")
            if isinstance(value, (bool, int, float)) or (
                    isinstance(value, list) and value and all(isinstance(v, (int, float)) for v in value)):
                many = len(value) if isinstance(value, list) else None
                want("", path, value, lambda path=path, many=many: _plain(commands._walk(commands._steps(path)), many))
    elif name in {"act", "travel"}:
        found += _wanted_end(name, args)
    elif name == "film" and not args.get("remove"):
        found += _wanted_shot(args)
    elif name in {"speak", "add_sound", "add_music"} and not args.get("remove"):
        found += _wanted_sound(name, args)
    elif name == "effect" and not args.get("remove"):
        found += _wanted_effect(args)
    elif name == "picture_effect" and not args.get("remove"):
        found.append(Expected("the picture", "has the effect", args["kind"], lambda: next((r["kind"] for r in reversed(picture.listed()) if r["kind"] == args["kind"]), "none")))
        found.append(Expected("the picture", "effects are switched on", True, lambda: bpy.context.scene.render.use_compositing))
    elif name == "real_film" and args["kind"] == 'INTO_FILM' and not args.get("remove"):
        found.append(Expected("the scene", "is in the film", True, lambda: footage.known() is not None and not footage.faults()))
        found.append(Expected("the picture", "effects are switched on", True, lambda: bpy.context.scene.render.use_compositing))
    elif name == "move_light" and args.get("name") and args.get("strength", 100):
        def lives(lamp=args["name"]):
            obj = _obj(lamp)
            return any(owner.animation_data is not None and owner.animation_data.action is not None for owner in (obj, obj.data))
        want(args["name"], "changes over time", True, lives)
    elif name == "animate":
        found += _wanted_movement(args, before)
    return found


def _wanted_shot(args):
    """What a shot has to have in the end: its frames, its own camera there, and what it films in the picture."""
    from bpy_extras.object_utils import world_to_camera_view

    from . import filming
    scene, found = bpy.context.scene, []

    def made():
        known = filming.shots()
        if "first_frame" in args:
            return next((row for row in known if row[0] == args["first_frame"]), None)
        return next((row for row in known if row[2].name == args.get("name")), known[-1] if known else None)

    def cut():
        row = made()
        return row is not None and any(m.camera == row[2] and m.frame == row[0] for m in scene.timeline_markers)
    found.append(Expected("the shot", "begins with its own camera", True, cut))
    if "seconds" in args:
        found.append(Expected("the shot", "seconds", float(args["seconds"]), lambda: (made()[1] - made()[0] + 1) / filming._rate(), near=1.5 / filming._rate()))
    if "at" in args and args.get("move", 'STAY') in {'STAY', 'ORBIT', 'PUSH_IN', 'PULL_OUT', 'ZOOM', 'VERTIGO'}:
        def seen():
            first, last, camera = made()
            keep, there = scene.frame_current, True
            for frame in (first, last):
                scene.frame_set(frame)
                spot = world_to_camera_view(scene, camera, Vector(args["at"]))
                there = there and spot.z > 0 and 0 <= spot.x <= 1 and 0 <= spot.y <= 1
            scene.frame_set(keep)
            return there
        found.append(Expected("the shot", "shows the point", True, seen))
    return found


def _wanted_effect(args):
    """What an effect has to be in the end: at its frame, and really to be seen there."""
    scene, found = bpy.context.scene, []

    def row():
        return next((r for r in reversed(effects.known()) if r["kind"] == args["kind"]), None)
    if "first_frame" in args:
        found.append(Expected("the effect", "begins at frame", float(args["first_frame"]), lambda: row()["first"] if row() else None, near=0.51))
    if args["kind"] == 'SHATTER' and args.get("names"):
        def broken(name, after):
            keep = scene.frame_current
            try:
                scene.frame_set(int(row()["first"]) + after)
                whole = not _obj(name).hide_render
                pieces = any(breaking.TAG in o and o[breaking.TAG] == name and not o.hide_render for o in bpy.data.objects)
                return "whole" if whole and not pieces else "in pieces" if pieces and not whole else "both at once" if pieces else "gone"
            finally:
                scene.frame_set(keep)
        for name in args["names"][:6]:
            found.append(Expected(name, "is before it breaks", "whole", lambda name=name: broken(name, 0)))
            found.append(Expected(name, "is after it broke", "in pieces", lambda name=name: broken(name, 1)))
    elif args["kind"] in {'DISSOLVE', 'APPEAR', 'HOLOGRAM'} and args.get("names"):
        found.append(Expected(args["names"][0], "has the effect", True, lambda: any("aratasi_effect_on" in o for o in (_obj(args["names"][0]), *_obj(args["names"][0]).children_recursive))))
    return found


def _wanted_sound(name, args):
    """What a sound has to be in the end: at its frame, as long as asked for, and really heard in the finished mix."""
    from . import mixing, sounds
    found = []

    def row():
        return mixing.named(mixing.latest)
    if "first_frame" in args and args.get("kind") not in sounds.FOLLOWS and not args.get("when"):
        found.append(Expected("the sound", "begins at frame", float(args["first_frame"]), lambda: row()[1]["first"], near=0.51))
    if "seconds" in args and name == "add_music" and args.get("mood"):
        def as_long():  # Where the film ends before that, the music has to end with it.
            how, scene = row()[1], bpy.context.scene
            return float(args["seconds"]) if how.get("whole") and abs(how["seconds"] - (scene.frame_end + 1 - scene.frame_start) / mixing.rate()) < 0.1 else how["seconds"]
        found.append(Expected("the music", "seconds", float(args["seconds"]), as_long, near=0.1))

    def heard():
        strip, how = row()
        return not strip.mute and how["volume"] > 0 and strip.frame_final_start <= bpy.context.scene.frame_end
    if args.get("volume", 100) > 0:
        found.append(Expected("the sound", "is heard in the film", True, heard))
    return found


def _turned(name):
    obj = bpy.context.scene.objects.get(name)
    return obj is not None and any(abs(a) > 1e-4 for a in obj.matrix_world.to_euler())


def _plain(value, many):
    return list(value)[:many] if hasattr(value, "__len__") and not isinstance(value, str) else value


def _wanted_end(name, args):
    """Where somebody who walks, or something that travels, has to be in the end."""
    thing = args["name"]
    if name == "act":
        ways = [args["to"]] if "to" in args else list(args.get("path") or ())[-1:]
        if args.get("motion") not in {'WALK', 'RUN'} or not ways:
            return []
    else:
        ways = list(args.get("path") or ())[-1:]
        if args.get("loop") or not ways:
            return []

    def at_last(axis):
        obj = _obj(thing)
        rig = skeleton.mover(obj)
        frame = acting.last_frame(rig) if rig is not None and name == "act" else motion.pose_frames(obj)[-1]
        # The place of a figure is between its feet, and that is below its hips.
        return _at_frame(thing, frame, (lambda _o: _middle_of(rig)[axis]) if rig is not None and name == "act" else
                         (lambda o: o.matrix_world.translation[axis]))
    axes = 3 if name == "travel" and args.get("ground") is False else 2
    near = 0.12 if name == "act" else None
    return [Expected(thing, "{:s} at the end".format("xyz"[i]), float(ways[0][i]), lambda i=i: at_last(i), near=near) for i in range(axes)]


def _middle_of(rig):
    """Where a figure stands: a person between the feet, an animal between its fore and hind legs."""
    if skeleton.BEAST in rig:
        front, back = (rig.pose.bones[name].head for name in ("neck bone", "pelvis bone"))
        from . import beasts
        beast = beasts.Beast(rig)
        ahead = (front - back).xy.normalized()  # At rest its middle is where its forms have y 0.
        return rig.matrix_world @ Vector((*(back.xy + ahead * beast.back), 0))
    return rig.matrix_world @ rig.pose.bones["hips"].head


def _wanted_movement(args, before):
    thing, found = args["name"], []
    scene = bpy.context.scene
    if "motion" in args:
        found.append(Expected(thing, "moves", True, lambda: len(motion.pose_frames(_obj(thing))) > 1))
        if "seconds" in args:
            rate = scene.render.fps / scene.render.fps_base

            def lasts():
                frames = motion.pose_frames(_obj(thing))
                return (frames[-1] - frames[0]) / rate
            # Two poses never share a frame, so that something short can take a little longer.
            found.append(Expected(thing, "seconds of movement", float(args["seconds"]), lasts, near=1.5 / rate + 0.05 * args["seconds"]))
    for pose in args.get("poses") or () if "motion" not in args else ():
        frame = int(pose["frame"])
        for key, read in (("location", lambda o: o.matrix_world.translation), ("size", lambda o: o.dimensions)):
            if key in pose:
                for i, axis in enumerate("xyz" if key == "location" else ("width", "depth", "height")):
                    if key == "location" or pose[key][i] > 0:
                        found.append(Expected(thing, "{:s} at frame {:d}".format(axis, frame), float(pose[key][i]), lambda i=i, frame=frame, read=read:
                                              _at_frame(thing, frame, lambda o: read(o)[i])))
    for other in args.get("together") or ():
        if other != thing:
            found.append(Expected(other, "is tied to", thing, lambda other=other: _obj(other).parent.name))
    return found


# Steps that are about the things they name and no others. The rest may rightly change whatever they like.
_ABOUT_ONE = {"repeat", "add_object", "create_mesh", "create_surface", "update_object", "place", "add_modifier", "delete_objects", "set_material", "use_textures", "weather", "add_label", "bake_textures",
              "add_light", "animate", "move_vertices", "edit_part", "sculpt", "follow_model", "name_part", "set_render"}
MAKES = {"add_object", "create_mesh", "create_surface"}
# Steps whose whole point is a change that can be measured.
_MUST_CHANGE = {"move_vertices", "edit_part"}


class Watch:
    """Measures around one step."""

    def __init__(self, name, args):
        self.name, self.args = name, args
        desk.now().along.clear()
        self.instead = ""  # The name of a thing that took the place of an earlier one.
        self.before, self.setting = snapshot(), _setting()
        self.frame = bpy.context.scene.frame_current

    def _after(self):
        obj = bpy.context.scene.objects.get(str(self.args.get("new_name") or self.args.get("name", "")))
        if self.name == "update_object" and obj is not None and motion.pose_frames(obj):
            # Its movement decides again as soon as the time changes, so let it, and see what is left of the change.
            bpy.context.scene.frame_set(bpy.context.scene.frame_current)
        return snapshot()

    def _changes(self, after):
        same_time = bpy.context.scene.frame_current == self.frame
        renamed = {self.args.get("new_name"): self.args.get("name")} if self.args.get("new_name") else {}
        lines, strays, alike = [], [], []
        named = {str(n) for key in ("name", "new_name", "object") for n in [self.args.get(key)] if n}
        named.update(str(n) for key in ("names", "together", "against", "wheels") for n in self.args.get(key) or ())
        # Copies share their shape and material: what is done to one is done to all of them.
        objects = bpy.context.scene.objects
        shared = {objects[n].data for n in named if n in objects and objects[n].data is not None}
        for name, item in after.items():
            old = self.before.get(renamed.get(name, name))
            if old is None:
                lines.append("{:s}: {:s}".format(one_line(name), _new(item)))
                continue
            parts = _altered(old, item, same_time)
            if not parts:
                continue
            line = "{:s}: {:s}".format(one_line(name), "; ".join(parts))
            led = name in named or item["tied"] in named or bool({p for p in _parents(name)} & named)
            if not led and (old["mark"] != item["mark"] or not moved(old, item)) and name in objects and objects[name].data in shared:
                alike.append(name)
                continue
            if name in desk.now().along:
                led = True
            if self.name == "repeat":  # New copies get the names of those they take the place of.
                led = led or re.sub(r"\.\d{3,}$", "", name) in named | desk.now().along
            if not led and self.name in _ABOUT_ONE:
                strays.append(line)
            else:
                lines.append(line + ("" if led or not named else " (this step did not name it)"))
        if alike:
            lines.append("the same for {:s}, which {:s} the shape or material".format(
                one_line(alike[0]) if len(alike) == 1 else "{:d} copies, {:s} to {:s}".format(len(alike), one_line(alike[0]), one_line(alike[-1])),
                "shares" if len(alike) == 1 else "share"))
        lines += ["{:s}: gone".format(one_line(name)) for name in self.before
                  if name not in after and name not in renamed.values()]
        now = _setting()
        lines += ["{:s}: {:s} -> {:s}".format(key, _show(self.setting[key]), _show(now[key])) for key in now if now[key] != self.setting[key]]
        return lines, strays

    def report(self, *, failed=False):
        """What to add to the result of the step."""
        desk.now().last.clear()
        after = self._after()
        lines, strays = self._changes(after)
        lines = _condensed(lines)
        told = lines[:_LINES] + (["and {:d} more".format(len(lines) - _LINES)] if len(lines) > _LINES else [])
        if failed:
            for line in strays:
                told.append(line)
            return "MEASURED: " + ("before it failed, this had changed already:\n- " + "\n- ".join(told) if told else "nothing was changed.")
        new = self.instead or next((n for n in after if n not in self.before and n != self.args.get("new_name")), "")
        desk.now().made.difference_update(n for n in self.before if n not in after)
        desk.now().made.update(n for n in after if n not in self.before)
        wanted = _wanted(self.name, self.args, self.before, new) + written(self.args.get("expect"))
        wrong = compare(wanted)
        touched = [n for n in after if n not in self.before or moved(self.before[n], after[n]) or self.before[n]["mark"] != after[n]["mark"]]
        for name in touched:
            holder = desk.holder(name)
            if holder is not None and name in self.before and not after[name]["led"]:
                wrong.append("{:s} is being worked on by the other assistant{:s}. Leave it to that one, and undo what you did to it".format(
                    one_line(name), " (" + one_line(holder.title) + ")" if holder.title else ""))
        desk.touched(touched)
        wrong += ["{:s}. This step was not about it".format(line) for line in strays[:_LINES]]
        if self.name in _MUST_CHANGE and not lines:
            wrong.append("{:s}: expected another shape, measured no change".format(one_line(self.args.get("name", ""))))
        desk.now().last.extend(wrong)
        if wrong and self.name == "update_object" and after.get(self.args["name"], {}).get("poses"):
            wrong.append("{:s} has a movement, which decides where it is. Change its poses with animate instead".format(
                one_line(self.args["name"])))
        text = "MEASURED{:s}: ".format(", all {:d} values as expected".format(len(wanted)) if wanted and not wrong else "")
        text += "\n- " + "\n- ".join(told) if told else \
            "it is in the film; no object was changed." if self.name in {"speak", "add_sound", "add_music", "effect", "picture_effect", "real_film"} else \
            "no object changed its place, size, shape, material, modifiers or movement."
        same = [n for n in after if n in self.before and moved(self.before[n], after[n])]
        for name, other, gap in lost_footing(self.before, after, same)[:6]:
            text += "\nNOTE: {:s} stood on {:s} and is now {:.3g} m {:s} it. If it still belongs there, move it by {:+.3g} in z.".format(
                one_line(name), one_line(other), abs(gap), "above" if gap > 0 else "below the top of", -gap)
        from . import plan
        differs, as_planned = plan.beside(touched)
        if as_planned:
            text += "\nPLAN: as planned: " + ", ".join(one_line(n) for n in as_planned)
        if differs:
            text += "\nPLAN: not as planned. Correct it, or change the plan if this is better:\n- " + "\n- ".join(differs[:_LINES])
            desk.now().last.extend(d for d in differs if d not in wrong)
        if desk.now().plan is None and self.name in MAKES and not getattr(desk.now(), "reminded", False):
            desk.now().reminded = True
            text += "\nNOTE: there is no plan yet. Decide the size of every part in metres now and write it down with plan, so that the " \
                "work can be measured against it."
        if wrong:
            text += "\nDEVIATION from what was asked for. Put it right before you go on, or say why it is right as it is:\n- " + \
                "\n- ".join(wrong[:_LINES])
        return text


def _condensed(lines):
    """New things that are alike are told once: which they are, and not each of hundreds."""
    alike, kept = {}, []
    for line in lines:
        match = re.match(r"(.+)\.\d{3,}: new, (size \[[^\]]*\])", line)
        if match is None:
            kept.append(line)
            continue
        group = alike.setdefault((match[1], match[2]), [])
        group.append(line)
        if len(group) <= 2:
            kept.append(line)
    for (name, size), group in alike.items():
        if len(group) > 2:
            kept.insert(kept.index(group[1]) + 1, "and {:d} more like {:s}, all new, {:s}, to {:s}".format(len(group) - 2, name, size, group[-1]))
    return kept


def _parents(name):
    obj = bpy.context.scene.objects.get(name)
    while obj is not None and obj.parent is not None:
        obj = obj.parent
        yield obj.name


def compare(wanted):
    """Compare expected with measured values. Returns a sentence for each that differs, and remembers it."""
    wrong = []
    for expected in wanted:
        found, right = expected.measured()
        key = expected.thing, expected.quantity
        if right:
            desk.now().deviations.pop(key, None)
        else:
            desk.now().deviations[key] = expected, found
            wrong.append(sentence(expected, found))
    return wrong


def compare_tool(args):
    """The tool ``compare``: values a model expects, beside the measured ones."""
    wanted = written(args["expect"])
    if not wanted:
        raise ToolError("give at least one value to compare")
    for item in args["expect"]:
        quantity(str(item["name"]), item["what"], str(item.get("other", "")))  # Says so if there is no such thing.
    wrong = compare(wanted)
    desk.now().last[:] = wrong
    if not wrong:
        return "MEASURED, all {:d} values as expected".format(len(wanted))
    return "{:d} of {:d} values as expected.\nDEVIATION:\n- {:s}".format(len(wanted) - len(wrong), len(wanted), "\n- ".join(wrong))


def left_open():
    """Deviations nobody has done anything about: they are still exactly as they were found."""
    found = {}
    for key, (expected, then) in list(desk.now().deviations.items()):
        now, right = expected.measured()
        if right or not agree(then, now):
            del desk.now().deviations[key]  # Put right, or changed on purpose since.
        elif now != "missing":
            found["open", *key] = sentence(expected, now)
    return found
