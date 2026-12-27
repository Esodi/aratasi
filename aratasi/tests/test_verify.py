# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The check of finished work: what the tests find, what they leave alone, and that the loop ends. No window needed."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check
from ui_aratasi import assistant, state
from ui_aratasi.assistant import agent, providers, tools, verify


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def box(name, size, at, shape="CUBE"):
    return "add_object", {"shape": shape, "name": name, "size": size, "location": at}


def do(work, *steps):
    """Run steps the way a request does, with ``work`` watching."""
    for name, arguments in steps:
        work.starts()
        text, _image, failed = tools.run(name, arguments)
        work.saw(name, arguments, text, failed, changes=name not in tools.READ_ONLY)


def after(request, *steps, before=()):
    """What is found after ``steps`` were done for ``request``."""
    for name, arguments in before:
        text, _image, failed = tools.run(name, arguments)
        assert not failed, text
    work = verify.Check(request)
    do(work, *steps)
    return work.faults(), work


def kinds(faults):
    return sorted(key[0] for key in faults)


def chair(seat=0.43, back=(0, 0.21, 0.65)):
    legs = [box("Leg {:d}".format(i + 1), [0.04, 0.04, 0.41], [x, y, 0.205])
            for i, (x, y) in enumerate(((-0.2, -0.2), (0.2, -0.2), (-0.2, 0.2), (0.2, 0.2)))]
    return [*legs, box("Seat", [0.45, 0.45, 0.04], [0, 0, seat]), box("Back", [0.45, 0.03, 0.4], list(back))]


def good_work():
    empty()
    faults, work = after("make a chair", *chair())
    check("a right chair passes", not faults, faults)
    facts = work.facts()
    check("the facts say what carries what", "Seat (new): 0.45 wide in x" in facts and "stands on Leg 1" in facts, facts)
    check("and how a thing stands", "flat, lying" in facts and "a thin upright board, wide in x" in facts, facts)

    faults, _ = after("put a mug on the chair", box("Mug", [0.08, 0.08, 0.09], [0, 0, 0.495], "CYLINDER"))
    check("a mug that stands on it passes", not faults, faults)
    faults, _ = after("make a floor lamp", box("Foot", [0.3, 0.3, 0.03], [2, 0, 0.015], "CYLINDER"),
                      box("Pole", [0.03, 0.03, 1.5], [2, 0, 0.75], "CYLINDER"), box("Shade", [0.3, 0.3, 0.2], [2, 0, 1.55], "CONE"))
    check("a pole through its foot is no fault", not faults, faults)
    faults, _ = after("make a cloud that floats", box("Cloud", [1, 1, 0.4], [0, 3, 3], "SPHERE"))
    check("what should float may float", not faults, faults)
    faults, _ = after("make the seat a bit thicker", ("update_object", {"name": "Seat", "scale_by": [1, 1, 1.08], "keep": "BOTTOM"}))
    check("a small change passes", not [k for k in faults if k[0] in {"much", "unasked"}], faults)


def bad_work():
    empty()
    faults, _ = after("make a chair", *chair(seat=0.02))
    check("a seat lying at the feet of the legs is found", ("lies", "Seat") in faults, faults)
    check("with the height it belongs at", "z 0.41" in faults.get(("lies", "Seat"), ""), faults)
    check("and the legs are not blamed", not [k for k in faults if k[0] == "sunk"], faults)

    empty()
    faults, _ = after("make a chair", *chair(back=(0, 0.21, 0.85)))
    check("a back that hangs in the air is found", kinds(faults) == ["air"] and "-0.2 in z" in str(faults), faults)

    empty()
    table = [box("Top", [1, 1, 0.04], [0, 0, 0.77]), box("Stand", [0.3, 0.3, 0.75], [0, 0, 0.375])]
    faults, _ = after("put a mug on the table", box("Mug", [0.08, 0.08, 0.09], [0, 0, 0.815], "CYLINDER"), before=table)
    check("a mug sunk into the table is found", kinds(faults) == ["sunk"] and "move it up by 0.02" in str(faults), faults)
    faults, _ = after("add a ball", box("Ball", [0.2, 0.2, 0.2], [2, 0, 0], "SPHERE"))
    check("a ball half under the floor is found", kinds(faults) == ["under"], faults)
    faults, _ = after("add a box", box("Twin", [0.1, 0.1, 0.1], [3, 0, 0.05]), box("Twin", [0.1, 0.1, 0.1], [3, 0, 0.05]))
    check("the same thing twice in one place is found", "twice" in kinds(faults), faults)


