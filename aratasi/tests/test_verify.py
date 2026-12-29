# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The check of finished work: what the tests find, what they leave alone, and that the loop ends. No window needed."""

import json
import math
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


def after(request, *steps, before=(), dressed=True):
    """What is found after ``steps`` were done for ``request``. Most of these tests are about form, so what was made gets a material."""
    for name, arguments in before:
        text, _image, failed = tools.run(name, arguments)
        assert not failed, text
    work = verify.Check(request)
    do(work, *steps)
    for obj in bpy.data.objects if dressed else ():
        if obj.type == 'MESH' and not any(obj.data.materials):
            obj.data.materials.clear()
            obj.data.materials.append(bpy.data.materials.get("Any") or bpy.data.materials.new("Any"))
    return work.faults(), work


def kinds(faults):
    return sorted(key[0] for key in faults)


def chair(seat=0.43, back=(0, 0.21, 0.65)):
    legs = [box("Leg {:d}".format(i + 1), [0.04, 0.04, 0.41], [x, y, 0.205])
            for i, (x, y) in enumerate(((-0.2, -0.2), (0.2, -0.2), (-0.2, 0.2), (0.2, 0.2)))]
    wood = "set_material", {"names": [*(leg[1]["name"] for leg in legs), "Seat", "Back"], "color": "#805030"}
    return [*legs, box("Seat", [0.45, 0.45, 0.04], [0, 0, seat]), box("Back", [0.45, 0.03, 0.4], list(back)), wood]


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
    faults, _ = after("add a box", box("Twin", [0.1, 0.1, 0.1], [3, 0, 0.05]), box("Other twin", [0.1, 0.1, 0.1], [3, 0, 0.05]))
    check("the same thing twice in one place is found", "twice" in kinds(faults), faults)
    faults, _ = after("make a short film of a box", box("Star", [0.1, 0.1, 0.1], [5, 0, 0.05]))
    check("a film without a camera is found", "film" in kinds(faults) and "Use film" in str(faults), faults)
    faults, _ = after("a box with film grain on it", box("Grain", [0.1, 0.1, 0.1], [6, 0, 0.05]))
    check("which not every film needs", "film" not in kinds(faults), faults)


def out_of_sight():
    empty()
    pane = box("Pane", [1.4, 0.05, 2.2], [0, 0, 1.3])
    faults, _ = after("make a window", box("Frame", [1.6, 0.3, 2.6], [0, 0, 1.3]), pane)
    check("a pane inside a solid frame is found", ("hidden", "Frame") in faults and "Pane is wholly inside Frame" in faults["hidden", "Frame"], faults)
    empty()
    faults, _ = after("make a window", box("Frame", [1.6, 0.3, 2.6], [0, 0, 1.3]), box("Gap", [1.4, 1, 2.2], [0, 0, 1.3]),
                      ("combine", {"name": "Frame", "other": "Gap", "how": "CUT"}), pane)
    check("in an open frame it is right", not faults, faults)
    empty()
    faults, _ = after("make a window", box("Frame", [1.6, 0.3, 2.6], [0, 0, 1.3]), box("Gap", [1.58, 0.28, 2.58], [0, 0, 1.3]),
                      ("combine", {"name": "Frame", "other": "Gap", "how": "CUT", "keep": True}), pane)
    check("a hollow is not an opening", ("hidden", "Frame") in faults, faults)
    check("a tool left behind is found", ("tool", "Gap") in faults, faults)
    empty()
    for step in (box("Frame", [1.6, 0.3, 2.6], [0, 0, 1.3]), box("Gap", [1.58, 0.28, 2.58], [0, 0, 1.3])):
        tools.run(*step)
    text = tools.run("combine", {"name": "Frame", "other": "Gap", "how": "CUT"})[0]
    check("which is said at once", "came out nowhere" in text, text)
    empty()
    faults, _ = after("a marble in a glass block", box("Block", [1, 1, 1], [0, 0, 0.5]), ("set_material", {"names": ["Block"], "preset": "GLASS"}),
                      box("Marble", [0.3, 0.3, 0.3], [0, 0, 0.5], "SPHERE"))
    check("in glass it is seen", "hidden" not in kinds(faults), faults)
    empty()
    faults, _ = after("a room with a table", box("Room", [5, 5, 3], [0, 0, 1.5]), box("Air", [4.8, 4.8, 2.8], [0, 0, 1.5]),
                      ("combine", {"name": "Room", "other": "Air", "how": "CUT"}), box("Table", [1, 1, 0.7], [0, 0, 0.45]))
    check("a table in a closed room is no fault", "hidden" not in kinds(faults), faults)


