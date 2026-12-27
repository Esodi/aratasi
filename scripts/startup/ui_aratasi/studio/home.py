# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Home: where aratasi opens. What to make, and what you made before."""

import os
import time

import bpy

from .. import brand, guide, state
from . import look, parts, shell, thumbs, ui, work

_state = {"shown": False, "recent": None, "then": None}

_CARDS = (
    ('FURNITURE', "Furniture", "A chair, step by step", "slab"),
    ('CHARACTER', "Character", "A head out of clay", "clay"),
    ('ROOM', "Room", "Walls and daylight", "window"),
    ('ANIMATION', "Animation", "A ball that bounces", "bouncy"),
)


def shown():
    return _state["shown"]


def show():
    _state.update(shown=True, recent=None)
    ui.gone("home")
    parts.canvas.redraw()


def hide():
    _state["shown"] = False
    ui.gone("bench")
    parts.canvas.redraw()


def recent():
    """Project files opened lately that are still there: ``[(path, name, when)]``."""
    if _state["recent"] is None:
        found = []
        path = os.path.join(bpy.utils.user_resource('CONFIG'), "recent-files.txt")
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                for line in handle:
                    file = line.strip()
                    if file.endswith(".blend") and os.path.isfile(file):
                        name = os.path.basename(file).removesuffix(".blend")
                        found.append((file, name, os.path.getmtime(file)))
                    if len(found) >= 12:
                        break
        except OSError:
            pass
        _state["recent"] = found
    return _state["recent"]


def _ago(moment):
    days = (time.time() - moment) / 86400
    if days < 1 and time.localtime(moment).tm_mday == time.localtime().tm_mday:
        return "Today"
    if days < 2:
        return "Yesterday"
    if days < 14:
        return "{:.0f} days ago".format(days)
    if days < 60:
        return "{:.0f} weeks ago".format(days / 7)
    return time.strftime("%d.%m.%Y", time.localtime(moment))


def _load(operator, **options):
    """Replace what is open, after asking about work that is not saved."""
    def load():
        if bpy.data.is_dirty and bpy.context.preferences.view.use_save_prompt:
            with bpy.context.temp_override(window=shell.studio_window()):
                operator('INVOKE_DEFAULT', **options)
        else:
            # Without our context: loading a file replaces everything there is.
            operator(**options)
    bpy.app.timers.register(load, first_interval=0.02)


def has_work():
    """Whether something is open that a new project must not be mixed with."""
    return bool(bpy.data.filepath) or bpy.data.is_dirty and any(work.is_thing(o) for o in bpy.context.scene.objects)


def _new(click):
    """``click`` in a new file, if there is work in this one."""
    def start(context):
        if not has_work():
            click(context)
            return
        _state["then"] = click
        _load(bpy.ops.wm.read_homefile)
    return start


def go_on(greet):
    """After a file was read: what was chosen before it, if this is the new file for it."""
    click, _state["then"] = _state["then"], None
    if greet and click is not None:
        shell.later(lambda: click(bpy.context), 0.1)


def _begin(project):
    def click(context):
        state.put("project", project)
        state.put("guide", True)
        state.put("first_run_done", True)
        guide._ticked.clear()
        _empty(context)
        hide()
        work.settle(context)
    return click


def _empty(context):
    """Clear the scene of what a new file starts with."""
    guide.remove_starting_cube(context)
    for name in ("Light", "Camera"):
        obj = context.scene.objects.get(name)
        if obj is not None and not bpy.data.is_dirty and len(context.scene.objects) <= 2:
            bpy.data.objects.remove(obj)


def _fresh(context):
    state.put("first_run_done", True)
    state.put("guide", False)
    _empty(context)
    hide()
    work.settle(context)


def _open(path):
    def click(_context):
        _state["then"] = None
        _load(bpy.ops.wm.open_mainfile, filepath=path, display_file_selector=False)
    return click


