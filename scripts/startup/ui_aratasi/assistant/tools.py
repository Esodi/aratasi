# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What the assistant can do to the scene.

Arguments come from a model, so they are checked before use. Everything here
runs on the main thread. ``run_python`` can do anything a script can, including
deleting files, so the caller must ask the person first: see :func:`needs_approval`.
"""

import base64
import contextlib
import io
import json
import math
import os
import traceback

import bpy
from mathutils import Vector

from .. import doctor, guide, lighting, materials, motion, quality, stages


def _object(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


_TEXT = {"type": "string"}
_NUMBER = {"type": "number"}
_INTEGER = {"type": "integer"}
_VECTOR = {"type": "array", "items": {"type": "number"}, "description": "[x, y, z] in metres, Z is up"}
_DEGREES = {"type": "array", "items": {"type": "number"}, "description": "[x, y, z] rotation in degrees"}
_COLOR = {"type": "string", "description": "#RRGGBB"}


def _choice(*values):
    return {"type": "string", "enum": list(values)}


_SHAPES = ('CUBE', 'SPHERE', 'ICOSPHERE', 'CYLINDER', 'CONE', 'TORUS', 'PLANE', 'EMPTY', 'TEXT')

TOOLS = [
    {"name": "get_scene", "description": (
        "List the objects with position, size and materials, plus camera, lights, frames and render settings. "
        "Call this before changing an existing scene."),
     "parameters": _object({})},
    {"name": "add_object", "description": (
        "Add a basic shape. size is the full width, depth and height in metres. text is used for TEXT."),
     "parameters": _object({
         "shape": _choice(*_SHAPES), "name": _TEXT, "location": _VECTOR, "size": _VECTOR,
         "rotation": _DEGREES, "text": _TEXT}, ["shape"])},
    {"name": "create_mesh", "description": (
        "Build a custom mesh. vertices is a list of [x, y, z]; faces is a list of vertex index lists, "
        "counter-clockwise seen from outside. Use it for shapes the basic ones cannot make."),
     "parameters": _object({
         "name": _TEXT, "location": _VECTOR, "smooth": {"type": "boolean"},
         "vertices": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
         "faces": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}}},
         ["name", "vertices", "faces"])},
    {"name": "update_object", "description": "Move, turn, resize, rename or hide one object.",
     "parameters": _object({
         "name": _TEXT, "new_name": _TEXT, "location": _VECTOR, "rotation": _DEGREES, "size": _VECTOR,
         "visible": {"type": "boolean"}}, ["name"])},
    {"name": "add_modifier", "description": (
        "BEVEL (amount in metres, segments), SUBSURF (levels 1-3), MIRROR (axis), ARRAY (count, offset), "
        "SOLIDIFY (amount)."),
     "parameters": _object({
         "name": _TEXT, "kind": _choice('BEVEL', 'SUBSURF', 'MIRROR', 'ARRAY', 'SOLIDIFY'), "amount": _NUMBER,
         "segments": _INTEGER, "levels": _INTEGER, "count": _INTEGER, "offset": _VECTOR,
         "axis": _choice('X', 'Y', 'Z')}, ["name", "kind"])},
    {"name": "delete_objects", "description": "Remove objects from the scene.",
     "parameters": _object({"names": {"type": "array", "items": _TEXT}}, ["names"])},
    {"name": "set_material", "description": (
        "Give objects a material: either a preset, or a colour with roughness (0 glossy to 1 matte) "
        "and metallic (0 or 1)."),
     "parameters": _object({
         "names": {"type": "array", "items": _TEXT}, "preset": _choice(*materials.PRESETS),
         "color": _COLOR, "roughness": _NUMBER, "metallic": _NUMBER, "glow": _NUMBER}, ["names"])},
    {"name": "set_lighting", "description": (
        "Replace the assistant's and presets' lights with a ready setup. brightness is a percentage, 100 normal."),
     "parameters": _object({"preset": _choice('SOFT', 'WINDOW', 'EVENING'), "brightness": _NUMBER}, ["preset"])},
    {"name": "add_light", "description": "Add one lamp. power in watts (SUN: strength, about 1 to 5).",
     "parameters": _object({
         "kind": _choice('POINT', 'SUN', 'AREA', 'SPOT'), "name": _TEXT, "location": _VECTOR,
         "look_at": _VECTOR, "power": _NUMBER, "color": _COLOR, "size": _NUMBER}, ["kind", "location"])},
    {"name": "set_camera", "description": (
        "Place the camera. Without location it frames the whole scene from the front right."),
     "parameters": _object({"location": _VECTOR, "look_at": _VECTOR, "lens": _NUMBER})},
    {"name": "animate", "description": (
        "Save poses for one object and choose how it moves between them. Each pose has a frame and any of "
        "location, rotation, size. 24 frames are one second."),
     "parameters": _object({
         "name": _TEXT, "style": _choice('STEADY', 'SMOOTH', 'BOUNCY'),
         "poses": {"type": "array", "items": _object({
             "frame": _INTEGER, "location": _VECTOR, "rotation": _DEGREES, "size": _VECTOR}, ["frame"])},
         "first_frame": _INTEGER, "last_frame": _INTEGER}, ["name", "poses"])},
    {"name": "set_render", "description": "Choose render quality and picture size in pixels.",
     "parameters": _object({
         "quality": _choice('DRAFT', 'GOOD', 'BEST'), "width": _INTEGER, "height": _INTEGER})},
    {"name": "look", "description": (
        "Render a small quick preview through the camera and return the picture, to check your work. "
        "Adds a camera if there is none.")},
    {"name": "check_scene", "description": "Run the health check: what is wrong or slow, in words."},
    {"name": "run_python", "description": (
        "Run Python with the bpy module for anything the other tools cannot do (modifiers, nodes, rigs, "
        "batch changes). The person must approve each script, so explain what it does in `why`. "
        "Printed output is returned."),
     "parameters": _object({"code": _TEXT, "why": _TEXT}, ["code", "why"])},
]
for _tool in TOOLS:
    _tool.setdefault("parameters", _object({}))

_BY_NAME = {tool["name"]: tool for tool in TOOLS}

# Tools that only read; everything else is preceded by a checkpoint.
READ_ONLY = {"get_scene", "check_scene", "look"}


def needs_approval(name, ask_first):
    """Scripts always need a yes. ``ask_first`` extends that to every change."""
    return name == "run_python" or (ask_first and name not in READ_ONLY)


class ToolError(Exception):
    pass


def _coerce(value, schema):
    """Small models often send numbers and lists as text: read those, then validate as usual."""
    kind = schema.get("type")
    if isinstance(value, str) and kind in {"array", "object", "number", "integer", "boolean"}:
        try:
            value = json.loads(value)
        except ValueError:
            return value
    if kind == "object" and isinstance(value, dict):
        properties = schema.get("properties", {})
        return {key: _coerce(item, properties.get(key, {})) for key, item in value.items()}
    if kind == "array" and isinstance(value, list) and "items" in schema:
        return [_coerce(item, schema["items"]) for item in value]
    return value


def _validate(value, schema, path):
    kind = schema.get("type")
    checks = {
        "object": dict, "array": list, "string": str, "boolean": bool,
        "number": (int, float), "integer": (int, float),
    }
    if kind and not isinstance(value, checks[kind]):
        raise ToolError("{:s} must be {:s}".format(path, kind))
    if kind in {"number", "integer"}:
        if isinstance(value, bool) or not math.isfinite(value):
            raise ToolError("{:s} must be a finite number".format(path))
        if kind == "integer" and value != int(value):
            raise ToolError("{:s} must be a whole number".format(path))
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError("{:s} must be one of {:s}".format(path, ", ".join(schema["enum"])))
    if kind == "object":
        properties = schema.get("properties", {})
        for key in schema.get("required", ()):
            if key not in value:
                raise ToolError("{:s} is missing".format(key))
        for key, item in value.items():
            _validate(item, properties[key], key)
    elif kind == "array" and "items" in schema:
        for index, item in enumerate(value):
            _validate(item, schema["items"], "{:s}[{:d}]".format(path, index))


def _vector(value, path):
    if len(value) != 3:
        raise ToolError("{:s} needs three numbers".format(path))
    return Vector(value)


def _find(name):
    obj = bpy.context.scene.objects.get(name)
    if obj is None:
        names = ", ".join(o.name for o in bpy.context.scene.objects) or "nothing"
        raise ToolError("there is no object called {!r}; the scene has: {:s}".format(name, names))
    return obj


def _rounded(vector):
    return [round(v, 3) for v in vector]


def _get_scene(_args):
    scene = bpy.context.scene
    lines = []
    for obj in list(scene.objects)[:200]:
        line = "{:s} [{:s}] at {!s} size {!s}".format(
            obj.name, obj.type, _rounded(obj.location), _rounded(obj.dimensions))
        if any(abs(a) > 1e-4 for a in obj.rotation_euler):
            line += " rotation {!s}".format([round(math.degrees(a), 1) for a in obj.rotation_euler])
        if obj.type == 'MESH':
            line += ", {:d} points".format(len(obj.data.vertices))
            mats = [s.material.name for s in obj.material_slots if s.material]
            if mats:
                line += ", material " + "/".join(mats)
        if obj.type == 'LIGHT':
            line += ", {:s} power {:.0f}".format(obj.data.type, obj.data.energy)
        if obj.modifiers:
            line += ", modifiers " + "/".join(m.type for m in obj.modifiers)
        if motion.pose_frames(obj):
            line += ", poses at frames {!s}".format(motion.pose_frames(obj)[:40])
        lines.append(line)
    if len(scene.objects) > 200:
        lines.append("... and {:d} more".format(len(scene.objects) - 200))
    lines.append("camera: {:s}".format(scene.camera.name if scene.camera else "none"))
    lines.append("frames {:d} to {:d} at {:d} per second".format(
        scene.frame_start, scene.frame_end, scene.render.fps))
    lines.append("render: {:s} {:d}x{:d} at {:d}%".format(
        scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
        scene.render.resolution_percentage))
    return "\n".join(lines)


def _new_object(name, data, location):
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    stages.make_active(bpy.context, obj)
    return obj


def _resize(obj, size):
    size = _vector(size, "size")
    bpy.context.view_layer.update()
    current = obj.dimensions
    obj.scale = [s * (t / c) if c > 1e-6 and t > 0 else s for s, t, c in zip(obj.scale, size, current)]


def _add_object(args):
    shape = args["shape"]
    location = _vector(args.get("location", (0, 0, 0)), "location")
    name = args.get("name") or shape.title()
    stages.set_mode('OBJECT')
    if shape == 'EMPTY':
        obj = _new_object(name, None, location)
    elif shape == 'TEXT':
        curve = bpy.data.curves.new(name, 'FONT')
        curve.body = args.get("text", name)
        curve.align_x = 'CENTER'
        obj = _new_object(name, curve, location)
    elif shape == 'CUBE':
        obj = _new_object(name, guide.box_mesh(name, [((0, 0, 0), (1, 1, 1))]), location)
    else:
        operator = {
            'SPHERE': lambda: bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.5),
            'ICOSPHERE': lambda: bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=0.5),
            'CYLINDER': lambda: bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.5, depth=1.0),
            'CONE': lambda: bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.5, depth=1.0),
            'TORUS': lambda: bpy.ops.mesh.primitive_torus_add(major_radius=0.375, minor_radius=0.125),
            'PLANE': lambda: bpy.ops.mesh.primitive_plane_add(size=1.0),
        }[shape]
        operator()
        obj = bpy.context.view_layer.objects.active
        obj.name = name
        obj.location = location
        if shape in {'SPHERE', 'ICOSPHERE', 'TORUS'}:
            bpy.ops.object.shade_smooth()
    if "size" in args:
        _resize(obj, args["size"])
    if "rotation" in args:
        obj.rotation_euler = [math.radians(a) for a in _vector(args["rotation"], "rotation")]
    return "added {:s}".format(obj.name)


def _create_mesh(args):
    vertices = args["vertices"]
    faces = args["faces"]
    if not vertices or len(vertices) > 200_000 or len(faces) > 200_000:
        raise ToolError("a mesh needs 1 to 200000 vertices and at most 200000 faces")
    points = [_vector(v, "vertex") for v in vertices]
    for face in faces:
        if len(face) < 3 or len(set(face)) != len(face) or any(not 0 <= i < len(points) for i in face):
            raise ToolError("face {!s} is not valid for {:d} vertices".format(face, len(points)))
    mesh = bpy.data.meshes.new(args["name"])
    mesh.from_pydata(points, [], [[int(i) for i in f] for f in faces])
    mesh.validate()
    if args.get("smooth"):
        mesh.shade_smooth()
    mesh.update()
    stages.set_mode('OBJECT')
    obj = _new_object(args["name"], mesh, _vector(args.get("location", (0, 0, 0)), "location"))
    return "added {:s} with {:d} points and {:d} faces".format(obj.name, len(mesh.vertices), len(mesh.polygons))


def _update_object(args):
    obj = _find(args["name"])
    stages.set_mode('OBJECT')
    if "location" in args:
        obj.location = _vector(args["location"], "location")
    if "rotation" in args:
        obj.rotation_mode = 'XYZ'
        obj.rotation_euler = [math.radians(a) for a in _vector(args["rotation"], "rotation")]
    if "size" in args:
        _resize(obj, args["size"])
    if "visible" in args:
        obj.hide_set(not args["visible"])
        obj.hide_render = not args["visible"]
    if args.get("new_name"):
        obj.name = args["new_name"]
    return "updated {:s}".format(obj.name)


def _add_modifier(args):
    obj = _find(args["name"])
    kind = args["kind"]
    modifier = obj.modifiers.new(kind.title(), kind)
    if modifier is None:
        raise ToolError("{:s} cannot take that modifier".format(obj.name))
    if kind == 'BEVEL':
        modifier.width = max(args.get("amount", 0.01), 0.0)
        modifier.segments = min(max(int(args.get("segments", 3)), 1), 10)
    elif kind == 'SUBSURF':
        modifier.levels = modifier.render_levels = min(max(int(args.get("levels", 2)), 1), 3)
    elif kind == 'MIRROR':
        axis = "XYZ".index(args.get("axis", 'X'))
        modifier.use_axis = [i == axis for i in range(3)]
    elif kind == 'ARRAY':
        modifier.count = min(max(int(args.get("count", 2)), 1), 200)
        if "offset" in args:
            modifier.use_relative_offset = False
            modifier.use_constant_offset = True
            modifier.constant_offset_displace = _vector(args["offset"], "offset")
    elif kind == 'SOLIDIFY':
        modifier.thickness = args.get("amount", 0.02)
    return "added {:s} to {:s}".format(kind.lower(), obj.name)


def _delete_objects(args):
    objects = [_find(name) for name in args["names"]]
    stages.set_mode('OBJECT')
    for obj in objects:
        bpy.data.objects.remove(obj)
    return "removed {:d}".format(len(objects))


def _set_material(args):
    objects = [_find(name) for name in args["names"]]
    if "preset" in args:
        material = materials.preset(args["preset"])
    elif "color" in args:
        color = materials.hex_color(args["color"])
        material = materials.create(
            "Colour " + args["color"], color, args.get("roughness", 0.5), args.get("metallic", 0.0))
        glow = args.get("glow", 0.0)
        if glow > 0:
            node = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
            node.inputs["Emission Color"].default_value = color
            node.inputs["Emission Strength"].default_value = glow
    else:
        raise ToolError("give a preset or a color")
    for obj in objects:
        materials.assign(obj, material)
    return "material {:s} on {:d} objects".format(material.name, len(objects))


def _set_lighting(args):
    lighting.apply_preset(bpy.context, args["preset"])
    scene = bpy.context.scene
    settings = scene.aratasi
    settings.light_preset = args["preset"]
    if "brightness" in args:
        settings.brightness = args["brightness"]
    return "lights set"


def _add_light(args):
    kind = args["kind"]
    name = args.get("name") or kind.title() + " light"
    data = bpy.data.lights.new(name, kind)
    data.energy = args.get("power", {'SUN': 3.0, 'AREA': 100.0, 'POINT': 100.0, 'SPOT': 200.0}[kind])
    if "color" in args:
        data.color = materials.hex_color(args["color"])[:3]
    if "size" in args:
        if kind == 'AREA':
            data.size = args["size"]
        elif kind != 'SUN':
            data.shadow_soft_size = args["size"]
    stages.set_mode('OBJECT')
    obj = _new_object(name, data, _vector(args["location"], "location"))
    target = _vector(args.get("look_at", (0, 0, 0)), "look_at")
    obj.rotation_euler = (target - obj.location).to_track_quat('-Z', 'Y').to_euler()
    return "added {:s}".format(obj.name)


def _set_camera(args):
    context = bpy.context
    camera = lighting.add_framing_camera(context)
    if "location" in args:
        camera.location = _vector(args["location"], "location")
        center, _radius = lighting.scene_bounds(context.scene, context.view_layer)
        target = _vector(args["look_at"], "look_at") if "look_at" in args else center
        camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
    if "lens" in args:
        camera.data.lens = min(max(args["lens"], 8.0), 300.0)
    return "camera at {!s}".format(_rounded(camera.location))


def _animate(args):
    obj = _find(args["name"])
    stages.set_mode('OBJECT')
    obj.rotation_mode = 'XYZ'
    context = bpy.context
    for pose in args["poses"]:
        if "location" in pose:
            obj.location = _vector(pose["location"], "location")
        if "rotation" in pose:
            obj.rotation_euler = [math.radians(a) for a in _vector(pose["rotation"], "rotation")]
        if "size" in pose:
            _resize(obj, pose["size"])
        motion.save_pose(obj, int(pose["frame"]))
    if "style" in args:
        motion.set_style(obj, args["style"])
    scene = context.scene
    frames = motion.pose_frames(obj)
    scene.frame_start = int(args.get("first_frame", min(scene.frame_start, frames[0] if frames else 1)))
    if frames:
        scene.frame_end = int(args.get("last_frame", max(frames)))
    scene.frame_set(scene.frame_start)
    return "{:s} has poses at frames {!s}".format(obj.name, frames)


def _set_render(args):
    scene = bpy.context.scene
    if "quality" in args:
        quality.apply(scene, args["quality"])
    for key, attribute in (("width", "resolution_x"), ("height", "resolution_y")):
        if key in args:
            setattr(scene.render, attribute, min(max(int(args[key]), 16), 8192))
    return "render {:d}x{:d}".format(scene.render.resolution_x, scene.render.resolution_y)


def _look(_args):
    """A small, quick render. Render settings are put back afterwards."""
    context = bpy.context
    scene = context.scene
    if scene.camera is None:
        lighting.add_framing_camera(context)
    render = scene.render
    path = os.path.join(bpy.app.tempdir, "assistant_look.png")
    saved_render = {name: getattr(render, name) for name in ("engine", "resolution_percentage", "filepath")}
    saved_format = render.image_settings.file_format
    try:
        render.engine = 'BLENDER_EEVEE'
        render.resolution_percentage = max(1, min(100, round(64000 / max(render.resolution_x, 1))))
        render.image_settings.file_format = 'PNG'
        render.filepath = path
        bpy.ops.render.render(write_still=True)
    finally:
        for name, value in saved_render.items():
            setattr(render, name, value)
        render.image_settings.file_format = saved_format
    with open(path, "rb") as handle:
        data = base64.b64encode(handle.read()).decode("ascii")
    return "picture through the camera", data


def _check_scene(_args):
    doctor.scan(bpy.context)
    if not doctor.issues:
        return "nothing to fix"
    return "\n".join(issue.text for issue in doctor.issues)


def _run_python(args):
    output = io.StringIO()
    namespace = {"bpy": bpy, "__name__": "assistant_script"}
    with contextlib.redirect_stdout(output):
        try:
            exec(compile(args["code"], "<assistant script>", "exec"), namespace)
        except BaseException:  # A script must not take the program down, not even with sys.exit.
            lines = traceback.format_exc().splitlines()
            raise ToolError("\n".join(lines[-6:])) from None
    return output.getvalue()[-6000:] or "script ran, it printed nothing"


_RUN = {
    "get_scene": _get_scene, "add_object": _add_object, "create_mesh": _create_mesh,
    "update_object": _update_object, "add_modifier": _add_modifier, "delete_objects": _delete_objects,
    "set_material": _set_material, "set_lighting": _set_lighting, "add_light": _add_light,
    "set_camera": _set_camera, "animate": _animate, "set_render": _set_render, "look": _look,
    "check_scene": _check_scene, "run_python": _run_python,
}


def run(name, arguments):
    """``(text, image or None, is_error)`` for one call."""
    tool = _BY_NAME.get(name)
    if tool is None:
        return "there is no tool called {!r}".format(name), None, True
    try:
        arguments = _coerce(arguments, tool["parameters"])
        ignored = []
        if isinstance(arguments, dict):
            known = tool["parameters"].get("properties", {})
            ignored = sorted(key for key in arguments if key not in known)
            arguments = {key: value for key, value in arguments.items() if key in known}
        _validate(arguments, tool["parameters"], "arguments")
        # Sizes and positions of just-changed objects are stale until this.
        bpy.context.view_layer.update()
        result = _RUN[name](arguments)
    except ToolError as ex:
        return str(ex), None, True
    except Exception as ex:
        traceback.print_exc()
        return "{:s}: {!s}".format(type(ex).__name__, ex), None, True
    text, image = result if isinstance(result, tuple) else (result, None)
    if ignored:
        text += " (this tool has no {:s}, ignored)".format(", ".join(ignored))
    return text, image, False


def describe(name, arguments):
    """One line for the transcript."""
    target = arguments.get("name") or ", ".join(map(str, arguments.get("names", [])))
    words = {
        "get_scene": "Looking at the scene", "add_object": "Adding " + str(arguments.get("shape", "")).lower(),
        "create_mesh": "Building a shape", "update_object": "Changing", "add_modifier": "Refining",
        "delete_objects": "Removing", "set_material": "Choosing a material for", "set_lighting": "Lighting the scene",
        "add_light": "Adding a lamp", "set_camera": "Placing the camera", "animate": "Animating",
        "set_render": "Setting up the render", "look": "Taking a look", "check_scene": "Checking the scene",
        "run_python": "Running a script",
    }.get(name, name)
    return (words + " " + str(target)).strip() if target else words
