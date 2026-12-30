# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Bodies out of forms that melt into each other, the ready-made animals, and their coats. No window needed."""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np

import common
from common import check
from ui_aratasi import desk
from ui_aratasi.assistant import animals, details, feedback, forms, tools


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    desk.now().clear()
    desk.now().plan = None


def run(tool, **given):
    text, _image, failed = tools.run(tool, given)
    return text, failed


def points(obj):
    values = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", values)
    return values.reshape(-1, 3)


def attribute(obj, name, field, size):
    values = np.empty(len(obj.data.vertices) * size, np.float32)
    obj.data.attributes[name].data.foreach_get(field, values)
    return values.reshape(-1, size)


def part(obj, name):
    index = obj.vertex_groups[name].index
    return np.array([any(g.group == index for g in v.groups) for v in obj.data.vertices])


def closed(obj):
    """How many edges do not have two faces, and the volume inside."""
    import bmesh
    mesh = bmesh.new()
    mesh.from_mesh(obj.data)
    found = sum(len(edge.link_faces) != 2 for edge in mesh.edges), mesh.calc_volume(signed=True), min(face.calc_area() for face in mesh.faces)
    mesh.free()
    return found


def handles(obj):
    """How many holes go through the largest piece, as one goes through a ring."""
    import bmesh
    mesh = bmesh.new()
    mesh.from_mesh(obj.data)
    mesh.verts.ensure_lookup_table()
    left, most = set(mesh.verts), []
    while left:
        piece, waiting = set(), [left.pop()]
        while waiting:
            vert = waiting.pop()
            piece.add(vert)
            for edge in vert.link_edges:
                other = edge.other_vert(vert)
                if other in left:
                    left.discard(other)
                    waiting.append(other)
        if len(piece) > len(most):
            most = piece
    edges, faces = {e for v in most for e in v.link_edges}, {f for v in most for f in v.link_faces}
    found = 1 - (len(most) - len(edges) + len(faces)) // 2
    mesh.free()
    return found


