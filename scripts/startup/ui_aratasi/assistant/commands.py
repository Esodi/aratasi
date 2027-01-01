# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Every command and setting of the program, for the assistant.

Commands are the operators behind each button, menu entry and shortcut. Most
change only the open scene and run like any other tool. Those that reach
further, into files, code, add-ons or preferences, run only after the person
has said yes: see :func:`reaches_outside` and :func:`points_at_files`.
"""

import contextlib
import json
import math
import re

import bmesh
import bpy

from .. import materials, stages
from . import adapt, maths, room
from .base import ToolError, brushed, find, in_viewport, meant, one_line

# Commands of these groups work on the open scene. Any other group asks first.
_SCENE_GROUPS = frozenset((
    "action anim armature boid brush camera cloth collection constraint curve curves dpaint fluid font geometry "
    "graph grease_pencil image lattice marker mask material mball mesh nla node object outliner paint palette "
    "particle pose ptcache rigidbody scene sculpt sculpt_curves sequencer surface texture transform uv view3d world"
).split())
# Within those groups, these read or write files or the clipboard, run code or programs, or change libraries.
_ASKS = re.compile(
    r"save|export|import|unpack|mixdown|proxy|external|script|(^|_)open|asset|preset|relocate|freestyle_module|"
    r"cache_bake|geometry_node_bake|simulation_nodes|ocean_bake|project_edit|text_paste|text_copy|text_cut")
_HARMLESS = frozenset(("brush.asset_activate", "wm.tool_set_by_id"))
# These use the computer's own clipboard, which may hold anything, or open the file browser.
_PRIVATE = frozenset((
    "image.clipboard_copy", "image.clipboard_paste", "image.file_browse", "object.copy_global_transform",
    "object.copy_relative_transform", "object.paste_transform", "pose.selection_set_copy",
    "pose.selection_set_paste", "sequencer.text_edit_copy", "sequencer.text_edit_cut", "sequencer.text_edit_paste",
))
_OWN = "aratasi"  # The assistant's own buttons among them: it must never press Allow for itself.
_BUILT_IN = ("bl_operators", "bl_ui", "bpy")
_PATHS = frozenset(('FILE_PATH', 'DIR_PATH', 'FILE_NAME'))
_NAME = re.compile(r"([a-z0-9_]+)\.([a-z0-9_]+)")

_EDITORS = {
    "node": 'NODE_EDITOR', "graph": 'GRAPH_EDITOR', "action": 'DOPESHEET_EDITOR', "nla": 'NLA_EDITOR',
    "uv": 'IMAGE_EDITOR', "image": 'IMAGE_EDITOR', "sequencer": 'SEQUENCE_EDITOR', "outliner": 'OUTLINER',
    "clip": 'CLIP_EDITOR',
}

# These hang on to the mouse until the person clicks, which stops everybody's work. What does the same without it:
_BY_HAND = {
    "view3d.edit_mesh_extrude_move_normal": "mesh.extrude_region_move with TRANSFORM_OT_translate",
    "view3d.edit_mesh_extrude_individual_move": "mesh.extrude_faces_move with TRANSFORM_OT_shrink_fatten",
    "view3d.edit_mesh_extrude_move_shrink_fatten": "mesh.extrude_region_shrink_fatten with TRANSFORM_OT_shrink_fatten",
    "view3d.edit_mesh_extrude_manifold_normal": "mesh.extrude_manifold with TRANSFORM_OT_translate",
}
# Without these, the program fails or never ends instead of saying what is missing.
_MUST_HAVE = {
    "sequencer.strip_modifier_add": ("type",), "uv.custom_region_set": ("xmin", "xmax", "ymin", "ymax"),
}
# The mode a group's commands work in, tried by itself when none is given.
_MODES = {
    "mesh": ('EDIT',), "armature": ('EDIT',), "curve": ('EDIT',), "surface": ('EDIT',), "font": ('EDIT',), "mball": ('EDIT',),
    "lattice": ('EDIT',), "uv": ('EDIT',), "curves": ('EDIT',), "transform": ('OBJECT', 'EDIT'), "object": ('OBJECT', 'EDIT'),
    "pose": ('POSE',), "sculpt": ('SCULPT',), "paint": ('VERTEX_PAINT', 'WEIGHT_PAINT', 'TEXTURE_PAINT'),
    "particle": ('PARTICLE_EDIT',),
}

_index = []


def plain_name(command):
    """``mesh.inset``, also from ``bpy.ops.mesh.inset()`` or ``MESH_OT_inset``."""
    command = re.sub(r"\(.*$", "", str(command or "").strip(), flags=re.S).strip()
    command = re.sub(r"^(?:bpy\.)?ops\.", "", command)
    command = re.sub(r"^([A-Z0-9_]+)_OT_", lambda m: m.group(1).lower() + ".", command)
    return command


def _lookup(command):
    match = _NAME.fullmatch(command or "")
    if match:
        group, name = match.groups()
        if group == _OWN:
            raise ToolError("that is one of aratasi's own controls, which only the person uses")
        if group in dir(bpy.ops) and name in dir(getattr(bpy.ops, group)):
            operator = getattr(getattr(bpy.ops, group), name)
            try:
                return group, name, operator, operator.get_rna_type()
            except KeyError:
                pass
    near = adapt.like(command, [known for known, _label, _description in _commands()], 4)
    raise ToolError("there is no command called {!r}; {:s}search with find_commands".format(
        command, "did you mean {:s}? Or ".format(", ".join(near)) if near else ""))


def _asks_by_name(group, name):
    command = "{:s}.{:s}".format(group, name)
    if command in _HARMLESS:
        return False
    if command in _PRIVATE:
        return True
    if group not in _SCENE_GROUPS or _ASKS.search(name) or (group in {"fluid", "dpaint"} and "bake" in name):
        return True
    added = getattr(bpy.types, "{:s}_OT_{:s}".format(group.upper(), name), None)
    return added is not None and not added.__module__.startswith(_BUILT_IN)  # From an add-on.


def _outside_arguments(rna, arguments):
    for key, value in arguments.items():
        prop = rna.properties.get(key)
        if prop is None:
            continue
        # Lists of settings are how some commands take text that they then run as code.
        if prop.type == 'COLLECTION' or prop.subtype in _PATHS or key in {"filepath", "directory", "files"}:
            return True
        if prop.type == 'POINTER' and isinstance(value, dict) and _outside_arguments(prop.fixed_type, value):
            return True
    return False


def reaches_outside(command, arguments):
    """Whether running this could do something beyond the open scene."""
    try:
        group, name, _operator, rna = _lookup(command)
    except ToolError:
        return False  # It will not run.
    if _asks_by_name(group, name):
        return True
    arguments = arguments if isinstance(arguments, dict) else {}
    if command == "object.bake" and \
            arguments.get("save_mode", bpy.context.scene.render.bake.save_mode) != 'INTERNAL':
        return True  # It writes picture files.
    return _outside_arguments(rna, arguments)


# -----------------------------------------------------------------------------
# Finding and explaining commands

def _commands():
    if not _index:
        for group in dir(bpy.ops):
            if group == _OWN:
                continue
            module = getattr(bpy.ops, group)
            for name in dir(module):
                try:
                    rna = getattr(module, name).get_rna_type()
                except KeyError:
                    continue
                _index.append(("{:s}.{:s}".format(group, name), rna.name, rna.description))
    return _index


def find_commands(query):
    words = query.lower().replace(".", " . ").replace("_", " ").split()
    words = [w for w in words if w != "."]
    if not words:
        raise ToolError("say what to look for")
    scored = []
    for command, label, description in _commands():
        key, title, text = command.replace("_", " "), label.lower(), description.lower()
        score = 0
        for word in words:
            if word in key:
                score += 5
            elif word in title:
                score += 3
            elif word in text:
                score += 1
            else:
                break
        else:
            scored.append((-score, len(command), command, label, description))
    if not scored:
        # What has most of the words, rather than nothing.
        for command, label, description in _commands():
            name, text = command.replace("_", " ") + " " + label.lower(), description.lower()
            score = sum(3 if word in name else 1 if word in text else 0 for word in words if len(word) > 2)
            if score > 2:
                scored.append((-score, len(command), command, label, description))
        if not scored:
            return "No command matches those words. Try other words for it."
        scored = sorted(scored)[:12]
    lines = ["{:s}: {:s}. {:s}".format(c, label, one_line(d)[:110]) for _s, _l, c, label, d in sorted(scored)[:40]]
    if len(scored) > 40:
        lines.append("and {:d} more; add a word to narrow it".format(len(scored) - 40))
    return "\n".join(lines)


def _explain(prop, indent=""):
    text = indent + prop.identifier
    if prop.type == 'POINTER':
        inner = [_explain(p, indent + "    ") for p in prop.fixed_type.properties if p.identifier != "rna_type"]
        return "{:s} (object with):\n{:s}".format(text, "\n".join(inner))
    kind = prop.type.lower()
    if prop.type in {'INT', 'FLOAT', 'BOOLEAN'} and prop.is_array:
        kind += " x{:d}".format(prop.array_length)
    text += " ({:s}".format(kind)
    if prop.type == 'ENUM':
        options = [item.identifier for item in prop.enum_items]
        text += ": " + ", ".join(options[:40]) + (" ..." if len(options) > 40 else "")
        text += ", several at once" if prop.is_enum_flag else ""
    elif prop.type in {'INT', 'FLOAT'}:
        if prop.subtype in {'ANGLE', 'EULER'}:
            text += ", radians"
        default = list(prop.default_array) if prop.is_array else prop.default
        text += ", default {!s}".format(default)
    elif prop.type == 'BOOLEAN' and not prop.is_array:
        text += ", default {!s}".format(prop.default)
    text += ")"
    if prop.description:
        text += " " + one_line(prop.description)[:100]
    return text


def command_help(command):
    group, name, operator, rna = _lookup(command)
    lines = ["{:s}: {:s}. {:s}".format(command, rna.name, one_line(rna.description))]
    with in_viewport():
        ready = operator.poll()
    lines.append("runs now: {:s}".format("yes" if ready else "not in the current mode or selection"))
    if _asks_by_name(group, name):
        lines.append("the person is asked before it runs")
    arguments = [_explain(p) for p in rna.properties if p.identifier != "rna_type"]
    lines.append("arguments:\n" + "\n".join(arguments) if arguments else "it takes no arguments")
    return "\n".join(lines)[:7000]


# -----------------------------------------------------------------------------
# Values

def _single(prop, value, label):
    kind = prop.type
    if kind == 'BOOLEAN':
        if isinstance(value, bool):
            return value
    elif kind in {'INT', 'FLOAT'}:
        value = maths.value(value)  # May be a formula, such as "radians(15)".
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            if kind == 'FLOAT':
                return float(value)
            if value == int(value):
                return int(value)
    elif kind == 'STRING':
        if isinstance(value, str):
            return value
    elif kind == 'ENUM':
        if prop.is_enum_flag and isinstance(value, list):
            return set(value)
        if isinstance(value, str):
            return {value} if prop.is_enum_flag else value
    raise ToolError("{:s} needs a {:s} value, not {!r}".format(label, kind.lower(), value))


def convert(prop, value, label):
    """``value`` as the property wants it, or :class:`ToolError`."""
    if prop.type in {'INT', 'FLOAT', 'BOOLEAN'} and isinstance(value, str):
        try:
            if value.startswith("#") and getattr(prop, "subtype", "") in {'COLOR', 'COLOR_GAMMA'}:
                value = list(materials.hex_color(value)[:prop.array_length])
            else:
                value = json.loads(value.lower() if prop.type == 'BOOLEAN' else value)  # Small models send numbers as text.
        except ValueError:
            pass
    if prop.type in {'INT', 'FLOAT', 'BOOLEAN'} and prop.is_array:
        if not isinstance(value, list) or len(value) != prop.array_length:
            raise ToolError("{:s} needs {:d} numbers".format(label, prop.array_length))
        return tuple(_single(prop, item, label) for item in value)
    return _single(prop, value, label)


def _arguments(rna, arguments, label):
    values = {}
    for key, value in arguments.items():
        prop = rna.properties.get(key)
        if prop is None or key == "rna_type":
            known = ", ".join(p.identifier for p in rna.properties if p.identifier != "rna_type") or "none"
            raise ToolError("{:s} has no argument {!r}; it takes: {:s}".format(label, key, known))
        if prop.type == 'POINTER':
            if not isinstance(value, dict):
                raise ToolError("{:s} is an object with its own arguments".format(key))
            values[key] = _arguments(prop.fixed_type, value, key)
        elif prop.type == 'COLLECTION':
            values[key] = value
        else:
            values[key] = convert(prop, value, key)
    return values


# -----------------------------------------------------------------------------
# Running commands

def _shape():
    """What a command is likely to change, to say what it did."""
    context = bpy.context
    obj = context.view_layer.objects.active
    counts = {"objects": len(context.scene.objects)}
    if obj is not None and obj.type == 'MESH':
        if obj.mode == 'EDIT':
            mesh = bmesh.from_edit_mesh(obj.data)
            counts.update(points=len(mesh.verts), edges=len(mesh.edges), faces=len(mesh.faces))
            counts.update(selected_points=sum(v.select for v in mesh.verts),
                          selected_faces=sum(f.select for f in mesh.faces))
        else:
            counts.update(points=len(obj.data.vertices), edges=len(obj.data.edges), faces=len(obj.data.polygons))
    return (obj.name if obj else "nothing"), counts


def _changes(before, after):
    parts = ["active: {:s}".format(after[0])]
    for key, value in after[1].items():
        old = before[1].get(key) if before[0] == after[0] or key == "objects" else None
        if old is not None and old != value:
            parts.append("{:s} {:d} to {:d}".format(key.replace("_", " "), old, value))
        else:
            parts.append("{:s} {:d}".format(key.replace("_", " "), value))
    return ", ".join(parts)


def _standing():
    """What is active, in which mode, and what is selected."""
    obj = bpy.context.view_layer.objects.active
    if obj is None:
        return "no object is active"
    text = "the active object is {:s} [{:s}] in {:s} mode".format(one_line(obj.name), obj.type, obj.mode)
    counts = _shape()[1]
    if "selected_points" in counts:
        text += " with {:d} points and {:d} faces selected".format(counts["selected_points"], counts["selected_faces"])
    elif obj.mode == 'OBJECT':
        text += " and {:d} objects are selected".format(sum(o.select_get() for o in bpy.context.view_layer.objects))
    return text


def _advice(group):
    modes = _MODES.get(group, ())
    text = "It needs {:s} mode, and an object of the right kind (give object and mode)".format(" or ".join(modes)) if modes else \
        "Give object to choose what it works on"
    return text + ", or something else has to be made or selected first; command_help says more"


def _other_mode(group, operator):
    """Go to the mode the command works in. Returns that mode, or an empty string with everything as it was."""
    obj = bpy.context.view_layer.objects.active
    if obj is None:
        return ""
    before = obj.mode
    for mode in _MODES.get(group, ()):
        if mode == before:
            continue
        try:
            stages.set_mode(mode)
            if obj.mode == mode and operator.poll():
                return mode
        except (RuntimeError, TypeError):
            pass  # Not a mode this kind of object has.
    try:
        stages.set_mode(before)
    except (RuntimeError, TypeError):
        pass
    return ""


def _fitting_voxels():
    """
    The cells a mesh is rebuilt with are 0.1 wide unless somebody set them, whatever its size: a cup would be gone, and
    a house would fill the memory. Such a width is put right first. Returns what to say about it.
    """
    obj = bpy.context.view_layer.objects.active
    if obj is None or obj.type != 'MESH' or not len(obj.data.polygons):
        return ""
    size, extent = obj.data.remesh_voxel_size, max(max(c[i] for c in obj.bound_box) - min(c[i] for c in obj.bound_box) for i in range(3))
    if not extent > 0:
        return ""
    area = sum(p.area for p in obj.data.polygons)
    if size <= extent / 12 and 1.5 * area / (size * size) < min(room.points(), 4_000_000):
        return ""
    obj.data.remesh_voxel_size = max(extent / 150, (area / 2_000_000) ** 0.5)
    return " NOTE: remesh_voxel_size was {:.4g}, which does not fit something {:.4g} big; {:.4g} was used instead".format(
        size, extent, obj.data.remesh_voxel_size)


def _more_points(command, values):
    """Refuse a command that divides a shape into more points than this computer can hold, before it begins."""
    obj = bpy.context.view_layer.objects.active
    if obj is None or obj.type != 'MESH':
        return
    if command == "mesh.subdivide":
        editing = bmesh.from_edit_mesh(obj.data) if obj.mode == 'EDIT' else None
        faces = sum(face.select for face in editing.faces) if editing is not None else len(obj.data.polygons)
        count, less = faces * (int(values.get("number_cuts", 1)) + 1) ** 2, "a smaller number_cuts, or fewer faces selected"
    elif command == "object.subdivision_set":
        count, less = len(obj.data.vertices) * 4 ** int(values.get("level", 1)), "a lower level"
    elif command == "object.multires_subdivide":
        levels = next((m.total_levels for m in obj.modifiers if m.type == 'MULTIRES'), 0)
        count, less = len(obj.data.vertices) * 4 ** (levels + 1), "the levels it has"
    else:
        return
    if count > room.points():
        raise ToolError("{:s} would make about {:.3g} million points of {:s}, and it can be {:s}. Use {:s}".format(
            command, count / 1e6, one_line(obj.name), room.told(room.points()), less))


def _held_by():
    """What waits for the person's mouse now."""
    return {operator.bl_idname for window in bpy.context.window_manager.windows for operator in window.modal_operators}


