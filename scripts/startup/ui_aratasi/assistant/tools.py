# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What the assistant can do to the scene.

Arguments come from a model, so they are checked before use. Everything here
runs on the main thread. ``run_python`` can do anything a script can, including
deleting files, so the caller must ask the person first: see :func:`needs_approval`.
"""

import contextlib
import io
import json
import math
import traceback

import bpy
from mathutils import Vector

from .. import doctor, guide, lighting, materials, motion, project, quality, stages
from . import commands, feedback, files, maths, meshes, nodes, precision, sculpting, skills, views
from .base import ToolError, find as _find, one_line, rounded as _rounded, vector as _vector

_MAX_POINTS = 4_000_000  # What modifiers may grow one object to.


def _object(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


_TEXT = {"type": "string"}
_NUMBER = {"type": "number"}
_INTEGER = {"type": "integer"}
_THREE = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
_VECTOR = {**_THREE, "description": "[x, y, z] in metres, Z is up"}
_DEGREES = {**_THREE, "description": "[x, y, z] rotation in degrees"}
_COLOR = {"type": "string", "description": "#RRGGBB"}


def _choice(*values):
    return {"type": "string", "enum": list(values)}


def _list(items):
    return {"type": "array", "items": items}


_NAMES = _list(_TEXT)
_POINTS = _list(_THREE)
_ELEMENT = _choice('VERT', 'EDGE', 'FACE')
_FREE = {"type": "object"}  # Arguments that depend on the command or node, checked where they are used.


_SHAPES = ('CUBE', 'SPHERE', 'ICOSPHERE', 'CYLINDER', 'CONE', 'TORUS', 'PLANE', 'EMPTY', 'TEXT')

# For steps whose result cannot be worked out from what they are given.
_EXPECT = {
    **_list(_object({
        "name": _TEXT, "what": _choice(*feedback.QUANTITIES), "value": _NUMBER, "other": _TEXT, "tolerance": _NUMBER},
        ["name", "what", "value"])),
    "description": "What you expect to measure afterwards. aratasi compares and tells you every DEVIATION"}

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
    {"name": "update_object", "description": (
        "Move, turn, resize, rename or hide one object. location, rotation and size set new values; move_by, "
        "rotate_by and scale_by change the present ones, which is what a request like 'a bit taller' needs. A "
        "resized object keeps standing where it is: keep says whether its BOTTOM (default), CENTER or TOP stays. The "
        "result gives each value before and after."),
     "parameters": _object({
         "name": _TEXT, "new_name": _TEXT, "location": _VECTOR, "rotation": _DEGREES, "size": _VECTOR,
         "move_by": {**_THREE, "description": "[x, y, z] metres to move by"},
         "rotate_by": {**_THREE, "description": "[x, y, z] degrees to turn by"},
         "scale_by": {**_THREE, "description": "[x, y, z] factors, 1 keeps that direction as it is"},
         "keep": _choice('BOTTOM', 'CENTER', 'TOP'), "visible": {"type": "boolean"}}, ["name"])},
    {"name": "measure", "description": (
        "Exact measurements. name: size, corners, centre, area and volume. With other as well: the gap or overlap "
        "between the two along each axis and between their surfaces. points: distances along them, and the angle "
        "if there are three."),
     "parameters": _object({"name": _TEXT, "other": _TEXT, "points": _POINTS})},
    {"name": "compare", "description": (
        "Compare values you expect with the measured ones, all at once. Each has the name of an object, what (x, y, z of its "
        "location; width, depth, height; bottom, top, left, right, front, back in the scene; points, faces; or gap to other, "
        "below 0 if they overlap) and the value in metres. Answers with every DEVIATION."),
     "parameters": _object({"expect": _EXPECT}, ["expect"])},
    {"name": "calculate", "description": (
        "Work out sums exactly, such as '0.45/2 - 0.012' or 'radians(15)*0.3'. values names numbers the formulas "
        "may use. Use it instead of doing arithmetic yourself."),
     "parameters": _object({"formulas": _list(_TEXT), "values": _FREE}, ["formulas"])},
    {"name": "place", "description": (
        "Put an object exactly: for each of x, y and z given, its MIN, CENTER or MAX side (mine) goes to the MIN, "
        "CENTER or MAX side of the object in against (theirs), plus offset. Without against, to the coordinate in "
        "offset. Standing a cup on a table: z mine MIN theirs MAX; x and y CENTER on CENTER."),
     "parameters": _object({
         "name": _TEXT, "against": _TEXT,
         **{axis: _object({"mine": _choice('MIN', 'CENTER', 'MAX'), "theirs": _choice('MIN', 'CENTER', 'MAX'),
                           "offset": _NUMBER}) for axis in "xyz"}}, ["name"])},
    {"name": "create_surface", "description": (
        "Build a mathematically exact surface. Either profile, [radius, height] pairs turned around the Z axis "
        "(cups, vases, legs, wheels, anything round), with segments and optionally angle; or x, y and z as formulas "
        "in u and v with their ranges and steps (spirals, shells, waves, terrain); close_u and close_v join an edge "
        "to the opposite one."),
     "parameters": _object({
         "name": _TEXT, "location": _VECTOR, "smooth": {"type": "boolean"},
         "profile": _list(_list(_NUMBER)), "segments": _INTEGER, "angle": _NUMBER,
         "x": _TEXT, "y": _TEXT, "z": _TEXT, "u": _list(_NUMBER), "v": _list(_NUMBER), "u_steps": _INTEGER,
         "v_steps": _INTEGER, "close_u": {"type": "boolean"}, "close_v": {"type": "boolean"}}, ["name"])},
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
        "Make one object that is already in the scene move. For a usual movement give motion, and if asked how many "
        "times and seconds: BOUNCE falls and bounces on what is below, HOP jumps on the spot, SPIN turns around, SWING "
        "goes from side to side, FLOAT rises and sinks, SHAKE trembles, GROW appears. It is sized to the object by "
        "itself; height in metres changes that. For any other movement give poses: each has a frame and any of location, "
        "rotation, size, and style says how it goes between them. 24 frames are one second. Distances must fit the "
        "object: a ball 1 m wide has to move about 1 m to be seen moving. If it is made of several objects, name the one "
        "in the middle and give the names of all the others in together: they are tied to it, stay in place and go along."),
     "parameters": _object({
         "name": _TEXT, "together": _NAMES, "motion": _choice(*motion.READY_MADE), "times": _INTEGER, "seconds": _NUMBER, "height": _NUMBER,
         "style": _choice('STEADY', 'SMOOTH', 'BOUNCY'),
         "poses": {"type": "array", "items": _object({
             "frame": _INTEGER, "location": _VECTOR, "rotation": _DEGREES, "size": _VECTOR}, ["frame"])},
         "first_frame": _INTEGER, "last_frame": _INTEGER}, ["name"])},
    {"name": "set_render", "description": "Choose render quality and picture size in pixels.",
     "parameters": _object({
         "quality": _choice('DRAFT', 'GOOD', 'BEST'), "width": _INTEGER, "height": _INTEGER})},
    {"name": "look", "description": (
        "Get a picture to judge the work by. view CAMERA is what will be rendered; FRONT, RIGHT, TOP and the rest "
        "are straight-on views without perspective; REFERENCE is the picture the person attached. style SOLID shows "
        "form, RENDERED shows materials and light, WIREFRAME shows the mesh. focus frames one object; around (a "
        "point) and width (metres across the picture) zoom in on a detail."),
     "parameters": _object({
         "view": _choice(*views.VIEWS), "style": _choice('SOLID', 'RENDERED', 'WIREFRAME'), "focus": _TEXT,
         "around": _THREE, "width": _NUMBER})},
    {"name": "check_scene", "description": (
        "Without name: what is wrong or slow in the scene. With the name of a mesh: its faults (holes, overlaps, "
        "many-sided faces, doubled points, normals) and how symmetrical it is."),
     "parameters": _object({"name": _TEXT})},
    {"name": "find_commands", "description": (
        "Search every command of the program, which is everything its buttons, menus and shortcuts do: modelling, "
        "UVs, rigging, constraints, simulation, baking and more. Give one to three words, such as 'bevel edges'."),
     "parameters": _object({"query": _TEXT}, ["query"])},
    {"name": "command_help", "description": (
        "The arguments of one command, with their choices and defaults, and whether it can run right now. Read this "
        "before using a command you are not sure of."),
     "parameters": _object({"command": _TEXT}, ["command"])},
    {"name": "run_command", "description": (
        "Run any command, such as mesh.inset or object.voxel_remesh. arguments is an object; angles are radians. "
        "object makes that object active first and mode switches it (commands starting mesh. need EDIT, and act on "
        "what is selected). Commands that reach files, add-ons or settings outside the scene ask the person first."),
     "parameters": _object({
         "command": _TEXT, "arguments": _FREE, "object": _TEXT, "expect": _EXPECT,
         "mode": _choice('OBJECT', 'EDIT', 'SCULPT', 'POSE', 'VERTEX_PAINT', 'WEIGHT_PAINT', 'TEXTURE_PAINT')},
         ["command"])},
    {"name": "get_settings", "description": (
        "Read any setting: a whole panel of one thing with its values, such as object.modifiers[\"Bevel\"], "
        "scene.cycles, tool_settings.sculpt, data.materials[\"Oak\"] or object.data. Paths start with data, scene, "
        "object (the active one), tool_settings, view_layer or world."),
     "parameters": _object({"path": _TEXT}, ["path"])},
    {"name": "set_settings", "description": (
        "Change any settings, such as scene.cycles.samples or object.modifiers[\"Bevel\"].width. Pointers take "
        "the name of the thing to point at, colours a list or #RRGGBB, angles radians."),
     "parameters": _object({
         "changes": _list(_object({"path": _TEXT, "value": {}}, ["path", "value"]))}, ["changes"])},
    {"name": "read_mesh", "description": (
        "Exact coordinates of a mesh's points, edges or faces, in scene metres. With points instead, the nearest "
        "place on the surface to each, which way it faces, and on which face: use it to aim sculpt strokes."),
     "parameters": _object({
         "name": _TEXT, "element": _ELEMENT, "selected_only": {"type": "boolean"}, "offset": _INTEGER,
         "limit": _INTEGER, "points": _POINTS}, ["name"])},
    {"name": "select_mesh", "description": (
        "Choose parts of a mesh by description, ready for mesh commands: by the name of a part, facing (within angle degrees), inside a "
        "box (box_min, box_max), near a point within radius, by indices, open boundary, non_manifold, or all. "
        "Conditions combine. grow widens the selection by that many steps."),
     "parameters": _object({
         "name": _TEXT, "element": _ELEMENT, "action": _choice('SET', 'ADD', 'REMOVE'), "all": {"type": "boolean"}, "part": _TEXT,
         "indices": _list(_INTEGER), "facing": _choice("+X", "-X", "+Y", "-Y", "+Z", "-Z"), "angle": _NUMBER,
         "box_min": _THREE, "box_max": _THREE, "near": _THREE, "radius": _NUMBER, "boundary": {"type": "boolean"},
         "non_manifold": {"type": "boolean"}, "grow": _INTEGER}, ["name"])},
    {"name": "move_vertices", "description": (
        "Reshape part of a mesh by exact amounts. The points are indices, or else those now selected. Move them "
        "(by), stretch or shrink them (scale) or turn them (rotate) about pivot, which is their middle if not given, "
        "push them out along their normals (along_normals, metres; below 0 pulls in), or give each its new position "
        "(to, same order as indices). falloff (metres) carries the surface around them along smoothly."),
     "parameters": _object({
         "name": _TEXT, "indices": _list(_INTEGER), "by": _THREE, "scale": _THREE,
         "rotate": {**_THREE, "description": "[x, y, z] degrees"}, "along_normals": _NUMBER, "pivot": _THREE,
         "to": _POINTS, "falloff": _NUMBER, "expect": _EXPECT}, ["name"])},
    {"name": "sculpt", "description": (
        "Sculpt with a real brush. Each stroke is a list of points on the surface, in scene metres; the brush "
        "travels through them. radius is in metres, strength 0 to 1, invert carves instead of building. Grab, Snake "
        "Hook, Pull, Elastic Grab, Thumb and Nudge take hold at the first point and drag to the last. symmetry mirrors the "
        "stroke across the object's own axes."),
     "parameters": _object({
         "name": _TEXT, "brush": _choice(*sculpting.BRUSHES), "radius": _NUMBER, "strength": _NUMBER,
         "strokes": _list(_object({"points": _POINTS}, ["points"])), "invert": {"type": "boolean"},
         "symmetry": _list(_choice('X', 'Y', 'Z')), "pressure": _NUMBER, "expect": _EXPECT}, ["name", "brush", "radius", "strokes"])},
    {"name": "edit_nodes", "description": (
        "Build or adjust the nodes of a material, the world, or an object's geometry nodes: add nodes (type like "
        "ShaderNodeTexNoise), set their inputs and settings, link and remove them. A missing material is created. "
        "With nothing to change it lists the nodes."),
     "parameters": _object({
         "target": _choice('MATERIAL', 'WORLD', 'GEOMETRY'), "name": _TEXT,
         "add": _list(_object({
             "type": _TEXT, "name": _TEXT, "inputs": _FREE, "settings": _FREE,
             "location": _list(_NUMBER)}, ["type"])),
         "set": _list(_object({"node": _TEXT, "inputs": _FREE, "settings": _FREE}, ["node"])),
         "link": _list(_object({
             "from_node": _TEXT, "from_output": _TEXT, "to_node": _TEXT, "to_input": _TEXT},
             ["from_node", "from_output", "to_node", "to_input"])),
         "remove": _NAMES}, ["target"])},
    {"name": "name_part", "description": (
        "Give the points that are selected now (select_mesh) a name, such as 'handle' or 'left ear', so that you and the "
        "person can point at that part of the object later."),
     "parameters": _object({"name": _TEXT, "part": _TEXT}, ["name", "part"])},
    {"name": "list_files", "description": (
        "The names of the files and folders in the person's project folder: scenes, 3D models, pictures and finished "
        "pictures. folder shows only what is in that one."),
     "parameters": _object({"folder": _TEXT})},
    {"name": "bring_file", "description": (
        "Put a file of the project folder into the scene: the things of another scene, a 3D model, a drawing, or a picture as "
        "an upright panel. file is its name as list_files gives it."),
     "parameters": _object({"file": _TEXT}, ["file"])},
    {"name": "read_skill", "description": (
        "Read a short guide on doing one kind of work well. Do so before work of that kind if it was not sent to you."),
     "parameters": _object({"skill": _choice(*skills.known())}, ["skill"])},
    {"name": "undo", "description": "Take back your own last changes in this request, one step per change.",
     "parameters": _object({"steps": _INTEGER})},
    {"name": "run_python", "description": (
        "Run Python with the bpy module for anything the other tools cannot do (modifiers, nodes, rigs, "
        "batch changes). The person must approve each script, so explain what it does in `why`. "
        "Printed output is returned."),
     "parameters": _object({"code": _TEXT, "why": _TEXT, "expect": _EXPECT}, ["code", "why"])},
]
for _tool in TOOLS:
    _tool.setdefault("parameters", _object({}))

_BY_NAME = {tool["name"]: tool for tool in TOOLS}

# Tools that change nothing in the model; everything else is preceded by a checkpoint.
READ_ONLY = {"get_scene", "check_scene", "look", "find_commands", "command_help", "get_settings", "read_mesh",
             "select_mesh", "measure", "compare", "calculate", "list_files", "read_skill"}


def needs_approval(name, ask_first, arguments=None):
    """
    Scripts always need a yes, and so does anything that reaches outside the open
    scene. ``ask_first`` extends that to every change.
    """
    arguments = arguments or {}
    if name == "run_python":
        return True
    if name == "run_command" and commands.reaches_outside(arguments.get("command", ""), arguments.get("arguments")):
        return True
    if name == "set_settings" and commands.points_at_files(arguments.get("changes")):
        return True
    if name == "edit_nodes" and nodes.reads_files(arguments):
        return True
    if name == "bring_file" and files.asks(arguments):
        return True
    return ask_first and name not in READ_ONLY


def approval_text(name, arguments):
    """
    ``(sentence, code)`` for the question to the person. Built from what will
    really happen; ``code`` is shown in full and may be empty.
    """
    if name == "run_python":
        return "Run a script. It says: " + one_line(arguments.get("why", ""))[:300], arguments.get("code", "")
    if name == "run_command" and commands.reaches_outside(arguments.get("command", ""), arguments.get("arguments")):
        inner = "".join("\n    {:s}={!r},".format(key, value)
                        for key, value in (arguments.get("arguments") or {}).items())
        code = "bpy.ops.{:s}({:s})".format(arguments["command"], inner + "\n" if inner else "")
        if arguments.get("object"):
            code += "\n# on the object {!r}".format(arguments["object"])
        return "Use a command that reaches outside your scene (files, add-ons, settings or code):", code
    if name == "set_settings" and commands.points_at_files(arguments.get("changes")):
        return "Change these settings, which include where a file is:", "\n".join(
            "{:s} = {!r}".format(change["path"], change.get("value")) for change in arguments["changes"])
    if name == "edit_nodes" and nodes.reads_files(arguments):
        return "Use nodes that read a file from this computer. What is in it can then be seen by the model:", json.dumps(
            {key: arguments[key] for key in ("target", "name", "add", "set", "link", "remove") if key in arguments},
            indent=2, ensure_ascii=False)
    return describe(name, arguments), ""


def _coerce(value, schema):
    """Small models often send numbers and lists as text: read those, then validate as usual."""
    kind = schema.get("type")
    if isinstance(value, str) and kind in {"array", "object", "number", "integer", "boolean"}:
        try:
            value = json.loads(value)
        except ValueError:
            return maths.value(value) if kind in {"number", "integer"} else value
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
    if kind == "object" and "properties" in schema:
        properties = schema["properties"]
        for key in schema.get("required", ()):
            if key not in value:
                raise ToolError("{:s} is missing".format(key))
        for key, item in value.items():
            _validate(item, properties[key], key)
    elif kind == "array" and "items" in schema:
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            raise ToolError("{:s} needs {:d} numbers".format(path, schema.get("minItems", 0)))
        for index, item in enumerate(value):
            _validate(item, schema["items"], "{:s}[{:d}]".format(path, index))


def _get_scene(_args):
    scene = bpy.context.scene
    bpy.context.view_layer.update()  # So that positions include changes made a moment ago.
    lines = []
    for obj in list(scene.objects)[:200]:
        line = "{:s} [{:s}] at {!s} size {!s}".format(
            obj.name, obj.type, _rounded(obj.matrix_world.translation), _rounded(obj.dimensions))
        if obj.parent:
            line += ", tied to " + one_line(obj.parent.name)
        if obj.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}:
            # Said outright: working it out from the centre and the size is where small models slip.
            heights = [(obj.matrix_world @ Vector(corner)).z for corner in obj.bound_box]
            line += ", bottom z {:g}, top z {:g}".format(round(min(heights), 5), round(max(heights), 5))
        if any(abs(a) > 1e-4 for a in obj.rotation_euler):
            line += " rotation {!s}".format([round(math.degrees(a), 3) for a in obj.rotation_euler])
        if obj.type == 'MESH':
            line += ", {:d} points".format(len(obj.data.vertices))
            mats = [s.material.name for s in obj.material_slots if s.material]
            if mats:
                line += ", material " + "/".join(mats)
        if obj.type == 'LIGHT':
            line += ", {:s} power {:.0f}".format(obj.data.type, obj.data.energy)
        if obj.modifiers:
            line += ", modifiers " + "/".join(m.type for m in obj.modifiers)
        named = project.parts_of(obj)
        if named:
            line += ", parts " + "/".join(one_line(part) for part in named[:30])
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


def _sunk(obj):
    """Said when something new stands a little way inside what is below it, which a model cannot see."""
    low, high = motion._bounds(obj)
    for other in bpy.context.scene.objects:
        if other == obj or other.type != 'MESH' or lighting.FLOOR_TAG in other:
            continue
        under, over = motion._bounds(other)
        depth = over.z - low.z
        within = all(under[i] <= low[i] + 1e-4 and high[i] <= over[i] + 1e-4 for i in (0, 1))
        if within and under.z - 1e-4 <= low.z and 1e-3 < depth < (high.z - low.z) * 0.5:
            return ". NOTE: its bottom is {:.3g} m inside {:s}, whose top is z {:g}. If it should stand on that, set its z to {:g}".format(
                depth, other.name, round(over.z, 4), round(obj.location.z + depth, 4))
    return ""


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
    where = ""
    if obj.type == 'MESH':
        bpy.context.view_layer.update()
        heights = [(obj.matrix_world @ Vector(corner)).z for corner in obj.bound_box]
        where = ", bottom z {:g}, top z {:g}".format(round(min(heights), 4), round(max(heights), 4)) + _sunk(obj)
    if obj.name != name and args.get("name"):
        return ("added {0:s}: there already was a {1:s}, so the new one has another name. If you meant the one that was "
                "there, remove {0:s} with delete_objects and change {1:s}").format(obj.name, name)
    return "added {:s}{:s}".format(obj.name, where)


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


def _standing(obj):
    """Where an object is, how it is turned and how big it is, as the eye would have it."""
    bpy.context.view_layer.update()
    return {
        "location": _rounded(obj.matrix_world.translation),
        "rotation": [round(math.degrees(a), 3) for a in obj.matrix_world.to_euler()],
        "size": _rounded(obj.dimensions)}


def _held_point(obj, keep):
    """The middle of an object's bottom, or its centre or top: what stays put when it is resized."""
    bpy.context.view_layer.update()
    low, high = precision.bounds(obj)
    point = (low + high) / 2
    if keep != 'CENTER':
        point.z = low.z if keep == 'BOTTOM' else high.z
    return point


