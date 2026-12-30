# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Cameras that move, cuts, and light that sets a mood or lives: measured in the picture and frame by frame.

    aratasi --background --factory-startup --python-exit-code 1 --python test_filming.py

The environment variable PARTS names the parts to run, so that they can run side by side; without it all of them run.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402
from bpy_extras.object_utils import world_to_camera_view  # noqa: E402
from common import check  # noqa: E402
from mathutils import Vector  # noqa: E402


def run(tool, /, _fails=False, **arguments):
    from ui_aratasi.assistant import tools
    text, _image, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments), False, text)
    if "DEVIATION" in text:
        check("{:s} {!s} does what was asked".format(tool, arguments), False, text)
    return text


def fresh():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    scene = bpy.context.scene
    for marker in list(scene.timeline_markers):
        scene.timeline_markers.remove(marker)
    for key in [k for k in scene.keys() if k.startswith("aratasi_")]:
        del scene[key]
    scene.frame_start, scene.frame_end = 1, 250
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1920, 1080, 100
    scene.render.fps, scene.render.fps_base = 24, 1.0
    scene.frame_set(1)
    return scene


def seen(place, frame):
    """Where something is in the picture at a frame: across, up, and how far off."""
    scene = bpy.context.scene
    scene.frame_set(frame)
    return world_to_camera_view(scene, scene.camera, Vector(place))


def eye(frame):
    scene = bpy.context.scene
    scene.frame_set(frame)
    return scene.camera.matrix_world.translation.copy()


def high(name, frame):
    """How much of the picture's height something fills."""
    scene, obj = bpy.context.scene, bpy.data.objects[name]
    scene.frame_set(frame)
    ups = [world_to_camera_view(scene, scene.camera, obj.matrix_world @ Vector(corner)).y for corner in obj.bound_box]
    return max(ups) - min(ups)


def moves():
    scene = fresh()
    run("add_object", shape="CUBE", name="Box", size=[1, 1, 1], location=[0, 0, 0.5])
    middle = (0, 0, 0.5)

    run("film", move="STAY", subject="Box", seconds=2)
    check("a camera that stays does not move", (eye(1) - eye(48)).length < 1e-6)
    spot = seen(middle, 1)
    check("what it films is in the middle and all in the picture", abs(spot.x - 0.5) < 0.01 and abs(spot.y - 0.5) < 0.01 and 0.3 < high("Box", 1) < 0.95, (spot, high("Box", 1)))

    run("film", move="ORBIT", subject="Box", degrees=180, up=20, first_frame=1, seconds=4, pace="STEADY")
    a, b, c = (eye(f) for f in (1, 48, 96))
    far = [(p - Vector(middle)).length for p in (a, b, c)]
    turned = math.degrees(a.xy.angle(c.xy))
    check("an orbit keeps its distance", max(far) - min(far) < 0.01 * max(far), far)
    check("it goes as far round as it was told", abs(turned - 180) < 1, turned)
    check("and stands as high as it was told", abs(math.degrees(math.asin((a.z - 0.5) / far[0])) - 20) < 0.5, a)
    check("it looks at the thing all the way", all(abs(seen(middle, f).x - 0.5) < 0.01 for f in range(1, 97, 5)))
    steps = [(eye(f + 1) - eye(f)).length for f in range(2, 94, 7)]
    check("a steady pace is the same all along", max(steps) < 1.03 * min(steps), (min(steps), max(steps)))

    run("film", move="PUSH_IN", subject="Box", first_frame=1, seconds=3, framing="WIDE", framing_to="WHOLE")
    check("pushing in makes it larger, without a turn back", all(x < y + 1e-6 for x, y in zip([high("Box", f) for f in range(1, 70, 6)], [high("Box", f) for f in range(7, 76, 6)])))
    check("much larger", high("Box", 72) > 1.6 * high("Box", 1), (high("Box", 1), high("Box", 72)))

    run("film", move="VERTIGO", subject="Box", first_frame=1, seconds=3, lens=80, lens_to=25)
    sizes = [high("Box", f) for f in (1, 24, 48, 72)]
    check("against the zoom the thing keeps about its size", max(sizes) < 1.45 * min(sizes), sizes)
    check("while the lens and the place change", abs(scene.camera.data.lens - 25) < 0.2 and eye(72).length < 0.5 * eye(1).length, (scene.camera.data.lens, eye(1), eye(72)))

    run("film", move="ZOOM", subject="Box", first_frame=1, seconds=3, lens=30, lens_to=90)
    check("a zoom does not move the camera", (eye(1) - eye(72)).length < 1e-6)
    check("the lens is as asked", abs(scene.camera.data.lens - 90) < 0.1, scene.camera.data.lens)

    run("film", move="CRANE", subject="Box", first_frame=1, seconds=3, rise=2.5)
    check("a crane rises as far as it was told", abs(eye(72).z - eye(1).z - 2.5) < 0.01, (eye(1), eye(72)))

    way = [[-6, -6, 2], [0, -8, 3], [6, -6, 2]]
    run("film", move="FLY", path=way, subject="Box", first_frame=1, seconds=4)
    ends = [(eye(1) - Vector(way[0])).length, (eye(96) - Vector(way[2])).length, min((eye(f) - Vector(way[1])).length for f in range(30, 66))]
    check("it flies through its points", max(ends[:2]) < 0.01 and ends[2] < 0.15, ends)

    run("film", move="STAY", subject="Box", first_frame=1, seconds=3, shake=60, seed=4)
    places = np.array([eye(f)[:] for f in range(1, 73)])
    check("a hand trembles, a little", 0.0005 < np.ptp(places, axis=0).max() < 0.15, np.ptp(places, axis=0))
    check("and keeps the thing in the picture", all(abs(seen(middle, f).x - 0.5) < 0.06 for f in range(1, 73, 3)))
    run("film", move="STAY", subject="Box", first_frame=1, seconds=1, place="LEFT")
    check("a third to the left is left of the middle", 0.25 < seen(middle, 1).x < 0.42, seen(middle, 1))
    run("film", move="STAY", subject="Box", first_frame=1, seconds=1, location=[5, -5, 3])
    check("a place that is given is kept", (eye(1) - Vector((5, -5, 3))).length < 1e-4, eye(1))