@contextlib.contextmanager
def _editor_for(group, operator, command, by_itself=False):
    """The place a command can run: the 3D view, or else the editor its group belongs to."""
    borrowed = None
    override = {}
    switched = ""
    if group == "sequencer":
        # A film is cut in the scene that is open.
        scene = bpy.context.scene
        scene.sequence_editor_create()
        if hasattr(bpy.context.workspace, "sequencer_scene") and bpy.context.workspace.sequencer_scene is None:
            bpy.context.workspace.sequencer_scene = scene
    if not operator.poll() and group in _EDITORS:
        window = bpy.context.window
        area = next((a for a in window.screen.areas if a.type == _EDITORS[group]), None)
        if area is None:
            # Borrow a panel for a moment: the list of objects, or whatever is largest where there is none.
            areas = window.screen.areas
            area = next((a for a in areas if a.type == 'OUTLINER'), None) or \
                max(areas, key=lambda a: a.width * a.height, default=None)
            if area is not None:
                borrowed = area, area.type
                area.type = _EDITORS[group]
        if area is not None:
            region = next((r for r in area.regions if r.type == 'WINDOW'), None)
            override = {"area": area, "region": region}
    try:
        with bpy.context.temp_override(**override):
            if not operator.poll():
                switched = _other_mode(group, operator) if by_itself else ""
                if not switched:
                    raise ToolError("{:s} cannot run now: {:s}. {:s}".format(command, _standing(), _advice(group)))
            yield switched
    finally:
        if borrowed is not None:
            borrowed[0].type = borrowed[1]


