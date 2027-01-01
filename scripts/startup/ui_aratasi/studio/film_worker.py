# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Run by :mod:`film_job` in a second aratasi without a window, on the copy of the project in the film's folder:

    aratasi --background <copy> --python film_worker.py -- <folder>

It makes the pictures of the film that are not there yet, then puts them together with the sound into the film.
"""

import contextlib
import os
import sys
import threading

import bpy

# As a script it is not part of a package: find aratasi's, also where ordinary Blender runs it in the tests.
_startup = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _startup not in sys.path:
    sys.path.append(_startup)

from ui_aratasi import hardware, state  # noqa: E402
from ui_aratasi.assistant import mixing  # noqa: E402
from ui_aratasi.studio import film_job  # noqa: E402


def say(*words):
    print(film_job.SAID, *words, flush=True)


def _stop_without_aratasi():
    """Its input is a pipe from aratasi: that it ends means aratasi has gone, and nobody waits for the film."""
    def wait():
        with contextlib.suppress(OSError):
            while os.read(0, 1024):
                pass
        os._exit(3)
    threading.Thread(target=wait, daemon=True).start()


def _moves_by_itself(scene):
    """Whether pictures depend on those before them, as with things that fall or cloth."""
    if scene.rigidbody_world is not None:
        return True
    kinds = {'CLOTH', 'SOFT_BODY', 'PARTICLE_SYSTEM', 'DYNAMIC_PAINT', 'FLUID', 'NODES'}
    return any(m.type in kinds for o in scene.objects for m in o.modifiers)


def _pictures(folder, job, scene):
    wanted = list(film_job.frames(job))
    missing = [f for f in wanted if not film_job.complete(film_job.frame_path(folder, f))]
    if not missing:
        return
    first = missing[0]
    for frame in missing:  # One cut short by a crash.
        with contextlib.suppress(OSError):
            os.remove(film_job.frame_path(folder, frame))
    if first > job["start"] and _moves_by_itself(scene):
        say("frames", "working out the movement up to", first)
        for frame in range(job["start"], first):
            scene.frame_set(frame)

    render, image = scene.render, scene.render.image_settings
    render.resolution_x, render.resolution_y, render.resolution_percentage = job["width"], job["height"], 100
    hardware.use_gpu_in_scene(scene)  # Only now: what the card can hold beside the scene depends on the size of the film.
    if job.get("engine"):
        render.engine = job["engine"]
    image.media_type, image.file_format = 'IMAGE', 'PNG'
    image.color_mode, image.color_depth, image.compression = 'RGB', '8', 15
    render.filepath = os.path.join(folder, "frames", "f_######")
    render.use_file_extension, render.use_overwrite, render.use_placeholder = True, False, False
    scene.frame_start, scene.frame_end = first, job["end"]
    say("frames", first)
    bpy.ops.render.render(animation=True, scene=scene.name)
    scene.frame_start = job["start"]
    left = [f for f in wanted if not film_job.complete(film_job.frame_path(folder, f))]
    if left:
        raise RuntimeError("{:d} pictures were not made".format(len(left)))


def _sound(folder, job, scene):
    """What the film sounds like, mixed into one file, or None if it is silent."""
    editor = scene.sequence_editor
    if editor is None or not any(s.type in {'SOUND', 'SCENE'} and not s.mute for s in editor.strips_all):
        return None
    path = os.path.join(folder, "sound.wav")
    scene.frame_start, scene.frame_end = job["start"], job["end"]
    scene.render.ffmpeg.audio_mixrate, scene.render.ffmpeg.audio_channels = 48000, 'STEREO'
    with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]), mixing._sounds_alone():
        bpy.ops.sound.mixdown(filepath=path, check_existing=False, relative_path=False, container='WAV', codec='PCM', format='F32',
                              accuracy=1024)
    return path


def _join(folder, job, scene):
    """The pictures, one after another, with the sound, as the film."""
    sound = _sound(folder, job, scene)
    wanted = list(film_job.frames(job))
    film = bpy.data.scenes.new("aratasi film")
    film.render.fps, film.render.fps_base = scene.render.fps, scene.render.fps_base
    render = film.render
    render.resolution_x, render.resolution_y, render.resolution_percentage = job["width"], job["height"], 100
    film.frame_start, film.frame_end = 1, len(wanted)
    # The pictures are finished already: they go through as they are, with no look put on them a second time.
    film.view_settings.view_transform, film.view_settings.look = 'Standard', 'None'
    film.view_settings.exposure, film.view_settings.gamma = 0.0, 1.0
    render.dither_intensity = 0.0
    editor = film.sequence_editor_create()
    strip = editor.strips.new_image(name="pictures", filepath=film_job.frame_path(folder, wanted[0]), channel=1,
                                    frame_start=1, fit_method='ORIGINAL')
    for frame in wanted[1:]:
        strip.elements.append(os.path.basename(film_job.frame_path(folder, frame)))
    if sound:
        editor.strips.new_sound(name="sound", filepath=sound, channel=2, frame_start=1)
    image = render.image_settings
    image.media_type, image.file_format = 'VIDEO', 'FFMPEG'
    render.ffmpeg.format, render.ffmpeg.codec, render.ffmpeg.constant_rate_factor = 'MPEG4', 'H264', 'HIGH'
    if sound:
        render.ffmpeg.audio_codec, render.ffmpeg.audio_bitrate = 'AAC', 192
        render.ffmpeg.audio_channels, render.ffmpeg.audio_mixrate = 'STEREO', 48000
    else:
        render.ffmpeg.audio_codec = 'NONE'
    # Under another name until it is whole: a film cut short cannot be played, and must not look finished.
    partial = os.path.join(folder, "film.mp4")
    render.filepath = partial
    render.use_sequencer = True
    say("joining")
    bpy.ops.render.render(animation=True, scene=film.name)
    if not os.path.isfile(partial) or os.path.getsize(partial) == 0:
        raise RuntimeError("the pictures could not be put together")
    os.replace(partial, job["output"])


def main():
    folder = sys.argv[sys.argv.index("--") + 1]
    _stop_without_aratasi()
    job = film_job.read(folder)
    if job is None:
        raise RuntimeError("there is no film in " + folder)
    state.load()
    state.read_only = True  # The settings belong to the aratasi that is in front.
    if state.data["use_gpu"] and not hardware.gpu_enabled():
        hardware.enable_gpu()
    scene = bpy.data.scenes.get(job["scene"]) or bpy.context.scene
    _pictures(folder, job, scene)
    _join(folder, job, scene)
    say("done")


try:
    main()
except Exception as ex:
    say("error", "{:s}: {!s}".format(type(ex).__name__, ex))
    raise