def set_out_together():
    """Twelve stones beside a ring that is too small are one mistake, and are not to be moved one by one."""
    empty()
    wish = "a gold ring, 18 mm inside diameter, with twelve round stones around it"
    stone = box("Stone", [0.0015] * 3, [0.014, 0, 0.0015], "SPHERE")
    ring = "repeat", {"names": ["Stone"], "how": "CIRCLE", "count": 12, "radius": 0.014}
    faults, _ = after(wish, box("Band", [0.0115, 0.0115, 0.003], [0, 0, 0.0015], "TORUS"), stone, ring)
    air = [text for key, text in faults.items() if key[0] == "air"]
    check("told once", len(air) == 1 and "11 more of the 12 in Stone copies" in air[0], faults)
    check("measured to the ring and not to the next stone", "nearest thing is Band" in air[0] and "moving by" not in air[0], air)
    check("with what puts all of them right", "do not move them one by one" in air[0] and 'names ["Stone"], how CIRCLE, count 12 and on Band without radius' in air[0], air)
    said = [text for key, text in faults.items() if key[0] == "said"]
    check("the hole in the ring is measured", len(said) == 1 and "18 mm inside" in said[0] and "the hole in Band is" in said[0] and "hole 0.018" in said[0], faults)
    text, _image, bad = tools.run("update_object", {"name": "Stone.003", "move_by": [0.001, 0, 0]})
    check("moving one of them out of line has to be meant", bad and "one of the 12 in Stone copies" in text and "call repeat again" in text, text)
    text, _image, bad = tools.run("place", {"name": "Stone.003", "x": {"offset": 0.001}})
    check("also with place", bad and "one of the 12" in text, text)
    text, _image, bad = tools.run("update_object", {"name": "Stone.003", "move_by": [0.001, 0, 0], "alone": True})
    check("then it works", not bad and "DEVIATION" not in text, text)
    far = {o.name: o.matrix_world.translation.xy.length for o in bpy.data.objects if o.name.startswith("Stone") and o.name != "Stone.003"}
    text, _image, bad = tools.run("update_object", {"name": "Stone", "move_by": [0.001, 0, 0]})
    check("moving the first outwards moves all outwards", not bad and "Its 11 copies went along" in text and "DEVIATION" not in text and all(
        abs(bpy.data.objects[n].matrix_world.translation.xy.length - away - 0.001) < 1e-7 for n, away in far.items()), text)
    before = [o.matrix_world.translation.copy() for o in bpy.data.objects if o.name.startswith("Stone")]
    text, _image, bad = tools.run("update_object", {"name": "Stone copies", "move_by": [0, 0, 0.002]})
    after_ = [o.matrix_world.translation.copy() for o in bpy.data.objects if o.name.startswith("Stone")]
    check("all of them move together", not bad and "DEVIATION" not in text and all(
        (b - a - verify.Vector((0, 0, 0.002))).length < 1e-7 for a, b in zip(before, after_)), text)
    text, _image, bad = tools.run("update_object", {"name": "Stone copies", "size": [1, 1, 1]})
    check("and nothing else is done to all by mistake", bad and "Only move_by" in text, text)
    text, _image, bad = tools.run("set_material", {"names": ["Stone"], "preset": "GLASS"})
    check("a material that copies share is no accident", not bad and "DEVIATION" not in text and "the same for 11 copies" in text, text)
    empty()
    faults, _ = after(wish, ("add_object", {"shape": "TORUS", "name": "Band", "size": [0.021, 0.021, 0.003], "hole": 0.018, "location": [0, 0, 0.0015]}),
                      stone, ("repeat", {"names": ["Stone"], "how": "CIRCLE", "count": 12, "on": "Band"}))
    check("the right ring has nothing wrong", not faults, faults)
    for request, tube, good in (("a pipe with an inner diameter of 10 cm", 0.1, True), ("a pipe with an inner diameter of 10 cm", 0.12, False),
                                ("a pipe, 100 mm inside", 0.1, True)):
        empty()
        faults, _ = after(request, ("add_object", {"shape": "CYLINDER", "name": "Pipe", "size": [0.14, 0.14, 1], "hole": tube, "location": [0, 0, 0.5]}))
        check("{:s}, made {:g}".format(request, tube), (not faults) == good, faults)
    empty()
    faults, _ = after("a fence", box("Ground", [30, 30, 0.1], [0, 0, 0.05]), box("Post", [0.1, 0.1, 1], [-5, 0, 0.55]),
                      ("repeat", {"names": ["Post"], "how": "LINE", "count": 9, "step": [1, 0, 0]}))
    posts = {key: text for key, text in faults.items() if "Post" in str(key)}
    check("nine posts sunk in the ground are one thing", len(posts) == 1 and "8 more of the 9" in str(posts) and "move it" not in str(posts).lower(), faults)


