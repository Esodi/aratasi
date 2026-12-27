# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Every step says at once what was measured, and where that differs from what was asked for. No window needed."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check
from ui_aratasi import state
from ui_aratasi.assistant import agent, feedback, providers, tools, verify


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    feedback.open_deviations.clear()


def run(tool, /, **arguments):
    return tools.run(tool, arguments)[0]


def box(name, size=(1, 1, 1), at=(0, 0, 0.5), shape="CUBE"):
    return run("add_object", shape=shape, name=name, size=list(size), location=list(at))


def script(code, **more):
    return run("run_python", code="import bpy\n" + code, why="test", **more)


def as_asked():
    empty()
    said = {
        "add_object": box("Box"),
        "a turned one": run("add_object", shape="CYLINDER", name="Tilted", size=[0.2, 0.2, 1], location=[3, 0, 1], rotation=[30, 0, 45]),
        "text": run("add_object", shape="TEXT", name="Title", text="Hello", location=[0, 5, 1]),
        "create_mesh": run("create_mesh", name="Tent", vertices=[[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0], [0.5, 0.5, 1]],
                           faces=[[0, 3, 2, 1], [0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]], location=[-3, 0, 0]),
        "create_surface": run("create_surface", name="Cup", profile=[[0.03, 0], [0.04, 0.09]], location=[0, -3, 0]),
        "size": run("update_object", name="Box", size=[2, 1, 0.5]),
        "scale_by": run("update_object", name="Box", scale_by=[1, 1, 1.1], move_by=[0, 0, 1]),
        "turning": run("update_object", name="Box", rotate_by=[0, 0, 30]),
        "moving": run("update_object", name="Box", move_by=[1, 0, 0]),
        "keep TOP": run("update_object", name="Tilted", scale_by=[1, 1, 0.5], keep="TOP"),
        "hiding": run("update_object", name="Tent", visible=False),
        "renaming": run("update_object", name="Tent", new_name="Roof"),
        "place": run("place", name="Cup", against="Box", z={"mine": "MIN", "theirs": "MAX"}, x={}),
        "add_modifier": run("add_modifier", name="Box", kind="BEVEL"),
        "set_material": run("set_material", names=["Box", "Cup"], color="#336699", roughness=0.3, metallic=1),
        "a preset": run("set_material", names=["Box"], preset=tools._BY_NAME["set_material"]["parameters"]["properties"]["preset"]["enum"][0]),
        "add_light": run("add_light", kind="AREA", name="Key", location=[2, 2, 3], power=80),
        "set_lighting": run("set_lighting", preset="SOFT"),
        "set_camera": run("set_camera", location=[5, -5, 3], lens=70),
        "set_render": run("set_render", width=640, height=480),
        "set_settings": run("set_settings", changes=[{"path": "scene.cycles.samples", "value": 64},
                                                     {"path": "data.objects[\"Box\"].location", "value": [1, 2, 3]}]),
        "poses": run("animate", name="Cup", poses=[{"frame": 1, "location": [0, 0, 1]}, {"frame": 24, "location": [0, 2, 1]}]),
        "motion": run("animate", name="Box", motion="SPIN", seconds=3),
        "delete_objects": run("delete_objects", names=["Roof"]),
    }
    for what, text in said.items():
        check("{:s} is measured and as asked".format(what), "MEASURED, all" in text and "DEVIATION" not in text, text)
    check("the numbers are in it", "size [1, 1, 1] -> [2, 1, 0.5]" in said["size"] and "now from z 0 to z 0.5" in said["size"], said["size"])
    check("a look changed is told too", "material Colour #336699" in said["set_material"], said["set_material"])
    check("nothing is open", not feedback.open_deviations, feedback.open_deviations)


def not_as_asked():
    empty()
    run("add_object", shape="PLANE", name="Sheet", size=[1, 1, 0], location=[0, 0, 0])
    text = run("update_object", name="Sheet", size=[1, 1, 0.1])
    check("a flat thing does not get thick", "DEVIATION" in text and "Sheet height: expected 0.1, measured 0 (0.1 too little)" in text, text)
    check("it is kept for the end", ("open", "Sheet", "height") in feedback.left_open(), feedback.open_deviations)
    run("update_object", name="Sheet", size=[2, 2, 0])
    check("and is still open after another change", ("open", "Sheet", "height") in feedback.left_open())
    run("add_modifier", name="Sheet", kind="SOLIDIFY", amount=0.1)
    check("until it is put right", not feedback.left_open(), feedback.open_deviations)

    text = run("set_render", width=20000)
    check("a value that was cut down is told", "picture width: expected 20000, measured 8192" in text, text)
    text = run("set_settings", changes=[{"path": "scene.render.resolution_percentage", "value": 99999}])
    check("a setting as well", "DEVIATION" in text and "expected 99999" in text, text)

    box("Ball", shape="SPHERE")
    run("animate", name="Ball", poses=[{"frame": 1, "location": [0, 0, 1]}, {"frame": 24, "location": [2, 0, 1]}])
    text = run("update_object", name="Ball", location=[5, 5, 5])
    check("a change that a movement takes back is told", "Ball x: expected 5, measured 0" in text and "Change its poses" in text, text)


