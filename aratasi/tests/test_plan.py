# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The plan that work is measured against, and several assistants in one scene. No window needed."""

import contextlib
import io
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check
from ui_aratasi import desk, state
from ui_aratasi.assistant import agent, feedback, plan, providers, tools


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk.now().clear()
    desk.now().plan = None


def run(tool, /, **arguments):
    return tools.run(tool, arguments)[0]


def box(name, size, at):
    return "add_object", {"shape": "CUBE", "name": name, "size": size, "location": at}


STOOL = {"goal": "a stool", "parts": [
    {"name": "Leg", "size": [0.3, 0.3, 0.42], "bottom": 0}, {"name": "Seat", "size": [0.35, 0.35, 0.03], "on": "Leg", "material": "oak",
                                                              "details": ["rounded edge 4 mm"]}]}


def planning():
    empty()
    text = run("plan", **STOOL)
    check("a plan is written down", "planned" in text and "Seat: 0.35 wide, 0.35 deep, 0.03 high, its bottom at z 0.42 if it stands on top of Leg" in text, text)
    check("with the small details", "rounded edge 4 mm" in text, text)
    text = run("plan", parts=[{"name": "Seat", "bottom": 0.5}])
    check("a plan that does not add up is told", "DEVIATION in the plan" in text and "top is z 0.42" in text, text)
    text = run("plan", parts=[{"name": "Seat", "bottom": 0.42}])
    check("and can be changed", "changed the plan" in text and "DEVIATION" not in text and "0.35 wide" in text, text)

    text = run(*[box("Leg", [0.3, 0.3, 0.42], [0, 0, 0.21])][0][:1], **box("Leg", [0.3, 0.3, 0.42], [0, 0, 0.21])[1])
    check("a part as planned is told", "PLAN: as planned: Leg" in text, text)
    text = run("add_object", **box("Seat", [0.35, 0.35, 0.05], [0, 0, 0.445])[1])
    check("one that differs as well, at once", "PLAN: not as planned" in text and "Seat height: expected 0.03, measured 0.05" in text, text)
    text = run("update_object", name="Seat", size=[0.35, 0.35, 0.03])
    check("until it is right", "PLAN: as planned: Seat" in text, text)
    text = run("plan", start_over=True, parts=[{"name": "Pole", "size": [0, 0, 2], "bottom": 0}])
    check("a side can be left open", "Pole: 2 high, from z 0 up to z 2" in text, text)
    text = run("add_object", **box("Pole", [0.1, 0.2, 2], [2, 0, 1])[1])
    check("and is not measured then", "PLAN: as planned: Pole" in text, text)
    run("plan", parts=[{"name": "Rod", "size": [0.1, 0.1, 1.8], "bottom": 0, "tolerance": 0}])
    text = run("add_object", **box("Rod", [0.1, 0.1, 1.8], [4, 0, 0.9])[1])
    check("no tolerance at all still allows for how numbers are stored", "PLAN: as planned: Rod" in text, text)
    text = run("update_object", name="Rod", size=[0.1, 0.1, 1.8001])
    check("but a tenth of a millimetre counts then", "PLAN: not as planned" in text and "0.0001" in text, text)
    empty()
    text = run("add_object", **box("Box", [1, 1, 1], [0, 0, 0.5])[1])
    check("without a plan it is reminded of one", "NOTE: there is no plan yet" in text, text)


class Scripted:
    name, sees_images = "Stand-in", False

    def __init__(self, *turns):
        self.turns, self.heard, self.results = list(turns), [], []

    def add_user(self, text):
        self.heard.append(text)

    def add_results(self, results):
        self.results += [r.text for r in results]

    def step(self):
        turn = self.turns.pop(0) if self.turns else "ALL RIGHT"
        if isinstance(turn, str):
            return providers.Reply(turn, [], stop="done")
        return providers.Reply("", [providers.Call("c{:d}".format(i), *step) for i, step in enumerate(turn)], stop="tools")


def together(*pairs):
    """Let several assistants work at once, in turns, as the window does."""
    state.data.update(assistant_check=True, assistant_ask_first=False)
    sessions = []
    for title, text, turns in pairs:
        session = agent.Session(Scripted(*turns))
        session.desk.title = title
        sessions.append((session, text))
    for session, text in sessions:
        session.ask(text)
    began = time.monotonic()
    while any(s.busy for s, _ in sessions) and time.monotonic() - began < 30:
        for session, _text in sessions:
            session.tick()
        time.sleep(0.002)
    return [session for session, _text in sessions]


