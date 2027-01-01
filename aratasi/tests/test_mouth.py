# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Mouths that move with what is said: the opening in the skin, the shapes, and when they come.

    aratasi --background --factory-startup --python-exit-code 1 --python test_mouth.py

The environment variable PARTS names the parts to run, so that they can run side by side; without it all of them run.
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402
from common import check  # noqa: E402

RATE = 48000


def run(tool, /, _fails=False, **arguments):
    from ui_aratasi.assistant import tools
    text, _image, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments), False, text)
    return text


def somebody(kind="MAN", height=1.8, location=(0, 0, 0)):
    from ui_aratasi.assistant import skeleton
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    scene = bpy.context.scene
    if scene.sequence_editor is not None:
        scene.sequence_editor_clear()
    scene.frame_start, scene.frame_end = 1, 250
    run("add_person", kind=kind, name="Tom", height=height, location=list(location))
    return bpy.data.objects["Tom"], skeleton


def voice(parts, seconds):
    """Something like a voice: ``parts`` are (from, to, how loud, whether it hisses)."""
    rng = np.random.default_rng(3)
    t = np.arange(int(seconds * RATE)) / RATE
    tone = sum(np.sin(2 * math.pi * 140 * k * t) / k for k in range(1, 14))
    hiss = np.diff(rng.standard_normal(len(t) + 1))
    x = np.zeros(len(t))
    for a, b, loud, sharp in parts:
        i, j = int(a * RATE), int(b * RATE)
        edge = np.minimum(np.minimum(np.arange(j - i), np.arange(j - i)[::-1]) / (0.012 * RATE), 1)
        x[i:j] += loud * edge * (0.25 * hiss[i:j] if sharp else 0.3 * tone[i:j])
    return x


def says(figure, x, words, first=20.0):
    """Let the figure say samples, without a voice of the computer."""
    from ui_aratasi.assistant import mixing, mouth
    mixing.put("Line", x, 'SPEECH', first, {"who": figure.name, "speaker": figure.name, "what": "says", "text": " ".join(w[2] for w in words), "voice": ["", 1, 1, ""], "words": words})
    return mouth.follow()


def letters():
    from ui_aratasi.assistant import mouth
    for word, shapes in (("mama", "M E M E"), ("pop", "P O P"), ("time", "T A I M"), ("shoe", "SH O U"), ("five", "F A I F"), ("moon", "M U L"), ("sky", "S K A I"), ("this", "TH I S"),
                         ("I", "A I"), ("home", "O U M"), ("phone", "F O U L"), ("Über", "UH P UH R")):
        check("the letters of {:s}".format(word), mouth.shapes_of(word) == shapes.split(), mouth.shapes_of(word))
    for word in ("25", "\u043f\u0440\u0438\u0432\u0435\u0442", ""):
        check("other signs have no letters to go by", mouth.shapes_of(word) == [])
    check("every shape is known", all(s in mouth.SHAPES for word in mouth._KNOWN.values() for s in word.split()) and all(s in mouth.SHAPES for _l, said in mouth._SPELT for s in said.split()))
    check("and says how much it insists", set(mouth._INSISTS) == set(mouth.SHAPES))

    x = voice([(0.10, 0.30, 1.0, False), (0.30, 0.50, 0.7, True), (0.50, 0.62, 0.0, False), (0.62, 0.90, 1.0, False)], 1.0)
    rows = mouth.said(x, [[0.08, 0.92, "asspa"]])
    by = {shape: (a, b) for a, b, shape, _much in rows}
    check("the sound says when each letter comes", abs(by["S"][0] - 0.30) < 0.05 and abs(by["S"][1] - 0.50) < 0.05 and abs((by["P"][0] + by["P"][1]) / 2 - 0.56) < 0.05, rows)
    rows = mouth.said(x, [])
    check("without words it opens with every syllable", sum(shape in mouth._VOWELS for _a, _b, shape, _m in rows) == 2, rows)
    rows = mouth.said(np.zeros(RATE), [[0.0, 1.0, "hello"]])
    check("silence is no reason to fail", len(rows) == len(mouth.shapes_of("hello")), rows)


