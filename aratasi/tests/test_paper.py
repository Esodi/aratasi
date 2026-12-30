# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The photographer's paper under a thing that stands alone. No window needed."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check
from ui_aratasi import desk, lighting
from ui_aratasi.assistant import paper, tools
from ui_aratasi.studio import finish


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk.now().clear()
    desk.now().plan = None


def run(tool, **given):
    text, _image, failed = tools.run(tool, given)
    return text, failed


def sheet():
    return paper.of(bpy.context.scene)


def ball(size=0.4, z=None):
    return run("add_object", shape="SPHERE", name="Ball", size=[size] * 3, location=[1, 2, size / 2 if z is None else z])


def comes():
    empty()
    ball()
    for preset in ('SOFT', 'WINDOW', 'EVENING', 'PORTRAIT', 'DRAMATIC', 'STAGE', 'BRIGHT'):
        text, failed = run("set_lighting", preset=preset)
        check("{:s} lays paper under one thing".format(preset), not failed and "photographer's paper" in text and sheet() is not None, text[:300])
        check("one sheet, not two", len([o for o in bpy.data.objects if o.name.startswith("Studio paper")]) == 1, [o.name for o in bpy.data.objects])
    paper_ = sheet()
    bpy.context.view_layer.update()
    check("it lies under the thing", abs(paper_.location.z) < 1e-3 and tuple(round(v, 4) for v in paper_.location[:2]) == (1, 2), paper_.location[:])
    center, radius = lighting.scene_bounds(bpy.context.scene, bpy.context.view_layer)
    check("and is not what the scene is about", radius < 0.4 and abs(center.x - 1) < 1e-3, (center[:], radius))
    text, _failed = run("check_scene")
    check("nor something to find faults with", "Studio paper" not in text, text[:400])
    background = next(n for n in bpy.context.scene.world.node_tree.nodes if n.type == 'BACKGROUND')
    check("the background is seen, and does not light", background.inputs["Color"].is_linked and background.inputs["Color"].links[0].from_node.name.startswith(lighting.BACKDROP))


def looks():
    """Nothing of the edge may be seen: the paper at its end is as bright as what is behind it."""
    empty()
    ball(1.0)
    run("set_camera", location=[1, -5, 1.2], look_at=[1, 2, 0.6], lens=40)
    run("set_lighting", preset='SOFT')
    path = os.path.join(common.out_folder(), "paper.png")
    scene = bpy.context.scene
    scene.render.engine, scene.cycles.samples, scene.cycles.device = 'CYCLES', 24, 'CPU'
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage, scene.render.filepath = 160, 120, 100, path
    bpy.ops.render.render(write_still=True)
    import numpy as np
    image = bpy.data.images.load(path)
    values = np.array(image.pixels[:]).reshape(120, 160, 4)[:, 4:20, :3].mean(axis=(1, 2))  # Beside the ball, from below upwards.
    steps = np.abs(np.diff(np.convolve(values, np.ones(5) / 5, "valid")))
    check("no edge at the horizon", steps.max() < 0.03, float(steps.max()))
    check("and nothing is black or white", 0.15 < values.min() and values.max() < 0.95, (float(values.min()), float(values.max())))


def like_a_studio():
    """The strongest lamp throws the shadow, weaker ones stay off the paper, and it reaches as far as the thing goes."""
    empty()
    ball(1.0)
    thing = bpy.data.objects["Ball"]
    run("set_lighting", preset='SOFT')
    lamps = {o.name: o.light_linking.receiver_collection for o in bpy.data.objects if o.type == 'LIGHT'}
    check("the main lamp shines on the paper", lamps.get("Key light", 1) is None, lamps)
    group = lamps.get("Rim light")
    check("a lamp from behind does not", group is not None and group.collection_objects[0].light_linking.link_state == 'EXCLUDE' and sheet().name in group.objects, lamps)
    near = sheet().dimensions.x
    thing.keyframe_insert("location", frame=1)
    thing.location.y -= 3
    thing.keyframe_insert("location", frame=60)
    bpy.context.scene.frame_end = 60
    bpy.context.scene.frame_set(1)
    run("set_lighting", preset='SOFT')
    check("it reaches as far as the thing goes", sheet() is not None and abs(sheet().dimensions.x - near - 3) < 0.1 and abs(sheet().location.y - (thing.location.y - 1.5)) < 0.05,
          (near, sheet() and sheet().dimensions[:], sheet() and sheet().location[:]))
    run("set_lighting", preset='SOFT', backdrop="NONE")
    check("nothing of it is left behind", not [c for c in bpy.data.collections if c.name.startswith("Not on the paper")]
          and not any(o.light_linking.receiver_collection for o in bpy.data.objects if o.type == 'LIGHT'))


def stays_away():
    empty()
    ball()
    text, _failed = run("set_lighting", preset='SOFT', backdrop="NONE")
    check("NONE leaves it out", sheet() is None and "paper" not in text, text[:200])
    text, _failed = run("set_lighting", preset='SOFT', backdrop="#336699")
    color = next(n for n in sheet().data.materials[0].node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs["Base Color"].default_value
    check("another colour", color[2] > color[1] > color[0], color[:])
    run("set_lighting", preset='DAY')
    check("none under a sky", sheet() is None and not any(m.name.startswith("Studio paper") for m in bpy.data.meshes))
    empty()
    ball(9.0)
    run("set_lighting", preset='SOFT')
    check("none for what is as large as a house", sheet() is None)
    empty()
    run("add_object", shape="PLANE", name="Floor", size=[4, 4, 0], location=[1, 2, 0])
    ball()
    run("set_lighting", preset='SOFT')
    check("none where there is a floor", sheet() is None)
    empty()
    run("furnish", kind="ROOM")
    run("furnish", kind="CHAIR")
    run("set_lighting", preset='SOFT')
    check("none in a room", sheet() is None)


def goes():
    empty()
    ball()
    run("set_lighting", preset='SOFT')
    run("update_object", name="Ball", move_by=[2, 0, 1])
    bpy.context.view_layer.update()
    check("it comes along with the thing", sheet() is not None and abs(sheet().location.x - 3) < 1e-3 and abs(sheet().location.z - 1) < 1e-3, sheet() and sheet().location[:])
    run("add_object", shape="CUBE", name="Slab", size=[3, 3, 0.02], location=[3, 2, 0.99])
    check("and goes when there is a floor", sheet() is None)
    background = next(n for n in bpy.context.scene.world.node_tree.nodes if n.type == 'BACKGROUND')
    check("with its background", not background.inputs["Color"].is_linked)
    empty()
    ball()
    run("set_lighting", preset='PORTRAIT')
    run("landscape", kind="PLAIN", size=60)
    check("and when there is land", sheet() is None)
    empty()
    ball()
    run("set_lighting", preset='SOFT')
    finish.toggle_backdrop(bpy.context)
    check("the button Backdrop takes it away as well", sheet() is None and finish.backdrop_of(bpy.context.scene) is None)


for section in (comes, looks, like_a_studio, stays_away, goes):
    common.section(section)
common.finish()