def joined(*names):
    for name in names:
        bpy.data.objects[name].select_set(True)
    bpy.context.view_layer.objects.active = bpy.data.objects[names[0]]
    bpy.ops.object.join()


def pieces():
    parts = ("Seat", "Back", "Leg 1", "Leg 2", "Leg 3", "Leg 4")
    empty()
    work = verify.Check("make a chair")
    do(work, *chair())
    joined(*parts)
    check("a right chair joined into one passes", not work.faults(), work.faults())
    check("its pieces are in the facts", work.facts().count("  - piece") == 6, work.facts())
    empty()
    work = verify.Check("make a chair")
    do(work, *chair(seat=0.02, back=(0, 0.21, 0.9)))
    joined(*parts)
    check("joining does not hide what is wrong", kinds(work.faults()) == ["air", "lies"], work.faults())
    empty()
    faults, _ = after("make a snowman", box("Body", [1, 1, 1], [0, 0, 0.5], "SPHERE"), box("Head", [0.6, 0.6, 0.6], [0, 0, 1.2], "SPHERE"),
                      box("Nose", [0.05, 0.05, 0.2], [0, -0.35, 1.2], "CONE"))
    check("round shapes may sink into each other", not faults, faults)


def stray_changes():
    empty()
    things = [box("Table", [1, 1, 0.7], [0, 0, 0.35]), box("Vase", [0.1, 0.1, 0.3], [3, 0, 0.15])]
    for name, arguments in things:
        tools.run(name, arguments)
    work = verify.Check("make the table a little wider")
    do(work, ("update_object", {"name": "Table", "scale_by": [2.5, 1, 1]}))
    bpy.data.objects["Vase"].location.x = 4  # As a command on everything that was selected would.
    faults = work.faults()
    check("a change nobody asked for is found", ("unasked", "Vase") in faults and ("unasked", "Table") not in faults, faults)
    check("a small change that became a big one is found", ("much", "Table") in faults, faults)
    check("the numbers before and after are in the facts", "before, its size was [1.0, 1.0, 0.7]" in work.facts(), work.facts())


def movement():
    empty()
    ball = box("Ball", [0.3, 0.3, 0.3], [0, 0, 0.15], "SPHERE")
    faults, _ = after("make the ball bounce, animate it", ("update_object", {"name": "Ball", "move_by": [0.1, 0, 0]}), before=[ball])
    check("a movement that was asked for and is missing is found", kinds(faults) == ["still"], faults)
    frame = bpy.context.scene.frame_current
    faults, _ = after("make the ball bounce", ("animate", {"name": "Ball", "motion": "BOUNCE"}))
    check("a ball that bounces passes", not faults, faults)
    check("looking at it does not move the time", bpy.context.scene.frame_current == frame)


    empty()
    for name, arguments in chair():
        tools.run(name, arguments)
    work = verify.Check("make the chair spin")
    tie = "import bpy\nfor n in ('Leg 1', 'Leg 2', 'Leg 3', 'Leg 4', 'Back'):\n    bpy.data.objects[n].parent = bpy.data.objects['Seat']"
    do(work, ("run_python", {"code": tie, "why": "tie them"}), ("animate", {"name": "Seat", "motion": "SPIN"}))
    faults = work.faults()
    check("parts that jumped when they were tied are found", ("astray", "Seat") in faults and "Leg 4" in str(faults), faults)
    do(work, ("animate", {"name": "Seat", "motion": "SPIN", "together": ["Leg 1", "Leg 2", "Leg 3", "Leg 4", "Back"]}))
    check("tied the way it says, all is right", not work.faults(), work.faults())