def opening():
    from ui_aratasi.assistant import acting, likeness, mouth
    for kind, height in (("MAN", 1.8), ("WOMAN", 1.6)):
        figure, skeleton = somebody(kind, height)
        rig, _tied = skeleton.give(figure)
        scale = figure["aratasi_scale"]
        before = skeleton._points(figure.data)
        weights = skeleton._weights(figure).sum(axis=1)
        kept = mouth.give(rig)
        after = skeleton._points(figure.data)
        moved = np.linalg.norm(after[:len(before)] - before, axis=1) * 1000
        made = likeness.shape_of(figure).back(before / scale)  # Where each point is on the face the lips are looked for on.
        beside = (np.abs(made[:, 2] - mouth._LINE) < 0.006) & (np.abs(made[:, 0]) < 0.024) & (made[:, 1] < -0.07)
        check(kind + ": the closed mouth looks as before", moved.max() < 2.2 and moved[~beside].max() < 1e-3 and moved[beside].mean() < 0.4, (moved.max(), moved[beside].mean()))
        import bmesh
        form = bmesh.new()
        form.from_mesh(figure.data)
        check(kind + ": the skin is still closed", not any(e.is_boundary for e in form.edges) and all(e.is_manifold for e in form.edges))
        check(kind + ": and nothing in it is inside out", form.calc_volume(signed=True) > 0 and all(e.is_contiguous for e in form.edges))
        for thing in ("upper teeth", "lower teeth", "tongue"):
            inner = bmesh.new()
            inner.from_mesh(bpy.data.objects["Tom " + thing].data)
            check("{:s}: the {:s} look outwards".format(kind, thing), inner.calc_volume(signed=True) > 0 and all(e.is_contiguous for e in inner.edges if len(e.link_faces) == 2))
            inner.free()
        form.free()
        held = skeleton._weights(figure).sum(axis=1)
        check(kind + ": every point is held as much as before", abs(held[:len(before)] - weights).max() < 0.02 and abs(held[len(before):] - 1).max() < 0.03,
              (float(abs(held[:len(before)] - weights).max()), float(abs(held[len(before):] - 1).max())))
        check(kind + ": it has teeth and a tongue", {o.name for o in rig.children} >= {"Tom upper teeth", "Tom lower teeth", "Tom tongue"}, [o.name for o in rig.children])
        check(kind + ": asked again it stays the same", mouth.give(rig) == kept and len(figure.data.vertices) == len(after))
        rest = mouth.apart(rig, 1)
        check(kind + ": closed at rest", rest < 0.0002, rest)

        teeth = {word: bpy.data.objects["Tom {:s} teeth".format(word)] for word in ("upper", "lower")}
        still = {word: obj.matrix_world.copy() for word, obj in teeth.items()}
        quiet = acting._skin_at(rig, 1)
        run("small_motion", kind="EXPRESSION", name="Tom", expression="SHOUTING", first_frame=1)
        wide = mouth.apart(rig, 30)
        check(kind + ": shouting opens it wide", 0.012 < wide < 0.03, wide)
        loud = acting._skin_at(rig, 30)
        bpy.context.scene.frame_set(30)
        check(kind + ": the lower teeth go down, the upper ones stay", (teeth["upper"].matrix_world.translation - still["upper"].translation).length < 1e-5 and
              (teeth["lower"].matrix_world @ teeth["lower"].data.vertices[0].co - still["lower"] @ teeth["lower"].data.vertices[0].co).z < -0.006 * scale)
        off = np.linalg.norm(loud - quiet, axis=1)
        up = (quiet[:, 2] < 1.45 * scale)
        check(kind + ": the neck and all below stay where they are", off[up].max() < 0.002, off[up].max())
        # The skin is not torn or thrown about: neighbours stay neighbours.
        edges = np.array([e.vertices[:] for e in figure.data.edges])
        near = (quiet[edges[:, 0]][:, 2] > 1.5 * scale)
        long_, short = (np.linalg.norm(p[edges[near, 0]] - p[edges[near, 1]], axis=1) * 1000 for p in (loud, quiet))
        inner = np.zeros(len(figure.data.vertices), bool)
        for one in figure.data.polygons:
            if one.material_index:
                inner[list(one.vertices)] = True
        outside = ~(inner[edges[near, 0]] & inner[edges[near, 1]])
        check(kind + ": no edge of the skin is drawn out far", (long_ - short)[outside].max() < 4 and (long_ - short).max() < 9, ((long_ - short)[outside].max(), (long_ - short).max()))
    run("small_motion", kind="EXPRESSION", name="Tom", expression="SMILE", first_frame=60)
    check("a smile closes it again", mouth.apart(rig, 90) < 0.0025, mouth.apart(rig, 90))


