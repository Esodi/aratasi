# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Faces shaped after a photograph. The photographs are pictures of figures made here, whose measures are known.

    aratasi --background --factory-startup --python-exit-code 1 --python test_likeness.py

The environment variable PARTS names the parts to run, so that they can run side by side; without it all of them run.
"""

import base64
import math
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402
from common import check  # noqa: E402
from mathutils import Vector  # noqa: E402

_folder = tempfile.TemporaryDirectory()
FOLDER = _folder.name
picture = None


def run(tool, /, _fails=False, **arguments):
    from ui_aratasi.assistant import tools
    global picture
    text, picture, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments)[:200], False, text)
    return text


def fresh():
    from ui_aratasi import desk
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk.now().references.clear()
    scene = bpy.context.scene
    for key in [k for k in scene.keys() if k.startswith("aratasi_")]:
        del scene[key]
    scene.frame_start, scene.frame_end = 1, 250
    scene.frame_set(1)
    return scene


def places_of(figure):
    """The places of a face as they are now, for a height of 1.75 m."""
    from ui_aratasi.assistant import likeness
    with likeness.as_made(figure):
        marks, edges = likeness._found_on(figure)
    shape = likeness.shape_of(figure)
    if shape is None:
        return marks, edges
    return {name: shape.there(place[None])[0] for name, place in marks.items()}, {name: shape.there(some) for name, some in edges.items()}


def seen(figure, camera, noise, chance, without=()):
    """Where the places of a face are in the picture of a camera, as somebody would point at them."""
    from bpy_extras.object_utils import world_to_camera_view
    from ui_aratasi.assistant import likeness
    marks, edges = places_of(figure)
    scale, scene = figure["aratasi_scale"], bpy.context.scene

    def shares(points):
        found = [world_to_camera_view(scene, camera, figure.matrix_world @ Vector(p * scale)) for p in points]
        return np.array([(v.x, 1 - v.y) for v in found])
    said = []
    for name in likeness.PLACES:
        side = -1 if name.startswith("LEFT_") else 1
        plain = name.partition("_")[2] if name.startswith(("LEFT_", "RIGHT_")) else name
        if name in without or plain in without:
            continue
        if plain in edges:
            flat = shares(edges[plain] * (side if plain != "CHIN" else 1, 1, 1))
            at = flat[flat[:, 1].argmax()] if plain == "CHIN" else flat[(flat[:, 0] * side).argmax()]
        else:
            at = shares([marks[plain] * (side if name != plain else 1, 1, 1)])[0]
        said.append({"part": name, "at": [round(float(v), 4) for v in at + chance.normal(0, noise, 2)]})
    return said


def photograph(figure, name, place, noise=0.002, without=()):
    """A picture of a figure's face as a file, and where its places are in it."""
    scene = bpy.context.scene
    lamp = bpy.data.objects.new("Lamp", bpy.data.lights.new("Lamp", 'SUN'))
    lamp.data.energy, lamp.rotation_euler = 3, (0.9, 0, -0.4)
    camera = bpy.data.objects.new("Photo", bpy.data.cameras.new("Photo"))
    for obj in (lamp, camera):
        scene.collection.objects.link(obj)
    middle = Vector((0, -0.04, 1.62)) * figure["aratasi_scale"] + figure.matrix_world.translation
    camera.location, camera.data.lens = middle + Vector(place), 90
    camera.rotation_euler = (middle - camera.location).to_track_quat('-Z', 'Y').to_euler()
    before = scene.camera, scene.render.engine, scene.render.resolution_x, scene.render.resolution_y
    scene.camera, scene.render.engine, scene.render.resolution_x, scene.render.resolution_y = camera, 'BLENDER_EEVEE', 900, 1200
    scene.eevee.taa_render_samples = 8
    scene.render.filepath = os.path.join(FOLDER, name)
    bpy.context.view_layer.update()
    bpy.ops.render.render(write_still=True)
    said = seen(figure, camera, noise, np.random.default_rng(5), without)
    scene.camera, scene.render.engine, scene.render.resolution_x, scene.render.resolution_y = before
    for obj in (lamp, camera):
        bpy.data.objects.remove(obj)
    return scene.render.filepath, said