def held_to_the_plan():
    empty()
    session, = together(("One", "make a stool", [
        [("plan", STOOL)], [box("Leg", [0.3, 0.3, 0.42], [0, 0, 0.21])], "The stool is ready.",
        [box("Seat", [0.35, 0.35, 0.03], [0, 0, 0.435]), ("set_material", {"names": ["Leg", "Seat"], "preset": "OAK"})], "Now it is."]))
    heard = session.provider.heard
    check("a planned part that is missing comes back", "Seat is in your plan but not in the scene" in heard[1], heard[1:2])
    check("then all is right", "nothing found wrong" in session.log[-1][1], session.log[-2:])
    session.provider.turns = [[("plan", {"parts": [{"name": "Seat", "size": [0.35, 0.35, 0.04]}]})],
                              [("update_object", {"name": "Seat", "size": [0.35, 0.35, 0.04]})], "Thicker now."]
    session.ask("I would like it sturdier")
    began = time.monotonic()
    while session.busy and time.monotonic() - began < 20:
        session.tick()
        time.sleep(0.002)
    check("the plan is there for the next wish", any("The plan you made" in text and "Seat: 0.35 wide" in text for text in session.provider.heard))
    check("which changes it, and the work with it", abs(bpy.data.objects["Seat"].dimensions.z - 0.04) < 1e-5 and
          "nothing found wrong" in session.log[-1][1], session.log[-3:])


def places_worked_out():
    """A module is planned before anybody knows where it goes. A tool that works out the place also settles the plan."""
    empty()
    tools.run("add_object", dict(shape="CUBE", name="Wall", size=[10, 0.3, 6], location=[0, 0, 3]))
    tools.run("plan", dict(goal="a wall with windows", parts=[{"name": "Pane", "size": [1, 0.1, 1.5], "bottom": 0}]))
    tools.run("add_object", dict(shape="CUBE", name="Pane", size=[1, 0.1, 1.5], location=[0, 0, 0.75]))
    text, _image, bad = tools.run("repeat", dict(names=["Pane"], how="FACE", on="Wall", side="FRONT", counts=[4, 2]))
    check("windows at their places are not against the plan", not bad and "not as planned" not in text and "DEVIATION" not in text, text)
    check("nor at the end", not plan.faults(feedback.snapshot(), []), plan.faults(feedback.snapshot(), []))
    text, _image, bad = tools.run("update_object", dict(name="Pane", move_by=[0, 0, -0.5]))
    check("moving one away from there is", "not as planned" in text, text)


def a_second_try():
    """What was not as planned and is made again must not stay under the name that everything after it is about."""
    empty()
    tools.run("plan", dict(goal="a ring", parts=[{"name": "Band", "size": [0.021, 0.021, 0.003]}]))
    tools.run("add_object", dict(shape="TORUS", name="Band", size=[0.003, 0.003, 0.003]))
    text, _image, bad = tools.run("add_object", dict(shape="TORUS", name="Band", size=[0.021, 0.021, 0.003]))
    check("the right one takes the place of the wrong one", not bad and len(bpy.data.objects) == 1 and "in the place of" in text and
          "DEVIATION" not in text and abs(bpy.data.objects["Band"].dimensions.x - 0.021) < 1e-6, text)
    text, _image, bad = tools.run("add_object", dict(shape="TORUS", name="Band", size=[0.021, 0.021, 0.003], location=[1, 0, 0]))
    check("one that is as planned stays, and is not made twice", bad and len(bpy.data.objects) == 1 and "already" in text, text)
    desk.now().begin()
    bpy.data.objects["Band"].scale *= 2
    text, _image, bad = tools.run("add_object", dict(shape="TORUS", name="Band", size=[0.021, 0.021, 0.003], location=[2, 0, 0]))
    check("and so does what was there before the request", not bad and len(bpy.data.objects) == 2, text)


def on_the_side():
    """"on" is also said of what hangs on a wall. Then the top of the wall is not where it belongs."""
    empty()
    text = tools.run("plan", dict(start_over=True, goal="a tower", parts=[
        {"name": "Tower", "size": [20, 20, 60], "bottom": 0}, {"name": "Window", "size": [1, 0.3, 2], "on": "Tower"}, {"name": "Roof", "size": [21, 21, 1], "on": "Tower"}]))[0]
    check("the plan says both can be meant", "z 60 if it stands on top of Tower, anywhere on its side" in text, text)
    tools.run("add_object", dict(shape="CUBE", name="Tower", size=[20, 20, 60], location=[0, 0, 30]))
    text = tools.run("add_object", dict(shape="CUBE", name="Window", size=[1, 0.3, 2], location=[0, -10.1, 12]))[0]
    check("a window on the front is as planned", "as planned: Window" in text and "not as planned" not in text, text)
    text = tools.run("update_object", dict(name="Window", location=[0, -13, 12]))[0]
    check("one in the air is not", "not as planned" in text, text)
    text = tools.run("add_object", dict(shape="CUBE", name="Roof", size=[21, 21, 1], location=[0, 0, 60.4]))[0]
    check("a roof that sinks in is not either", "Roof bottom: expected 60, measured 59.9" in text, text)
    text = tools.run("update_object", dict(name="Roof", location=[0, 0, 60.5]))[0]
    check("one on top is", "as planned: Roof" in text and "not as planned" not in text, text)
    text = tools.run("plan", dict(parts=[{"name": "Window", "bottom": 11}]))[0]
    check("a given height counts", "Window: 1 wide, 0.3 deep, 2 high, from z 11 up to z 13, on Tower" in text, text)