def run_command(command, arguments, object_name="", mode=""):
    group, _name, operator, rna = _lookup(command)
    for key in ("object", "object_name", "name", "obj"):  # Meant for the tool, not for the command.
        if key in arguments and key not in rna.properties and isinstance(arguments[key], str) and bpy.context.scene.objects.get(meant(arguments[key])) is not None:
            object_name = object_name or arguments[key]
            arguments = {k: v for k, v in arguments.items() if k != key}
    if "mode" in arguments and "mode" not in rna.properties and isinstance(arguments["mode"], str):
        said = arguments["mode"].upper()
        mode = mode or ('EDIT' if said.startswith('EDIT') else said)
        arguments = {key: value for key, value in arguments.items() if key != "mode"}
    values = _arguments(rna, arguments, command)
    if command in _BY_HAND:
        raise ToolError("{:s} follows the person's mouse; use {:s} instead".format(command, _BY_HAND[command]))
    missing = [key for key in _MUST_HAVE.get(command, ()) if key not in values]
    if missing:
        raise ToolError("{:s} needs {:s}:\n{:s}".format(command, " and ".join(missing), "\n".join(_explain(rna.properties[k]) for k in missing)))
    if getattr(rna.properties.get("stroke"), "type", "") == 'COLLECTION' and not values.get("stroke"):
        raise ToolError("{:s} needs strokes, which are made for a mouse. Use the tools paint, sculpt or draw instead".format(command))
    if command == "uv.pack_islands" and bpy.context.scene.tool_settings.use_uv_custom_region:
        bpy.context.scene.tool_settings.use_uv_custom_region = False  # It never ends if that region is empty.
    if "move_strips" in rna.properties:
        # A new strip would go on to follow the mouse, which is the person's and not the assistant's.
        values["move_strips"] = False
    with in_viewport():
        if object_name:
            stages.make_active(bpy.context, find(object_name))
        if mode:
            if bpy.context.view_layer.objects.active is None:
                raise ToolError("there is no active object to put in {:s} mode".format(mode))
            stages.set_mode(mode)
        rebuilt = _fitting_voxels() if command == "object.voxel_remesh" else ""
        before, held = _shape(), _held_by()
        with _editor_for(group, operator, command, by_itself=not mode) as switched:
            if switched:
                before = _shape()
            _fits(command, values)
            brushed[0] = brushed[0] or group in {"sculpt", "paint"}
            _more_points(command, values)
            try:
                result = operator('EXEC_DEFAULT', **values)
            except (RuntimeError, TypeError, ValueError) as ex:
                raise ToolError("{:s}: {!s}".format(command, ex)) from None
        after, waiting = _shape(), _held_by() - held
        standing = _standing() if 'CANCELLED' in result else ""
    if 'CANCELLED' in result:
        raise ToolError("{:s} did nothing: {:s}. It may need another selection (select_mesh, or mesh.select_all) or other "
                        "arguments (command_help).".format(command, standing))
    text = "{:s} {:s}. {:s}".format(command, "started" if 'RUNNING_MODAL' in result else "done", _changes(before, after))
    text += rebuilt
    if switched:
        text += " (went to {:s} mode for this, and is still in it)".format(switched)
    if waiting:
        text += "\nWARNING: it now waits for the person's mouse. Tell them to click or press Esc, and do not use this command again"
    return text