def copies_follow():
    """What is done to one of many copies is done to all, and the check says how a solid frame is opened."""
    empty()
    wall, frame, pane = box("Wall", [20, 1, 20], [0, 0, 10]), box("Frame", [1.1, 0.3, 2.4], [0, -5, 1.2]), box("Pane", [1.1, 0.05, 2.2], [0, -5, 1.1])
    many = "repeat", {"names": ["Frame", "Pane"], "how": "FACE", "on": "Wall", "side": "FRONT", "counts": [8, 5]}
    faults, work = after("a wall with windows", wall, frame, pane, many)
    said = faults.get(("hidden", "Frame"), "")
    check("solid frames are one fault", kinds(faults) == ["hidden"] and "opens its 39 copies too" in said and "name Opening, size [0.968, 0.9, 2.112]" in said, faults)
    size, at = (eval(said.split(key + " ")[1].split("]")[0] + "]") for key in ("size", "location"))
    do(work, box("Opening", size, at))
    text, _image, bad = tools.run("combine", {"name": "Frame", "other": "Opening", "how": "CUT"})
    shapes = {o.data for o in bpy.data.objects if o.name.startswith("Frame")}
    check("done as it says, all are open", not bad and "DEVIATION" not in text and "39 copies" in text and len(shapes) == 1 and not work.faults(), (text, work.faults()))
    text, _image, bad = tools.run("add_modifier", {"name": "Frame", "kind": "BEVEL", "amount": 0.012, "segments": 2})
    bevels = [o.modifiers[0] for o in bpy.data.objects if o.name.startswith("Frame") and o.modifiers]
    check("a bevel goes to all of them", not bad and "DEVIATION" not in text and len(bevels) == 40 and all(
        abs(m.width - 0.012) < 1e-7 and m.segments == 2 for m in bevels), (len(bevels), text))
    text, _image, bad = tools.run("add_modifier", {"name": "Frame.003", "kind": "SOLIDIFY", "alone": True})
    check("or to one, if only that is meant", not bad and sum(len(o.modifiers) for o in bpy.data.objects) == 41, text)
    tools.run(*box("Hole", [0.2, 0.2, 0.2], [0, -20, 0]))
    before = {o.data for o in bpy.data.objects if o.name.startswith("Frame")}
    text, _image, bad = tools.run("combine", {"name": "Frame", "other": "Hole", "how": "CUT"})
    check("what does not work changes none", bad and before == {o.data for o in bpy.data.objects if o.name.startswith("Frame")}, text)


