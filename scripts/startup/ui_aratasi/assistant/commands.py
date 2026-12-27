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
from . import maths
from .base import ToolError, find, in_viewport, one_line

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

_index = []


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
    raise ToolError("there is no command called {!r}; search with find_commands".format(command))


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
        return "No command matches all of those words. Try fewer or different words."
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
                value = json.loads(value)  # Small models send numbers as text.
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


@contextlib.contextmanager
def _editor_for(group, operator, command):
    """The place a command can run: the 3D view, or else the editor its group belongs to."""
    borrowed = None
    override = {}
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
                raise ToolError("{:s} cannot run now. Check which mode, object and selection it needs "
                                "(command_help), then set them.".format(command))
            yield
    finally:
        if borrowed is not None:
            borrowed[0].type = borrowed[1]


def run_command(command, arguments, object_name="", mode=""):
    group, _name, operator, rna = _lookup(command)
    values = _arguments(rna, arguments, command)
    with in_viewport():
        if object_name:
            stages.make_active(bpy.context, find(object_name))
        if mode:
            if bpy.context.view_layer.objects.active is None:
                raise ToolError("there is no active object to put in {:s} mode".format(mode))
            stages.set_mode(mode)
        before = _shape()
        with _editor_for(group, operator, command):
            try:
                result = operator('EXEC_DEFAULT', **values)
            except (RuntimeError, TypeError, ValueError) as ex:
                raise ToolError("{:s}: {!s}".format(command, ex)) from None
        after = _shape()
    if 'CANCELLED' in result:
        raise ToolError("{:s} did nothing. It may need another selection or other arguments.".format(command))
    return "{:s} {:s}. {:s}".format(command, "started" if 'RUNNING_MODAL' in result else "done", _changes(before, after))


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


def set_settings(changes):
    if not changes:
        raise ToolError("give at least one change")
    setters = [_setter(change["path"], change.get("value")) for change in changes]  # All, before any is made.
    before = [_show(_walk(_steps(change["path"]))) for change in changes]
    done = []
    for change, apply in zip(changes, setters):
        try:
            apply()
        except (TypeError, ValueError, AttributeError, KeyError) as ex:
            raise ToolError("{:s}: {!s} ({:s} were changed)".format(
                change["path"], ex, ", ".join(done) or "no settings")) from None
        done.append(change["path"])
    bpy.context.view_layer.update()
    return "set " + ", ".join("{:s} = {:s} (was {:s})".format(p, _show(_walk(_steps(p))), old)
                              for p, old in zip(done, before))[:3000]