def said_loosely():
    """What small models write into a plan that means nothing, or means the ground."""
    empty()
    text = tools.run("plan", dict(start_over=True, goal="a ring", parts=[
        {"name": "Ring", "size": [0.024, 0.024, 0.003], "hole": 0.018, "on": "N/A"}, {"name": "Stone", "size": [0.0015, 0.0015, 0.0015], "hole": 0.0015},
        {"name": "Table", "size": [1, 1, 0.7], "on": "GROUND"}]))[0]
    check("no hole in a stone, nothing on N/A, and the ground is z 0", "DEVIATION" not in text and text.count("hole") == 1 and "from z 0 up to z 0.7" in text, text)


def numbered():
    """The plan says "Window_Frame" and the thing is called "Window_Frame_01", as small models do."""
    empty()
    text = tools.run("plan", dict(start_over=True, goal="a window", parts=[{"name": "Window_Frame", "size": [1.2, 1.6, 0.1], "bottom": 0}]))[0]
    check("a window that would lie flat is found in the plan", "lie flat" in text and "[1.2, 0.1, 1.6]" in text, text)
    text = tools.run("plan", dict(parts=[{"name": "Window_Frame", "size": [1.2, 0.1, 1.6]}, {"name": "Window sill", "size": [1.3, 0.3, 0.03], "bottom": 0}]))[0]
    check("a sill may lie", "DEVIATION" not in text, text)
    text = tools.run("add_object", dict(shape="CUBE", name="Window_Frame_01", size=[1.2, 0.1, 1.6], location=[0, 0, 0.8]))[0]
    check("with a number it still is the planned part", "as planned: Window_Frame_01" in text and "Window_Frame_01" in desk.now().plan.parts, text)


def removed_and_made_again():
    """A part that is not as planned, removed by the assistant itself and made anew, still not as planned."""
    empty()
    tools.run("plan", dict(start_over=True, goal="a window", parts=[{"name": "Frame", "size": [1.2, 0.1, 1.6], "bottom": 0}]))
    for _ in range(2):
        text, _image, bad = tools.run("add_object", dict(shape="CUBE", name="Frame", size=[1.2, 0.1, 1.6], location=[0, 0, 2]))
        check("it is made and told", not bad and "not as planned" in text and "could not be measured" not in text and "Frame" in bpy.data.objects, text)
        tools.run("delete_objects", dict(names=["Frame"]))
    kept, feedback.Watch.report = feedback.Watch.report, lambda self, failed=False: 1 / 0
    try:
        # The fault is printed for whoever looks into it. It is expected here, and run.ps1 fails a test that prints one.
        with contextlib.redirect_stderr(io.StringIO()):
            text, _image, bad = tools.run("add_object", dict(shape="CUBE", name="Other", size=[1, 1, 1], location=[0, 0, 0.5]))
    finally:
        feedback.Watch.report = kept
    check("a fault in the measuring does not end the request", not bad and "added Other" in text and "could not be measured" in text, text)