def travels():
    fresh()
    run("add_object", shape="CUBE", name="Cart", size=[1, 2, 1], location=[0, 0, 0.5])
    run("travel", name="Cart", path=[[0, 0, 0], [0, 12, 0], [10, 20, 0]], seconds=6)
    scene, cart = bpy.context.scene, bpy.data.objects["Cart"]

    def where(frame):
        scene.frame_set(frame)
        return cart.matrix_world.translation.copy()
    run("film", move="FOLLOW", subject="Cart", first_frame=1, seconds=6)
    behind = []
    for f in range(40, 110, 10):
        way = where(f + 3) - where(f - 3)
        behind.append((eye(f) - where(f)).xy.normalized().dot(way.xy.normalized()))
    check("it follows from behind, also through a bend", max(behind) < -0.75, behind)
    check("what it follows stays in the picture", all(0.2 < seen(where(f), f).x < 0.8 for f in range(1, 145, 8)))
    run("film", move="PAN", subject="Cart", first_frame=1, seconds=6)
    check("a pan stands still and turns", (eye(1) - eye(144)).length < 1e-6 and all(0.3 < seen(where(f), f).x < 0.7 for f in range(1, 145, 8)))
    run("film", move="ALONGSIDE", subject="Cart", first_frame=1, seconds=2)
    aside = (eye(24) - where(24)).xy.normalized()
    check("alongside is beside it", abs(aside.dot((where(40) - where(8)).xy.normalized())) < 0.35, aside)
    text = run("film", move="ALONGSIDE", subject="Cart", first_frame=200, seconds=1)
    check("says that it does not move in these frames", "hardly moves" in text, text)


