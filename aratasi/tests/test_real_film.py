# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Real film together with what is made here. The films are made first, of a yard full of coloured tiles, by a camera whose way is
known, so that everything that is found out from them can be compared with the truth.

    aratasi --background --factory-startup --python-exit-code 1 --python test_real_film.py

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

FRAMES = 48


def run(tool, /, _fails=False, **arguments):
    from ui_aratasi.assistant import tools
    text, _image, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments), False, text)
    if "DEVIATION" in text:
        check("{:s} {!s} does what it says".format(tool, arguments), False, text)
    return text


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def _tiles(name, corner, along, up, rows, columns, rng, low=0.05, high=0.95):
    """A wall or floor of coloured tiles, each a little crooked."""
    points = np.array([[np.array(corner) + np.array(along) * (x / columns) + np.array(up) * (y / rows) for x in range(columns + 1)] for y in range(rows + 1)])
    points[1:-1, 1:-1] += (rng.uniform(-.3, .3, (rows - 1, columns - 1, 1)) * np.array(along) / columns + rng.uniform(-.3, .3, (rows - 1, columns - 1, 1)) * np.array(up) / rows)
    mesh = bpy.data.meshes.new(name)
    w = columns + 1
    mesh.from_pydata(points.reshape(-1, 3).tolist(), [], [(y * w + x, y * w + x + 1, (y + 1) * w + x + 1, (y + 1) * w + x) for y in range(rows) for x in range(columns)])
    layer = mesh.color_attributes.new("Colour", 'BYTE_COLOR', 'CORNER')
    tint = np.repeat(np.concatenate([rng.uniform(low, high, (rows * columns, 1)) * rng.uniform(.8, 1.2, (rows * columns, 3)), np.ones((rows * columns, 1))], axis=1), 4, axis=0)
    layer.data.foreach_set("color", np.clip(tint, 0, 1).astype(np.float32).ravel())
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def film_of(name, way, *, size=(640, 360), lens=30.0, rate=24, frames=FRAMES, yard=True, sound=False):
    """
    Film a yard with a camera that is at ``way(share)``, a place and a point it looks at. Returns the file and the truth: a matrix
    for each picture.
    """
    empty()
    scene, rng = bpy.context.scene, np.random.default_rng(5)
    if yard:
        _tiles("Floor", (-9, -7, 0), (18, 0, 0), (0, 18, 0), 70, 70, rng)
        for x, y, wide, tall in ((-3.4, 2, 1.2, 1.5), (-1.2, 4.5, 1.5, 2.2), (1.4, 3.4, 1, 1.2), (3.6, 5, 1.6, 2.6), (.6, 8, 3, 3)):
            _tiles("Front", (x, y, 0), (wide, 0, 0), (0, 0, tall), 9, 9, rng, .1, .9)
            _tiles("Side", (x + wide, y, 0), (0, wide, 0), (0, 0, tall), 9, 9, rng, .1, .7)
    camera = bpy.data.objects.new("Real", bpy.data.cameras.new("Real"))
    scene.collection.objects.link(camera)
    scene.camera, camera.data.lens = camera, lens
    truth = []
    for frame in range(1, frames + 1):
        eye, target = way((frame - 1) / max(frames - 1, 1))
        camera.location = eye
        camera.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat('-Z', 'Y').to_euler()
        camera.keyframe_insert("location", frame=frame)
        camera.keyframe_insert("rotation_euler", frame=frame)
        bpy.context.view_layer.update()
        truth.append(np.array(camera.matrix_world))
    scene.frame_start, scene.frame_end = 1, frames
    render, shading = scene.render, scene.display.shading
    render.engine, render.resolution_x, render.resolution_y, render.resolution_percentage = 'BLENDER_WORKBENCH', *size, 100
    render.fps, render.fps_base = rate, 1.0
    shading.light, shading.color_type, shading.background_type, shading.background_color = 'FLAT', 'VERTEX', 'VIEWPORT', (.35, .5, .8)
    scene.view_settings.view_transform = 'Standard'
    if sound:
        from ui_aratasi.assistant import mixing
        t = np.arange(int(48000 * frames / rate)) / 48000
        mixing.put("Tone", 0.5 * np.sin(2 * np.pi * 440 * t), 'EFFECT', 1, {"kind": "FILE", "what": "a tone"})
        render.ffmpeg.audio_codec = 'AAC'
    path = os.path.join(common.out_folder(), name + ".mp4")
    render.image_settings.media_type = 'VIDEO'
    render.ffmpeg.format, render.ffmpeg.codec, render.ffmpeg.constant_rate_factor = 'MPEG4', 'H264', 'HIGH'
    render.filepath = path
    bpy.ops.render.render(animation=True)
    empty()
    from ui_aratasi.assistant import attach
    attach.add([path])
    return path, np.array(truth)


