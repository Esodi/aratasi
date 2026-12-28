# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The studio with textured things: painting by hand over wood that has got old, and steps back.
Needs ``run.ps1 ... -Window``.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np

from common import check
from studio_driver import click, close, drag, has, point, run, shot


def pixels(image):
    found = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(found)
    return found.reshape(-1, 4)


def steps():
    from ui_aratasi import stages
    from ui_aratasi.studio import work
    from ui_aratasi.assistant import aging, labels, tools

    yield from click("home.empty")
    yield 0.4
    for name, arguments in (("add_object", {"shape": "SPHERE", "name": "Ball", "size": [1, 1, 1], "location": [0, 0, 0.5]}), ("set_material", {"names": ["Ball"], "preset": "OAK"}),
                            ("weather", {"names": ["Ball"], "kind": "MOSS", "amount": 15}), ("add_label", {"name": "Ball", "text": "OLD", "width": 0.4})):
        text, _image, failed = tools.run(name, arguments)
        check("{:s} works in the window".format(name), not failed and "DEVIATION" not in text, text)
        bpy.ops.ed.undo_push(message=name)
        yield 0.3
    ball = bpy.data.objects["Ball"]
    bpy.context.view_layer.objects.active = ball
    ball.select_set(True)
    edges = next(i for i in bpy.data.images if aging._MAP in i)
    before = pixels(edges).copy()
    yield 1.0
    check("moss and label are seen while building", work.view().shading.type == 'MATERIAL', work.view().shading.type)
    yield 4.0
    shot("textures_old")
    yield from click("stage.PAINT")
    yield 0.8
    check("neither the edges nor the label are offered to paint on", has("invite.yes"))
    yield from click("invite.yes")
    yield 1.5
    check("painting is ready", bpy.context.mode == 'PAINT_TEXTURE')
    check("and the wood is seen under it", work.view().shading.type == 'MATERIAL', work.view().shading.type)
    image = stages.paint_image(ball)
    yield from click("swatch.2")
    x, y = point(ball)
    yield from drag((x - 60, y - 40), (x + 60, y - 20), 14)
    yield 0.4
    painted = pixels(image)
    check("a stroke by hand lies on the clear layer", 50 < (painted[:, 3] > 0.5).sum() < 0.3 * len(painted), int((painted[:, 3] > 0.5).sum()))
    check("the picture of the edges is as it was", np.array_equal(before, pixels(edges)))
    yield 2.0
    shot("textures_painted")
    yield from click("stage.MODEL")
    yield 0.5
    check("moss and label are still there", "MOSS" in aging.layers_of(ball.active_material) and len(labels.keep(ball)) == 1)
    # Steps back, one after the other, past everything that was laid on.
    for _step in range(9):
        if bpy.ops.ed.undo.poll():
            bpy.ops.ed.undo()
        yield 0.2
    ball = bpy.data.objects.get("Ball")
    left = aging.layers_of(ball.active_material) if ball is not None and ball.active_material else {}
    check("steps back take it off again", not left, left)
    yield 0.5
    check("and the view is the quick one again", work.view().shading.type == 'SOLID', work.view().shading.type)
    for _step in range(9):
        if bpy.ops.ed.redo.poll():
            bpy.ops.ed.redo()
        yield 0.2
    ball = bpy.data.objects["Ball"]
    check("and forward put it on", "MOSS" in aging.layers_of(ball.active_material) and pixels(next(i for i in bpy.data.images if aging._MAP in i))[:, :3].max() > 0.02)
    yield from close()


run(steps)
