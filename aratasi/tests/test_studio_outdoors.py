# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Land, fog and a sky in the window: what the studio draws itself must not be in their way.
Needs ``run.ps1 ... -Window``.

    aratasi --enable-event-simulate --factory-startup --python-exit-code 1 --python test_studio_outdoors.py -- <output folder>
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
from common import check  # noqa: E402
from studio_driver import click, run, shot  # noqa: E402


def steps():
    from ui_aratasi import lighting, motion
    from ui_aratasi.assistant import tools
    from ui_aratasi.studio import home, work
    yield 1.0
    if home.shown():
        home._empty(bpy.context)
        home.hide()
    yield 0.5
    check("a grid at first", work.view().overlay.show_floor)
    for name, arguments in (
            ("add_object", {"shape": "CUBE", "name": "House", "size": [8, 6, 4], "location": [0, 0, 2]}),
            ("landscape", {"kind": "HILLS", "size": 120}),
            ("grow", {"kind": "PINE", "count": 40}),
            ("add_object", {"shape": "CUBE", "name": "Crate", "size": [1, 1, 1], "location": [30, 25, 20]}),
            ("set_lighting", {"preset": "MORNING", "fog": 0.2})):
        text, _image, failed = tools.run(name, arguments)
        check(name, not failed, text)
    yield 0.6
    house, crate, fog = (bpy.data.objects[name] for name in ("House", "Crate", "Fog"))
    bpy.ops.object.select_all(action='DESELECT')
    crate.select_set(True)
    work.drop(bpy.context)
    bpy.context.view_layer.update()
    ground = motion.ground(crate, 30, 25)
    check("Put on floor puts it on the land", abs(work.world_bounds(crate)[0].z - ground) < 0.01 < abs(ground),
          (work.world_bounds(crate)[0].z, ground))
    crate.select_set(False)
    house.select_set(True)
    work.fit(bpy.context, everything=True)
    yield 1.0
    shot("outdoors_model")
    check("no grid through the land", not work.view().overlay.show_floor)
    check("no fog where there is no light", fog.hide_get())
    check("no ready light is marked under a sky", not lighting.preset_in_use(bpy.context.scene))
    for stage in ('LIGHT', 'RENDER'):
        yield from click("stage." + stage)
        yield 1.5
        shot("outdoors_" + stage.lower())
        check("fog in " + stage, not bpy.data.objects["Fog"].hide_get())
    yield from click("stage.MODEL")
    yield 0.5
    for obj in [o for o in bpy.context.scene.objects if lighting.AROUND in o]:
        bpy.data.objects.remove(obj)
    yield 1.0
    check("the grid is back without land", work.view().overlay.show_floor)


run(steps)
