# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Whether the assistant's tools and checks work the same at every size, from a table of a millimetre to one of
100 kilometres, and with thousands of parts and a million points.
"""

import base64
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy
from mathutils import Vector

import common
from common import check
from ui_aratasi import copies, motion, stages
from ui_aratasi.assistant import base, feedback, meshes, precision, sculpting, tools, verify
from ui_aratasi.assistant.base import ToolError

OUT = common.out_folder()
SIZES = (0.001, 0.01, 1.0, 1000.0, 100000.0)


def empty():
    stages.set_mode('OBJECT')  # Removing a shape in the middle of editing it would leave its points in memory.
    for data in (bpy.data.objects, bpy.data.materials, bpy.data.images, bpy.data.meshes, bpy.data.node_groups):
        for item in list(data):
            data.remove(item)


def run(tool, /, **arguments):
    return tools.run(tool, arguments)


def picture(name, **arguments):
    text, image, bad = run("look", **arguments)
    if bad or not image:
        return text, None
    path = os.path.join(OUT, name + ".png")
    with open(path, "wb") as handle:
        handle.write(base64.b64decode(image))
    loaded = bpy.data.images.load(path)
    pixels = numpy.empty(len(loaded.pixels), numpy.float32)
    loaded.pixels.foreach_get(pixels)
    bpy.data.images.remove(loaded)
    return text, pixels.reshape(-1, 4)[:, :3]


def a_table_of_any_size():
    looks = {}
    for k in SIZES:
        empty()

        def at(*values, k=k):
            return [v * k for v in values]

        here = "at {:g}: ".format(k)
        follow = verify.Check("Make a table")
        follow.starts()
        steps = [("add_object", dict(shape="CUBE", name="Top", size=at(0.8, 0.6, 0.04), location=at(0, 0, 0.43)))]
        steps += [("add_object", dict(shape="CYLINDER", name="Leg {:d}".format(i), size=at(0.05, 0.05, 0.41), location=at(x, y, 0.205)))
                  for i, (x, y) in enumerate(((-0.35, -0.25), (0.35, -0.25), (-0.35, 0.25), (0.35, 0.25)))]
        steps += [
            ("add_object", dict(shape="CYLINDER", name="Drill", size=at(0.1, 0.1, 0.04), location=at(0, 0, 0.43))),
            ("combine", dict(name="Top", other="Drill", how="CUT")), ("add_modifier", dict(name="Top", kind="BEVEL", amount=0.004 * k)),
            ("set_material", dict(names=["Top"], preset="OAK", pattern_size=0.05 * k)),
            ("paint", dict(name="Top", color="#FF0000", width=0.02 * k, strokes=[{"points": [at(-0.39, 0.1, 0.45), at(0.39, 0.1, 0.45)]}])),
            ("set_material", dict(names=["Leg {:d}".format(i) for i in range(4)], color="#805030")),
            ("place", dict(name="Leg 0", against="Top", z={"mine": "MAX", "theirs": "MIN"})), ("measure", dict(name="Top", other="Leg 1")),
            ("check_scene", dict(name="Top"))]
        said = {}
        for tool, arguments in steps:
            text, _image, bad = run(tool, **arguments)
            said[tool] = text
            if bad or "DEVIATION" in text or "WARNING" in text:
                check(here + tool, False, text[:400])
            follow.saw(tool, arguments, text, bad, changes=tool not in tools.READ_ONLY)
        check(here + "the hole goes through", "1.6% " not in said["combine"] and abs(
            float(said["combine"].split(" to ")[1].split(" ")[0]) / k ** 3 - 0.0188867) < 2e-5, said["combine"][:200])
        area = float(said["paint"].split("about ")[1].split(" ")[0]) / k ** 2
        check(here + "the stripe has its size", 0.010 < area < 0.0165, area)
        check(here + "nothing is wrong with right work", not follow.faults(), follow.faults())
        text, pixels = picture("table_{:g}".format(k))
        looks[k] = pixels
        check(here + "the picture shows it", pixels is not None and pixels.std() > 0.05, text)
        run("set_camera", location=at(1.5, -2, 1.2), look_at=at(0, 0, 0.3))
        eye = bpy.context.scene.camera
        away = eye.matrix_world.translation.length
        check(here + "the camera reaches from near to far", eye.data.clip_start < away * 0.5 and eye.data.clip_end > away * 1.4,
              (eye.data.clip_start, eye.data.clip_end, away))
        objects = bpy.data.objects
        for what, change, want in (
                ("a leg a little too low", lambda: setattr(objects["Leg 1"].location, "z", 0.155 * k), {"under", "sunk", "footing", "air"}),
                ("a top a little too high", lambda: setattr(objects["Top"].location, "z", 0.48 * k), {"air"}),
                ("a cup sunk into the top", lambda: run("add_object", shape="CYLINDER", name="Cup", size=at(0.08, 0.08, 0.1),
                                                        location=at(0.2, -0.1, 0.47)), {"sunk"}),
                ("the same thing twice", lambda: run("add_object", shape="CYLINDER", name="Leg 9", size=at(0.05, 0.05, 0.41),
                                                     location=at(0.35, 0.25, 0.205)), {"twice"})):
            old = {o.name: o.location.copy() for o in objects}
            change()
            bpy.context.view_layer.update()
            kinds = {key[0] for key in follow.faults()}
            check(here + what + " is found", bool(kinds & want), kinds)
            for obj in list(objects):
                if obj.name in old:
                    obj.location = old[obj.name]
                else:
                    objects.remove(obj)
            bpy.context.view_layer.update()
    plain = looks[1.0]
    for k in SIZES:
        check("the picture at {:g} is like the one at 1".format(k), looks[k] is not None and looks[k].shape == plain.shape and
              abs(looks[k] - plain).mean() < 0.02, looks[k] is not None and abs(looks[k] - plain).mean())


def light_and_the_real_camera():
    shades = {}
    for k in (0.01, 1.0, 1000.0):
        empty()
        run("add_object", shape="SPHERE", name="Ball", size=[k] * 3, location=[0, 0, k / 2])
        run("add_object", shape="PLANE", name="Ground", size=[k * 6, k * 6, 1])
        run("set_material", names=["Ball"], color="#C04030")
        run("set_material", names=["Ground"], color="#808080")
        run("set_lighting", preset="SOFT")
        run("set_camera")
        _text, pixels = picture("lit_{:g}".format(k))
        shades[k] = float(pixels.mean())
    check("light is as strong on every size", all(0.75 < shade / shades[1.0] < 1.33 for shade in shades.values()), shades)


def words_and_numbers():
    check("small numbers are not lost", base.rounded([0.00012345, 0.45000001, 3e-8]) == [0.0001234, 0.45, 0.0], base.rounded([0.00012345]))
    check("large numbers are not cut", base.figure(2034.5678) == "2034.568", base.figure(2034.5678))
    for words, metres in (("3 km", 3000), ("12 ft", 3.6576), ("6 feet", 1.8288), ("5 mm", 0.005), ("2 miles", 3218.688), ("7 yards", 6.4008),
                          ("9 inches", 0.2286), ("4 kilometres", 4000), ("8 millimeters", 0.008), ("2 m", 2), ("30 centimetres", 0.3)):
        match = verify._THIS_BIG.search("make it {:s} long".format(words))
        check(words, match is not None and abs(verify._amount(match)[0] - metres) < metres * 1e-6, match and verify._amount(match))
    empty()
    run("add_object", shape="CUBE", name="Gem", size=[0.001, 0.001, 0.001], location=[0, 0, 0.0005])
    expected = feedback.Expected("Gem", "height", 0.0012, lambda: bpy.data.objects["Gem"].dimensions.z)
    check("a fifth of a millimetre matters on a gem", not expected.measured()[1], expected.measured())
    follow = verify.Check("Make a ring")
    follow.starts()
    run("add_object", shape="TORUS", name="Ring", size=[0.02, 0.02, 0.004], location=[4000, 0, 0.002])
    check("fine work far out is warned about", any(key[0] == "far" for key in follow.faults()), follow.faults())


def the_same_again():
    empty()
    run("add_object", shape="CUBE", name="Window", size=[1.2, 0.1, 1.8], location=[0, 0, 1.9])
    text, _image, bad = run("repeat", names=["Window"], how="GRID", counts=[5, 1, 4], step=[1.5, 0, 3])
    made = [o for o in bpy.data.objects if o.name.startswith("Window")]
    check("a grid", not bad and len(made) == 20 and "0.3 in x, 1.2 in z" in text, text)
    check("they share one shape", len({o.data.name for o in made}) == 1)
    low, high = min(motion._bounds(o)[0].z for o in made), max(motion._bounds(o)[1].z for o in made)
    check("in the right places", abs(low - 1.0) < 1e-5 and abs(high - 11.8) < 1e-5, (low, high))
    text, _image, bad = run("repeat", names=["Window"], how="GRID", counts=[100, 100, 10], step=[1.5, 1, 3], name="Town")
    town = bpy.data.objects.get("Town")
    low, high = motion._bounds(town)
    check("a hundred thousand", not bad and town is not None and town[copies.TAG] == 99999, text)
    check("measured with their size", (low - Vector((-0.6, -0.05, 1.0))).length < 1e-3 and (high - Vector((149.1, 99.05, 29.8))).length < 1e-3,
          (low, high))
    started = time.perf_counter()
    check("they are seen", (picture("town", view="CORNER", style="SOLID")[1] is not None))
    check("and quickly", time.perf_counter() - started < 20, time.perf_counter() - started)
    text = run("get_scene")[0]
    check("the list of things says what it is", "Town" in text, text)

    empty()
    run("add_object", shape="CUBE", name="Step", size=[1, 0.3, 0.05], location=[1, 0, 0.1])
    text, _image, bad = run("repeat", names=["Step"], how="CIRCLE", count=17, centre=[0, 0, 0], angle=360, rise=3.2)
    last = bpy.data.objects["Step.016"]
    check("a spiral stair", not bad and (last.location - Vector((1, 0, 3.3))).length < 1e-4 and abs(
        (bpy.data.objects["Step.004"].location - Vector((0, 1, 0.9))).length) < 1e-4, (text, last.location))
    check("each step turned to the middle", abs(math.degrees(bpy.data.objects["Step.004"].rotation_euler.z) - 90) < 1e-3)
    empty()
    run("add_object", shape="TORUS", name="Band", size=[0.021, 0.021, 0.003], location=[0, 0, 0.4])
    run("add_object", shape="SPHERE", name="Stone", size=[0.0015] * 3)
    text, _image, bad = run("repeat", names=["Stone"], how="CIRCLE", count=12, on="Band")
    stones = [o for o in bpy.data.objects if o.name.startswith("Stone")]
    check("stones around a ring", not bad and len(stones) == 12 and all(
        abs(o.matrix_world.translation.xy.length - 0.0105) < 1e-6 and abs(o.matrix_world.translation.z - 0.4) < 1e-6 for o in stones), text)
    ways = sorted(math.degrees(math.atan2(o.matrix_world.translation.y, o.matrix_world.translation.x)) % 360 for o in stones)
    check("evenly around it", all(abs(b - a - 30) < 0.01 for a, b in zip(ways, ways[1:])), ways)
    text, _image, bad = run("repeat", names=["Stone"], how="CIRCLE", count=8, radius=0.011, centre=[0, 0, 0.4])
    stones = [o for o in bpy.data.objects if o.name.startswith("Stone")]
    run("add_object", shape="SPHERE", name="Gem", size=[0.001] * 3)
    band = verify.precision.bounds(bpy.data.objects["Band"])
    run("repeat", names=["Gem"], how="CIRCLE", count=6, on="Band", radius=0.011, centre=[0, 0, 0.001], as_one=True)
    gem, whole = bpy.data.objects["Gem"], bpy.data.objects["Gem copies"]
    check("a gem that was nowhere yet comes to the height of the ring", abs(gem.location.z - (band[0].z + band[1].z) / 2) < 1e-6 or abs(gem.location.z - 0.001) < 1e-6,
          (gem.location, band))
    before = copies.reach(whole)
    text, _image, bad = run("update_object", name="Gem", move_by=[0.001, 0, 0.0005])
    bpy.context.view_layer.update()
    after = copies.reach(whole)
    check("one light object goes along with the first", not bad and "Its 5 copies went along" in text and "DEVIATION" not in text and
          abs(after[1][2] - before[1][2] - 0.0005) < 1e-7 and abs(after[0][0] - before[0][0] + 0.001) < 1e-7, (text, before, after))
    before = after
    text, _image, bad = run("update_object", name="Gem", size=[0.002] * 3, keep="CENTER")
    after = copies.reach(whole)
    check("also in its size", not bad and abs(after[1][2] - before[1][2] - 0.0005) < 1e-6 and abs(before[0][0] - after[0][0] - 0.0005) < 1e-6, (text, before, after))
    for tool, given in (("set_material", {"names": ["Gem copies"], "preset": "GLASS"}), ("check_scene", {"name": "Gem copies"}),
                        ("add_modifier", {"name": "Gem copies", "kind": "BEVEL"})):
        text, _image, bad = run(tool, **given)
        check("the places of copies are no shape: " + tool, bad and "Do this to Gem instead" in text, text)
    before = copies.reach(whole)
    bpy.context.view_layer.objects.active = whole
    bpy.ops.object.mode_set(mode='EDIT')
    within = copies.reach(whole)
    check("their box is known while their places are edited", within is not None and (within[1] - before[1]).length < 1e-7, within)
    copies._known.clear()
    check("and nothing breaks if it is not", copies.reach(whole) is None and motion._bounds(whole) is not None)
    text, _image, bad = run("run_python", code="1 / 0", why="a test")
    check("nor in a step that fails there", bad and "ZeroDivisionError" in text, text)
    stages.set_mode('OBJECT')
    kept, feedback.Watch.report = feedback.Watch.report, lambda self, failed=False: 1 / 0
    try:
        text, _image, bad = run("delete_objects", names=["Nothing"])
    finally:
        feedback.Watch.report = kept
    check("a fault in the measuring of a failed step does not end the request", bad and "Nothing" in text, text)
    text, _image, bad = run("combine", name="Band", other="Gem", how="CUT")
    check("what copies are drawn from is not used up", bad and "Gem copies" in text and "Gem" in bpy.data.objects, text)
    text, _image, bad = run("delete_objects", names=["Gem"])
    check("nor removed alone", bad and "Gem copies too" in text and "Gem" in bpy.data.objects, text)
    text, _image, bad = run("delete_objects", names=["Gem", "Gem copies"])
    check("but with them", not bad and "Gem" not in bpy.data.objects, text)
    text = run("repeat", names=["Stone"], how="CIRCLE", count=8, radius=0.0115, on="Band")[0]
    check("stones that do not touch the ring are said", "WARNING" in text and "between them and Band" in text, text)
    text, _image, bad = run("repeat", names=["Stone"], how="CIRCLE", count=8, on="Band")
    check("set into it nothing is said", not bad and "WARNING" not in text, text)
    run("repeat", names=["Stone"], how="CIRCLE", count=12, on="Band")
    text, _image, bad = run("repeat", names=["Stone"], how="CIRCLE", count=8, radius=0.011, centre=[0, 0, 0.4])
    stones = [o for o in bpy.data.objects if o.name.startswith("Stone")]
    check("a second try takes the place of the first", not bad and len(stones) == 8 and "11 copies that were set out like this before" in text and all(
        abs(o.matrix_world.translation.xy.length - 0.011) < 1e-6 for o in stones), (len(stones), text))
    run("add_object", shape="CUBE", name="Rail", size=[0.1, 0.1, 1], location=[3, 0, 0.5])
    run("repeat", names=["Rail"], how="LINE", count=5, step=[0.5, 0, 0])
    run("repeat", names=["Rail"], how="LINE", count=4, step=[0, 0.5, 0])
    check("a line the other way is another one", len([o for o in bpy.data.objects if o.name.startswith("Rail")]) == 8)
    run("repeat", names=["Rail"], how="LINE", count=3, step=[0.7, 0, 0])
    check("one in the same direction is not", len([o for o in bpy.data.objects if o.name.startswith("Rail")]) == 6)

    # Rings and tubes at their inside measure, at any size and turned.
    for shape, size, hole in (("TORUS", [0.021, 0.021, 0.003], 0.018), ("CYLINDER", [0.2, 0.2, 6], 0.18), ("TORUS", [900, 900, 40], 800),
                              ("CYLINDER", [0.0012, 0.0012, 0.0001], 0.0006)):
        text, _image, bad = run("add_object", shape=shape, name="Ring", size=size, hole=hole, rotation=[90, 20, 0], location=[0, 50, 0])
        ring = bpy.context.view_layer.objects[text.split(",")[0].split(":")[0].replace("added ", "")]
        check("{:s} {:g} wide inside".format(shape.lower(), hole), not bad and "DEVIATION" not in text and abs(precision.hole(ring) - hole) < hole * 2e-3 and
              all(abs(a - b) < b * 2e-3 for a, b in zip(ring.dimensions, size)), (precision.hole(ring), tuple(ring.dimensions), text))
        bpy.data.objects.remove(ring)
    for shape in ("CUBE", "SPHERE", "CYLINDER"):
        run("add_object", shape=shape, name="Solid", size=[1, 1, 1])
        check("no hole in a {:s}".format(shape.lower()), precision.hole(bpy.data.objects["Solid"]) is None)
        bpy.data.objects.remove(bpy.data.objects["Solid"])
    text, _image, bad = run("add_object", shape="TORUS", name="Ring", size=[1, 1, 0.2], hole=1.5)
    check("a hole larger than the ring is refused", bad and "have to be" in text, text)

    run("add_object", shape="CYLINDER", name="Column", size=[0.4, 0.4, 3], location=[0, 0, 1.5])
    text, _image, bad = run("repeat", names=["Column"], how="CIRCLE", count=8, radius=5)
    columns = [o for o in bpy.data.objects if o.name.startswith("Column")]
    check("columns at a radius, still standing", not bad and len(columns) == 8 and all(
        abs(o.matrix_world.translation.xy.length - 5) < 1e-5 and abs(o.matrix_world.translation.z - 1.5) < 1e-6 for o in columns), text)
    text, _image, bad = run("set_material", names=["Column copies"], preset="STONE")
    check("a collection means all in it", not bad and "DEVIATION" not in text and all(o.active_material for o in columns), text)
    text, _image, bad = run("delete_objects", names=["Column copies"])
    check("removing copies leaves the first", not bad and "DEVIATION" not in text and [o.name for o in bpy.data.objects if o.name.startswith("Column")] == ["Column"],
          (text, len(bpy.data.objects)))

    empty()
    run("add_object", shape="SPHERE", name="Post", size=[0.1, 0.1, 1], location=[0, 5, 0.5])
    text, _image, bad = run("repeat", names=["Post"], how="LINE", count=11, to=[20, 5, 0.5])
    check("a fence to where it should end", not bad and (bpy.data.objects["Post.010"].location - Vector((20, 5, 0.5))).length < 1e-4 and
          (bpy.data.objects["Post.001"].location - Vector((2, 5, 0.5))).length < 1e-4, text)
    text, _image, bad = run("repeat", names=["Post"], how="LINE", count=10, step=[0.02, 0, 0])
    check("copies that run into each other are told", not bad and "WARNING" in text, text)

    empty()
    bpy.ops.curve.primitive_bezier_circle_add(radius=2)
    bpy.context.object.name = "Way"
    run("add_object", shape="TORUS", name="Link", size=[0.3, 0.2, 0.05], location=[0, 0, 3])
    text, _image, bad = run("repeat", names=["Link"], how="CURVE", path="Way", count=40)
    links = sorted((o for o in bpy.data.objects if o.name.startswith("Link")), key=lambda o: o.name)
    check("along a curve", not bad and len(links) == 40 and all(abs(o.location.xy.length - 2) < 0.02 for o in links), text)
    turned = [abs(o.matrix_world.to_3x3().col[0].normalized().dot(o.location.normalized())) for o in links]
    check("turned along it", max(turned) < 0.05, max(turned))
    gaps = [(a.location - b.location).length for a, b in zip(links, links[1:])]
    check("evenly", max(gaps) - min(gaps) < 0.01, (min(gaps), max(gaps)))

    empty()
    run("create_surface", name="Hill", x="u", y="v", z="5*exp(-(u*u+v*v)/200)", u=[-50, 50], v=[-50, 50])
    run("add_object", shape="CONE", name="Tree", size=[1, 1, 3], location=[0, 0, 60])
    check("ground faces upwards", min(face.normal.z for face in bpy.data.objects["Hill"].data.polygons) > 0)
    text, _image, bad = run("repeat", names=["Tree"], how="SCATTER", on="Hill", count=2000, apart=1.5, vary_turn=180, vary_size=0.3)
    shown = next((o for o in bpy.data.objects if copies.TAG in o), None)
    check("scattered over a hill", not bad and shown is not None and shown[copies.TAG] == 1999, text)
    points = numpy.array([shown.matrix_world @ v.co for v in shown.data.vertices])
    ground = 5 * numpy.exp(-(points[:, 0] ** 2 + points[:, 1] ** 2) / 200) + 1.5
    check("with their feet on it", abs(points[:, 2] - ground).max() < 0.05, abs(points[:, 2] - ground).max())
    near = [numpy.sort(numpy.linalg.norm(points - p, axis=1))[1] for p in points[:200]]
    check("none too close", min(near) >= 1.5 - 1e-4, min(near))
    for wrong in (dict(how="GRID"), dict(how="LINE", count=5), dict(how="CIRCLE", count=1), dict(how="SCATTER", count=5), dict(how="CURVE", count=4),
                  dict(how="PLACES"), dict(how="GRID", counts=[1000, 1000, 1000], step=[1, 1, 1])):
        text, _image, bad = run("repeat", names=["Tree"], **wrong)
        check("says what is missing for " + str(wrong), bad and "Traceback" not in text and len(text) < 1500, text[:200])


def a_whole_side():
    """The office tower of the guide, step by step as it is written there."""
    empty()
    follow = verify.Check("Build an office tower 60 m high with windows on all sides")
    follow.starts()

    def step(tool, **arguments):
        text, _image, bad = run(tool, **arguments)
        follow.saw(tool, arguments, text, bad, changes=tool not in tools.READ_ONLY)
        check("tower: " + tool, not bad and "DEVIATION" not in text and "WARNING" not in text, text[:500])
        return text

    step("add_object", shape="CUBE", name="Tower", size=[20, 20, 60], location=[0, 0, 30])
    step("add_object", shape="CUBE", name="Frame", size=[1.6, 0.3, 2.4], location=[0, -30, 5])
    step("add_object", shape="CUBE", name="Opening", size=[1.4, 1, 2.2], location=[0, -30, 5])
    step("combine", name="Frame", other="Opening", how="CUT")
    step("add_object", shape="CUBE", name="Glass", size=[1.4, 0.05, 2.2], location=[0, -30, 5])
    step("set_material", names=["Glass"], preset="GLASS")
    text = step("repeat", names=["Frame", "Glass"], how="FACE", on="Tower", side="ALL", counts=[10, 18], margin=0.8)
    shown = next((o for o in bpy.data.objects if copies.TAG in o), None)
    check("720 windows in one step", shown is not None and shown[copies.TAG] == 719, text)
    low, high = motion._bounds(shown)
    check("half let into each wall", (low - Vector((-10.15, -10.15, 0))).xy.length < 1e-3 and (high - Vector((10.15, 10.15, 0))).xy.length < 1e-3, (low, high))
    check("inside the margin", low.z > 0.8 and high.z < 59.2 and abs((low.z + high.z) / 2 - 30) < 1e-3, (low.z, high.z))
    points = numpy.array([shown.matrix_world @ v.co for v in shown.data.vertices] + [bpy.data.objects["Frame"].matrix_world.translation])
    sides = [int((abs(points[:, axis] - at) < 1e-3).sum()) for axis, at in ((1, -10), (0, 10), (1, 10), (0, -10))]
    check("as many on every side", sides == [180] * 4, sides)
    front = points[abs(points[:, 1] + 10) < 1e-3]
    across = numpy.unique(front[:, 0].round(3))
    gaps = numpy.diff(across) - 1.6
    check("evenly, with as much room at the edges", len(across) == 10 and gaps.std() < 1e-3 and abs(across[0] - 0.8 - (-9.2) - gaps[0]) < 2e-3, (across, gaps))
    check("the glass stays in the frame", (bpy.data.objects["Frame"].matrix_world.translation - bpy.data.objects["Glass"].matrix_world.translation).length < 1e-4)
    check("what is still grey is said, and of the copies only the first", "No material on Tower, Frame, so" in follow.faults().get(("bare", ""), ""), follow.faults())
    step("set_material", names=["Tower", "Frame"], color="#8090A0")
    check("nothing is wrong with the tower", not follow.faults(), follow.faults())
    text, pixels = picture("tower", view="CORNER")
    check("it is seen", pixels is not None and pixels.std() > 0.05, text)
    for view in ("CORNER", "FRONT", "TOP"):
        pixels = picture("tower_" + view.lower(), view=view)[1]
        pixels = pixels.reshape(720, 960, 3)
        there = abs(pixels - pixels[0, 0]).max(axis=2) > 0.04
        rows, columns = numpy.flatnonzero(there.any(axis=1)), numpy.flatnonzero(there.any(axis=0))
        rim = min(rows[0], columns[0], there.shape[0] - 1 - rows[-1], there.shape[1] - 1 - columns[-1]) if len(rows) else 0
        fills = max(len(rows) / there.shape[0], len(columns) / there.shape[1])
        check("all of it, from the " + view.lower(), rim > 8 and fills > 0.8, (rim, fills))
    text = run("get_scene")[0]
    check("the list says how many there are", "719 copies of Frame/Glass" in text, text)

    for wrong in (dict(side="FRONT", counts=[40, 5]), dict(counts=[5, 5]), dict(side="FRONT", counts=[0, 5])):
        text, _image, bad = run("repeat", names=["Frame"], how="FACE", **wrong, **({"on": "Tower"} if "side" in wrong else {}))
        check("a side: says what is wrong with " + str(wrong), bad and "Traceback" not in text and len(text) < 600, text)

    # On top, turned the right way, and counted by itself when no counts are given.
    step("add_object", shape="CYLINDER", name="Fan", size=[1, 1, 0.6], location=[0, 0, 80])
    text = step("repeat", names=["Fan"], how="FACE", on="Tower", side="TOP", counts=[4, 3])
    fans = [o for o in bpy.data.objects if o.name.startswith("Fan")]
    check("on the roof", len(fans) == 12 and all(abs(motion._bounds(o)[0].z - 60) < 1e-4 for o in fans), text)
    check("the list tells alike things once", run("get_scene")[0].count("Fan") < 6, run("get_scene")[0])

    # Whoever fills the same side again has changed their mind.
    text = step("repeat", names=["Fan"], how="FACE", on="Tower", side="TOP", counts=[3, 3])
    fans = [o for o in bpy.data.objects if o.name.startswith("Fan")]
    check("a new arrangement takes the place of the old one", len(fans) == 9 and "11 copies that filled this side before are removed" in text, (len(fans), text))
    text = step("repeat", names=["Frame", "Glass"], how="FACE", on="Tower", side="FRONT", counts=[8, 12], margin=1)
    frames = [o for o in bpy.data.objects if o.name.startswith(("Frame", "Glass"))]
    check("also a light one, and one on fewer sides", len(frames) == 8 * 12 * 2 and not [o for o in bpy.data.objects if copies.TAG in o], (len(frames), text))
    text = step("repeat", names=["Fan"], how="FACE", on="Tower", side="BACK", counts=[2, 2])
    check("another side is another matter", len([o for o in bpy.data.objects if o.name.startswith("Fan")]) == 8 + 4, text)

    # Frames first and panes afterwards, the way a small model does it: they still belong into each other.
    def windows():
        empty()
        run("add_object", shape="CUBE", name="House", size=[20, 20, 60], location=[0, 0, 30])
        run("add_object", shape="CUBE", name="Frame", size=[1.6, 0.3, 2.4], location=[0, 10.15, 1.2])
        run("add_object", shape="CUBE", name="Pane", size=[1.4, 0.05, 2.2], location=[0, 10.175, 1.2])

    def in_their_frames(count):
        frames, panes = ([motion._bounds(o) for o in bpy.data.objects if o.name.startswith(name)] for name in ("Frame", "Pane"))
        middles = {tuple(round(v, 3) for v in ((a + b) / 2).xz) for a, b in frames}
        return len(frames) == len(panes) == count and all(tuple(round(v, 3) for v in ((a + b) / 2).xz) in middles for a, b in panes)
    windows()
    step("repeat", names=["Frame"], how="FACE", on="House", side="FRONT", counts=[12, 16], margin=0.06)
    text = step("repeat", names=["Pane"], how="FACE", on="House", side="FRONT", counts=[12, 16], margin=0.06)
    check("panes repeated afterwards are in their frames", in_their_frames(192) and "one module" in text, text)
    text = step("repeat", names=["Frame"], how="FACE", on="House", side="FRONT", counts=[11, 18], margin=0.5, above=4)
    low = min(motion._bounds(o)[0].z for o in bpy.data.objects if o.name.startswith("Frame"))
    check("changing the frames takes the panes along", in_their_frames(198) and low > 4.5 - 1e-4, (low, text))
    text = step("repeat", names=["Frame", "Pane"], how="FACE", on="House", side="ALL", counts=[11, 18], margin=0.5, above=4)
    check("on all sides, as one light object", copies.TAG in str([list(o.keys()) for o in bpy.data.objects]) and len(bpy.data.objects) == 4, (len(bpy.data.objects), text))
    text = step("repeat", names=["Pane"], how="FACE", on="House", side="ALL", counts=[8, 10], margin=1)
    check("and once more", len(bpy.data.objects) == 4 and [o[copies.TAG] for o in bpy.data.objects if copies.TAG in o] == [319], text)
    windows()
    run("repeat", names=["Frame"], how="FACE", on="House", side="FRONT", counts=[4, 3])
    text, _image, bad = run("repeat", names=["Pane"], how="FACE", on="House", side="FRONT", counts=[7, 9])
    bpy.context.view_layer.update()
    at = {kind: sorted((round(o.matrix_world.translation.x, 2), round(o.matrix_world.translation.z, 2)) for o in bpy.data.objects if o.name.startswith(kind))
          for kind in ("Frame", "Pane")}
    check("panes that stand in their frames go with them, whatever the counts", not bad and "[4, 3] and not [7, 9]" in text and len(at["Pane"]) == 12 and
          [a[0] for a in at["Frame"]] == [b[0] for b in at["Pane"]], (text, at))
    windows()
    run("repeat", names=["Frame", "Pane"], how="FACE", on="House", side="FRONT", counts=[4, 3])
    before = {o.name: o.matrix_world.translation.copy() for o in bpy.data.objects}
    text, _image, bad = run("update_object", name="Pane", move_by=[0, 0.02, 0])
    check("moving one pane moves them all, and no frame", not bad and "copies went along" in text and "DEVIATION" not in text and all(
        abs(o.matrix_world.translation.y - before[o.name].y - (0.02 if o.name.startswith("Pane") else 0)) < 1e-6 for o in bpy.data.objects), text)
    text, _image, bad = run("update_object", name="Pane", scale_by=[0.9, 1, 0.9], keep="CENTER")
    sizes = {tuple(round(v, 4) for v in o.dimensions) for o in bpy.data.objects if o.name.startswith("Pane")}
    check("one size for all of them", not bad and len(sizes) == 1 and "DEVIATION" not in text, (sizes, text))
    windows()
    run("add_object", shape="CUBE", name="Window_Frame_01", size=[2, 1.5, 0.2], location=[0, -30, 1])
    text, _image, bad = run("repeat", names=["Window_Frame_01"], how="FACE", on="House", side="BACK", counts=[3, 2])
    check("windows that lie flat are told", "lies flat" in text and "[2.0, 0.2, 1.5]" in text, text)
    windows()
    text, _image, bad = run("repeat", names=["Frame", "Pane"], how="FACE", on="House", side="FRONT", counts=[10])
    check("one number for a side is asked about", bad and "[10, 1] for a single row" in text, text)
    run("update_object", name="Pane", move_by=[0, 0.2, 1.1])
    text = run("repeat", names=["Frame", "Pane"], how="FACE", on="House", side="FRONT", counts=[10, 10])[0]
    check("a pane beside its frame is said", "Pane would fit into Frame" in text and "too high" in text, text)
    run("place", name="Pane", against="Frame", **{axis: {"mine": "CENTER", "theirs": "CENTER"} for axis in "xyz"})
    step("repeat", names=["Frame", "Pane"], how="FACE", on="House", side="FRONT", counts=[10, 10])
    check("and put right in two steps", in_their_frames(100))
    windows()
    step("repeat", names=["Frame"], how="FACE", on="House", side="FRONT", counts=[12, 20])
    run("add_object", shape="CUBE", name="Sign", size=[1, 0.1, 0.5], location=[0, -30, 1])
    text = step("repeat", names=["Sign"], how="FACE", on="House", side="FRONT", counts=[12, 20])
    check("what has nothing to do with them does not go along", "one module" not in text and len([o for o in bpy.data.objects if o.name.startswith("Frame")]) == 240, text)

    empty()
    run("add_object", shape="CUBE", name="Wall", size=[12, 0.3, 9], location=[0, 0, 4.5])
    run("add_object", shape="CUBE", name="Hole", size=[1, 1, 1.5], location=[0, 0, 20])
    text, _image, bad = run("repeat", names=["Hole"], how="FACE", on="Wall", side="FRONT", counts=[6, 4], into=0.1, as_one=False)
    check("told in a few lines", not bad and text.count("Hole") < 14 and len(text) < 1400, text)
    wall = bpy.data.objects["Wall"]
    whole = wall.data.copy()
    text, _image, bad = run("combine", name="Wall", other="Hole copies", how="CUT", keep=True)
    volume, closed = meshes._volume(wall)
    check("dents are not taken for holes", not bad and closed and "0.1 m deep in y" in text and abs(volume - 32.4 + 3.6) < 1e-3, (text, volume))
    wall.data = whole
    for obj in bpy.data.collections["Hole copies"].objects:
        obj.location.y = 0
    text, _image, bad = run("combine", name="Wall", other="Hole copies", how="CUT")
    volume, closed = meshes._volume(wall)
    check("24 real holes in one cut", not bad and closed and abs(volume - (12 * 9 - 24 * 1.5) * 0.3) < 1e-2, (text, volume, closed))
    check("the cutters are gone", not [o for o in bpy.data.objects if o.name.startswith("Hole")], [o.name for o in bpy.data.objects])

    empty()
    run("add_object", shape="CUBE", name="Sheet", size=[40, 40, 0.2], location=[0, 0, 0])
    run("add_object", shape="CYLINDER", name="Punch", size=[0.5, 0.5, 1], location=[-19, -19, 0])
    text, _image, bad = run("repeat", names=["Punch"], how="GRID", counts=[25, 25, 1], step=[1.55, 1.55, 0])
    light = next((o.name for o in bpy.data.objects if copies.TAG in o), "")
    started = time.perf_counter()
    text, _image, bad = run("combine", name="Sheet", other=light, how="CUT", keep=True)
    volume, closed = meshes._volume(bpy.data.objects["Sheet"])
    check("625 holes with the light object", not bad and closed and "(625 shapes)" in text and abs(
        (320 - volume) / (625 * math.pi * 0.0625 * 0.2) - 1) < 0.02, (text, volume, closed))
    check("in a moment", time.perf_counter() - started < 8, time.perf_counter() - started)
    kept = bpy.data.objects.get(light)
    check("the light object is as before", kept is not None and kept[copies.TAG] == 624 and not any(
        n.bl_idname == 'GeometryNodeRealizeInstances' for n in kept.modifiers[0].node_group.nodes))


def thousands_of_things():
    empty()
    run("add_object", shape="CUBE", name="Pane", size=[1, 1, 1], location=[0, 0, 0.5])
    run("repeat", names=["Pane"], how="GRID", counts=[60, 1, 50], step=[1.5, 0, 1.5], as_one=False)
    check("three thousand objects", len(bpy.data.objects) == 3000, len(bpy.data.objects))
    follow = verify.Check("Add a door")
    follow.starts()
    slowest = 0.0
    for tool, arguments in (("add_object", dict(shape="CUBE", name="Door", size=[1, 1, 2], location=[-5, 0, 1])),
                            ("update_object", dict(name="Door", move_by=[1, 0, 1])), ("get_scene", {})):
        started = time.perf_counter()
        bad = run(tool, **arguments)[2]
        slowest = max(slowest, time.perf_counter() - started)
        check("{:s} among thousands".format(tool), not bad)
    check("each in a moment", slowest < 3, slowest)
    started = time.perf_counter()
    faults = follow.faults()
    check("a door in the air is found among thousands", ("air", "Door") in faults, list(faults))
    check("and that does not take long", time.perf_counter() - started < 12, time.perf_counter() - started)


def a_million_points():
    from ui_aratasi import hardware
    real, hardware.free_bytes = hardware.free_bytes, lambda: 4.8e9  # Room for four million points, whatever else runs here.
    try:
        _a_million_points()
    finally:
        hardware.free_bytes = real


def _a_million_points():
    empty()
    run("add_object", shape="SPHERE", name="Rock", size=[2, 2, 2], location=[0, 0, 1])
    text, _image, bad = run("add_modifier", name="Rock", kind="SUBSURF", levels=6)
    check("as many levels as there is room for", not bad and "with 5 levels" in text and
          bpy.data.objects["Rock"].modifiers[0].render_levels == 5, text)
    run("run_command", command="object.modifier_apply", object="Rock", arguments={"modifier": "Subsurf"})
    rock = bpy.data.objects["Rock"]
    check("over a million points", len(rock.data.vertices) > 1_000_000, len(rock.data.vertices))
    for tool, arguments in (("measure", dict(name="Rock")), ("select_mesh", dict(name="Rock", element="VERT", near=[0, -1, 1], radius=0.1)),
                            ("move_vertices", dict(name="Rock", by=[0, -0.01, 0])), ("check_scene", dict(name="Rock"))):
        started = time.perf_counter()
        text, _image, bad = run(tool, **arguments)
        check("{:s} of a million".format(tool), not bad and time.perf_counter() - started < 15, (text[:200], time.perf_counter() - started))
    text, _image, bad = run("add_modifier", name="Rock", kind="SUBSURF", levels=3)
    check("too much is refused before it is made", bad and "repeat" in text, text)


def rebuilding():
    for size in (0.02, 2.0, 500.0):
        empty()
        run("add_object", shape="SPHERE", name="Lump", size=[size] * 3, location=[0, 0, size / 2])
        text, _image, bad = run("run_command", command="object.voxel_remesh", object="Lump")
        lump = bpy.data.objects["Lump"]
        check("a lump of {:g} m keeps its form".format(size), not bad and 20_000 < len(lump.data.vertices) < 3_000_000 and
              abs(max(lump.dimensions) / size - 1) < 0.03 and "remesh_voxel_size" in text, (text[-300:], len(lump.data.vertices)))
        bpy.data.objects["Lump"].data.remesh_voxel_size = max(c[0] for c in lump.bound_box) / 30
        text, _image, bad = run("run_command", command="object.voxel_remesh", object="Lump")
        check("a width somebody chose stays", not bad and "remesh_voxel_size" not in text, text[-200:])
    # A nose with cells of half a millimetre once filled the memory, and everything was gone.
    empty()
    run("add_object", shape="SPHERE", name="Nose", size=[0.9, 0.9, 0.9])
    nose = bpy.data.objects["Nose"]
    text, _image, bad = run("add_modifier", name="Nose", kind="REMESH", settings={"mode": "VOXEL", "voxel_size": 0.0003})
    check("a skin of far too many points is refused, with the size that goes", bad and "finest here is" in text and not nose.modifiers, text)
    text, _image, bad = run("add_modifier", name="Nose", kind="REMESH")
    made = len(nose.evaluated_get(bpy.context.evaluated_depsgraph_get()).data.vertices)
    check("without a size it gets one that suits it", not bad and 0.002 < nose.modifiers[0].voxel_size < 0.01 and 20_000 < made < 500_000, (text, made))
    was = nose.modifiers[0].voxel_size
    text, _image, bad = run("set_settings", changes=[{"path": 'data.objects["Nose"].modifiers["Remesh"].voxel_size', "value": 0.0002}])
    check("a setting that fills the memory is refused as well, and is as before", bad and "finest here is" in text and nose.modifiers[0].voxel_size == was, text)
    text, _image, bad = run("set_settings", changes=[{"path": 'data.objects["Nose"].modifiers["Remesh"].voxel_size', "value": 0.006}])
    check("one that fits is set", not bad and abs(nose.modifiers[0].voxel_size - 0.006) < 1e-6, text)
    nose.modifiers.clear()
    text, _image, bad = run("run_command", command="mesh.subdivide", object="Nose", mode="EDIT", arguments={"number_cuts": 100})
    check("nor is it divided until the memory is full", bad and "million points" in text, text)
    text, _image, bad = run("run_command", command="object.subdivision_set", object="Nose", mode="OBJECT", arguments={"level": 9})
    check("with levels neither", bad and "million points" in text and not nose.modifiers, text)


def fine_paint():
    empty()
    run("add_object", shape="CUBE", name="Wall", size=[4, 0.1, 2], location=[0, 0, 1])
    text, _image, bad = run("paint", name="Wall", color="#2040C0", width=0.5, strokes=[{"points": [[-1, -0.05, 1], [1, -0.05, 1]]}])
    side = next(i for i in bpy.data.images if "paint" in i.name).size[0]
    check("a wide stroke needs a small picture", not bad and side <= 2048, (side, text))
    text, _image, bad = run("paint", name="Wall", color="#C02020", width=0.02, strokes=[{"points": [[-1, -0.05, 1.8], [1, -0.05, 1.8]]}])
    image = next(i for i in bpy.data.images if "paint" in i.name)
    check("a fine one makes it finer", not bad and image.size[0] > side and "WARNING" not in text, (tuple(image.size), text))
    pixels = numpy.empty(len(image.pixels), numpy.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(-1, 4)
    check("and keeps what was there", ((pixels[:, 2] > 0.6) & (pixels[:, 3] > 0.5)).sum() > 10 * ((pixels[:, 0] > 0.6) & (pixels[:, 3] > 0.5)).sum() > 0)
    run("add_object", shape="CYLINDER", name="Pipe", size=[0.3, 1, 0.3], location=[0, 0, 0.4], rotation=[90, 0, 0])
    text, _image, bad = run("combine", name="Wall", other="Pipe", how="CUT")
    text, _image, bad = run("paint", name="Wall", color="#20C040", width=0.05, strokes=[{"points": [[-1, -0.05, 1.5], [1, -0.05, 1.5]]}])
    check("a changed form can still be painted", not bad and 0.08 < float(text.split("about ")[1].split(" ")[0]) < 0.105, text)
    _text, pixels = picture("wall", view="FRONT", style="RENDERED")
    red, green, blue = pixels.T
    check("every layer shows", all((one > other * 1.5).sum() > least for one, other, least in (
        (red, green, 300), (green, red, 1500), (blue, red, 20000))), [int((a > b * 1.5).sum()) for a, b in ((red, green), (green, red), (blue, red))])


def _seen(name, colour):
    """The share of a picture that has about this colour."""
    _text, pixels = picture(name, view="TOP", style="RENDERED", around=[1000, 2, 0], width=6)
    return (numpy.abs(pixels - numpy.array(colour)).max(axis=1) < 0.25).mean()


def fine_paint_on_a_field():
    """Strokes that one picture for the whole of something huge cannot show get a sharp one where they are."""
    empty()
    run("add_object", shape="PLANE", name="Field", size=[4000, 4000, 1])
    run("set_material", names=["Field"], color="#303030")
    run("set_lighting", preset="OVERCAST")
    field = bpy.data.objects["Field"]
    line = lambda *points, **more: run("paint", name="Field", strokes=[{"points": [[x, y, 0] for x, y in points]}], **more)  # noqa: E731
    text, _image, bad = line((998, 1), (1002, 1), color="#FFFFFF", width=0.1)
    check("a line as wide as a hand on 4 km of ground", not bad and "sharp picture" in text and "WARNING" not in text, text)
    check("its area is right", abs(float(text.split("about ")[1].split(" ")[0]) - 0.4) < 0.05, text)
    _text, pixels = picture("line", view="TOP", style="RENDERED", around=[1000, 1, 0], width=2)
    high = (pixels.reshape(-1, round(len(pixels) ** 0.5), 3).mean(axis=2) > 0.5) if round(len(pixels) ** 0.5) ** 2 == len(pixels) else None
    share = (pixels.mean(axis=1) > 0.5).mean()
    check("and it is that wide to the eye", 0.02 < share < 0.12, (share, None if high is None else high.shape))
    maps = len(field.data.uv_layers)
    text, _image, bad = line((998, 2), (1002, 2), color="#E01010", width=0.1)
    check("the next line beside it goes on the same picture", not bad and len(field.data.uv_layers) == maps and 0.68 < float(text.split("covers ")[1].split(" ")[0]) < 0.85, text)
    check("both are there", min(_seen("both", (.72, .72, .72)), _seen("both", (.72, .2, .16))) > 0.008, (_seen("both", (.72, .72, .72)), _seen("both", (.72, .2, .16))))
    text, _image, bad = line((-900, -900), (-899, -899), color="#10E010", width=0.05)
    check("one far away gets its own", not bad and len(field.data.uv_layers) == maps + 1, (text, len(field.data.uv_layers)))
    text, _image, bad = run("paint", name="Field", color="#FFFFFF", width=0.1, strokes=[{"points": [[-1500, 0, 0], [1500, 0, 0]]}])
    check("what is too fine for so long a way is said", bad and "near each other" in text, text)
    text, _image, bad = line((998, 1), (1002, 1), color="#FFFFFF", width=0.3, erase=True)
    layers = [node.image for node in field.material_slots[0].material.node_tree.nodes if node.bl_idname == 'ShaderNodeTexImage']
    check("it can be rubbed out", not bad and "took paint off" in text and len(layers) == 3, (text, layers))
    text, _image, bad = run("paint", name="Field", color="#2040C0", fill=True)
    left = [node.image for node in field.material_slots[0].material.node_tree.nodes if node.bl_idname == 'ShaderNodeTexImage']
    check("and painted over as a whole, with nothing left over", not bad and len(left) == 1 and len(field.data.uv_layers) == maps, (text, left, list(field.data.uv_layers.keys())))
    # On something round and turned, on one side only.
    empty()
    run("add_object", shape="SPHERE", name="Ball", size=[100, 100, 100], location=[0, 0, 50])
    run("set_material", names=["Ball"], color="#303030")
    run("update_object", name="Ball", rotation=[20, 30, 40])
    ball = bpy.data.objects["Ball"]
    bpy.context.view_layer.update()
    ends = [ball.matrix_world @ ball.ray_cast(ball.matrix_world.inverted() @ Vector((x, -80, 50)), ball.matrix_world.to_3x3().inverted() @ Vector((0, 1, 0)))[1] for x in (-.5, .5)]
    text, _image, bad = run("paint", name="Ball", color="#FFFFFF", width=0.04, strokes=[{"points": [list(p) for p in ends]}])
    check("on a ball of 100 m", not bad and "sharp picture" in text and abs(float(text.split("about ")[1].split(" ")[0]) - 0.04) < 0.006, text)
    run("set_lighting", preset="OVERCAST")
    _text, front = picture("front", view="FRONT", style="RENDERED", around=[0, -50, 50], width=1.5)
    _text, back = picture("back", view="BACK", style="RENDERED", around=[0, 50, 50], width=1.5)
    check("it is seen on its side and not on the other", (front.mean(axis=1) > 0.6).mean() > 0.01 and (back.mean(axis=1) > 0.6).mean() < 0.002, ((front.mean(axis=1) > 0.6).mean(), (back.mean(axis=1) > 0.6).mean()))


def far_away():
    """A shape whose points are given far from the middle keeps its form."""
    empty()
    far = [50000.0, 20000.0, 0.0]
    points = [[far[0] + x * 0.05, far[1] + y * 0.05, z * 0.1] for z in (0, 1) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    faces = [[3, 2, 1, 0], [4, 5, 6, 7], [0, 1, 5, 4], [1, 2, 6, 5], [2, 3, 7, 6], [3, 0, 4, 7]]
    text, _image, bad = run("create_mesh", name="Cup", vertices=points, faces=faces)
    cup = bpy.data.objects["Cup"]
    check("10 cm at 50 km are 10 cm", not bad and all(abs(v - 0.1) < 1e-6 for v in cup.dimensions), (tuple(cup.dimensions), text))
    check("nothing about it is called wrong", "DEVIATION" not in text, text)
    check("it is where it was put", max(abs(a - b) for a, b in zip(cup.location, (*far[:2], 0.05))) < 0.01, tuple(cup.location))
    run("create_mesh", name="Near", vertices=[[p[0] - far[0] + 1, p[1] - far[1], p[2]] for p in points], faces=faces)
    check("near things are left as given", tuple(bpy.data.objects["Near"].location) == (0, 0, 0))
    text, _image, bad = run("create_surface", name="Vase", profile=[[0, 0], [0.05, 0], [0.04, 0.2], [0, 0.2]], location=far)
    check("nor does a turned shape suffer", not bad and abs(bpy.data.objects["Vase"].dimensions.z - 0.2) < 1e-6, text)


def as_large_as_the_memory_allows():
    """More on a large computer, less on a full one."""
    from ui_aratasi import hardware
    from ui_aratasi.assistant import room
    check("the free memory is known", 1e8 < hardware.free_bytes() < 4e12, hardware.free_bytes())
    real = hardware.free_bytes
    try:
        found = []
        for free in (0.5e9, 6e9, 100e9):
            hardware.free_bytes = lambda free=free: free
            found.append(room.points())
        check("the most points grow with it, within reason", found == [1_000_000, 5_000_000, 24_000_000], found)
        hardware.free_bytes = lambda: 1e9
        empty()
        run("add_object", shape="CUBE", name="Block", size=[2, 2, 2], location=[0, 0, 1])
        try:
            text = str(sculpting.rebuilt(bpy.data.objects["Block"], 0.003))
        except ToolError as error:
            text = str(error)
        check("too fine for what is free is refused with what goes", "free memory" in text and "finest here is" in text, text)
        finest = float(text.split("finest here is ")[1].split(" ")[0])
        check("and that does go", 0.6e6 < sculpting.rebuilt(bpy.data.objects["Block"], finest)[1] <= 1.1e6, finest)
    finally:
        hardware.free_bytes = real


def patterns():
    empty()
    for name, size in (("Box", 0.2), ("Barn", 20.0)):
        run("add_object", shape="CUBE", name=name, size=[size] * 3, location=[0, 0, size / 2])
    text, _image, bad = run("set_material", names=["Box", "Barn"], preset="OAK", pattern_size=0.05)
    material = bpy.data.objects["Barn"].material_slots[0].material
    check("a grain of a real width", not bad and "0.05 m wide" in text and any(n.bl_idname == 'ShaderNodeAttribute' for n in material.node_tree.nodes), text)
    check("the ready-made one is as it was", run("set_material", names=["Box"], preset="OAK")[2] is False and not any(
        n.bl_idname == 'ShaderNodeAttribute' for n in bpy.data.objects["Box"].material_slots[0].material.node_tree.nodes))
    box = bpy.data.objects["Box"].data.uv_layers.active
    check("a box has a place for a picture on every side", box is not None and all(
        abs(sum((box.uv[a].vector.x * box.uv[b].vector.y - box.uv[b].vector.x * box.uv[a].vector.y) / 2
                for a, b in zip(face.loop_indices, [*face.loop_indices[1:], face.loop_indices[0]])) - 1) < 1e-5
        for face in bpy.data.objects["Box"].data.polygons))


def a_camera_set_before_the_tower():
    empty()
    run("add_object", shape="CUBE", name="Hut", size=[3, 3, 3], location=[0, 0, 1.5])
    run("set_camera", location=[0, -3000, 300], look_at=[0, 0, 150])
    run("add_object", shape="CUBE", name="Tower", size=[60, 60, 5000], location=[0, 4000, 2500])
    run("look")
    camera = bpy.context.scene.camera
    check("what comes later is still seen", camera.data.clip_end > 8600 and camera.data.clip_start < 3000, (camera.data.clip_start, camera.data.clip_end))
    empty()
    run("add_object", shape="CUBE", name="Room", size=[5, 5, 3], location=[0, 0, 1.5])
    run("set_camera", location=[0, 0, 1.6], look_at=[2, 0, 1.5])
    check("inside a room nothing near is cut off", bpy.context.scene.camera.data.clip_start < 0.1001, bpy.context.scene.camera.data.clip_start)


ONLY = sys.argv[sys.argv.index("--") + 2:] if "--" in sys.argv else ()
for section in (a_table_of_any_size, light_and_the_real_camera, words_and_numbers, the_same_again, a_whole_side, thousands_of_things, a_million_points, rebuilding,
                fine_paint, fine_paint_on_a_field, far_away, as_large_as_the_memory_allows, patterns, a_camera_set_before_the_tower):
    if ONLY and section.__name__ not in ONLY:
        continue
    began = time.perf_counter()
    common.section(section)
    print("     {:s}: {:.1f} s".format(section.__name__, time.perf_counter() - began))
common.finish()