def turned_things():
    """A thing that is turned is as large as before, and nothing may say otherwise."""
    empty()
    ring = "add_object", {"shape": "TORUS", "name": "Ring", "size": [0.024, 0.024, 0.003], "hole": 0.018, "location": [0, 0, 0.0015]}
    stone = "add_object", {"shape": "SPHERE", "name": "Stone", "size": [0.0015] * 3, "location": [0.012, 0, 0.0015]}
    faults, work = after("a gold ring with twelve stones", ring, stone, ("repeat", {"names": ["Stone"], "how": "CIRCLE", "count": 12, "on": "Ring"}))
    facts = work.facts()
    check("stones around a ring are all as large as the first", "0.00204" not in facts and "with 11 copies of the same shape and size" in facts and "- Stone.0" not in facts, facts)
    low, high = verify.motion._bounds(bpy.data.objects["Stone.001"])
    check("and measured like that", max(high - low) < 0.00151, high - low)
    text = tools.run("add_object", {"shape": "CUBE", "name": "Plank", "size": [2, 0.2, 0.05], "location": [5, 0, 1], "rotation": [0, 30, 0]})[0]
    check("a plank that leans keeps its measures", "size [2, 0.2, 0.05], turned, so it takes up [1.75705, 0.2, 1.0433]" in text, text)
    text = tools.run("update_object", {"name": "Plank", "rotation": [0, 0, 45]})[0]
    check("also when it is turned", "size [" not in text.split("MEASURED")[1] and "it takes up [1.5556" in text, text)
    ball = tools.run("add_object", {"shape": "SPHERE", "name": "Ball", "size": [1, 1, 1], "location": [9, 0, 0.5], "rotation": [30, 20, 10]})[0]
    check("a turned ball stands on the floor", "NOTE" not in ball and "turned, so" not in ball, ball)


def made_again():
    """A second set of the same things, made beside the first one and not in its place."""
    empty()
    ring = "add_object", {"shape": "TORUS", "name": "Ring", "size": [0.024, 0.024, 0.003], "hole": 0.018, "location": [0, 0, 0.0015]}
    stone = "add_object", {"shape": "SPHERE", "name": "Stone", "size": [0.0015] * 3, "location": [0.012, 0, 0.00075]}
    circle = "repeat", {"names": ["Stone"], "how": "CIRCLE", "count": 12, "radius": 0.012, "centre": [0, 0, 0.00075]}
    again = [("add_object", {"shape": "SPHERE", "name": "Diamond_{:03d}".format(i + 1), "size": [0.0015] * 3, "location": [
        0.012 * math.cos(i * math.pi / 6), 0.012 * math.sin(i * math.pi / 6), 0.0013]}) for i in range(12)]
    faults, work = after("a gold ring with twelve stones", ring, stone, circle, *again)
    said = next((text for key, text in faults.items() if key[0] == "again"), "")
    check("stones made twice are one fault", kinds(faults).count("again") == 1 and "11 more pairs" in said, faults)
    names = json.loads(said[said.index("["):said.rindex("]") + 1]) if said else []
    do(work, ("delete_objects", {"names": names}))
    left = [o.name for o in bpy.data.objects if o.name.startswith(("Stone", "Diamond"))]
    check("done as it says, twelve are left", len(left) == 12 and "again" not in kinds(work.faults()), (names, left, work.faults()))
    faults, work = after("grass", box("Ground", [1, 1, 0.02], [0, 0, -0.01]), box("Blade", [0.01, 0.01, 0.1], [0, 0, 0.05]),
                         ("repeat", {"names": ["Blade"], "how": "SCATTER", "count": 400, "on": "Ground"}))
    check("things set out closely are not", "again" not in kinds(faults), faults)
    faults, work = after("a cross", box("Bar", [2, 0.1, 0.1], [9, 0, 0.05]), ("add_object", {
        "shape": "CUBE", "name": "Bar 2", "size": [2, 0.1, 0.1], "location": [9, 0, 0.05], "rotation": [0, 0, 90]}))
    check("nor are bars that cross", "again" not in kinds(faults), faults)


def ground_is_no_table():
    empty()
    trees = [box("Tree {:d}".format(i), [2, 2, 6], [x, y, 3], "CONE") for i, (x, y) in enumerate(((-9, -9), (9, -9), (9, 9), (-9, 9)))]
    faults, _ = after("a house with trees", box("Ground", [30, 30, 0], [0, 0, 0], "PLANE"), box("House", [8, 8, 5], [0, 0, 2.5]), *trees)
    check("a house and trees on their ground are right", not faults, faults)
    empty()
    faults, _ = after("a tower", box("Plate", [200, 200, 0], [0, 0, 0], "PLANE"), box("Tower", [20, 20, 60], [0, 0, 30]),
                      box("Skirt", [22, 22, 2], [0, 0, 1]), box("Porch", [4, 3, 3], [0, -12, 1.5]))
    check("nor is a plate without that name lifted onto a tower", "lies" not in kinds(faults), faults)
    empty()
    faults, _ = after("a table", *(box("Leg {:d}".format(i), [0.06, 0.06, 0.7], [x, y, 0.35]) for i, (x, y) in enumerate(
        ((-0.7, -0.35), (0.7, -0.35), (0.7, 0.35), (-0.7, 0.35)))), box("Top", [1.6, 0.9, 0.04], [0, 0, 0.02]))
    check("a table top at the feet of its legs still is found", ("lies", "Top") in faults, faults)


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


