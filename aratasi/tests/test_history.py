# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Conversations that are kept, taken up again and looked through, and the notes kept from one to the next."""

import os
import sys
import time

import bpy

sys.path.append(os.path.dirname(__file__))
import common  # noqa: E402
from common import check, section  # noqa: E402

from ui_aratasi import assistant, state  # noqa: E402
from ui_aratasi.assistant import agent, journal, providers, tools  # noqa: E402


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


def drive(session, until=lambda session: False):
    began = time.monotonic()
    while session.busy and not until(session) and time.monotonic() - began < 30:
        if session.status == "approval":
            session.approve(False)
        session.tick()
        time.sleep(0.005)


def refusal(name, arguments):
    """What a refused call says, or an empty string if it ran."""
    text, _image, is_error = tools.run(name, arguments)
    return text if is_error else ""


def fresh():
    bpy.ops.wm.read_factory_settings()
    assistant.reset_all()
    journal.forget_all()
    state.data.update(assistant_provider="anthropic", assistant_check=False, assistant_ask_first=False,
                      assistant_keep_history=True)


def conversation(text, *turns, title="", gate=None):
    model = Scripted(*turns)
    session = agent.Session(model, gate=gate)
    session.desk.title = title or text[:40]
    assistant._crew.append(session)
    assistant.show(session)
    check("accepts: " + text[:30], session.ask(text))
    return model, session


def kept_and_taken_up():
    fresh()
    model, session = conversation("make a red ball", [("add_object", {"shape": "SPHERE", "name": "Ball"})], "A red ball stands there.")
    drive(session)
    one = journal.read(session.id)
    check("written down", one is not None and ["you", "make a red ball"] in one["entries"] and not one["unfinished"], one)
    check("with what was done", any(kind == "action" for kind, _text in one["entries"]))

    # Cut off in the middle, as when aratasi ends.
    model.turns[:] = [[("add_object", {"shape": "CUBE", "name": "Box"}), ("add_object", {"shape": "CONE", "name": "Hat"})]]
    session.ask("now a box with a hat")
    check("while at work it is marked unfinished", journal.read(session.id)["unfinished"])
    drive(session, until=lambda s: "Box" in bpy.data.objects)
    check("one step done, one not", "Box" in bpy.data.objects and "Hat" not in bpy.data.objects)
    assistant.reset_all()
    one = journal.read(session.id)
    check("closing aratasi leaves it unfinished", one["unfinished"] and one["request"] == "now a box with a hat", one)

    check("taken up again", assistant.resume(session.id) == "")
    again = assistant.session()
    check("with all that was said", again.id == session.id and ("you", "make a red ball") in again.log, again.log)
    check("known to be cut off", again.cut_off and again.busy is False)
    check("taking it up twice shows the same one", assistant.resume(session.id) == "" and assistant.session() is again)
    model = again.provider = Scripted("I finished it.")
    again.gate = None
    again.ask(assistant.GO_ON)
    drive(again)
    heard = model.heard[0]
    check("the model is told what went before", "<earlier_conversation>" in heard and "make a red ball" in heard and
          "cut off while working on" in heard and "now a box with a hat" in heard, heard)
    check("and only once", heard.count("<earlier_conversation>") == 1 and not again.recap)
    check("it is no longer cut off", not again.cut_off and not journal.read(session.id)["unfinished"])
    again.ask("thanks")
    drive(again)
    check("later requests are not sent it again", "<earlier_conversation>" not in model.heard[1], model.heard[1])


