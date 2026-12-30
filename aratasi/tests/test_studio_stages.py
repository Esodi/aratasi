"""
The studio, second part: every stage from clay to a finished picture.
Needs ``run.ps1 ... -Window``.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from common import check
from studio_driver import center, click, close, drag, has, io, point, region, run, shot, until


def steps():
    from ui_aratasi import motion
    from ui_aratasi.assistant import library
    from ui_aratasi.studio import canvas, finish, work

    yield from click("home.empty")
    yield 0.4
    yield from click("stage.SCULPT")
    yield 0.6
    check("an empty scene offers a ball of clay", has("invite.yes"))
    yield from click("invite.yes")
    yield 1.0
    clay = bpy.context.object
    check("the ball is ready to sculpt", bpy.context.mode == 'SCULPT' and len(clay.data.vertices) > 2000)
    yield from click("bench.clay")
    yield 0.4
    check("a brush can be picked", bpy.context.tool_settings.sculpt.brush.name == "Clay Strips")
    before = sum(v.co.length for v in clay.data.vertices)
    x, y = point(clay)
    yield from drag((x - 60, y + 20), (x + 60, y + 40), 12)
    after = sum(v.co.length for v in clay.data.vertices)
    check("a stroke changes the clay", abs(after - before) > 1e-3, (before, after))
    turned = work.view().region_3d.view_rotation.copy()
    air = region().x + region().width * 0.3, region().y + region().height * 0.86
    yield from drag(air, (air[0] + 80, air[1]))
    check("a drag beside the clay looks around", (work.view().region_3d.view_rotation - turned).magnitude > 0.01)
    size = center("brush.size")
    yield from drag(size, (size[0] + 40, size[1]))
    shot("stage_sculpt")
    check("no strip of brushes from the program", [r.type for r in bpy.context.window_manager.windows[0].screen.areas[0].regions
                                                    if r.height > 1 and r.width > 1] == ['WINDOW'])

    yield from click("stage.PAINT")
    yield 0.8
    check("something to paint on is offered", has("invite.yes"))
    yield from click("invite.yes")
    yield 1.5
    check("painting is ready", bpy.context.mode == 'PAINT_TEXTURE')
    yield from click("swatch.2")
    x, y = point(bpy.context.object)
    yield from drag((x - 50, y), (x + 50, y + 20), 10)
    yield 0.3
    shot("stage_paint")
    yield from click("swatch.any")
    yield 0.3
    square = center("color.square")
    yield from drag(square, (square[0] + 30, square[1] - 30))
    shot("stage_color")
    yield from close()

    yield from click("stage.LIGHT")
    yield 0.8
    yield from click("bench.studio")
    yield 0.8
    check("a mood places lamps", sum(o.type == 'LIGHT' for o in bpy.context.scene.objects) >= 2)
    bright = center("light.bright")
    yield from drag(bright, (bright[0] + 40, bright[1]))
    check("brightness follows its slider", abs(bpy.context.scene.aratasi.brightness - 100) > 1)
    yield from click("bench.lamp.POINT")
    yield 0.5
    bulb = bpy.context.object
    check("a bulb was added", bulb.type == 'LIGHT' and bulb.data.type == 'POINT')
    check("with a card of its own", has("card.power"))
    place = bulb.matrix_world.translation.copy()
    lamp = center("lamp." + bulb.name)
    x, y, w, h = io().zone("card").box
    signs = [z for z in io().zones if z.id.startswith("lamp.")]
    check("the card covers no lamp, also not one that waits at the edge", len(signs) >= 3 and not [
        z.id for z in signs if x < z.box[0] + z.box[2] / 2 < x + w and y < z.box[1] + z.box[3] / 2 < y + h], (x, y, w, h))
    yield from drag(lamp, (lamp[0] - 80, lamp[1] - 30))
    check("a lamp can be dragged", (bulb.matrix_world.translation - place).length > 0.05)
    shot("stage_light")

    yield from click("stage.ANIMATE")
    yield 0.6
    scene = bpy.context.scene
    from ui_aratasi import stages
    stages.make_active(bpy.context, clay)
    yield 0.2
    yield from click("bench.pose")
    yield from click("bench.step")
    clay.location.x += 0.8
    yield 0.1
    yield from click("bench.pose")
    yield from click("bench.step")
    clay.location.x += 0.8
    yield 0.1
    yield from click("bench.pose")
    yield 0.4
    frames = motion.pose_frames(clay)
    check("three poses are on the film", len(frames) == 3, frames)
    shot("stage_animate")
    last = center("pose.{:d}".format(frames[-1]))
    yield from drag(last, (last[0] + 100, last[1]))
    yield 0.2
    moved = motion.pose_frames(clay)
    check("a pose can be dragged to another moment", len(moved) == 3 and moved[-1] > frames[-1], moved)
    yield from click("bench.bouncy")
    yield from click("bench.play")
    yield 0.5
    check("it plays", bpy.context.screen.is_animation_playing)
    yield from click("bench.play")
    scene.frame_set(1)

    from ui_aratasi.assistant import tools
    for framing in ("WHOLE", "WIDE"):
        tools.run("film", {"subject": clay.name, "framing": framing, "seconds": 2})
    yield 0.4
    check("the film strip shows its shots", has("shot.1") and has("shot.2") and not has("shot.3"))
    check("and the poses are still there", has("pose.{:d}".format(motion.pose_frames(clay)[0])))
    # What physics works out has a pose for every moment. They are one bar.
    for frame in (1, *range(20, 90), scene.frame_end):
        bulb.keyframe_insert("location", frame=frame)
    stages.make_active(bpy.context, bulb)
    yield 0.4
    poses = motion.pose_frames(bulb)
    seen = [frame for frame in poses if has("pose.{:d}".format(frame))]
    check("poses for every moment are one bar", len(poses) > 60 and seen == [1, scene.frame_end], (len(poses), seen))
    shot("stage_run")
    stages.make_active(bpy.context, clay)
    yield 0.3
    yield from click("shot.2")
    check("a click goes to where a shot begins", scene.frame_current == 49 and scene.camera.name == "Shot 2", (scene.frame_current, scene.camera))
    shot("stage_shots")
    tools.run("film", {"remove": True})
    yield 0.3
    check("without shots the strip is as before", not has("shot.1"))
    scene.frame_set(1)

    yield from click("stage.RENDER")
    yield 1.0
    frame = work.camera_frame()
    from ui_aratasi.studio import parts
    left, bottom, width, height = parts.free_area(region().width, region().height)
    check("the whole picture is in the free part of the view",
          frame is not None and frame[0] >= left - 2 and frame[1] >= bottom - 2 and
          frame[0] + frame[2] <= left + width + 2 and frame[1] + frame[3] <= bottom + height + 2, (frame, (left, bottom, width, height)))
    yield from click("shape.SQUARE")
    yield 0.4
    check("the picture can be square", scene.render.resolution_x == scene.render.resolution_y)
    camera = scene.camera.matrix_world.copy()
    middle = region().x + frame[0] + frame[2] / 2, region().y + frame[1] + frame[3] / 2
    yield from drag(middle, (middle[0] + 60, middle[1]))
    check("dragging the picture moves the camera", (scene.camera.matrix_world.translation - camera.translation).length > 0.01)
    shot("stage_finish")
    yield from click("quality.DRAFT")
    yield from click("bench.take")
    yield 0.5
    shot("stage_taking")
    yield from until(lambda: not finish.busy(), 60)
    yield 0.6
    check("the picture is done", finish._job["result"] is not None and os.path.isfile(finish._job["path"]), finish._job["ended"])
    shot("stage_print")
    finish._job["credits"] = [library.CREDITS['amazon']]
    copied, copy = [], finish._copy_credits  # The clipboard belongs to the person at this computer, so it is left alone.
    finish._copy_credits = lambda context: copied.extend(finish._job["credits"])
    canvas.redraw()
    yield 0.4
    shot("stage_print_credits")
    yield from click("picture.credits")
    check("what has to be named can be copied", copied == [library.CREDITS['amazon']], copied)
    finish._copy_credits, finish._job["credits"] = copy, []
    yield from click("picture.close")
    check("and can be put away", not has("picture.close"))
    check("the program's own picture window setting is as before",
          bpy.context.preferences.view.render_display_type != 'NONE')


run(steps)