def without_material():
    """Things that stay grey among others that do not are noticed, and nothing is said where it does not matter."""
    def box_(name, x):
        return box(name, [1, 1, 1], [x, 0, 0.5])

    def after(*args, **more):
        return globals()["after"](*args, dressed=False, **more)[0]
    wood = ("set_material", {"names": ["A"], "color": "#805030"})
    empty()
    found = after("Make two boxes", box_("A", 0), box_("B", 3), wood)
    check("one of two has no material", "B" in found.get(("bare", ""), "") and "A" not in found[("bare", "")].split("No material on ")[1][:3], found)
    empty()
    check("both have one", "bare" not in kinds(after("Make two boxes", box_("A", 0), box_("B", 3), wood, ("set_material", {"names": ["B"], "color": "#104080"}))), "")
    empty()
    check("a single box may be grey", "bare" not in kinds(after("Add a box", box_("A", 0))), "")
    empty()
    check("a red one may not", "bare" in kinds(after("Add a red box", box_("A", 0))), "")
    empty()
    check("nor three of them", "bare" in kinds(after("Build steps", box_("A", 0), box_("B", 3), box_("C", 6))), "")
    empty()
    check("unless only the form is wanted", "bare" not in kinds(after("Build steps, without materials", box_("A", 0), box_("B", 3), box_("C", 6))), "")
    empty()
    found = after("Make a wooden box", box_("New", 3), ("set_material", {"names": ["New"], "color": "#805030"}), ("transform", {"name": "Old", "location": [-3, 0, .5]}), before=[box_("Old", -6)])
    check("what was grey before is left alone", "bare" not in kinds(found), found)
    empty()
    found = after("Make a wooden frame", box_("A", 0), wood, box("Gap", [.6, 2, .6], [0, 0, .5]), ("combine", {"name": "A", "other": "Gap", "how": "CUT"}))
    check("where something was cut out, the inside is of the same material", not found and len(bpy.data.objects["A"].data.polygons) > 6, (found, list(bpy.data.objects["A"].data.materials)))
    empty()
    tools.run(*box_("Two", 0))
    tools.run("set_material", {"names": ["Two"], "color": "#805030"})
    work = verify.Check("Move the box")
    work.starts()
    bpy.data.objects["Two"].data.materials.append(None)
    for face in list(bpy.data.objects["Two"].data.polygons)[:2]:
        face.material_index = 1
    bpy.data.objects["Two"].location.x = 1
    work.saw("transform", {"name": "Two"}, "", False, changes=True)
    found = work.faults()
    check("a third of the surface without one", "33 %" in found.get(("bare", "Two"), ""), found)
    bpy.data.objects["Two"].data.materials.clear()
    check("a material that got lost", ("bare", "") in work.faults(), work.faults())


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


