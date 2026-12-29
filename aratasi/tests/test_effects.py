# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Effects of films: things that break and explode, magic and energy, and what is done to the finished picture. Measured in the scene and in
small rendered pictures.

    aratasi --background --factory-startup --python-exit-code 1 --python test_effects.py

The environment variable PARTS names the parts to run, so that they can run side by side; without it all of them run.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402
from common import check  # noqa: E402
from mathutils import Vector  # noqa: E402


def run(tool, /, _fails=False, **arguments):
    from ui_aratasi.assistant import tools
    text, _image, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments), False, text)
    if "DEVIATION" in text:
        check("{:s} {!s} does what it says".format(tool, arguments), False, text)
    return text


def at(frame):
    bpy.context.scene.frame_set(int(frame))
    bpy.context.view_layer.update()


def pieces(name):
    from ui_aratasi.assistant import breaking
    return [o for o in bpy.data.objects if o.get(breaking.TAG) == name]


def box(name, size, location, color=None):
    run("add_object", shape="CUBE", name=name, size=size, location=location)
    if color:
        run("set_material", names=[name], color=color)


def ball(name, size, location):
    run("add_object", shape="SPHERE", name=name, size=[size] * 3, location=location)


def picture_of(frame, wide=200, high=112, engine='BLENDER_EEVEE'):
    """What is seen at a frame, as numbers from 0 to 1, the first row at the bottom."""
    scene = bpy.context.scene
    at(frame)
    render = scene.render
    render.engine, render.resolution_x, render.resolution_y, render.resolution_percentage = engine, wide, high, 100
    scene.eevee.taa_render_samples = 8
    render.image_settings.file_format = 'PNG'
    render.filepath = os.path.join(common.out_folder(), "effects_{:d}.png".format(frame))
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(render.filepath, check_existing=False)
    try:
        rows = np.array(image.pixels[:], np.float32).reshape(high, wide, 4)[..., :3]
    finally:
        bpy.data.images.remove(image)
    return rows


def left_over():
    """Everything in the file that an effect could forget."""
    return {kind: len(getattr(bpy.data, kind)) for kind in ("objects", "meshes", "materials", "collections", "actions", "scenes", "lights", "curves", "cameras")}


def falls():
    """Something falls and breaks where it lands."""
    from ui_aratasi.assistant import effects
    box("Ground", [8, 8, 0.2], [0, 0, -0.1])
    run("create_surface", name="Vase", profile=[[0, 0], [.09, 0], [.16, .12], [.17, .22], [.08, .36], [.1, .42]], location=[0, 0, 1.2])
    run("simulate", kind="FALL", names=["Vase"])
    before = left_over()
    text = run("effect", kind="SHATTER", names=["Vase"])
    vase, first = bpy.data.objects["Vase"], int(effects.known()[0]["first"])
    parts = pieces("Vase")
    fall = math.sqrt(2 * 1.2 / 9.81) * 24
    check("it breaks when it lands", abs(first - 1 - fall) < 1.6, (first, fall, text))
    check("into pieces like clay", len(parts) >= 30 and "ceramic" in text, text)
    from mathutils import noise
    from ui_aratasi.assistant import breaking
    rough = []
    for clock in (3, 4):
        noise.seed_set(clock)  # As it would be at another time of the day.
        rough.append(breaking._rough([np.array(((0.0, 0, 0), (1, 0, 0), (0, 1, 0)))], 0.1, 0.5, 4)[0])
    check("in the same way whenever it is done", np.array_equal(*rough), "")
    at(first)
    check("until then it is whole", not vase.hide_render and all(p.hide_render for p in parts), "")
    low = min((p.matrix_world @ Vector(c)).z for p in parts for c in p.bound_box)
    high = max((p.matrix_world @ Vector(c)).z for p in parts for c in p.bound_box)
    check("the pieces begin where it is, on the ground", abs(low) < 0.03 and abs(high - 0.42) < 0.04, (low, high))
    at(first + 1)
    check("and then they are seen in its place", vase.hide_render and not any(p.hide_render for p in parts), "")
    at(first + 90)
    points = np.array([(p.matrix_world @ v.co)[:] for p in parts for v in p.data.vertices])
    check("at last they lie on the ground, none in it", -0.012 < points[:, 2].min() and points[:, 2].max() < 0.25, (points[:, 2].min(), points[:, 2].max()))
    resting = [p.matrix_world.translation.copy() for p in parts]
    at(first + 95)
    check("and are still", max((p.matrix_world.translation - r).length for p, r in zip(parts, resting)) < 0.01, "")
    text = run("get_scene")
    check("nobody is told of every piece", "piece" not in text and "Shatter of Vase" in text, text)
    text = run("timeline")
    check("but when it breaks", "effect Shatter of Vase" in text, text)
    check("it fits the movement", not effects.faults(), effects.faults())
    vase.location.x += 1.0
    run("simulate", kind="FALL", names=["Vase"])
    check("it is noticed that the movement is another one now", "elsewhere" in str(effects.faults()), effects.faults())
    text = run("effect", kind="SHATTER", names=["Vase"], pieces=12)
    check("done again it takes the place of the first", len(effects.known()) == 1 and len(pieces("Vase")) == 12 and "instead of" in text and not effects.faults(), text)
    run("effect", remove=True, names=["Vase"])
    at(first + 5)
    after = left_over()
    after["actions"], before["actions"] = 0, 0  # The fall is a new one.
    check("taken away nothing is left of it, and it is whole again", after == before and not vase.hide_render, (before, after))
    run("effect", _fails=True, remove=True)