def _update_object(args):
    obj = _find(args["name"])
    stages.set_mode('OBJECT')
    before = _standing(obj)
    if "location" in args:
        if obj.parent:  # Where it is to be seen, not where it is beside what it is tied to.
            precision.shift(obj, Vector(_vector(args["location"], "location")) - obj.matrix_world.translation)
        else:
            obj.location = _vector(args["location"], "location")
    if "rotation" in args:
        obj.rotation_mode = 'XYZ'
        obj.rotation_euler = [math.radians(a) for a in _vector(args["rotation"], "rotation")]
    if "rotate_by" in args:
        obj.rotation_mode = 'XYZ'
        obj.rotation_euler = [a + math.radians(d) for a, d in
                              zip(obj.rotation_euler, _vector(args["rotate_by"], "rotate_by"))]
    if "size" in args or "scale_by" in args:
        keep = args.get("keep", 'BOTTOM')
        held = None if "location" in args else _held_point(obj, keep)
        if "size" in args:
            _resize(obj, args["size"])
        if "scale_by" in args:
            obj.scale = [s * f for s, f in zip(obj.scale, _vector(args["scale_by"], "scale_by"))]
        if held is not None:
            precision.shift(obj, held - _held_point(obj, keep))
    if "move_by" in args:
        bpy.context.view_layer.update()
        precision.shift(obj, _vector(args["move_by"], "move_by"))
    if "visible" in args:
        obj.hide_set(not args["visible"])
        obj.hide_render = not args["visible"]
    if args.get("new_name"):
        obj.name = args["new_name"]
    after = _standing(obj)
    changed = "; ".join("{:s} {!s} -> {!s}".format(key, before[key], after[key])
                        for key in before if before[key] != after[key])
    return "updated {:s}: {:s}".format(obj.name, changed or "position, turn and size are as they were")