def draw(drawn):
    if not shown():
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    arrive = ui.appear("home")
    p.rect(0, 0, p.width, p.height, "backdrop")
    drawn.zones.append(ui.Zone("home", (0, 0, p.width, p.height)))
    room = p.width - ((parts.ASSISTANT + parts.MARGIN) * s if parts.assistant_shown() else 0)
    w = min(room - 96 * s, 1060 * s)
    x = (room - w) / 2
    files = recent()
    card_h, file_h = 196 * s, 150 * s
    total = 118 * s + card_h + (76 * s + file_h if files else 0)
    top = min(p.height / 2 + total / 2 + 10 * s, p.height - 66 * s) - (1 - arrive) * 14 * s

    p.icon("leaf", x, p.height - 52 * s, 30 * s)
    wide = p.text(x + 40 * s, p.height - 44 * s, "aratasi", 19, "ink", bold=True)
    p.text(x + 50 * s + wide, p.height - 44 * s, "by " + brand.COMPANY, 13, "quiet")
    right = x + w
    night = look.is_night()
    drawn.sign("home.night", right - 34 * s, p.height - 54 * s, 34 * s, "sun" if night else "moon",
               lambda c: parts.set_look(c, 'DAY' if night else 'NIGHT'), tip="Day" if night else "Night")
    drawn.sign("home.setup", right - 74 * s, p.height - 54 * s, 34 * s, "gear",
               lambda c: parts._open_dialog(lambda: bpy.ops.aratasi.setup('INVOKE_DEFAULT')), tip="Set up aratasi")
    if not parts.assistant_shown():
        drawn.sign("home.assistant", right - 114 * s, p.height - 54 * s, 34 * s, "spark", parts._toggle_assistant,
                   tip="Open the assistant")

    p.text(x, top - 34 * s, "What do you want to make?", 34, "ink", bold=True)
    note = "Pick one to be shown how, or start with an empty scene."
    p.text(x, top - 66 * s, note, 15, "quiet")
    if has_work():
        drawn.button("home.back", right - 186 * s, top - 50 * s, 186 * s, 38 * s, "Back to your scene", lambda c: hide(), icon="back",
                     kind='MAIN', size=14)

    y = top - 96 * s - card_h
    gap = 14 * s
    each = (w - gap * 4) / 5
    for index, (key, label, words, icon) in enumerate(_CARDS):
        _card(drawn, "home." + key, x + index * (each + gap), y, each, card_h, label, words, icon, _new(_begin(key)))
    left = x + 4 * (each + gap)
    hover = drawn.zone("home.empty", left, y, each, card_h, click=_new(_fresh))
    p.rect(left, y, each, card_h, "paper" if hover else None, 20 * s, edge="accent" if hover else "edge", edge_width=2 * s)
    p.icon("plus", left + each / 2 - 20 * s, y + card_h - 100 * s, 40 * s, 'INK')
    p.text(left + each / 2, y + 40 * s, "Empty scene", 17, "ink", bold=True, align='CENTER', width=each - 20 * s)
    p.text(left + each / 2, y + 20 * s, "Start on your own", 13, "quiet", align='CENTER', width=each - 20 * s)

    if not files:
        drawn.button("home.open", x - 12 * s, y - 60 * s, 170 * s, 38 * s, "Open a scene", _dialog, icon="page", align='LEFT')
        drawn.button("home.folder", x + 158 * s, y - 60 * s, 170 * s, 38 * s, "Open a folder", _folder, icon="folder_sign", align='LEFT',
                     tip="See everything in it beside your scene")
        return
    y -= 46 * s
    p.text(x, y, "Go on with", 17, "ink", bold=True)
    drawn.button("home.open", x + w - 146 * s, y - 11 * s, 146 * s, 34 * s, "Open a scene", _dialog, icon="page", size=13.5)
    drawn.button("home.folder", x + w - 296 * s, y - 11 * s, 146 * s, 34 * s, "Open a folder", _folder, icon="folder_sign", size=13.5,
                 tip="See everything in it beside your scene")
    columns = max(int((w + gap) / (190 * s)), 1)
    width = (w - gap * (columns - 1)) / columns
    y -= 18 * s + file_h
    for index, (path, name, when) in enumerate(files[:columns]):
        left = x + index * (width + gap)
        hover = drawn.zone("home.file{:d}".format(index), left, y, width, file_h, click=_open(path), tip=path)
        p.shadow(left, y, width, file_h, 16 * s, 12 * s, 0.10 if not hover else 0.18, 3 * s)
        p.rect(left, y, width, file_h, "paper", 16 * s, edge="accent" if hover else None, edge_width=2 * s)
        picture = thumbs.file(path)
        inner_w, inner_h = width - 12 * s, file_h - 56 * s
        p.rect(left + 6 * s, y + 50 * s, inner_w, inner_h, "well", 11 * s)
        if picture is not None:
            texture, tw, th = picture
            share = min((inner_h / inner_w) / (th / tw), 1.0)
            p.picture(texture, left + 6 * s, y + 50 * s, inner_w, inner_h, radius=11 * s,
                      crop=(0.0, 0.5 - share / 2, 1.0, 0.5 + share / 2), encoded=True)
        else:
            p.icon("box", left + width / 2 - 24 * s, y + 50 * s + inner_h / 2 - 24 * s, 48 * s)
        p.text(left + 12 * s, y + 28 * s, name, 14, "ink", bold=True, width=width - 24 * s)
        p.text(left + 12 * s, y + 11 * s, _ago(when), 12, "quiet")


def _dialog(_context):
    parts._open_dialog(lambda: bpy.ops.wm.open_mainfile('INVOKE_DEFAULT'))


def _folder(context):
    from . import tree
    tree._pick_folder(context)


def _card(drawn, id, x, y, w, h, title, words, icon, click):
    p, s = drawn.p, drawn.s
    hover = drawn.zone(id, x, y, w, h, click=click)
    lift = ui.ease(id + ":lift", 1.0 if hover else 0.0) * 4 * s
    y += lift
    p.shadow(x, y, w, h, 20 * s, 18 * s + lift * 2, 0.13, 5 * s + lift)
    p.rect(x, y, w, h, "paper", 20 * s, edge="accent" if hover else None, edge_width=2 * s)
    # A small table for each to stand on.
    size = min(w * 0.6, 96 * s)
    p.shadow(x + w / 2 - size * 0.42, y + 72 * s, size * 0.84, 12 * s, 6 * s, 10 * s, 0.16)
    p.icon(icon, x + (w - size) / 2, y + 74 * s, size)
    p.text(x + w / 2, y + 40 * s, title, 17, "ink", bold=True, align='CENTER', width=w - 20 * s)
    p.text(x + w / 2, y + 20 * s, words, 13, "quiet", align='CENTER', width=w - 16 * s)
