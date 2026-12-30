# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Figures, hair, skin, and the trades that look at finished work. No window needed."""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np

import common
from common import check
from ui_aratasi import desk, state
from ui_aratasi.assistant import agent, details, experts, person, providers, skills, tools, verify


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk.now().clear()
    desk.now().plan = None


def run(tool, /, **arguments):
    text, _image, failed = tools.run(tool, arguments)
    return text, failed


def strands(name):
    data = bpy.data.objects[name].data
    flat = np.empty(len(data.points) * 3, dtype=np.float32)
    data.points.foreach_get("position", flat)
    return flat.reshape(len(data.curves), -1, 3)


def figures():
    empty()
    began = time.monotonic()
    text, failed = run("add_person", kind='MAN', name="Omar", height=1.8, location=[1, 0, 0])
    took = time.monotonic() - began
    print("     a figure: {:.1f} s".format(took))
    body = bpy.data.objects["Omar"]
    check("a man as tall as asked for", not failed and abs(body.dimensions.z - 1.8) < 1e-3 and "all 4 values as expected" in text, text[-400:])
    points = np.empty(len(body.data.vertices) * 3, dtype=np.float32)
    body.data.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)
    check("standing on the floor", abs(points[:, 2].min()) < 1e-4)
    edges = np.empty(len(body.data.loops), dtype=np.int32)
    body.data.loops.foreach_get("edge_index", edges)
    check("one closed skin, each edge between two faces", (np.bincount(edges, minlength=len(body.data.edges)) == 2).all())
    check("made without broken faces", not body.data.validate())
    marks = {key: np.array(list(value)) for key, value in body[person.LANDMARKS].items()}
    off = {key: float(np.linalg.norm(points - place, axis=1).min()) for key, place in marks.items()
           if key in {"tip of the nose", "chin", "mouth", "ear", "cheek", "top of the head", "navel", "underside of the chin", "hairline", "tip of the middle finger"}}
    check("the landmarks lie on the skin", max(off.values()) < 0.014, off)
    check("and are told where they are in the scene", "- tip of the nose: [1.0," in text, text[:900])
    head = 1.8 - marks["underside of the chin"][2]
    check("seven and a half heads tall", 7.2 < 1.8 / head < 8.2, 1.8 / head)
    check("eyes halfway up the head", abs((marks["eye"][2] - marks["chin"][2]) / head - 0.5) < 0.06)
    check("fingers reach the middle of the thigh", 0.38 < marks["tip of the middle finger"][2] / 1.8 < 0.5)
    check("two eyes that go along", [o.name for o in body.children] == ["Omar left eye", "Omar right eye"])
    text, failed = run("add_person", kind='WOMAN', name="Asha", build='SLIM', location=[-1, 0, 0])
    check("a woman, without the height given", not failed and abs(bpy.data.objects["Asha"].dimensions.z - 1.63) < 1e-3, text[:200])
    text, failed = run("add_person", kind='MAN', name="Omar")
    check("no second one of the same name", failed and "already" in text, text)
    text, failed = run("add_person", kind='MAN', name="Small", height=0.9)
    check("adults only", failed and "adult" in text, text)