def _points_after_modifiers(obj):
    """A rough count of what the modifiers would turn a mesh into."""
    if obj.type != 'MESH':
        return 0
    points = len(obj.data.vertices)
    for modifier in obj.modifiers:
        if modifier.type == 'ARRAY' and modifier.fit_type == 'FIXED_COUNT':
            points *= modifier.count
        elif modifier.type == 'SUBSURF':
            points *= 4 ** max(modifier.levels, modifier.render_levels)
        elif modifier.type == 'MIRROR':
            points *= 2 ** sum(modifier.use_axis)
    return points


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
    points = _points_after_modifiers(obj)
    if points > _MAX_POINTS:
        obj.modifiers.remove(modifier)
        raise ToolError("that would make about {:d} million points, too heavy to work with; "
                        "use fewer copies or levels".format(round(points / 1e6)))
    return "added {:s} to {:s}".format(kind.lower(), obj.name)


def _delete_objects(args):
    objects = [_find(name) for name in dict.fromkeys(args["names"])]
    stages.set_mode('OBJECT')
    scene = bpy.context.scene
    ours = {scene.collection, *scene.collection.children_recursive}
    for obj in objects:
        if len(obj.users_scene) > 1:
            # Another scene shows it too: take it out of this one only.
            for collection in [c for c in obj.users_collection if c in ours]:
                collection.objects.unlink(obj)
        else:
            bpy.data.objects.remove(obj)
    return "removed {:d}".format(len(objects))


