# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The parts of the studio and where they go.

Left is where you are (the stages), the bottom is what you do (the bench), beside the object is
how it is (its card), and the right belongs to the assistant.
"""

import os

import bpy
from mathutils import Vector

from .. import desk, doctor, guide, lighting, materials, project, stages, state
from ..ui_viewport import _BRUSHES
from . import canvas, glyphs, handles, look, paint, shell, ui, work
from .ui import io

HEADER = 60
BENCH = 92
MARGIN = 16
SIDE = 136
PANEL = 288
ASSISTANT = 348  # The width of the assistant's column to begin with; the person can drag its edge, see talk.column.
NARROWEST, WIDEST = 300, 760
_most = [WIDEST]  # What the window has room for, see fit_assistant().

# What the card did last, so that it does not jump while something is dragged.
_card = {"object": "", "x": None, "y": None, "side": 1}


def assistant_width():
    return min(max(state.data["assistant_width"], NARROWEST), _most[0])


def fit_assistant(room):
    """Some of the scene is always left beside the column, however wide it was made. ``room`` is the width of the window, unscaled."""
    _most[0] = max(min(WIDEST, int(room) - 520), NARROWEST)


def set_assistant_width(width):
    state.data["assistant_width"] = int(min(max(width, NARROWEST), _most[0]))


def assistant_shown():
    return bool(state.data["assistant_enabled"]) and shell.place() == 'SCENE'


def io_home():
    from . import home
    return home.shown()


def _scale(width, height):
    window = shell.studio_window()
    area = shell.view_area(window) if window else None
    region = next((r for r in area.regions if r.type == 'WINDOW'), None) if area else None
    return canvas.scale(region) if region else 1.0


def panel_shown():
    """Whether the project list is open and on screen."""
    return state.data["project_panel"] and shell.place() == 'SCENE' and not io_home() and io.open != "picture"


def edge(width, s):
    """Where the scene begins: beside the project list, unless that would leave too little of it."""
    taken = (PANEL + MARGIN * 0.5) * s
    room = width - taken - ((assistant_width() + MARGIN) * s if assistant_shown() else 0)
    return taken if panel_shown() and room > 560 * s else 0.0


def free_area(width, height, s=None):
    """The part of the view that nothing covers, as ``(x, y, width, height)``."""
    s = s or _scale(width, height)
    left = edge(width, s) + SIDE * s
    right = width - ((assistant_width() + MARGIN) * s if assistant_shown() else MARGIN * s)
    bottom = (BENCH + MARGIN * 2 + _strip_height()) * s
    return left, bottom, max(right - left, 100.0), max(height - bottom - HEADER * s, 100.0)


def middle(drawn):
    """The line the bench and the notes are centred on."""
    right = drawn.p.width - ((assistant_width() + MARGIN) * drawn.s if assistant_shown() else 0)
    return (edge(drawn.p.width, drawn.s) + right) / 2 + (30 * drawn.s if assistant_shown() else 0)


# -----------------------------------------------------------------------------
# Top

def header(drawn):
    if io_home():
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    top = p.height - 48 * s
    x = MARGIN * s
    name = os.path.basename(bpy.data.filepath).removesuffix(".blend") if bpy.data.filepath else "Untitled"
    width = min(paint.text_width(name, round(16 * s, 1), True), 240 * s) + 74 * s
    saving = 70 * s if bpy.data.is_dirty else 0
    p.sheet(x - 4 * s, top - 4 * s, width + saving + 84 * s, 44 * s, 16 * s, lift=0.6)
    drawn.block("header", x - 4 * s, top - 4 * s, width + saving + 84 * s, 44 * s)
    hover = drawn.zone("menu", x, top, width, 36 * s, click=lambda c: io.toggle("menu"),
                       tip="Open, save, settings and more")
    if hover or io.open == "menu":
        p.rect(x, top, width, 36 * s, "hover", 12 * s)
    p.icon("leaf", x + 6 * s, top + 5 * s, 26 * s)
    end = p.text(x + 40 * s, top + 12 * s, name, 16, "ink", bold=True, width=240 * s)
    p.icon("down", x + 40 * s + end + 8 * s, top + 12 * s, 12 * s, 'QUIET')
    x += width + 8 * s
    if bpy.data.is_dirty:
        drawn.button("save", x, top + 3 * s, 62 * s, 30 * s, "Save", save, size=13, kind='SOFT',
                             tip="Keep your work in a file (Ctrl S)")
        x += 70 * s
    drawn.sign("undo", x, top + 2 * s, 32 * s, "undo", lambda c: shell.later(_undo),
               tip="Take back the last thing you did (Ctrl Z)")
    drawn.sign("redo", x + 34 * s, top + 2 * s, 32 * s, "redo", lambda c: shell.later(_redo),
               tip="Do it again after all (Ctrl Shift Z)")
    from . import menus
    at = x + 84 * s
    p.sheet(at, top - 4 * s, 112 * s, 44 * s, 16 * s, lift=0.6)
    drawn.button("tools", at + 4 * s, top, 104 * s, 36 * s, "All tools", menus.show, icon="tools", size=13.5,
                 tip="Everything aratasi can do, in menus")

    right = p.width - ((assistant_width() + MARGIN * 2) * s if assistant_shown() else MARGIN * s)
    if shell.place() == 'SETTINGS':
        drawn.button("back", right - 178 * s, top, 178 * s, 36 * s, "Back to your scene", lambda c: shell.back(),
                     kind='MAIN', icon="back", size=13)
        return
    if not assistant_shown():
        from .. import assistant, progress
        current = assistant.session()
        busy = current is not None and current.busy
        word = progress.follow(current)[1] + "…" if busy else "Assistant"
        w = (max(paint.text_width(word, round(13.5 * s, 1), True) / s, 66) + 50) * s
        p.sheet(right - w, top - 4 * s, w, 44 * s, 16 * s, lift=0.6)
        drawn.button("assistant.open", right - w + 4 * s, top, w - 8 * s, 36 * s, word, _toggle_assistant, icon="spark",
                     kind='QUIET', size=13.5, tip="Say what you want in your own words")
        right -= w + 8 * s
    if shell.stage(context) != 'RENDER':
        w = 140 * s
        p.sheet(right - w, top - 4 * s, w, 44 * s, 16 * s, lift=0.6)
        drawn.button("take", right - w + 4 * s, top, w - 8 * s, 36 * s, "Take picture", take_picture, kind='QUIET', icon="photo",
                     size=13.5, tip="Turn what you made into a picture")


def _toggle_assistant(_context):
    state.put("assistant_enabled", not state.data["assistant_enabled"])
    canvas.redraw()


def _undo():
    if bpy.ops.ed.undo.poll():
        bpy.ops.ed.undo()


def _redo():
    if bpy.ops.ed.redo.poll():
        bpy.ops.ed.redo()


def _place_for(name):
    """The project's folder of that name, or the project itself, or nothing without a project."""
    root = project.root()
    inner = os.path.join(root, name)
    return inner if root and os.path.isdir(inner) else root


def save(_context):
    if bpy.data.filepath:
        shell.later(lambda: bpy.ops.wm.save_mainfile())
    else:
        folder = _place_for("Scenes")
        options = {"filepath": os.path.join(folder, "Untitled.blend")} if folder else {}
        shell.later(lambda: bpy.ops.wm.save_as_mainfile('INVOKE_DEFAULT', **options))


def take_picture(context):
    from . import finish
    finish.take(context)


# -----------------------------------------------------------------------------
# Left: where you are

def stage_list(drawn):
    if io_home() or shell.place() != 'SCENE':
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    current = shell.stage(context)
    step = 37 * s
    top = p.height * 0.5 + step * len(work.STAGES) / 2 + 20 * s
    # Words over the scene: out of the way while the hands are busy.
    busy = io.dragging or any(not o.bl_idname.startswith("ARATASI") for o in context.window.modal_operators)
    p.fade = ui.ease("stages.fade", 0.25 if busy else 1.0, 12.0)
    left, bottom, tall = edge(p.width, s) + MARGIN * s, top - len(work.STAGES) * step - 8 * s, len(work.STAGES) * step + 16 * s
    p.sheet(left, bottom, 108 * s, tall, 18 * s, lift=0.6)
    drawn.block("stages", left, bottom, 108 * s, tall)
    for index, (key, label, tip) in enumerate(work.STAGES):
        y = top - (index + 1) * step
        on = key == current
        hover = drawn.zone("stage." + key, left, y, 108 * s, step, tip=tip,
                           click=lambda c, key=key: work.go(c, key))
        grown = ui.ease("stage.{:s}".format(key), 1.0 if on else 0.0, 16.0)
        if hover and not on:
            p.rect(left + 7 * s, y + 2 * s, 94 * s, step - 4 * s, "hover", 11 * s)
        if grown > 0.01:
            p.rect(left + 7 * s, y + 2 * s, 94 * s, step - 4 * s, "accent", 11 * s, alpha=grown)
        p.text(left + 19 * s, y + step / 2 - 5.5 * s, label, 16, "on_accent" if on else "ink" if hover else "quiet", bold=on)
    p.fade = 1.0


# -----------------------------------------------------------------------------
# Bottom: what you do

def _tool(context):
    tool = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
    return tool.idname if tool else ""


def _pick_tool(name):
    def click(context):
        # Pressing the tool in use puts it away.
        work._use_tool("builtin.select_box" if _tool(context) == name else name)
    return click


_SCULPT = (
    ("draw", "Raise", "Draw", "Build the surface up. Ctrl digs in"),
    ("clay", "Clay", "Clay Strips", "Add flat strips of clay"),
    ("inflate", "Inflate", "Inflate/Deflate", "Blow the surface up like a balloon"),
    ("grab", "Pull", "Grab", "Drag a part of the surface somewhere else"),
    ("smooth", "Smooth", "Smooth", "Even out lumps. Shift does this with any brush"),
    ("flatten", "Flatten", "Flatten/Contrast", "Press the surface flat"),
    ("crease", "Crease", "Crease Polish", "Cut a sharp fold"),
    ("mask", "Protect", "Mask", "Paint over what should not change"),
)
_PAINT = (
    ("brush", "Brush", "Paint Hard", "A brush with a clean edge"),
    ("soft_brush", "Airbrush", "Paint Soft", "Soft edges that build up"),
    ("soften", "Blur", "Blur", "Soften what is there"),
    ("smear", "Smear", "Smear", "Drag wet paint along"),
    ("bucket", "Fill", "Fill", "Pour colour over everything"),
    ("eraser", "Erase", "Erase Hard", "Take paint away"),
)


