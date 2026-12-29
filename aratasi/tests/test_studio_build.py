"""
The studio, first part: home, building, the card beside a thing, its handles, and finding things.
Needs ``run.ps1 ... -Window``.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from common import check
from studio_driver import (
    center, click, click_at, close, drag, event, has, io, key, point, region, run, shot, until, window, write)


def active():
    return bpy.context.view_layer.objects.active


def steps():
    from ui_aratasi import state
    from ui_aratasi.studio import home, work

    screen = window().screen
    check("the studio fills the window", screen.show_fullscreen and len(screen.areas) == 1)
    check("no region of the program's own is left", [r.type for r in screen.areas[0].regions if r.width > 1] == ['WINDOW'],
          [(r.type, r.width) for r in screen.areas[0].regions])
    check("home greets a new project", home.shown())
    check("the assistant is open at the start", has("talk.prompt"))
    shot("studio_home")

    yield from click("home.empty")
    yield 0.6
    check("home is gone", not home.shown() and has("bench.box"))
    check("the scene is empty", not [o for o in bpy.data.objects if o.type == 'MESH'], list(bpy.data.objects))
    from ui_aratasi.studio import shell
    overlay = shell.view_area(window()).spaces.active.overlay
    check("the floor is a grid with its two axes",
          overlay.show_floor and overlay.show_axis_x and overlay.show_axis_y and overlay.show_ortho_grid)

    yield from click("bench.box")
    yield 0.5
    box = active()
    check("a box stands on the floor", box is not None and box.name == "Box" and abs(work.world_bounds(box)[0].z) < 1e-5)
    check("its card is beside it", has("card.size0") and has("handle.turn"))
    shot("studio_box")

    # Typing a size.
    yield from click("card.size0")
    check("a click on a number types", io().focus == "card.size0")
    yield from write("50 cm")
    yield from key('RET')
    check("50 cm was understood", abs(box.dimensions.x - 0.5) < 1e-4, box.dimensions)
    yield from click("card.size2")
    yield from write("2")
    yield from key('RET')
    check("a bare number means the unit that shows", abs(box.dimensions.z - 2.0) < 1e-4, box.dimensions)
    check("it still stands on the floor", abs(work.world_bounds(box)[0].z) < 1e-4)

    # Dragging a number, and taking that back.
    start = center("card.size1")
    before = box.dimensions.y
    yield from drag(start, (start[0] + 60, start[1]))
    after = active().dimensions.y
    check("dragging a number changes it", after > before * 1.1, (before, after))
    from ui_aratasi.assistant import agent
    known = agent._person_history()
    start = center("card.size1")
    yield from drag(start, (start[0] + 20, start[1]))
    check("the assistant can tell that the person did something", agent._person_history() != known)
    yield from click("undo")
    yield 0.4
    yield from click("undo")
    yield 0.4
    check("undo takes one drag back", abs(active().dimensions.y - before) < 1e-4, active().dimensions.y)

    # Handles.
    yield from click("view.fit")
    yield 0.5
    turn = center("handle.turn")
    yield from drag(turn, (turn[0] + 90, turn[1] + 6))
    box = active()
    check("the ring turns it", abs(box.matrix_world.to_euler().z) > 0.05, box.matrix_world.to_euler())
    check("a turn keeps its size", abs(box.dimensions.z - 2.0) < 1e-3, box.dimensions)
    lift = center("handle.lift")
    yield from drag(lift, (lift[0], lift[1] + 60))
    check("the arrow lifts it", work.world_bounds(active())[0].z > 0.05)
    yield from click("card.drop")
    check("and it can be put down again", abs(work.world_bounds(active())[0].z) < 1e-4)
    size = center("handle.size")
    before = active().dimensions.z
    yield from drag(size, (size[0] + 40, size[1] + 40))
    check("the corner resizes it", active().dimensions.z > before * 1.05)
    stretch = center("handle.stretch2")
    before = active().dimensions.copy()
    yield from drag(stretch, (stretch[0], stretch[1] - 50))
    after = active().dimensions
    check("a dot stretches one side only", after.z < before.z * 0.97 and abs(after.x - before.x) < 1e-3, (before, after))

    # The thing itself, moved over the floor.
    yield from click("bench.ball")
    yield 0.6
    ball = active()
    before = ball.matrix_world.translation.copy()
    at = point(ball)
    yield from drag(at, (at[0] - 120, at[1] - 60), 8)
    yield 0.2
    moved = active().matrix_world.translation - before
    check("dragging a thing moves it", moved.xy.length > 0.05, moved)
    check("and keeps it on the floor", abs(moved.z) < 1e-5, moved)

    # Empty air.
    view = work.view().region_3d
    before = view.view_rotation.copy()
    free = region().x + region().width * 0.3, region().y + region().height * 0.86
    yield from drag(free, (free[0] + 80, free[1] + 10))
    check("dragging beside things looks around", (view.view_rotation - before).magnitude > 0.01)
    yield from click_at(*free)
    check("a click beside things chooses nothing", work.selected(bpy.context) is None)
    yield from until(lambda: not has("card.size0"), 2)
    check("and the card is gone", not has("card.size0"))
    yield from click_at(*point(active()))
    check("a click on a thing chooses it", work.selected(bpy.context) is not None)

    # Materials.
    yield from click("card.material")
    yield 0.4
    shot("studio_materials")
    yield from click("material.OAK")
    check("oak was put on", active().active_material is not None and "ak" in active().active_material.name)

    # The longer card.
    yield from click("card.more")
    yield 0.4
    shot("studio_more")
    yield from click("card.soft")
    check("softer adds a smoothing step", any(m.type == 'SUBSURF' for m in active().modifiers))
    yield from click("card.more")

    # Copy, delete by key, objects.
    count = len(bpy.data.objects)
    yield from click("card.copy")
    check("copy makes one more", len(bpy.data.objects) == count + 1)
    yield from key('DEL')
    check("Delete removes it without asking", len(bpy.context.scene.objects) == count, len(bpy.context.scene.objects))
    yield from click("objects")
    yield 0.6
    shot("studio_objects")
    check("the project list is open beside the scene", has("project") and not has("objects"))
    x, y = center("thing.Box")
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.3
    yield from click("hide.Box")
    check("the eye in the list hides a thing", bpy.data.objects["Box"].hide_get())
    yield from click("hide.Box")
    check("and shows it", not bpy.data.objects["Box"].hide_get())
    yield from click("thing.Box")
    check("a name in the list chooses its thing", active().name == "Box" and active().select_get())
    yield from click("project.close")
    check("and the list can be closed", not has("project") and has("objects"))

    # Find.
    yield from key('SPACE')
    yield 0.2
    check("Space opens the search", io().open == "find" and io().focus == "find")
    yield from write("ring")
    yield 0.2
    shot("studio_find")
    yield from key('RET')
    yield 0.4
    check("typing ring and Enter adds a ring", active().name == "Ring", active().name)
    yield from key('SPACE')
    yield 0.2
    yield from write("add")
    yield 0.2
    yield from click("find.1")
    yield 0.4
    check("a click takes the line that was clicked, not the first", active().name.startswith("Ball"), active().name)
    yield from key('DEL')
    yield 0.3
    yield from key('SPACE')
    yield 0.2
    yield from write("armature")
    yield 0.2
    yield from click_at(region().x + 30, region().y + region().height * 0.6)
    yield 0.3
    check("a click beside the search puts it away and asks nobody",
          io().open is None and io().focus is None and io().text == "", (io().open, io().focus, io().text))
    ring = bpy.data.objects["Ring"]
    ring.select_set(True)
    bpy.context.view_layer.objects.active = ring
    yield 0.3

    # All tools: what is not on the bench is in its menus, and works from there.
    count = len(bpy.data.objects)
    yield from click("tools")
    yield 0.6
    yield from key('A')  # Add, which can be searched at once.
    yield 0.6
    yield from write("speaker")
    yield 0.4
    yield from key('RET')
    yield 0.6
    check("a command from All tools runs", len(bpy.data.objects) == count + 1 and active().type == 'SPEAKER', active().name)
    bpy.data.objects.remove(active())
    ring.select_set(True)
    bpy.context.view_layer.objects.active = ring
    yield 0.3

    # Reshape.
    yield from click("bench.points")
    yield 0.6
    check("reshape opens the shape", bpy.context.mode == 'EDIT_MESH' and has("bench.done"))
    yield from click("pick.FACE")
    check("sides can be chosen", bpy.context.tool_settings.mesh_select_mode[2])
    yield from click("pick.all")
    yield 0.2
    check("arrows appear at the choice", has("handle.point2"))
    before = sum((active().matrix_world @ v.co).z for v in active().data.vertices)
    up = center("handle.point2")
    yield from drag(up, (up[0], up[1] + 60), 8)
    shot("studio_reshape")
    yield from click("bench.done")
    yield 0.3
    after = sum((active().matrix_world @ v.co).z for v in active().data.vertices)
    check("an arrow moves the points up", after > before, (before, after))
    check("done goes back to things", bpy.context.mode == 'OBJECT')

    # The colour sheet and night.
    yield from click("card.material")
    yield 0.3
    yield from click("material.PLASTIC") if has("material.PLASTIC") else click("material.OAK")
    yield from click("view.open")
    yield 0.2
    yield from click("view.night")
    yield 0.6
    yield from close()
    check("night is kept", state.data["studio_look"] == 'NIGHT')
    shot("studio_night")

    # The assistant's column.
    yield from click("talk.close")
    yield 0.3
    check("the assistant can be closed", not has("talk.prompt") and has("assistant.open"))
    shot("studio_wide")
    yield from click("assistant.open")
    yield 0.3
    check("and opened again", has("talk.prompt"))

    # The click that ends typing also reaches what it is on.
    from ui_aratasi import assistant
    from ui_aratasi.studio import canvas
    manager, before = bpy.context.window_manager, len(bpy.data.objects)
    yield from click("talk.prompt")
    yield from write("a red ball")
    yield from click("bench.box")
    yield 0.3
    check("one click on a shape is enough after typing", len(bpy.data.objects) == before + 1, len(bpy.data.objects) - before)
    check("and what was typed stays", manager.aratasi_prompt == "a red ball" and io().focus is None, manager.aratasi_prompt)
    sent, send, problem = [], assistant.send, assistant.problem_before_sending
    assistant.send = lambda text: sent.append(text) or ""
    assistant.problem_before_sending = lambda *_: ""
    try:
        manager.aratasi_prompt = ""
        canvas.redraw()
        yield 0.3  # The box moves when there is nothing in the way any more.
        yield from click("talk.prompt")
        yield from write("a blue ball")
        yield from click("talk.send")
        yield 0.3
        check("one click on Send is enough after typing", sent == ["a blue ball"], sent)
        check("and the box is empty again", manager.aratasi_prompt == "" and io().focus is None, manager.aratasi_prompt)
        yield from click("talk.prompt")
        yield from write("two")
        check("it can be typed in again", io().focus == "talk.prompt" and io().text == "two", io().text)
        yield from key('ESC')
    finally:
        assistant.send, assistant.problem_before_sending = send, problem

    # Something lifted as high as the eye: the plane it would slide on is seen from the edge.
    import math
    from mathutils import Euler, Vector
    ball = next(o for o in bpy.context.scene.objects if o.name.startswith("Ball"))
    from ui_aratasi import stages
    stages.make_active(bpy.context, ball)
    view = work.view().region_3d
    kept = view.view_location.copy(), view.view_distance, view.view_rotation.copy(), ball.location.copy()
    view.view_location, view.view_distance = Vector((0, 0, 1)), 8 * max(ball.dimensions)
    view.view_rotation = Euler((math.radians(82), 0, 0)).to_quaternion()
    yield 0.3
    eye = view.view_matrix.inverted().translation
    ball.location = eye + Vector((0, view.view_distance, -0.04 * view.view_distance))  # A little below it.
    yield 0.4
    before = ball.matrix_world.translation.copy()
    at = point(ball)
    yield from drag(at, (at[0] + 120, at[1] + 40), 8)  # No hand is quite level.
    yield 0.2
    moved = ball.matrix_world.translation - before
    now = point(ball)
    check("something as high as the eye follows the pointer and does not fly off",
          0.1 < moved.length < view.view_distance * 0.5 and abs(now[0] - at[0] - 120) < 20 and abs(now[1] - at[1] - 40) < 20, (moved, at, now))  # The first step only begins the drag.
    # Its dots, whatever its size: not on the side that is seen from straight ahead, where a small step would be a long way.
    usual, size = ball.scale.copy(), max(ball.dimensions)
    for factor in (0.05, 300):
        ball.scale = usual * factor
        view.view_location, view.view_distance = Vector(), 8 * factor * size
        yield 0.2
        ball.location = view.view_matrix.inverted().translation + Vector((0, view.view_distance, -0.1 * view.view_distance))
        yield 0.4
        check("the dots of something {:g} times as large".format(factor), has("handle.stretch0") and has("handle.stretch2") and
              has("handle.lift") and not has("handle.stretch1"), [z.id for z in io().zones if z.id.startswith("handle")])
    ball.scale = usual
    view.view_location, view.view_distance, view.view_rotation, ball.location = kept
    yield 0.3

    # New things stand where they can be seen, and hide nothing.
    for obj in list(bpy.context.scene.objects):
        bpy.data.objects.remove(obj)
    yield 0.3
    from bpy_extras import view3d_utils
    from ui_aratasi import materials
    made = []
    for control in ("box", "ball", "ring", "can", "cone"):
        yield from click("bench." + control)
        yield 0.9  # The view may move a little.
        made.append(active())
    eye = work.view().region_3d.view_matrix.inverted().translation
    graph, hidden = bpy.context.evaluated_depsgraph_get(), []
    for obj in made:
        points = [obj.matrix_world @ v.co for v in obj.data.vertices]
        behind = [what.name for _hit, _at, _normal, _index, what, _matrix in (
            bpy.context.scene.ray_cast(graph, eye, p - eye, distance=(p - eye).length) for p in points)
            if what is not None and what.name != obj.name]
        if len(behind) > 0.15 * len(points):
            hidden.append((obj.name, round(len(behind) / len(points), 2), sorted(set(behind))))
    check("five new things stand in sight of each other", len(set(made)) == 5 and not hidden, hidden)
    x, y, w, h = io().zone("card").box
    ends = [view3d_utils.location_3d_to_region_2d(region(), work.view().region_3d, made[-1].matrix_world @ v.co)
            for v in made[-1].data.vertices]
    check("the card does not lie on its own thing", not [p for p in ends if x < p.x < x + w and y < p.y < y + h], (x, y, w, h))
    gold = materials.preset('GOLD')
    check("gold is not black while building, and all metal in the picture",
          gold.metallic < 0.41 and materials.metal(gold) == 1.0, (gold.metallic, materials.metal(gold)))
    materials.assign(made[1], gold)
    yield 0.4
    shot("studio_in_sight")


run(steps)