def _set_material(args):
    objects = [_find(name) for name in args["names"]]
    for obj in objects:
        # Checked for all of them first, so a refusal leaves every one as it was.
        if obj.data is None or not hasattr(obj.data, "materials"):
            raise ToolError("{:s} cannot have a material".format(obj.name))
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
    if not args.get("poses") and "motion" not in args:
        raise ToolError("give motion, such as BOUNCE or SPIN, or poses")
    others = [other for other in (_find(name) for name in args.get("together", ())) if other != obj]
    if any(obj == child or obj in child.children_recursive for child in others):
        raise ToolError("{:s} is tied to one of those already; name that one instead".format(obj.name))
    stages.set_mode('OBJECT')
    if others:
        motion.tie(obj, others)
    said = _moved_by(obj, args)
    behind = motion.left_behind(obj)
    if behind:
        said += " NOTE: {:s} touch it and stay behind. If they belong to it, call animate again the same way, with together: {:s}".format(
            ", ".join(one_line(o.name) for o in behind[:20]), json.dumps([o.name for o in behind[:20]], ensure_ascii=False))
    return said


def _moved_by(obj, args):
    if "motion" in args:
        return _ready_made(obj, args)
    if obj.rotation_mode in {'QUATERNION', 'AXIS_ANGLE'} and any("rotation" in p for p in args["poses"]):
        if any(c.data_path.startswith(("rotation_quaternion", "rotation_axis")) for c in motion.fcurves(obj)):
            raise ToolError("{:s} already has turning animated in another way; leave rotation out".format(obj.name))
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
        end = max(frames)
        if any(o != obj and o.animation_data and o.animation_data.action for o in scene.objects):
            end = max(end, scene.frame_end)  # Never cut another object's movement short.
        scene.frame_end = int(args.get("last_frame", end))
    problem = motion.what_shows(obj)
    scene.frame_set(scene.frame_start)
    return "{:s} has poses at frames {!s}. {:s}".format(obj.name, frames, problem).strip()