def _brush_tile(kind, asset, settings):
    def click(_context):
        ui.run("brush.asset_activate", undo=False, asset_library_type='ESSENTIALS',
               relative_asset_identifier=_BRUSHES.format(kind, asset))
        if settings.brush is not None:
            settings.brush.cursor_color_add = settings.brush.cursor_color_subtract = look.color("point", 0.9)
    brush = settings.brush
    return click, brush is not None and brush.name == asset


def _bench_items(context):
    """What lies on the bench: groups of ``(id, word, icon, click, on, tip, kind)``."""
    stage, mode = shell.stage(context), context.mode
    if mode == 'EDIT_MESH':
        tool = _tool(context)

        def item(icon, word, name, tip):
            return icon, word, icon, _pick_tool(name), tool == name, tip, 'TILE'
        return [
            [item("pull", "Pull", "builtin.extrude_region", "Pull the chosen sides out into something longer"),
             item("inset", "Inset", "builtin.inset_faces", "Make a smaller side inside the chosen one"),
             item("round", "Round", "builtin.bevel", "Round off the chosen edges"),
             item("slice", "Slice", "builtin.loop_cut", "Cut a ring all the way around")],
            [("bridge", "Fill", "bridge", lambda c: ui.run("mesh.edge_face_add"), False, "Close a gap between the chosen points", 'TILE'),
             ("smooth", "Even out", "smooth_shape", lambda c: ui.run("mesh.vertices_smooth", factor=0.5), False,
              "Smooth out the chosen points", 'TILE'),
             ("bin", "Remove", "bin", lambda c: ui.run("mesh.delete", type={
                 'VERT': 'VERT', 'EDGE': 'EDGE', 'FACE': 'FACE'}[_select_kind(c)]), False, "Remove what is chosen", 'SIGN')],
            [("done", "Done", "check", done_shaping, False, "Finish shaping", 'MAIN')],
        ]
    if mode == 'SCULPT':
        settings = context.tool_settings.sculpt
        return [[(icon, word, icon, *_brush_tile("sculpt", asset, settings), tip, 'TILE')
                 for icon, word, asset, tip in _SCULPT]]
    if mode == 'PAINT_TEXTURE':
        settings = context.tool_settings.image_paint
        return [[(icon, word, icon, *_brush_tile("texture", asset, settings), tip, 'TILE')
                 for icon, word, asset, tip in _PAINT]]
    if stage == 'LIGHT':
        current = context.scene.aratasi.light_preset if lighting.preset_in_use(context.scene) else None
        moods = [(icon, label, icon, lambda c, key=key: ui.run("aratasi.light_preset", preset=key), current == key, tip, 'TILE')
                 for (key, label, tip), icon in zip(lighting.PRESETS, ("studio", "window", "evening"))]
        lamps = [("lamp." + kind, word, handles.LAMP_ICONS[kind], lambda c, kind=kind: work.add_lamp(c, kind),
                  False, tip, 'TILE' if kind != 'SUN' else 'SIGN') for kind, word, tip in (
                      ('AREA', "Soft lamp", "A large lamp with soft shadows"),
                      ('POINT', "Bulb", "Shines in all directions"),
                      ('SPOT', "Spot", "A cone of light, as on a stage"),
                      ('SUN', "Sun", "Light from far away, the same everywhere"))]
        return [moods, lamps]
    if stage == 'ANIMATE':
        from . import film
        return film.bench_items(context)
    if stage == 'RENDER':
        from . import finish
        return finish.bench_items(context)

    shapes = [(icon, word, icon, lambda c, icon=icon: work.add_shape(c, icon), False,
               "Add a {:s} to the scene".format(word.lower()), 'TILE') for icon, word in work.SHAPES]
    groups = [shapes, [("bring", "Bring in", "file", lambda c: io.toggle("bring"), io.open == "bring",
                        "Add something from a file", 'TILE')]]
    obj = work.selected(context)
    if obj is not None and obj.type == 'MESH':
        many = [o for o in context.selected_objects if o.type == 'MESH']
        work_on = [("points", "Reshape", "points", shape, False, "Change its points, edges and sides (Tab)", 'TILE')]
        if len(many) > 1:
            work_on.append(("join", "Join", "bridge", lambda c: ui.run("object.join"), False,
                            "Make one thing of the chosen ones", 'TILE'))
        groups.append(work_on)
    return groups


def shape(context):
    work.fit(context)
    stages.set_mode('EDIT')
    bpy.ops.mesh.select_all(action='DESELECT')
    work.arrive(context)
    ui.gone("bench")
    ui.gone("strip")
    work.say("Click a point, an edge or a side to choose it. Shift adds more.")


def done_shaping(context):
    stages.set_mode('OBJECT')
    ui.undo_step("Reshape")
    work.arrive(context)
    ui.gone("bench")


def bench(drawn):
    if io_home() or shell.place() != 'SCENE' or io.open == "picture":
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    groups = _bench_items(context)
    count = sum(1.25 if item[6] == 'MAIN' else 1.0 for g in groups for item in g)
    gaps = (len(groups) - 1) * 17 * s
    left, _bottom, width, _height = free_area(p.width, p.height, s)
    # Beside the bench are the objects on its left and the views on its right.
    before, after = io.zone("objects"), io.zone("view")
    start = before.box[0] + before.box[2] + 10 * s if before else edge(p.width, s) + MARGIN * s
    end = after.box[0] - 10 * s if after else p.width - MARGIN * s - 100 * s - (assistant_width() * s if assistant_shown() else 0)
    room = max(min(end - start, p.width), 380 * s)
    tile = min(78 * s, (room - gaps - 20 * s) / max(count, 1))
    total = tile * count + gaps + 20 * s
    height = BENCH * s
    x = max(min(middle(drawn) - total / 2, end - total), start)
    arrive = ui.appear("bench")
    y = MARGIN * s - (1 - arrive) * 26 * s
    p.fade = arrive
    p.sheet(x, y, total, height, 22 * s)
    drawn.block("bench", x, y, total, height)
    at = x + 10 * s
    for index, group in enumerate(groups):
        if index:
            p.rect(at + 8 * s, y + 18 * s, max(round(s), 1), height - 36 * s, "line")
            at += 17 * s
        for id, word, icon, click, on, tip, kind in group:
            if kind == 'MAIN':
                wide = tile * 1.25
                drawn.button("bench." + id, at + 3 * s, y + 10 * s, wide - 6 * s, height - 20 * s, "", click, kind='MAIN',
                             radius=16 * s, tip=tip)
                p.layer()  # Over the button, which draws no words of its own.
                p.icon(icon, at + wide / 2 - 15 * s, y + 38 * s, 30 * s, 'PAPER')
                p.text(at + wide / 2, y + 20 * s, word, 13.5, "on_accent", bold=True, align='CENTER')
                at += tile * 0.25
            elif kind == 'SIGN':
                drawn.tile("bench." + id, at, y + 7 * s, tile, height - 14 * s, word, click, on=on, tip=tip)
                size = min(tile * 0.4, 30 * s)
                p.icon(icon, at + (tile - size) / 2, y + 41 * s, size, 'PAPER' if on else 'QUIET')
            else:
                drawn.tile("bench." + id, at, y + 7 * s, tile, height - 14 * s, word, click, icon=icon, on=on, tip=tip)
            at += tile
    p.fade = 1.0


# -----------------------------------------------------------------------------
# The strip above the bench: how the tool in hand behaves

def _select_kind(context):
    vertex, edge, face = context.tool_settings.mesh_select_mode
    return 'FACE' if face and not vertex and not edge else 'EDGE' if edge and not vertex else 'VERT'


def _strip_height():
    context = bpy.context
    if io_home() or shell.place() != 'SCENE':
        return 0
    stage = shell.stage(context)
    if stage == 'ANIMATE' and context.mode in {'OBJECT', 'POSE'}:
        return 98  # The film strip.
    return 58 if context.mode in {'EDIT_MESH', 'SCULPT', 'PAINT_TEXTURE'} or stage in {'RENDER', 'LIGHT'} else 0


def strip_box(drawn, width):
    """Paper for the strip. Returns where its content goes: ``x, y, width, height``."""
    p, s = drawn.p, drawn.s
    x = min(max(middle(drawn) - width / 2, edge(p.width, s) + MARGIN * s), p.width - width - MARGIN * s)
    arrive = ui.appear("strip")
    y = (MARGIN + BENCH + 10) * s - (1 - arrive) * 14 * s
    p.fade = arrive
    p.sheet(x, y, width, 46 * s, 23 * s, lift=0.7)
    drawn.block("strip", x, y, width, 46 * s)
    return x + 18 * s, y, width - 36 * s, 46 * s


def _slider(drawn, id, x, y, w, h, label, value, low, high, change, show, *, curve=1.0):
    """A long slider: take it anywhere along its line."""
    p, s = drawn.p, drawn.s
    named = p.text(x, y + h / 2 - 5 * s, label, 13, "quiet") + 12 * s
    shown = show(value)
    ending = 44 * s
    left, length = x + named, max(w - named - ending, 30 * s)
    along = (min(max((value - low) / (high - low), 0.0), 1.0)) ** (1 / curve)

    def drag(_context, start, dx, _dy, event):
        now = min(max(start + dx / length * (0.2 if event.shift else 1.0), 0.0), 1.0)
        change(low + (high - low) * now ** curve)

    def click(_context):
        change(low + (high - low) * min(max((io.pointer[0] - left) / length, 0.0), 1.0) ** curve)
    hover = drawn.zone(id, left - 8 * s, y, length + 16 * s, h, drag=drag, click=click, field=along)
    active = hover or io.pressed == id
    middle_y = y + h / 2
    p.rect(left, middle_y - 2.5 * s, length, 5 * s, "line", 3 * s)
    p.rect(left, middle_y - 2.5 * s, length * along, 5 * s, "accent", 3 * s)
    knob = (16 if active else 13) * s
    p.shadow(left + length * along - knob / 2, middle_y - knob / 2, knob, knob, knob / 2, 4 * s, 0.25, 1 * s)
    p.rect(left + length * along - knob / 2, middle_y - knob / 2, knob, knob, "paper", knob / 2, edge="accent",
           edge_width=2.2 * s)
    p.text(x + w, middle_y - 5 * s, shown, 13, "ink", bold=True, align='RIGHT')