def hair():
    empty()
    run("add_person", kind='MAN', name="Omar", location=[1, 0, 0])
    text, failed = run("add_hair", name="Omar", kind='SCALP', count=20000, length=0.06, color="#3A2418")
    all_ = strands("Omar scalp")
    long = np.linalg.norm(np.diff(all_, axis=1), axis=2).sum(axis=1)
    check("single strands, as many as asked for", not failed and len(all_) == 20000 and "all 2 values as expected" in text, text)
    check("each as long as asked for, or a little shorter", 0.044 < long.min() and long.max() < 0.0601, (float(np.median(long)), float(long.max())))
    check("rooted on the head", all_[:, 0, 2].min() > 1.55 and np.abs(all_[:, 0, 0]).max() < 0.1)
    face = (all_[:, 0, 1] < -0.08) & (all_[:, 0, 2] < 1.69)
    check("not on the face", face.sum() == 0, int(face.sum()))
    widths = np.empty(len(bpy.data.objects["Omar scalp"].data.points), dtype=np.float32)
    bpy.data.objects["Omar scalp"].data.attributes["radius"].data.foreach_get("value", widths)
    check("as thin as real hair", 0.00002 < widths.max() < 0.00006, float(widths.max()))
    for kind, low, high in (('EYEBROWS', 1.65, 1.68), ('LASHES', 1.62, 1.665), ('STUBBLE', 1.5, 1.66), ('BEARD', 1.5, 1.66)):
        text, failed = run("add_hair", name="Omar", kind=kind)
        root = strands("Omar " + kind.lower())[:, 0] if not failed else np.zeros((1, 3))
        check("{:s} in their place".format(kind.lower()), not failed and root[:, 2].min() > low and root[:, 2].max() < high and
              np.abs(root[:, 0]).max() < 0.09, (text[:200], root.min(axis=0), root.max(axis=0)))
    before = len(bpy.data.objects)
    text, _failed = run("add_hair", name="Omar", kind='SCALP', count=5000)
    check("again replaces it", "replaced" in text and len(bpy.data.objects) == before and len(strands("Omar scalp")) == 5000, text)
    run("update_object", name="Omar", move_by=[0, 2, 0])
    bpy.context.view_layer.update()
    check("hair goes along with the head", abs(bpy.data.objects["Omar scalp"].matrix_world.translation.y - 2) < 1e-5)

    run("add_object", shape="SPHERE", name="Ball", size=[1, 1, 1], location=[4, 0, 0.5])
    text, failed = run("add_hair", name="Ball", kind='SCALP')
    check("a ball has no scalp", failed and "around" in text, text)
    text, failed = run("add_hair", name="Ball", kind='FUR', count=3000, above=0.5)
    world = strands("Ball fur")[:, 0] @ np.array(bpy.data.objects["Ball"].matrix_world.to_3x3()).T + np.array(bpy.data.objects["Ball"].matrix_world.translation)
    check("but may have fur on its upper half", not failed and world[:, 2].min() > 0.44, text)
    text, failed = run("add_hair", name="Ball", kind='FUR', color="brown")
    check("a wrong colour is told", failed and "RRGGBB" in text, text)


def skin():
    empty()
    run("add_person", kind='WOMAN', name="Asha")
    marks = {key: list(value) for key, value in bpy.data.objects["Asha"][person.LANDMARKS].items()}
    text, failed = run("add_skin", name="Asha", color="#8A5A3C", marks=[
        {"kind": 'PIMPLE', "at": marks["cheek"], "size": 0.003}, {"kind": 'FRECKLE', "at": marks["tip of the nose"], "count": 8, "spread": 0.03}])
    material = bpy.data.objects["Asha"].material_slots[0].material
    known = json.loads(material[details._SKIN])["marks"]
    check("a pimple and freckles", not failed and [m[0] for m in known].count('FRECKLE') == 8 and known[0][0] == 'PIMPLE', text)
    check("at real size, in millimetres", "pimple 3 mm across" in text, text)
    spots = [n for n in material.node_tree.nodes if n.type == 'GROUP']
    check("each is there on the skin", len(spots) == 9 and abs(spots[0].inputs["Radius"].default_value - 0.0015) < 1e-6)
    text, failed = run("add_skin", name="Asha", oiliness=0.8, marks=[{"kind": 'MOLE', "at": marks["chin"]}])
    check("changing it keeps what was there", len(json.loads(material[details._SKIN])["marks"]) == 10 and
          len(bpy.data.objects["Asha"].material_slots) == 1, text)
    text, failed = run("add_skin", name="Asha", marks=[{"kind": 'MOLE', "at": [0, 0, 5]}])
    check("a mark in the air is refused", failed and "not on the skin" in text, text)
    text, failed = run("add_skin", name="Asha", clear_marks=True)
    check("they can be taken off", not json.loads(material[details._SKIN])["marks"])