def _ready_made(obj, args):
    if args["motion"] in {'SPIN', 'SWING'} and obj.rotation_mode in {'QUATERNION', 'AXIS_ANGLE'} and any(
            c.data_path.startswith(("rotation_quaternion", "rotation_axis")) for c in motion.fcurves(obj)):
        raise ToolError("{:s} already has turning animated in another way".format(obj.name))
    for key, low, high in (("times", 1, 100), ("seconds", 0.1, 600), ("height", 1e-4, 1e4)):
        if key in args and not low <= args[key] <= high:
            raise ToolError("{:s} has to be from {:g} to {:g}".format(key, low, high))
    scene = bpy.context.scene
    first = int(args.get("first_frame", 1))
    last, words = motion.ready_made(
        obj, args["motion"], times=args.get("times"), seconds=args.get("seconds"), height=args.get("height"), start=first)
    others = any(o != obj and o.animation_data and o.animation_data.action for o in scene.objects)
    scene.frame_start = min(scene.frame_start, first) if others else first
    scene.frame_end = int(args.get("last_frame", max(last, scene.frame_end) if others else last))
    scene.frame_set(scene.frame_start)
    return "{:s} {:s}, from frame {:d} to {:d}. This is complete and visible.".format(obj.name, words, first, last)


def _set_render(args):
    scene = bpy.context.scene
    if "quality" in args:
        quality.apply(scene, args["quality"])
    for key, attribute in (("width", "resolution_x"), ("height", "resolution_y")):
        if key in args:
            setattr(scene.render, attribute, min(max(int(args[key]), 16), 8192))
    return "render {:d}x{:d}".format(scene.render.resolution_x, scene.render.resolution_y)


