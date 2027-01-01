# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""A film made in the background: whole, cut short and continued, and with the same colours as one made in the window."""

import os
import shutil
import sys
import time

import bpy
import numpy as np

sys.path.append(os.path.dirname(__file__))
import common  # noqa: E402
from common import check, section  # noqa: E402

from ui_aratasi.assistant import tools  # noqa: E402
from ui_aratasi.studio import film_job  # noqa: E402

SIDE = 64
FRAMES = 12


def scene_to_film():
    bpy.ops.wm.read_factory_settings()
    scene = bpy.context.scene
    cube = bpy.data.objects["Cube"]
    material = bpy.data.materials.new("orange")
    material.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (0.8, 0.2, 0.03, 1.0)
    cube.data.materials.clear()
    cube.data.materials.append(material)
    scene.frame_start, scene.frame_end = 1, FRAMES
    for frame, turn in ((1, 0.0), (FRAMES, 1.5)):
        cube.rotation_euler.z = turn
        cube.keyframe_insert('rotation_euler', frame=frame)
    scene.render.engine = 'CYCLES'  # Works without a graphics card.
    scene.cycles.samples, scene.cycles.device = 4, 'CPU'
    scene.cycles.use_denoising = False
    scene.render.resolution_x = scene.render.resolution_y = SIDE
    scene.render.resolution_percentage = 100


def make(folder, limit=600):
    worker = film_job.Worker(folder)
    worker.process.wait(limit)
    worker.reader.join(10)
    worker.close()
    return worker


def pictures_of(path):
    """Every picture of a film, as the program reads it back, ``(count, height, width, 3)``."""
    count = bpy.data.movieclips.load(path, check_existing=False).frame_duration
    scene = bpy.data.scenes.new("read back")
    render = scene.render
    render.resolution_x = render.resolution_y = SIDE
    render.resolution_percentage = 100
    scene.view_settings.view_transform, render.dither_intensity = 'Standard', 0.0
    scene.sequence_editor_create().strips.new_movie(name="film", filepath=path, channel=1, frame_start=1)
    render.image_settings.media_type, render.image_settings.file_format = 'IMAGE', 'PNG'
    found = []
    for frame in range(1, count + 1):
        scene.frame_set(frame)
        render.filepath = os.path.join(bpy.app.tempdir, "read.png")
        bpy.ops.render.render(write_still=True, scene=scene.name)
        image = bpy.data.images.load(render.filepath, check_existing=False)
        image.colorspace_settings.name = 'Non-Color'
        pixels = np.array(image.pixels[:], dtype=np.float32).reshape(SIDE, SIDE, -1)[..., :3]
        found.append(pixels)
        bpy.data.images.remove(image)
    bpy.data.scenes.remove(scene)
    return np.array(found)