def the_dog():
    empty()
    began = time.time()
    text, failed = run("form_body", like="DOG", name="Rex", height=0.6, location=[1, 2, 0])
    check("a dog is made", not failed and "WARNING" not in text, text[:300])
    print("     in {:.1f} s".format(time.time() - began))
    dog = bpy.data.objects["Rex"]
    open_edges, volume, smallest = closed(dog)
    check("one closed skin without a hole", open_edges == 0 and smallest > 0, (open_edges, smallest))
    check("which faces outwards and has the volume of a dog", 0.025 < volume < 0.048, volume)
    at = points(dog)
    back = float(at[part(dog, "back")][:, 2].max() + dog.location.z)
    check("its shoulder is as high as asked for", abs(back - 0.6) < 0.02, back)
    check("it stands on the ground", abs(at[:, 2].min() + dog.location.z) < 1e-4, at[:, 2].min() + dog.location.z)
    check("at its place, two eyes with it", tuple(round(v, 4) for v in dog.location[:2]) == (1, 2) and len([c for c in dog.children if c.name.endswith("eye")]) == 2)
    skin = at[part(dog, "front leg left")], at[part(dog, "front leg right")]
    check("both sides are alike", len(skin[0]) > 100 and np.abs(skin[0].mean(axis=0) * (-1, 1, 1) - skin[1].mean(axis=0)).max() < 1e-3, [s.mean(axis=0).tolist() for s in skin])
    check("it looks towards -Y", at[part(dog, "nose")][:, 1].mean() < at[part(dog, "tail")][:, 1].mean() - 0.7)
    eye = next(c for c in dog.children if c.name.endswith("left eye"))
    lids = at[part(dog, "eye opening left")]
    ball = np.linalg.norm(lids - np.array(eye.location), axis=1)
    check("the lids open in front of the eye", len(lids) > 40 and ball.min() < eye.dimensions.x * 0.62, (len(lids), float(ball.min()), eye.dimensions.x / 2))
    fur, flow = attribute(dog, forms.FUR, "value", 1)[:, 0], attribute(dog, forms.FLOW, "vector", 3)
    check("no fur on the nose, short on the head, long on the tail", fur[part(dog, "nose")].max() < 0.004 and fur[part(dog, "head")].mean() < 0.015 < 0.03 < fur[part(dog, "tail")].mean(),
          [float(fur[part(dog, w)].mean()) for w in ("nose", "head", "tail")])
    check("it lies back on the body and down on the legs", flow[part(dog, "trunk")][:, 1].mean() > 0.8 and flow[part(dog, "front leg left")][:, 2].mean() < -0.7)

    text, failed = run("add_hair", name="Rex", kind="FUR", count=20000)
    check("the coat grows", not failed and "own length" in text, text[:200])
    hair = bpy.data.objects["Rex fur"]
    strands = np.empty(len(hair.data.points) * 3, np.float32)
    hair.data.attributes["position"].data.foreach_get("vector", strands)
    strands = strands.reshape(20000, -1, 3)
    long = np.linalg.norm(np.diff(strands, axis=1), axis=2).sum(axis=1)
    roots = strands[:, 0]
    nose = at[part(dog, "nose")]
    near_nose = np.linalg.norm(roots - nose.mean(axis=0), axis=1) < 0.009
    check("each part has its own length", long.min() < 0.007 and long.max() > 0.035, (float(long.min()), float(long.max())))
    check("the nose stays bare", near_nose.sum() <= 6, int(near_nose.sum()))
    text, failed = run("add_hair", name="Rex", kind="FUR", count=20000, thickness=0.00005)
    check("strands too thin to cover the skin are not taken", not failed and "0.05 mm" not in text and "let the skin through" in text, text[:300])
    hair = bpy.data.objects["Rex fur"]
    shades = np.empty(20000 * 4, np.float32)
    hair.data.attributes[details.COAT].data.foreach_get("color", shades)
    check("and the strands have the colours of the parts", shades.reshape(-1, 4)[:, 0].std() > 0.03, float(shades.reshape(-1, 4)[:, 0].std()))
    began = time.time()
    text, failed = run("form_body", name="Rex", colors={"ears left": "#101010"})
    print("     colour in {:.1f} s".format(time.time() - began))
    check("another colour for one part, and a word about the coat", not failed and "fur still is the old one" in text and attribute(dog, forms.COAT, "color", 4)[part(dog, "ears left")][:, :3].mean() < 0.08, text[:200])


def every_animal():
    for kind in animals.KINDS:
        empty()
        text, failed = run("form_body", like=kind, name="Beast", detail=0.012 * animals.like(kind)["tall"] / 0.575)
        beast = bpy.data.objects.get("Beast")
        check("{:s} is made".format(kind), not failed and "loose" not in text and beast is not None, text[:300] if failed else text[-300:])
        if beast is None:
            continue
        open_edges, volume, _smallest = closed(beast)
        check("{:s} is closed".format(kind), open_edges == 0 and volume > 0, (open_edges, volume))
        check("{:s} has no hole through it".format(kind), handles(beast) == 0, handles(beast))
        lost = [word for word in ("nose", "mouth left", "ears left", "tail") if word in beast.vertex_groups and part(beast, word).sum() < 6]
        check("{:s} has its parts".format(kind), not lost and len(beast.vertex_groups) > 25, (lost, len(beast.vertex_groups)))