def struck():
    """Something goes through a pane, and what is far from it stays in its frame."""
    from ui_aratasi.assistant import effects
    box("Ground", [30, 30, 0.2], [0, 0, -0.1])
    box("Window", [1.6, 0.012, 1.4], [0, 0, 1.2])
    run("set_material", names=["Window"], preset="GLASS")
    ball("Ball", 0.24, [0.3, -3, 1.3])
    run("effect", _fails=True, kind="SHATTER", names=["Window"], by="Ball")
    run("animate", name="Ball", style="STEADY", poses=[{"frame": 1, "location": [.2, -3, 1.2]}, {"frame": 25, "location": [.2, 3, 1.2]}])
    text = run("effect", kind="SHATTER", names=["Window"], by="Ball", reach=0.6)
    parts, row = pieces("Window"), effects.known()[0]
    # It goes 6 m in 24 frames, and touches with its front, 0.126 m before its middle arrives.
    true = 1 + (3 - 0.126) / 0.25
    check("the moment it is struck", abs(row["first"] - math.floor(true)) < 1 and "strikes" in text, (row["first"], true, text))
    still = [p for p in parts if p.animation_data is None or not any(c.data_path == "location" for c in _curves(p))]
    check("what is far from it stays", 3 < len(still) < len(parts) - 10, (len(still), len(parts)))
    check("and only that", all((p.location - Vector((.2, 0, 1.2))).length > 0.55 for p in still), "")
    near = [p for p in parts if (p.location - Vector((.2, 0, 1.2))).length < 0.13 and p not in still]
    at(row["first"])
    begin = {p.name: p.matrix_world.translation.copy() for p in near}
    at(row["first"] + 3)
    speeds = [(p.matrix_world.translation - begin[p.name]).y / 3 * 24 for p in near]
    check("what was hit flies on with the ball", near and 3.0 < np.median(speeds) < 9.0, speeds)
    sizes = [max(p.dimensions) for p in near], [max(p.dimensions) for p in still]
    check("the pieces are small where it was hit", np.median(sizes[0]) < 0.6 * np.median(sizes[1]), (np.median(sizes[0]), np.median(sizes[1])))
    glass = bpy.data.objects["Window"].active_material
    check("one sees through a pane, also in quick pictures", glass.use_raytrace_refraction and glass.thickness_mode == 'SLAB' and bpy.context.scene.eevee.use_raytracing, "")
    ball("Lens", 0.5, [3, 0, 0.25])
    run("set_material", names=["Lens"], preset="GLASS")
    check("a ball of glass is another matter", bpy.data.objects["Lens"].active_material.thickness_mode == 'SPHERE' and glass.thickness_mode == 'SLAB', "")
    for kind, words in (("BOX", None), ("Eva", "person")):
        if words:
            run("add_person", name=kind, kind="WOMAN", location=[4, 0, 0])
            check("people do not break", words in run("effect", _fails=True, kind="SHATTER", names=[kind], first_frame=5), "")


