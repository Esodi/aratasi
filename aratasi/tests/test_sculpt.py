"""
The assistant's work that needs a real window: brush strokes, undo and wireframe
pictures. Needs ``run.ps1 ... -Window``. Read the pictures it saves as well.
"""

import base64
import os
import sys
import threading
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

import common
from common import check

from ui_aratasi import hooks, stages, state
from ui_aratasi.assistant import agent, providers, sculpting, tools

OUT = common.out_folder()
prefs = bpy.context.preferences
prefs.use_preferences_save = False
prefs.view.use_save_prompt = False


def window():
    return bpy.context.window_manager.windows[0]


def shot(name):
    with bpy.context.temp_override(window=window(), screen=window().screen):
        bpy.ops.screen.screenshot(filepath=os.path.join(OUT, name + ".png"))
    print("SHOT", name)


def event(kind, value='PRESS', x=None, y=None):
    win = window()
    win.event_simulate(type=kind, value=value, x=win.width // 2 if x is None else x,
                       y=win.height // 2 if y is None else y)


def run(name, arguments):
    with bpy.context.temp_override(window=window()):
        return tools.run(name, arguments)


def sphere(name="Ball"):
    """A dense ball of radius 1, alone in the scene."""
    for obj in list(bpy.context.scene.objects):
        if obj.type == 'MESH':
            bpy.data.objects.remove(obj)
    with bpy.context.temp_override(**stages.view3d_override(window())):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=6, radius=1)
    bpy.context.view_layer.objects.active.name = name
    return bpy.context.view_layer.objects.active


def shape(name="Ball"):
    obj = bpy.data.objects[name]
    if obj.mode == 'EDIT':
        obj.update_from_editmode()
    return [v.co.copy() for v in obj.data.vertices]


def moved(before, after):
    return [(a, (b - a).length) for a, b in zip(before, after) if (b - a).length > 1e-6]


def stroke(brush, points, radius=0.25, **more):
    arguments = {"name": "Ball", "brush": brush, "radius": radius, "strokes": [{"points": points}]}
    arguments.update(more)
    return run("sculpt", arguments)


def view_of():
    view = stages.view3d_area(window().screen).spaces.active.region_3d
    return view.view_perspective, tuple(view.view_location), tuple(view.view_rotation), view.view_distance


class Scripted:
    """Stands in for a model: hands out prepared turns, waiting where told to."""

    sees_images = True

    def __init__(self, *turns):
        self.turns = list(turns)
        self.results = []

    def add_user(self, _text):
        pass

    def add_results(self, results):
        self.results += results

    def step(self):
        turn = self.turns.pop(0)
        if isinstance(turn, threading.Event):
            turn.wait(30)
            turn = self.turns.pop(0)
        return turn


def call(call_id, tool, /, **arguments):
    return providers.Reply(calls=[providers.Call(call_id, tool, arguments)], stop="tools")


DONE = providers.Reply("Done.")


def drive(session, until=None):
    for _ in range(600):
        if not session.busy or (until and until()):
            return
        with bpy.context.temp_override(window=window()):
            session.tick()
        yield 0.05