# -----------------------------------------------------------------------------
# Settings

_ROOTS = {
    "data": lambda: bpy.data,
    "scene": lambda: bpy.context.scene,
    "object": lambda: bpy.context.view_layer.objects.active,
    "tool_settings": lambda: bpy.context.scene.tool_settings,
    "view_layer": lambda: bpy.context.view_layer,
    "world": lambda: bpy.context.scene.world,
}
# Code, or the program around the scene: not reachable as settings.
_BLOCKED = frozenset((
    "texts", "window_managers", "screens", "workspaces", "libraries", "preferences", "drivers", "driver",
    "expression", "use_module", "script",
))
_BLOCKED_TYPES = frozenset(("Text", "TextLine", "Driver", "Library", "Preferences", "WindowManager", "Window"))
_STEP = re.compile(r"""(?:^|\.)([A-Za-z][A-Za-z0-9_]*)|\[\s*(?:"([^"]*)"|'([^']*)'|(-?\d+))\s*\]""")
_POINTERS = {
    "Object": "objects", "Material": "materials", "Mesh": "meshes", "Image": "images", "Collection": "collections",
    "World": "worlds", "Action": "actions", "NodeTree": "node_groups", "Camera": "cameras", "Light": "lights",
    "Armature": "armatures", "Curve": "curves",
}