def side_effects():
    empty()
    box("Table", (1, 1, 0.7), (2, 0, 0.35))
    box("Vase", (0.1, 0.1, 0.3), (2, 0, 0.85))
    vase = bpy.data.objects["Vase"]
    vase.parent = bpy.data.objects["Table"]
    vase.matrix_parent_inverse = vase.parent.matrix_world.inverted()
    text = run("update_object", name="Table", move_by=[1, 0, 0])
    check("what goes along is told, not blamed", "Vase:" in text and "DEVIATION" not in text, text)
    text = run("delete_objects", names=["Table"])
    check("something else that jumped is an alert", "DEVIATION" in text and "Vase:" in text and "was not about it" in text, text)


def what_stands_on_it():
    empty()
    box("Table", (1, 1, 0.7), (0, 0, 0.35))
    box("Vase", (0.1, 0.1, 0.3), (0, 0, 0.85))
    text = run("update_object", name="Table", scale_by=[1, 1, 0.5])
    check("the step that leaves something in the air says so", "NOTE: Vase stood on Table and is now 0.35 m above it" in text and
          "by -0.35 in z" in text, text)
    text = run("update_object", name="Vase", move_by=[0, 0, -0.35])
    check("putting it back needs no note", "NOTE" not in text and "all 3 values" in text, text)
    text = run("update_object", name="Vase", move_by=[3, 0, 0])
    check("nor does taking it elsewhere", "NOTE" not in text, text)


def commands_and_scripts():
    empty()
    box("Box")
    box("Other", at=(3, 0, 0.5))
    text = script("print('hello')")
    check("a script that did nothing says so", "hello" in text and "MEASURED: no object changed" in text, text)
    text = script("bpy.data.objects['Box'].scale.z = 2\nbpy.data.objects['Other'].location.x = 4")
    check("what a script did is measured", "Box: size [1, 1, 1] -> [1, 1, 2]" in text and "Other: now from z" in text, text)
    text = script("bpy.data.objects['Box'].scale.z = 1.5", expect=[
        {"name": "Box", "what": "height", "value": 1.5}, {"name": "Box", "what": "bottom", "value": 0}])
    check("a wrong expectation is an alert", "Box bottom: expected 0, measured -0.25 (0.25 too little)" in text and
          "Box height" not in text.split("DEVIATION")[1], text)
    text = script("bpy.data.objects['Box'].location.z = 0.75\nraise ValueError('stop')")
    check("a script that failed half-way tells what it had done", "before it failed" in text and "Box:" in text and
          "stop" in text.splitlines()[-1], text)
    text = script("raise ValueError('stop')")
    check("one that failed at once says that too", "nothing was changed" in text and "stop" in text.splitlines()[-1], text)
    bpy.data.objects["Other"].select_set(True)
    text = run("run_command", command="object.shade_smooth", object="Box")
    check("a command is measured", "MEASURED" in text, text)
    text = run("move_vertices", name="Box", indices=[0, 1], by=[0, 0, 0])
    check("a reshaping that changed nothing is an alert", "DEVIATION" in text and "expected another shape" in text, text)


def comparing():
    empty()
    box("Box")
    box("Lid", (1, 1, 0.1), (0, 0, 1.15))
    text = run("compare", expect=[{"name": "Lid", "what": "gap", "other": "Box", "value": 0}, {"name": "Box", "what": "top", "value": 1}])
    check("compare finds the gap", "1 of 2 values as expected" in text and "Lid gap to Box: expected 0, measured 0.1" in text, text)
    text = run("compare", expect=[{"name": "Lid", "what": "gap", "other": "Box", "value": 0, "tolerance": 0.2}])
    check("with a tolerance it passes", "all 1 values" in text, text)
    text, _image, failed = tools.run("compare", {"expect": [{"name": "Nobody", "what": "top", "value": 1}]})
    check("something that does not exist is said", failed and "no object called" in text, text)