def _check_scene(args):
    if args.get("name"):
        return meshes.analyse(meshes.find_mesh(args["name"]))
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
    "compare": feedback.compare_tool,
    "get_scene": _get_scene, "add_object": _add_object, "create_mesh": _create_mesh,
    "update_object": _update_object, "add_modifier": _add_modifier, "delete_objects": _delete_objects,
    "set_material": _set_material, "set_lighting": _set_lighting, "add_light": _add_light,
    "set_camera": _set_camera, "animate": _animate, "set_render": _set_render, "look": views.look,
    "check_scene": _check_scene, "run_python": _run_python,
    "find_commands": lambda args: commands.find_commands(args["query"]),
    "command_help": lambda args: commands.command_help(args["command"]),
    "run_command": lambda args: commands.run_command(
        args["command"], args.get("arguments") or {}, args.get("object", ""), args.get("mode", "")),
    "get_settings": lambda args: commands.get_settings(args["path"]),
    "set_settings": lambda args: commands.set_settings(args["changes"]),
    "read_mesh": meshes.read_mesh, "select_mesh": meshes.select_mesh, "move_vertices": meshes.move_vertices,
    "sculpt": sculpting.sculpt, "edit_nodes": nodes.edit_nodes,
    "measure": precision.measure, "calculate": precision.calculate, "place": precision.place,
    "create_surface": precision.create_surface,
    "name_part": files.name_part, "list_files": files.list_files, "bring_file": files.bring_file,
    "read_skill": lambda args: skills.read(args["skill"]),
    # The conversation counts its own steps and takes them back: see agent.Session.
    "undo": lambda _args: "nothing to take back",
}
# These can fail after part of their work is done.
_MAY_STOP_HALF_WAY = {"bring_file", "run_python", "run_command", "set_settings", "edit_nodes", "sculpt"}