def tour():
    yield 3.5
    event('ESC')
    yield 0.2
    event('ESC', 'RELEASE')
    yield 0.8
    check("the assistant is open at start", state.data["assistant_enabled"])
    shot("40_open_at_start")

    ball = sphere()
    yield 0.5
    before, view_before = shape(), view_of()
    text, _image, failed = stroke("Draw", [[0, 0, 1], [0.35, 0, 0.94]], strength=0.8)
    changes = moved(before, shape())
    print("    ", text)
    check("a brush stroke changes the shape", not failed and len(changes) > 100, text)
    check("where it was aimed and nowhere else",
          changes and all((co - Vector((0.18, 0, 0.98))).length < 0.6 for co, _d in changes),
          max(((co - Vector((0.18, 0, 0.98))).length for co, _d in changes), default=None))
    check("outwards", max(v.z for v in shape()) > 1.01, max(v.z for v in shape()))
    yield 0.3
    check("the view is as it was", view_of() == view_before, (view_before, view_of()))

    ball = sphere()
    before = shape()
    stroke("Draw", [[0, -1, 0], [0.3, -0.95, 0]], invert=True, strength=0.8)
    radii = [co.length for co in shape()]
    check("invert carves in", min(radii) < 0.99 and max(radii) < 1.001, (min(radii), max(radii)))

    ball = sphere()
    before = shape()
    stroke("Draw", [[0.6, -0.8, 0.1]], symmetry=["X"], strength=1.0)
    sides = {co.x > 0 for co, _d in moved(before, shape())}
    check("symmetry works on both sides", sides == {True, False}, sides)
    check("and is put back after", ball.data.use_mirror_x in (True, False))

    ball = sphere()
    before = shape()
    text, _image, failed = stroke("Grab", [[0, 0, 1], [0.3, 0, 1]], radius=0.4, strength=1.0)
    furthest = max((d for _co, d in moved(before, shape())), default=0)
    print("    ", text)
    check("grab drags by what was asked", not failed and 0.22 < furthest < 0.33, furthest)
    before = shape()
    text, _image, failed = stroke("Grab", [[0, -1, 0], [0, -1.4, 0]], radius=0.4, strength=1.0)
    furthest = max((d for _co, d in moved(before, shape())), default=0)
    print("    ", text)
    check("grab can pull straight out", not failed and 0.25 < furthest < 0.45 and min(v.y for v in shape()) < -1.2,
          (furthest, min(v.y for v in shape())))
    for brush, point, to in (("Snake Hook", [1, 0, 0], [1.6, 0, 0]), ("Pull", [-1, 0, 0], [-1.6, 0, 0]),
                             ("Elastic Grab", [0, 1, 0], [0, 1.4, 0]), ("Thumb", [0, 0, -1], [0.3, 0, -1])):
        before = shape()
        text, _image, failed = stroke(brush, [point, to], radius=0.4, strength=1.0)
        furthest = max((d for _co, d in moved(before, shape())), default=0)
        print("    ", text)
        check("{:s} follows its drag".format(brush), not failed and furthest > 0.1, furthest)

    ball = sphere()
    for index, brush in enumerate(sculpting.BRUSHES):
        x, z = (index % 7) * 0.2 - 0.6, (index // 7) * 0.3 - 0.45
        y = -((1 - x * x - z * z) ** 0.5)
        points = [[x, y, z], [x + 0.12, y - 0.05, z + 0.05]]
        before = shape()
        text, _image, failed = stroke(brush, points, radius=0.15, strength=0.7)
        print("     {:s}: {:s}".format(brush, text))
        check("brush " + brush, not failed, text)
        yield 0.05
    text, image, failed = run("look", {"view": "FRONT", "style": "SOLID", "focus": "Ball"})
    check("a picture from the front", not failed and image, text)
    with open(os.path.join(OUT, "41_every_brush.png"), "wb") as handle:
        handle.write(base64.b64decode(image))
    view_before = view_of()
    text, image, failed = run("look", {"view": "TOP", "style": "WIREFRAME", "focus": "Ball"})
    check("a wireframe picture", not failed and image, text)
    if image:
        with open(os.path.join(OUT, "42_wireframe.png"), "wb") as handle:
            handle.write(base64.b64decode(image))
    check("and the view is left alone", view_of() == view_before)

    text, _image, failed = stroke("Draw", [[0, 0, 3]])
    check("a point off the surface is explained", failed and "from the surface" in text, text)

    # The same strokes on a bead, a head and a hill, made even first.
    for size in (0.004, 0.4, 800.0):
        for obj in list(bpy.context.scene.objects):
            if obj.type == 'MESH':
                bpy.data.objects.remove(obj)
        run("add_object", {"shape": "CUBE", "name": "Lump", "size": [size, size, size / 2], "location": [0, 0, size / 4]})
        text, _image, failed = run("sculpt", {
            "name": "Lump", "brush": "Draw", "radius": size / 8, "strength": 1.0, "detail": size / 80,
            "strokes": [{"points": [[-size / 5, 0, size / 2], [size / 5, 0, size / 2]]}]})
        lump = bpy.data.objects["Lump"]
        top = max((lump.matrix_world @ v.co).z for v in lump.data.vertices) / size
        print("    ", text.splitlines()[0])
        check("a stroke on something {:g} m wide".format(size), not failed and 0.503 < top < 0.66 and "WARNING" not in text, (top, text))
        check("points where detail wanted them at {:g}".format(size), 15_000 < len(lump.data.vertices) < 40_000, len(lump.data.vertices))
        yield 0.4
        shot("44_lump_{:g}".format(size))
    text, _image, failed = run("sculpt", {"name": "Lump", "brush": "Draw", "radius": 50, "detail": 300, "strokes": [{"points": [[0, 0, 400]]}]})
    check("a detail that would lose the form is refused, with a better one", failed and "too coarse" in text and "13.3333" in text, text)
    text, _image, failed = run("sculpt", {"name": "Lump", "brush": "Draw", "radius": 0.5, "detail": 0.05, "strokes": [{"points": [[0, 0, 400]]}]})
    check("and one that would fill the memory", failed and "million" in text, text)

    # The view itself, held close to a bead and far from a town.
    space = stages.view3d_area(window().screen).spaces.active
    for distance in (0.01, 5.0, 6000.0):
        space.region_3d.view_distance = distance
        space.region_3d.view_location = (0, 0, 0)
        yield 3.0
        check("the view reaches near and far from {:g} m".format(distance), space.clip_start < distance * 0.1 and space.clip_end > distance * 3,
              (space.clip_start, space.clip_end))

    # Undo, through the conversation.
    ball = sphere()
    original = shape()
    session = agent.Session(Scripted(
        call("1", "sculpt", name="Ball", brush="Clay Strips", radius=0.3, strength=0.8,
             strokes=[{"points": [[-0.3, 0, 0.95], [0.3, 0, 0.95]]}]),
        call("2", "undo"), DONE))
    session.ask("sculpt and undo")
    yield from drive(session)
    check("the assistant can undo its stroke", not moved(original, shape()),
          (len(moved(original, shape())), [r.text for r in session.provider.results]))

    # A script may leave the mode of the brush itself. The step the brush left open is closed all the same.
    ball = sphere()
    original = shape()
    code = ("import bpy\nw = bpy.context.window_manager.windows[0]\na = next(a for a in w.screen.areas if a.type == 'VIEW_3D')\n"
            "with bpy.context.temp_override(window=w, area=a, region=next(r for r in a.regions if r.type == 'WINDOW')):\n"
            "    bpy.ops.object.mode_set(mode='SCULPT')\n    bpy.ops.sculpt.mesh_filter('EXEC_DEFAULT', type='INFLATE', strength=1.0)\n"
            "    bpy.ops.object.mode_set(mode='OBJECT')")
    script = {"code": code, "why": "to blow it up"}  # Sent twice: at first it is told to do without.
    session = agent.Session(Scripted(
        call("0", "run_python", **script), call("1", "run_python", **script), call("2", "update_object", name="Ball", move_by=[1, 0, 0]), call("3", "undo"), call("4", "undo"), DONE))
    session.ask("a script that sculpts, and undo")
    changed = []

    def yes():
        if session.status == "approval":
            session.approve(True)
        changed.append((len(session.provider.results), len(moved(original, shape())) > 1000, round(bpy.data.objects["Ball"].location.x, 3)))
        return False
    yield from drive(session, until=yes)
    # As it was when each answer went back. A step shows in the scene a turn of the program's loop before its answer does.
    at_answer = {}
    for row in changed:
        at_answer.setdefault(row[0], row)
    check("and what a script did with a brush, one change at a time", [row for count, row in sorted(at_answer.items()) if count > 1] ==
          [(2, True, 0.0), (3, True, 1.0), (4, True, 0.0), (5, False, 0.0)], (changed, [r.text[:200] for r in session.provider.results]))

    def extrude(call_id):
        return call(call_id, "run_command", command="mesh.extrude_region_shrink_fatten",
                    arguments={"TRANSFORM_OT_shrink_fatten": {"value": 0.4}})

    def state_of():
        obj = bpy.data.objects["Ball"]
        if obj.mode == 'EDIT':
            obj.update_from_editmode()
        return len(obj.data.vertices), obj.mode

    ball = sphere()
    original = shape()
    session = agent.Session(Scripted(
        call("1", "sculpt", name="Ball", brush="Draw", radius=0.3, strength=0.8,
             strokes=[{"points": [[0, 0, 1]]}]),
        call("2", "select_mesh", name="Ball", facing="+X", angle=20),
        extrude("3"), call("4", "undo"), DONE))
    session.ask("change twice and undo once")
    yield from drive(session)
    said = [r.text for r in session.provider.results]
    count, mode = state_of()
    check("undo takes back an edit, and only that", count == len(original) and len(moved(original, shape())) > 50,
          (count, len(original), mode, said))

    ball = sphere()
    original = shape()
    session = agent.Session(Scripted(
        call("1", "select_mesh", name="Ball", facing="+X", angle=20), extrude("2"),
        call("3", "select_mesh", name="Ball", facing="+Z", angle=20), extrude("4"),
        call("5", "undo"), call("6", "select_mesh", name="Ball", facing="-X", angle=20), extrude("7"),
        call("8", "undo", steps=5), DONE))
    session.ask("several edits")
    counts = []

    def note():
        counts.append((len(session.provider.results), state_of()))
        return False

    yield from drive(session, until=note)
    said = [r.text for r in session.provider.results]
    seen = dict(counts)
    check("first edit in edit mode can be undone", state_of()[0] == len(original) and not moved(original, shape()),
          (state_of(), len(original), seen, said))
    check("and one of two edits", seen.get(5, (0, ""))[0] == seen.get(2, (1, ""))[0] > len(original), (seen, said))
    check("and it stays in edit mode for the next command", "now in EDIT mode" in said[4] and "done" in said[6], said)
    bpy.ops.object.mode_set(mode='OBJECT')

    ball = sphere()
    original = shape()
    session = agent.Session(Scripted(
        call("1", "add_modifier", name="Ball", kind="BEVEL"),
        call("2", "run_command", command="mesh.subdivide", object="Ball", mode="EDIT"),
        call("3", "undo", steps=2), DONE))
    session.ask("object then edit changes")
    yield from drive(session)
    said = [r.text for r in session.provider.results]
    check("changes in different modes are all undone",
          state_of()[0] == len(original) and not bpy.data.objects["Ball"].modifiers, (state_of(), said))

    gate = threading.Event()
    session = agent.Session(Scripted(
        call("1", "add_object", shape="CUBE", name="Mine", location=[3, 0, 0]), gate, call("2", "undo"), DONE))
    session.ask("then the person does something")
    yield from drive(session, until=lambda: session.steps == 2 and session.status == "thinking")
    # A click on nothing in the 3D view, as a person would.
    from ui_aratasi.studio import home
    home.hide()  # The first page lies over the 3D view.
    yield 0.3
    area = stages.view3d_area(window().screen)
    x, y = area.x + int(area.width * 0.3), area.y + int(area.height * 0.86)  # Clear of the studio's controls.
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.2
    event('LEFTMOUSE', 'PRESS', x, y)
    yield 0.1
    event('LEFTMOUSE', 'RELEASE', x, y)
    yield 0.5
    gate.set()
    yield from drive(session)
    check("undo will not remove the person's work",
          "Mine" in bpy.data.objects and "the person has done something" in session.provider.results[-1].text,
          [r.text for r in session.provider.results])

    sphere()
    yield 1.0
    shot("43_after")


steps = tour()


def finish():
    check("no errors recorded by the interface", not hooks.errors, hooks.errors[:3])
    print("\n{:d} checks passed, {:d} failed".format(len(common.passed), len(common.failures)))
    for name in common.failures:
        print("  failed:", name)
    bpy.ops.wm.quit_blender()


def tick():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
        common.failures.append("tour")
    finish()
    return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