def cuts():
    from ui_aratasi.assistant import filming
    scene = fresh()
    run("add_object", shape="CUBE", name="Box", size=[1, 1, 1], location=[0, 0, 0.5])
    run("add_object", shape="SPHERE", name="Ball", size=[1, 1, 1], location=[4, 0, 0.5])
    run("film", subject="Box", seconds=1)
    run("film", subject="Ball", seconds=2)
    run("film", subject="Box", seconds=1, framing="WIDE")
    rows = [(a, b, c.name) for a, b, c in filming.shots()]
    check("shots follow one another", rows == [(1, 24, "Shot 1"), (25, 72, "Shot 2"), (73, 96, "Shot 3")], rows)
    names = []
    for frame in (1, 24, 25, 72, 73, 96):
        scene.frame_set(frame)
        names.append(scene.camera.name)
    check("the film cuts from one camera to the next", names == ["Shot 1", "Shot 1", "Shot 2", "Shot 2", "Shot 3", "Shot 3"], names)
    check("the film is as long as its shots", scene.frame_end >= 96, scene.frame_end)
    text = run("set_camera", location=[3, -3, 2], _fails=True)
    check("a single camera would be of no use, and it says why", "3 shots" in text and "film" in text, text)
    run("film", subject="Ball", first_frame=25, seconds=2, framing="WIDE")
    rows = [(a, b, c.name) for a, b, c in filming.shots()]
    check("a shot can be made anew, without a second one", len(rows) == 3 and rows[1][:2] == (25, 72), rows)
    check("no camera is left over", sum(o.type == 'CAMERA' for o in scene.objects) == 3, [o.name for o in scene.objects])
    # A picture from the side is not one of the film, though there are cuts.
    marks = [(m.frame, m.camera.name) for m in scene.timeline_markers]
    run("look", view="TOP", frame=30)
    check("looking from the side leaves the cuts as they are", [(m.frame, m.camera.name) for m in scene.timeline_markers] == marks and len(marks) == 3, marks)
    run("film", remove=True, first_frame=30)
    check("one shot can be taken away", [c.name for _a, _b, c in filming.shots()] == ["Shot 1", "Shot 3"], filming.shots())
    run("film", remove=True)
    check("and all of them", not filming.shots() and not scene.timeline_markers and not any(o.type == 'CAMERA' for o in scene.objects))
    run("set_camera", location=[3, -3, 2])
    check("then a single camera works again", scene.camera is not None)
    text = run("film", subject="Nobody", _fails=True)
    check("a wrong name is explained", "Ball" in text, text)
    text = run("film", _fails=True)
    check("without a subject it asks for one", "subject" in text, text)


def the_same_again():
    """A shot that is told again with another length is that shot, and the film ends with it."""
    from ui_aratasi.assistant import filming, timeline
    fresh()
    scene = bpy.context.scene
    run("add_person", kind="WOMAN", name="Eva", height=1.7, location=[0, 0, 0])
    run("act", name="Eva", motion="WALK", to=[0, -2, 0], seconds=2.5)
    over = timeline.over()
    check("when all is over is known", 50 < over < 70, over)
    run("film", subject="Eva", framing="WHOLE", seconds=3)
    text = run("film", subject="Eva", framing="FACE", seconds=6)
    check("a shot in which nothing happens is told", "nothing happens in Shot 2" in text and "first_frame 73" in text, text)
    text = run("film", subject="Eva", framing="FACE", seconds=2)
    check("the same again takes its place", [row[:2] for row in filming.shots()] == [(1, 72), (73, 120)] and "takes its place" in text and scene.frame_end == 120, ([row[:2] for row in filming.shots()], scene.frame_end, text))
    text = run("film", remove=True, first_frame=73)
    check("and taken away the film is shorter", scene.frame_end == 72 and "now ends at frame 72" in text, (scene.frame_end, text))
    run("film", subject="Eva", framing="WHOLE", seconds=1, angle=90)
    check("from another side it is another shot", len(filming.shots()) == 2, filming.shots())
    name = filming.shots()[0][2].name
    run("film", name=name, subject="Eva", framing="HALF", seconds=3)
    check("a shot that is told anew by its name stays where it is", [row[0] for row in filming.shots()] == [1, 73] and filming.shots()[0][2].name == name, [(row[0], row[2].name) for row in filming.shots()])