def far_off(a, b):
    """How far the places of two faces are from each other in millimetres, whatever their size and where they stand."""
    keys = [key for key in a if key != "EYE"]
    a, b = (np.array([one[key] for key in keys]) for one in (a, b))
    a, b = (np.concatenate([one, one * (-1, 1, 1)]) for one in (a, b))
    a, b = a - a.mean(axis=0), b - b.mean(axis=0)
    u, d, v = np.linalg.svd(a.T @ b)
    off = a @ (u @ v) * d.sum() / (a ** 2).sum() - b
    return 1000 * math.sqrt((off ** 2).sum(axis=1).mean()), 1000 * math.sqrt((off[:, [0, 2]] ** 2).sum(axis=1).mean())


CHANGED = [{"part": part, "by": by} for part, by in (
    ("JAW_WIDTH", -9), ("NOSE_WIDTH", 5), ("EYES_APART", 4), ("CHIN_LENGTH", 6), ("MOUTH_WIDTH", -6), ("NOSE_LENGTH", 4), ("NOSE_FORWARD", 5), ("BROW_HEIGHT", 3), ("CHIN_FORWARD", -4))]


def photo():
    from ui_aratasi.assistant import attach, likeness
    fresh()
    run("add_person", kind="MAN", name="Known", height=1.8, location=[2, 0, 0], skin_color="#B87A55")
    run("shape_face", name="Known", kind="CHANGE", change=CHANGED)
    known = bpy.data.objects["Known"]
    wanted, _edges = places_of(known)
    front, said = photograph(known, "front.png", (0.07, -1.4, 0.03), without={"HEAD_TOP", "HAIRLINE"})
    side, said_side = photograph(known, "side.png", (1.5, -0.1, 0.0), without={
        "HEAD_TOP", "HAIRLINE", "CHEEK_EDGE", "MOUTH_EDGE", *(name for name in likeness.PLACES if name.startswith("LEFT_")), "RIGHT_EYE_INNER", "RIGHT_BROW_INNER"})
    run("delete_objects", names=["Known"])
    run("add_person", kind="MAN", name="Tom", height=1.8, location=[0, 0, 0])
    tom = bpy.data.objects["Tom"]
    plain, _edges = places_of(tom)
    before = far_off(plain, wanted)
    text = run("shape_face", name="Tom", kind="FROM_PHOTO", places=said, _fails=True)
    check("without a photograph that is said", "attached" in text or "not added" in text, text)
    attach.add([front, side])

    text = run("look", view="REFERENCE", reference="front", region=[0.2, 0.15, 0.8, 0.9])
    data = base64.b64decode(picture)
    size = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    check("a part of a picture is shown large, with rulers in shares of the whole", "0.2 to 0.8 of its width" in text and max(size) > 1100, (text, size))
    text = run("look", view="REFERENCE", reference="front", region=[0.8, 0.15, 0.2, 0.9], _fails=True)
    check("a part that is none is refused", "right has to be more than left" in text, text)

    text = run("shape_face", name="Tom", kind="FROM_PHOTO", reference="front", places=said[:4], _fails=True)
    check("a few places are too few, and it says how to see better", "too few" in text and "region" in text, text)
    chance = np.random.default_rng(1)
    wrong = [{"part": item["part"], "at": [round(float(v), 3) for v in chance.uniform(0.2, 0.8, 2)]} for item in said]
    was = likeness._read(tom)
    text = run("shape_face", name="Tom", kind="FROM_PHOTO", reference="front", places=wrong, _fails=True)
    check("places that are no face are refused, and nothing changes", "do not belong to one face" in text and np.array_equal(was, likeness._read(tom)), text)

    text = run("shape_face", name="Tom", kind="FROM_PHOTO", reference="front", places=said)
    check("it answers with a picture and with measures", picture is not None and "jaw wide" in text and "DEVIATION" not in text, text)
    check("it says what one picture cannot tell", "from the side would tell" in text, text)
    check("and the colours in it", text.count("#") >= 2, text)
    after = far_off(places_of(tom)[0], wanted)
    check("seen from the front the face is much nearer to the one in the photograph", after[1] < 0.65 * before[1], (before, after))
    text = run("shape_face", name="Tom", kind="FROM_PHOTO", reference="side", places=said_side)
    check("a profile is known as one", "a profile" in text, text)
    both = far_off(places_of(tom)[0], wanted)
    check("with a second picture from the side it is nearer in all directions", both[0] < 0.6 * before[0] and both[0] < after[0], (before, after, both))

    # One place is wrong: it is called so, and forgetting it helps.
    slip = [dict(item) for item in said]
    at = next(item for item in slip if item["part"] == "LEFT_MOUTH_CORNER")
    at["at"] = [at["at"][0] - 0.07, at["at"][1] + 0.05]
    run("shape_face", name="Tom", kind="AS_MADE")
    text = run("shape_face", name="Tom", kind="FROM_PHOTO", reference="front", places=slip)
    check("a place that is off is named", "LOOK AGAIN at LEFT_MOUTH_CORNER" in text, text)
    check("and does not spoil the rest", far_off(places_of(tom)[0], wanted)[1] < 0.75 * before[1], (before, far_off(places_of(tom)[0], wanted)))
    text = run("shape_face", name="Tom", kind="FROM_PHOTO", reference="front", forget=["LEFT_MOUTH_CORNER"])
    check("forgotten, it is no longer asked for", "LEFT_MOUTH_CORNER" not in text, text)