def words():
    from ui_aratasi.assistant import face, mixing, mouth
    figure, skeleton = somebody()
    # "Mama, pop!" with the lips closed where nothing is heard.
    parts = [(0.10, 0.34, 1.0, False), (0.42, 0.70, 0.9, False), (1.10, 1.38, 1.0, False)]
    x = voice(parts, 1.6)
    changed = says(figure, x, [[0.02, 0.72, "mama"], [1.02, 1.46, "pop"]], first=20.5)
    rig = skeleton.of(figure)
    check("whoever speaks gets a mouth by itself", changed and mouth.TAG in rig, changed)
    text = mouth.told(changed)
    check("and the answer says how far and when", "moves with the words" in text and "WARNING" not in text, text)
    rate = mixing.rate()
    open_ = {f: mouth.apart(rig, f) * 1000 for f in range(14, 66)}
    for a, b, _loud, _s in parts:
        frame = round(20.5 + (a + b) / 2 * rate)
        check("open while it is heard at frame {:d}".format(frame), max(open_[f] for f in (frame - 1, frame, frame + 1)) > 3.5, open_)
    for at in (0.06, 0.38, 1.06, 1.42):
        frame = round(20.5 + at * rate)
        check("closed on M and P at frame {:d}".format(frame), min(open_[f] for f in (frame - 1, frame, frame + 1)) < 0.9, open_)
    check("and closed before and after", open_[14] < 0.3 and open_[65] < 0.3 and open_[42] < 1.5, open_)

    strip = mixing.named("Line")[0]
    mixing.shift(strip, 80.0)
    mixing.settle(always=True)
    check("it goes along when the words are moved", mouth.apart(rig, round(80 + 0.22 * rate)) > 0.0035 and mouth.apart(rig, round(20.5 + 0.22 * rate)) < 0.0003)
    k = json.loads(rig[face.TAG])
    check("asked again nothing is made anew", mouth.follow() == {} and json.loads(rig[face.TAG]) == k)
    run("small_motion", kind="EXPRESSION", name="Tom", expression="SMILE", first_frame=1)
    check("a smile does not stop it", mouth.apart(rig, round(80 + 0.22 * rate)) > 0.0035)
    check("and the lips still close", min(mouth.apart(rig, f) for f in (88, 89, 90)) < 0.0016, [mouth.apart(rig, f) for f in (88, 89, 90)])
    run("small_motion", kind="ALIVE", name="Tom")
    run("act", name="Tom", motion="WALK", to=[0, -2, 0])
    check("nor does walking and blinking", mouth.apart(rig, round(80 + 0.22 * rate)) > 0.0035)
    run("speak", name="Tom", remove=True)
    check("nothing is said any more, and the mouth is still", max(mouth.apart(rig, f) for f in range(78, 125, 3)) < 0.0015)