def _brush_settings(context):
    tools = context.tool_settings
    return tools.image_paint if context.mode == 'PAINT_TEXTURE' else tools.sculpt


def _brush_value(context, settings, name):
    """The owner of a brush setting: the brush, or what all brushes share."""
    unified = settings.unified_paint_settings
    brush = settings.brush
    return unified if getattr(unified, "use_unified_" + name) else brush


_SWATCHES = ("#F3F1EA", "#111619", "#FF5A6E", "#F28C38", "#F2C94C", "#6BBF59", "#17664F", "#3E7CB1", "#7A5AA6", "#8A5A3C")


def strip(drawn):
    if not _strip_height() or io.open == "picture":
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    stage, mode = shell.stage(context), context.mode
    try:
        if mode == 'EDIT_MESH':
            _strip_edit(drawn)
        elif mode in {'SCULPT', 'PAINT_TEXTURE'}:
            _strip_brush(drawn)
        elif stage == 'LIGHT':
            _strip_light(drawn)
        elif stage == 'ANIMATE':
            from . import film
            film.strip(drawn)
        elif stage == 'RENDER':
            from . import finish
            finish.strip(drawn)
    finally:
        p.fade = 1.0


def _strip_edit(drawn):
    s, context = drawn.s, drawn.context
    x, y, w, h = strip_box(drawn, 470 * s)
    kind = _select_kind(context)

    def choose(key):
        bpy.ops.mesh.select_mode(type=key)
    drawn.choice("pick", x - 8 * s, y + 7 * s, 270 * s, 32 * s, (
        ('VERT', "Points", "Work on corners"), ('EDGE', "Edges", "Work on the lines between corners"),
        ('FACE', "Sides", "Work on whole surfaces")), kind, choose)
    drawn.button("pick.all", x + 276 * s, y + 8 * s, 50 * s, 30 * s, "All", lambda c: ui.run("mesh.select_all", action='SELECT'),
                 size=13, tip="Choose everything (A)")
    drawn.button("pick.none", x + 328 * s, y + 8 * s, 56 * s, 30 * s, "None",
                 lambda c: ui.run("mesh.select_all", action='DESELECT'), size=13, tip="Choose nothing")
    see = context.space_data.shading.show_xray
    drawn.sign("pick.through", x + w - 32 * s, y + 7 * s, 32 * s, "eye", _toggle_through, on=see,
               tip="See and choose through to the back")


def _toggle_through(context):
    shading = context.space_data.shading
    shading.show_xray = not shading.show_xray


def _strip_brush(drawn):
    p, s, context = drawn.p, drawn.s, drawn.context
    painting = context.mode == 'PAINT_TEXTURE'
    settings = _brush_settings(context)
    if settings.brush is None:
        return
    free = free_area(p.width, p.height, s)[2]
    x, y, w, h = strip_box(drawn, min((760 if painting else 700) * s, free + 60 * s))
    if painting:
        owner = _brush_value(context, settings, "color")
        size = 22 * s
        for index, code in enumerate(_SWATCHES):
            color = materials.hex_color(code)[:3]
            on = all(abs(a - b) < 0.02 for a, b in zip(owner.color, color))
            left = x + index * (size + 4 * s) - 4 * s

            def choose(_context, color=color, owner=owner):
                owner.color = color
            hover = drawn.zone("swatch.{:d}".format(index), left, y + h / 2 - size / 2 - 3 * s, size + 4 * s, size + 6 * s, click=choose)
            grow = 2 * s if hover or on else 0
            p.rect(left + 2 * s - grow / 2, y + h / 2 - size / 2 - grow / 2, size + grow, size + grow, look.srgb(code), size,
                   edge="accent" if on else "line", edge_width=(2.5 if on else 1) * s)
        left = x + len(_SWATCHES) * (size + 4 * s) + 4 * s
        hover = drawn.zone("swatch.any", left, y + 8 * s, 44 * s, h - 16 * s, tip="Any colour",
                           click=lambda c: io.toggle("color", "brush"))
        p.rect(left, y + 9 * s, 42 * s, h - 18 * s, [handles.look_srgb(c) for c in owner.color], 9 * s,
               edge="ink" if hover else "line", edge_width=1.5 * s)
        x, w = left + 60 * s, w - (left + 60 * s - x)
    each = (w - (150 * s if not painting else 0)) / 2 - 12 * s
    _brush_sliders(drawn, "brush", x, y, each, h)
    if not painting:
        obj = context.active_object
        left = x + w - 126 * s
        mirror = obj.data.use_mirror_x if obj is not None and obj.type == 'MESH' else False

        def toggle(_context):
            obj.data.use_mirror_x = not mirror
        drawn.button("brush.mirror", left, y + 8 * s, 66 * s, 30 * s, "Mirror", toggle, on=mirror, size=13,
                     tip="Do the same on the other side")
        drawn.sign("brush.less", left + 72 * s, y + 9 * s, 27 * s, "minus",
                   lambda c: ui.run("aratasi.sculpt_detail", action='LESS'), tip="Fewer points: smoother and faster")
        points = len(obj.data.vertices) if obj is not None and obj.type == 'MESH' else 0
        drawn.sign("brush.more", left + 99 * s, y + 9 * s, 27 * s, "plus",
                   lambda c: ui.run("aratasi.sculpt_detail", action='MORE'),
                   tip="More points, for finer detail. Now {:,d}".format(points))


def _brush_sliders(drawn, id, x, y, w, h, below=0):
    """Size and strength of the brush in use, side by side or with ``below`` one under the other."""
    context = drawn.context
    settings = _brush_settings(context)
    if settings is None:
        return
    owner = _brush_value(context, settings, "size")

    def set_size(value):
        owner.size = max(int(value), 1)
    _slider(drawn, id + ".size", x, y, w, h, "Size", owner.size, 2, 400, set_size, lambda v: "{:.0f}".format(v), curve=1.7)
    strong = _brush_value(context, settings, "strength")

    def set_strength(value):
        strong.strength = value
    _slider(drawn, id + ".strength", x if below else x + w + 24 * drawn.s, y + below, w, h, "Strength",
            min(strong.strength, 1.0), 0.0, 1.0, set_strength, lambda v: "{:.0f}%".format(v * 100))


def _strip_light(drawn):
    s, context = drawn.s, drawn.context
    settings = context.scene.aratasi
    x, y, w, h = strip_box(drawn, min(690 * s, free_area(drawn.p.width, drawn.p.height, s)[2] + 60 * s))
    each = (w - 150 * s) / 2 - 12 * s

    def bright(value):
        settings.brightness = value

    def soft(value):
        settings.softness = value
    _slider(drawn, "light.bright", x, y, each, h, "Brightness", settings.brightness, 0, 250, bright, lambda v: "{:.0f}%".format(v))
    _slider(drawn, "light.soft", x + each + 24 * s, y, each, h, "Softness", settings.softness, 0, 100, soft,
            lambda v: "{:.0f}%".format(v))
    shading = context.space_data.shading
    real = shading.type == 'RENDERED'

    def toggle(_context):
        shading.type = 'MATERIAL' if real else 'RENDERED'
        if real:
            shading.use_scene_lights = shading.use_scene_world = True
    drawn.button("light.real", x + w - 122 * s, y + 8 * s, 130 * s, 30 * s, "True to life", toggle, on=real, size=13,
                 tip="Work the light out exactly as in the finished picture. Slower")


# -----------------------------------------------------------------------------
# Corners of the bench

def objects_button(drawn):
    if io_home() or shell.place() != 'SCENE' or io.open == "picture" or panel_shown():
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    from . import tree
    things = [o for o in context.view_layer.objects if work.is_thing(o)]
    x, y, w, h = MARGIN * s, MARGIN * s, 128 * s, 44 * s
    hover = drawn.zone("objects", x, y, w, h, click=tree.toggle, tip="Everything in the scene, and the files of your project")
    p.sheet(x, y, w, h, 16 * s, lift=0.6, color="hover" if hover else "paper")
    p.text(x + 14 * s, y + 16.5 * s, "Project", 14, "ink", bold=True)
    count = str(len(things))
    width = paint.text_width(count, round(13 * s, 1), True) + 15 * s
    p.rect(x + w - width - 11 * s, y + 11 * s, width, 22 * s, "tint", 11 * s)
    p.text(x + w - width / 2 - 11 * s, y + 17 * s, count, 13, "ink", bold=True, align='CENTER')


_VIEWS = (("FRONT", "Front"), ("SIDE", "Side"), ("TOP", "Top"), ("CORNER", "Corner"))


def view_pill(drawn):
    if io_home() or shell.place() != 'SCENE' or io.open == "picture":
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    right = p.width - ((assistant_width() + MARGIN * 2) * s if assistant_shown() else MARGIN * s)
    size = 44 * s
    x = right - size * 2
    y = MARGIN * s
    p.sheet(x, y, size * 2, size, 16 * s, lift=0.6)
    drawn.block("view", x, y, size * 2, size)
    drawn.sign("view.fit", x + 5 * s, y + 5 * s, 34 * s, "fit", lambda c: work.fit(c), tip="Show it whole (Home)")
    drawn.sign("view.open", x + size + 5 * s, y + 5 * s, 34 * s, "eye", lambda c: io.toggle("view"), on=io.open == "view",
               tip="Look from the front, the side or above")