def changes():
    from ui_aratasi.assistant import likeness, tools
    fresh()
    text = run("add_object", shape="CUBE", name="Box")
    text = run("shape_face", name="Box", kind="CHANGE", change=[{"part": "NOSE_WIDTH", "by": 2}], _fails=True)
    check("a box has no face", "add_person" in text, text)
    run("add_person", kind="WOMAN", name="Eva", height=1.75, location=[0, 0, 0])
    eva = bpy.data.objects["Eva"]
    was, kept = likeness._read(eva), set(eva.data.attributes.keys())
    with likeness.as_made(eva):
        marks = likeness._found_on(eva)[0]
    first = likeness._measures(marks, likeness.shape_of(eva))
    for part, word, by, exact in (("NOSE_WIDTH", "nose wide", 4, 1.2), ("EYES_APART", "between the pupils", 5, 0.6), ("MOUTH_WIDTH", "mouth wide", -5, 1.2), ("JAW_WIDTH", "jaw wide", 8, 2.0),
                                  ("CHIN_LENGTH", "nose to chin", 5, 1.2), ("NOSE_FORWARD", "nose out", 3, 2.0)):
        text = run("shape_face", name="Eva", kind="CHANGE", change=[{"part": part, "by": by}])
        now = likeness._measures(marks, likeness.shape_of(eva))
        check("{:s} by {:g} mm".format(part, by), abs(now[word] - first[word] - by) < exact and "DEVIATION" not in text, (first[word], now[word], text))
        first = now
    text = run("shape_face", name="Eva", kind="CHANGE", change=[{"part": "EYE_SIZE", "by": 10}, {"part": "EYE_TILT", "by": 5}])
    ball = next(obj for obj in eva.children if obj.name == "Eva left eye")
    middle, size = likeness.eye(eva, 1)
    check("the eyes go with the lids and grow with them", (ball.location - middle).length < 1e-5 and abs(ball.scale.x - 1.1) < 1e-3 and abs(size / 0.0125 - 1.1 * eva["aratasi_scale"]) < 1e-3, (ball.location, middle, ball.scale))
    text = run("shape_face", name="Eva", kind="CHANGE", change=[{"part": "NOSE_WIDTH", "by": 400}, {"part": "JAW_WIDTH", "by": -400}])
    check("no wish makes a face fold over", likeness._least_room(likeness.shape_of(eva), likeness._some(eva)) > 0.1, likeness._least_room(likeness.shape_of(eva), likeness._some(eva)))
    text = run("shape_face", name="Eva", kind="CHANGE", _fails=True)
    check("a change without anything to change is refused", "give change" in text, text)
    run("shape_face", name="Eva", kind="AS_MADE")
    check("taken back, every point is where it was made", np.abs(likeness._read(eva) - was).max() < 1e-6 and set(eva.data.attributes.keys()) == kept and (ball.location - likeness.eye(eva, 1)[0]).length < 1e-6,
          np.abs(likeness._read(eva) - was).max())
    text = run("shape_face", name="Eva", kind="AS_MADE", _fails=True)
    check("there is nothing more to take back", "as it was made" in text, text)
    check("it is not said to need a yes", "shape_face" not in getattr(tools, "ASK", ()))