def broken_shapes():
    empty()
    tools.run(*box("Box", [1, 1, 1], [0, 0, 0.5]))
    work = verify.Check("change the box")
    work.starts()
    mesh = bpy.data.objects["Box"].data
    mesh.flip_normals()
    mesh.vertices.add(2)
    work.saw("run_command", {"command": "mesh.flip_normals", "object": "Box"}, "done", False, changes=True)
    check("a shape turned inside out, with loose points, is found", kinds(work.faults())[-1:] == ["loose"], work.faults())
    mesh.clear_geometry()
    empty()
    tools.run(*box("Box", [1, 1, 1], [0, 0, 0.5]))
    work = verify.Check("change the box")
    work.starts()
    points = [tuple(v.co) for v in bpy.data.objects["Box"].data.vertices]
    faces = [tuple(reversed(p.vertices)) for p in bpy.data.objects["Box"].data.polygons]
    bpy.data.objects["Box"].data.clear_geometry()
    bpy.data.objects["Box"].data.from_pydata([(x, y, z * 0.99) for x, y, z in points], [], faces)
    work.saw("run_command", {"command": "mesh.flip_normals", "object": "Box"}, "done", False, changes=True)
    check("one that is only inside out as well", "inward" in kinds(work.faults()), work.faults())


# -----------------------------------------------------------------------------
# The loop, with a stand-in for the model

class Scripted:
    """Gives the prepared answers, one for each turn: words, or steps to take."""
    name = "Stand-in"
    sees_images = False

    def __init__(self, *turns):
        self.turns = list(turns)
        self.heard = []

    def add_user(self, text):
        self.heard.append(text)

    def add_results(self, results):
        self.results = results

    def step(self):
        turn = self.turns.pop(0) if self.turns else "Done."
        if isinstance(turn, str):
            return providers.Reply(turn, [], stop="done")
        return providers.Reply("", [providers.Call("c{:d}".format(i), *step) for i, step in enumerate(turn)], stop="tools")


def request(text, *turns, checks=True, ask_first=False):
    state.data.update(assistant_check=checks, assistant_ask_first=ask_first)
    model = Scripted(*turns)
    session = agent.Session(model)
    session.ask(text)
    began = time.monotonic()
    while session.busy and time.monotonic() - began < 30:
        if session.status == "approval":
            session.approve(False)
        session.tick()
        time.sleep(0.005)
    return model, session


def the_loop():
    empty()
    raise_seat = [("update_object", {"name": "Seat", "location": [0, 0, 0.43]}),
                  ("update_object", {"name": "Back", "location": [0, 0.21, 0.65]})]
    model, session = request("make a chair", chair(seat=0.02, back=(0, 0.21, 0.23)), "I made a chair.", raise_seat, "The chair stands.")
    check("what is wrong goes back to the model", len(model.heard) == 3 and "lies at the feet" in model.heard[1], model.heard)
    check("it puts it right", abs(bpy.data.objects["Seat"].location.z - 0.43) < 1e-5)
    check("then compares with the request", "The request: \"make a chair\"" in model.heard[2] and "stands on Leg" in model.heard[2], model.heard[2:])
    check("the person is told", session.log[-1][0] == "action" and "put right: nothing found wrong" in session.log[-1][1], session.log[-4:])
    check("and it is over", session.status == "idle" and not session.restart)

    empty()
    model, session = request("make a chair", chair(seat=0.02), *["It is fine."] * 9)
    check("a model that puts nothing right does not go round for ever", len(model.heard) == 3 and not session.busy, len(model.heard))
    check("what is left is said to the person", "look at this yourself: Seat lies at the feet" in session.log[-1][1], session.log[-1])

    empty()
    wrong = [[("update_object", {"name": "Seat", "location": [0, 0, 0.03 + i / 1000]})] for i in range(20)]
    turns = [turn for step in wrong for turn in (step, "Now it is right.")]
    model, session = request("make a chair", chair(seat=0.02), "Done.", *turns)
    check("nor does one that keeps trying", len(model.heard) <= 1 + verify.ROUNDS + verify.REVIEWS and not session.busy, len(model.heard))

    empty()
    model, session = request("add a box", "I added a box.", [box("Box", [1, 1, 1], [0, 0, 0.5])], "I added a box.", "I added a box.")
    check("a claim without any work is noticed", "Nothing in the scene was changed" in model.heard[1] and "Box" in bpy.data.objects, model.heard)
    model, session = request("what is a modifier?", "It changes a shape without touching its points.")
    check("a question is only answered", len(model.heard) == 1 and session.log[-1][0] == "assistant", session.log)
    model, session = request("add a hat", "Which kind of hat would you like?")
    check("a question back is left to the person", len(model.heard) == 1 and session.log[-1][0] == "assistant", session.log)

    empty()
    model, session = request("add a box", [box("Box", [1, 1, 1], "nowhere")], "I added it.",
                             [box("Box", [1, 1, 1], [0, 0, 0.5])], "Now there is a box.", "Now there is a box.")
    check("a step that failed is tried another way", "these steps failed" in model.heard[1] and "Box" in bpy.data.objects, model.heard)
    check("without a claim that nothing changed", not any("Nothing in your scene" in text for _kind, text in session.log), session.log)

    empty()
    model, session = request("add a box", [box("Box", [1, 1, 1], [0, 0, 0.5])], "All right, I left it.", ask_first=True)
    check("a no from the person is a no", len(model.heard) == 1 and "Box" not in bpy.data.objects, model.heard)

    empty()
    model, session = request("make a chair", chair(seat=0.02), "Done.", checks=False)
    check("it can be switched off", len(model.heard) == 1 and session.log[-1] == ("assistant", "Done."), session.log[-2:])