def walking(share):
    return (-1.8 + 3.6 * share, -6 + 0.8 * share, 1.7 + 0.15 * math.sin(share * 3)), (-.4 + 0.8 * share, 3, 0.8)


def turning(share):
    return (-1.0, -6, 1.7), (-1.6 + 2.6 * share, 3, 0.7)


def standing(_share):
    return (0.0, -6, 1.7), (0.0, 3, 0.75)


def seen_from(matrix, point, lens=30.0, size=(640, 360)):
    """Where a point is in the picture: shares from the left and from the top."""
    p = (np.asarray(point, float) - matrix[:3, 3]) @ matrix[:3, :3]
    return [float(.5 + p[0] / -p[2] * lens / 36), float(.5 - p[1] / -p[2] * lens / 36 * size[0] / size[1])]


def picture_of(frame, wide=320, high=180):
    """What is seen through the camera at a frame, rows from the top."""
    scene = bpy.context.scene
    scene.frame_set(frame)
    render = scene.render
    kept = render.resolution_x, render.resolution_y
    render.engine, render.resolution_x, render.resolution_y = 'BLENDER_EEVEE', wide, high
    scene.eevee.taa_render_samples = 16
    render.image_settings.media_type = 'IMAGE'
    render.image_settings.file_format, render.filepath = 'PNG', os.path.join(common.out_folder(), "seen_{:d}.png".format(frame))
    bpy.ops.render.render(write_still=True)
    render.resolution_x, render.resolution_y = kept
    image = bpy.data.images.load(render.filepath, check_existing=False)
    try:
        return np.array(image.pixels[:], np.float32).reshape(high, wide, 4)[::-1, :, :3]
    finally:
        bpy.data.images.remove(image)


def where(places, frame, **more):
    import re
    text = run("real_film", kind="WHERE", places=places, frame=frame, **more)
    return np.array([[float(v) for v in found] for found in re.findall(r"is at \[(-?[\d.]+), (-?[\d.]+), (-?[\d.e-]+)\]", text)]), text


def left_over():
    return {kind: sum(one.users > 0 for one in getattr(bpy.data, kind)) for kind in ("objects", "meshes", "materials", "cameras", "movieclips", "actions", "scenes", "node_groups", "sounds")}


