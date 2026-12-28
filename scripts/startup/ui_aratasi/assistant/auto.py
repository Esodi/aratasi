# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Auto mode: the assistant goes ahead without a yes for each step.

What it does in the scene can always be taken back, by Undo and by the copy that is kept before
each request. What cannot be taken back still gets a question: deleting or overwriting files,
starting programs, going online, and changing or closing aratasi itself. A script is read for
these before it runs. This catches what a model does by mistake; it is not a wall around it.
"""

import ast
import os
import re

import bpy

from . import commands

_FILES = "it may delete, move or overwrite files"
_CODE = "it runs code that cannot be read beforehand"
_PROGRAM = "it may close or change aratasi itself"

# Commands beyond the scene that auto mode may use: bringing things in, writing new files, rendering.
_FINE = re.compile(r"save|export|import|(^|_)open|append|(^|_)link|mixdown|unpack|bake|simulation_nodes|render")
_FINE_GROUPS = frozenset((
    "import_scene", "import_mesh", "import_curve", "import_anim", "export_scene", "export_mesh", "export_anim", "render", "sound", "ptcache"))
_NEVER = re.compile(
    r"homefile|userpref|factory|quit|preset|script|asset|relocate|addon|extension|url|path_open|open_mainfile|revert|recover|external|keyconfig|"
    r"project_edit|proxy|clipboard|text_paste|text_copy|text_cut")
_WRITES = re.compile(r"save|export|mixdown")

_MODULES = frozenset((
    "bpy", "bmesh", "mathutils", "bpy_extras", "bl_math", "gpu", "gpu_extras", "blf", "idprop", "imbuf", "aud", "numpy", "math", "cmath", "random",
    "statistics", "fractions", "decimal", "json", "re", "string", "textwrap", "itertools", "functools", "collections", "operator", "copy", "bisect",
    "heapq", "enum", "typing", "types", "dataclasses", "contextlib", "abc", "time", "datetime", "colorsys", "struct", "array", "hashlib", "uuid", "traceback",
    "warnings", "sys", "os", "pathlib", "glob", "tempfile", "__future__"))
_OS = frozenset((
    "path", "sep", "listdir", "scandir", "walk", "getcwd", "makedirs", "mkdir", "linesep", "pardir", "curdir", "extsep", "fspath", "stat", "cpu_count"))
_CALLS = frozenset(("exec", "eval", "compile", "__import__", "breakpoint", "globals", "locals", "vars"))
_WRITERS = frozenset(("save", "save_render", "savez", "savez_compressed", "savetxt", "tofile", "memmap", "write_text", "write_bytes"))
_PATHLIB = frozenset(("unlink", "rmdir", "rename", "replace", "touch", "chmod", "symlink_to", "hardlink_to"))
_ASKING = re.compile(r"aratasi_(ask_first|auto|accept)|assistant_(ask_first|auto|accept|answer)|ui_aratasi")


def _command(command, arguments, known=True):
    """Why a command still needs a yes, or an empty text. ``known`` is whether all its arguments could be read."""
    arguments = arguments if isinstance(arguments, dict) else {}
    group, _dot, name = command.partition(".")
    if group == "aratasi":
        return _PROGRAM
    if not commands.reaches_outside(command, arguments):
        return "" if known or not _WRITES.search(command) else _FILES
    if command in commands._PRIVATE:
        return "it uses the clipboard or opens a window for files"
    if _NEVER.search(name) or not (group in _FINE_GROUPS or _FINE.search(name)):
        return _PROGRAM if group in {"wm", "preferences", "extensions", "screen", "workspace", "script", "text", "console"} else \
            "this command reaches beyond the scene"
    if any(isinstance(value, (list, tuple)) and key != "files" and any(isinstance(item, dict) for item in value) for key, value in arguments.items()):
        return _CODE  # Lists of settings are how some commands take text that they then run.
    if _WRITES.search(command):
        if not known:
            return _FILES
        for key in ("filepath", "directory", "filename"):
            path = arguments.get(key)
            if isinstance(path, str) and path and _another_file(path):
                return "a file with this name exists already and would be overwritten"
    return ""


def _another_file(path):
    path = bpy.path.abspath(path)
    # The open project itself is safe: how it was before the request is kept.
    return os.path.isfile(path) and os.path.normcase(os.path.abspath(path)) != os.path.normcase(os.path.abspath(bpy.data.filepath or "."))


def _dotted(node):
    """``a.b.c`` for such an expression, or an empty text."""
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    return ".".join([node.id, *reversed(names)]) if isinstance(node, ast.Name) else ""


def script(code):
    """Why this script still needs a yes, or an empty text."""
    try:
        tree = ast.parse(code)
    except (SyntaxError, ValueError):
        return ""  # It cannot run, and the model is told so.
    known = {}  # What names stand for, as far as modules go.
    inside = {id(node.value) for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    calls = {id(node.func): node for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for name in node.names:
                if name.name.split(".")[0] not in _MODULES:
                    return "it uses {:s}, which can reach beyond aratasi".format(name.name)
                known[name.asname or name.name.split(".")[0]] = name.name if name.asname else name.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level or module.split(".")[0] not in _MODULES:
                return "it uses {:s}, which can reach beyond aratasi".format(module or "another part of the program")
            for name in node.names:
                if name.name == "*" and module in {"os", "bpy", "sys"} or module == "os" and name.name not in _OS or \
                        module == "sys" and name.name == "modules" or module == "numpy" and name.name in _WRITERS:
                    return _FILES if module in {"os", "numpy"} else _CODE
                known[name.asname or name.name] = "{:s}.{:s}".format(module, name.name)
    paths = "pathlib" in {value.split(".")[0] for value in known.values()}

    def meaning(node):
        first, dot, rest = _dotted(node).partition(".")
        return known.get(first, first) + dot + rest if first else ""
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and _ASKING.search(node.value):
            return _PROGRAM
        if isinstance(node, ast.Name):
            if node.id in _CALLS or node.id in {"__builtins__", "__loader__", "__spec__"}:
                return _CODE
            if known.get(node.id) in {"os", "sys", "bpy.ops"} and id(node) not in inside:
                return _CODE  # Handed on, so what is done with it cannot be read here.
            if node.id == "open" and id(node) not in calls:
                return _CODE
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.Delete)):
            for target in node.targets if not isinstance(node, ast.AugAssign) else [node.target]:
                if any(isinstance(part, ast.Attribute) and part.attr in {"preferences", "addons"} for part in ast.walk(target)):
                    return "it changes the settings of aratasi"
        if isinstance(node, ast.Attribute):
            whole = meaning(node)
            if node.attr.startswith("__") and node.attr not in {"__name__", "__doc__", "__class__", "__init__", "__len__"} or _ASKING.search(node.attr):
                return _CODE if node.attr.startswith("__") else _PROGRAM
            if whole.startswith("os.") and whole.split(".")[1] not in _OS:
                return _FILES if whole.split(".")[1] in {"remove", "unlink", "rmdir", "removedirs", "rename", "renames", "replace", "truncate"} else \
                    "it may start another program or change this computer"
            if whole.startswith("sys.modules") or node.attr == "as_module":
                return _CODE
            if whole == "bpy.ops" and id(node) not in inside:
                return _CODE
            if whole.startswith("bpy.ops.") and whole.count(".") == 3:
                call, arguments, read = calls.get(id(node)), {}, True
                for word in call.keywords if call is not None else ():
                    try:
                        arguments[word.arg or ""] = ast.literal_eval(word.value)
                    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
                        read = read and word.arg not in {None, "filepath", "directory", "filename"}
                why = _command(whole[len("bpy.ops."):], arguments, read)
                if why:
                    return why
            elif whole.startswith("bpy.ops.") and whole.count(".") == 2 and id(node) not in inside:
                return _CODE
            elif node.attr in _WRITERS and id(node) in calls or whole.endswith("libraries.write") or paths and node.attr in _PATHLIB and id(node) in calls:
                return _FILES
        if isinstance(node, ast.Call):
            called = meaning(node.func)
            if called == "open" or called == "bpy.utils.execfile" or isinstance(node.func, ast.Attribute) and node.func.attr == "open" and paths:
                way = node.args[1] if len(node.args) > 1 else next((word.value for word in node.keywords if word.arg == "mode"), None)
                if isinstance(node.func, ast.Attribute):
                    way = node.args[0] if node.args else way
                if called == "bpy.utils.execfile" or way is not None and not (isinstance(way, ast.Constant) and re.fullmatch(r"r?[bt]?r?", str(way.value))):
                    return _FILES
            if called in {"getattr", "setattr"} and node.args and (meaning(node.args[0]) + ".").startswith(("os.", "sys.", "bpy.ops.")):
                return _CODE
            if called in {"bpy.utils.register_module", "bpy.utils.load_scripts", "bpy.app.timers.unregister"}:
                return _PROGRAM
    return ""


def stops(name, arguments):
    """Why this call needs a yes although auto mode is on, or an empty text."""
    arguments = arguments or {}
    if name == "run_python":
        return script(arguments.get("code", ""))
    if name == "run_command":
        return _command(str(arguments.get("command", "")).replace("bpy.ops.", ""), arguments.get("arguments"))
    return ""
