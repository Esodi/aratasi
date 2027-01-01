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


# -----------------------------------------------------------------------------
# The very first page: which of the two layouts

def choosing():
    return shown() and not state.data["interface_chosen"]


def _choose(mode):
    def click(_context):
        from .. import ops
        if mode == 'SIMPLE':
            state.put("interface_chosen", True)
            ui.gone("home")
            parts.canvas.redraw()
        else:
            shell.later(lambda: ops.set_interface(bpy.context, 'FULL'))
    return click


def _small_studio(p, s, x, y, w, h):
    p.rect(x, y, w, h, "backdrop", 12 * s)
    p.icon("box", x + w * 0.42 - 34 * s, y + h * 0.54 - 34 * s, 68 * s)
    p.rect(x + 12 * s, y + h - 24 * s, 74 * s, 13 * s, "paper", 6 * s)
    p.rect(x + 12 * s, y + h * 0.32, 36 * s, h * 0.38, "paper", 7 * s)
    p.rect(x + 16 * s, y + h * 0.70 - 16 * s, 28 * s, 11 * s, "accent", 5 * s)
    p.rect(x + w * 0.42 - 62 * s, y + 11 * s, 124 * s, 24 * s, "paper", 9 * s)
    for index in range(4):
        p.rect(x + w * 0.42 - 50 * s + index * 27 * s, y + 17 * s, 13 * s, 12 * s, "tint", 4 * s)
    p.rect(x + w - 84 * s, y + 10 * s, 74 * s, h - 20 * s, "paper", 9 * s)
    p.rect(x + w - 56 * s, y + h - 36 * s, 38 * s, 13 * s, "tint", 6 * s)
    p.rect(x + w - 76 * s, y + 18 * s, 58 * s, 14 * s, "well", 7 * s)


def _small_classic(p, s, x, y, w, h):
    p.rect(x, y, w, h, "edge", 12 * s)
    line, side, low, bar = 3 * s, 92 * s, 34 * s, 14 * s
    x, y, w, h = x + line, y + line, w - 2 * line, h - 2 * line
    p.rect(x, y + h - bar, w, bar, "paper", 4 * s)
    for index in range(7):
        p.rect(x + 10 * s + index * 27 * s, y + h - bar + 5 * s, 19 * s, 4 * s, "quiet", 2 * s, alpha=0.6)
    p.rect(x, y, w - side - line, low, "paper", 4 * s)
    for index in range(16):
        p.rect(x + 10 * s + index * 13 * s, y + 8 * s, 1.5 * s, 14 * s if index % 4 == 0 else 8 * s, "quiet", alpha=0.6)
    left, bottom, width, height = x, y + low + line, w - side - line, h - low - bar - 2 * line
    p.rect(left, bottom, width, height, "backdrop", 4 * s)
    p.rect(left + 5 * s, bottom + 8 * s, 10 * s, height - 16 * s, "paper", 3 * s)
    p.icon("box", left + width / 2 - 26 * s, bottom + height / 2 - 26 * s, 52 * s)
    right, tree = x + w - side, h * 0.30
    p.rect(right, y + h - bar - line - tree, side, tree, "paper", 4 * s)
    p.rect(right, y, side, h - bar - tree - 2 * line, "paper", 4 * s)
    for index in range(3):
        p.rect(right + (8 + index * 6) * s, y + h - bar - line - (13 + index * 11) * s, 40 * s, 4 * s, "quiet", 2 * s, alpha=0.6)
    for index in range(6):
        p.rect(right + 8 * s, y + (10 + index * 12) * s, side - 16 * s, 7 * s, "well", 3 * s)


def choice(drawn):
    """Over everything else until it is answered, and never again. Later it is under "Set up aratasi"."""
    if not choosing():
        return
    p, s = drawn.p, drawn.s
    arrive = ui.appear("choice")
    p.rect(0, 0, p.width, p.height, "backdrop")
    drawn.zones.append(ui.Zone("choice", (0, 0, p.width, p.height)))
    p.icon("leaf", 52 * s, p.height - 52 * s, 30 * s)
    wide = p.text(92 * s, p.height - 44 * s, "aratasi", 19, "ink", bold=True)
    p.text(102 * s + wide, p.height - 44 * s, "by " + brand.COMPANY, 13, "quiet")

    gap = 26 * s
    each, high, picture = min(430 * s, (p.width - 96 * s - gap) / 2), 366 * s, 178 * s
    x, middle = p.width / 2 - each - gap / 2, p.width / 2
    y = max(p.height / 2 - high / 2 - 34 * s, 60 * s) - (1 - arrive) * 14 * s
    p.text(middle, y + high + 74 * s, "How do you want to work?", 34, "ink", bold=True, align='CENTER')
    p.text(middle, y + high + 40 * s, "Everything you make is the same in both.", 15, "quiet", align='CENTER')
    for index, (mode, title, words, does, small) in enumerate((
            ('SIMPLE', brand.STUDIO, "One scene fills the window. Tools come when you need them, and the assistant sits beside it. "
             "Easy to begin with.", "Start with AI Studio", _small_studio),
            ('FULL', "Classic", "Many panes with every control in view, as in most 3D programs and in older tutorials.",
             "Use the classic layout", _small_classic))):
        left = x + index * (each + gap)
        name = "choice." + mode
        hover = drawn.zone(name, left, y, each, high, click=_choose(mode))
        lift = ui.ease(name + ":lift", 1.0 if hover else 0.0) * 4 * s
        p.shadow(left, y + lift, each, high, 22 * s, 18 * s + lift * 2, 0.13, 5 * s + lift)
        p.rect(left, y + lift, each, high, "paper", 22 * s, edge="accent" if hover else None, edge_width=2 * s)
        small(p, s, left + 16 * s, y + lift + high - picture - 16 * s, each - 32 * s, picture)
        top = y + lift + high - picture - 48 * s
        wide = p.text(left + 22 * s, top, title, 20, "ink", bold=True)
        if mode == 'SIMPLE':
            p.rect(left + 32 * s + wide, top - 4 * s, 42 * s, 21 * s, "tint", 10 * s)
            p.text(left + 53 * s + wide, top + 2 * s, "New", 12, "accent", bold=True, align='CENTER')
        p.paragraph(left + 22 * s, top - 12 * s, words, each - 44 * s, 14, "quiet")
        drawn.button(name + ".use", left + 18 * s, y + lift + 16 * s, each - 36 * s, 40 * s, does, _choose(mode),
                     kind='MAIN' if mode == 'SIMPLE' else 'SOFT', size=14.5)
    p.text(middle, y - 38 * s, "You can change this at any time: in the menu, under Set up aratasi, or in the Preferences.", 13.5,
           "quiet", align='CENTER', width=p.width - 60 * s)


# -----------------------------------------------------------------------------

def draw(drawn):
    if not shown():
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    arrive = ui.appear("home")
    p.rect(0, 0, p.width, p.height, "backdrop")
    drawn.zones.append(ui.Zone("home", (0, 0, p.width, p.height)))
    room = p.width - ((parts.assistant_width() + parts.MARGIN) * s if parts.assistant_shown() else 0)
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