def people():
    from ui_aratasi.assistant import filming
    scene = fresh()
    run("add_person", kind="WOMAN", name="Eva", height=1.7, location=[0, 0, 0])
    run("furnish", kind="ROOM", name="Room", size=[6, 5, 2.7])
    run("act", name="Eva", motion="WAVE")
    eyes = [bpy.data.objects["Eva {:s} eye".format(side)] for side in ("left", "right")]

    def eye_at(which, frame):
        scene.frame_set(frame)
        boxed = eyes[which].evaluated_get(bpy.context.evaluated_depsgraph_get())
        return boxed.matrix_world @ (sum((Vector(c) for c in boxed.bound_box), Vector()) / 8)
    text = run("film", move="PUSH_IN", subject="Eva", framing="SHOULDERS", framing_to="EYES", blur=60, first_frame=1, seconds=3, angle=35)
    spots = [seen(eye_at(i, 72), 72) for i in (0, 1)]
    check("pushing in ends at the eyes", all(0.1 < p.x < 0.9 and 0.25 < p.y < 0.75 for p in spots), (spots, text))
    near = min((eye(72) - eye_at(i, 72)).length for i in (0, 1))
    focus = scene.camera.data.dof.focus_distance
    check("the nearer eye is sharp", abs(focus - near) < 0.02, (focus, near))
    f, u, stops = scene.camera.data.lens, focus * 1000, scene.camera.data.dof.aperture_fstop
    check("the sharp zone is a few centimetres deep, not a hair's breadth", 15 < 2 * stops * 0.03 * u * u / (f * f) < 120, 2 * stops * 0.03 * u * u / (f * f))
    check("nothing near is cut off, and the range is one a graphics card can show", scene.camera.data.clip_start < 0.4 * near and scene.camera.data.clip_end / scene.camera.data.clip_start <= 1.01e6,
          (scene.camera.data.clip_start, scene.camera.data.clip_end))
    text = run("film", move="STAY", subject="Eva", framing="WHOLE", angle=180, first_frame=1, seconds=1)
    check("says that the face is not seen from behind", "from behind" in text, text)
    text = run("film", move="STAY", subject="Eva", framing="WIDE", angle=90, first_frame=1, seconds=1)
    place = eye(1)
    check("walls keep the camera in the room", abs(place.x) < 3 and "in the way" in text, (place, text))
    scene.render.engine, scene.render.resolution_percentage = 'BLENDER_WORKBENCH', 10
    run("add_person", kind="MAN", name="Tom", height=1.8, location=[0, -1.2, 0])
    text = run("film", move="STAY", subject="Eva", framing="WHOLE", angle=0, up=3, first_frame=1, seconds=1, location=[0, -3.4, 1.5])
    check("somebody who stands before it is noticed", "Tom hides it" in text, text)
    check("people are shown again afterwards", all(o.visible_get() for o in scene.objects if o.type == 'MESH'), [o.name for o in scene.objects if not o.visible_get()])
    check("each shot is known", len(filming.shots()) == 1, filming.shots())


def _powers(name, frames):
    scene, found = bpy.context.scene, []
    for frame in frames:
        scene.frame_set(frame)
        found.append(bpy.data.objects[name].data.energy)
    return np.array(found)