class Scripted:
    name = "Stand-in"

    def __init__(self, sees, *turns):
        self.sees_images, self.turns, self.heard = sees, list(turns), []

    def add_user(self, text):
        self.heard.append(text)

    def add_results(self, results):
        self.results = [r.text for r in results]

    def step(self):
        turn = self.turns.pop(0) if self.turns else "ALL RIGHT"
        if isinstance(turn, str):
            return providers.Reply(turn, [], stop="done")
        return providers.Reply("", [providers.Call("c{:d}".format(i), *step) for i, step in enumerate(turn)], stop="tools")


def work(request, *turns, sees=False):
    empty()
    state.data.update(assistant_check=True, assistant_ask_first=False)
    session = agent.Session(Scripted(sees, *turns))
    session.ask(request)
    began = time.monotonic()
    while session.busy and time.monotonic() - began < 60:
        session.tick()
        time.sleep(0.002)
    return session, [text for kind, text in session.log if kind == "action"]


def trades():
    state.data["assistant_style"] = 'REALISTIC'
    names = [key for key, _name, _task in experts.for_request("make a realistic portrait of an old man", made=True)]
    check("a portrait calls for several trades", names == ["anatomist", "skin", "hair", "maker"], names)
    check("a box for none", not experts.for_request("add a box", made=True))
    check("nor a small change", not experts.for_request("make the man 2 cm taller", made=False))
    chosen = [s.key for s in skills.choose("make a man with a beard", "MODEL")]
    check("the guide for people goes along", chosen[:1] == ["people"], chosen)

    plan = ("plan", {"parts": [{"name": "Omar", "size": [0, 0, 1.75], "bottom": 0, "details": ["a pimple on the chin"]}]})
    began = time.monotonic()
    session, said = work(
        "make a man", [plan, ("add_person", {"kind": 'MAN', "name": "Omar"})],
        [("add_hair", {"name": "Omar", "kind": 'SCALP', "count": 8000}), ("add_hair", {"name": "Omar", "kind": 'EYEBROWS'}), ("add_skin", {"name": "Omar"})],
        "A man.", "ALL RIGHT", "ALL RIGHT", [("add_skin", {"name": "Omar", "marks": [{"kind": 'PIMPLE', "at": [0, -0.095, 1.535]}]})], "With a pimple now.", sees=True)
    print("     a man, looked at by three trades: {:.1f} s".format(time.monotonic() - began))
    check("each looks once", [line for line in said if line.startswith("Looking at it again")] == [
        "Looking at it again as an anatomist", "Looking at it again as a skin artist", "Looking at it again as a hair artist"], said)
    check("with the planned details before it", any("Omar: a pimple on the chin" in text for text in session.provider.heard))
    check("a figure with eyes and hair raises no false alarm", said[-1].startswith("Checked: nothing found wrong"), said[-3:])
    session, said = work("make a man", [("add_person", {"kind": 'MAN', "name": "Ben"})], "A man.", [("add_skin", {"name": "Ben"})], "With skin now.", sees=False)
    check("one without skin is noticed, with what helps", any("No material on Ben" in text and "add_skin for the figure" in text for text in session.provider.heard), session.provider.heard[1:3])
    session, said = work("make a man", [plan, ("add_person", {"kind": 'MAN', "name": "Omar"})], "A man.")
    check("a model that cannot see is only asked for what it planned", [line for line in said if "again as" in line] == [
        "Looking at it again as the one who planned it"] and "change nothing else" in session.provider.heard[-1], said)
    state.data["assistant_experts"] = False
    _session, said = work("make a man", [("add_person", {"kind": 'MAN', "name": "Omar"})], "A man.")
    state.data["assistant_experts"] = True
    check("they can be switched off", not any("again as" in line for line in said), said)
    check("and a check of a figure is quick", _quick(), "")


def _quick():
    began = time.monotonic()
    one = verify.Check("make a man")
    one.starts()
    one.faults()
    one.facts()
    took = time.monotonic() - began
    print("     checking a scene with a figure: {:.2f} s".format(took))
    return took < 3


for part in (figures, hair, skin, trades):
    common.section(part)
common.finish()