def prepare(name, arguments):
    """
    The arguments a call would really run with, and the names of those it ignores.
    Raises :class:`ToolError` if the call cannot run. Changes nothing.
    """
    tool = _BY_NAME.get(name)
    if tool is None:
        raise ToolError("there is no tool called {!r}".format(name))
    try:
        arguments = _coerce(arguments, tool["parameters"])
        ignored = []
        if isinstance(arguments, dict):
            known = tool["parameters"].get("properties", {})
            ignored = sorted(key for key in arguments if key not in known)
            arguments = {key: value for key, value in arguments.items() if key in known}
        _validate(arguments, tool["parameters"], "arguments")
    except ToolError:
        raise
    except Exception as ex:
        raise ToolError("the arguments could not be read: {!s}".format(ex)) from None
    if name == "run_python":
        # One kind of line end, so that what is shown is what runs.
        arguments["code"] = arguments["code"].replace("\r\n", "\n").replace("\r", "\n")
    return arguments, ignored


_MAY_TIE = {"run_python", "run_command", "set_settings"}


def astray_text(names):
    """What to do about things that jumped when they were tied to another."""
    parent = motion.strays[names[0]][0]
    names = [name for name in names if motion.strays[name][0] == parent]
    return ("tying {:s} to {:s} moved or resized them, because setting a parent does that. To put them back where they were and tie "
            "them properly, call animate with name {:s} and together {:s}.").format(
                ", ".join(one_line(name) for name in names), one_line(parent), one_line(parent), json.dumps(names, ensure_ascii=False))