def whole():
    """A film with sound, made from start to end."""
    scene_to_film()
    tools.run("add_sound", {"kind": "CLICK", "first_frame": 7})
    scene = bpy.context.scene
    scene.frame_end = FRAMES
    path = os.path.join(common.out_folder(), "job.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    output = os.path.join(common.out_folder(), "job.mp4")
    if os.path.exists(output):
        os.remove(output)
    settings = scene.render.filepath, scene.render.engine, scene.render.image_settings.file_format
    bpy.data.objects["Cube"]["aratasi_credit"] = "A test cube by A Maker (CC BY 4.0)"  # As a thing from the library has.
    folder = film_job.create(bpy.context, output, width=SIDE, height=SIDE)
    check("who has to be named goes with the film", film_job.read(folder)["credits"] == ["A test cube by A Maker (CC BY 4.0)"],
          film_job.read(folder).get("credits"))
    check("the folder holds a copy of the project", os.path.isfile(os.path.join(folder, film_job.SCENE)))
    check("the open project is as it was", bpy.data.filepath == path and
          (scene.render.filepath, scene.render.engine, scene.render.image_settings.file_format) == settings)
    check("it is listed as unfinished", folder in [f for f, *_ in film_job.unfinished(again=True)])
    worker = make(folder)
    check("the film is made", worker.code == 0 and worker.said == "done" and os.path.isfile(output),
          (worker.code, worker.said, worker.report()))
    check("every picture was kept until the end", film_job.progress(folder) == (FRAMES, FRAMES), film_job.progress(folder))
    seen = pictures_of(output)
    check("the film has every picture", len(seen) == FRAMES, len(seen))
    import aud
    sound = np.abs(np.array(aud.Sound.file(output).data()))
    loud = sound.max(axis=1) if sound.ndim == 2 else sound
    first = np.flatnonzero(loud > 0.2 * loud.max())[0] / 48000 if loud.size and loud.max() > 0 else -1
    check("the sound is heard when it should be", abs(first - 6 / scene.render.fps) < 0.05, first)

    # The same film the way it was made before, straight into the file: the colours must not differ.
    direct = os.path.join(common.out_folder(), "direct.mp4")
    render = scene.render
    render.image_settings.media_type, render.image_settings.file_format = 'VIDEO', 'FFMPEG'
    render.ffmpeg.format, render.ffmpeg.codec, render.ffmpeg.constant_rate_factor = 'MPEG4', 'H264', 'HIGH'
    render.filepath = direct
    bpy.ops.render.render(animation=True)
    other = pictures_of(direct)
    apart = float(np.abs(seen - other).mean()) if seen.shape == other.shape else -1
    check("the colours are those of a film made straight into the file", 0 <= apart < 0.02, apart)
    film_job.discard(folder)
    check("thrown away with all in it", not os.path.exists(folder))


def cut_short():
    """Stopped part way, then continued: what was made is not made again."""
    scene_to_film()
    output = os.path.join(common.out_folder(), "cut.mp4")
    if os.path.exists(output):
        os.remove(output)
    folder = film_job.create(bpy.context, output, width=SIDE, height=SIDE)
    worker = film_job.Worker(folder)
    end = time.monotonic() + 300
    while worker.running() and film_job.progress(folder)[0] < 3 and time.monotonic() < end:
        time.sleep(0.02)
    worker.stop()
    made, total = film_job.progress(folder)
    check("stopped part way", 3 <= made < total and not os.path.exists(output), (made, total, worker.report()))
    check("it can be continued", [(made, total)] == [(m, t) for f, _job, m, t in film_job.unfinished(again=True) if f == folder])

    # As after a power cut: the last picture half written.
    kept = [film_job.frame_path(folder, frame) for frame in (1, 2)]
    before = [os.stat(path).st_mtime_ns for path in kept]
    broken = film_job.frame_path(folder, made)
    with open(broken, "rb") as handle:
        data = handle.read()
    with open(broken, "wb") as handle:
        handle.write(data[:len(data) // 2])
    check("a half written picture is seen as one", not film_job.complete(broken))
    worker = make(folder)
    check("continued to the end", worker.code == 0 and os.path.isfile(output), (worker.code, worker.report()))
    check("the pictures made before are untouched", [os.stat(path).st_mtime_ns for path in kept] == before)
    check("and the half written one is whole again", film_job.complete(broken))
    check("the film has every picture", bpy.data.movieclips.load(output, check_existing=False).frame_duration == FRAMES)
    film_job.discard(folder)


def left_alone():
    """When aratasi goes, the one in the background goes too."""
    scene_to_film()
    bpy.context.scene.frame_end = 200
    folder = film_job.create(bpy.context, os.path.join(common.out_folder(), "alone.mp4"), width=SIDE, height=SIDE)
    worker = film_job.Worker(folder)
    end = time.monotonic() + 300
    while worker.running() and film_job.progress(folder)[0] < 1 and time.monotonic() < end:
        time.sleep(0.02)
    worker.process.stdin.close()  # What happens to the pipe when aratasi ends, however it ends.
    try:
        worker.process.wait(30)
    except Exception:
        pass
    check("it stops by itself", worker.code == 3, worker.code)
    worker.stop()
    check("what it made is kept", film_job.progress(folder)[0] >= 1)
    film_job.discard(folder)


def nothing_else_is_removed():
    folder = os.path.join(common.out_folder(), "not a film")
    os.makedirs(folder, exist_ok=True)
    film_job.discard(folder)
    check("a folder that is no film of ours is never removed", os.path.isdir(folder))
    shutil.rmtree(folder)


for test in (whole, cut_short, left_alone, nothing_else_is_removed):
    section(test)
common.finish()