def _steps(path):
    steps, end = [], 0
    for match in _STEP.finditer(path):
        if match.start() != end:
            break
        end = match.end()
        name, double, single, number = match.groups()
        if name is not None:
            steps.append((True, name))
        else:
            steps.append((False, int(number) if number is not None else (double if double is not None else single)))
    if end != len(path) or not steps or not steps[0][0] or steps[0][1] not in _ROOTS:
        raise ToolError("a setting is written like scene.cycles.samples or data.objects[\"Cube\"].location; "
                        "it starts with one of {:s}".format(", ".join(_ROOTS)))
    return steps


def _walk(steps):
    current = _ROOTS[steps[0][1]]()
    for is_name, key in steps[1:]:
        if current is None:
            raise ToolError("there is nothing before {!r}".format(key))
        if is_name:
            if key in _BLOCKED:
                raise ToolError("{:s} is not open to the assistant".format(key))
            if not hasattr(current, "bl_rna") or key not in current.bl_rna.properties:
                raise ToolError("there is no setting called {!r} there; get_settings lists them".format(key))
            current = getattr(current, key)
        else:
            try:
                current = current[key]
            except (KeyError, IndexError, TypeError):
                raise ToolError("there is no item {!r}".format(key)) from None
        if type(current).__name__ in _BLOCKED_TYPES:
            raise ToolError("{!r} is not open to the assistant".format(key))
    return current


