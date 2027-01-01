# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Several conversations at once in one scene, and several attached files. Needs ``run.ps1 ... -Window``.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from common import check
from studio_driver import OUT, center, click, has, io, run, shot, until


class Slow:
    """A model that takes its time over each turn."""
    sees_images = False

    def __init__(self, *turns, pause=0.35, after=None):
        self.turns, self.pause, self.heard, self.results = list(turns), pause, [], []
        self.after, self.taken = after or {}, 0  # Turn number: what has to be so before it is given.

    def add_user(self, text):
        self.heard.append(text)

    def add_results(self, results):
        self.results += [r.text for r in results]

    def step(self):
        from ui_aratasi.assistant import providers
        time.sleep(self.pause)
        latest = time.time() + 15
        while self.taken in self.after and not self.after[self.taken]() and time.time() < latest:
            time.sleep(0.02)
        self.taken += 1
        turn = self.turns.pop(0) if self.turns else "ALL RIGHT"
        if isinstance(turn, str):
            return providers.Reply(turn)
        return providers.Reply("", [providers.Call("c{:d}".format(len(self.turns)), *turn)], "tools")


def box(name, x):
    return "add_object", {"shape": "CUBE", "name": name, "size": [1, 1, 1], "location": [x, 0, 0.5]}


def steps():
    from ui_aratasi import assistant, state
    from ui_aratasi.assistant import attach
    from ui_aratasi.studio import canvas, shell, talk
    state.data.update(assistant_ask_first=False, assistant_check=True, assistant_provider="anthropic")
    yield from until(lambda: shell.place() == 'SCENE' or has("talk.prompt"), 5)
    models = {
        "chair": Slow(box("Chair", 0), ("select_mesh", {"name": "Chair", "facing": "+Z"}), ("move_vertices", {"name": "Chair", "by": [0, 0, 0.5]}),
                      ("update_object", {"name": "Lamp", "move_by": [0, 3, 0]}), ("undo", {"steps": 1}), "The chair is ready.",
                      # The lamp is touched while the other works on it. The chair is ready first, with its parts still open.
                      after={3: lambda: len(models["lamp"].results) > 0, 4: lambda: len(models["lamp"].results) > 3}),
        "lamp": Slow(box("Lamp", 3), ("sculpt", {"name": "Lamp", "brush": "Draw", "strokes": [[[3, -0.5, 0.5], [3, -0.5, 0.7]]], "radius": 0.2}),
                     ("update_object", {"name": "Lamp", "move_by": [0, 1, 0]}), ("animate", {"name": "Lamp", "motion": "SPIN"}), "The lamp is ready.",
                     after={4: lambda: not first.busy}),
        "third": Slow("Hello.")}
    order = iter(models.values())
    assistant.problem_before_sending = lambda choice=None: ""
    assistant.make_provider = lambda: next(order)

    # Files are attached before anything was said, and belong to the conversation that begins with them.
    paths = []
    for name, text in (("notes about the chair.txt", "oak"), ("sizes.csv", "a,b"), ("third file.md", "x")):
        paths.append(os.path.join(OUT, name))
        with open(paths[-1], "w", encoding="utf-8") as handle:
            handle.write(text)
    bpy.ops.aratasi.assistant_reference(directory=OUT, files=[{"name": os.path.basename(p)} for p in paths])
    yield 0.3
    check("several files are attached at once", len(attach.all_of(assistant.workplace())) == 3 and has("talk.file0") and has("talk.file2"))
    yield from click("talk.file2")
    yield 0.3
    check("one can be taken away", len(attach.all_of(assistant.workplace())) == 2 and not has("talk.file2"))
    shot("crew_attached")
    check("no tabs before the first conversation", not has("talk.tab0"))

    talk.ask(bpy.context, "Build a chair after my notes")
    first = assistant.session()
    yield 0.2
    check("they went with the request", "1. notes about the chair.txt" in models["chair"].heard[0] and len(first.desk.references) == 2)
    check("a conversation at work leaves room for another", has("talk.new") and has("talk.tab0"))
    yield from click("talk.new")
    yield 0.2
    check("a new one is empty", assistant.session() is None and has("talk.tab1") and not has("talk.file0"))
    talk.ask(bpy.context, "Make a lamp that spins")
    second = assistant.session()
    yield 0.3
    check("both work at the same time", first.busy and second.busy and first is not second)
    shot("crew_two")
    yield from click("talk.tab0")
    yield 0.2
    check("a tab brings the other into view", assistant.session() is first and has("talk.file0"))
    yield from until(lambda: not first.busy and not second.busy, 40)
    yield 0.3
    chair, lamp = bpy.data.objects.get("Chair"), bpy.data.objects.get("Lamp")
    check("each finished its work", chair is not None and lamp is not None and abs(chair.dimensions.z - 1.5) < 1e-3 and
          lamp.animation_data is not None, (first.log[-4:], second.log[-4:]))
    held = [t for t in models["chair"].results if "being worked on by the other assistant" in t]
    check("what each opened is closed, though the other worked in between", bpy.context.mode == 'OBJECT', bpy.context.mode)
    check("one did not touch the other's thing", len(held) == 1 and "Make a lamp" in held[0], models["chair"].results)
    check("undo takes back nothing of the other's", abs(lamp.location.y - 1) < 1e-3 or not second.desk.busy and lamp.location.y > 0.9, lamp.location.y)
    check("neither was blamed for the other", first.log[-1][1].startswith("Checked") and "Lamp" not in first.log[-1][1] and
          "Chair" not in second.log[-1][1], (first.log[-1], second.log[-1]))
    shot("crew_done")
    yield from click("talk.tab1")
    yield 0.2
    yield from click("talk.forget")
    yield 0.2
    check("one can be closed, the other stays", assistant.conversations() == [first] and assistant.session() is first)
    check("what it made stays", "Lamp" in bpy.data.objects)

    yield from click("talk.new")
    talk.ask(bpy.context, "Hello")
    for _ in range(assistant.MOST_AT_ONCE - 2):
        assistant.show(None)
        assistant._crew.append(type(first)(Slow()))
    assistant.show(None)
    check("not without end", "Close one" in assistant.send("One more"))
    yield 0.3
    shot("crew_many")

    # What repeats itself, and what was done on the way, takes one line that can be opened.
    assistant.show(first)
    first.log[:] = [("you", "Make a man")] + [("action", "Growing hair on Man")] * 4 + [
        ("action", "Sculpting on Man"), ("error", "That brush is not known"), ("action", "Working on the skin of Man"),
        ("assistant", "I made the man. " * 40), ("action", "Checking the work"), ("assistant", "The man is ready."),
        ("action", "Checked against what you asked for. All right.")]
    canvas.redraw()
    yield 0.3
    shot("crew_folded")
    check("the way to an answer is one line", has("talk.fold1") and has("talk.more8") and not has("talk.fold9"))
    before = io().zone("talk.fold1").box
    yield from click("talk.fold1")
    yield 0.3
    shot("crew_unfolded")
    after = io().zone("talk.fold1").box
    check("it opens where it is", abs(before[1] - after[1]) < 2 and io().zone("talk.more8").box[1] < before[1] - 60, (before, after))
    yield from click("talk.more8")
    yield 0.3
    shot("crew_all")
    check("a long answer can be read in full", io().zone("talk.more8") is not None or not io().scrolls["talk:end"])
    yield from click("talk.fold1")
    yield 0.2
    check("and closes again", 1 not in talk._opened[first] and 8 in talk._opened[first], talk._opened[first])

    # Everything an answer did can be taken back at once, and brought back.
    assistant.show(None)
    assistant.reset_all()
    heard = Slow(box("Left", -4), box("Right", 4), ("update_object", {"name": "Lamp", "move_by": [0, 0, 1]}), ("select_mesh", {"name": "Right", "facing": "+Z"}), ("get_scene", {}), "Two boxes.", "Again.", pause=0.1)
    assistant.make_provider = lambda: heard
    height = lamp_at = bpy.data.objects["Lamp"].location.z
    talk.ask(bpy.context, "Put a box on each side")
    yield from until(lambda: assistant.session() is not None and not assistant.session().busy, 15)
    yield 0.4
    shot("crew_back")
    check("what was opened for the work is closed at the end", bpy.context.mode == 'OBJECT', bpy.context.mode)
    names = lambda: {"Left", "Right"} & {o.name for o in bpy.context.scene.objects}
    check("what was done can be taken back at once", has("talk.back") and names() == {"Left", "Right"}, names())
    yield from click("talk.back")
    yield 0.4
    height = bpy.data.objects["Lamp"].location.z
    shot("crew_taken")
    check("one click takes all of it back", not names() and abs(height - lamp_at) < 1e-4 and has("talk.back"), (names(), height, lamp_at))
    yield from click("talk.back")
    yield 0.4
    check("and another brings it back", names() == {"Left", "Right"} and abs(bpy.data.objects["Lamp"].location.z - lamp_at - 1) < 1e-4, names())
    yield from click("undo")
    yield 0.4
    check("after a step back by hand it is not offered, since it would take too much", not has("talk.back") and names() == {"Left", "Right"}, names())
    yield from click("redo")
    yield 0.4
    check("nor is it after that", not has("talk.back"))
    talk.ask(bpy.context, "Once more")
    yield from until(lambda: not assistant.session().busy, 10)
    check("an answer that changed nothing has nothing to take back", not has("talk.back") and "took back" not in heard.heard[-1], heard.heard[-1:])

    # A long answer too, however few steps the person keeps.
    from ui_aratasi.assistant import agent
    edit = bpy.context.preferences.edit
    usual, edit.undo_steps = edit.undo_steps, 8
    many = [("update_object", {"name": "Lamp", "move_by": [0, 0, 0.1]}) for _ in range(30)]
    assistant.show(None)
    assistant.reset_all()
    assistant.make_provider = lambda: Slow(*many, "Thirty steps.", "Checked.", *many[:12], "Twelve.", "Checked.", pause=0.02)
    lamp_at = bpy.data.objects["Lamp"].location.z
    talk.ask(bpy.context, "Raise the lamp bit by bit")
    yield from until(lambda: assistant.session() is not None and not assistant.session().busy, 40)
    yield 0.4
    check("a long answer can be taken back as well", has("talk.back") and abs(bpy.data.objects["Lamp"].location.z - lamp_at - 3) < 1e-3, bpy.data.objects["Lamp"].location.z - lamp_at)
    check("and the person's own number of steps is left as it was", edit.undo_steps == 8, edit.undo_steps)
    yield from click("talk.back")
    yield 0.4
    check("one click takes back all thirty steps", abs(bpy.data.objects["Lamp"].location.z - lamp_at) < 1e-4, bpy.data.objects["Lamp"].location.z - lamp_at)
    check("and leaves no mark in the scene", not [key for key in bpy.context.scene.keys() if "state" in key], list(bpy.context.scene.keys()))
    # What is no longer all there is not taken back by half.
    agent._ROOM = 6
    talk.ask(bpy.context, "Raise it again")
    yield from until(lambda: not assistant.session().busy, 30)
    agent._ROOM = 256
    yield 0.4
    up = bpy.data.objects["Lamp"].location.z - lamp_at
    session = assistant.session()
    check("it is not offered when the oldest steps are gone", abs(up - 1.2) < 1e-3 and not has("talk.back") and not session.whole, up)
    session.whole = True  # As if the memory had been full, which nothing tells.
    session.undo_steps = [('OBJECT', 1, "")] * 12
    session.mark_before = "gone"
    done = session.take_back()
    check("and nothing is taken back by half", not done and abs(bpy.data.objects["Lamp"].location.z - lamp_at - 1.2) < 1e-3 and "too much" in session.log[-1][1],
          (done, bpy.data.objects["Lamp"].location.z - lamp_at, session.log[-1]))
    edit.undo_steps = usual

    # Auto mode: always in sight, offered where a question waits, and set in the sheet.
    script = "import bpy\nbpy.context.scene['marked'] = 1"
    assistant.show(None)
    assistant.reset_all()
    assistant.make_provider = lambda: Slow(("run_python", {"code": script, "why": "Mark the scene"}), "Done.")
    yield 0.2
    check("the switch for auto mode is in sight, and off", has("talk.auto") and assistant.asking() == 'MATTERS')
    talk.ask(bpy.context, "Mark it")
    yield from until(lambda: has("question.auto"), 5)
    shot("crew_question")
    check("a question offers it", has("question.auto") and has("question.yes") and "marked" not in bpy.context.scene)
    yield from click("question.auto")
    yield from until(lambda: not assistant.session().busy, 8)
    check("then it goes ahead", bpy.context.scene.get("marked") == 1 and assistant.asking() == 'AUTO')
    yield 0.3
    shot("crew_auto")
    assistant.reset_all()
    assistant.make_provider = lambda: Slow(("add_object", {"shape": "CUBE", "name": "Hall", "size": [30, 20, 9], "location": [0, 0, 4.5]}),
                                           ("get_scene", {}), ("get_scene", {}), "A hall.", pause=1.2)
    from ui_aratasi.studio import work
    far = work.view().region_3d.view_distance
    talk.ask(bpy.context, "Build a hall")
    yield from until(lambda: assistant.session() is not None and not assistant.session().busy, 15)
    yield 1.2
    shot("crew_hall")
    check("the view steps back for something large", work.view().region_3d.view_distance > max(40, 2 * far), (far, work.view().region_3d.view_distance))
    yield from click("talk.auto")
    yield 0.2
    check("one click ends it", assistant.asking() == 'MATTERS')
    yield from click("talk.setup")
    yield 0.4
    shot("crew_when")
    yield from click("talk.more")
    yield 0.4
    yield from click("talk.asks.EVERY")
    check("the sheet has all three", assistant.asking() == 'EVERY' and has("talk.asks.AUTO") and has("talk.asks.MATTERS"))
    yield from click("talk.asks.MATTERS")
    check("and goes back", assistant.asking() == 'MATTERS')
    io().close()
    bpy.ops.wm.read_homefile()
    yield 0.6
    check("another file ends them all", not assistant.conversations())


run(steps)