def said_and_measured():
    """The numbers in the request itself."""
    def found(request, *steps, first=()):
        empty()
        for arguments in first or (("Seat", (0.45, 0.45, 0.04), (0, 0, 0.43)), ("Leg", (0.04, 0.04, 0.41), (0, 0, 0.205)),
                                   ("Back", (0.45, 0.03, 0.4), (0, -0.21, 0.65))):
            box(*arguments)
        work = verify.Check(request)
        for name, arguments in steps:
            work.starts()
            text, _image, failed = tools.run(name, arguments)
            work.saw(name, arguments, text, failed, changes=True)
        return {key: text for key, text in work.faults().items() if key[0] in {"said", "footing"}}

    def resize(name, size, **more):
        return "update_object", {"name": name, "size": list(size), **more}

    wrong = found("make the seat 3 cm thinner", resize("Seat", (0.45, 0.42, 0.04)))
    check("thinner on the wrong side is found", ("said", "3 cm thinner") in wrong and "of Seat its height" in str(wrong), wrong)
    right = found("make the seat 3 cm thinner", resize("Seat", (0.45, 0.45, 0.01)), ("update_object", {"name": "Back", "move_by": [0, 0, -0.03]}))
    check("on the right side it passes", not right, right)
    wrong = found("make the back 5 cm higher", resize("Back", (0.45, 0.03, 0.45), keep="CENTER"))
    check("a back that slips into the seat is found", list(wrong) == [("footing", "Back")] and "+0.025 in z" in str(wrong), wrong)
    right = found("make the back 5 cm higher", resize("Back", (0.45, 0.03, 0.45)))
    check("one that keeps standing on it passes", not right, right)
    right = found("make the back 10% wider", resize("Back", (0.495, 0.03, 0.4)))
    check("percent are understood", not right, right)
    wrong = found("make the back 10% wider", resize("Back", (0.6, 0.03, 0.4)))
    check("and held against", ("said", "10% wider") in wrong, wrong)
    wrong = found("move the back 20 cm to the left", ("update_object", {"name": "Back", "move_by": [-0.02, 0, 0]}))
    check("a move that is too short is found", "moved by [-0.02, 0.0, 0.0]" in str(wrong), wrong)
    right = found("move the back 20 cm to the left", ("update_object", {"name": "Back", "move_by": [-0.2, 0, 0]}))
    check("the right one passes", not right, right)
    wrong = found("turn the seat 45 degrees", ("update_object", {"name": "Seat", "rotate_by": [0, 0, 30]}))
    check("a turn that is too small is found", "turned by 30 degrees" in str(wrong), wrong)
    right = found("turn the seat by 45 degrees", ("update_object", {"name": "Seat", "rotate_by": [0, 0, 45]}))
    check("the right turn passes", not right, right)
    wrong = found("add a table 75 cm high and 1.2 m long", ("add_object", {
        "shape": "CUBE", "name": "Table", "size": [1.2, 0.7, 0.6], "location": [3, 0, 0.3]}))
    check("a table of the wrong height is found", list(wrong) == [("said", "75 cm high")], wrong)
    right = found("add a mug 8 cm across and 10 cm tall", ("add_object", {
        "shape": "CYLINDER", "name": "Mug", "size": [0.08, 0.08, 0.1], "location": [3, 0, 0.05]}))
    check("a mug as asked passes", not right, right)
    right = found("make the leg 1 cm thicker", resize("Leg", (0.05, 0.05, 0.41)))
    check("a rod has two thin sides", not right, right)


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


def in_a_request():
    empty()
    state.data.update(assistant_check=True, assistant_ask_first=False)
    sheet = ("add_object", {"shape": "PLANE", "name": "Sheet", "size": [1, 1, 0.1], "location": [0, 0, 0.1]})
    model = Scripted([sheet], "The sheet is 0.1 thick.", [("add_modifier", {"name": "Sheet", "kind": "SOLIDIFY", "amount": 0.1})], "Now it is.")
    session = agent.Session(model)
    session.ask("make a sheet 10 cm thick")
    began = time.monotonic()
    while session.busy and time.monotonic() - began < 30:
        session.tick()
        time.sleep(0.005)
    check("the model hears of it in the same step", "DEVIATION" in model.results[0], model.results[:1])
    check("the person sees it", ("action", "Not as expected: Sheet height: expected 0.1, measured 0 (0.1 too little)") in session.log, session.log[:5])
    check("ignored, it comes back at the end", "Sheet height: expected 0.1" in model.heard[1], model.heard[1:2])
    check("and the end is right", " put right" in session.log[-1][1] and "nothing found wrong" in session.log[-1][1], session.log[-3:])


def it_is_quick():
    empty()
    mesh = bpy.data.meshes.new("Many")
    mesh.from_pydata([(0, 0, 0), (0.1, 0, 0), (0, 0.1, 0)], [], [(0, 1, 2)])
    for i in range(500):
        obj = bpy.data.objects.new("Many {:d}".format(i), mesh)
        obj.location = i % 25, i // 25, 0
        bpy.context.scene.collection.objects.link(obj)
    began = time.perf_counter()
    text = run("update_object", name="Many 7", move_by=[0, 0, 1])
    took = time.perf_counter() - began
    print("     one step among 500 things: {:.0f} ms".format(took * 1000))
    check("measuring does not hold up the work", took < 0.5 and "all 3 values" in text, (took, text))


for part in (as_asked, not_as_asked, side_effects, what_stands_on_it, commands_and_scripts, comparing, said_and_measured, in_a_request, it_is_quick):
    common.section(part)
common.finish()