def _curves(obj):
    from ui_aratasi import motion
    return motion.fcurves(obj)


def explodes():
    """Fire, light, pieces and a trembling camera, and nothing of it is left when it is taken away."""
    from ui_aratasi.assistant import blast, bursts, effects
    box("Ground", [40, 40, 0.2], [0, 0, -0.1], "#5a5550")
    box("Crate", [1, 1, 1], [0, 0, 0.5])
    run("set_material", names=["Crate"], preset="OAK")
    run("set_lighting", preset="DAY")
    run("set_camera", location=[0, -12, 2.5], look_at=[0, 0, 1.2])
    before = left_over()
    calm = picture_of(12)
    text = run("effect", kind="EXPLOSION", names=["Crate"], first_frame=10)
    check("it breaks like wood", "wood" in text and len(pieces("Crate")) >= 20, text)
    check("the report does not take the hidden crate for a moving one", "Crate: poses" not in text and "did not name it" not in text, text)
    hot = picture_of(15)
    middle = hot[35:80, 80:120]
    check("there is fire", middle[..., 0].max() > 0.85 and (middle[..., 0] - middle[..., 2]).max() > 0.3, (middle[..., 0].max(), (middle[..., 0] - middle[..., 2]).max()))
    check("where there was none", np.abs(hot - calm).mean() > 0.01, np.abs(hot - calm).mean())
    late = picture_of(60)
    smoke = late[35:95, 70:130]
    check("later it is smoke, which does not shine", (smoke[..., 0] - smoke[..., 2]).max() < 0.55, (smoke[..., 0] - smoke[..., 2]).max())
    camera = bpy.context.scene.camera
    at(9)
    quiet = camera.matrix_world.to_quaternion()
    turned = []
    for frame in range(11, 20):
        at(frame)
        turned.append(math.degrees(quiet.rotation_difference(camera.matrix_world.to_quaternion()).angle))
    at(80)
    calmed = math.degrees(quiet.rotation_difference(camera.matrix_world.to_quaternion()).angle)
    check("the camera trembles and comes to rest", 0.1 < max(turned) < 6 and calmed < 0.02, (max(turned), calmed))
    run("set_camera", location=[0, -1.2, 0.8], look_at=[0, 0, 0.8])
    check("a camera inside of it is noticed", "inside the explosion" in run("effect", kind="EXPLOSION", names=["Crate"], first_frame=10), "")
    run("effect", remove=True)
    after = left_over()
    before["actions"] = after["actions"] = 0
    check("nothing is left", after == before and not any(m.name.startswith(blast.SHAKES) for c in _curves(camera) for m in c.modifiers) and not effects.known()
          and not any(bursts.TAG in o for o in bpy.data.objects), (before, after))
    text = run("effect", kind="EXPLOSION", at=[5, 5, 1], size=3, first_frame=4)
    check("also at a place where nothing is", "3 m" in text, text)
    run("effect", _fails=True, kind="EXPLOSION")
    run("effect", _fails=True, kind="EXPLOSION", at=[0, 0, 0], size=0)


