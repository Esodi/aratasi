# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Figures, hair, skin, and the trades that look at finished work. No window needed."""

import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Vector

import common
from common import check
from ui_aratasi import desk, state
from ui_aratasi.assistant import agent, details, experts, face, folds, human, likeness, person, providers, skills, tools, verify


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
    from ui_aratasi.assistant import wardrobe
    check("two eyes that go along", sorted(o.name for o in body.children if wardrobe.TAG not in o) == ["Omar left eye", "Omar right eye"], [o.name for o in body.children])
    check("and clothes", len([o for o in body.children if wardrobe.TAG in o]) == 2, [o.name for o in body.children])
    text, failed = run("add_person", kind='WOMAN', name="Asha", build='SLIM', location=[-1, 0, 0])
    check("a woman, without the height given", not failed and abs(bpy.data.objects["Asha"].dimensions.z - 1.63) < 1e-3, text[:200])
    text, failed = run("add_person", kind='MAN', name="Omar")
    check("no second one of the same name", failed and "already" in text, text)
    text, failed = run("add_person", kind='MAN', name="Small", height=0.9)
    check("adults only", failed and "adult" in text, text)


def mannequin():
    """The body is that of a dress maker's dummy, for every build and age."""
    kept = human.pack()
    bust, most = kept.of(("breast",))[:, 0], []
    for kind, build, age in (('WOMAN', 'AVERAGE', 20), ('WOMAN', 'AVERAGE', 45), ('WOMAN', list(human.BUILDS)[-1], 30), ('MAN', 'AVERAGE', 30), ('MAN', list(human.BUILDS)[-1], 50)):
        points = human.person(kind, build, age, 'MIXED', 1)[0]
        for side in (1, -1):
            mine = np.flatnonzero((bust > 0.4) & (points[:, 0] * side > 0.02))
            _near, flat, high, _up = human._beside(points, points[mine[points[mine, 1].argmin()]])
            far = np.linalg.norm(flat, axis=1)
            most.append(float(np.abs(high - human._curve(flat, high, far > 0.02))[far < 0.018].max()))
    check("nothing stands out at the chest", max(most) < 0.003 and np.median(most) < 0.001, [round(v * 1000, 2) for v in most])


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
    marks = {key: list(value) for key, value in bpy.data.objects["Omar"][person.LANDMARKS].items()}
    eye, chin = marks["eye"][2], marks["chin"][2]
    for kind, low, high in (('EYEBROWS', eye + 0.008, eye + 0.04), ('LASHES', eye - 0.022, eye + 0.024), ('STUBBLE', chin - 0.045, eye + 0.02), ('BEARD', chin - 0.045, eye + 0.02)):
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
    check("a portrait calls for several trades", names == ["anatomist", "skin", "hair", "maker", "judge"], names)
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
    check("each looks once, and last somebody who has never seen it", [line for line in said if line.startswith("Looking at it again")] == [
        "Looking at it again as an anatomist", "Looking at it again as a skin artist", "Looking at it again as a hair artist",
        "Looking at it again as somebody who has never seen it"], said)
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