def outdoors():
    """In a landscape things stand on the ground that is there, not on z 0."""
    from ui_aratasi.assistant import land
    empty()
    faults, work = after("a meadow by a lake with trees and rocks", ("landscape", {"kind": "PLAIN", "size": 400, "water": -2, "detail": 1}),
                         ("grow", {"kind": "OAK", "count": 30}), ("grow", {"kind": "ROCK", "count": 30}),
                         ("grow", {"kind": "GRASS", "count": 200, "radius": 20}), ("grow", {"kind": "FLOWERS", "count": 60, "radius": 20}), ("grow", {"kind": "BUSH", "count": 20}), ("set_lighting", {"preset": "SUNSET"}))
    check("land, a lake, trees and rocks pass", not faults, faults)
    here = land.of(bpy.context.scene)
    grid = [(x, y, land.height_at(here, x, y)) for x in range(-150, 151, 15) for y in range(-150, 151, 15)]
    deep, high = min(grid, key=lambda row: row[2]), max(grid, key=lambda row: row[2])
    check("there is a lake and a hill to try it on", deep[2] < -2.5 and high[2] > 1, (deep, high))
    do(work, box("On the hill", [1, 1, 1], [high[0], high[1], high[2] + 0.5]), box("Boat", [2, 5, 1], [deep[0], deep[1], -1.8]), box("In the lake", [1, 1, 1], [deep[0] + 5, deep[1], land.height_at(here, deep[0] + 5, deep[1]) + 0.5]))
    faults = {key: text for key, text in work.faults().items() if key[0] in {"under", "air", "sunk", "tips"}}
    check("what stands on a hill, swims or lies in the lake passes", not faults, faults)
    do(work, box("Buried", [1, 1, 1], [high[0] + 6, high[1], high[2] - 2]), box("Hanging", [1, 1, 1], [deep[0], deep[1] + 30, 4]))
    faults = work.faults()
    check("what is in the ground is found, with the height of the ground there", "under the ground, which is at z" in faults.get(("under", "Buried"), ""), faults)
    check("and what hangs over the water, too", ("air", "Hanging") in faults, faults)


def a_film_with_somebody():
    empty()
    tools.run("furnish", {"kind": "CHAIR", "name": "Chair"})
    told = tools.run("add_person", {"kind": "WOMAN", "name": "Eva", "location": [0, 0, 0]})[0]
    check("somebody who is put into a chair is noticed", "WARNING: Eva stands where Chair is" in told, told[-300:])
    tools.run("update_object", {"name": "Eva", "location": [0, -2, 0]})
    told = tools.run("add_person", {"kind": "MAN", "name": "Tom", "location": [2, -2, 0]})[0]
    check("beside it is fine", "WARNING" not in told, told[-300:])
    tools.run("delete_objects", {"names": ["Tom"]})
    shot = ("film", {"subject": "Eva", "framing": "WHOLE", "first_frame": 1, "seconds": 16})
    request = "Make a film of Eva who sits down on the chair"
    faults, work = after(request, ("act", {"name": "Eva", "motion": "SIT", "on": "Chair"}), shot)
    check("a film that goes on when all is over is found", ("film", "tail") in faults and "small_motion ALIVE" in faults["film", "tail"], faults)
    do(work, ("small_motion", {"kind": "ALIVE", "name": "Eva"}))
    check("not when she lives on", ("film", "tail") not in work.faults(), work.faults())
    if sys.platform == "win32":
        told = tools.run("speak", {"text": "Good evening, my friends."})[0]
        check("a voice from nowhere is told of at once", 'name "Eva"' in told, told)
        faults, work = after("Eva says: Good evening, my friends.", ("speak", {"text": "Good evening, my friends."}))
        check("and found at the end", ("sound", "nobody") in faults, faults)
        faults, _work = after("A narrator says good evening, my friends", ("speak", {"text": "Good evening, my friends."}))
        check("a narrator needs no mouth", ("sound", "nobody") not in faults, faults)
        do(work, ("speak", {"text": "Good evening, my friends.", "name": "Eva"}))
        from ui_aratasi.assistant import mixing
        check("said by her it takes its place", len(mixing.ours()) == 1 and ("sound", "nobody") not in work.faults(), (len(mixing.ours()), work.faults()))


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
        for choice in ("anthropic", "ollama", *providers.SERVICES, *assistant.PROGRAMS):
            empty()
            assistant.reset()
            state.data.update(assistant_provider=choice, assistant_check=True, assistant_ask_first=False)
            model = Scripted([box("Box", [1, 1, 1], [0, 0, 0.5]), ("set_material", {"names": ["Box"], "color": "#805030"})], "I made it.", "ALL RIGHT")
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


for part in (good_work, bad_work, out_of_sight, set_out_together, copies_follow, turned_things, made_again, ground_is_no_table, pieces, stray_changes, without_material, outdoors, movement, a_film_with_somebody, broken_shapes, the_loop, every_model_gets_them, it_waits):
    common.section(part)
common.finish()