def rises():
    """Smoke from a chimney: there at once, for the whole film, moving, in the wind, and gone without a trace."""
    scene = bpy.context.scene
    box("House", [4, 4, 3], [0, 0, 1.5], "#8a6a4a")
    box("Chimney", [0.5, 0.5, 1.4], [1, 0, 3.5], "#6a4a40")
    run("set_lighting", preset="DAY")
    run("set_camera", location=[0, -22, 4], look_at=[0, 0, 5])
    before, end = left_over(), scene.frame_end
    clear = picture_of(1)
    text = run("effect", kind="SMOKE", names=["Chimney"], size=6, color="#303030")
    check("it comes out of the top", "4.2]" in text and "rises 6 m" in text, text)
    check("and does not make the film longer", scene.frame_end == end, scene.frame_end)
    first, later, last = picture_of(1), picture_of(30), picture_of(end)

    def where(rows):
        """How much smoke there is, and its middle: from 0 left to 1 right, and from 0 at the bottom to 1 at the top."""
        much = np.abs(rows - clear).sum(axis=2)
        much[much < 0.03] = 0
        down, across = np.indices(much.shape)
        return float((much > 0).mean()), float((much * across).sum() / max(much.sum(), 1e-9) / much.shape[1]), float((much * down).sum() / max(much.sum(), 1e-9) / much.shape[0])
    seen = [where(rows) for rows in (first, later, last)]
    check("it is seen at the first, a middle and the last frame", all(0.01 < much < 0.25 for much, _x, _y in seen), seen)
    check("above the chimney", all(0.5 < x < 0.62 and y > 0.45 for _much, x, y in seen), seen)
    moved = [float(np.abs(a - b).sum(axis=2).max()) for a, b in ((first, later), (later, last))]
    check("it moves", min(moved) > 0.05, moved)
    text = run("effect", kind="SMOKE", names=["Chimney"], size=6, wind=[-3, 0, 0], color="#303030")
    blown = where(picture_of(30))
    check("the wind carries it away", "carried" in text and "instead of the one before" in text and blown[1] < seen[1][1] - 0.05, (blown, seen[1], text))
    text = run("effect", kind="SMOKE", names=["Chimney"], size=6, first_frame=60)
    check("it can begin later", where(picture_of(50))[0] < 0.002 < where(picture_of(160))[0], (where(picture_of(50)), where(picture_of(160))))
    run("effect", remove=True, kind="SMOKE")
    check("nothing is left of it", left_over() == before, (left_over(), before))
    run("add_object", shape="CYLINDER", name="Cup", size=[0.08, 0.08, 0.1], location=[8, 0, 0.05])
    text = run("effect", kind="SMOKE", names=["Cup"])
    check("steam of a cup is as high as steam of a cup", "0.24" in text or "0.25" in text, text)
    check("a size that cannot be is refused", "size is how high" in run("effect", True, kind="SMOKE", names=["Cup"], size=500))
    text = run("simulate", True, kind="SMOKE", names=["Cup"], wind=[1, 0, 0])
    check("smoke that is worked out has no wind, and says what has", "effect SMOKE" in text, text)


def shines():
    """Every effect of light is seen where it should be, and only as long as it lasts."""
    from ui_aratasi.assistant import effects, picture
    box("Ground", [40, 40, 0.2], [0, 0, -0.1], "#202024")
    box("A", [.4, .4, .4], [-2, 0, 1.2], "#404040")
    box("B", [.4, .4, .4], [2, 0, 1.2], "#404040")
    run("set_lighting", preset="NIGHT")
    run("set_camera", location=[0, -9, 1.6], look_at=[0, 0, 1.3])
    run("animate", name="B", poses=[{"frame": 1, "location": [2, 0, 1.2]}, {"frame": 60, "location": [2, 0, 2.4]}])
    dark = {frame: picture_of(frame) for frame in (24, 120)}
    bpy.context.scene.frame_end = 130
    sides = {"left": np.s_[30:90, 18:62], "right": np.s_[30:105, 138:182], "middle": np.s_[30:90, 80:120], "all": np.s_[:, :]}
    for kind, where, more in (
            ("BEAM", "middle", {"names": ["A"], "thing": "B"}), ("BOLT", "middle", {"names": ["A"], "thing": "B", "seconds": 1.4}), ("ENERGY_BALL", "middle", {"at": [0, 0, 1.3]}),
            ("SHIELD", "left", {"names": ["A"]}), ("AURA", "left", {"names": ["A"]}), ("HOLOGRAM", "left", {"names": ["A"]}), ("MAGIC", "left", {"names": ["A"]}),
            ("TRAIL", "right", {"names": ["B"]}), ("PORTAL", "middle", {"at": [0, 1, 1.6]}), ("SPARKS", "middle", {"at": [0, 0, 0.5]}), ("FIREWORK", "all", {"at": [0, 12, 5], "size": 5}),
            ("CONFETTI", "all", {"at": [0, 0, 0]}), ("PUFF", "middle", {"at": [0, 0, 0.8], "size": 1.2, "color": "#C0C0C0", "seconds": 3}), ("DISSOLVE", "left", {"names": ["A"], "seconds": 2})):
        made = {"seconds": 2.0, "first_frame": 2, **more}
        if kind in {"FIREWORK", "PUFF"} and "seconds" not in more:
            made.pop("seconds")
        text = run("effect", kind=kind, **made)
        frame = 24 if kind not in {"FIREWORK", "CONFETTI"} else 40
        if frame not in dark:
            run("effect", remove=True)
            dark[frame] = picture_of(frame)
            text = run("effect", kind=kind, **made)
        change = np.abs(picture_of(frame) - dark[frame]).max(axis=2)
        inside = change[sides[where]]
        check("{:s} is seen".format(kind), inside.max() > 0.12 and (inside > 0.04).sum() > 12, (float(inside.max()), int((inside > 0.04).sum()), text[:200]))
        check("{:s} makes a glow".format(kind) if kind in effects._SHINES else "{:s} does not".format(kind), any(r["kind"] == 'GLOW' for r in picture.listed()) == (kind in effects._SHINES), picture.listed())
        if kind not in {"DISSOLVE"}:
            change = np.abs(picture_of(120) - dark[120]).max(axis=2)
            check("{:s} is over at last".format(kind), np.quantile(change, 0.995) < 0.06, float(np.quantile(change, 0.995)))
        run("effect", remove=True)
        check("{:s} leaves nothing".format(kind), not effects.known() and not picture.listed(), picture.listed())
    run("effect", _fails=True, kind="TRAIL", names=["A"])
    run("effect", _fails=True, kind="BEAM", names=["A"])
    run("effect", _fails=True, kind="MAGIC")