def lights():
    from ui_aratasi import lighting
    from ui_aratasi.assistant import lamps
    scene = fresh()
    run("add_object", shape="SPHERE", name="Head", size=[1, 1, 1], location=[0, 0, 0.5])
    run("add_object", shape="CUBE", name="Box", size=[1, 1, 1], location=[3, 0, 0.5])
    run("set_camera", location=[0, -5, 1], look_at=[0, 0, 0.5])
    run("set_material", names=["Head", "Box"], color="#999999")
    scene.render.engine, scene.eevee.taa_render_samples = 'BLENDER_EEVEE', 8
    scene.render.resolution_x, scene.render.resolution_y = 96, 96
    scene.view_settings.view_transform = 'Standard'
    path = os.path.join(common.out_folder(), "mood.png")

    def picture():
        from ui_aratasi.assistant import views
        scene.render.image_settings.media_type, scene.render.image_settings.file_format = 'IMAGE', 'PNG'
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        return views.pixels(path)[..., :3]  # From the bottom up or down: only sides and means are used where that matters.
    shown = {}
    for preset in lamps.SETUPS:
        run("set_lighting", preset=preset, subject="Head")
        mine = [o for o in scene.objects if o.type == 'LIGHT']
        check("{:s} has lamps, and only its own".format(preset), 1 <= len(mine) <= 3, [o.name for o in mine])
        shown[preset] = picture()
    ball = {key: value[36:60, 36:60].mean() for key, value in shown.items()}
    around = {key: value[:, :6].mean() for key, value in shown.items()}
    check("every mood shows something", all(value.max() > 0.12 for value in shown.values()), {k: float(v.max()) for k, v in shown.items()})
    check("a silhouette is dark before a bright background", ball['SILHOUETTE'] < 0.35 * around['SILHOUETTE'], (ball, around))
    run("set_lighting", preset='SILHOUETTE', subject="Head")
    run("set_lighting", preset='BRIGHT', subject="Head", backdrop="NONE")
    check("its background is ordinary again afterwards", not any(n.name.startswith(lighting.BACKDROP) for n in scene.world.node_tree.nodes))
    neon = shown['NEON'][36:60]
    check("neon has a red side and a blue side", abs((neon[:, 53:58, 0] - neon[:, 53:58, 2]).mean() - (neon[:, 38:43, 0] - neon[:, 38:43, 2]).mean()) > 0.15)
    candle, moon = shown['CANDLELIGHT'][36:60, 36:60].mean(axis=(0, 1)), shown['MOONLIGHT'][36:60, 36:60].mean(axis=(0, 1))
    check("a candle is warm and the moon is cold", candle[0] > 1.25 * candle[2] and moon[2] > 1.1 * moon[0], (candle, moon))
    bright, drama = shown['BRIGHT'][36:60], shown['DRAMATIC'][36:60]
    sides = [abs(float(p[:, 53:58].mean() - p[:, 38:43].mean())) / float(p[:, 38:58].mean()) for p in (bright, drama)]
    check("dramatic light has one dark side, bright light has none", sides[1] > 0.6 > 0.3 > sides[0], sides)

    # A lamp for one thing alone.
    before = len(scene.objects)
    run("add_light", kind="SUN", location=[0, -5, 5], only=["Nobody"], _fails=True)
    check("a wrong name leaves no lamp behind", len(scene.objects) == before)
    run("set_lighting", preset="MOONLIGHT", subject="Head", brightness=1)
    run("add_light", kind="SUN", name="Only", location=[0, -5, 5], power=4, only=["Head"])
    run("set_camera", location=[1.5, -9, 1], look_at=[1.5, 0, 0.5], lens=40)
    alone = picture()
    halves = [float(alone[:, :48].max()), float(alone[:, 48:].max())]
    check("a lamp can light one thing alone", halves[0] > 3 * halves[1], halves)


