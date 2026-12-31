# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The project list: everything in the scene and every file of the project folder, by name.

A click chooses, a second click renames, the right button says what else can be done, and the @
points the assistant at it. What the names mean is decided in :mod:`ui_aratasi.project`.
"""

import os
import time

import bpy
from bpy_extras import view3d_utils

from .. import lighting, project, state
from ..seldom import MANY, seldom
from . import paint, parts, shell, thumbs, ui, work
from .ui import io

ROW = 29
_ALIKE = 12  # Copies of one thing from which on they are told in one row.
_folded = {"scene": False, "files": False}  # Section or row: whether it is folded. Rows are, until opened.
_last = {"row": "", "at": 0.0}
_look = {"path": "", "picture": None}  # The picture file shown on the sheet.


class Row:
    __slots__ = ("id", "depth", "text", "icon", "target", "inner", "click", "chosen", "dim", "texture", "note")

    def __init__(self, id, depth, text, icon, *, target=None, inner=False, click=None, chosen=False, dim=False, texture=None, note=""):
        self.id, self.depth, self.text, self.icon, self.target = id, depth, text, icon, target
        self.inner, self.click, self.chosen, self.dim, self.texture, self.note = inner, click, chosen, dim, texture, note


def toggle(_context=None):
    state.put("project_panel", not state.data["project_panel"])
    io.close()


def _is_open(id):
    return not _folded.get(id, True)


def _fold(id):
    _folded[id] = not _folded.get(id, True)


# -----------------------------------------------------------------------------
# What is in the list

def _scene_rows(context):
    objects = [obj for obj in context.view_layer.objects if lighting.FLOOR_TAG not in obj]
    present = set(objects)
    inner = {}
    for obj in objects:
        inner.setdefault(obj.parent if obj.parent in present else None, []).append(obj)
    order = {'THING': 0, 'LAMP': 1, 'CAMERA': 2}
    labels = {(t.kind, t.owner, t.name): t for t in project.targets(files=False)}

    def target(kind, name, owner=""):
        # A material is the same wherever it is used.
        return labels.get((kind, "" if kind == 'MATERIAL' else owner, name)) or project.Target(kind, name, name, owner)

    def walk(parent, depth):
        here = sorted(inner.get(parent, ()), key=lambda o: (order[project.kind_of_object(o)], project._natural(o.name)))
        # Many copies of one thing are one row, which opens like the others. The first of them and what is chosen have their own.
        alike = {}
        for obj in here:
            if obj.type == 'MESH' and obj not in inner:
                alike.setdefault(obj.data.name, []).append(obj)
        alike = {members[0].name: [obj for obj in members[1:] if not obj.select_get()] for members in alike.values() if len(members) >= _ALIKE}
        folded = {obj.name for members in alike.values() for obj in members}
        for obj in here:
            if obj.name in folded:
                continue
            yield from one(obj, depth)
            if obj.name in alike:
                id = "copies." + obj.name
                yield Row(id, depth, "{:,d} more like it".format(len(alike[obj.name])), "copy", target=target('THING', obj.name), inner=True,
                          click=lambda c, id=id: _fold(id))
                if _is_open(id):
                    for other in alike[obj.name]:
                        yield from one(other, depth + 1)

    def one(obj, depth):
        kind = project.kind_of_object(obj)
        named, effects = project.parts_of(obj), list(obj.modifiers)
        materials = [slot.material.name for slot in obj.material_slots if slot.material]
        id = "thing." + obj.name
        yield Row(id, depth, obj.name, "words" if obj.type == 'FONT' else target(kind, obj.name).icon,
                  target=target(kind, obj.name), inner=bool(named or effects or materials or obj in inner),
                  click=lambda c, name=obj.name: _choose(c, name), chosen=obj.select_get(), dim=not obj.visible_get(),
                  texture=obj.name if work.is_thing(obj) else None)
        if not _is_open(id):
            return
        for part in named:
            yield Row("part.{:s}/{:s}".format(obj.name, part), depth + 1, part, "points", target=target('PART', part, obj.name),
                      click=lambda c, name=obj.name, part=part: _choose_part(c, bpy.data.objects[name], part), note="part")
        for name in materials:
            yield Row("material.{:s}/{:s}".format(obj.name, name), depth + 1, name, "ball", target=target('MATERIAL', name, obj.name),
                      click=lambda c, name=obj.name: _choose(c, name), note="material")
        for effect in effects:
            yield Row("effect.{:s}/{:s}".format(obj.name, effect.name), depth + 1, effect.name, "nodes",
                      target=target('EFFECT', effect.name, obj.name), click=lambda c, name=obj.name: _choose(c, name),
                      dim=not effect.show_viewport, note="effect")
        yield from walk(obj, depth + 1)
    yield from walk(None, 0)


def _file_rows(folder, depth=0, base=None):
    base = base or project.root()
    for entry in project.entries(folder):
        way = project.relative(entry.path, base)
        id = "path." + way
        is_folder = entry.kind == 'FOLDER'
        here = bool(bpy.data.filepath) and os.path.normcase(entry.path) == os.path.normcase(os.path.normpath(bpy.data.filepath))
        yield Row(id, depth, entry.name, project.icon_for(entry.kind), inner=is_folder, chosen=here, note="open" if here else "",
                  target=project.Target(entry.kind, way, entry.name, path=entry.path),
                  click=(lambda c, id=id: _fold(id)) if is_folder else None)
        if is_folder and _is_open(id) and depth < 12:
            yield from _file_rows(entry.path, depth + 1, base)


def _found_rows(words):
    """Everything whose name has the words, without its place in the tree."""
    words = words.lower().split()
    for target in project.targets():
        if all(word in target.label.lower() for word in words):
            obj = bpy.context.scene.objects.get(target.owner or target.name) if not target.path and target.kind != 'MATERIAL' else None
            click = None
            if target.kind == 'PART':
                click = lambda c, obj=obj, part=target.name: _choose_part(c, obj, part)
            elif obj is not None:
                click = lambda c, obj=obj: parts._choose(c, obj)
            yield Row("found." + target.label, 0, target.label, target.icon, target=target, click=click)


def _choose(context, name):
    obj = context.scene.objects.get(name)
    if obj is not None:
        parts._choose(context, obj)


def _choose_part(context, obj, part):
    if shell.stage(context) != 'MODEL':
        work.go(context, 'MODEL')
    project.choose_part(context, obj, part)


# -----------------------------------------------------------------------------
# The list

def panel(drawn):
    if not parts.panel_shown():
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    x, y, w = parts.MARGIN * s / 2, parts.MARGIN * s / 2, parts.PANEL * s
    top = p.height - (parts.HEADER + 4) * s
    p.sheet(x, y, w, top - y, 20 * s)
    drawn.block("project", x, y, w, top - y)
    inner, width = x + 12 * s, w - 24 * s
    p.text(inner + 6 * s, top - 33 * s, "Project", 17, "ink", bold=True)
    drawn.sign("project.close", x + w - 42 * s, top - 42 * s, 30 * s, "close", toggle, tip="Close the list")
    drawn.sign("project.names", x + w - 74 * s, top - 42 * s, 30 * s, "tag", lambda c: state.put("show_names", not state.data["show_names"]),
               on=state.data["show_names"], tip="Write the names over the things in the scene")
    typed = io.text if io.focus == "project.find" else ""
    drawn.field("project.find", inner, top - 84 * s, width, 32 * s, "", lambda c, text: None, hint="Find by name", icon="search", size=13, list=True)
    list_top = top - 92 * s
    height = list_top - y - 8 * s

    lines = []  # A row, or a heading as (id, words, buttons)
    if typed.strip():
        lines += list(_found_rows(typed))[:200] or [("none", "Nothing has that name", ())]
    else:
        folder = project.root()
        lines.append(("scene", "In the scene", ()))
        if not _folded["scene"]:
            active = context.view_layer.objects.active
            lines += seldom("rows", lambda: list(_scene_rows(context)), active.name if active is not None else "",
                            tuple(id for id, is_folded in _folded.items() if not is_folded)) or [("empty", "Nothing here yet", ())]
        signs = (("new", "plus", "New folder", _new_folder), ("change", "folder_sign", "Open another folder", _pick_folder),
                 ("leave", "close", "Close this folder. Nothing is deleted", lambda c: project.open_folder(""))) if folder else ()
        lines.append(("files", os.path.basename(folder) or folder if folder else "Files", signs))
        if folder and not _folded["files"]:
            lines += list(_file_rows(folder)) or [("empty", "This folder is empty", ())]
    footer = 0 if project.root() or typed.strip() else 172 * s
    content = len(lines) * ROW * s + footer + 10 * s
    at = drawn.scrolled("project.list", x + 4 * s, y + 8 * s, w - 8 * s, height, content)
    bottom = y + 8 * s
    for line in lines:
        at -= ROW * s
        if at > list_top or at + ROW * s < bottom:
            continue
        if isinstance(line, Row):
            _row(drawn, inner, at, width, line)
        else:
            _heading(drawn, inner, at, width, *line)
    if footer:
        _no_folder(drawn, inner, at, width)
    drawn.scrolled_end()


def _heading(drawn, x, y, w, id, words, signs):
    p, s = drawn.p, drawn.s
    if id not in _folded:
        p.text(x + 24 * s, y + 9 * s, words, 13, "quiet", width=w - 30 * s)
        return
    drawn.zone("fold." + id, x, y, w, ROW * s, click=lambda c: _folded.__setitem__(id, not _folded[id]))
    p.icon("right" if _folded[id] else "down", x + 4 * s, y + 10 * s, 10 * s, 'QUIET')
    p.text(x + 20 * s, y + 9 * s, words, 12.5, "quiet", bold=True, width=w - (28 + 27 * len(signs)) * s)
    right = x + w
    for key, icon, tip, action in reversed(signs):
        right -= 27 * s
        drawn.sign("project." + key, right, y + 2 * s, 25 * s, icon, action, tip=tip)


def _row(drawn, x, y, w, row):
    p, s, h = drawn.p, drawn.s, ROW * drawn.s
    left = x + min(row.depth, 8) * 15 * s
    if io.focus == "name." + row.id:
        drawn.field("name." + row.id, left + 16 * s, y + 1 * s, x + w - left - 16 * s, h - 2 * s, row.target.name,
                    lambda c, text: _rename(row.target, text), size=13, radius=8 * s)
        return
    at_id, eye_id, fold_id = "at." + row.id, "hide." + row.target.name, "fold." + row.id
    drawn.zone(row.id, x, y, w, h, click=lambda c: _click(c, row), tip="", menu=lambda c, px, py: _menu(row, px, py))
    hover = io.hover in {row.id, at_id, fold_id} or io.hover == eye_id and row.id.startswith("thing.")
    if row.chosen:
        p.rect(x, y + 1 * s, w, h - 2 * s, "tint", 8 * s)
    elif hover:
        p.rect(x, y + 1 * s, w, h - 2 * s, "hover", 8 * s)
    if row.inner:
        p.icon("down" if _is_open(row.id) else "right", left + 4 * s, y + h / 2 - 5 * s, 10 * s, 'QUIET')
        drawn.zone(fold_id, left - 2 * s, y, 20 * s, h, click=lambda c: _fold(row.id))
    size = 20 * s
    pictured = bpy.context.scene.objects.get(row.texture) if row.texture is not None else None
    texture = thumbs.of(pictured, 40) if pictured is not None else None
    dim = 0.45 if row.dim else 1.0
    if texture is not None:
        p.picture(texture, left + 18 * s, y + h / 2 - size / 2, size, size, alpha=dim)
    else:
        p.icon(row.icon, left + 20 * s, y + h / 2 - 8 * s, 16 * s, alpha=dim)
    signs = 0
    if hover or row.dim and row.id.startswith("thing."):
        right = x + w - 27 * s
        if hover:
            drawn.zone(at_id, right, y + 2 * s, 25 * s, h - 4 * s, click=lambda c: _point(row.target),
                       tip="Point the assistant at it")
            if io.hover == at_id:
                p.rect(right, y + 2 * s, 25 * s, h - 4 * s, "accent", 7 * s)
            p.text(right + 12.5 * s, y + 10 * s, "@", 14, "on_accent" if io.hover == at_id else "accent", bold=True, align='CENTER')
        signs = 30 * s
        if row.id.startswith("thing."):
            obj = bpy.context.scene.objects.get(row.target.name)
            if obj is not None:
                drawn.sign(eye_id, right - 27 * s, y + 2 * s, 25 * s, "eye_off" if row.dim else "eye", lambda c: parts._hide(obj),
                           tip="Show it" if row.dim else "Hide it")
                signs = 57 * s
    room = x + w - left - 44 * s - signs
    end = p.text(left + 44 * s, y + 9.5 * s, row.text, 13.5, "ink", bold=row.chosen, width=room, alpha=dim)
    if row.note and not signs and end < room - 60 * s:
        p.text(x + w - 8 * s, y + 9.5 * s, row.note, 11.5, "quiet", align='RIGHT')


def _no_folder(drawn, x, y, w):
    p, s = drawn.p, drawn.s
    y -= p.paragraph(x + 6 * s, y - 2 * s, "Keep scenes, models, pictures and renders together in one folder, and see all of them here.",
                     w - 12 * s, 13, "quiet") + 12 * s
    for id, words, icon, action in (("open", "Open a folder", "folder", _pick_folder), ("make", "New project folder", "plus", _make_project)):
        y -= 36 * s
        drawn.button("project." + id, x + 2 * s, y, w - 4 * s, 33 * s, words, action, icon=icon, kind='SOFT', size=13.5, align='LEFT')
        y -= 4 * s


def _click(context, row):
    """Once chooses, twice renames. A file shows what it is and what it is good for."""
    now = time.monotonic()
    twice = _last["row"] == row.id and now - _last["at"] < 0.45
    _last.update(row=row.id, at=now)
    if io.focus:
        ui.stop_typing()
    if twice and not row.target.path and not row.id.startswith("copies."):
        begin_rename(row.id, row.target)
    elif row.click is not None:
        row.click(context)
    else:
        box = io.zone(row.id)
        _menu(row, parts.PANEL * _scale() + 6, box.box[1] + box.box[3] if box else 200)


def _scale():
    return parts._scale(0, 0)


def begin_rename(id, target):
    shell.later(lambda: ui.begin_typing("name." + id, target.name), 0.02)


def _rename(target, text):
    if text.strip() == target.name:
        return
    problem = project.rename(target, text)
    if problem:
        work.say(problem)
    elif not target.path:
        ui.undo_step("Rename")


def _point(target):
    from . import talk
    talk.point_at(target)


def show(target):
    """Open the list where a target is in it."""
    state.put("project_panel", True)
    _folded["scene"] = False
    if target.owner:
        obj = bpy.context.scene.objects.get(target.owner)
        while obj is not None:
            _folded["thing." + obj.name] = False
            obj = obj.parent


# -----------------------------------------------------------------------------
# What can be done with one of them

def _menu(row, x, y):
    if io.focus:
        ui.stop_typing()
    io.open, io.open_data = "entry", (x, y, row.id, row.target)


def _actions(row_id, target):
    """Rows of id, word, icon, action; None is a line between them."""
    point = ("point", "Point the assistant at it", "spark", lambda c: _point(target))
    rename = ("rename", "Rename", "pen", lambda c: (show(target), begin_rename(_row_of(row_id, target), target)))
    if target.path:
        folder = target.path if target.kind == 'FOLDER' else os.path.dirname(target.path)
        where = ("where", "Show it in its folder", "page", lambda c: bpy.ops.wm.path_open(filepath=folder))
        first = []
        if target.kind == 'SCENE':
            first.append(("open", "Open this scene", "leaf", lambda c: _open_scene(target.path)))
        if project.can_bring(target.kind):
            first.append(("bring", "Put it into the scene", "plus", lambda c: _bring(target.path)))
        if target.kind == 'PICTURE':
            first.append(("model", "Let the assistant work from it", "photo", lambda c: _work_from(target.path)))
        if target.kind in {'PICTURE', 'FILM', 'SOUND', 'TEXT'}:
            first.append(("see", "Open in its own program", "eye", lambda c: bpy.ops.wm.path_open(filepath=target.path)))
        if target.kind == 'FOLDER':
            first.append(("inner", "New folder in it", "plus", lambda c: _new_folder(c, target.path)))
        return first + [None, point, rename, where]
    if target.kind == 'MATERIAL':
        return [point, rename]
    owner = bpy.context.scene.objects.get(target.owner or target.name)
    if owner is None:
        return []
    if target.kind == 'PART':
        return [("points", "Choose its points", "points", lambda c: _choose_part(c, owner, target.name)), None, point, rename, None,
                ("forget", "Forget this part's name", "close", lambda c: _forget_part(owner, target.name))]
    if target.kind == 'EFFECT':
        effect = owner.modifiers.get(target.name)
        shown = effect is not None and effect.show_viewport
        return [point, rename, None,
                ("off", "Turn it off" if shown else "Turn it on", "eye_off" if shown else "eye", lambda c: _switch(owner, target.name)),
                ("remove", "Take it away", "bin", lambda c: _remove_effect(owner, target.name))]
    return [("fit", "Look at it", "fit", lambda c: (parts._choose(c, owner), work.ui_fit(c))), None, point, rename, None,
            ("hide", "Hide" if owner.visible_get() else "Show", "eye", lambda c: parts._hide(owner)),
            ("copy", "Copy", "copy", lambda c: (parts._choose(c, owner), work.copy_selection(c))),
            ("delete", "Delete", "bin", lambda c: (parts._choose(c, owner), work.delete_selection(c)))]


def _row_of(id, target):
    """The row in the tree for a row among the things found by name."""
    if not id.startswith("found."):
        return id
    if target.path:
        way = target.label.split("/")
        for index in range(1, len(way)):
            _folded["path." + "/".join(way[:index])] = False
        return "path." + target.label
    if target.kind == 'MATERIAL':
        obj = next((o for o in bpy.context.scene.objects if any(m.material and m.material.name == target.name for m in o.material_slots)), None)
        if obj is not None:
            _folded["thing." + obj.name] = False
            return "material.{:s}/{:s}".format(obj.name, target.name)
    return ("{:s}.{:s}/{:s}".format(target.kind.lower(), target.owner, target.name) if target.owner else "thing." + target.name)


def entry_sheet(drawn):
    if io.open != "entry" or not io.open_data:
        return
    p, s = drawn.p, drawn.s
    at_x, at_y, row_id, target = io.open_data
    rows = _actions(row_id, target)
    picture = _picture_of(target)
    details = target.words.capitalize()
    if target.path and target.kind != 'FOLDER':
        try:
            info = os.stat(target.path)
            from ..assistant import files
            from . import home
            details += ", {:s}, {:s}".format(files.size(info.st_size), home._ago(info.st_mtime).lower())
        except OSError:
            details = "It is no longer there"
    elif target.owner:
        details += " of " + target.owner
    w = 272 * s
    shown_h = min(150 * s, (w - 28 * s) * picture[2] / picture[1]) if picture else 0
    h = sum(35 if row else 11 for row in rows) * s + 82 * s + (shown_h + 10 * s if picture else 0)
    x = min(max(at_x, 8 * s), p.width - w - 8 * s)
    y = min(max(at_y - h, 8 * s), p.height - h - 8 * s)
    x, top, w = parts._sheet(drawn, x, y, w, h, title=paint.fit(target.name, round(17 * s, 1), True, w - 40 * s))
    p.text(x + 4 * s, top - 4 * s, details, 12.5, "quiet", width=w - 8 * s)
    y = top - 16 * s
    if picture:
        texture, wide, high = picture
        shown_w = min(w, shown_h * wide / high)
        y -= shown_h
        p.picture(texture, x + (w - shown_w) / 2, y, shown_w, shown_h, radius=9 * s, encoded=True)
        y -= 10 * s
    for row in rows:
        if row is None:
            y -= 11 * s
            drawn.rule(x + 6 * s, y + 5 * s, w - 12 * s)
            continue
        y -= 35 * s
        id, word, icon, action = row

        def click(c, action=action):
            io.close()
            action(c)
        drawn.button("entry." + id, x, y + 1 * s, w, 33 * s, word, click, icon=icon, align='LEFT', size=13.5)


def _picture_of(target):
    if target.kind == 'SCENE':
        return thumbs.file(target.path)
    if target.kind != 'PICTURE':
        return None
    if _look["path"] != target.path:
        try:
            small = os.path.getsize(target.path) < 60e6
        except OSError:
            small = False
        _look.update(path=target.path, picture=thumbs.picture(target.path) if small else None)
    return _look["picture"]


def _open_scene(path):
    from . import home
    home._open(path)(bpy.context)


def _bring(path):
    def bring():
        try:
            names = project.bring(path)
        except RuntimeError as ex:
            work.say(str(ex).strip().splitlines()[-1][:120])
            return
        ui.undo_step("Put a file into the scene")
        work.arrive(bpy.context)
        work.ui_fit(bpy.context)
        work.say("Put in: " + ", ".join(names[:3]) + (" and {:d} more".format(len(names) - 3) if len(names) > 3 else ""))
    shell.later(bring, 0.02)


def _work_from(path):
    from .. import assistant
    from ..assistant import attach
    from . import talk
    attach.add([path], assistant.workplace())
    talk.open_column()
    work.say("The assistant can work from this file now")


def _forget_part(obj, part):
    group = obj.vertex_groups.get(part)
    if group is not None:
        obj.vertex_groups.remove(group)
        ui.undo_step("Forget the name of a part")


def _switch(obj, name):
    effect = obj.modifiers.get(name)
    if effect is not None:
        effect.show_viewport = effect.show_render = not effect.show_viewport
        ui.undo_step("Turn an effect on or off")


def _remove_effect(obj, name):
    effect = obj.modifiers.get(name)
    if effect is not None:
        obj.modifiers.remove(effect)
        ui.undo_step("Take away an effect")


def name_points(context):
    """From Reshape: give the chosen points a name, and let the person type it."""
    obj = context.edit_object
    name = project.name_part(obj, "Part") if obj is not None and obj.type == 'MESH' else ""
    if not name:
        work.say("Choose some points first")
        return
    ui.undo_step("Name a part")
    target = project.Target('PART', obj.name + "/" + name, name, obj.name)
    show(target)
    begin_rename("part.{:s}/{:s}".format(obj.name, name), target)


def rename_chosen(context):
    obj = context.view_layer.objects.active
    if obj is not None:
        target = project.Target(project.kind_of_object(obj), obj.name, obj.name)
        show(project.Target('THING', "", obj.name, obj.parent.name if obj.parent else ""))
        begin_rename("thing." + obj.name, target)


def target_of(obj):
    kind = project.kind_of_object(obj)
    return next((t for t in project.targets(files=False) if t.kind == kind and t.name == obj.name and not t.owner),
                project.Target(kind, obj.name, obj.name))


# -----------------------------------------------------------------------------
# The folder

def _pick_folder(_context):
    parts._open_dialog(lambda: bpy.ops.aratasi.project_open('INVOKE_DEFAULT'))


def _make_project(_context):
    parts._open_dialog(lambda: bpy.ops.aratasi.project_new('INVOKE_DEFAULT'))


def _new_folder(_context, parent=None):
    path = project.new_folder(parent or project.root())
    if path is None:
        work.say("A folder could not be made there")
        return
    way = project.relative(path)
    target = project.Target('FOLDER', way, os.path.basename(path), path=path)
    begin_rename(_row_of("found.", target), target)


def _opened():
    """Show the folder that was just opened, also if it was opened from the first page."""
    from . import home
    state.put("project_panel", True)
    _folded["files"] = False
    if home.shown():
        shell.later(lambda: home.hide() if home.has_work() else home._fresh(bpy.context), 0.05)


def _documents():
    folder = os.path.join(os.path.expanduser("~"), "Documents")
    return folder if os.path.isdir(folder) else os.path.expanduser("~")


class ARATASI_OT_project_open(bpy.types.Operator):
    """Choose the folder whose files are listed beside the scene"""
    bl_idname = "aratasi.project_open"
    bl_label = "Open this folder"

    directory: bpy.props.StringProperty(subtype='DIR_PATH')
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, _event):
        self.directory = os.path.join(project.root() or os.path.dirname(bpy.data.filepath) or _documents(), "")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, _context):
        if not os.path.isdir(self.directory):
            self.report({'WARNING'}, "That folder is not there")
            return {'CANCELLED'}
        project.open_folder(self.directory)
        _opened()
        return {'FINISHED'}


class ARATASI_OT_project_new(bpy.types.Operator):
    """Make a folder with places for scenes, models, pictures and renders"""
    bl_idname = "aratasi.project_new"
    bl_label = "Make the project here"

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, _event):
        self.filepath = os.path.join(_documents(), "My project")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, _context):
        problem = project.create(self.filepath)
        if problem:
            self.report({'WARNING'}, problem)
            work.say(problem)
            return {'CANCELLED'}
        _opened()
        return {'FINISHED'}


# -----------------------------------------------------------------------------
# Names over the scene

def names(drawn):
    if not state.data["show_names"] or parts.io_home() or shell.place() != 'SCENE' or io.open == "picture":
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    region = context.region
    view = work.view().region_3d
    left, bottom, wide, tall = parts.free_area(p.width, p.height, s)
    shown = []
    many = len(context.view_layer.objects) > MANY
    chosen = [obj for obj in context.selected_objects[:20] if obj.visible_get()] if many else []
    for obj in dict.fromkeys(chosen + work.largest(context, MANY)) if many else context.view_layer.objects:
        if lighting.FLOOR_TAG in obj or not obj.visible_get():
            continue
        low, high = work.world_bounds(obj) if work.is_thing(obj) else (obj.matrix_world.translation, obj.matrix_world.translation)
        middle = (low + high) / 2
        middle.z = high.z
        at = view3d_utils.location_3d_to_region_2d(region, view, middle)
        if at is not None and left < at.x < left + wide and bottom < at.y < bottom + tall:
            shown.append((obj, at))
    taken = []
    known = seldom("known", lambda: {
        target.name: target for target in reversed(project.targets(files=False)) if not target.owner and target.kind != 'MATERIAL'})
    for obj, at in sorted(shown, key=lambda item: -item[1].y)[:80]:
        name = paint.fit(obj.name, round(12.5 * s, 1), True, 170 * s)
        w, h = paint.text_width(name, round(12.5 * s, 1), True) + 16 * s, 22 * s
        x, y = at.x - w / 2, at.y + (42 if obj.select_get() else 9) * s  # Over the arrow of a chosen thing.
        while any(x < tx + tw and tx < x + w and y < ty + h and ty < y + h for tx, ty, tw in taken):
            y -= h + 2 * s  # Below the one that is there already.
        taken.append((x, y, w))
        on = obj.select_get()
        target = known.get(obj.name) or project.Target(project.kind_of_object(obj), obj.name, obj.name)
        hover = drawn.zone("name." + obj.name, x, y, w, h, click=lambda c, obj=obj: parts._choose(c, obj),
                           menu=lambda c, px, py, t=target, n=obj.name: _menu(Row("thing." + n, 0, n, "", target=t), px, py))
        p.rect(x, y, w, h, "accent" if on else "hover" if hover else "paper", h / 2, edge=None if on else "line", edge_width=1 * s, alpha=0.95)
        p.text(x + 8 * s, y + 7 * s, name, 12.5, "on_accent" if on else "ink", bold=True)


classes = ARATASI_OT_project_open, ARATASI_OT_project_new


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