def _show(value):
    if value is None:
        return "none"
    if isinstance(value, float):
        return str(round(value, 6))
    if isinstance(value, (bool, int, str)):
        return repr(value)
    if isinstance(value, set):
        return ", ".join(sorted(value)) or "none"
    if isinstance(value, bpy.types.bpy_prop_collection):
        names = [getattr(item, "name", str(i)) for i, item in enumerate(value[:25])]
        return "{:d} items: {:s}".format(len(value), ", ".join(names))
    if hasattr(value, "bl_rna"):
        return getattr(value, "name", "") or "({:s})".format(value.bl_rna.identifier)
    try:
        return "[" + ", ".join(_show(item) for item in value) + "]"
    except TypeError:
        return str(value)


def get_settings(path):
    """A panel, in words: every setting of one thing with its value."""
    value = _walk(_steps(path))
    if isinstance(value, bpy.types.bpy_prop_collection) or not hasattr(value, "bl_rna"):
        return "{:s} = {:s}".format(path, _show(value))
    lines = ["{:s} ({:s})".format(path, value.bl_rna.identifier)]
    for prop in value.bl_rna.properties:
        if prop.identifier == "rna_type" or prop.identifier in _BLOCKED:
            continue
        line = "{:s} = {:s}".format(prop.identifier, _show(getattr(value, prop.identifier)))
        if prop.type == 'ENUM':
            options = [item.identifier for item in prop.enum_items]
            line += "  (one of: {:s})".format(", ".join(options[:20]))
        if prop.is_readonly and prop.type not in {'POINTER', 'COLLECTION'}:
            line += "  (read only)"
        lines.append(line)
    text = "\n".join(lines)
    return text if len(text) <= 7000 else text[:7000] + "\n... (ask about one part of it to see the rest)"