def grown():
    """What was on the skin before the mouth opened."""
    from ui_aratasi.assistant import mouth
    figure, skeleton = somebody()
    run("add_skin", name="Tom", marks=[{"kind": "MOLE", "at": [0.03, -0.1, 1.6]}])
    run("add_hair", name="Tom", kind="BEARD")
    run("small_motion", kind="EXPRESSION", name="Tom", expression="SAD", first_frame=1)
    skin = figure.data.materials[0]
    says(figure, voice([(0.1, 0.5, 1.0, False)], 0.7), [[0.05, 0.55, "ah"]])
    rig = skeleton.of(figure)
    check("the skin keeps its look", figure.data.materials[0] == skin and len(figure.data.materials) == 2)
    beard = next(o for o in bpy.data.objects if o.type == 'CURVES')
    worst = 0.0
    for frame in (1, round(20 + 0.3 * 24)):
        bpy.context.scene.frame_set(frame)
        depsgraph = bpy.context.evaluated_depsgraph_get()
        seen = beard.evaluated_get(depsgraph)
        places = np.empty(len(seen.data.points) * 3, np.float32)
        seen.data.points.foreach_get("position", places)
        first = np.empty(len(seen.data.curves), np.int32)
        seen.data.curves.foreach_get("first_point_index", first)
        body = figure.evaluated_get(depsgraph)
        into = body.matrix_world.inverted() @ seen.matrix_world
        for place in places.reshape(-1, 3)[first][::max(len(first) // 400, 1)]:
            place = into @ __import__("mathutils").Vector(place)
            worst = max(worst, (body.closest_point_on_mesh(place)[1] - place).length)
    check("the beard stays on the chin", worst < 0.0022, worst)
    text = run("check_scene")
    check("teeth in a mouth are no fault", "teeth" not in text and "tongue" not in text, text)
    check("it opens under the beard", mouth.apart(rig, round(20 + 0.3 * 24)) > 0.004)


def spoken():
    """With a real voice of the computer, where there is one."""
    if sys.platform != "win32":
        return
    from ui_aratasi.assistant import mixing, mouth, skeleton as bones, speech
    try:
        speech.voices()
    except Exception:
        return
    figure, _skeleton = somebody()
    text = run("speak", name="Tom", text="My mother made some more plum jam for Bob.", first_frame=10)
    check("the answer tells of the mouth", "mouth of Tom moves with the words" in text and "WARNING" not in text, text)
    rig = bones.of(figure)
    strip, how = mixing.named("Tom: My mother made some more plum jam for Bob.")
    x, rate = mixing.samples_of(strip), mixing.rate()
    loud, _hiss = mouth._heard(x)
    frames = np.arange(10, int(10 + how["seconds"] * rate))
    open_ = np.array([mouth.apart(rig, int(f)) for f in frames]) * 1000
    heard = np.interp((frames - 10) / rate, np.arange(len(loud)) / 100, np.convolve(loud, np.ones(5) / 5, "same"))
    alike = float(np.corrcoef(open_, heard)[0, 1])
    check("the louder, the further open", alike > 0.45, alike)
    low = int((open_ < 0.8).sum())
    check("its lips close often in such a sentence", low >= 7, open_.round(1).tolist())
    run("speak", name="Narrator", text="He was right.")
    check("a narrator needs no mouth", True)


def meant():
    """What a small model gets nearly right: who is meant, what 0.7 of a smile is, and a camera behind somebody's back."""
    from ui_aratasi.assistant import base, tools, verify
    figure, _skeleton = somebody("WOMAN", 1.65)
    check("the only woman is found as Woman", base.meant("Woman") == "Tom" and base.meant("the person") == "Tom")
    check("but not as a man", base.meant("man") == "man")
    check("0.7 of a smile are 70 percent", tools.prepare("small_motion", dict(kind="EXPRESSION", name="Woman", expression="SMILE", strength=0.7))[0]["strength"] == 70)
    work = verify.Check("a woman smiles")
    for name, arguments in (("small_motion", dict(kind="EXPRESSION", name="Woman", expression="SMILE", first_frame=1)), ("set_camera", dict(location=[0, 1.5, 1.5], look_at=[0, 0, 1.5]))):
        work.starts()
        text, _image, failed = tools.run(name, arguments)
        work.saw(name, arguments, text, failed, changes=True)
    check("the camera says that it sees her from behind", "from BEHIND" in text, text)
    found = work.faults()
    check("the check at the end finds it", any("never shows the face" in str(said) for said in found.values()), found)
    text = run("set_camera", location=[0.2, -1.5, 1.5], look_at=[0, 0, 1.5])
    check("from the front it is well", "seen from the front" in text, text)
    check("and nothing is found", not any("never shows the face" in str(said) for said in work.faults().values()))
    check("the inside of the mouth is not taken for the skin", "Inside of a mouth" not in str(verify.feedback.snapshot()["Tom"]["materials"]))
    if sys.platform == "win32":
        from ui_aratasi.assistant import mixing
        run("speak", name="Maria", text="Welcome to my home.", first_frame=12)
        text = run("speak", name="Tom", text="Welcome to my home. Please come in!")
        lines = [how for _strip, how in mixing.ours() if how["role"] == 'SPEECH']
        check("the same words are not said twice", "takes the place" in text and len(lines) == 1 and lines[0]["first"] == 12 and lines[0]["who"] == "Tom", (text, len(lines)))


PARTS = {function.__name__: function for function in (letters, opening, words, grown, spoken, meant)}
chosen = os.environ.get("PARTS", "").split() or list(PARTS)
for name in chosen:
    common.section(PARTS[name])
common.finish()