def execute(name, arguments):
    """``(text, image or None, is_error, may_have_changed_something_before_failing)``."""
    feedback.last.clear()
    try:
        arguments, ignored = prepare(name, arguments)
    except ToolError as ex:
        return str(ex), None, True, False
    watch = feedback.Watch(name, arguments) if name not in READ_ONLY else None

    def failed(message, partial):
        # What went wrong comes last, where it is looked for.
        return (watch.report(failed=True) + "\n" if watch else "") + message, None, True, partial

    try:
        # Sizes and positions of just-changed objects are stale until this.
        bpy.context.view_layer.update()
        before = motion.placed() if name in _MAY_TIE else None
        result = _RUN[name](arguments)
    except ToolError as ex:
        # Most tools check everything before they touch anything.
        return failed(str(ex), name in _MAY_STOP_HALF_WAY)
    except Exception as ex:
        traceback.print_exc()
        return failed("{:s}: {!s}".format(type(ex).__name__, ex), True)
    text, image = result if isinstance(result, tuple) else (result, None)
    jumped = motion.astray(before) if before is not None else []
    if jumped:
        text += "\nWARNING: " + astray_text(jumped)
    if ignored:
        text += " (this tool has no {:s}, ignored)".format(", ".join(ignored))
    if watch is not None:
        text += "\n" + watch.report()
    return text, image, False, False


def run(name, arguments):
    """``(text, image or None, is_error)`` for one call."""
    return execute(name, arguments)[:3]


def describe(name, arguments):
    """
    One line saying what a call does, for the transcript and the approval question.
    Built only from arguments the tool uses, never from the model's own account of it.
    """
    tool = _BY_NAME.get(name)
    if tool is None or not isinstance(arguments, dict):
        return "Using a tool that cannot run"
    args = {key: value for key, value in arguments.items() if key in tool["parameters"].get("properties", {})}
    if name == "edit_nodes":
        return nodes.describe(args)
    if name == "run_command":
        target = one_line(args.get("object", ""))
        return "Using {:s}{:s}".format(one_line(args.get("command", "a command")), " on " + target if target else "")
    if name == "set_settings":
        changes = args.get("changes") if isinstance(args.get("changes"), list) else []
        paths = [one_line(c.get("path", "")) for c in changes if isinstance(c, dict)]
        return ("Changing settings: " + ", ".join(paths))[:300]
    words = {
        "get_scene": "Looking at the scene", "add_object": "Adding " + one_line(args.get("shape", "")).lower(),
        "create_mesh": "Building a shape", "update_object": "Changing", "add_modifier": "Refining",
        "delete_objects": "Removing", "set_material": "Choosing a material for", "set_lighting": "Lighting the scene",
        "add_light": "Adding a lamp", "set_camera": "Placing the camera", "animate": "Animating",
        "set_render": "Setting up the render", "look": "Taking a look", "check_scene": "Checking the scene",
        "run_python": "Running a script", "find_commands": "Looking up commands for " + one_line(args.get("query", "")),
        "command_help": "Reading how to use " + one_line(args.get("command", "")),
        "get_settings": "Reading " + one_line(args.get("path", "")), "read_mesh": "Reading the shape of",
        "select_mesh": "Selecting parts of", "move_vertices": "Reshaping", "measure": "Measuring", "compare": "Comparing with what was expected",
        "calculate": "Working out numbers", "place": "Placing", "create_surface": "Building a surface",
        "sculpt": "Sculpting with {:s} on".format(one_line(args.get("brush", "a brush"))), "undo": "Undoing",
        "name_part": "Naming a part of", "list_files": "Looking at the project's files",
        "bring_file": "Bringing in the file " + one_line(args.get("file", "")),
        "read_skill": "Reading the {:s} guide".format(one_line(args.get("skill", ""))),
    }[name]
    if name in {"delete_objects", "set_material"}:
        names = args.get("names", [])
        target = ", ".join(one_line(n) for n in (names if isinstance(names, list) else [names]))
    else:
        target = one_line(args.get("name", ""))
    text = (words + " " + target).strip()
    if name == "animate" and args.get("motion"):
        text += " ({:s})".format(one_line(args["motion"]).lower())
    if name == "animate" and isinstance(args.get("together"), list) and args["together"]:
        text += " with " + ", ".join(one_line(n) for n in args["together"][:20])
    if name == "update_object":
        changes = [key.replace("_", " ") for key in args if key != "name"]
        if changes:
            text += " ({:s})".format(", ".join(changes))
    return text