def _setter(path, value):
    """A function that will make one change, after everything about it has been checked."""
    steps = _steps(path)
    if len(steps) < 2:
        raise ToolError("{:s} is not one setting".format(path))
    parent = _walk(steps[:-1])
    is_name, key = steps[-1]
    if is_name:
        if key in _BLOCKED:
            raise ToolError("{:s} is not open to the assistant".format(key))
        prop = parent.bl_rna.properties.get(key) if hasattr(parent, "bl_rna") else None
        if prop is None:
            raise ToolError("there is no setting {:s}; get_settings lists them".format(path))
        if prop.type == 'POINTER':
            collection = _POINTERS.get(prop.fixed_type.identifier)
            if prop.is_readonly or collection is None:
                raise ToolError("{:s} cannot be pointed at something else".format(path))
            target = None if value is None else getattr(bpy.data, collection).get(value)
            if value is not None and target is None:
                raise ToolError("there is no {:s} called {!r}".format(prop.fixed_type.identifier.lower(), value))
            return lambda: setattr(parent, key, target)
        if prop.is_readonly or prop.type == 'COLLECTION':
            raise ToolError("{:s} cannot be changed directly".format(path))
        converted = convert(prop, value, path)
        _bearable(parent, key, converted)
        return lambda: setattr(parent, key, converted)
    try:
        current = parent[key]
    except (KeyError, IndexError, TypeError):
        raise ToolError("there is no item {!r} in {:s}".format(key, path)) from None
    if isinstance(current, (bool, int, float)) and isinstance(value, (bool, int, float)) and math.isfinite(value):
        value = type(current)(value)
    elif not (isinstance(current, str) and isinstance(value, str)):
        raise ToolError("{:s} takes the same kind of value as it has now: {!s}".format(path, _show(current)))

    def apply():
        parent[key] = value
    return apply