def view_sheet(drawn):
    if io.open != "view":
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    right = p.width - ((assistant_width() + MARGIN * 2) * s if assistant_shown() else MARGIN * s)
    through = context.region_data.view_perspective == 'CAMERA'
    has_camera = context.scene.camera is not None
    x, y, w = _sheet(drawn, right - 184 * s, (MARGIN + 54) * s, 184 * s, (230 if has_camera else 196) * s)
    at = y - 32 * s
    for key, word in _VIEWS:
        drawn.button("view." + key, x, at, w, 32 * s, word, lambda c, key=key: (work.look_from(c, key), io.close()),
                     align='LEFT')
        at -= 34 * s
    if has_camera:
        drawn.button("view.camera", x, at, w, 32 * s, "Leave the camera" if through else "Through the camera",
                     lambda c: (work.look_from(c, 'CAMERA'), io.close()), align='LEFT')
        at -= 34 * s
    drawn.rule(x + 8 * s, at + 31 * s, w - 16 * s)
    at -= 4 * s
    night = look.is_night()
    drawn.button("view.night", x, at, w, 32 * s, "Day" if night else "Night", lambda c: set_look(c, 'DAY' if night else 'NIGHT'),
                 icon="sun" if night else "moon", align='LEFT')


def set_look(_context, choice):
    from . import skin
    state.put("studio_look", choice)
    skin.apply()
    glyphs.forget()
    state.redraw()


# -----------------------------------------------------------------------------
# Sheets

def _sheet(drawn, x, y, w, h, *, title=""):
    """Paper over everything, closed by a click beside it. Returns ``left, top, width`` of its content."""
    p, s = drawn.p, drawn.s
    arrive = ui.appear("sheet." + str(io.open))
    p.layer()
    drawn.zones.append(ui.Zone("away", (0, 0, p.width, p.height), click=lambda c: io.close()))
    y -= (1 - arrive) * 10 * s
    p.sheet(x, y, w, h, 18 * s)
    drawn.block("sheet", x, y, w, h)
    top = y + h - 14 * s
    if title:
        p.text(x + 18 * s, top - 14 * s, title, 17, "ink", bold=True)
        top -= 34 * s
    return x + 14 * s, top, w - 28 * s


def forget_sheets():
    for key in [k for k in io.moving if k.startswith("sheet.") and k != "sheet." + str(io.open)]:
        del io.moving[key]


def _choose(context, obj):
    if not obj.visible_get():
        obj.hide_set(False)
    if context.mode != 'OBJECT':
        stages.set_mode('OBJECT')
    stages.make_active(context, obj)
    work.arrive(context)
    if work.is_thing(obj):
        work.make_visible(context, obj)


def _hide(obj):
    obj.hide_set(obj.visible_get())
    ui.undo_step("Show or hide")


_BRING = (
    ("Another project", "file", lambda: bpy.ops.wm.append('INVOKE_DEFAULT')),
    ("3D model: GLB, glTF", "box", lambda: bpy.ops.import_scene.gltf('INVOKE_DEFAULT')),
    ("3D model: OBJ", "box", lambda: bpy.ops.wm.obj_import('INVOKE_DEFAULT')),
    ("3D model: FBX", "box", lambda: bpy.ops.wm.fbx_import('INVOKE_DEFAULT')),
    ("3D print: STL", "printer", lambda: bpy.ops.wm.stl_import('INVOKE_DEFAULT')),
    ("Drawing: SVG", "gentle", lambda: bpy.ops.import_curve.svg('INVOKE_DEFAULT')),
    ("Picture to trace", "picture", lambda: bpy.ops.object.empty_image_add('INVOKE_DEFAULT')),
)


def bring_sheet(drawn):
    if io.open != "bring":
        return
    s = drawn.s
    zone = io.zone("bench.bring")
    anchor = zone.box[0] if zone else drawn.p.width / 2
    w = 250 * s
    x, top, w = _sheet(drawn, min(anchor - 70 * s, drawn.p.width - w - MARGIN * s), (MARGIN + BENCH + 10) * s, w,
                       (len(_BRING) * 38 + 62) * s, title="Bring in")
    for index, (word, icon, action) in enumerate(_BRING):
        y = top - (index + 1) * 38 * s + 4 * s
        drawn.button("bring.{:d}".format(index), x, y, w, 34 * s, word, lambda c, action=action: _open_dialog(action),
                     icon=icon, align='LEFT', size=13.5)


def _open_dialog(action):
    io.close()
    shell.later(action, 0.02)


def _hidden(context):
    return [o for o in context.view_layer.objects if o.hide_get() and lighting.FLOOR_TAG not in o]


def _hide_chosen(context):
    for obj in list(context.selected_objects):
        obj.hide_set(True)
    ui.undo_step("Hide")
    work.say("Hidden. Click with the right button beside things to show it again")


def _show_hidden(context):
    for obj in _hidden(context):
        obj.hide_set(False)
    ui.undo_step("Show everything")


def _every_command(name):
    return lambda c: _open_dialog(lambda: bpy.ops.wm.call_menu(name=name))


def _all_tools(context):
    from . import menus
    menus.show(context)


def _here(context, on_thing):
    """What the right button offers: a title and rows of id, word, icon, action."""
    from . import tree
    if context.mode == 'EDIT_MESH':
        return "Chosen points", [
            ("all", "Choose everything", "check", lambda c: ui.run("mesh.select_all", action='SELECT')),
            ("grow", "Choose what is connected", "points", lambda c: ui.run("mesh.select_linked")),
            None,
            ("name", "Name these points", "tag", tree.name_points),
            ("fill", "Close with a side", "plus", lambda c: ui.run("mesh.edge_face_add")),
            ("merge", "Join into one point", "drop", lambda c: ui.run("mesh.merge", type='CENTER')),
            None,
            ("done", "Done reshaping", "leaf", done_shaping),
            ("every", "More…", "more", _every_command("VIEW3D_MT_edit_mesh_context_menu")),
        ]
    obj = context.view_layer.objects.active
    if on_thing and obj is not None:
        rows = [("copy", "Copy", "copy", work.copy_selection), ("fit", "Look at it", "fit", work.ui_fit)]
        if work.is_thing(obj):
            rows += [("drop", "Put on floor", "drop", work.drop)]
        if obj.type == 'MESH':
            rows += [None, ("shape", "Reshape", "points", lambda c: (work.go(c, 'MODEL'), shape(c))),
                     ("sculpt", "Sculpt it", "ball", lambda c: work.go(c, 'SCULPT')),
                     ("paint", "Paint it", "ball", lambda c: work.go(c, 'PAINT'))]
        return obj.name, rows + [
            None, ("point", "Point the assistant at it", "spark", lambda c: tree._point(tree.target_of(obj))),
            ("rename", "Rename", "pen", tree.rename_chosen),
            None, ("hide", "Hide", "eye", _hide_chosen), ("delete", "Delete", "bin", work.delete_selection),
            ("every", "More…", "more", _every_command("VIEW3D_MT_object_context_menu"))]
    rows = [("find", "Add or find anything", "search", _find),
            ("everything", "Look at everything", "fit", lambda c: work.ui_fit(c, everything=True)),
            ("all", "Choose everything", "check", lambda c: ui.run("object.select_all", action='SELECT')),
            ("tools", "All tools", "tools", _all_tools)]
    if _hidden(context):
        rows.append(("show", "Show hidden things", "eye", _show_hidden))
    return "", rows


def context_sheet(drawn):
    """Beside the pointer after a click with the right button."""
    if io.open != "context" or not io.open_data:
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    at_x, at_y, on_thing = io.open_data
    if context.mode in {'SCULPT', 'PAINT_TEXTURE'}:
        w, h = 300 * s, 104 * s
        x = min(max(at_x - w / 2, 8 * s), p.width - w - 8 * s)
        y = min(max(at_y + 18 * s, 8 * s), p.height - h - 8 * s)
        x, top, w = _sheet(drawn, x, y, w, h)
        _brush_sliders(drawn, "here", x + 4 * s, top - 38 * s, w - 8 * s, 34 * s, -40 * s)
        return
    title, rows = _here(context, on_thing)
    h = sum(35 if row else 11 for row in rows) * s + (62 if title else 28) * s
    w = 236 * s
    x = min(max(at_x + 6 * s, 8 * s), p.width - w - 8 * s)
    y = min(max(at_y - h, 8 * s), p.height - h - 8 * s)
    x, top, w = _sheet(drawn, x, y, w, h, title=paint.fit(title, round(17 * s, 1), True, w - 40 * s) if title else "")
    y = top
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
        drawn.button("here." + id, x, y + 1 * s, w, 33 * s, word, click, icon=icon, align='LEFT', size=13.5)


def menu_sheet(drawn):
    if io.open != "menu":
        return
    p, s = drawn.p, drawn.s
    items = [
        ("home", "Home", "leaf", _go_home),
        ("open", "Open…", "page", lambda c: _open_dialog(lambda: bpy.ops.wm.open_mainfile('INVOKE_DEFAULT'))),
        ("save", "Save", "check", lambda c: (io.close(), save(c))),
        ("saveas", "Save as…", "copy", lambda c: _open_dialog(lambda: bpy.ops.wm.save_as_mainfile('INVOKE_DEFAULT'))),
        None,
        ("guide", "Guide", "book", _toggle_guide),
        ("find", "Find anything", "search", _find),
        ("workshop", "Workshop", "tools", lambda c: io.toggle("workshop")),
        None,
        ("settings", "Preferences", "gear", lambda c: _open_dialog(lambda: bpy.ops.screen.userpref_show('INVOKE_DEFAULT'))),
        ("setup", "Set up aratasi", "spark", lambda c: _open_dialog(lambda: bpy.ops.aratasi.setup('INVOKE_DEFAULT'))),
        ("about", "About", "more", lambda c: _open_dialog(lambda: bpy.ops.wm.splash_about('INVOKE_DEFAULT'))),
        None,
        ("quit", "Close aratasi", "close", lambda c: _open_dialog(lambda: bpy.ops.wm.quit_blender('INVOKE_DEFAULT'))),
    ]
    height = sum(38 if item else 13 for item in items) + 26
    x, top, w = _sheet(drawn, MARGIN * s, p.height - (56 + height) * s, 230 * s, height * s)
    y = top
    for item in items:
        if item is None:
            y -= 13 * s
            drawn.rule(x + 6 * s, y + 6 * s, w - 12 * s)
            continue
        y -= 38 * s
        id, word, icon, click = item
        drawn.button("menu." + id, x, y + 2 * s, w, 34 * s, word, click, icon=icon, align='LEFT')