def every_model_gets_them():
    """The guides and the check do not depend on where the model runs."""
    keep = assistant.make_provider, assistant.problem_before_sending, state.data["assistant_provider"]
    try:
        assistant.problem_before_sending = lambda: ""
        for choice in ("anthropic", "ollama", *getattr(providers, "SERVICES", ()), *(
                ("claude_code",) if hasattr(assistant, "claude_code") else ())):
            empty()
            assistant.reset()
            state.data.update(assistant_provider=choice, assistant_check=True, assistant_ask_first=False)
            model = Scripted([box("Box", [1, 1, 1], [0, 0, 0.5])], "I made it.", "ALL RIGHT")
            assistant.make_provider = lambda: model
            problem = assistant.send("make a wooden box")
            session = assistant.session()
            began = time.monotonic()
            while session.busy and time.monotonic() - began < 20:
                session.tick()
                time.sleep(0.005)
            check("with {:s}: the guide is sent with the request".format(choice), not problem and '<skill name="modeling">' in model.heard[0],
                  problem or model.heard[0][:200])
            check("with {:s}: the work is checked".format(choice), len(model.heard) == 2 and "Checked" in session.log[-1][1], session.log[-2:])
            check("with {:s}: its ALL RIGHT is not shown".format(choice), ("assistant", "ALL RIGHT") not in session.log, session.log[-3:])
    finally:
        assistant.reset()
        assistant.make_provider, assistant.problem_before_sending, state.data["assistant_provider"] = keep


def it_waits():
    empty()
    held = {"busy": True}
    real = agent.person_is_busy
    state.data.update(assistant_check=True, assistant_ask_first=False)
    model = Scripted([box("Box", [1, 1, 1], [0, 0, 0.5])], "Done.", "Done.")
    session = agent.Session(model)
    try:
        session.ask("add a box")
        began = time.monotonic()
        while session.busy and time.monotonic() - began < 2:
            agent.person_is_busy = lambda: held["busy"] and session.status == "checking"
            session.tick()
            time.sleep(0.005)
        check("it waits while the person is in the middle of something", session.status == "checking" and session.held, session.status)
        session.stop()
        check("and can be stopped then", not session.busy)
    finally:
        agent.person_is_busy = real


for part in (good_work, bad_work, pieces, stray_changes, movement, broken_shapes, the_loop, every_model_gets_them, it_waits):
    common.section(part)
common.finish()
