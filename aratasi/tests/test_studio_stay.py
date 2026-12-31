# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Studio or classic: the choice at the first start, and that nothing but this choice brings the
classic layout. Needs ``run.ps1 ... -Window``.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import studio_driver
from common import check
from studio_driver import click, event, has, io, run, shot, until, window

BARS = ("header", "tool_header", "toolbar", "ui")


def seen():
    from ui_aratasi.studio import shell
    area = max(window().screen.areas, key=lambda a: a.width * a.height)
    space = area.spaces.active
    return {"studio": shell.is_studio(window().workspace), "full": window().screen.show_fullscreen, "type": area.type,
            "bars": [name for name in BARS if getattr(space, "show_region_" + name, False)],
            "views": len(getattr(space, "region_quadviews", ()))}


WHOLE = {"studio": True, "full": True, "type": 'VIEW_3D', "bars": [], "views": 0}


def whole():
    from ui_aratasi.studio import shell
    return seen() == WHOLE and not shell._place["changing"]


def command(name, **options):
    from ui_aratasi.studio import shell
    with bpy.context.temp_override(**shell.override(window())):
        module, function = name.split(".")
        getattr(getattr(bpy.ops, module), function)(**options)


def another_workspace():
    from ui_aratasi.studio import shell
    window().workspace = next(w for w in bpy.data.workspaces if not shell.is_studio(w))


def another_editor():
    window().screen.areas[0].type = 'NODE_EDITOR'