def follows():
    """Whatever is on a face goes with it, and what is made later finds its place."""
    from ui_aratasi.assistant import face, likeness, mouth, skeleton
    fresh()
    run("add_person", kind="MAN", name="Tom", height=1.8, location=[0.5, 0, 0])
    tom = bpy.data.objects["Tom"]
    run("add_skin", name="Tom", color="#B87A55", marks=[{"kind": "MOLE", "at": [0.5 + 0.045, -0.08, 1.64]}])
    for kind, count in (("SCALP", 4000), ("EYEBROWS", 500), ("LASHES", 260)):
        run("add_hair", name="Tom", kind=kind, count=count)

    def everything():
        rig = skeleton.of(tom)
        keep = skeleton._at_rest(rig) if rig is not None else None
        try:
            family = {tom, *tom.children_recursive, *(rig.children_recursive if rig is not None else ())}
            return {obj.name: likeness._by(obj.matrix_world, likeness._read(obj)) for obj in family if obj.type in {'MESH', 'CURVES'}}
        finally:
            if rig is not None:
                skeleton._put_back(rig, keep)

    def off_the_skin(name):
        """How far the roots of the hair are from the skin, at most, in millimetres."""
        hair, places = bpy.data.objects[name], everything()
        steps = len(hair.data.points) // len(hair.data.curves)
        roots, skin = places[name][::steps], places["Tom"]
        from mathutils.bvhtree import BVHTree
        faces = [face for face in (tuple(face.vertices) for face in tom.data.polygons) if skin[face[0], 2] > 1.45]
        used = sorted({i for face in faces for i in face})
        number = {i: n for n, i in enumerate(used)}
        tree = BVHTree.FromPolygons(skin[used].tolist(), [[number[i] for i in face] for face in faces])
        return max(tree.find_nearest(root)[3] for root in roots[:: max(len(roots) // 300, 1)].tolist()) * 1000
    first = {name: off_the_skin(name) for name in ("Tom scalp", "Tom eyebrows", "Tom lashes")}
    was = everything()
    text = run("shape_face", name="Tom", kind="CHANGE", change=[*CHANGED, {"part": "EYE_SIZE", "by": 8}, {"part": "EYE_HEIGHT", "by": 4}])
    check("no false alarm about what goes along", "DEVIATION" not in text and "WARNING" not in text, text)
    now = {name: off_the_skin(name) for name in first}
    check("hair, brows and lashes stay on the skin", all(now[name] < first[name] + 0.5 for name in first), (first, now))
    check("the body stays", all(np.array_equal(was["Tom"][was["Tom"][:, 2] < 1.4], everything()["Tom"][was["Tom"][:, 2] < 1.4]) for _ in (0,)))
    import json
    material = tom.material_slots[0].material
    mole = json.loads(material["aratasi_skin"])["marks"][0][1] if "aratasi_skin" in material else next(json.loads(material[key])["marks"][0][1] for key in material.keys() if "skin" in key)
    good, near, _n, _i = tom.closest_point_on_mesh(Vector(mole))
    spot = next(node for node in material.node_tree.nodes if node.name.startswith("Spot"))
    check("a mole stays on the skin, in its colours too", good and (near - Vector(mole)).length < 0.0004 and (Vector(spot.inputs["Centre"].default_value) - Vector(mole)).length < 1e-5, ((near - Vector(mole)).length, mole))

    # It moves: skeleton, lids, lips, tears.
    run("small_motion", kind="BLINK", name="Tom", first_frame=20)
    rig = skeleton.of(tom)
    closed = min(max(face.uncovered(rig, frame)) for frame in range(19, 28))
    check("the lids of another face close", closed < 0.04, closed)
    run("small_motion", kind="EXPRESSION", name="Tom", expression="SMILE", first_frame=60)
    eye = bpy.data.objects["Tom left eye"]
    aim = Vector((0.9, -1.2, 1.9))
    run("small_motion", kind="GAZE", name="Tom", at=list(aim), first_frame=100)
    bpy.context.scene.frame_set(125)
    looks = (eye.matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
    check("it looks where it is told", math.degrees(looks.angle(aim - eye.matrix_world.translation)) < 2.0, math.degrees(looks.angle(aim - eye.matrix_world.translation)))
    bpy.context.scene.frame_set(1)
    mouth.give(rig)
    check("its mouth can open", mouth.TAG in rig and "Tom lower teeth" in bpy.data.objects)
    with_teeth = everything()
    text = run("small_motion", kind="TEARS", name="Tom", seconds=4)
    check("it weeps", "tears" in text.lower(), text)
    run("small_motion", kind="TEARS", name="Tom", strength=0)
    run("add_hair", name="Tom", kind="STUBBLE", count=2000)
    check("stubble that comes later grows on the face as it is now", off_the_skin("Tom stubble") < 1.5, off_the_skin("Tom stubble"))
    after = everything()
    check("nothing creeps when things are added", all(np.abs(after[name] - with_teeth[name]).max() < 3e-6 for name in with_teeth),
          {name: float(np.abs(after[name] - with_teeth[name]).max()) for name in with_teeth})

    # Another shape while it already moves, and back.
    run("shape_face", name="Tom", kind="CHANGE", change=[{"part": "NOSE_WIDTH", "by": -4}, {"part": "EYES_APART", "by": -5}])
    closed = min(max(face.uncovered(rig, frame)) for frame in range(19, 28))
    check("shaped again while it moves, the lids still close", closed < 0.04, closed)
    text = run("speak", name="Tom", text="Good morning", first_frame=150) if sys.platform == "win32" else ""
    run("shape_face", name="Tom", kind="AS_MADE")
    end = everything()
    check("taken back, all is where it was made", all(np.abs(end[name] - was[name]).max() < 3e-6 for name in was if len(end[name]) == len(was[name])),
          {name: float(np.abs(end[name] - was[name]).max()) for name in was if len(end[name]) == len(was[name])})


def solver():
    from ui_aratasi.assistant import likeness
    fresh()
    run("add_person", kind="WOMAN", name="Eva", height=1.6, location=[0, 0, 0])
    eva = bpy.data.objects["Eva"]
    marks, edges = likeness._found_on(eva)
    chance = np.random.default_rng(11)
    better, best, turned, backs = [], [], [], []
    some = likeness._some(eva)
    for _trial in range(4):
        one = likeness._Solver(marks, edges, [], {})
        truth = one.shape(chance.normal(0, 1, one.many + 3))
        backs.append(np.abs(truth.back(truth.there(some)) - some).max())
        wanted = {name: truth.there(place[None])[0] for name, place in marks.items()}

        def taken(aside, names):
            taken = {"places": names, "ratio": 0.75, "expression": 'NEUTRAL', "mirrored": 1.0, "title": "x",
                     "exact": np.array([0.0018 * (likeness._ONE[n] if n in likeness._ONE else likeness._TWO[n.partition("_")[2]]) for n in names])}
            camera = np.array((math.radians(aside), chance.normal(0, 0.08), chance.normal(0, 0.08), math.log(2.2), 0.5, 0.45, math.log(1.3)))
            at = one._points(truth, taken, camera, 0.0)
            taken["at"] = at + chance.normal(0, 0.0026, at.shape) * (1, 0.75)
            return taken
        side = [name for name in likeness.PLACES if not name.startswith("LEFT_") and name.partition("_")[2] not in {"CHEEK_EDGE", "MOUTH_EDGE", "EYE_INNER", "BROW_INNER"}]
        first = far_off(marks, wanted)
        for photos, into in (([taken(4, list(likeness.PLACES))], better), ([taken(4, list(likeness.PLACES)), taken(80, side)], best)):
            solve = likeness._Solver(marks, edges, photos, {})
            shape = solve.shape(solve.solve())
            then = far_off({name: shape.there(place[None])[0] for name, place in marks.items()}, wanted)
            into.append((then[1] / first[1], then[0] / first[0]))
            turned.append(abs(math.degrees(photos[0]["camera"][0]) - 4))
    check("one photograph from the front brings a face much nearer, as seen from there", np.mean([v[0] for v in better]) < 0.7, better)
    check("two bring it nearer in all directions", np.mean([v[1] for v in best]) < 0.6, best)
    check("how the head was turned is found", max(turned) < 5, turned)
    check("a movement can be undone by itself too", max(backs) < 2e-6, backs)


for part in (solver, photo, changes, follows):
    if part.__name__ in os.environ.get("PARTS", part.__name__).split():
        common.section(part)
common.finish()