def vanishes():
    """Somebody vanishes with all that belongs to them, and somebody comes out of nothing."""
    from ui_aratasi.assistant import effects
    run("add_person", name="Eva", kind="WOMAN", location=[-1, 0, 0])
    run("add_person", name="Adam", kind="MAN", location=[1, 0, 0])
    run("add_hair", name="Eva", kind="SCALP", count=3000)
    run("set_lighting", preset="DAY")
    run("set_camera", location=[0, -6, 1.2], look_at=[0, 0, 0.9])
    bpy.context.scene.frame_end = 100
    before = left_over()
    skin = [slot.material for slot in bpy.data.objects["Eva"].material_slots]
    both = picture_of(5)
    run("effect", kind="DISSOLVE", names=["Eva"], first_frame=10, seconds=2)
    run("effect", kind="APPEAR", names=["Adam"], first_frame=10, seconds=2)
    empty = picture_of(5)
    left, right = np.s_[15:100, 45:90], np.s_[15:100, 110:155]


    def other(one, two, where):
        """How many points of the picture are not the same."""
        return int((np.abs(one - two)[where].max(axis=2) > 0.1).sum())
    check("before it she is there and he is not", other(both, empty, left) < 20 and other(both, empty, right) > 150, (other(both, empty, left), other(both, empty, right)))
    done = picture_of(95)
    check("after it she is gone and he is there", other(both, done, left) > 150 and other(both, done, right) < 20, (other(both, done, left), other(both, done, right)))
    check("a second one on her is refused", "already" in run("effect", _fails=True, kind="HOLOGRAM", names=["Eva"]), "")
    run("effect", remove=True)
    check("she has her own skin again", [slot.material for slot in bpy.data.objects["Eva"].material_slots] == skin and left_over() == before,
          ([slot.material for slot in bpy.data.objects["Eva"].material_slots], skin, before, left_over()))
    run("effect", kind="DISSOLVE", names=["Eva"], first_frame=10)
    run("update_object", name="Eva", new_name="Mia")
    check("a new name is followed", effects.known()[0]["names"] == ["Mia"], effects.known())
    text = run("delete_objects", names=["Adam"])
    check("what is about others stays", len(effects.known()) == 1, text)
    check("and his eyes went with him", not any(o.name.startswith("Adam") for o in bpy.data.objects) and "belong to a person" in text, [o.name for o in bpy.data.objects])
    run("delete_objects", names=["Mia"])
    check("an effect goes with the last of its things", not effects.known(), effects.known())