def another_name():
    """A planned stone that gets another name is still the planned stone, and the first of its copies."""
    empty()
    desk.now().begin()
    tools.run("plan", dict(start_over=True, goal="a ring", parts=[{"name": "Stone", "size": [0.1] * 3}, {"name": "Ring", "size": [1, 1, 0.1], "on": "Stone"}],
                           values=[{"name": "Stone", "what": "width", "value": 0.1}]))
    tools.run("add_object", dict(shape="SPHERE", name="Stone", size=[0.1] * 3, location=[1, 0, 0.05]))
    tools.run("repeat", dict(names=["Stone"], how="CIRCLE", count=6))
    text, _image, bad = tools.run("update_object", dict(name="Stone", new_name="Diamond"))
    made = desk.now().plan
    check("the plan goes on with the new name", not bad and set(made.parts) == {"Diamond", "Ring"} and made.parts["Diamond"].name == "Diamond" and
          made.parts["Ring"].on == "Diamond" and made.values[0]["name"] == "Diamond", (text, made.words()))
    wrong = plan.faults(list(bpy.context.scene.objects.keys()), [])
    check("and does not miss the old one", not [key for key in wrong if "Diamond" in key or "Stone" in key], wrong)
    text, _image, bad = tools.run("repeat", dict(names=["Diamond"], how="CIRCLE", count=8))
    check("its copies are still its copies", not bad and len(bpy.data.objects) == 8, (len(bpy.data.objects), text))
    folder = next(c for c in bpy.data.collections if "aratasi_first" in c)
    bpy.data.objects["Diamond"].name = "Gem"  # By somebody who tells nobody.
    text, _image, bad = tools.run("delete_objects", dict(names=[folder.name]))
    check("removing the copies never takes the first", not bad and [o.name for o in bpy.data.objects] == ["Gem"], text)


def cut_with_a_part():
    """Glass that was planned is not used up by cutting the frame open with it."""
    empty()
    tools.run("plan", dict(goal="a window", parts=[{"name": "Frame", "size": [1.6, 0.1, 2]}, {"name": "Glass", "size": [1.4, 0.2, 1.8]}]))
    tools.run("add_object", dict(shape="CUBE", name="Frame", size=[1.6, 0.1, 2], location=[0, 0, 1]))
    tools.run("add_object", dict(shape="CUBE", name="Glass", size=[1.4, 0.2, 1.8], location=[0, 0, 1]))
    text, _image, bad = tools.run("combine", dict(name="Frame", other="Glass", how="CUT"))
    check("a planned part stays after cutting", not bad and "Glass" in bpy.data.objects and "part of your plan" in text, text)
    text, _image, bad = tools.run("combine", dict(name="Frame", other="Glass", how="CUT", keep=False))
    check("unless it is said that it can go", bad or "Glass" not in bpy.data.objects, text)
    tools.run("plan", dict(start_over=True, goal="a stone", parts=[{"name": "Gem", "size": [0.0015] * 3}, {"name": "Band", "size": [0.021, 0.021, 0.003], "hole": 0.018}]))
    text = tools.run("plan", dict(parts=[{"name": "Band", "size": [0.015, 0.015, 0.005]}]))[0]
    check("a hole wider than the ring is found in the plan", "have to be larger" in text, text)
    tools.run("plan", dict(parts=[{"name": "Band", "size": [0.021, 0.021, 0.003]}]))
    text = tools.run("add_object", dict(shape="SPHERE", name="Gem", size=[0.0018] * 3))[0]
    check("a third of a millimetre counts on something tiny", "not as planned" in text, text)
    text = tools.run("add_object", dict(shape="TORUS", name="Band", size=[0.021, 0.021, 0.003]))[0]
    check("a planned hole is measured", "Band hole: expected 0.018" in text, text)
    text = tools.run("add_object", dict(shape="TORUS", name="Band", size=[0.021, 0.021, 0.003], hole=0.018))[0]
    check("and made", "in the place of" in text and "as planned: Band" in text, text)


def planned_where_it_begins():
    """A thing that falls is not blamed for lying on the floor when a later moment is shown."""
    empty()
    tools.run("plan", dict(goal="a falling box", parts=[{"name": "Box", "size": [0.1] * 3, "bottom": 0.5}, {"name": "Floor", "size": [3, 3, 0.1], "bottom": -0.1}]))
    tools.run("add_object", dict(shape="CUBE", name="Floor", size=[3, 3, 0.1], location=[0, 0, -0.05]))
    tools.run("add_object", dict(shape="CUBE", name="Box", size=[0.1] * 3, location=[0, 0, 0.55], rotation=[0, 0, 0]))
    text = tools.run("simulate", dict(kind="FALL", names=["Box"], seconds=1))[0]
    check("as planned when it is let go", "not as planned" not in text, text)
    scene = bpy.context.scene
    scene.frame_set(scene.frame_end)
    low = bpy.data.objects["Box"].matrix_world.translation.z
    wrong, right = plan.beside(["Box"])
    check("nor later, when it lies on the floor", abs(low - 0.05) < 0.002 and not wrong and right == ["Box"], (low, wrong))
    check("nor at the end", not plan.faults({"Box", "Floor"}, []), plan.faults({"Box", "Floor"}, []))
    check("and the moment that was shown is shown again", scene.frame_current == scene.frame_end, scene.frame_current)


