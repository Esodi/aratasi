"""
A figure's age can be changed, folds, bags and jowls can be made more or less, there are more clothes, and the final check
sees when lines that were to go are still there.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np
from mathutils import Vector

import common
from common import check
from ui_aratasi import desk
from ui_aratasi.assistant import details, folds, pointing, skeleton, tools, verify, wardrobe


def run(tool, /, **arguments):
    text, _image, failed = tools.run(tool, arguments)
    return text, failed


def points(obj):
    found = np.empty(len(obj.data.vertices) * 3, np.float32)
    obj.data.vertices.foreach_get("co", found)
    return found.reshape(-1, 3).astype(float)


def height(obj):
    z = points(obj)[:, 2]
    return float(z.max() - z.min()), float(z.min())


def wrinkles(obj):
    import json
    material = next(s.material for s in obj.material_slots if s.material is not None and details._SKIN in s.material)
    return json.loads(material[details._SKIN])["wrinkles"]


common.new_file()
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj)
desk.now().clear()
desk.now().plan = None

# Another age.
text, failed = run("add_person", name="Ann", kind='WOMAN', age=25, face=4)
check("a figure is made", not failed, text)
run("add_skin", name="Ann")
ann = bpy.data.objects["Ann"]
young, tall, drawn, eyes = points(ann), height(ann), wrinkles(ann), [tuple(c.location) for c in ann.children if "eye" in c.name]
chin = Vector(ann[skeleton.LANDMARKS]["chin"])

text, failed = run("set_age", name="Ann", age=75)
old = points(ann)
check("she can be made older", not failed and ann["aratasi_age"] == 75 and np.abs(old - young).max() > 0.004, text)
check("and is as tall as before, on the floor", abs(height(ann)[0] - tall[0]) < 0.003 and abs(height(ann)[1] - tall[1]) < 1e-4, (tall, height(ann)))
check("the lines of the skin are those of that age", wrinkles(ann) > drawn + 0.5 and folds.NAME in ann.data.attributes, (drawn, wrinkles(ann)))
check("the eyes stay", [tuple(c.location) for c in ann.children if "eye" in c.name] == eyes)
check("she stays dressed", sorted(o[wardrobe.TAG] for o in wardrobe.garments(ann)) == ["TROUSERS", "T_SHIRT"])
check("and the places told of are moved with her", (Vector(ann[skeleton.LANDMARKS]["chin"]) - chin).length > 1e-5)

text, failed = run("set_age", name="Ann", age=25)
back = points(ann)
check("young again she is as she was", not failed and np.abs(back - young).max() < 0.002, float(np.abs(back - young).max()))
check("with her lines", abs(wrinkles(ann) - drawn) < 0.011, wrinkles(ann))
check("no figure is made a child", run("set_age", name="Ann", age=12)[1] and ann["aratasi_age"] == 25)

# Figures of earlier versions did not keep what they were made from.
del ann["aratasi_born_as"]
text, failed = run("set_age", name="Ann", age=40)
check("an older figure can be aged too, and says what was taken", not failed and "earlier version" in text, text)

# Folds, bags and jowls.
for word in ('NOSE_FOLDS', 'EYE_BAGS', 'JOWLS'):
    before = points(ann)
    text, failed = run("shape_face", name="Ann", kind='CHANGE', change=[{"part": word, "by": 2.5}])
    moved = np.linalg.norm(points(ann) - before, axis=1)
    head = float(ann[skeleton.LANDMARKS]["underside of the chin"][2]) - 0.05
    check("{:s} can be made more".format(word), not failed and 0.001 < moved.max() < 0.005 and (moved > 1e-6).sum() > 100, (text, float(moved.max())))
    check("and only at the head", not (moved[before[:, 2] < head] > 1e-6).any())
    check("the same on both sides", abs((moved[before[:, 0] > 0.005] > 1e-4).sum() - (moved[before[:, 0] < -0.005] > 1e-4).sum()) < 0.35 * (moved > 1e-4).sum())

chosen, _width = pointing.named_place(ann, 'NOSE_FOLDS')
had = verify._creased(ann, 'NOSE_FOLDS')
text, failed = run("shape_face", name="Ann", kind='CHANGE', change=[{"part": "NOSE_FOLDS", "by": -3}])
now = verify._creased(ann, 'NOSE_FOLDS')
check("and less, shape and drawn lines both", not failed and now[1] < 0.5 * had[1] and now[0] <= had[0] * 0.2, (had, now, text))

text, failed = run("shape_face", name="Ann", kind='CHANGE', change=[{"part": "MOUTH_CORNERS", "by": -3}, {"part": "EYE_BAGS", "by": -2}])
check("with proportions in one call", not failed and "EYE_BAGS" in text and "measures" in text, text)

# The final check: lines that were to go.
run("set_age", name="Ann", age=70)
check("another age has its own lines, also where some were smoothed away", verify._creased(ann, 'NOSE_FOLDS')[0] > 4e-4, verify._creased(ann, 'NOSE_FOLDS'))
asked = verify.Check("remove the cheek lines on Ann")
asked.starts()
check("the request is understood", ("Ann", 'NOSE_FOLDS') in asked._lines and ("Ann", 'FOREHEAD_LINES') not in asked._lines, asked._lines)
found = asked._still_lined()
check("lines that are still there are said", any("cheek" not in t and "nose folds" in t for t in found.values()), found)
run("mark", name="Ann", place='NOSE_FOLDS')
run("edit_part", name="Ann", do='HEAL', part="nose folds")
found = asked._still_lined()
check("and nothing once they are gone", not found, found)
check("other requests are left alone", verify._asked_away("make the sweater red") == () and verify._asked_away("add wrinkles around the eyes") == ())
check("wrinkles are all of them", len(verify._asked_away("Smooth out all the wrinkles")) == 6)
check("forehead wrinkles are only there", verify._asked_away("get rid of the wrinkles on his forehead") == ('FOREHEAD_LINES',),
      verify._asked_away("get rid of the wrinkles on his forehead"))

# More clothes.
for wear, covered in (([{"item": 'DRESS'}, {"item": 'SHOES'}], ["bottom", "feet", "top"]), ([{"item": 'JACKET'}, {"item": 'SKIRT'}], ["bottom", "feet", "top"]),
                      ([{"item": 'TROUSERS'}], ["bottom", "feet", "top"])):
    text, failed = run("dress", name="Ann", wear=wear)
    worn = sorted(slot for obj in wardrobe.garments(ann) for slot in wardrobe.ITEMS[obj[wardrobe.TAG]][0])
    check("wearing {:s}".format(" and ".join(w["item"] for w in wear)), not failed and worn == covered, (worn, text))
shoes = next(o for o in wardrobe.garments(ann) if o[wardrobe.TAG] == 'SHOES')
low = min(v.co.z for v in shoes.data.vertices)
check("shoes are on the floor, under the ankles", abs(low - height(ann)[1]) < 0.012 and max(v.co.z for v in shoes.data.vertices) < 0.2, low)
for name in ('DRESS', 'SKIRT', 'JACKET'):
    run("dress", name="Ann", wear=[{"item": name}])
    obj = next(o for o in wardrobe.garments(ann) if o[wardrobe.TAG] == name)
    reach = max(v.co.z for v in obj.data.vertices), min(v.co.z for v in obj.data.vertices)
    knee, navel = ann[skeleton.LANDMARKS]["knee"][2], ann[skeleton.LANDMARKS]["navel"][2]
    check("{:s} ends where it should".format(name.lower()), reach[1] > knee - 0.05 and (reach[1] < knee + 0.15 or name == 'JACKET') and (reach[0] > navel - 0.05),
          (reach, knee, navel))
jacket = next(o for o in wardrobe.garments(ann) if o[wardrobe.TAG] == 'JACKET')
wrist = ann[skeleton.LANDMARKS]["wrist"]
check("a jacket has its sleeves to the wrists", max(abs(v.co.x) for v in jacket.data.vertices) > abs(wrist[0]) - 0.06)
check("she is never without", run("dress", name="Ann", wear=[{"item": 'SHOES'}])[0].count(" and ") >= 2
      and {"top", "bottom"} <= {s for o in wardrobe.garments(ann) for s in wardrobe.ITEMS[o[wardrobe.TAG]][0]})


# A skirt on somebody who walks swings; it does not tear between the legs, nor does a leg come through it.
def moved(obj):
    graph = bpy.context.evaluated_depsgraph_get()
    mesh = obj.evaluated_get(graph).to_mesh()
    found = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", found)
    return found.reshape(-1, 3).astype(float)


for when in ("dressed and then walking", "walking and then dressed"):
    if when == "dressed and then walking":
        run("dress", name="Ann", wear=[{"item": 'DRESS'}])
        text, failed = run("act", name="Ann", motion="WALK")
        check("she walks in a dress", not failed, text)
    else:
        run("dress", name="Ann", wear=[{"item": 'T_SHIRT'}, {"item": 'SKIRT'}])
    item = 'DRESS' if when == "dressed and then walking" else 'SKIRT'
    cloth = next(o for o in wardrobe.garments(ann) if o[wardrobe.TAG] == item)
    rest = points(cloth)
    edges = np.array([edge.vertices for edge in cloth.data.edges])
    long = np.linalg.norm(rest[edges[:, 0]] - rest[edges[:, 1]], axis=1)
    below = (long > 0.005) & (rest[edges[:, 0], 2] < ann[skeleton.LANDMARKS]["navel"][2])  # Where it hangs.
    worst = 0.0
    for frame in (14, 20, 31, 38):
        bpy.context.scene.frame_set(frame)
        bpy.context.view_layer.update()
        now = moved(cloth)
        stretched = np.linalg.norm(now[edges[:, 0]] - now[edges[:, 1]], axis=1) / np.maximum(long, 1e-6)
        worst = max(worst, float(stretched[below].max()))
    bpy.context.scene.frame_set(1)
    # Weighted as the skin under it, it was pulled out to thirteen times its length.
    check("{:s}: the cloth is nowhere pulled apart".format(when), worst < 3.0, "{:.2f} times as long".format(worst))

common.finish()