def moves():
    """A camera that is carried through the yard: its way, the ground, and things that stay where they are put."""
    from ui_aratasi.assistant import footage, reels, views
    path, truth = film_of("carried", walking)
    scene = bpy.context.scene
    before, set_before = left_over(), (scene.render.resolution_x, scene.frame_end, scene.view_settings.view_transform, scene.camera)
    text = run("real_film", kind="INTO_FILM", file="carried.mp4", camera_height=1.7)
    row = footage.known()
    check("it is seen that the camera went somewhere", row["kind"] == 'MOVES' and "goes" in text, text)
    check("its lens, to an eighth", abs(row["lens"] - 30) < 3.75, row["lens"])  # Two seconds of film do not tell more.
    camera, size = scene.camera, (scene.render.resolution_x, scene.render.resolution_y, scene.frame_end, scene.render.fps)
    check("the picture is as large and long as the film", size == (640, 360, FRAMES, 24) and camera.name == footage.CAMERA, size)
    way = []
    for frame in range(1, FRAMES + 1):
        scene.frame_set(frame)
        way.append(np.array(camera.matrix_world))
    way = np.array(way)
    long_ = np.linalg.norm(truth[-1, :3, 3] - truth[0, :3, 3])
    check("how far it went", abs(np.linalg.norm(way[-1, :3, 3] - way[0, :3, 3]) / long_ - 1) < 0.05, (np.linalg.norm(way[-1, :3, 3] - way[0, :3, 3]), long_))
    check("how high it was", np.abs(way[:, 2, 3] - truth[:, 2, 3]).max() < 0.06, np.abs(way[:, 2, 3] - truth[:, 2, 3]).max())
    # A mark on the ground is found at the same place in every picture: this is what keeps things from sliding.
    slides = []
    for mark in ((-1, 0, 0), (0.3, -0.5, 0), (1.5, 1, 0)):
        spots = np.array([where([seen_from(truth[f - 1], mark)], f)[0][0, :2] for f in (1, FRAMES // 2, FRAMES)])
        slides.append(np.linalg.norm(spots - spots.mean(axis=0), axis=1).max())
    check("marks on the ground stay where they are", max(slides) < 0.06, slides)
    two, text = where([seen_from(truth[0], (-1, 0, 0)), seen_from(truth[0], (1, 0, 0))], 1)
    check("and are as far apart as they were", abs(np.linalg.norm(two[0] - two[1]) - 2) < 0.2 and "apart" in text, text)
    plain = picture_of(24)
    real = reels.pictures(path, [24], 320)[0][..., :3]
    check("the film is behind the scene as it is", np.abs(plain - real).mean() < 0.03, np.abs(plain - real).mean())
    run("set_lighting", preset="DAY", sun_from=60, sun_height=40)
    lit = picture_of(24)
    check("light changes nothing in it", np.abs(lit - plain).mean() < 0.012, np.abs(lit - plain).mean())
    spot = where([[0.5, 0.75]], 24)[0][0]
    run("add_object", shape="CUBE", name="Box", size=[.6, .6, .6], location=[spot[0], spot[1], .3])
    run("set_material", names=["Box"], color="#E01010")
    shown = picture_of(24)
    change = np.abs(shown - lit).max(axis=2) > 0.12
    red = change & (shown[..., 0] > 2.0 * shown[..., 1])
    dark = change & ~red & (shown.sum(axis=2) < 0.8 * lit.sum(axis=2))
    check("a box stands there", red.sum() > 150 and abs(np.argwhere(red)[:, 1].mean() / 320 - 0.5) < 0.05, red.sum())
    check("and throws its shadow on the ground of the film, away from the sun", dark.sum() > 60 and np.argwhere(dark)[:, 1].mean() < np.argwhere(red)[:, 1].mean() - 6, (dark.sum(), np.argwhere(dark).mean(axis=0) if dark.any() else ""))
    text = run("real_film", kind="WHERE", names=["Box"], frame=24)
    across = [float(v) * 320 for v in text.split("seen from ")[1].split(" across")[0].split(" to ")]
    columns = np.flatnonzero(red.sum(axis=0) > 3)
    check("it is where it is said to be", abs(columns[0] - across[0]) < 4 and abs(columns[-1] - across[1]) < 4, (columns[[0, -1]], across))
    picture, image = views.look({"view": "CAMERA", "frame": 24})
    check("the assistant sees both", bool(image), picture)
    check("nothing is wrong with it", not footage.faults(), footage.faults())
    check("the camera is not to be moved", "exactly" in run("set_camera", _fails=True, location=[0, -3, 1]) and "exactly" in run("film", _fails=True, subject="Box"), "")
    text = run("simulate", kind="FALL", names=["Box"])
    check("the film stays as long as the real one", scene.frame_end == FRAMES, text)
    camera.location.x += 1
    for curve in _curves(camera):
        if curve.data_path == "location" and curve.array_index == 0:
            for point in curve.keyframe_points:
                point.co.y += 0.5
    check("it is noticed if somebody moves it all the same", "Film camera" in footage.faults(), footage.faults())
    text = run("get_scene")
    check("the scene is told to be in a film", "in the real film carried.mp4" in text, text)
    run("delete_objects", names=["Box", "Sun"])
    run("real_film", kind="INTO_FILM", remove=True)
    after = left_over()
    before["actions"] = after["actions"]
    after["materials"], before["materials"] = 0, 0
    check("taken out, everything is as before", after == before and set_before == (scene.render.resolution_x, scene.frame_end, scene.view_settings.view_transform, scene.camera) and not footage.known(), (before, after))


def _curves(obj):
    from ui_aratasi import motion
    return motion.fcurves(obj)


def stands():
    """Cameras that only turn or stand still, a photograph, and what helps when something is not found by itself."""
    from ui_aratasi.assistant import footage
    _path, truth = film_of("turning", turning)
    scene = bpy.context.scene
    text = run("real_film", kind="INTO_FILM", file="1", camera_height=1.7)
    row = footage.known()
    check("a camera that only turns", row["kind"] == 'TURNS' and abs(row["lens"] - 30) < 1.5, (row["kind"], row["lens"], text))
    turned = []
    for frame in (1, FRAMES):
        scene.frame_set(frame)
        turned.append(np.array(scene.camera.matrix_world)[:3, :3])
    real = math.degrees(math.acos(np.clip((np.trace(truth[0, :3, :3].T @ truth[-1, :3, :3]) - 1) / 2, -1, 1)))
    got = math.degrees(math.acos(np.clip((np.trace(turned[0].T @ turned[1]) - 1) / 2, -1, 1)))
    check("as far as it did", abs(got - real) < 0.6, (got, real))
    mark = (0.3, -1.5, 0)
    a, b = where([seen_from(truth[0], mark)], 1)[0][0], where([seen_from(truth[-1], mark)], FRAMES)[0][0]
    check("a mark on the ground stays", np.linalg.norm(a - b) < 0.12, (a, b))
    path, truth = film_of("standing", standing, frames=12)
    text = run("real_film", kind="INTO_FILM", file="standing.mp4", camera_height=1.7, lens=30, horizon=seen_from(truth[0], (0, 1e6, 1.7))[1])
    check("a camera that stands", footage.known()["kind"] == 'STILL' and "stands still" in text, text)
    spots = where([seen_from(truth[0], (-1, -1, 0)), seen_from(truth[0], (1, 1, 0))], 5)[0]
    check("the horizon tells where the ground is", np.linalg.norm(spots[1, :2] - spots[0, :2] - (2, 2)) < 0.05, spots)
    check("something 1 m high is somewhere else than on the ground", np.linalg.norm(where([[.5, .8]], 5, height=1)[0][0, :2] - where([[.5, .8]], 5)[0][0, :2]) > 0.5, "")
    run("real_film", kind="INTO_FILM", file="standing.mp4", lens=30, horizon=seen_from(truth[0], (0, 1e6, 1.7))[1],
        known={"a": seen_from(truth[0], (-1, 0, 0)), "b": seen_from(truth[0], (1, 0, 0)), "metres": 2})
    check("a known length gives the scale", abs(footage.known()["height"] - 1.7) < 0.03, footage.known()["height"])
    check("doing it again leaves only one", sum(footage.TAG in o for o in bpy.data.objects) == 2 and len(bpy.data.movieclips) == 1, [o.name for o in bpy.data.objects])
    text = where([[.5, .1]], 5)[1]
    check("in the sky there is no ground", "sky" in text, text)
    # A photograph.
    from ui_aratasi.assistant import attach, reels, views
    photo = os.path.join(common.out_folder(), "yard.png")
    import base64
    with open(photo, "wb") as handle:
        handle.write(base64.b64decode(views.encoded(reels.pictures(path, [1], 640)[0])))
    attach.add([photo])
    text = run("real_film", kind="INTO_FILM", file="yard.png", camera_height=1.7, lens=30, horizon=.45)
    real = reels.pictures(photo, [1], 320)[0][..., :3]
    check("a photograph is behind the scene in every frame", footage.known()["photo"] and max(np.abs(picture_of(f) - real).mean() for f in (1, 40)) < 0.03, text)
    for wrong in ({"file": "nowhere.mp4"}, {"file": "standing.mp4", "start": 50}, {"file": "standing.mp4", "camera_height": -1}, {"file": "standing.mp4", "ground": [[.1, .2], [.3, 2], [.3, .3]]},
                  {"file": "standing.mp4", "camera": "STILL", "known": {"a": [.4, .1], "b": [.5, .1], "metres": 2}}):
        run("real_film", _fails=True, kind="INTO_FILM", **wrong)
    check("what is refused changes nothing", footage.known()["name"] == "yard.png" and not footage.faults(), footage.known()["name"])


def light():
    """Lamps shine on the ground of the film, and shapes stand for what is in it."""
    from ui_aratasi.assistant import footage
    _path, truth = film_of("night", standing, frames=8)
    scene = bpy.context.scene
    run("real_film", kind="INTO_FILM", file="1", camera_height=1.7, lens=30, horizon=seen_from(truth[0], (0, 1e6, 1.7))[1])
    run("set_lighting", preset="OVERCAST")
    plain = picture_of(4)
    run("add_object", shape="SPHERE", name="White", size=[.6] * 3, location=[0, 0, .3])
    white = picture_of(4)
    spot = seen_from(np.array(scene.camera.matrix_world), (0, 0, .5))
    tone = white[int(spot[1] * 180) - 2:int(spot[1] * 180) + 2, int(spot[0] * 320) - 2:int(spot[0] * 320) + 2].mean()
    check("white things are about as bright as white in the film", 0.6 < tone <= 1.0, tone)
    run("delete_objects", names=["White"])
    bright = scene.view_settings.exposure
    run("set_lighting", preset="OVERCAST", brightness=50)
    check("brightness makes them darker, and leaves the film", scene.view_settings.exposure < bright and np.abs(picture_of(4) - plain).mean() < 0.012, (bright, scene.view_settings.exposure))
    run("set_lighting", preset="NIGHT", brightness=100)
    check("night or day, the film stays", np.abs(picture_of(4) - plain).mean() < 0.015, np.abs(picture_of(4) - plain).mean())
    run("set_lighting", preset="OVERCAST")
    run("add_light", kind="POINT", name="Lamp", location=[0, -1, .5], power=600)
    lamp = picture_of(4)
    more = (lamp - plain).mean(axis=2)
    spot = seen_from(np.array(scene.camera.matrix_world), (0, -1, 0))
    check("a lamp shines on the ground of the film", more[int(spot[1] * 180) - 3:int(spot[1] * 180) + 3, int(spot[0] * 320) - 6:int(spot[0] * 320) + 6].mean() > 0.08 and abs(more[:50].mean()) < 0.01, (more.max(), more[:50].mean()))
    run("delete_objects", names=["Lamp"])
    run("add_object", shape="CUBE", name="Hidden", size=[.5, .5, .5], location=[0, 1, .25])
    there = np.abs(picture_of(4) - plain).max(axis=2) > 0.12
    run("add_object", shape="CUBE", name="Wall", size=[1.6, .1, 1.2], location=[0, 0, .6])
    text = run("real_film", kind="STAND_IN", names=["Wall"])
    gone = np.abs(picture_of(4) - plain).max(axis=2) > 0.12
    check("a shape that stands for a wall hides what is behind it, and is not seen", there.sum() > 60 and gone.sum() < 0.1 * there.sum(), (there.sum(), gone.sum(), text))
    run("real_film", kind="STAND_IN", names=["Wall"], remove=True)
    check("and can be seen again", (np.abs(picture_of(4) - plain).max(axis=2) > 0.12).sum() > there.sum(), "")
    run("real_film", _fails=True, kind="STAND_IN")
    row = footage.known()
    check("what it measured the light with is gone", len(bpy.data.scenes) == 1 and row["whole"] > 0, len(bpy.data.scenes))


def cloth():
    """Somebody before a green cloth comes into the scene, and a film runs on a screen."""
    from ui_aratasi.assistant import mixing
    empty()
    # Somebody: a red figure of 1.6 m before green, that goes up and down with its arm.
    scene = bpy.context.scene

    def quad(name, x0, x1, z0, z1, y, color):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata([(x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)], [], [(0, 1, 2, 3)])
        layer = mesh.color_attributes.new("Colour", 'BYTE_COLOR', 'CORNER')
        layer.data.foreach_set("color", np.tile([*color, 1.0], 4).astype(np.float32))
        obj = bpy.data.objects.new(name, mesh)
        scene.collection.objects.link(obj)
        return obj

    made = film_of
    real_empty = globals()["empty"]

    def stage(_share):
        return (0, -6, 1.0), (0, 0, 1.0)

    def keep():  # What was built above is what is filmed.
        globals()["empty"] = real_empty
    globals()["empty"] = keep
    quad("Cloth", -9, 9, -9, 9, 1, (.02, .45, .05))
    quad("Body", -.2, .2, 0.1, 1.7, 0, (.7, .08, .05))
    quad("Arm", .2, .7, 1.2, 1.35, 0, (.7, .08, .05))
    made("green", stage, size=(360, 480), rate=30, frames=30, yard=False, sound=True)
    film_of_yard = os.path.join(common.out_folder(), "yard.mp4")
    kept = os.path.join(common.out_folder(), "green.mp4")
    made("yard", walking, frames=24)
    from ui_aratasi.assistant import attach
    attach.add([kept])
    run("add_object", shape="CUBE", name="Back", size=[8, .1, 5], location=[0, 2, 2.5])
    run("set_material", names=["Back"], color="#3050A0")
    run("set_lighting", preset="SOFT")
    run("set_camera", location=[0, -5, 1.2], look_at=[0, 0, 1.0], lens=35)
    bare, before = picture_of(10), left_over()
    text = run("real_film", kind="CUT_OUT", file="green.mp4", name="Ann", height=1.6, location=[-1, 0, 0])
    ann = bpy.data.objects["Ann"]
    shown = picture_of(10)
    change = np.abs(shown - bare).max(axis=2) > 0.15
    red = change & (shown[..., 0] > 1.8 * shown[..., 1])
    green = (shown[..., 1] > 1.25 * np.maximum(shown[..., 0], shown[..., 2])).sum()
    check("the figure is cut out", red.sum() > 200 and green < 5, (red.sum(), green, text))
    rows, eye = np.flatnonzero(red.sum(axis=1) > 2), np.array(bpy.context.scene.camera.matrix_world)
    top, foot = seen_from(eye, (-1, 0, 1.6), 35, (320, 180))[1] * 180, seen_from(eye, (-1, 0, 0), 35, (320, 180))[1] * 180
    check("as tall as was asked, with its feet on the ground", abs(rows[0] - top) < 3 and abs(rows[-1] - foot) < 3, (rows[0], rows[-1], top, foot))
    towards = (ann.matrix_world.to_3x3() @ Vector((0, -1, 0))).normalized()
    check("it turns to the camera", towards.dot((bpy.context.scene.camera.matrix_world.translation - ann.location).to_2d().to_3d().normalized()) > 0.995, towards)
    heard = mixing.named("Sound of Ann")
    check("what was heard comes along, 1 s long", heard is not None and abs(heard[1]["seconds"] - 1) < 0.1, heard and heard[1])
    run("real_film", kind="CUT_OUT", remove=True, name="Ann")
    after = left_over()
    check("taken away nothing is left of it", after == before and mixing.named("Sound of Ann") is None, (before, after))
    run("add_object", shape="CUBE", name="Television", size=[1.6, .08, .9], location=[1.1, .5, 1.2])
    before = left_over()
    text = run("real_film", kind="ON_SCREEN", file="yard.mp4", names=["Television"])
    check("a film runs on the television, on the side to the camera", "-Y" in text and bpy.data.objects["Film on Television"].parent.name == "Television", text)
    one, two = picture_of(2), picture_of(22)
    a, b = seen_from(eye, (.4, .46, 1.6), 35, (320, 180)), seen_from(eye, (1.8, .46, .8), 35, (320, 180))
    inside = np.s_[int(a[1] * 180):int(b[1] * 180), int(a[0] * 320):int(b[0] * 320)]
    check("and it moves", np.abs(one - two)[inside].mean() > 0.04 and np.abs(one - two)[:40].mean() < 0.01, (np.abs(one - two)[inside].mean(), np.abs(one - two)[:40].mean()))
    run("real_film", kind="ON_SCREEN", remove=True, names=["Television"])
    after = left_over()
    check("nor of this one", after == before, (before, after))
    check("without a plain cloth it says so", "INTO_FILM" in run("real_film", _fails=True, kind="CUT_OUT", file=os.path.basename(film_of_yard)), "")
    run("real_film", _fails=True, kind="ON_SCREEN", file="yard.mp4")
    run("real_film", _fails=True, kind="WHERE", places=[[.5, .5]])


def shown():
    """Films that are attached can be looked at, and the guide is found."""
    from ui_aratasi import desk
    from ui_aratasi.assistant import attach, reels, skills, views
    path, _truth = film_of("carried", walking, frames=24)
    fact = reels.facts(path)
    check("how long and large a film is", (fact.size, round(fact.rate), fact.count) == ((640, 360), 24, 24), fact.told())
    words, image = views.look({"view": "REFERENCE"})
    check("six moments of it are shown", image and "6 moments" in words and "1 s" in words, words)
    words, image = views.look({"view": "REFERENCE", "reference": "1", "frame": 12})
    check("or one", image and "one picture" in words and "12 (0.46 s)" in words, words)
    note = attach.note(desk.now())
    check("a model is told what to do with it", "carried.mp4" in note and "real_film" in note, note)
    given = attach.pictures(desk.now())
    check("and is given pictures of it", len(given) == 1 and given[0][1], len(given))
    first, last = reels.pictures(path, [1, 24], 160)
    check("each moment is another picture", np.abs(first - last).mean() > 0.03, np.abs(first - last).mean())
    for request in ("Put a robot into my video", "Cut me out of the green screen", "Let this film run on the television"):
        found = [skill.key for skill in skills.choose(request, 'ANIMATE')]
        check("the guide is found for: " + request, "real_film" in found, found)


PARTS = {"moves": moves, "stands": stands, "light": light, "cloth": cloth, "shown": shown}

if __name__ == "__main__":
    from ui_aratasi import desk
    for part in os.environ.get("PARTS", "").split() or PARTS:
        desk.now().references.clear()  # Each part has its own films.
        desk.now().given.clear()
        common.section(PARTS[part])
    common.finish()