def one_part():
    empty()
    run("form_body", like="CAT", name="Tom", detail=0.006)
    tom = bpy.data.objects["Tom"]
    before, tail = points(tom), part(tom, "tail")
    head = before[part(tom, "head")].mean(axis=0)
    text, failed = run("form_body", name="Tom", detail=0.006, forms=[{"part": "tail", "path": [[0, 0.165, 0.222, 0.014], [0, 0.22, 0.3, 0.013], [0, 0.23, 0.45, 0.012]], "fur": 0.03}])
    after = points(tom)
    check("a part gets another form", not failed and after[part(tom, "tail")][:, 2].max() > 0.44 > before[tail][:, 2].max(), text[:200])
    check("the rest stays as it was", np.abs(after[part(tom, "head")].mean(axis=0) - head).max() < 1e-3)
    check("it is the same object with its eyes", len(tom.children) == 2 and len([o for o in bpy.data.objects if o.name.startswith("Tom")]) == 3, [o.name for o in bpy.data.objects])
    text, failed = run("form_body", name="Tom", detail=0.006, remove=["whiskers"])
    check("a part is taken away", not failed and "whiskers left" not in tom.vertex_groups, text[:200])
    text, failed = run("form_body", name="Tom", remove=["wings"])
    check("one it does not have is said", failed and "its parts: trunk" in text, text[:200])
    text, failed = run("form_body", name="Tom", like="HORSE")
    check("a cat does not become a horse", failed and "new name" in text, text[:200])
    text, failed = run("form_body", name="Tom", detail=0.006, eyes=[{"at": [0.0178, -0.2085, 0.2765], "radius": 0.0084}, {"at": [-0.0178, -0.2085, 0.2765], "radius": 0.0084}])
    check("both eyes given are two eyes, not four", not failed and len(tom.children) == 2, ([c.name for c in tom.children], text[:200]))
    tom.data.vertices[0].co.x += 0.01
    moved = tom.data.vertices[0].co.x
    text, failed = run("form_body", name="Tom", colors={"tail": "#FFFFFF"})
    check("a colour leaves fine work alone", not failed and tom.data.vertices[0].co.x == moved and attribute(tom, forms.COAT, "color", 4)[part(tom, "tail")][:, 0].mean() > 0.6, text[:200])
    new_tail = [{"part": "tail", "path": [[0, 0.165, 0.222, 0.014], [0, 0.22, 0.3, 0.01]]}]
    text, failed = run("form_body", name="Tom", detail=0.006, forms=new_tail)
    check("fine work is not thrown away unasked", failed and "again" in text, text[:300])
    text, failed = run("form_body", name="Tom", forms=new_tail, again=True, detail=0.006)
    check("but when it is said", not failed, text[:200])
    run("form_body", like="CAT", name="Big", height=0.5, detail=0.012)
    text, failed = run("form_body", name="Big", detail=0.012, forms=[{"part": "horn", "path": [[0, -0.38, 0.62, 0.02], [0, -0.42, 0.75, 0.004]], "apart": True}])
    big = points(bpy.data.objects["Big"])
    check("what is given to a larger one is meant in the metres of the scene", not failed and abs(big[part(bpy.data.objects["Big"], "horn")][:, 2].max() - 0.754) < 0.01, text[:200])