def persons():
    """Every person is another one, of the age and origin that was asked for."""
    empty()

    def made(name, **more):
        text, failed = run("add_person", name=name, height=1.75, **{"kind": 'WOMAN', **more})
        check("{:s} is made".format(name), not failed, text[:300])
        obj = bpy.data.objects[name]
        found = np.empty(len(obj.data.vertices) * 3, np.float32)
        obj.data.vertices.foreach_get("co", found)
        return obj, found.reshape(-1, 3)

    def off(a, b):  # Of the face only, in millimetres.
        face = (a[:, 2] > 1.5) & (a[:, 1] < 0)
        return float(np.linalg.norm(a[face] - b[face], axis=1).mean() * 1000)
    began = time.monotonic()
    one, first = made("One", face=11)
    took = time.monotonic() - began
    check("quickly", took < 8, took)
    _two, second = made("Two", face=12, location=[2, 0, 0])
    _same, same = made("Same", face=11, location=[4, 0, 0])
    check("another number is another face", off(first, second) > 1.2, off(first, second))
    check("the same number is the same face", off(first, same) < 1e-3, off(first, same))
    left, right = first[(first[:, 0] > 0.01) & (first[:, 2] > 1.5)], first[(first[:, 0] < -0.01) & (first[:, 2] > 1.5)]
    uneven = abs(float(left[:, 0].mean() + right[:, 0].mean())) * 1000
    check("the two sides of a face are a little different", 0.005 < uneven < 1.5, uneven)
    _old, old = made("Old", face=11, age=85, location=[6, 0, 0])
    check("age changes the face", off(first, old) > 1.5, off(first, old))
    _asian, asian = made("Asian", face=11, origin='EAST_ASIAN', location=[8, 0, 0])
    _african, african = made("African", face=11, origin='AFRICAN', location=[10, 0, 0])
    check("and so does origin", off(asian, african) > 1.5, off(asian, african))
    sizes = {}
    for build in ('SLIM', 'HEAVY', 'MUSCULAR'):
        obj, points = made(build.title(), build=build, kind='MAN', face=5, location=[12, 0, 0])
        belly = points[(np.abs(points[:, 2] - 1.08) < 0.02) & (np.abs(points[:, 0]) < 0.25)]
        sizes[build] = float(np.ptp(belly[:, 1]))
        marks = {key: np.array(list(value)) for key, value in obj[person.LANDMARKS].items()}
        inner = points[(points[:, 2] > 0.3) & (points[:, 2] < 0.6) & (points[:, 0] > 0)][:, 0].min()
        check("{:s}: the legs do not run into each other, and the hips are inside".format(build.lower()), inner > 0.001 and 0.07 < marks["hip"][0] < 0.16, (inner, marks["hip"]))
    check("a heavy person is thicker than a slim one", sizes['HEAVY'] > sizes['SLIM'] * 1.2, sizes)
    for age in (12, 130):
        text, failed = run("add_person", name="No", kind='MAN', age=age)
        check("nobody of {:d}".format(age), failed and "18" in text and bpy.data.objects.get("No") is None, text)
    for name in ("One", "Old", "Asian", "African"):
        obj = bpy.data.objects[name]
        opened = []
        for side in (1, -1):
            eye, ball = likeness.eye(obj, side)
            angles = np.radians(np.arange(48, -49, -1.0))
            across = np.linspace(-0.85, 0.85, 35) * ball
            tree = face._Skin(obj.data).near(eye, 0.05)
            ways = [Vector((0, -math.cos(a), math.sin(a))) for a in angles]
            seen = np.array([[tree.ray_cast(eye + Vector((x, 0, 0)) + way * (math.sqrt(ball * ball - x * x) + ball * 0.004), way, 0.04)[0] is None for way in ways] for x in across])
            opened.append(float(np.degrees(np.ptp(angles[seen[17]]))) if seen[17].any() else 0.0)
            holes = sum(int((np.diff(np.flatnonzero(row)) > 1).any()) for row in seen)
            check("{:s}: the ball of the eye shows only between the lids".format(name), holes == 0, holes)
        check("{:s}: both eyes are open".format(name), all(18 < v < 70 for v in opened) and abs(opened[0] - opened[1]) < 12, opened)
    # The lines of a face come with its age, end before others begin, and there are none on the body.
    deepest = {}
    for name in ("One", "Old"):
        obj = bpy.data.objects[name]
        text, failed = run("add_skin", name=name, color="#B98A6E")
        check("{:s}: its skin says how many folds it has".format(name), not failed and "folds" in text and "as at the age of" in text, text)
        lines = np.empty(len(obj.data.vertices) * 3, np.float32)
        obj.data.attributes[folds.NAME].data.foreach_get("vector", lines)
        lines, points = lines.reshape(-1, 3), np.array([v.co for v in obj.data.vertices])
        deepest[name] = float(np.quantile(lines[lines[:, 1] > 1e-5, 1], 0.9))
        check("{:s}: the body has no lines of a face".format(name), lines[points[:, 2] < 1.3, 1].max() == 0 and lines[:, 1].max() < 0.0015, lines[:, 1].max())
        red = np.empty(len(points), np.float32)
        obj.data.attributes[human.LIPS].data.foreach_get("value", red)
        lips = points[red > 0.6]
        check("{:s}: the red of the lips is as large as lips are".format(name), 0.034 < np.ptp(lips[:, 0]) < 0.062 and 0.010 < np.ptp(lips[:, 2]) < 0.032, np.ptp(lips, axis=0))
    check("somebody of 85 has much deeper lines than somebody young", deepest["Old"] > 2.5 * deepest["One"], deepest)
    text, failed = run("add_skin", name="Old", wrinkles=0)
    lines = np.empty(len(bpy.data.objects["Old"].data.vertices) * 3, np.float32)
    bpy.data.objects["Old"].data.attributes[folds.NAME].data.foreach_get("vector", lines)
    check("without wrinkles, no lines", not failed and "folds" not in text and lines.reshape(-1, 3)[:, 1].max() < 1e-5, text)
    # Another face, and back to the one it was born with.
    text, failed = run("shape_face", name="One", kind='CHANGE', change=[{"part": 'NOSE_WIDTH', "by": 5}])
    check("its nose can be made wider", not failed and "nose wide" in text, text[:300])
    text, failed = run("shape_face", name="One", kind='AS_MADE')
    now = np.empty(len(one.data.vertices) * 3, np.float32)
    one.data.vertices.foreach_get("co", now)
    check("as made is the face it was born with, not that of everybody", not failed and np.abs(now.reshape(-1, 3) - first).max() < 2e-5, (text[:200], float(np.abs(now.reshape(-1, 3) - first).max())))
    text, failed = run("shape_face", name="One", kind='AS_MADE')
    check("once is enough", failed and "as it was made" in text, text)


for part in (figures, mannequin, hair, skin, trades, persons):
    common.section(part)
common.finish()
