"""
How experts go about a request: the way that is sent with it, and the guides that come with a tool when it is taken up.
No window and no real model needed.
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check, section

from ui_aratasi import state
from ui_aratasi.assistant import agent, providers, skills, tools, ways


def keys(request, there=False):
    return [way.key for way in ways.choose(request, there)]


def every_way():
    known = ways.known()
    check("there is a way for every kind of work", set(known) == {
        "thing", "vehicle", "figure", "creature", "room", "place", "sculpture", "film", "movement", "picture", "surface", "graphics", "change"}, list(known))
    for key, way in known.items():
        check("way {:s} is complete and short".format(key), way.words and way.guides and 500 < len(way.text) < 2000, len(way.text))
        steps = [int(number) for number in re.findall(r"(?m)^(\d+)\. ", way.text)]
        check("way {:s} has its steps in order".format(key), steps == list(range(1, len(steps) + 1)) and len(steps) >= 6, steps)
    named = {name for way in known.values() for name in way.guides}
    alone = {"printing", "clean_meshes", "rigging"}  # Asked for by their own words.
    check("every guide belongs to a way", set(skills.known()) - named <= alone, set(skills.known()) - named - alone)


def every_guide():
    for key, skill in skills.known().items():
        check("guide {:s} names tools that exist".format(key), all(entry.split()[0] in tools._BY_NAME for entry in skill.tools), skill.tools)


def something_new():
    for request, expected in (
            ("make a wooden chair", ["thing"]), ("make a car", ["vehicle"]), ("make a kitchen", ["room"]), ("make a man", ["figure"]),
            ("a kitchen table with four chairs", ["thing"]), ("a red sports car on a wet street at night", ["vehicle"]),
            ("make a horse statue", ["sculpture"]), ("sculpt a dragon", ["creature"]), ("sculpt something beautiful", ["sculpture"]),
            ("make a short film about a lost robot", ["film"]), ("a man walking in the rain", ["figure", "movement"]),
            ("make a car and let it drive over a hill", ["vehicle", "movement"]), ("make a logo for my bakery", ["graphics"]),
            ("a photo of a perfume bottle", ["thing", "picture"]), ("build a small house by a lake", ["place"]), ("make 3 trees", ["place"]),
            ("make me a realistic lion", ["creature"]), ("Please make me an old man with a beard", ["figure"])):
        check("way for: " + request, keys(request) == expected, keys(request))


def something_there():
    for request, expected in (
            ("make the chair a bit higher", ["change"]), ("make it wooden", ["surface"]), ("move the lamp to the left", ["change"]),
            ("animate the car", ["movement"]), ("let the man walk to the door", ["movement"]), ("make the nose slightly smaller", ["change"]),
            ("make @Chair longer by 5 cm", ["change"]), ("render it", ["picture"]), ("paint the walls green", ["surface"]),
            ("add a lamp on the table", ["thing"]), ("put a cat on the sofa", ["creature"]), ("make it look old and rusty", ["surface"]),
            ("make a video of it for instagram", ["film"]), ("what is the size of the table?", []), ("yes", [])):
        check("way with something there: " + request, keys(request, True) == expected, keys(request, True))


def what_is_sent():
    words, sent = ways.note("make a car in a city")
    check("the way goes along", '<way name="a vehicle or machine">' in words and sent == ["way_vehicle"], sent)
    check("and the other parts are named", "way_place" in words, words[:400])
    check("only once in a conversation", ways.note("make a car", sent) == ("", []), ways.note("make a car", sent))
    words, sent = ways.note("nitengenezee kiti cha mbao")
    check("in a language it does not know, the model chooses", "way_thing" in words and "way_film" in words and len(words) < 900 and not sent, words)
    check("but not again and again", ways.note("nitengenezee kiti kingine", ["way_thing"]) == ("", []))
    check("nor for a word or a question", ways.note("ndiyo") == ways.note("what can you do for me?") == ("", []))
    text, _image, failed = tools.run("read_skill", {"skill": "way_film"})
    check("the tool reads a way", not failed and "Story" in text, text[:80])


def at_hand():
    for tool, given, request, expected in (
            ("sculpt", {}, "make a stone", "sculpting"), ("sculpt", {}, "sculpt a dragon", "creatures"), ("sculpt", {}, "an old man's face", "faces"),
            ("film", {}, "make a chair", "filming"), ("film", {}, "a low angle shot with a wide lens", "camera_craft"), ("act", {"kind": "WALK"}, "a man", "walking"),
            ("act", {"kind": "SIT"}, "a man", "acting"), ("run_command", {"command": "uv.unwrap"}, "a box", "clean_meshes"), ("run_command", {"command": "mesh.inset"}, "a box", None),
            ("simulate", {"kind": "CLOTH"}, "a table", "clothes"), ("simulate", {"kind": "FALL"}, "a table", "nature"), ("repeat", {"how": "SCATTER"}, "x", "set_dressing"),
            ("repeat", {"how": "FACE"}, "x", "structures"), ("travel", {}, "a car", "machines_moving"), ("travel", {}, "a horse", "creatures_moving"),
            ("add_hair", {}, "x", "hair_and_fur"), ("edit_part", {}, "x", "exact_changes"), ("set_lighting", {}, "x", "lighting"), ("add_light", {}, "x", "product_light"),
            ("create_mesh", {}, "x", "modeling"), ("get_scene", {}, "x", None)):
        found = skills.at_hand(tool, given, request)
        check("guide with {:s} {!s} for {!r}".format(tool, given, request), (found.key if found else None) == expected, found and found.key)
    check("not one it has", skills.at_hand("sculpt", {}, "make a stone", {"sculpting"}) is None)
    found = skills.at_hand("sculpt", {}, "an old man's face", {"faces"})
    check("then the next, if it is about that", found and found.key in ("sculpting", "anatomy"), found and found.key)


class Model:
    """Takes up tools one after the other and notes what it is told."""
    sees_images = False

    def __init__(self, *calls):
        self.calls, self.heard, self.results = list(calls), [], []

    def add_user(self, text, *_pictures):
        self.heard.append(text)

    def add_results(self, results):
        self.results += [result.text for result in results]

    def step(self):
        if not self.calls:
            return providers.Reply("Done.")
        name, given = self.calls.pop(0)
        return providers.Reply(calls=[providers.Call("c{:d}".format(len(self.calls)), name, given)], stop="tools")


def run(session, request, note=""):
    session.ask(request, note=note)
    for _ in range(2000):
        if not session.busy:
            break
        session.tick()
        time.sleep(0.002)
    check("it came to an end: " + request, not session.busy, session.status)


def with_tools():
    cube = ("add_object", {"shape": "CUBE", "name": "Stone", "size": [1, 1, 1], "location": [0, 0, 0.5]})
    bevel = ("add_modifier", {"name": "Stone", "kind": "BEVEL", "amount": 0.01})
    cut = ("edit_part", {"name": "Stone", "do": "PUSH", "facing": "+Z", "amount": 0.01})
    model = Model(cube, bevel, cut, cut, ("read_skill", {"skill": "lighting"}), ("set_lighting", {"preset": "SOFT"}), ("edit_part", {"name": "Nobody", "do": "PUSH", "facing": "+Z", "amount": 0.01}))
    session = agent.Session(model)
    run(session, "a stone")
    told = [re.findall(r'<skill name="(\w+)">', text) for text in model.results]
    check("the first use brings the guide", told[0] == ["modeling"] and told[2] == ["exact_changes"], told)
    check("the second does not", told[1] == [] and told[3] == [], told)
    check("one that was read does not come again", told[5] == [], told)
    check("a mistake brings none", told[6] == [], told)
    check("the person sees which guides are used", any("exact changes" in text for _kind, text in session.log), session.log)
    model.calls = [("add_object", {"shape": "CUBE", "name": "Stone 2"}), cut]
    run(session, "another stone")
    check("nor in the next request", not any("<skill" in text for text in model.results[7:]), model.results[7:])
    model = Model(cube, cut, ("set_lighting", {"preset": "SOFT"}))
    session = agent.Session(model)
    session.most_guides = 1
    run(session, "a stone")
    check("a small model gets fewer", sum("<skill" in text for text in model.results) == 1, [text[-60:] for text in model.results])


state.data["assistant_auto"] = True
for function in (every_way, every_guide, something_new, something_there, what_is_sent, at_hand, with_tools):
    section(function)
common.finish()