def _bearable(modifier, key, value):
    """Refuse a modifier setting that would fill the memory: the program does not say no then, it ends."""
    if isinstance(modifier, bpy.types.SubsurfModifier) and key in {"levels", "render_levels"} and value > 6:
        raise ToolError("smoothing goes to 6 levels: each one makes four times as many points")
    if isinstance(modifier, bpy.types.ArrayModifier) and key == "count" and getattr(modifier.id_data, "type", "") == 'MESH':
        _within_room(len(modifier.id_data.data.vertices) * value)


def _within_room(wanted):
    most = room.points()
    if wanted > most:
        raise ToolError("that would make about {:.3g} million points, and it can be {:s}. Use smaller numbers".format(wanted / 1e6, room.told(most)))


def _fits(command, values):
    """The same for the commands that multiply points, before they run."""
    obj = bpy.context.view_layer.objects.active
    if command in {"mesh.subdivide", "object.subdivision_set"} and obj is not None and obj.type == 'MESH':
        obj.update_from_editmode()
        chosen = [False] * len(obj.data.vertices)
        obj.data.vertices.foreach_get("select", chosen)
        if command == "mesh.subdivide":
            _within_room(sum(chosen) * (values.get("number_cuts", 1) + 1) ** 2)
        else:
            _within_room(len(chosen) * 4 ** min(abs(values.get("level", 1)), 12))
    elif command == "mesh.primitive_grid_add":
        _within_room(values.get("x_subdivisions", 10) * values.get("y_subdivisions", 10))
    elif command == "mesh.primitive_ico_sphere_add":
        _within_room(10 * 4 ** (min(values.get("subdivisions", 2), 20) - 1))
    elif command == "mesh.primitive_uv_sphere_add":
        _within_room(values.get("segments", 32) * values.get("ring_count", 16))


def points_at_files(changes):
    """Whether any of these changes sets where a file is read from or written to."""
    for change in changes if isinstance(changes, list) else ():
        try:
            steps = _steps(change["path"])
            prop = _walk(steps[:-1]).bl_rna.properties[steps[-1][1]]
        except (ToolError, KeyError, TypeError, AttributeError, IndexError):
            continue
        if prop.subtype in _PATHS:
            return True
    return False


def quoted(name):
    """A name as it goes into the path of a setting."""
    return "'{:s}'".format(name) if '"' in name else '"{:s}"'.format(name)


def _modified(changes):
    """The meshes whose modifiers are about to be set, each with the values to put back if too much would come of it."""
    found = {}
    for change in changes:
        steps = _steps(change["path"])
        for i in range(2, len(steps)):
            if steps[i - 1] == (True, "modifiers") and not steps[i][0] and i == len(steps) - 2 and steps[-1][0]:
                modifier = _walk(steps[:i + 1])
                obj, value = modifier.id_data, getattr(modifier, steps[-1][1])
                if isinstance(obj, bpy.types.Object) and isinstance(value, (bool, int, float, str)):
                    found.setdefault(obj, []).append((modifier, steps[-1][1], value))
    return list(found.items())


def set_settings(changes):
    if not changes:
        raise ToolError("give at least one change")
    setters = [_setter(change["path"], change.get("value")) for change in changes]  # All, before any is made.
    before = [_show(_walk(_steps(change["path"]))) for change in changes]
    shaped = _modified(changes)
    done = []
    for change, apply in zip(changes, setters):
        try:
            apply()
        except (TypeError, ValueError, AttributeError, KeyError) as ex:
            raise ToolError("{:s}: {!s} ({:s} were changed)".format(
                change["path"], ex, ", ".join(done) or "no settings")) from None
        done.append(change["path"])
    for obj, was in shaped:
        try:
            room.check(obj)
        except ToolError:
            for modifier, key, value in was:
                setattr(modifier, key, value)
            raise
    bpy.context.view_layer.update()
    return "set " + ", ".join("{:s} = {:s} (was {:s})".format(p, _show(_walk(_steps(p))), old)
                              for p, old in zip(done, before))[:3000]