def _go_home(_context):
    from . import home
    io.close()
    home.show()


def _find(_context):
    io.open = "find"
    ui.begin_typing("find")


def _toggle_guide(_context):
    io.close()
    state.put("guide", not state.data["guide"])
    canvas.redraw()


_EDITORS = (
    ("ShaderNodeTree", "Materials", "nodes", "Build materials from connected blocks"),
    ("UV", "Unwrap", "unwrap", "Lay a surface out flat for pictures"),
    ("FCURVES", "Motion curves", "curves", "Fine control over how things move"),
    ("DOPESHEET", "Timing", "film", "Every saved pose of everything"),
    ("GeometryNodeTree", "Growing shapes", "points", "Shapes made by connected blocks"),
    ("CompositorNodeTree", "Picture effects", "picture", "Change a picture after it is taken"),
    ("SEQUENCE_EDITOR", "Film editor", "film", "Cut films and sound together"),
    ("TEXT_EDITOR", "Scripts", "script", "Write Python"),
)


def workshop_sheet(drawn):
    if io.open != "workshop":
        return
    p, s = drawn.p, drawn.s
    columns, tile, high = 4, 134 * s, 116 * s
    w = columns * tile + 40 * s
    h = 2 * high + 122 * s
    x, top, w = _sheet(drawn, middle(drawn) - w / 2, p.height / 2 - h / 2, w, h, title="Workshop")
    p.text(x + 4 * s, top - 6 * s, "For when you know exactly what you want. Each opens in the whole window.", 13, "quiet")
    top -= 20 * s
    for index, (kind, word, icon, tip) in enumerate(_EDITORS):
        column, line = index % columns, index // columns
        drawn.tile("workshop." + kind, x + 6 * s + column * tile, top - (line + 1) * high, tile - 6 * s, high - 8 * s, word,
                   lambda c, kind=kind: (io.close(), shell.open_editor(kind)), icon=icon, tip=tip)
    y = top - 2 * high - 40 * s
    drawn.button("workshop.all", x + 6 * s, y, 210 * s, 34 * s, "Every setting", lambda c: (io.close(), shell.open_settings()),
                 icon="gear", kind='SOFT', size=13.5, tip="The full settings of what is chosen, beside the view")
    drawn.button("workshop.classic", x + 226 * s, y, 220 * s, 34 * s, "Classic layout", classic, icon="panes", kind='SOFT',
                 size=13.5, tip="Many panes at once, as older tutorials show them. A button there brings you back")


def classic(_context):
    io.close()
    from .. import ops
    shell.later(lambda: ops.set_interface(bpy.context, 'FULL'))


# -----------------------------------------------------------------------------
# Beside the object: how it is

def _screen_box(drawn, obj):
    from bpy_extras import view3d_utils
    context = drawn.context
    # A lamp is where its sign is, which waits at the edge when the lamp itself is outside. See handles.draw_lamps().
    sign = next((z.box for z in drawn.zones if z.id == "lamp." + obj.name), None)
    if sign is not None:
        x, y, w, h = sign
        return x, y, x + w, y + h
    found = [view3d_utils.location_3d_to_region_2d(context.region, context.region_data, obj.matrix_world @ Vector(c))
             for c in obj.bound_box]
    found = [c for c in found if c is not None]
    if not found:
        return None
    return (min(c.x for c in found), min(c.y for c in found), max(c.x for c in found), max(c.y for c in found))


def _card_place(drawn, obj, w, h):
    """
    Beside the object, where it covers least of the other things, and still while something moves.
    """
    p, s, context = drawn.p, drawn.s, drawn.context
    left, bottom, width, height = free_area(p.width, p.height, s)
    left += 6 * s
    right = left + width - 14 * s
    box = _screen_box(drawn, obj) or (p.width / 2,) * 4
    busy = io.pressed is not None or bool(context.window.modal_operators)
    fresh = _card["object"] != obj.name
    if fresh or not busy or _card["x"] is None:
        away = 58 * s
        lowest, highest = bottom + 4 * s, max(bottom + height - h, bottom + 4 * s)
        beside = min(max((box[1] + box[3]) / 2 - h / 2, lowest), highest)
        others = [b for o in work.largest(context, 60) if o != obj and (b := _screen_box(drawn, o)) is not None]
        others += [(x, y, x + wide, y + tall) for z in drawn.zones if z.id.startswith("lamp.") and z.id != "lamp." + obj.name
                   for x, y, wide, tall in (z.box,)]

        def covered(x, y, low_x, low_y, high_x, high_y):
            over = max(min(x + w, high_x) - max(x, low_x), 0) * max(min(y + h, high_y) - max(y, low_y), 0)
            return over / max(min((high_x - low_x) * (high_y - low_y), w * h), 1.0)

        def cost(x, y, side):
            covers = sum(covered(x, y, *other) for other in others)
            # The thing itself has its handles around it.
            itself = covered(x, y, box[0] - 20 * s, box[1] - 20 * s, box[2] + 20 * s, box[3] + 44 * s)
            far = max(x - box[2], box[0] - x - w, 0) / width + abs(y - beside) / height
            # It does not change its place for a small gain.
            return covers * 2 + itself * 3 + far + (0.0 if side == _card["side"] and not fresh else 0.35)
        places = [(min(max(x, left), right - w), y, (side, level)) for x, side in (
            (box[2] + away, 1), (box[0] - away - w, -1), (right - w, 1), (left, -1))
            for y, level in ((beside, 0), (highest, 1), (lowest, -1))]
        middle_x = min(max((box[0] + box[2] - w) / 2, left), right - w)
        places += [(middle_x, highest, (0, 1)), (middle_x, lowest, (0, -1))]
        x, y, _card["side"] = min(places, key=lambda place: cost(*place))
        _card.update(object=obj.name, x=x, y=y)
    if fresh:
        for key in ("card.x", "card.y", "card"):
            ui.gone(key)
    return ui.ease("card.x", _card["x"], 18.0), ui.ease("card.y", _card["y"], 18.0), box


def _friendly_kind(obj):
    return {'LIGHT': "Lamp", 'CAMERA': "Camera", 'FONT': "Text", 'EMPTY': "Marker", 'ARMATURE': "Skeleton"}.get(obj.type, "")


def _material_texture(material, size):
    if material is None:
        return None
    key = material.get(materials._TAG)
    if key in materials.PRESETS:
        _label, code, rough, metal, pattern, extra = materials.PRESETS[key]
        socket = materials.base_color_socket(material)
        if socket is not None:
            code = _hex(socket.default_value)
        return glyphs.material_ball(code, metallic=metal, roughness=rough, glass="Transmission Weight" in extra,
                                    pattern=pattern, size=size)
    return glyphs.material_ball(_hex(material.diffuse_color), metallic=round(materials.metal(material), 1),
                                roughness=round(material.roughness, 1), size=size)


def _hex(color):
    return "#" + "".join("{:02X}".format(round(handles.look_srgb(c) * 255)) for c in color[:3])


