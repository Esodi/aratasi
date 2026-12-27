# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The project folder for the assistant. It learns names from the folder the person opened and nothing
beyond it, and a file only comes into the scene if the person pointed at it or says yes.
"""

import bpy

from .. import project
from .base import ToolError, find_mesh, one_line

pointed = set()  # The files named with an @ in the present request.


def _entry(text):
    if not project.root():
        raise ToolError("no project folder is open; the person can open one in the Project list")
    found = project.find_file(text)
    if found is None:
        raise ToolError("there is no one file called {!r} in the project; list_files shows the names".format(one_line(text)))
    return found


def list_files(args):
    if not project.root():
        raise ToolError("no project folder is open; the person can open one in the Project list")
    folder = args.get("folder", "").strip().strip("/\\")
    start = ""
    if folder and folder != ".":
        entry = _entry(folder)
        if entry.kind != 'FOLDER':
            raise ToolError("{!r} is a file".format(one_line(folder)))
        start = project.relative(entry.path).lower() + "/"
    lines = []
    known = [entry for entry in project.everything() if project.relative(entry.path).lower().startswith(start)]
    for entry in known[:200]:
        name = one_line(project.relative(entry.path))
        lines.append(name + "/" if entry.kind == 'FOLDER' else "{:s} [{:s}, {:s}]".format(
            name, project.words_for(entry.kind), size(entry.size)))
    if len(known) > 200:
        lines.append("... and {:d} more; give a folder to see fewer".format(len(known) - 200))
    return "\n".join(lines) or "nothing yet"


def size(count):
    return "{:.1f} MB".format(count / 1e6) if count >= 1e6 else "{:.0f} KB".format(max(count / 1e3, 1))


def asks(args):
    """Whether bringing this file in needs a yes: not if the person pointed at it in this request."""
    entry = project.find_file(args.get("file", ""))
    return entry is not None and entry.path not in pointed


def bring_file(args):
    entry = _entry(args["file"])
    if not project.can_bring(entry.kind):
        raise ToolError("a {:s} cannot be put into the scene".format(project.words_for(entry.kind)))
    try:
        names = project.bring(entry.path)
    except RuntimeError as ex:
        raise ToolError(one_line(str(ex).replace(project.root(), ""))[:300]) from None
    return "brought in from {:s}: {:s}".format(one_line(project.relative(entry.path)), ", ".join(names[:40]))


def name_part(args):
    obj = find_mesh(args["name"])
    if obj.mode != 'EDIT':
        raise ToolError("choose the points first, with select_mesh")
    if args["part"] in obj.vertex_groups:
        raise ToolError("{:s} already has a part called {!r}".format(obj.name, args["part"]))
    name = project.name_part(obj, args["part"])
    if not name:
        raise ToolError("no points are selected; use select_mesh first")
    return "{:d} points of {:s} are now the part {!r}".format(len(project.points_of(obj, name)), obj.name, name)


def note(text):
    """What the model needs to know about what the person points at in ``text``, and what is chosen."""
    pointed.clear()
    bpy.context.view_layer.update()  # Or what was deleted a moment ago would still be among the objects, as nothing.
    lines = []
    for target in project.mentions(text)[:12]:
        lines.append("@{:s} is {:s}.".format(one_line(target.label), project.describe(target)))
        if target.path and target.kind != 'FOLDER':
            pointed.add(target.path)
    chosen = [obj.name for obj in bpy.context.view_layer.objects if obj.select_get()][:12]
    if chosen:
        lines.append("Chosen in the scene now, and meant by words like it or this: {:s}.".format(
            ", ".join('"{:s}"'.format(one_line(name)) for name in chosen)))
    return "({:s})".format("\n".join(lines)) if lines else ""