def lives():
    from ui_aratasi import lighting
    from ui_aratasi.assistant import lamps
    scene = fresh()
    run("add_object", shape="CUBE", name="Box", size=[1, 1, 1], location=[0, 0, 0.5])
    run("add_light", kind="POINT", name="Lamp", location=[2, -2, 2], power=100)
    frames = range(1, 97)
    more = {'LIGHTNING': {"times": 3}, 'BLINK': {"every": 1}, 'FADE': {"power": 5, "colors": ["#FF0000"]}, 'COLORS': {"colors": ["#FF0000", "#0000FF"]}}
    got = {}
    for kind in lamps.LIVES:
        if kind in {'FOLLOW', 'SWEEP', 'DAY_PASSES'}:
            continue
        run("move_light", kind=kind, name="Lamp", first_frame=1, seconds=4, **more.get(kind, {}))
        got[kind] = _powers("Lamp", frames)
        check("{:s} never gives less than no light".format(kind), got[kind].min() >= 0, got[kind].min())
    check("a fire flickers more than a candle", got['FIRE'].std() > 1.5 * got['CANDLE'].std() > 1, (got['FIRE'].std(), got['CANDLE'].std()))
    check("they are about as bright as before", 75 < got['FIRE'].mean() < 125 and 75 < got['CANDLE'].mean() < 125, (got['FIRE'].mean(), got['CANDLE'].mean()))
    dark = (got['LIGHTNING'] < 1).mean()
    check("lightning is dark most of the time, and as bright as the lamp when it strikes", dark > 0.6 and got['LIGHTNING'].max() > 99, (dark, got['LIGHTNING'].max()))
    check("blinking goes on and off once a second", (np.abs(np.diff(got['BLINK'])) > 50).sum() == 7, np.flatnonzero(np.abs(np.diff(got['BLINK'])) > 50))
    check("a fade goes to what was asked", abs(got['FADE'][0] - 100) < 1 and abs(got['FADE'][-1] - 5) < 1, got['FADE'][[0, -1]])
    text = run("move_light", kind="BLINK", name="Lamp", every=0.2)
    check("warns of flashes that can harm", "epilepsy" in text, text)
    run("move_light", kind="PULSE", name="Lamp", strength=0)
    check("and it shines evenly again, as bright as before", np.ptp(_powers("Lamp", frames)) == 0 and abs(_powers("Lamp", [1])[0] - 100) < 1e-3)
    run("add_light", kind="POINT", name="Hearth", location=[2, 0, 1], power=50)
    run("move_light", kind="FIRE", name="Hearth", seconds=1)
    run("set_lighting", preset="SOFT")
    run("set_lighting", preset="SUNSET")
    check("a lamp that flickers stays when the light is set anew", "Hearth" in scene.objects, [o.name for o in scene.objects])
    run("set_lighting", preset="WINDOW", brightness=60)
    check("and the brightness of the preset does not touch it", "Hearth" in scene.objects and not lighting.ours(scene.objects["Hearth"]) and lighting.preset_in_use(scene))
    bpy.data.objects.remove(scene.objects["Hearth"])
    text = run("move_light", kind="FIRE", name="Lam", _fails=True)
    check("a wrong name is explained", "Lamp" in text and "Error" not in text, text)

    run("animate", name="Box", poses=[{"frame": 1, "location": [0, 0, 0.5]}, {"frame": 96, "location": [6, 0, 0.5]}])
    run("add_light", kind="SPOT", name="Spot", location=[3, -4, 5], look_at=[0, 0, 0], power=500, angle=20)
    check("a spot opens as far as it was told", abs(math.degrees(bpy.data.objects["Spot"].data.spot_size) - 20) < 0.01)
    text = run("move_light", kind="FOLLOW", name="Lamp", thing="Box", _fails=True)
    check("a bulb cannot be aimed", "SPOT" in text, text)
    run("move_light", kind="FOLLOW", name="Spot", thing="Box", first_frame=1, seconds=4)
    off = []
    for frame in range(1, 97, 8):
        scene.frame_set(frame)
        spot, box = bpy.data.objects["Spot"].matrix_world, bpy.data.objects["Box"].matrix_world.translation
        off.append(math.degrees((spot.to_3x3() @ Vector((0, 0, -1))).angle(box - spot.translation)))
    check("a spotlight stays on what it follows", max(off) < 4, off)