def _card_rows(drawn, obj):
    """The lines of the card, each a function of ``(x, y, width, last)``."""
    context = drawn.context
    line = 36 * drawn.s
    rows = []

    def length(id, label, value, change, undo, *, step=None, low=1e-5):
        pace = step or max(abs(value), 0.05) * 0.006
        rows.append(lambda x, y, w, last: drawn.number(
            "card." + id, x, y, w, line, label, value, change, show=work.show_length, read=work.length_reader(value),
            step=pace, low=low, undo=undo, last=last))

    def plain(id, label, value, change, undo, **options):
        rows.append(lambda x, y, w, last: drawn.number("card." + id, x, y, w, line, label, value, change, undo=undo, last=last, **options))

    more = io.open_card
    if work.is_thing(obj):
        if obj.type == 'FONT':
            rows.append(lambda x, y, w, last: drawn.field(
                "card.words", x - 6 * drawn.s, y + 3 * drawn.s, w + 12 * drawn.s, line - 5 * drawn.s, obj.data.body, _set_words(obj),
                hint="Write something", radius=9 * drawn.s, live=_live_words(obj)))
            size = obj.data.size
            length("letters", "Letter size", size, lambda v: setattr(obj.data, "size", v), "Letter size")
            length("extrude", "Thickness", obj.data.extrude * 2, lambda v: setattr(obj.data, "extrude", v / 2), "Thickness",
                   step=size * 0.002, low=0.0)
        else:
            for axis, label in enumerate(("Width", "Depth", "Height")):
                length("size{:d}".format(axis), label, obj.dimensions[axis],
                       lambda v, axis=axis: work.set_dimension(obj, axis, v), label)
        material = obj.active_material
        rows.append(lambda x, y, w, last: drawn.row(
            "card.material", x - 0, y, w, line, "Material", material.name if material else "None yet",
            lambda c: io.toggle("materials"), texture=_material_texture(material, int(40 * drawn.s)), last=last,
            tip="What it is made of"))
        if obj.type in {'MESH', 'FONT', 'CURVE'}:
            bevel = work.modifier(obj, 'BEVEL') if obj.type == 'MESH' else None
            if obj.type == 'MESH':
                if bevel is None:
                    rows.append(lambda x, y, w, last: drawn.switch(
                        "card.round", x, y, w, line, "Rounded edges", False, lambda c: work.effect(c, 'BEVEL'), last=last,
                        tip="Edges that catch the light"))
                else:
                    length("round", "Rounded edges", bevel.width, lambda v: setattr(bevel, "width", v), "Rounded edges",
                           step=max(obj.dimensions) * 0.0006, low=0.0)
        if more:
            if obj.type == 'MESH':
                rows.append(lambda x, y, w, last: drawn.switch(
                    "card.smooth", x, y, w, line, "Smooth look", work.is_smooth(obj), work.toggle_smooth, last=last,
                    tip="Hide the flat sides the surface is made of"))
                soft = work.modifier(obj, 'SUBSURF')
                if soft is None:
                    rows.append(lambda x, y, w, last: drawn.switch(
                        "card.soft", x, y, w, line, "Softer shape", False, lambda c: work.effect(c, 'SUBSURF'), last=last,
                        tip="Melt corners into curves"))
                else:
                    def level(value):
                        soft.levels = soft.render_levels = int(round(value))
                    plain("soft", "Softer shape", soft.levels, level, "Softer shape", step=0.02, low=0, high=4, show=lambda v: str(int(v)))
                shell_ = work.modifier(obj, 'SOLIDIFY')
                if shell_ is None:
                    rows.append(lambda x, y, w, last: drawn.switch(
                        "card.hollow", x, y, w, line, "Walls", False, lambda c: work.effect(c, 'SOLIDIFY'), last=last,
                        tip="Give a thin surface thickness"))
                else:
                    length("hollow", "Walls", shell_.thickness, lambda v: setattr(shell_, "thickness", v), "Walls",
                           step=max(obj.dimensions) * 0.0006)
                rows.append(lambda x, y, w, last: drawn.switch(
                    "card.mirror", x, y, w, line, "Mirrored", work.modifier(obj, 'MIRROR') is not None,
                    lambda c: work.effect(c, 'MIRROR'), last=last, tip="Whatever you do on one side happens on the other"))
                copies = work.modifier(obj, 'ARRAY')
                if copies is None:
                    rows.append(lambda x, y, w, last: drawn.switch(
                        "card.repeat", x, y, w, line, "In a row", False, lambda c: work.effect(c, 'ARRAY'), last=last,
                        tip="Several of them side by side"))
                else:
                    plain("repeat", "In a row", copies.count, lambda v: setattr(copies, "count", int(round(v))), "In a row",
                          step=0.03, low=1, high=200, show=lambda v: str(int(v)))
            for axis, label in enumerate(("Left, right", "Front, back", "Height above floor")):
                if axis == 2:
                    base = work.world_bounds(obj)[0].z
                    length("place2", label, base, lambda v, base=base: _raise(obj, v), "Move", step=max(obj.dimensions) * 0.004, low=None)
                else:
                    length("place{:d}".format(axis), label, obj.location[axis],
                           lambda v, axis=axis: _place(obj, axis, v), "Move", step=max(obj.dimensions) * 0.004, low=None)
            import math
            plain("turn", "Turned", math.degrees(obj.rotation_euler.z), lambda v: _turn(obj, v), "Turn", step=0.5,
                  show=lambda v: "{:.0f}°".format(v), read=lambda t: float(t.replace("°", "").replace(",", ".")))
    elif obj.type == 'LIGHT':
        lamp = obj.data
        watts = lamp.type != 'SUN'
        plain("power", "Power", lamp.energy, lambda v: setattr(lamp, "energy", v), "Power",
              step=max(lamp.energy, 0.5) * 0.008, low=0.0, show=lambda v: "{:.0f} W".format(v) if watts else "{:.1f}".format(v),
              read=lambda t: float(t.lower().replace("w", "").replace(",", ".")))
        rows.append(lambda x, y, w, last: _color_row(drawn, "card.shine", x, y, w, line, "Colour", lamp, last))
        if lamp.type == 'AREA':
            length("wide", "Size", lamp.size, lambda v: setattr(lamp, "size", v), "Size")
        elif lamp.type != 'SUN':
            length("wide", "Size", lamp.shadow_soft_size, lambda v: setattr(lamp, "shadow_soft_size", v), "Size", low=0.0)
        rows.append(lambda x, y, w, last: drawn.switch(
            "card.shadow", x, y, w, line, "Casts shadows", lamp.use_shadow, lambda c: setattr(lamp, "use_shadow", not lamp.use_shadow), last=last))
    elif obj.type == 'CAMERA':
        lens = obj.data
        plain("lens", "Zoom", lens.lens, lambda v: setattr(lens, "lens", v), "Zoom", step=0.2, low=10, high=300,
              show=lambda v: "{:.0f} mm".format(v), read=lambda t: float(t.lower().replace("mm", "").replace(",", ".")))
        rows.append(lambda x, y, w, last: drawn.switch(
            "card.blur", x, y, w, line, "Blurred background", lens.dof.use_dof, lambda c: _toggle_blur(c, obj), last=last,
            tip="Sharp where your work is, soft behind it"))
    return rows, line


def _color_row(drawn, id, x, y, w, h, label, owner, last):
    p, s = drawn.p, drawn.s
    hover = drawn.zone(id, x - 8 * s, y, w + 16 * s, h, click=lambda c: io.toggle("color", owner.name), tip="Choose a colour")
    if hover:
        p.rect(x - 8 * s, y, w + 16 * s, h, "hover", 9 * s)
    elif not last:
        drawn.rule(x, y, w)
    p.text(x, y + h / 2 - 5 * s, label, 14, "quiet")
    p.rect(x + w - 42 * s, y + 8 * s, 42 * s, h - 16 * s, [handles.look_srgb(c) for c in owner.color], 8 * s, edge="line", edge_width=s)


def _toggle_blur(context, camera):
    blur = camera.data.dof
    blur.use_dof = not blur.use_dof
    if blur.use_dof:
        center, _radius = lighting.scene_bounds(context.scene, context.view_layer)
        blur.focus_distance = (center - camera.matrix_world.translation).length
        blur.aperture_fstop = 1.8
    ui.undo_step("Blurred background")


def _set_words(obj):
    def commit(_context, text):
        obj.data.body = text or "Hello"
        ui.undo_step("Write")
    return commit


def _live_words(obj):
    def live(text):
        obj.data.body = text or " "
    return live


def _place(obj, axis, value):
    obj.location[axis] = value


def _raise(obj, value):
    bpy.context.view_layer.update()
    obj.location.z += value - work.world_bounds(obj)[0].z
    bpy.context.view_layer.update()


def _turn(obj, degrees):
    import math
    if obj.rotation_mode in {'QUATERNION', 'AXIS_ANGLE'}:
        obj.rotation_mode = 'XYZ'
    obj.rotation_euler.z = math.radians(degrees)


def card(drawn):
    if io_home() or shell.place() != 'SCENE' or drawn.context.mode != 'OBJECT' or io.open in {"picture", "workshop"}:
        _card["object"] = ""
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    stage = shell.stage(context)
    if stage in {'RENDER', 'ANIMATE'}:
        _card["object"] = ""
        return
    obj = work.selected(context)
    if obj is None or work.invite(context) is not None:
        _card["object"] = ""
        return
    many = len(context.selected_objects)
    rows, line = _card_rows(drawn, obj)
    extra = work.is_thing(obj)
    w = 262 * s
    h = 58 * s + len(rows) * line + (44 * s if extra else 12 * s)
    limit = p.height - (BENCH + MARGIN * 2 + HEADER) * s
    h = min(h, limit)
    x, y, box = _card_place(drawn, obj, w, h)
    moving = any(o.bl_idname.startswith(("TRANSFORM_OT", "VIEW3D_OT")) for o in context.window.modal_operators) or \
        (io.pressed or "").startswith("handle.")
    arrive = ui.appear("card")
    p.fade = arrive * ui.ease("card.fade", 0.0 if moving else 1.0, 18.0)
    if p.fade < 0.03:
        p.fade = 1.0
        return
    # The thin line that says whose card this is.
    edge = x if x > box[2] else x + w
    if x > box[2] or x + w < box[0]:
        anchor = box[2] if x > box[2] else box[0]
        level = min(max((box[1] + box[3]) / 2, y + 20 * s), y + h - 20 * s)
        p.line(((anchor, (box[1] + box[3]) / 2), ((anchor + edge) / 2, level), (edge, level)), 1.4 * s, "accent", alpha=0.6)
        p.rect(anchor - 3 * s, (box[1] + box[3]) / 2 - 3 * s, 6 * s, 6 * s, "accent", 3 * s)
    grown = 0.96 + 0.04 * arrive
    p.sheet(x, y, w, h * grown, 18 * s)
    drawn.block("card", x, y, w, h)
    if moving:
        p.fade = 1.0
    top = y + h
    inner, width = x + 18 * s, w - 36 * s
    base = top - 33 * s
    if io.focus == "card.name":
        drawn.fields["card.name"] = ui.Field("card.name", _rename(obj))
        drawn.zone("card.name", inner - 6 * s, top - 44 * s, width - 60 * s, 32 * s)
        p.rect(inner - 8 * s, top - 43 * s, width - 60 * s, 30 * s, "paper", 9 * s, edge="accent", edge_width=2 * s)
        drawn.typed(inner, base, width - 76 * s, 17, bold=True)
    else:
        title = obj.name if many == 1 else "{:d} things".format(many)
        hover = drawn.zone("card.name", inner - 6 * s, top - 44 * s, width - 60 * s, 32 * s,
                           click=lambda c: ui.begin_typing("card.name", obj.name), tip="Click to rename")
        if hover:
            p.rect(inner - 8 * s, top - 43 * s, width - 60 * s, 30 * s, "hover", 9 * s)
        p.text(inner, base, title, 17, "ink", bold=True, width=width - 72 * s)
    drawn.sign("card.copy", x + w - 70 * s, top - 43 * s, 28 * s, "copy", work.copy_selection, tip="Make a copy (Shift D)")
    drawn.sign("card.delete", x + w - 41 * s, top - 43 * s, 28 * s, "bin", work.delete_selection, tip="Remove it (Delete)")

    foot = 44 * s if extra else 12 * s
    view_h = h - 56 * s - foot
    content = len(rows) * line
    start = drawn.scrolled("card.rows", x + 2 * s, y + foot, w - 4 * s, view_h, content) if content > view_h + 1 else top - 56 * s
    for index, row in enumerate(rows):
        row(inner, start - (index + 1) * line, width, index == len(rows) - 1)
    if content > view_h + 1:
        drawn.scrolled_end()
    if extra:
        drawn.rule(inner, y + foot - 1 * s, width)
        more = io.open_card
        drawn.button("card.more", x + 10 * s, y + 7 * s, 84 * s, 30 * s, "Less" if more else "More", _toggle_more,
                     icon="down" if more else "up", size=13)
        if stage == 'MODEL':
            drawn.button("card.drop", x + w - 134 * s, y + 7 * s, 124 * s, 30 * s, "Put on floor", work.drop, icon="drop", size=13,
                         tip="Set it down on the floor")
    p.fade = 1.0