def turned_things():
    """A chair at the end of the table is as wide as the others, though it takes up another space in the room."""
    empty()
    tools.run("plan", dict(goal="chairs", parts=[{"name": n, "size": [0.45, 0.53, 0.86], "bottom": 0} for n in ("Side", "End", "Slanted", "Wrong", "Along")]))
    for name, at, turn in (("Side", 0, 0), ("End", 2, 90), ("Slanted", 4, 30)):
        text = tools.run("furnish", dict(kind="CHAIR", name=name, size=[0.45, 0.53, 0.86], location=[at, 0, 0], turn=turn))[0]
        check("{:s} is as planned".format(name), "as planned: " + name in text and "not as planned" not in text, text)
    text = tools.run("furnish", dict(kind="CHAIR", name="Wrong", size=[0.50, 0.53, 0.86], location=[6, 0, 0], turn=90))[0]
    check("one that is too wide is still found", "Wrong width: expected 0.45, measured 0.5 " in text and "depth" not in text.split("PLAN")[1], text)
    text = tools.run("add_object", dict(shape="CUBE", name="Along", size=[0.53, 0.45, 0.86], location=[8, 0, 0.43], rotation=[0, 0, 90]))[0]
    check("and a plan for the space it takes up holds as well", "as planned: Along" in text, text)


def two_at_once():
    empty()
    first, second = together(
        ("Chair", "make a box", [[box("Box", [1, 1, 1], [0, 0, 0.5])], [("select_mesh", {"name": "Box", "facing": "+Z"})],
                                 [("move_vertices", {"name": "Box", "by": [0, 0, 0.2]})], "Done."]),
        ("Lamp", "make a ball", [[box("Ball", [0.5, 0.5, 0.5], [3, 0, 0.25])], [("update_object", {"name": "Ball", "move_by": [0, 1, 0]})],
                                 [("update_object", {"name": "Box", "move_by": [5, 0, 0]})], "Done."]))
    box_, ball = bpy.data.objects["Box"], bpy.data.objects["Ball"]
    bpy.context.view_layer.update()
    check("each did its own work", abs(box_.dimensions.z - 1.2) < 1e-4 and abs(ball.location.y - 1) < 1e-4, (tuple(box_.dimensions), tuple(ball.location)))
    check("one cannot touch what the other works on", abs(box_.location.x) < 1e-6 and any(
        "being worked on by the other assistant (Chair)" in text for text in second.provider.results), second.provider.results)
    check("nor is it blamed for it", not any("Ball" in text for text in first.provider.heard) and
          "nothing found wrong" in first.log[-1][1], (first.provider.heard[1:], first.log[-1]))
    check("afterwards everything is free again", desk.holder("Box") is None and not first.desk.busy)
    check("each keeps its own plan", first.desk.plan is None and first.desk is not second.desk)


def closed_behind_them():
    """What one opened for its work is closed when it is done, also if the other changed something in between and still works."""
    empty()
    state.data.update(assistant_check=False, assistant_ask_first=False)
    turns = ([[box("Box", [1, 1, 1], [0, 0, 0.5])], [("select_mesh", {"name": "Box", "facing": "+Z"})], "Done."],
             [[box("Ball", [0.5, 0.5, 0.5], [3, 0, 0.25])], [("update_object", {"name": "Ball", "move_by": [0, 1, 0]})], [("get_scene", {})], "Done."])
    first, second = (agent.Session(Scripted(*each)) for each in turns)
    first.ask("make a box")
    second.ask("make a ball")

    def on(session, ready):
        began = time.monotonic()
        while not ready() and time.monotonic() - began < 10:
            session.tick()
            time.sleep(0.002)

    on(second, lambda: len(second.provider.results) == 1)
    on(first, lambda: len(first.provider.results) == 2)
    opened = bpy.context.mode
    on(second, lambda: len(second.provider.results) == 2)
    on(first, lambda: not first.busy)
    state.data["assistant_check"] = True
    check("closed although the other worked in between", opened == 'EDIT_MESH' and bpy.context.mode == 'OBJECT' and second.busy and
          bpy.data.objects["Box"].mode == 'OBJECT', (opened, bpy.context.mode, second.busy))
    on(second, lambda: not second.busy)
    check("and stays closed", bpy.context.mode == 'OBJECT' and abs(bpy.data.objects["Ball"].location.y - 1) < 1e-4, bpy.context.mode)


for part in (planning, held_to_the_plan, places_worked_out, a_second_try, on_the_side, said_loosely, numbered, removed_and_made_again, another_name, cut_with_a_part, planned_where_it_begins, turned_things, two_at_once, closed_behind_them):
    common.section(part)
common.finish()