def pictures():
    """What is done to the finished picture."""
    from ui_aratasi.assistant import picture, views
    scene = bpy.context.scene
    box("Ground", [40, 40, 0.2], [0, 0, -0.1], "#6070a0")
    box("Box", [1, 1, 1], [0, 0, 0.5], "#b05030")
    run("set_lighting", preset="DAY")
    run("set_camera", location=[0, -6, 2], look_at=[0, 0, 0.6])
    scene.frame_end = 100
    plain = picture_of(50)
    run("picture_effect", kind="LOOK", look="BLACK_AND_WHITE", strength=100)
    grey = picture_of(50)
    check("black and white has no colour", (grey.max(axis=2) - grey.min(axis=2)).max() < 0.03 < (plain.max(axis=2) - plain.min(axis=2)).max(), (grey.max(axis=2) - grey.min(axis=2)).max())
    run("picture_effect", kind="LOOK", look="WARM")
    warm = picture_of(50)
    check("another look takes its place", (warm[..., 0] - warm[..., 2]).mean() > (plain[..., 0] - plain[..., 2]).mean() + 0.03 and sum(r["kind"] == 'LOOK' for r in picture.listed()) == 1, "")
    run("picture_effect", remove=True)
    check("taken away, the picture is as it was", np.abs(picture_of(50) - plain).max() < 0.02 and picture.GROUP not in bpy.data.node_groups, np.abs(picture_of(50) - plain).max())
    run("picture_effect", kind="VIGNETTE", strength=100)
    round_ = picture_of(50)
    check("the corners are darker, the middle is not", round_[:8, :8].mean() < 0.75 * plain[:8, :8].mean() and abs(round_[50:60, 90:110].mean() - plain[50:60, 90:110].mean()) < 0.02, "")
    run("picture_effect", kind="GRAIN", strength=80)
    check("grain is another in each picture", np.abs(picture_of(50) - picture_of(51)).mean() > 0.004, "")
    run("picture_effect", remove=True)
    run("picture_effect", kind="FADE_IN", seconds=1)
    run("picture_effect", kind="FADE_OUT", seconds=1)
    light = [picture_of(frame).mean() for frame in (1, 13, 50, 88, 100)]
    check("it comes out of black and goes into black", light[0] < 0.02 < light[1] < light[2] > light[3] > 0.02 > light[4] - 0.01, light)
    run("picture_effect", kind="DIP", first_frame=50, seconds=0.5)
    check("and through black at a cut", picture_of(50).mean() < 0.03 and picture_of(40).mean() > 0.9 * light[2], (picture_of(50).mean(), picture_of(40).mean()))
    run("picture_effect", _fails=True, kind="DIP")
    run("picture_effect", _fails=True, kind="FADE_IN", first_frame=400)
    run("picture_effect", remove=True)
    run("picture_effect", kind="BARS")
    bars = picture_of(50)
    check("the bars leave a picture as wide as in a cinema", bars[:10].max() < 0.02 and bars[-10:].max() < 0.02 and np.abs(bars[40:70] - plain[40:70]).max() < 0.02, (bars[:10].max(), bars[-10:].max()))
    rows = np.flatnonzero(bars.mean(axis=(1, 2)) > 0.05)
    check("of 2.39 to 1", abs(200 / len(rows) - 2.39) < 0.1, 200 / len(rows))
    run("picture_effect", remove=True, kind="BARS")
    before = left_over()
    run("picture_effect", kind="TITLE", text="THE END", first_frame=30, seconds=2, size=20)
    with_ = picture_of(50)
    change = np.abs(with_ - plain).max(axis=2)
    where = np.argwhere(change > 0.1)
    check("a title stands in the middle", len(where) > 60 and abs(where[:, 1].mean() - 99.5) < 5 and abs(where[:, 0].mean() - 55.5) < 5, (len(where), where.mean(axis=0) if len(where) else ""))
    check("as high as was asked", abs(np.ptp(where[:, 0]) / 112 - 0.2 * 0.7) < 0.05, np.ptp(where[:, 0]) / 112)
    check("and only at its time", np.abs(picture_of(20) - picture_of(20)).max() < 0.02 and np.abs(picture_of(90) - plain).max() < 0.03, np.abs(picture_of(90) - plain).max())
    seen, image = views.look({"view": "CAMERA", "frame": 50})
    check("the assistant sees it too", picture.may_be_seen() and image, seen)
    group = scene.compositing_node_group
    outer = group.nodes.new('CompositorNodeOutputFile')
    check("but never where a node would write files", not picture.may_be_seen(), "")
    group.nodes.remove(outer)
    text = run("picture_effect", kind="TITLE", text="A very long title " * 12, size=30, place="MIDDLE", first_frame=30)
    check("one that is too large is noticed", "WARNING" in text, text)
    run("picture_effect", remove=True)
    after = left_over()
    after["materials"] = before["materials"]  # The ink stays for the next one.
    check("nothing is left of it", after == before, (before, after))
    run("picture_effect", _fails=True, kind="TITLE")
    run("picture_effect", _fails=True, kind="LOOK")
    run("picture_effect", _fails=True, kind="GLOW", strength=300)
    run("picture_effect", _fails=True, kind="SUBTITLES")