def _toggle_more(_context):
    io.open_card = not io.open_card
    io.scrolls.pop("card.rows", None)


def _rename(obj):
    def commit(_context, text):
        if text.strip():
            old = obj.name
            obj.name = text.strip()
            desk.renamed(old, obj.name)
            ui.undo_step("Rename")
    return commit


def materials_sheet(drawn):
    if io.open != "materials":
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    obj = work.selected(context)
    columns, tile, high = 4, 84 * s, 92 * s
    count = len(materials.PRESETS)
    lines = -(-count // columns)
    colored = obj is not None and obj.active_material is not None and \
        materials.base_color_socket(obj.active_material) is not None
    w, h = columns * tile + 28 * s, lines * high + (108 if colored else 62) * s
    zone = io.zone("card.material")
    x = _card["x"] if _card["x"] is not None else p.width / 2
    x = x + 276 * s if x + 276 * s + w < p.width - 10 * s else x - w - 12 * s
    y = min(max((zone.box[1] if zone else p.height / 2) - h / 2, MARGIN * s), p.height - h - HEADER * s)
    x, top, w = _sheet(drawn, max(x, 8 * s), y, w, h, title="What is it made of?")
    current = obj.active_material.get(materials._TAG) if obj and obj.active_material else None
    for index, (key, value) in enumerate(materials.PRESETS.items()):
        label, code, rough, metal, pattern, extra = value
        texture = glyphs.material_ball(code, metallic=metal, roughness=rough, glass="Transmission Weight" in extra,
                                       pattern=pattern, size=int(54 * s))
        column, row = index % columns, index // columns
        drawn.tile("material." + key, x + column * tile, top - (row + 1) * high, tile - 2 * s, high - 4 * s,
                   label.replace("Painted ", "").replace(" wood", "").replace("Glossy ", "").replace("Brushed ", "").capitalize(),
                   lambda c, key=key: work.set_material(c, key), texture=texture, on=current == key, tip=label)
    socket = materials.base_color_socket(obj.active_material) if obj and obj.active_material else None
    y = top - lines * high - 42 * s
    if socket is not None:
        drawn.button("material.color", x + 2 * s, y, 150 * s, 32 * s, "Its colour", lambda c: io.toggle("color", "material"),
                     kind='SOFT', size=13)
        p.rect(x + 122 * s, y + 8 * s, 18 * s, 16 * s, [handles.look_srgb(c) for c in socket.default_value[:3]], 5 * s,
               edge="line", edge_width=s)


# -----------------------------------------------------------------------------
# Colour

def _color_owner(context):
    """What the colour sheet changes: ``(get, set)`` in linear RGB."""
    data = io.open_data
    if data == "brush":
        owner = _brush_value(context, context.tool_settings.image_paint, "color")
        return lambda: tuple(owner.color), lambda c: setattr(owner, "color", c)
    if data == "material":
        obj = work.selected(context)
        material = obj.active_material if obj else None
        socket = materials.base_color_socket(material)
        if socket is None:
            return None

        def put(color):
            if material.get(materials._TAG) and material.users > 1:
                pass  # Everything made of this material changes with it.
            socket.default_value = (*color, 1.0)
            material.diffuse_color = (*color, 1.0)
        return lambda: tuple(socket.default_value[:3]), put
    lamp = bpy.data.lights.get(data) if data else None
    if lamp is None:
        return None
    return lambda: tuple(lamp.color), lambda c: setattr(lamp, "color", c)


_picker = {"hue": 0.0, "texture": None, "for": None}


def _square_texture(hue):
    """Saturation from left to right, brightness from bottom to top, for one hue."""
    import numpy as np
    key = round(hue, 3)
    if _picker["for"] != key:
        import colorsys
        size = 48
        full = np.array(colorsys.hsv_to_rgb(hue, 1.0, 1.0), dtype=np.float32)
        across = np.linspace(0, 1, size, dtype=np.float32)
        saturation, value = np.meshgrid(across, across)
        rgb = (1 - saturation[..., None] * (1 - full)) * value[..., None]
        rgba = np.concatenate([rgb, np.ones((size, size, 1), dtype=np.float32)], axis=2)
        _picker["texture"] = glyphs.upload(rgba)
        _picker["for"] = key
    return _picker["texture"]


def _hue_texture():
    if "hues" not in _picker:
        import colorsys
        import numpy as np
        row = np.array([[*colorsys.hsv_to_rgb(i / 63, 1.0, 1.0), 1.0] for i in range(64)], dtype=np.float32)
        _picker["hues"] = glyphs.upload(np.stack([row, row]))
    return _picker["hues"]


def color_sheet(drawn):
    if io.open != "color":
        return
    import colorsys
    p, s, context = drawn.p, drawn.s, drawn.context
    owner = _color_owner(context)
    if owner is None:
        io.close()
        return
    get, put = owner
    shown = [handles.look_srgb(c) for c in get()]
    hue, saturation, value = colorsys.rgb_to_hsv(*shown)
    if saturation > 0.01 and value > 0.01:
        # Grey has no hue: keep the one that was chosen, so the square does not jump to red.
        if abs(hue - _picker["hue"]) > 0.004 and not io.pressed:
            _picker["hue"] = hue
    hue = _picker["hue"]
    w, h = 262 * s, 284 * s
    pointed = io.moving.get("color.anchor")
    if pointed is None or "sheet.color" not in io.moving:
        io.moving["color.anchor"] = pointed = [*io.pointer, 0.0]
    x = min(max(pointed[0] - w / 2, 8 * s), p.width - w - 8 * s)
    y = min(max(pointed[1] + 28 * s, 8 * s), p.height - h - 8 * s)
    x, top, w = _sheet(drawn, x, y, w, h)

    def set_hsv(h_, s_, v_):
        rgb = colorsys.hsv_to_rgb(h_, min(max(s_, 0.0), 1.0), min(max(v_, 0.0), 1.0))
        put(tuple(materials.srgb_to_linear(c) for c in rgb))
    square = w
    high = 176 * s
    bottom = top - high
    p.picture(_square_texture(hue), x, bottom, square, high, radius=12 * s, encoded=True)

    def at_pointer(event):
        if not hasattr(event, "mouse_region_x"):
            return
        set_hsv(hue, (event.mouse_region_x - x) / square, (event.mouse_region_y - bottom) / high)
    drawn.zone("color.square", x, bottom, square, high, drag=lambda c, v, dx, dy, e: at_pointer(e),
               release=lambda c: ui.undo_step("Colour"),
               click=lambda c: (set_hsv(hue, (io.pointer[0] - x) / square, (io.pointer[1] - bottom) / high), ui.undo_step("Colour")))
    dot = 16 * s
    p.layer()
    p.rect(x + saturation * square - dot / 2, bottom + value * high - dot / 2, dot, dot, shown, dot / 2, edge="#FFFFFF", edge_width=2.5 * s)
    line = bottom - 30 * s
    p.picture(_hue_texture(), x, line, w, 16 * s, radius=8 * s, encoded=True)

    def set_hue(position):
        _picker["hue"] = min(max((position - x) / w, 0.0), 0.999)
        set_hsv(_picker["hue"], saturation if saturation > 0.02 else 0.6, value if value > 0.05 else 0.8)
    drawn.zone("color.hue", x, line - 6 * s, w, 28 * s, click=lambda c: (set_hue(io.pointer[0]), ui.undo_step("Colour")),
               drag=lambda c, v, dx, dy, e: set_hue(e.mouse_region_x) if hasattr(e, "mouse_region_x") else None,
               release=lambda c: ui.undo_step("Colour"))
    p.layer()
    p.rect(x + hue * w - 9 * s, line - 1 * s, 18 * s, 18 * s, colorsys.hsv_to_rgb(hue, 1, 1), 9 * s, edge="#FFFFFF", edge_width=2.5 * s)
    code = "#" + "".join("{:02X}".format(round(c * 255)) for c in shown)

    def commit(_context, text):
        color = materials.hex_color(text.strip())
        put(color[:3])
        ui.undo_step("Colour")
    drawn.field("color.code", x, line - 46 * s, 116 * s, 34 * s, code, commit, radius=10 * s)
    for index, preset in enumerate(("#F3F1EA", "#17664F", "#FF5A6E", "#F2C94C")):
        left = x + 128 * s + index * 27 * s
        hover = drawn.zone("color.preset{:d}".format(index), left, line - 42 * s, 26 * s, 28 * s,
                           click=lambda c, preset=preset: (put(materials.hex_color(preset)[:3]), ui.undo_step("Colour")))
        p.rect(left + 2 * s, line - 40 * s, 22 * s, 22 * s, look.srgb(preset), 11 * s, edge="ink" if hover else "line", edge_width=1.4 * s)


# -----------------------------------------------------------------------------
# Notes

def invitation(drawn):
    if io_home() or shell.place() != 'SCENE' or io.open:
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    found = work.invite(context)
    if found is None:
        ui.gone("invite")
        return
    title, words, button, action = found
    arrive = ui.appear("invite")
    w = 380 * s
    text_h = p.paragraph_height(words, w - 48 * s, 14)
    h = text_h + 122 * s
    left, bottom, width, height = free_area(p.width, p.height, s)
    x = middle(drawn) - w / 2
    y = bottom + 14 * s - (1 - arrive) * 16 * s
    p.fade = arrive
    p.sheet(x, y, w, h, 20 * s)
    drawn.block("invite", x, y, w, h)
    p.text(x + 24 * s, y + h - 36 * s, title, 17, "ink", bold=True, width=w - 48 * s)
    p.paragraph(x + 24 * s, y + h - 46 * s, words, w - 48 * s, 14, "quiet")
    drawn.button("invite.yes", x + 24 * s, y + 20 * s, 180 * s, 40 * s, button, action, kind='MAIN', radius=13 * s)
    drawn.button("invite.no", x + 212 * s, y + 20 * s, 100 * s, 40 * s, "Not now", work.decline)
    p.fade = 1.0


def health(drawn):
    """Silent while all is well. Otherwise one line with its remedy."""
    if io_home() or shell.place() != 'SCENE' or io.open or not doctor.issues or work.invite(drawn.context):
        return
    stage = shell.stage(drawn.context)
    issues = [i for i in doctor.issues if stage in {'RENDER', 'LIGHT'} or i.key.startswith(("inside", "heavy", "memory", "missing"))]
    # A camera and light come by themselves with the first picture.
    issues = [i for i in issues if i.key not in _dismissed and i.key not in {"camera", "light"}]
    if not issues:
        return
    p, s = drawn.p, drawn.s
    issue = issues[0]
    words = paint.text_width(issue.text, round(13.5 * s, 1))
    fix = paint.text_width(issue.fix_label, round(13 * s, 1), True) + 30 * s
    w = min(words + fix + 96 * s, free_area(p.width, p.height, s)[2])
    x = middle(drawn) - w / 2
    y = (MARGIN + BENCH + 14 + _strip_height()) * s
    p.sheet(x, y, w, 44 * s, 22 * s, lift=0.7)
    drawn.block("health", x, y, w, 44 * s)
    p.icon("alert", x + 14 * s, y + 12 * s, 20 * s, 'WARN')
    p.text(x + 42 * s, y + 17 * s, issue.text, 13.5, "ink", width=w - fix - 92 * s)
    drawn.button("health.fix", x + w - fix - 42 * s, y + 7 * s, fix, 30 * s, issue.fix_label,
                 lambda c: ui.run("aratasi.doctor_fix", key=issue.key), kind='MAIN', size=13)
    drawn.sign("health.close", x + w - 37 * s, y + 9 * s, 26 * s, "close", lambda c: _dismissed.add(issue.key), tip="Leave it as it is")


_dismissed = set()


def wait_note(drawn):
    """The first time a material is seen in true light, the graphics card has to prepare it."""
    context = drawn.context
    if io_home() or shell.place() != 'SCENE' or context.space_data.shading.type == 'SOLID' or \
            not bpy.app.is_job_running('SHADER_COMPILATION'):
        ui.gone("wait")
        return
    if ui.appear("wait") < 0.9:
        return
    p, s = drawn.p, drawn.s
    words = "Getting the light ready…"
    w = paint.text_width(words, round(13.5 * s, 1)) + 34 * s
    x, y = middle(drawn) - w / 2, p.height - 58 * s
    p.sheet(x, y, w, 36 * s, 18 * s, lift=0.5)
    p.text(x + 17 * s, y + 13 * s, words, 13.5, "ink")
    io.restless = True


def toast(drawn):
    """What :func:`work.say` was told, for a few seconds."""
    import time
    said = work.said
    if not said["text"] or io_home():
        return
    age = time.monotonic() - said["since"]
    if age > 5.0:
        said["text"] = ""
        return
    p, s = drawn.p, drawn.s
    p.fade = min(ui.appear("toast"), (5.0 - age) * 2, 1.0)
    w = paint.text_width(said["text"], round(14 * s, 1)) + 36 * s
    x, y = middle(drawn) - w / 2, p.height - (190 if state.data["guide"] else 104) * s
    p.layer()
    p.rect(x, y, w, 38 * s, "ink", 19 * s)
    p.text(x + 18 * s, y + 14 * s, said["text"], 14, "paper")
    p.fade = 1.0
    io.restless = True


_explained = {"step": None}  # The step whose "how" is shown instead of its "why".


def guide_note(drawn):
    """The present step of the guided project: what, why, and a way to have it done."""
    if io_home() or shell.place() != 'SCENE' or not state.data["guide"] or io.open in {"picture", "workshop"}:
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    steps = guide.steps()
    current = guide.current_step(context)
    w = 430 * s
    x = middle(drawn) - w / 2
    top = p.height - 14 * s
    # Between the name on the left and the button on the right, or below them where that is too narrow.
    left = max((z.box[0] + z.box[2] for z in drawn.zones if z.id in {"header", "tools"}), default=0) + 14 * s
    right = min((z.box[0] for z in drawn.zones if z.id in {"take", "assistant.open"}), default=p.width) - 12 * s
    if right - left >= w:
        x = min(max(x, left), right - w)
    else:
        top -= 48 * s
    if current is None:
        h = 52 * s
        p.sheet(x, top - h, w, h, 18 * s, lift=0.6)
        drawn.block("guide", x, top - h, w, h)
        p.icon("spark", x + 16 * s, top - 36 * s, 20 * s)
        p.text(x + 46 * s, top - 31 * s, "You made it. That was the whole project.", 14, "ink", bold=True)
        drawn.sign("guide.close", x + w - 42 * s, top - 40 * s, 28 * s, "close", _toggle_guide)
        return
    step = steps[current]
    explaining = _explained["step"] == (state.data["project"], current)
    words = step.how if explaining else step.why
    text_h = p.paragraph_height(words, w - 150 * s, 13)
    h = max(text_h + 54 * s, 92 * s)
    y = top - h
    p.sheet(x, y, w, h, 18 * s, lift=0.6)
    drawn.block("guide", x, y, w, h)
    dots = x + 18 * s
    for index in range(len(steps)):
        done, here = guide.is_done(context, index), index == current
        width = (18 if here else 7) * s
        p.rect(dots, top - 17 * s, width, 5 * s, "accent" if done or here else "line", 3 * s, alpha=1.0 if here else 0.55 if done else 1.0)
        dots += width + 4 * s
    p.text(x + 18 * s, top - 38 * s, step.title, 15.5, "ink", bold=True, width=w - 160 * s)
    p.paragraph(x + 18 * s, top - 42 * s, words, w - 150 * s, 13, "quiet")
    drawn.button("guide.do", x + w - 128 * s, y + 33 * s, 114 * s, 32 * s, step.do_label,
                 lambda c: _guide_do(c, current), kind='MAIN', size=13)

    def explain(_context):
        _explained["step"] = None if explaining else (state.data["project"], current)
    by_hand = step.done is None  # Nothing can tell whether it is done but the person.
    drawn.button("guide.how", x + w - 128 * s, y + 7 * s, (50 if by_hand else 114) * s, 23 * s,
                 ("Why" if explaining else "How") if by_hand else "Why do this?" if explaining else "Show me how",
                 explain, size=12)
    if by_hand:
        drawn.button("guide.next", x + w - 76 * s, y + 7 * s, 62 * s, 23 * s, "I did it",
                     lambda c: ui.run("aratasi.guide_tick", index=current), size=12)
    drawn.sign("guide.close", x + w - 26 * s, top - 23 * s, 18 * s, "close", _toggle_guide, tip="Put the guide away")


def _guide_do(context, index):
    ui.run("aratasi.guide_do", index=index)
    work.arrive(context)
    work.ui_fit(context, everything=True)


# -----------------------------------------------------------------------------
# Find

def _found(text):
    """Actions whose name has the words that were typed, the studio's own first."""
    words = text.lower().split()
    if not words:
        return []
    own = [(word, icon, lambda c, icon=icon: work.add_shape(c, icon)) for icon, word in work.SHAPES]
    own = [("Add " + word, icon, action) for word, icon, action in own]
    own += [("Go to " + label, "right", lambda c, key=key: work.go(c, key)) for key, label, _tip in work.STAGES]
    own += [(value[0], "ball", lambda c, key=key: work.set_material(c, key)) for key, value in materials.PRESETS.items()]
    own += [("Take picture", "photo", take_picture), ("Undo", "undo", lambda c: shell.later(_undo)),
            ("Save", "check", save), ("Home", "leaf", _go_home), ("All tools", "tools", _all_tools), ("Workshop", "tools", lambda c: io.toggle("workshop")),
            ("Night", "moon", lambda c: set_look(c, 'NIGHT')), ("Day", "sun", lambda c: set_look(c, 'DAY')),
            ("Copy", "copy", work.copy_selection), ("Delete", "bin", work.delete_selection),
            ("Put on floor", "drop", work.drop), ("Reshape", "points", shape), ("Preferences", "gear",
             lambda c: _open_dialog(lambda: bpy.ops.screen.userpref_show('INVOKE_DEFAULT')))]
    return [item for item in own if all(any(part.startswith(word) for part in item[0].lower().split()) for word in words)][:6]


def find_sheet(drawn):
    if io.open != "find":
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    text = io.text if io.focus == "find" else ""
    found = _found(text)
    from . import talk
    w = 520 * s
    lines = len(found) + (2 if text.strip() else 0)
    h = (74 + lines * 40 + (8 if lines else 0)) * s
    x = middle(drawn) - w / 2
    y = p.height * 0.68 - h
    p.layer()
    p.rect(0, 0, p.width, p.height, "#0B0F11", alpha=0.18 * ui.appear("find.dim"))
    left, top, inner = _sheet(drawn, x, y, w, h)

    def commit(context, words):
        io.close()
        ui.gone("find.dim")
        if not words.strip():
            return
        hits = _found(words)
        if hits:
            hits[0][2](context)
        else:
            talk.ask(context, words)
    drawn.field("find", left, top - 46 * s, inner, 46 * s, "", commit, hint="Find anything, or say what you want", icon="search", size=16,
                radius=13 * s, cancel=io.close, list=True)
    at = top - 58 * s
    for index, (word, icon, action) in enumerate(found):
        at -= 40 * s

        def click(context, action=action):
            ui.stop_typing()
            io.close()
            action(context)
        drawn.button("find.{:d}".format(index), left, at, inner, 38 * s, word, click, icon=icon, align='LEFT', kind='SOFT' if index == 0 else 'QUIET')
    if text.strip():
        at -= 40 * s
        drawn.button("find.ask", left, at, inner, 38 * s, "Ask the assistant: “{:s}”".format(text.strip()),
                     lambda c, text=text: (ui.stop_typing(), io.close(), talk.ask(c, text)), icon="spark", align='LEFT')
        at -= 40 * s
        drawn.button("find.all", left, at, inner, 38 * s, "Search every command", lambda c: (ui.stop_typing(), io.close(), shell.later(
            lambda: bpy.ops.wm.search_menu('INVOKE_DEFAULT'))), icon="search", align='LEFT')
