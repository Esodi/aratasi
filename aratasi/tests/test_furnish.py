# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Ready furniture, rooms and houses: their size, their shape, where they are put, and that people can use them.

    aratasi --background --factory-startup --python-exit-code 1 --python test_furnish.py

The environment variable PARTS names the parts to run, so that they can run side by side; without it all of them run.
"""

import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bmesh  # noqa: E402
import bpy  # noqa: E402
import numpy as np  # noqa: E402
import common  # noqa: E402
from common import check  # noqa: E402
from mathutils import Vector  # noqa: E402


def run(tool, /, _fails=False, **arguments):
    from ui_aratasi.assistant import tools
    text, _image, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments), False, text)
    return text


def bounds(name):
    from ui_aratasi import motion
    bpy.context.view_layer.update()
    return motion._bounds(bpy.data.objects[name])


def near(a, b, tolerance=0.002):
    return all(abs(p - q) <= tolerance for p, q in zip(a, b))


def faults(obj):
    """What is wrong with a shape: broken faces, loose points, and closed parts that are inside out."""
    mesh = obj.data.copy()
    broken = mesh.validate()
    work = bmesh.new()
    work.from_mesh(mesh)
    loose = sum(not v.link_faces for v in work.verts)
    flat = sum(f.calc_area() < 1e-12 for f in work.faces)
    turned, left = 0, set(work.verts)
    while left:
        part, new = set(), [left.pop()]
        while new:
            v = new.pop()
            part.add(v)
            for edge in v.link_edges:
                other = edge.other_vert(v)
                if other in left:
                    left.remove(other)
                    new.append(other)
        faces = {f for v in part for f in v.link_faces}
        if all(edge.is_manifold for f in faces for edge in f.edges):
            volume = 0.0
            for f in faces:
                first = f.verts[0].co
                for a, b in zip(f.verts[1:], f.verts[2:]):
                    volume += first.dot(a.co.cross(b.co)) / 6
            turned += volume < -1e-12
    work.free()
    bpy.data.meshes.remove(mesh)
    return {key: value for key, value in (("broken", broken), ("loose", loose), ("flat", flat), ("inside out", turned)) if value}


def fresh():
    """An empty scene: the cube that is there at the start would stand in the way."""
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def every_kind():
    from ui_aratasi.assistant import furnish
    for kind, usual in furnish.SIZES.items():
        for size in (usual, [round(v * f, 3) for v, f in zip(usual, (1.35, 0.8, 1.2))]):
            fresh()
            run("furnish", kind=kind, name="Thing", size=list(size), **({"location": [0, 0, 0]} if kind == 'PENDANT' else {}))
            obj = bpy.data.objects.get("Thing")
            if obj is None:
                check(kind + " is made", False)
                continue
            low, high = bounds("Thing")
            tolerance = 0.007 if kind == 'ROOM' else 0.002
            check("{:s} {!s} is exactly that large".format(kind, list(size)), near(high - low, size, tolerance) and abs(low.z) < 0.007, (high - low, low))
            check("{:s} {!s} is a sound shape".format(kind, list(size)), not faults(obj), faults(obj))
            check("{:s} has what it is made of".format(kind), obj.material_slots and all(slot.material for slot in obj.material_slots))


def nothing_loose():
    """No part of any piece hangs beside the others, in any usual size."""
    from ui_aratasi.assistant import furnish, tools, verify
    loose = []
    for kind, usual in furnish.SIZES.items():
        if kind in {'ROOM', 'HOUSE', 'PICTURE', 'CURTAINS'}:
            continue
        for share in ((1, 1, 1), (0.8, 0.9, 0.9), (1.5, 1.1, 1.1)):
            fresh()
            work = verify.Check("a piece of furniture")
            work.starts()
            arguments = {"kind": kind, "name": "Piece", "size": [round(a * b, 3) for a, b in zip(usual, share)], "location": [0, 0, 1.8 if kind == 'PENDANT' else 0]}
            text, _picture, bad = tools.run("furnish", arguments)
            work.saw("furnish", arguments, text, bad, changes=True)
            loose += [(kind, share, text[:300]) for text in ([text] if bad else [t for key, t in work.faults().items() if key[0] in {"air", "under", "tips", "sunk", "lies"}])]
    check("every piece of furniture holds together", not loose, loose)


def rooms():
    fresh()
    text = run("furnish", kind="ROOM", name="Room", size=[6, 5, 2.7])
    check("says how large it is inside", "x -2.88 to 2.88" in text and "BACK door" in text, text)
    door = bpy.data.objects.get("Room door")
    check("the door is a thing of its own and belongs to the room", door is not None and door.parent == bpy.data.objects["Room"])
    text = run("furnish", kind="SOFA", room="Room", wall="LEFT", name="Sofa")
    low, high = bounds("Sofa")
    check("its back is at the wall", abs(low.x - (-2.88 + 0.016)) < 0.003 and near(high - low, (0.92, 2.1, 0.82)), (low, high))
    front = bpy.data.objects["Sofa"].matrix_world.to_3x3() @ Vector((0, -1, 0))
    check("it looks into the room", front.x > 0.999, front)
    run("furnish", kind="CABINET", room="Room", wall="LEFT", name="Cabinet", size=[1.2, 0.45, 0.8])
    low_, high_ = bounds("Cabinet")
    check("the next one finds a free place beside it", low_.y > high.y - 0.001 or high_.y < low.y + 0.001, (low_, high_))
    text = run("furnish", kind="DESK", room="Room", wall="LEFT", name="Desk", along=0)
    check("says what is in the way and what is free", "in the way of Sofa" in text and "Free for its middle" in text, text)
    text = run("furnish", kind="SHELF", room="Room", wall="LEFT", name="Shelf", size=[3.5, 0.3, 1.9], _fails=True)
    check("no place left is said", "no place left" in text, text)
    text = run("furnish", kind="BED", room="Room", wall="FRONT", _fails=True)
    check("the open side has no wall", "is open" in text, text)
    text = run("furnish", kind="SHELF", room="Room", wall="BACK", name="Shelf 2")
    low, high = bounds("Shelf 2")
    hole = next(a for a in json.loads(bpy.data.objects["Room"]["aratasi_room"])["openings"] if a["kind"] == 'DOOR')
    check("it keeps off the door", high.x < hole["at"] - hole["width"] / 2 or low.x > hole["at"] + hole["width"] / 2, (low, high, hole))
    run("furnish", kind="PICTURE", wall="RIGHT", name="Picture")
    low, high = bounds("Picture")
    check("with one room its name is not needed, and a picture hangs", abs(high.x - 2.8795) < 0.002 and abs(low.z - 1.2) < 0.001, (low, high))
    text = run("furnish", kind="CURTAINS", room="Room", wall="LEFT", name="Curtains")
    low, high = bounds("Curtains")
    check("curtains go to the window and are wider", abs((low.y + high.y) / 2) < 0.01 and high.y - low.y > 1.7, (low, high))
    # A room that is turned and stands elsewhere.
    run("furnish", kind="ROOM", name="Other", size=[4, 4, 2.6], location=[12, 3, 0], turn=30)
    run("furnish", kind="BED", room="Other", wall="BACK", name="Bed", size=[1.0, 2.1, 0.9], along=-1)
    into = bpy.data.objects["Other"].matrix_world.inverted()
    bpy.context.view_layer.update()
    corners = [into @ (bpy.data.objects["Bed"].matrix_world @ Vector(c)) for c in bpy.data.objects["Bed"].bound_box]
    check("a turned room turns what stands in it", abs(max(c.y for c in corners) - (1.88 - 0.016)) < 0.003 and max(c.x for c in corners) < 1.88, corners)
    text = run("furnish", kind="ROOM", openings=[{"kind": "DOOR", "wall": "BACK", "at": 2.4}], _fails=True)
    check("an opening that does not fit is explained", "does not fit" in text and "along x" in text, text)
    text = run("furnish", kind="ROOM", openings=[{"kind": "DOOR", "wall": "BACK"}, {"kind": "WINDOW", "wall": "BACK", "at": 0.5}], _fails=True)
    check("two openings cannot overlap", "overlaps" in text, text)
    run("furnish", kind="ROOM", name="Closed", size=[4, 4, 2.6], location=[-12, 0, 0], open=[])
    run("furnish", kind="PENDANT", name="Lamp", room="Closed")
    low, high = bounds("Lamp")
    check("a lamp hangs from the ceiling", abs(high.z - 2.6) < 0.008 and abs((low.x + high.x) / 2 + 12) < 0.01, (low, high))


def as_it_is_said():
    """What small models say, and what they mean by it."""
    from ui_aratasi.assistant import acting, face, mixing, skeleton
    fresh()
    text = run("furnish", kind="ROOM", name="Den", size=[4, 4, 2.6], openings=[{"kind": "WINDOW", "wall": "FRONT", "width": 2}])
    check("a wall that gets a window is there", "FRONT window" in text and "left open to look in: TOP" in text, text)
    text = run("furnish", kind="ROOM", name="Other", open=["FRONT"], openings=[{"kind": "WINDOW", "wall": "FRONT"}], _fails=True)
    check("if it is to be open too, it says what to do", "LEFT" in text and "take FRONT out of open" in text, text)
    text = run("furnish", kind="CHAIR", name="Seat", around="Den", count=1, size=[0.5, 0.5, 0.5])
    low, high = bounds("Seat")
    check("a chair around a room is in it", low.y > -1.9 and high.y < 1.9 and "around is for tables" in text, (low, high, text))
    check("a chair that is too low is told", "too low" in text and "0.86 m" in text, text)
    run("furnish", kind="RUG", name="Rug", size=[1.6, 1.6, 0.01], location=[0, 0, 0])
    check("a rug goes under the chair, not on it", bounds("Rug")[1].z < 0.05, bounds("Rug"))
    run("add_person", kind="WOMAN", name="Eva", height=1.65, location=[0, -1.4, 0])
    text = run("act", name="Eva", motion="WALK", to=[0, 0, 0], _fails=True)
    check("nobody walks onto a low chair", "motion SIT" in text, text)
    text = run("act", name="Eva", motion="SIT", on="Seat")
    check("but sits on it", "sits down on Seat" in text, text)
    text = run("small_motion", kind="EXPRESSION", name="Eva", expression="SMILE")
    rig = skeleton.of(bpy.data.objects["Eva"])
    begins = acting.arrives(bpy.data.objects["Eva"])
    check("what it does next waits until it sits", begins > 24 and json.loads(rig[face.TAG])["faces"][-1][0] == begins and "has done what it does before" in text, (begins, text))
    if sys.platform == "win32":
        text = run("speak", name="Eva", text="Good evening.")
        check("also what it says", mixing.ours()[0][1]["first"] == begins and "It waits until Eva" in text, text)


def tables():
    fresh()
    run("furnish", kind="TABLE", name="Table", location=[3, 2, 0], turn=25)
    text = run("furnish", kind="CHAIR", name="Seat", around="Table", count=6)
    seats = [o for o in bpy.data.objects if o.name.startswith("Seat")]
    check("six chairs, one shape", len(seats) == 6 and len({o.data.name for o in seats}) == 1, text)
    bpy.context.view_layer.update()
    middle = Vector((3, 2, 0))
    into = bpy.data.objects["Table"].matrix_world.inverted()
    facing = []
    for seat in seats:
        way = (into.to_3x3() @ seat.matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
        at = into @ seat.matrix_world.translation
        axis = 0 if abs(way.x) > 0.5 else 1
        facing.append(way[axis] * at[axis] < 0 and abs(at[axis]) > (0.8 if axis == 0 else 0.45))
    check("they look at the table and stand outside it", all(facing), facing)
    apart = min((a.location - b.location).length for a in seats for b in seats if a != b)
    check("none stands in another", apart > 0.5, apart)
    text = run("furnish", kind="CHAIR", name="More", around="Table", count=20, _fails=True)
    check("too many is said", "do not fit" in text, text)
    run("furnish", kind="TABLE", name="Round", shape="ROUND", size=[1.2, 1.2, 0.74], location=[-4, 0, 0])
    run("furnish", kind="STOOL", name="Stool", around="Round", count=5)
    bpy.context.view_layer.update()
    reach = {round((o.location - Vector((-4, 0, 0))).length, 3) for o in bpy.data.objects if o.name.startswith("Stool")}
    check("around a round one they stand in a circle", len(reach) == 1 and middle, reach)
    run("furnish", kind="LAMP", name="Lamp", size=[0.3, 0.3, 0.48], location=[-4, 0, 0.74])
    check("a lamp stands on the table", abs(bounds("Lamp")[0].z - 0.74) < 0.002, bounds("Lamp")[0])
    run("furnish", kind="RUG", name="Rug", location=[0, -6, 0])
    run("furnish", kind="ARMCHAIR", name="Armchair", location=[0, -6, 0])
    check("a chair stands on the rug", abs(bounds("Armchair")[0].z - 0.0115) < 0.002, bounds("Armchair")[0])


def off_the_walls(name, wide, deep, low, high):
    """How far into the room, in metres, something of the building stands that should be at its walls."""
    obj = bpy.data.objects[name]
    points = np.empty(len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)
    points = points[(points[:, 2] > low) & (points[:, 2] < high)]
    return float(np.minimum(wide / 2 - abs(points[:, 0]), deep / 2 - abs(points[:, 1])).max())


def in_the_walls():
    every = [{"kind": kind, "wall": wall, "at": at} for wall in ("FRONT", "RIGHT", "BACK", "LEFT") for kind, at in (("DOOR", -1.2), ("WINDOW", 1.2))]
    fresh()
    run("furnish", kind="ROOM", name="Room", size=[7, 6, 2.7], open=[], openings=every)
    check("frames of doors and windows are in their walls, on every side", off_the_walls("Room", 7, 6, 0.2, 2.4) < 0.3, off_the_walls("Room", 7, 6, 0.2, 2.4))
    run("furnish", kind="ROOM", name="Plain", size=[7, 6, 2.7], location=[20, 0, 0])
    check("also in a room as it comes", off_the_walls("Plain", 7, 6, 0.2, 2.4) < 0.3, off_the_walls("Plain", 7, 6, 0.2, 2.4))
    run("furnish", kind="HOUSE", name="Home", size=[9, 7, 5], floors=1, location=[0, 20, 0])
    low = min(v.co.z for v in bpy.data.objects["Home"].data.vertices)
    # Its size goes from edge to edge of the roof, which is 0.42 m over the walls.
    check("and in a house", off_the_walls("Home", 9, 7, low + 0.4, low + 2.0) < 0.9, off_the_walls("Home", 9, 7, low + 0.4, low + 2.0))


def houses():
    from ui_aratasi.assistant import land
    fresh()
    run("furnish", kind="HOUSE", name="Home")
    run("furnish", kind="HOUSE", name="Tower", size=[14, 14, 38], roof="FLAT", walls="CONCRETE", location=[25, 20, 0])
    run("furnish", kind="TABLE", name="Table", location=[0, 0, 0.12])
    check("a table stands on the floor of the house", abs(bounds("Table")[0].z - 0.12) < 0.004, bounds("Table")[0])
    text = run("landscape", kind="HILLS", size=120, seed=3)
    here = land.of(bpy.context.scene)
    foot = bounds("Home")[0].z
    heights = [land.height_at(here, x, y) - foot for x in (-5, -2, 0, 2, 5) for y in (-4.3, 0, 4)]
    check("the ground is level all around, also at the door", max(map(abs, heights)) < 0.02, heights)
    run("furnish", kind="FENCE", name="Fence", points=[[-12, -9, 0], [0, -9, 0], [12, -12, 0]])
    fence = bpy.data.objects["Fence"]
    check("a fence follows the ground", bounds("Fence")[1].z - bounds("Fence")[0].z > 1.1, bounds("Fence"))
    over = [(fence.matrix_world @ v.co) for v in list(fence.data.vertices)[::37]]
    gaps = [p.z - (land.height_at(here, p.x, p.y) or 0) for p in over]
    check("nowhere higher than itself above it", max(gaps) < 1.06 and min(gaps) > -0.45, (min(gaps), max(gaps)))
    text = run("furnish", kind="HOUSE", size=[8, 6, 3], floors=3, _fails=True)
    check("three floors in 3 m are refused", "too low" in text or "do not work" in text, text)


def people():
    from ui_aratasi.assistant import tools
    fresh()
    run("furnish", kind="ROOM", name="Room", size=[6, 5, 2.6], openings=[{"kind": "DOOR", "wall": "BACK", "at": 0, "width": 1.0}])
    run("add_person", kind="MAN", name="Tom", height=1.8, location=[0, 0, 0])
    text = tools.run("act", {"name": "Tom", "motion": "WALK", "path": [[0, 4.5, 0]]})[0]
    check("a closed door is in the way", "Room door" in text, text)
    fresh()
    run("furnish", kind="ROOM", name="Room", size=[6, 5, 2.6], openings=[{"kind": "DOOR", "wall": "BACK", "at": 0, "width": 1.0}])
    run("update_object", name="Room door", rotation=[0, 0, bpy.data.objects["Room door"].rotation_euler.z * 180 / math.pi + 95])
    run("add_person", kind="MAN", name="Tom", height=1.8, location=[0, 0, 0])
    text = tools.run("act", {"name": "Tom", "motion": "WALK", "path": [[0, 4.5, 0]]})[0]
    check("he walks through the open one", "NOTE" not in text or "Room" not in text.split("NOTE", 1)[1].split("\n")[0], text)


def sitting(kinds=("CHAIR", "ARMCHAIR", "SOFA")):
    for kind in kinds:
        fresh()
        run("furnish", kind=kind, name="Seat", location=[0, 2, 0])
        run("add_person", kind="WOMAN", name="Eva", height=1.68, location=[0, 0, 0])
        text = run("act", name="Eva", motion="SIT", on="Seat")
        gap = float(text.split("with ")[1].split(" m between")[0]) if " m between" in text else 0.0
        check("she sits on a " + kind.lower(), "sits down on Seat" in text and abs(gap) < (0.055 if kind in {"ARMCHAIR", "SOFA"} else 0.03), text[:300])  # Cushions give way.


def sitting_too():
    sitting(("BENCH", "STOOL"))


def no_false_alarms():
    from ui_aratasi.assistant import tools, verify
    fresh()
    work = verify.Check("Furnish a living room")
    steps = [("furnish", {"kind": "ROOM", "name": "Room", "size": [6, 4.8, 2.7]})]
    steps += [("furnish", {"kind": kind, "wall": wall}) for kind, wall in (
        ("SOFA", "BACK"), ("SHELF", "RIGHT"), ("CABINET", "RIGHT"), ("CURTAINS", "LEFT"), ("POT_PLANT", "LEFT"))]
    steps += [("furnish", {"kind": "PICTURE", "wall": "BACK", "up": 1.35}), ("furnish", {"kind": "RUG", "location": [0, 0, 0]}),
              ("furnish", {"kind": "TABLE", "name": "Table", "location": [0, 0.2, 0], "size": [1.1, 0.6, 0.42]}),
              ("furnish", {"kind": "ARMCHAIR", "location": [1.6, -0.6, 0], "turn": -70}), ("furnish", {"kind": "LAMP", "location": [-2.2, 1.9, 0]}),
              ("set_lighting", {"preset": "DAY", "sun_from": -100}), ("set_camera", {"location": [0, -5.5, 1.5], "look_at": [0, 0, 1.2], "lens": 26})]
    for name, arguments in steps:
        work.starts()
        text, _image, failed = tools.run(name, arguments)
        work.saw(name, arguments, text, failed, changes=True)
        check("{:s} {!s} works".format(name, arguments.get("kind", "")), not failed and "DEVIATION" not in text, text)
    text = run("check_scene")
    check("the checks find nothing wrong with a furnished room", "nothing" in text, text)
    found = work.faults()
    check("nor does the check at the end of a request", not found, found)


for part in (every_kind, nothing_loose, rooms, as_it_is_said, in_the_walls, tables, houses, people, sitting, sitting_too, no_false_alarms):
    if part.__name__ in os.environ.get("PARTS", part.__name__).split():
        common.section(part)
common.finish()