def steps():
    from ui_aratasi import state
    from ui_aratasi.studio import canvas, home, shell

    # The first start.
    state.data["interface_chosen"] = False
    io().close()
    home.show()
    yield 0.5
    shot("stay_choice")
    check("the first start asks for the layout", has("choice.SIMPLE") and has("choice.FULL"))
    middle = io().zone("home.empty")
    x, y, w, h = middle.box
    top = io().zone_at(x + 4, y + h - 4)
    check("nothing behind the question can be pressed", top is not None and top.id.startswith("choice"), top and top.id)
    yield from click("choice.FULL")
    yield from until(lambda: not shell._place["changing"] and not seen()["studio"], 4)
    yield 1.0
    check("classic is classic, and stays", not seen()["studio"] and not seen()["full"] and state.data["interface"] == 'FULL', seen())
    shot("stay_classic")
    from ui_aratasi.studio import look, skin
    theme = bpy.context.preferences.themes[0]
    for wanted in ("NIGHT", "DAY"):
        state.data["studio_look"] = wanted
        skin.apply()

        def light(color):
            r, g, b = (look._linear(c) for c in color[:3])
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        for name in ("active_object", "selected_object"):
            for behind in (theme.outliner.space.back, theme.outliner.selected_highlight, theme.outliner.active):
                low, high = sorted((light(getattr(theme.outliner, name)), light(behind)))
                check("the name of what is chosen can be read, {:s}".format(wanted.lower()), (high + 0.05) / (low + 0.05) >= 4.5,
                      (name, tuple(getattr(theme.outliner, name)), tuple(behind)))
    bpy.ops.aratasi.interface_set(mode='SIMPLE')
    yield from until(whole, 4)
    yield 0.4
    check("it can be changed later", whole() and state.data["interface"] == 'SIMPLE', seen())
    check("and is asked only once", state.data["interface_chosen"] and not has("choice.SIMPLE") and has("home.empty"))
    state.data["interface_chosen"] = False
    home.show()
    yield 0.4
    yield from click("choice.SIMPLE.use")
    yield 0.4
    check("the studio is there at once", whole() and has("home.empty") and not has("choice.SIMPLE") and state.data["interface_chosen"])
    yield from click("home.empty")
    yield 0.4
    state.data["guide"] = True
    canvas.redraw()
    yield 0.3

    # While the small pictures of the list are made, nothing else may be missing from the screen.
    import numpy
    for number in range(9):
        bpy.ops.mesh.primitive_uv_sphere_add(location=(number * 2, 0, 1))
    state.data["project_panel"] = True
    lost = []
    for turn in range(9):
        canvas.redraw()
        yield 0.02
        shot("list_{:d}".format(turn))
        picture = bpy.data.images.load(os.path.join(studio_driver.OUT, "list_{:d}.png".format(turn)))
        pixels = numpy.empty(len(picture.pixels), numpy.float32)
        picture.pixels.foreach_get(pixels)
        wide, high = picture.size
        bpy.data.images.remove(picture)
        x, y, w, h = next(zone.box for zone in io().zones if zone.id == "header")
        lost.append(pixels.reshape(high, wide, 4)[int(y + h / 2), int(x + 6), :3].min() < 0.9)
    from ui_aratasi.studio import thumbs
    yield from until(lambda: len(thumbs._objects) >= 9 and not thumbs._asked, 4)
    check("the studio is there while small pictures are made", not any(lost), lost)
    check("and they are made", sum(found is not None for found in thumbs._objects.values()) >= 9 and not thumbs._asked, len(thumbs._objects))
    state.data["project_panel"] = False
    for obj in [o for o in bpy.context.scene.objects if o.name.startswith("Sphere")]:
        bpy.data.objects.remove(obj)

    import glob
    import re
    names = []
    for path in glob.glob(os.path.join(os.path.dirname(os.path.dirname(shell.__file__)), "**", "*.py"), recursive=True):
        with open(path, encoding="utf-8") as handle:
            names += re.findall(r'^    bl_idname = "([\w.]+)"', handle.read(), re.M)
    twice = sorted({name for name in names if names.count(name) > 1})
    check("no two commands have the same name", len(names) > 50 and not twice, twice)

    # Corners and keys.
    spot = window().width - 6, window().height - 6
    center = window().width // 2, window().height // 2

    def corner():
        for away in (60, 30, 12, 0):
            event('MOUSEMOVE', 'NOTHING', spot[0] - away, spot[1] - away)
            yield 0.05
        event('LEFTMOUSE', 'PRESS', *spot)
        yield 0.05
        event('LEFTMOUSE', 'RELEASE', *spot)

    def press(kind, options):
        event('MOUSEMOVE', 'NOTHING', *center)
        yield 0.04
        event(kind, 'PRESS', *center, **options)
        yield 0.02
        event(kind, 'RELEASE', *center)
    ways = [("the corner of the window", corner())] + [(" ".join([*sorted(options), kind]), press(kind, options)) for kind, options in (
        ('SPACE', {"ctrl": True}), ('SPACE', {"ctrl": True, "alt": True}), ('PAGE_DOWN', {"ctrl": True}), ('PAGE_UP', {"ctrl": True}),
        ('Q', {"ctrl": True, "alt": True}), ('N', {}), ('T', {}), ('F11', {}), *(("F{:d}".format(i), {"shift": True}) for i in range(1, 13)))]
    windows = len(bpy.context.window_manager.windows)
    for name, way in ways:
        yield from way
        left = []
        for _ in range(5):
            yield 0.04
            if not whole():
                left.append(seen())
        check("{:s} changes nothing".format(name), not left, left[:1])
        if left:
            yield from until(whole, 4)
    from ui_aratasi.studio import finish, parts
    does, asked = (parts.take_picture, finish.take_film), []
    parts.take_picture, finish.take_film = (lambda _c: asked.append("picture")), (lambda _c: asked.append("film"))
    yield from press('F12', {})
    yield 0.1
    yield from press('F12', {"ctrl": True})
    yield 0.2
    parts.take_picture, finish.take_film = does
    check("F12 takes the studio's picture, not the program's", asked == ["picture", "film"] and whole(), asked)
    guide_box, tools_box = io().zone("guide"), io().zone("tools")
    check("the guide leaves the tools button free", guide_box is None or guide_box.box[0] >= tools_box.box[0] + tools_box.box[2] or
          guide_box.box[1] + guide_box.box[3] <= tools_box.box[1], guide_box and (guide_box.box, tools_box.box))
    check("no other window has opened", len(bpy.context.window_manager.windows) == windows)

    # Whatever else leads away: a menu, a command, a script of the assistant.
    for name, act in (("the bars", lambda: command("screen.screen_full_area", use_hide_panels=True)),
                      ("four views", lambda: command("screen.region_quadview")),
                      ("another workspace", another_workspace), ("another editor", another_editor)):
        went = []

        def look():  # In every round of the program: some of it shows only a moment later, and may be put right at once.
            if not whole():
                went.append(1)
            return None if went else 0.0

        bpy.app.timers.register(look, first_interval=0.0)
        act()
        look()
        yield 0.1
        yield from until(lambda: went and whole(), 3)
        check("{:s}: the studio comes back by itself".format(name), went and whole(), (went, seen()))
        if bpy.app.timers.is_registered(look):
            bpy.app.timers.unregister(look)
    shell._place["changing"] = True
    shell._place["since"] = __import__("time").monotonic() - 10
    another_workspace()
    yield from until(whole, 3)
    check("also after something went wrong on the way", whole(), seen())
    shot("stay_whole")

    # Where another editor is wanted, it stays.
    shell.open_editor('ShaderNodeTree')
    yield 1.2
    check("the workshop stays", seen()["type"] == 'NODE_EDITOR' and shell.place() == 'WORKSHOP', seen())
    shell.back()
    yield from until(whole, 3)
    shell.open_settings()
    yield 1.2
    check("the settings stay", not seen()["full"] and shell.place() == 'SETTINGS', seen())
    shell.back()
    yield from until(whole, 3)
    check("and lead back", whole(), seen())


run(steps)