def spoken():
    """Subtitles say what is said, when it is said, in lines that can be read."""
    from ui_aratasi.assistant import mixing, picture
    words, t = [], 0.0
    for word in "Once upon a time there was a small house on a hill, and nobody knew who lived in it. One night the light went on.".split():
        words.append((t, t + 0.3, word))
        t += 0.34 + (0.5 if word.endswith(".") else 0)
    lines = picture.chunks(words, "")
    check("no line is too long", max(len(text) for text, _a, _b in lines) <= 64 and len(lines) >= 2, lines)
    check("nothing is lost", " ".join(text for text, _a, _b in lines) == " ".join(row[2] for row in words), lines)
    check("a sentence begins its own line", any(text.startswith("One night") for text, _a, _b in lines), lines)
    check("each comes with its words", all(abs(a - next(row[0] for row in words if row[2] == text.split()[0] and row[0] >= a - 1e-6)) < 1e-6 for text, a, _b in lines), lines)
    from ui_aratasi.assistant import base, speech
    try:
        speech.voices()
    except base.ToolError:
        print("  (no voices here, so the rest needs Windows)")
        return
    run("speak", text="Hello, who is there?", name="Eva", first_frame=10)
    run("picture_effect", kind="SUBTITLES")
    titles = bpy.data.scenes[picture.TITLES]
    known = {o.data.body for o in titles.objects if o.type == 'FONT'}
    check("as it is written", known == {"Hello, who is there?"}, known)
    run("speak", text="Hello, who is there?", name="Eva", remove=True) if False else run("speak", text="Nobody at all.", name="Adam")
    mixing.settle()
    known = {o.data.body for o in titles.objects if o.type == 'FONT'}
    check("and it follows what is said later", known == {"Hello, who is there?", "Nobody at all."}, known)


def heard():
    """The sound of breaking, and that the tools can be found by what people say."""
    from ui_aratasi.assistant import noises, skills
    made = {stuff: noises.once('SHATTER', 0.5, 1, None, stuff, 0.6).mean(axis=1) for stuff in ("GLASS", "WOOD", "STONE", "METAL")}

    def high(x):
        power = np.abs(np.fft.rfft(x)) ** 2
        return float((np.fft.rfftfreq(len(x), 1 / 48000) * power).sum() / power.sum())
    pitch = {stuff: high(x) for stuff, x in made.items()}
    check("glass breaks brighter than stone and wood", pitch["GLASS"] > 1.5 * max(pitch["STONE"], pitch["WOOD"]), pitch)
    check("the crack comes first", all(np.abs(x[:4800]).max() > 0.9 * np.abs(x).max() for x in made.values()), "")
    for request in ("The ball flies through the window and the glass breaks", "Make the car explode", "A wizard casts a spell", "She vanishes into thin air", "Put a title at the start"):
        check("the guide is found for: " + request, "effects" in [skill.key for skill in skills.choose(request, 'ANIMATE')], [skill.key for skill in skills.choose(request, 'ANIMATE')])


PARTS = {"falls": falls, "struck": struck, "explodes": explodes, "rises": rises, "shines": shines, "vanishes": vanishes, "pictures": pictures, "spoken": spoken, "heard": heard}

if __name__ == "__main__":
    for part in os.environ.get("PARTS", "").split() or PARTS:
        common.new_file()
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj)
        common.section(PARTS[part])
    common.finish()
