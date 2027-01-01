"""
Small edits, as somebody would ask for them, each measured: did it happen where it was meant, by as much as was meant, and was
all else left alone? Also whether pointing at a picture finds the place that was meant.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Vector

import common
from common import check
from ui_aratasi import desk
from ui_aratasi.assistant import closeup, pointing, skeleton, tools, verify

# The pictures shown before and after a change are tried in test_precise.py. Here they would only take time: four for every edit.
closeup.watch = lambda names: {}

_done = [0, 0]


def run(tool, /, **arguments):
    text, _image, failed = tools.run(tool, arguments)
    return text, failed


def points(obj):
    found = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", found)
    matrix = np.array(obj.matrix_world)
    return found.reshape(-1, 3).astype(float) @ matrix[:3, :3].T + matrix[:3, 3]


def others(but):
    return {o.name: (points(o).sum(axis=0).round(5).tolist(), len(o.data.vertices)) for o in bpy.context.scene.objects if o.type == 'MESH' and o.name != but}


def on(obj, place):
    """The point of the surface nearest a place, as mark and read_mesh give them."""
    surface = points(obj)
    return [round(float(v), 4) for v in surface[np.linalg.norm(surface - np.array(place), axis=1).argmin()]]


def edit(label, obj, tool, arguments, centres, reach, least, most, way=None, follows=()):
    """Make one edit and measure it. ``way`` is the direction the change is to go on the whole."""
    before, rest = points(obj), others(obj.name)
    # Less than a twentieth of a millimetre is nothing anybody could see. A change of proportions fits the face anew as a whole,
    # which may move skin elsewhere on the head by a few tenths of a millimetre.
    seen = 5e-4 if tool == "shape_face" else 5e-5
    text, failed = run(tool, name=obj.name, **arguments)
    after = points(obj)
    problems = []
    if failed:
        problems.append("refused: " + text[:200])
    elif len(after) != len(before):
        problems.append("the points changed in number")
    else:
        moved = after - before
        far = np.linalg.norm(moved, axis=1)
        changed = far > seen
        if not least <= far.max() <= most:
            problems.append("moved {:.2f} mm, asked for {:.2f} to {:.2f}".format(far.max() * 1000, least * 1000, most * 1000))
        if changed.any():
            off = np.min([np.linalg.norm(before[changed] - np.array(c), axis=1) for c in centres], axis=0)
            if off.max() > reach:
                beyond = np.flatnonzero(changed)[off > reach]
                problems.append("changed {:.0f} mm from the place: {:d} points there, the furthest by {:.3f} mm, around {!s}".format(
                    off.max() * 1000, len(beyond), far[beyond].max() * 1000, [round(float(v), 3) for v in before[beyond].mean(axis=0)]))
            if way is not None:
                mean = (moved[changed] * far[changed, None]).sum(axis=0) / far[changed].sum()
                if float(mean @ np.array(way, float)) <= 0:
                    problems.append("went the other way")
        now = others(obj.name)
        touched = [n for n in rest if n in now and now[n] != rest[n] and n not in follows and not n.startswith(obj.name + " ")]
        if touched:
            problems.append("also changed " + ", ".join(touched))
    _done[0] += not problems
    _done[1] += 1
    check(label, not problems, "; ".join(problems))
    return before


common.new_file()
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj)
desk.now().clear()
desk.now().plan = None
run("add_person", name="Ann", kind='WOMAN', age=50, face=4)
run("add_skin", name="Ann")
ann = bpy.data.objects["Ann"]
marks = {key: np.array(value) for key, value in ann[skeleton.LANDMARKS].items()}
nose, chin, ear, corner, eye, cheek, navel, shoulder, elbow, wrist, knee, ankle, hip = (marks[k] for k in (
    "tip of the nose", "chin", "ear", "corner of the mouth", "eye", "cheek", "navel", "shoulder", "elbow", "wrist", "knee", "ankle", "hip"))
brow, mouth, finger, toe, neck = marks["middle of the brow"], marks["mouth"], marks["tip of the middle finger"], marks["tip of the big toe"], marks["neck front"]
flip = np.array((-1.0, 1.0, 1.0))
L = lambda v: [round(float(a), 4) for a in v]

# The face, by place and reach.
edit("the tip of the nose 3 mm forward", ann, "edit_part", dict(do='MOVE', near=L(nose), radius=0.012, by=[0, -0.003, 0], soft=0.008), [nose], 0.03, 0.002, 0.0035, way=(0, -1, 0))
edit("the tip of the nose 2 mm up", ann, "edit_part", dict(do='MOVE', near=L(nose), radius=0.01, by=[0, 0, 0.002], soft=0.008), [nose], 0.028, 0.0015, 0.0025, way=(0, 0, 1))
edit("the nose narrower", ann, "edit_part", dict(do='RESIZE', near=L(nose), radius=0.022, scale=[0.92, 1, 1], soft=0.006), [nose], 0.04, 0.0003, 0.003)
edit("the bridge of the nose flatter", ann, "edit_part", dict(do='PUSH', near=on(ann, (0, nose[1] + 0.01, eye[2])), radius=0.008, amount=-0.0015, soft=0.006), [(0, nose[1] + 0.012, eye[2])], 0.025, 0.001, 0.0017)
edit("the chin 4 mm shorter", ann, "edit_part", dict(do='MOVE', near=L(chin), radius=0.02, by=[0, 0, 0.004], soft=0.015), [chin], 0.05, 0.003, 0.0045, way=(0, 0, 1))
edit("the chin 3 mm forward", ann, "edit_part", dict(do='MOVE', near=L(chin), radius=0.018, by=[0, -0.003, 0], soft=0.012), [chin], 0.045, 0.002, 0.0035, way=(0, -1, 0))
edit("the left ear 5 mm out", ann, "edit_part", dict(do='MOVE', near=L(ear), radius=0.03, by=[0.005, 0, 0], soft=0.008), [ear], 0.055, 0.004, 0.0055, way=(1, 0, 0))
edit("both ears smaller", ann, "edit_part", dict(do='RESIZE', near=L(ear), radius=0.032, scale=[0.93, 0.93, 0.93], mirror=True, soft=0.006), [ear, ear * flip], 0.055, 0.0006, 0.005)
edit("the upper lip fuller", ann, "shape_face", dict(kind='CHANGE', change=[{"part": "UPPER_LIP", "by": 1.5}]), [mouth], 0.11, 0.0008, 0.003, follows=("Ann left eye", "Ann right eye"))
edit("the lower lip thinner", ann, "shape_face", dict(kind='CHANGE', change=[{"part": "LOWER_LIP", "by": -1.5}]), [mouth], 0.11, 0.0008, 0.003, follows=("Ann left eye", "Ann right eye"))
edit("the left corner of the mouth 3 mm up", ann, "edit_part", dict(do='MOVE', near=L(corner), radius=0.007, by=[0, 0, 0.003], soft=0.009), [corner], 0.025, 0.0022, 0.0034, way=(0, 0, 1))
edit("the right brow 3 mm up", ann, "edit_part", dict(do='MOVE', near=L((-0.03, brow[1], brow[2])), radius=0.012, by=[0, 0, 0.003], soft=0.01), [(-0.03, brow[1], brow[2])], 0.035, 0.002, 0.0034, way=(0, 0, 1))
edit("both brows 2 mm down", ann, "edit_part", dict(do='MOVE', near=L((0.03, brow[1], brow[2])), radius=0.012, by=[0, 0, -0.002], soft=0.01, mirror=True),
     [(0.03, brow[1], brow[2]), (-0.03, brow[1], brow[2])], 0.035, 0.0015, 0.0023, way=(0, 0, -1))
edit("the cheekbones 3 mm higher", ann, "edit_part", dict(do='MOVE', near=L(cheek), radius=0.012, by=[0, 0, 0.003], soft=0.012, mirror=True), [cheek, cheek * flip], 0.038, 0.002, 0.0034, way=(0, 0, 1))
edit("the groove under the nose deeper", ann, "edit_part", dict(do='PUSH', near=L((0, (nose[1] + mouth[1]) / 2 + 0.004, (nose[2] + mouth[2]) / 2)), radius=0.004, amount=-0.001, soft=0.003),
     [(0, mouth[1], (nose[2] + mouth[2]) / 2)], 0.025, 0.0006, 0.0012)

# Something made and taken away again: as it was before.
spot = np.array((0.015, brow[1] + 0.004, brow[2] + 0.028))
for label, centre, amount in (("a bump on the forehead", spot, 0.003), ("a dent in the cheek", cheek + (0.004, 0.002, -0.012), -0.003)):
    original = points(ann)
    centre = np.array(original[np.linalg.norm(original - centre, axis=1).argmin()])
    edit(label, ann, "edit_part", dict(do='PUSH', near=L(centre), radius=0.006, amount=amount, soft=0.006), [centre], 0.02, 0.0022, 0.0032)
    edit(label + " taken away again", ann, "edit_part", dict(do='HEAL', near=L(centre), radius=0.018), [centre], 0.022, 0.002, 0.004)
    left = float(np.linalg.norm(points(ann) - original, axis=1).max())
    check(label + ": no more than 1 mm differs from before", left < 0.001, "{:.2f} mm".format(left * 1000))
original = points(ann)
run("mark", name="Ann", place='NOSE_FOLDS')
edit("a crease from nose to mouth", ann, "edit_part", dict(do='PUSH', part="nose folds", amount=-0.0015), [(nose + corner) / 2, (nose + corner) / 2 * flip, corner, corner * flip], 0.045, 0.001, 0.0017)
edit("the crease taken away", ann, "edit_part", dict(do='HEAL', part="nose folds"), [(nose + corner) / 2, (nose + corner) / 2 * flip, corner, corner * flip], 0.045, 0.001, 0.004)
left = verify._creased(ann, 'NOSE_FOLDS')
check("no line is left there, drawn or shaped", left[0] < 5e-5 and left[1] < 2e-4, [round(v * 1000, 3) for v in left])

# The body.
edit("the neck thinner", ann, "edit_part", dict(do='RESIZE', near=L((0, 0.0, neck[2])), radius=0.07, scale=[0.93, 0.93, 1], soft=0.02), [(0, 0, neck[2])], 0.13, 0.001, 0.006)
edit("the shoulders 1 cm broader", ann, "edit_part", dict(do='MOVE', near=L(shoulder), radius=0.05, by=[0.01, 0, 0], soft=0.05, mirror=True), [shoulder, shoulder * flip], 0.16, 0.008, 0.011)
upper = (shoulder + elbow) / 2
edit("the left upper arm thicker", ann, "edit_part", dict(do='PUSH', near=L(upper), radius=0.06, amount=0.006, soft=0.03), [upper], 0.13, 0.004, 0.0065)
fore = (elbow + wrist) / 2
edit("both forearms thinner", ann, "edit_part", dict(do='PUSH', near=L(fore), radius=0.06, amount=-0.004, soft=0.03, mirror=True), [fore, fore * flip], 0.14, 0.0028, 0.0045)
hand = (wrist + finger) / 2
edit("the left hand 5 % larger", ann, "edit_part", dict(do='RESIZE', near=L(hand), radius=0.1, scale=[1.05, 1.05, 1.05], soft=0.02), [hand], 0.15, 0.002, 0.008)
along = (finger - wrist) / np.linalg.norm(finger - wrist)
edit("the left middle finger 8 mm longer", ann, "edit_part", dict(do='MOVE', near=L(finger), radius=0.012, by=L(along * 0.008), soft=0.02), [finger], 0.055, 0.006, 0.0085, way=along)
edit("the belly flatter", ann, "edit_part", dict(do='PUSH', near=L(navel), radius=0.07, amount=-0.01, soft=0.04), [navel], 0.14, 0.007, 0.011, way=(0, 1, 0))
edit("the waist narrower", ann, "edit_part", dict(do='RESIZE', near=L((0, 0, navel[2] + 0.06)), radius=0.17, scale=[0.94, 1, 1], soft=0.03), [(0, 0, navel[2] + 0.06)], 0.22, 0.004, 0.015)
edit("the hips wider", ann, "edit_part", dict(do='RESIZE', near=L((0, 0, hip[2])), radius=0.19, scale=[1.06, 1, 1], soft=0.04), [(0, 0, hip[2])], 0.26, 0.004, 0.015)
edit("the left knee smoother", ann, "edit_part", dict(do='SMOOTH', near=L(knee), radius=0.05, strength=0.8), [knee], 0.075, 0.0001, 0.006)
calf = (knee + ankle) / 2 + (0, 0.04, 0.06)
edit("the left calf fuller", ann, "edit_part", dict(do='PUSH', near=L(calf), radius=0.06, amount=0.008, soft=0.04), [calf], 0.14, 0.005, 0.009)
edit("both ankles thinner", ann, "edit_part", dict(do='PUSH', near=L(ankle), radius=0.04, amount=-0.003, soft=0.02, mirror=True), [ankle, ankle * flip], 0.09, 0.002, 0.0035)
edit("the big toes 4 mm shorter", ann, "edit_part", dict(do='MOVE', near=L(toe), radius=0.012, by=[0, 0.004, 0], soft=0.012, mirror=True), [toe, toe * flip], 0.045, 0.003, 0.0045, way=(0, 1, 0))

# Proportions of the face, by millimetres.
head = [(0, -0.05, eye[2] - 0.04)]
for part, by, least, most in (("NOSE_WIDTH", -2, 0.0005, 0.004), ("MOUTH_WIDTH", 3, 0.001, 0.004), ("EYES_APART", 2, 0.0005, 0.003), ("CHIN_LENGTH", -3, 0.0015, 0.005),
                              ("FOREHEAD_HEIGHT", 3, 0.0015, 0.005), ("EARS_OUT", 3, 0.0015, 0.005), ("CHEEKS", 3, 0.0015, 0.005), ("JAW_WIDTH", 3, 0.001, 0.005),
                              ("BROW_HEIGHT", 2, 0.001, 0.004), ("NOSE_LENGTH", -2, 0.001, 0.0055),  # It tips as it grows.
                               ("MOUTH_CORNERS", 3, 0.001, 0.005), ("EYE_SIZE", 6, 0.0003, 0.004)):
    edit("the face: {:s} {:+d}".format(part.lower().replace("_", " "), by), ann, "shape_face", dict(kind='CHANGE', change=[{"part": part, "by": by}]), head, 0.24, least, most,
         follows=("Ann left eye", "Ann right eye"))
for part, by in (("EYE_BAGS", 2), ("NOSE_FOLDS", 2), ("JOWLS", 3), ("EYE_BAGS", -2), ("NOSE_FOLDS", -2), ("JOWLS", -3)):
    edit("the face: {:s} {:+d}".format(part.lower().replace("_", " "), by), ann, "shape_face", dict(kind='CHANGE', change=[{"part": part, "by": by}]), head, 0.14, 0.0008, 0.006)

# Pointing at a picture finds what was meant: each place is looked at, pointed at and measured.
for label, view, about, width in (("the tip of the nose", 'FRONT', nose, 0.2), ("the chin", 'FRONT', chin, 0.2), ("the left corner of the mouth", 'FRONT', corner, 0.2),
                                  ("the left ear", 'RIGHT', ear, 0.25), ("the navel", 'FRONT', navel, 0.7), ("the left knee", 'FRONT', knee, 0.7), ("the left elbow", 'FRONT', elbow, 0.7)):
    surface = points(ann)
    if view == 'FRONT':  # What is seen there from the front.
        seen = surface[np.hypot(surface[:, 0] - about[0], surface[:, 2] - about[2]) < 0.004]
        place = seen[seen[:, 1].argmin()]
    else:
        seen = surface[np.hypot(surface[:, 1] - about[1], surface[:, 2] - about[2]) < 0.004]
        place = seen[seen[:, 0].argmax()]
    text, failed = run("look", view=view, style='SOLID', around=L(place), width=width)
    number = int(text.split("picture ")[1].split(":")[0])
    shot = pointing._shot(number)
    u, v, _depth = pointing.shares(shot, np.array([place]))[0]
    text, failed = run("mark", name="Ann", picture=number, points=[[float(u), float(v)]], width=10, **{"as": label})
    off = None
    if not failed:
        group = ann.vertex_groups[label].index
        chosen = np.array([any(g.group == group for g in vert.groups) for vert in ann.data.vertices])
        off = float(np.linalg.norm(points(ann)[chosen].mean(axis=0) - place))
    _done[0] += off is not None and off < 0.005
    _done[1] += 1
    check("pointing at {:s} on a picture finds it".format(label), off is not None and off < 0.005, text[:200] if off is None else "{:.1f} mm off".format(off * 1000))

# Other things.
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj)
run("add_object", shape='CUBE', name="Leg", size=[0.06, 0.06, 0.7], location=[0, 0, 0.35])
run("add_object", shape='CUBE', name="Top", size=[1.0, 0.6, 0.04], location=[0, 0, 0.72])
leg, top = bpy.data.objects["Leg"], bpy.data.objects["Top"]
edit("a table leg 5 cm longer, downwards", leg, "edit_part", dict(do='STRETCH', axis='Z', amount=0.05, side='MIN'), [(0, 0, 0)], 0.1, 0.049, 0.051, way=(0, 0, -1))
edit("the table top 10 cm wider", top, "edit_part", dict(do='STRETCH', axis='X', amount=0.1), [(0.5, 0, 0.72), (-0.5, 0, 0.72)], 0.7, 0.049, 0.101)
edit("one corner of the top 2 cm down", top, "edit_part", dict(do='MOVE', near=[0.6, 0.3, 0.74], radius=0.015, by=[0, 0, -0.02]), [(0.6, 0.3, 0.74)], 0.06, 0.019, 0.021, way=(0, 0, -1))
run("add_object", shape='SPHERE', name="Ball", size=[0.4, 0.4, 0.4], location=[2, 0, 0.2])
ball = bpy.data.objects["Ball"]
run("sculpt", name="Ball", brush="Draw", radius=0.05, strokes=[{"points": [[2, -0.2, 0.2]]}], detail=0.008)  # Only with a window; finer either way below.
if len(ball.data.vertices) < 2000:
    modifier = ball.modifiers.new("finer", 'SUBSURF')
    modifier.subdivision_type, modifier.levels = 'SIMPLE', 3
    with bpy.context.temp_override(object=ball, active_object=ball):
        bpy.ops.object.modifier_apply(modifier=modifier.name)
front = points(ball)
front = np.array(front[np.linalg.norm(front - (2, -0.2, 0.2), axis=1).argmin()])
original = points(ball)
edit("a dent in a ball", ball, "edit_part", dict(do='PUSH', near=L(front), radius=0.04, amount=-0.012, soft=0.03), [front], 0.1, 0.009, 0.013)
edit("the dent taken out", ball, "edit_part", dict(do='HEAL', near=L(front), radius=0.09), [front], 0.12, 0.008, 0.016)
left = float(np.linalg.norm(points(ball) - original, axis=1).max())
check("the ball is round again", left < 0.003, "{:.2f} mm".format(left * 1000))

print("\n{:d} of {:d} edits did what was asked and nothing else".format(*_done))
common.finish()