def looked_through():
    fresh()
    _model, first = conversation("build a wooden bench by the lake", "Built.")
    drive(first)
    assistant.show(None)
    _model, second = conversation("light it for sunset", "Lit.")
    drive(second)
    listing = tools.run("history", {"action": "LIST"})[0]
    check("listed", first.id in listing and "wooden bench" in listing, listing)
    found = tools.run("history", {"action": "SEARCH", "text": "BENCH lake"})[0]
    check("searched by words", first.id in found and second.id not in found, found)
    read = tools.run("history", {"action": "READ", "id": first.id})[0]
    check("read", "Person asked: build a wooden bench" in read and "You said: Built." in read, read)
    for bad in ("../../aratasi", "nothing"):
        said = refusal("history", {"action": "READ", "id": bad})
        check("an id that is none is refused: " + bad, "no kept conversation" in said, said)

    # A long conversation is told in short.
    long = {"id": "x", "updated": time.time(), "unfinished": False,
            "entries": [pair for n in range(300) for pair in (["you", "request {:d} ".format(n) + "word " * 200],
                                                              ["action", "Adding thing"], ["assistant", "answer " * 300])]}
    told = journal.account(long)
    check("a long one is told in short", len(told) < 8000 and "request 299" in told and "left out" in told, len(told))
    pages = journal.transcript(long)
    check("and read a page at a time", len(pages) < 6500 and "offset" in pages, len(pages))


def notes():
    fresh()
    said = tools.run("remember", {"note": "Likes warm evening light", "about": "PERSON"})[0]
    check("noted", said.startswith("noted") and journal.notes() == [("PERSON", "Likes warm evening light")], said)
    tools.run("remember", {"note": "likes WARM evening light", "about": "PERSON"})
    check("not twice", len(journal.notes()) == 1)
    for secret in ("my password is hunter2", "api key sk-abcdefgh12345678", "token AKIAabcdefghij0123456789ABCDEFGHIJKL"):
        said = refusal("remember", {"note": secret})
        check("a secret is not kept: " + secret[:8], said and len(journal.notes()) == 1, said)
    check("an object's long name is no secret", not refusal("remember", {"note": "Bathroom_Wall_Tile_Material_Copy_001 is the tile"}))
    tools.run("remember", {"forget": "Bathroom"})
    said = refusal("remember", {"note": "the lake is north", "about": "PROJECT"})
    check("a note about an unsaved project waits for its file", "no file yet" in said, said)
    path = os.path.join(common.out_folder(), "noted.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    tools.run("remember", {"note": "The lake is north", "about": "PROJECT"})
    check("kept for this project", ("PROJECT", "The lake is north") in journal.notes())

    model, session = conversation("hello", "Hi.")
    drive(session)
    check("the first request carries the notes", "Likes warm evening light" in model.heard[0] and "The lake is north" in model.heard[0],
          model.heard[0])
    check("the person sees that they were read", any("2 notes" in text for _kind, text in session.log), session.log)
    session.ask("again")
    drive(session)
    check("later ones do not", "Likes warm" not in model.heard[1])
    bpy.ops.wm.read_factory_settings()
    check("another project has only the person's", journal.notes() == [("PERSON", "Likes warm evening light")], journal.notes())
    check("forgotten by words", tools.run("remember", {"forget": "warm"})[0].startswith("forgotten") and not journal.notes())


def switched_off():
    fresh()
    state.data["assistant_keep_history"] = False
    model, session = conversation("keep nothing", "Done.")
    drive(session)
    check("nothing written", not journal.any_kept())
    for name, arguments in (("history", {"action": "LIST"}), ("remember", {"note": "x"})):
        said = refusal(name, arguments)
        check(name + " says it is switched off", "switched off" in said, said)
    state.data["assistant_keep_history"] = True


def forgotten():
    fresh()
    model, session = conversation("remember me", "Done.")
    drive(session)
    tools.run("remember", {"note": "a note"})
    check("something is kept", journal.any_kept() and journal.notes())
    bpy.ops.aratasi.assistant_forget_history('EXEC_DEFAULT')
    check("all of it forgotten", not journal.any_kept() and not journal.notes())
    check("asking for a forgotten one says so", assistant.resume("20200101-000000-abcdef") != "")


for test in (kept_and_taken_up, looked_through, notes, switched_off, forgotten):
    section(test)
assistant.reset_all()
journal.forget_all()
common.finish()