def own_forms():
    empty()
    text, failed = run("form_body", name="Bean", detail=0.004, forms=[
        {"part": "body", "path": [[0, -0.2, 0.2, 0.06], [0, 0, 0.25, 0.1], [0, 0.2, 0.2, 0.05]], "color": "#808080", "marking": "SPOTS", "marking_color": "#000000", "marking_size": 0.05},
        {"part": "ear", "at": [0.06, -0.15, 0.27], "size": [0.02, 0.05, 0.09], "mirror": True},
        {"part": "mouth", "path": [[0.0, -0.3, 0.18, 0.004], [0.05, -0.3, 0.19, 0.004]], "cut": True, "on_skin": True, "mirror": True, "color": "#400000"},
        {"part": "spike", "path": [[0, 0.24, 0.2, 0.02], [0, 0.34, 0.22, 0.002]], "apart": True}])
    bean = bpy.data.objects.get("Bean")
    check("a body from forms of one's own", not failed and bean is not None and "WARNING" not in text, text[:400])
    open_edges, volume, _s = closed(bean)
    check("closed", open_edges == 0 and volume > 0, (open_edges, volume))
    at = points(bean)
    check("as thick as asked for", abs(at[part(bean, "body")][:, 0].max() - 0.1) < 0.004, float(at[part(bean, "body")][:, 0].max()))
    mouth = at[part(bean, "mouth left")]
    check("the mouth lies on the skin, although it was given in the air", len(mouth) > 20 and mouth[:, 1].min() > -0.27, (len(mouth), float(mouth[:, 1].min()) if len(mouth) else None))
    check("the spike is sharp", at[part(bean, "spike")][:, 1].max() > 0.338)
    coat = attribute(bean, forms.COAT, "color", 4)[part(bean, "body")][:, 0]
    check("spots in two colours", 0.05 < (coat < 0.05).mean() < 0.6 and (coat > 0.18).mean() > 0.3, (float((coat < 0.05).mean()), float((coat > 0.18).mean())))
    for word, wrong, expected in (
            ("a form without a name", [{"path": [[0, 0, 0, 1]]}], "part"), ("a path without a radius", [{"part": "a", "path": [[0, 0, 0]]}], "radius"), ("a radius of nothing", [{"part": "a", "path": [[0, 0, 0, 0]]}], "radius"),
            ("neither path nor egg", [{"part": "a", "at": [0, 0, 0]}], "either"), ("only cuts", [{"part": "a", "path": [[0, 0, 0, 1]], "cut": True}], "not cut"),
            ("mirrored over the middle", [{"part": "a", "path": [[-1, 0, 0, 1], [1, 0, 0, 1]], "mirror": True}], "one side")):
        text, failed = run("form_body", name="Wrong", forms=wrong)
        check(word + " is refused in words", failed and expected in text and "Wrong" not in bpy.data.objects, text[:200])
    text, failed = run("form_body", name="Two", detail=0.02, forms=[{"part": "a", "path": [[0, 0, 0, 0.1]]}, {"part": "b", "path": [[0, 1, 0, 0.1]]}])
    check("two loose pieces are said", not failed and "2 loose pieces" in text, text[-200:])
    text, failed = run("form_body", name="Bean", like="DOG")
    check("a name that is taken", failed, text[:200])
    text, failed = run("form_body", name="Tall", height=2.0, detail=0.03, forms=[{"part": "a", "path": [[0, 0, 0.1, 0.1], [0, 0, 0.9, 0.05]]}])
    check("a height for forms of one's own", not failed and abs(bpy.data.objects["Tall"].dimensions.z - 2) < 0.03 and "DEVIATION" not in text, (text[:100], bpy.data.objects["Tall"].dimensions.z))
    told = json.loads(bpy.data.objects["Bean"][forms.KEPT])
    check("the forms are kept with it", [f["part"] for f in told["forms"]] == ["body", "ear", "mouth", "spike"], told)


def the_mane():
    empty()
    run("form_body", like="HORSE", name="Star", detail=0.03)
    text, failed = run("add_hair", name="Star", kind="FUR", count=30000)
    star, hair = bpy.data.objects["Star"], bpy.data.objects["Star fur"]
    strands = np.empty(len(hair.data.points) * 3, np.float32)
    hair.data.attributes["position"].data.foreach_get("vector", strands)
    strands = strands.reshape(30000, -1, 3)
    long = np.linalg.norm(np.diff(strands, axis=1), axis=2).sum(axis=1)
    mane = strands[(long > 0.15) & (strands[:, 0, 1] < 0)]
    from mathutils.bvhtree import BVHTree
    tree = BVHTree.FromObject(star, bpy.context.evaluated_depsgraph_get())
    inside = 0
    for tip in mane[:, -1]:
        found, normal, _i, _d = tree.find_nearest(tip.tolist())
        inside += (np.array(found) - tip) @ np.array(normal) > 0.01
    check("the mane falls beside the neck and not through it", not failed and len(mane) > 100 and inside < len(mane) * 0.05 and mane[:, -1, 0].mean() > 0.05, (len(mane), inside, float(mane[:, -1, 0].mean()) if len(mane) else None))


for section in (the_dog, every_animal, one_part, own_forms, the_mane):
    common.section(section)
common.finish()