def day():
    scene = fresh()
    run("add_object", shape="CUBE", name="Box", size=[1, 1, 1], location=[0, 0, 0.5])
    run("move_light", kind="DAY_PASSES", first_frame=1, seconds=8, from_hour=5, to_hour=23)
    sun = bpy.data.objects["Sun"]

    def at(hour):
        scene.frame_set(1 + round((hour - 5) / 18 * 192))
        way = sun.matrix_world.to_3x3() @ Vector((0, 0, 1))
        return math.degrees(math.asin(max(-1, min(1, way.z)))), way, sun.data.energy
    heights = {hour: at(hour)[0] for hour in (7, 9, 12, 15, 17)}
    check("the sun is highest at noon", max(heights, key=heights.get) == 12 and heights[12] > 35, heights)
    check("it rises on one side and sets on the other", at(8)[1].x > 0.4 and at(16)[1].x < -0.4, (at(8)[1], at(16)[1]))
    check("at night the sun gives no light", at(23)[2] < 0.02 * at(12)[2], (at(23)[2], at(12)[2]))
    colors = []
    for hour in (12, 17.7):
        at(hour)
        colors.append(tuple(sun.data.color))
    check("the evening sun is warmer than that of noon", colors[1][2] / colors[1][0] < 0.8 * colors[0][2] / colors[0][0], colors)
    jumps = []
    for frame in range(1, 193):
        scene.frame_set(frame)
        jumps.append(sun.data.energy)
    check("light does not jump", np.abs(np.diff(jumps)).max() < 0.15 * max(jumps), np.abs(np.diff(jumps)).max())
    run("set_lighting", preset="DAY")
    left = [o for o in scene.objects if o.type == 'LIGHT']
    scene.frame_set(96)
    first = bpy.data.objects[left[0].name].data.energy
    scene.frame_set(190)
    check("another light takes its place, and stands still", len(left) == 1 and bpy.data.objects[left[0].name].data.energy == first, [o.name for o in left])


def heads():
    """People of any height are found by the camera, clothes are none, and a head that is cut off is said."""
    from ui_aratasi.assistant import filming, skeleton, tools
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    for i, height in enumerate((1.5, 1.75, 2.0)):
        tools.run("add_person", {"kind": "WOMAN", "name": "P{:d}".format(i), "height": height, "location": [i * 3, 0, 0]})
        obj = bpy.data.objects["P{:d}".format(i)]
        eye, face = obj["aratasi_landmarks"]["eye"][2], filming.face_of(obj)[0]
        check("the face of somebody {:g} m tall is where it is".format(height), abs(face.z - eye) < 0.03 and abs(face.x - i * 3) < 1e-4, (face[:], eye))
    for i in (1, 2):
        bpy.data.objects.remove(bpy.data.objects["P{:d}".format(i)])
    who = bpy.data.objects["P0"]
    tools.run("add_hair", {"name": "P0", "kind": "SCALP", "style": "BOB", "count": 30000})
    jumper = who.copy()
    jumper.data = who.data.copy()
    jumper.name = "Jumper"
    bpy.context.scene.collection.objects.link(jumper)
    import bmesh
    shape = bmesh.new()
    shape.from_mesh(jumper.data)
    bmesh.ops.delete(shape, geom=[v for v in shape.verts if not 0.7 < v.co.z < 1.2], context='VERTS')
    shape.to_mesh(jumper.data)
    shape.free()
    check("a jumper cut out of a skin is nobody", [o.name for o in skeleton.people()] == ["P0"], [o.name for o in skeleton.people()])
    face = filming.face_of(who)[0]
    text, _image, failed = tools.run("set_camera", {"location": [0, -1.4, face.z], "look_at": [0, 0, face.z - 0.06], "lens": 100})
    better = filming.cut_head(who)
    check("a head cut off by the edge of the picture is said", not failed and "CUTS OFF" in text and "Jumper" not in text and better is not None, text[:500])
    text, _image, failed = tools.run("set_camera", {"location": [0, -1.4, face.z], "look_at": list(better[0]), "lens": better[1]})
    check("and as it says, all of it is in the picture", not failed and "CUTS" not in text and filming.cut_head(who) is None, text[:500])
    text, _image, failed = tools.run("set_camera", {"location": [0, -1.4, face.z], "look_at": list(face), "lens": 260})
    check("the eyes alone are a picture that is meant like that", "CUTS" not in text, text[:500])
    text, _image, failed = tools.run("set_camera", {"location": [0, -5, 1.2], "look_at": [0, 0, 0.8], "lens": 35})
    check("nothing is said when all of somebody is in it", "CUTS" not in text, text[:500])


for part in (moves, travels, cuts, the_same_again, people, heads, lights, lives, day):
    if part.__name__ in os.environ.get("PARTS", part.__name__).split():
        common.section(part)
common.finish()
