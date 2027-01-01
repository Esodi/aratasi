# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Finish: take a picture, make a film, send the work to a printer or to someone else."""

import os
import re
import tempfile
import time

import bpy
from bpy.app.handlers import persistent
from mathutils import Vector

from .. import hardware, hooks, lighting, materials, quality, state
from ..assistant import library, paper
from . import canvas, film, film_job, paint, parts, shell, thumbs, ui, work
from .ui import io

SHAPES = (
    ('WIDE', "Wide", 1920, 1080), ('SQUARE', "Square", 1440, 1440), ('TALL', "Tall", 1080, 1350),
    ('PHONE', "Phone", 1080, 1920))

# What the render thread reports, and what the canvas shows of it.
_job = {"kind": "", "started": 0.0, "progress": 0.0, "ended": "", "result": None, "sketch": None, "path": "",
        "note": "", "seconds": 0.0, "credits": [],
        # Of a film, which a second aratasi makes: it, its folder, and the pictures there were when it was started.
        "worker": None, "folder": "", "had": 0, "made": (0, 0), "retries": 0, "left": 0.0, "first": None, "stopped": "",
        "shown": (0.0, 0)}


# -----------------------------------------------------------------------------
# The bench and the strip

def bench_items(context):
    frames = any(o.animation_data is not None and o.animation_data.action is not None for o in context.scene.objects)
    unfinished = [] if busy() else film_job.unfinished()
    waiting = []
    if unfinished:
        _folder, job, made, total = unfinished[0]
        waiting = [("resume", "Unfinished film", "play", show_unfinished, False,
                    "{:s} was not finished: {:d} of {:d} pictures are made".format(os.path.basename(job["output"]), made, total), 'TILE')]
    return [
        [("take", "Take it", "photo", take, False, "Work out the light and make a picture", 'MAIN')],
        [("frame", "Fit it all in", "fit", frame, False, "Move the camera so that everything is in the picture", 'SIGN'),
         ("last", "Last picture", "picture", show_last, False,
          "Look at the last picture again" if _job["result"] else "No picture yet", 'TILE')],
        [("film", "Make film", "film", take_film, False,
          "Make a film of the movement" if frames else "Save some poses in Animate first", 'TILE'),
         *waiting,
         ("print", "3D print", "printer", lambda c: _export("wm.stl_export"), False, "Save as STL for a 3D printer", 'TILE'),
         ("send", "Send", "send", lambda c: io.toggle("send"), io.open == "send", "Save for another program or a web page", 'TILE')],
    ]


def current_shape(scene):
    size = scene.render.resolution_x, scene.render.resolution_y
    return next((key for key, _label, x, y in SHAPES if (x, y) == size), None)


def strip(drawn):
    p, s, context = drawn.p, drawn.s, drawn.context
    scene = context.scene
    x, y, w, h = parts.strip_box(drawn, min(720 * s, parts.free_area(p.width, p.height, s)[2] + 60 * s))

    def shape(key):
        _key, _label, scene.render.resolution_x, scene.render.resolution_y = next(v for v in SHAPES if v[0] == key)
        frame(context)
        work.later_fit_camera()
    unit = w / 684
    drawn.choice("shape", x - 10 * s, y + 7 * s, 262 * unit, 32 * s,
                 [(key, label, "{:d} by {:d}".format(a, b)) for key, label, a, b in SHAPES], current_shape(scene), shape)
    drawn.choice("quality", x + 262 * unit, y + 7 * s, 208 * unit, 32 * s, quality.LEVELS, state.data["quality"],
                 lambda key: ui.run("aratasi.render_quality", level=key))
    seconds = quality.estimate(scene, state.data["quality"])
    if seconds is not None:
        p.text(x + 482 * unit, y + h / 2 - 5 * s, quality.time_text(seconds), 12.5, "quiet", width=78 * unit)
    drawn.button("finish.backdrop", x + w - 110 * unit, y + 8 * s, 118 * unit, 30 * s, "Backdrop", toggle_backdrop,
                 on=backdrop_of(scene) is not None, size=13, tip="A seamless sheet of paper behind and under your work")


def frame(context):
    camera = context.scene.camera
    direction = (1.0, -1.35, 0.75)
    if camera is not None and not lighting.is_starting_camera(camera):
        # From the side it is on now.
        center, _radius = lighting.scene_bounds(context.scene, context.view_layer)
        away = camera.matrix_world.translation - center
        if away.length > 1e-4:
            direction = tuple(away)
    lighting.add_framing_camera(context, direction=direction)
    ui.undo_step("Camera")


# -----------------------------------------------------------------------------
# The backdrop: a sheet of paper that curves up behind the work

def backdrop_of(scene):
    return next((o for o in scene.objects if o.get("aratasi_backdrop")), None)


def toggle_backdrop(context):
    found = backdrop_of(context.scene)
    if found is None:
        add_backdrop(context)
    elif not paper.clear(context.scene):
        bpy.data.objects.remove(found)
    ui.undo_step("Backdrop")


def add_backdrop(context):
    import math
    scene = context.scene
    center, radius = lighting.scene_bounds(scene, context.view_layer)
    low = min((work.world_bounds(o)[0].z for o in lighting._subjects(scene, context.view_layer)), default=0.0)
    wide, front, behind, high, bend = radius * 16, radius * 9, radius * 4.5, radius * 11, radius * 3.5
    profile = [(-front, 0.0), (behind - bend, 0.0)]
    profile += [(behind - bend + bend * math.sin(a), bend - bend * math.cos(a))
                for a in [math.pi / 2 * i / 16 for i in range(1, 17)]]
    profile.append((behind, high))
    vertices = [(side * wide / 2, y, z) for y, z in profile for side in (-1, 1)]
    faces = [(2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2) for i in range(len(profile) - 1)]
    mesh = bpy.data.meshes.new("Backdrop")
    mesh.from_pydata(vertices, [], faces)
    mesh.polygons.foreach_set("use_smooth", [True] * len(faces))
    mesh.update()
    obj = bpy.data.objects.new("Backdrop", mesh)
    obj[lighting.FLOOR_TAG] = True
    obj["aratasi_backdrop"] = True
    obj.location = (center.x, center.y, low - radius * 0.0005)
    camera = scene.camera
    if camera is not None:
        away = camera.matrix_world.translation - center
        obj.rotation_euler.z = math.atan2(away.y, away.x) + math.pi / 2
    scene.collection.objects.link(obj)
    obj.hide_select = True
    materials.assign(obj, materials.preset('PAINT'))
    return obj


# -----------------------------------------------------------------------------
# Taking it

def prepare(context):
    """What makes a picture possible, when the stage is opened. Nothing is touched that is already there."""
    scene = context.scene
    if lighting._subjects(scene, context.view_layer) and (
            scene.camera is None or lighting.is_starting_camera(scene.camera) or
            not any(o.type == 'LIGHT' for o in scene.objects)):
        _prepare(context)
        ui.undo_step("Camera and light")


def mat(drawn):
    """Around the picture, like the card around a photograph, so that its edges are clear."""
    if parts.io_home() or shell.place() != 'SCENE':
        return
    found = work.camera_frame()
    if found is None:
        return
    p = drawn.p
    x, y = round(found[0]), round(found[1])  # Whole pixels, or the seams between the parts show.
    w, h = round(found[0] + found[2]) - x, round(found[1] + found[3]) - y
    tone = {"color": "backdrop_edge", "alpha": 0.9}
    p.rect(0, 0, p.width, max(y, 0), **tone)
    p.rect(0, y + h, p.width, max(p.height - y - h, 0), **tone)
    low, high = max(y, 0), min(y + h, p.height)
    p.rect(0, low, max(x, 0), high - low, **tone)
    p.rect(x + w, low, max(p.width - x - w, 0), high - low, **tone)
    p.rect(x - 1, y - 1, w + 2, h + 2, None, edge="ink", edge_width=max(round(drawn.s), 1), alpha=0.5)


def _prepare(context):
    """A camera and light, when the person has not placed any. Returns why it cannot work, or ''."""
    scene = context.scene
    if not lighting._subjects(scene, context.view_layer):
        return "There is nothing here to take a picture of yet."
    region_3d = work.view().region_3d
    if scene.camera is None or lighting.is_starting_camera(scene.camera):
        direction = region_3d.view_rotation @ Vector((0.0, 0.0, 1.0))
        lighting.add_framing_camera(context, direction=direction)
    if not any(o.type == 'LIGHT' for o in scene.objects):
        lighting.apply_preset(context, 'SOFT')
        if backdrop_of(scene) is None and not any(lighting.FLOOR_TAG in o for o in scene.objects):
            add_backdrop(context)
    context.view_layer.update()
    lighting.see_all(scene, context.view_layer)
    return ""


def take(context):
    if quality.is_rendering() or _job["kind"]:
        io.open = "picture"
        return
    if shell.stage(context) != 'RENDER':
        work.go(context, 'RENDER')
    problem = _prepare(context)
    if problem:
        work.say(problem)
        return
    quality.apply(context.scene, state.data["quality"])
    _start(context, 'PICTURE')


def let_go(scene):
    """
    Free what the renderer keeps for a next time. After a picture of a heavy scene that is several gigabytes, in memory
    and on the graphics card, and the next picture is hardly quicker for it.
    """
    render = scene.render
    if render.use_persistent_data:
        render.use_persistent_data = False
        render.use_persistent_data = True


def take_film(context):
    scene = context.scene
    if quality.is_rendering() or _job["kind"]:
        io.open = "picture"
        return
    problem = _prepare(context)
    if problem:
        work.say(problem)
        return
    quality.apply(scene, state.data["quality"])
    render = scene.render
    wide, high = (size * render.resolution_percentage // 100 for size in (render.resolution_x, render.resolution_y))
    try:
        from ..assistant import footage
        footage.follow()  # The light may have been changed by hand since the scene was put into a real film.
    except Exception:
        hooks.record_error("real film")
    from ..assistant import mixing
    mixing.settle(always=True)
    let_go(scene)  # The film is made by another program, which needs the room.
    try:
        # The film's format takes even sizes only. Hundreds of pictures are made the fast way, unless the best was asked for.
        folder = film_job.create(context, _film_path(), width=wide - wide % 2, height=high - high % 2,
                                 engine="" if state.data["quality"] == 'BEST' else 'BLENDER_EEVEE')
    except (OSError, RuntimeError) as ex:
        hooks.record_error("film")
        work.say("The film could not be begun: {!s}".format(ex))
        return
    _job.update(sketch=_sketch(context), retries=0)
    _make(folder)


def _film_folder():
    """Where a film is saved: beside the project, and never where the system clears files away."""
    folder = os.path.dirname(bpy.data.filepath)
    # An autosave or a recovered file opened straight from the temporary folder: what lies there does not stay.
    if folder and os.path.normcase(os.path.realpath(folder)) != os.path.normcase(os.path.realpath(tempfile.gettempdir())):
        return folder
    home = os.path.expanduser("~")
    for name in ("Videos", "Movies"):
        if os.path.isdir(os.path.join(home, name)):
            return os.path.join(home, name)
    return home


def _film_path():
    """A name for the new film that no film has, made or unfinished."""
    folder = _film_folder()
    name = os.path.basename(bpy.data.filepath).removesuffix(".blend") or "Film"
    taken = {os.path.normcase(job["output"]) for _folder, job, _made, _total in film_job.unfinished(again=True)}
    path = os.path.join(folder, name + ".mp4")
    number = 2
    while os.path.exists(path) or os.path.normcase(path) in taken:  # Never over an earlier film.
        path = os.path.join(folder, "{:s} {:d}.mp4".format(name, number))
        number += 1
    return path


def _sketch(context):
    """What the camera shows, drawn quickly, to look at while the real thing is made."""
    try:
        scene = context.scene
        wide = 640
        high = max(int(wide * scene.render.resolution_y / scene.render.resolution_x), 16)
        from . import glyphs
        return glyphs.upload(thumbs.view(context, wide, high, camera=True)), wide, high
    except Exception:
        hooks.record_error("studio sketch")
        return None


def _make(folder, *, show=True):
    """Have the pictures of the film in that folder made that are not there yet, and the film put together."""
    made, total = film_job.progress(folder)
    job = film_job.read(folder)
    try:
        worker = film_job.Worker(folder)
    except OSError as ex:
        hooks.record_error("film")
        work.say("The film could not be made: {!s}".format(ex))
        return
    _job.update(kind='FILM', worker=worker, folder=folder, path=job["output"], started=time.monotonic(),
                progress=0.95 * made / max(total, 1), ended="", note="", had=made, made=(made, total), left=0.0, first=None, stopped="",
                shown=(0.0, made), credits=job.get("credits") or [])
    if show:
        io.open = "picture"
        ui.gone("picture.shown")
    canvas.redraw()
    if not bpy.app.timers.is_registered(_follow):
        bpy.app.timers.register(_follow, first_interval=0.3, persistent=True)


def _follow():
    """See how far the film is. It is made apart from this aratasi, so nothing here waits for it."""
    try:
        if _job["kind"] != 'FILM':
            return None
        worker = _job["worker"]
        if not worker.running():
            worker.reader.join(5)  # What it said last.
            worker.close()
            _end_film(worker)
            return 0.3 if _job["kind"] == 'FILM' else None
        made, total = film_job.progress(_job["folder"])
        new = made - _job["had"]
        if new > 0:
            # Timed from the first picture on: before it the scene is loaded and made ready, which happens only once.
            at, then = _job["first"] = _job["first"] or (time.monotonic(), made)
            _job["left"] = (time.monotonic() - at) / (made - then) * (total - made) if made > then else 0.0
        _job["made"] = made, total
        _job["progress"] = 0.97 if worker.said == "joining" else 0.95 * made / max(total, 1)
        _latest_picture(_job["folder"], made)
        canvas.redraw()
        return 0.5
    except Exception:
        hooks.record_error("film")
        _job["kind"] = ""
        canvas.redraw()
    return None


def _latest_picture(folder, made, *, again=False):
    """Show the newest picture of the film, now and then."""
    at, count = _job["shown"]
    if not again and (made == count or time.monotonic() - at < 4.0):
        return
    job = film_job.read(folder)
    wanted = film_job.frames(job)
    for index in range(min(made, len(wanted)) - 1, max(made - 4, -1), -1):  # The very last may be half written.
        path = film_job.frame_path(folder, wanted[index])
        if film_job.complete(path):
            found = thumbs.picture(path)
            if found is not None:
                _job["sketch"] = found
            break
    _job["shown"] = time.monotonic(), made


def _end_film(worker):
    """The second aratasi has ended: with the film, or without."""
    folder, path = _job["folder"], _job["path"]
    made, total = film_job.progress(folder)
    _job["kind"] = ""
    _job["seconds"] = time.monotonic() - _job["started"]
    # The person may be at other work by now: the sheet is not put over it if they had put it away.
    looking = io.open == "picture"
    if worker.said == "done" and os.path.isfile(path):
        film_job.discard(folder)
        if looking:
            ui.gone("picture.result")
        else:
            work.say("The film is saved: {:s}".format(path))
        canvas.redraw()
        return
    print("aratasi: the film stopped:\n" + worker.report())
    if not any(where == "film" for where, _text in hooks.errors):
        hooks.errors.append(("film", worker.report()))
    if made > _job["had"] and _job["retries"] < 3:  # It got somewhere: once more, from where it stopped.
        _job["retries"] += 1
        _make(folder, show=looking)
        return
    note = "The film stopped at {:d} of {:d} pictures. Nothing made is lost: Continue goes on from there.".format(made, total)
    _stopped(folder, note, show=looking)
    if not looking:
        work.say(note)


def _stopped(folder, note, *, show=True):
    """Keep in mind the film that is not finished, and show what can be done about it."""
    _job.update(kind="", stopped=folder, path=film_job.read(folder)["output"], note=note)
    _latest_picture(folder, film_job.progress(folder)[0], again=True)
    if show:
        io.open = "picture"
        ui.gone("picture.result")
    canvas.redraw()


def stop_film(_context=None):
    if _job["kind"] != 'FILM':
        return
    _job["worker"].stop()
    _stopped(_job["folder"], "Stopped. {:d} of {:d} pictures are made and kept.".format(*film_job.progress(_job["folder"])))


def show_unfinished(_context=None):
    found = film_job.unfinished(again=True)
    if not found or _job["kind"]:
        return
    folder, job, made, total = found[0]
    _job["sketch"] = None
    _stopped(folder, "{:s} is not finished: {:d} of {:d} pictures are made.".format(os.path.basename(job["output"]), made, total))


def continue_film(_context=None):
    folder = _job["stopped"]
    if not folder or _job["kind"] or film_job.read(folder) is None:
        return
    _job["retries"] = 0
    _make(folder)


def discard_film(_context=None):
    if _job["stopped"] and not _job["kind"]:
        film_job.discard(_job["stopped"])
        _job.update(stopped="", sketch=None, path="")
        _close()


def _start(context, kind):
    scene = context.scene
    preferences = context.preferences.view
    _job.update(kind=kind, started=time.monotonic(), progress=0.0, ended="", note="", sketch=None, stopped="")
    try:
        from ..assistant import footage
        footage.follow()  # The light may have been changed by hand since the scene was put into a real film.
    except Exception:
        hooks.record_error("real film")
    _job["display"] = preferences.render_display_type
    preferences.render_display_type = 'NONE'  # The studio shows it, not a second window.
    _job["sketch"] = _sketch(context)
    io.open = "picture"
    ui.gone("picture.shown")

    def begin():
        try:
            hardware.use_gpu_in_scene(scene)
            result = bpy.ops.render.render('INVOKE_DEFAULT')
            if 'CANCELLED' in result:
                _job["ended"] = "cancelled"
        except Exception:  # For example a compositor with nothing to show.
            hooks.record_error("studio picture")
            _job["ended"] = "cancelled"
        finally:  # Without this nothing ever ends it, and no other picture can be taken.
            bpy.app.timers.register(_poll, first_interval=0.1, persistent=True)
    shell.later(begin, 0.05)


@persistent
def _stats(*args):
    """From the render's own thread: only note numbers here."""
    text = next((a for a in args if isinstance(a, str)), "")
    found = re.search(r"Sample (\d+)/(\d+)", text)
    if found and _job["kind"] == 'PICTURE':
        _job["progress"] = int(found[1]) / max(int(found[2]), 1)


@persistent
def _complete(*_args):
    if _job["kind"] == 'PICTURE':
        _job["ended"] = _job["ended"] or "done"


@persistent
def _cancelled(*_args):
    if _job["kind"] == 'PICTURE':
        _job["ended"] = "cancelled"


def _poll():
    try:
        canvas.redraw()
        if _job["kind"] != 'PICTURE':
            return None
        if not _job["ended"] and time.monotonic() - _job["started"] > 2.0 and not quality.is_rendering():
            _job["ended"] = "cancelled"  # It never began, or ended without a word.
        if not _job["ended"] or quality.is_rendering():
            return 0.15
        _finish()
    except Exception:
        hooks.record_error("studio picture")
        _job["kind"] = ""
        if io.open == "picture":
            io.close()
    return None


def _finish():
    ended = _job["ended"]
    scene = bpy.context.scene or bpy.data.scenes[0]
    bpy.context.preferences.view.render_display_type = _job.get("display", 'WINDOW')
    _job["kind"] = ""
    _job["seconds"] = time.monotonic() - _job["started"]
    let_go(scene)
    if ended != "done":
        if io.open == "picture":
            io.close()
        work.say("Stopped. Nothing was saved.")
        return
    _job["credits"] = library.credits()
    result = bpy.data.images.get("Render Result")
    path = os.path.join(bpy.app.tempdir, "aratasi_picture_{:d}.png".format(int(time.time())))
    output = scene.render.image_settings
    before = output.media_type, output.file_format
    output.media_type, output.file_format = 'IMAGE', 'PNG'
    try:
        result.save_render(path, scene=scene)
    finally:
        output.media_type, output.file_format = before
    _job["path"] = path
    _job["result"] = thumbs.picture(path)
    ui.gone("picture.result")
    canvas.redraw()


def show_last(_context):
    if _job["result"] or _job["kind"]:
        io.open = "picture"


def busy():
    return bool(_job["kind"])


# -----------------------------------------------------------------------------
# The print

def sheet(drawn):
    if io.open != "picture":
        if busy() and not parts.io_home():
            _small(drawn)
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    working = busy()
    stopped = not working and bool(_job["stopped"])
    film = _job["kind"] == 'FILM' or (not working and _job["path"].endswith(".mp4"))
    arrive = ui.appear("picture.shown")
    p.layer()
    p.rect(0, 0, p.width, p.height, "backdrop_edge", alpha=0.93 * arrive)
    drawn.zones.append(ui.Zone("picture.away", (0, 0, p.width, p.height),
                               click=None if working else lambda c: _close()))
    shown = _job["sketch"] if working or film else _job["result"]
    if shown is None:
        shown = _job["sketch"]
    credit = 34 * s if _job["credits"] and not working else 0
    room_w, room_h = p.width * 0.8, p.height - 190 * s - credit
    ratio = shown[1] / shown[2] if shown else 16 / 9
    w = min(room_w, room_h * ratio)
    h = w / ratio
    border = 14 * s
    x, y = (p.width - w) / 2, (p.height - h) / 2 + 34 * s + credit / 2
    # Paper with a wider lower edge, like a print.
    p.sheet(x - border, y - border * 1.0, w + 2 * border, h + 2 * border, 6 * s)
    drawn.block("print", x - border, y - border, w + 2 * border, h + 2 * border)
    if shown:
        p.picture(shown[0], x, y, w, h, encoded=True, alpha=0.45 if working else 1.0)
    if not working and not film and _job["sketch"]:
        fade = 1.0 - ui.appear("picture.result")
        if fade > 0.01:
            p.layer()
            p.picture(_job["sketch"][0], x, y, w, h, encoded=True, alpha=fade)
    line = y - border - 62 * s
    p.layer()
    if working:
        progress = _job["progress"]
        waited = time.monotonic() - _job["started"]
        width = min(w, 460 * s)
        left = (p.width - width) / 2
        p.rect(left, line + 34 * s, width, 6 * s, "line", 3 * s)
        p.rect(left, line + 34 * s, max(width * ui.ease("picture.progress", progress, 8.0), 6 * s), 6 * s, "accent", 3 * s)
        if film:
            made, total = _job["made"]
            if _job["worker"].said == "joining":
                words = "Putting the film together…"
            elif made > _job["had"]:
                words = "Making the film: {:d} of {:d}".format(made, total)
                if _job["left"]:
                    words += ", {:s} to go".format(quality.time_text(_job["left"]))
            else:
                words = "Getting the film ready…"
        elif progress > 0.04:
            rest = waited / progress * (1 - progress)
            words = "{:.0f}%, {:s} to go".format(progress * 100, quality.time_text(rest))
        else:
            words = "Getting ready…"
        words = _job["note"] or words
        p.text(left, line + 10 * s, words, 14, "ink")
        if film:
            drawn.button("picture.stop", left + width - 76 * s, line - 26 * s, 76 * s, 32 * s, "Stop", stop_film, size=13,
                         tip="What is made so far is kept, and can be continued later")
        else:
            # Only the Esc key stops the program's own render, and a script cannot press it.
            p.text(left + width, line + 10 * s, "Esc stops it", 13, "quiet", align='RIGHT')
        drawn.button("picture.hide", left + width - 196 * s, line - (26 if film else 2) * s, 110 * s, 32 * s, "Keep working",
                     lambda c: io.close(), size=13,
                     tip="The film is made from a copy, so change what you like" if film else "It goes on in the background")
        io.restless = True
        return
    buttons = (("picture.continue", "Continue", 'MAIN', "play", continue_film, 130), ("picture.discard", "Throw it away", 'SOFT', "bin", discard_film, 150)) if stopped else \
        (("picture.open", "Watch it", 'MAIN', "play", _open_file, 130), ("picture.folder", "Show the file", 'SOFT', "page", _open_folder, 150)) if film else \
        (("picture.save", "Save picture", 'MAIN', "check", _save_picture, 150), ("picture.copy", "Put in Pictures", 'SOFT', "photo", _to_pictures, 164),
         ("picture.again", "Take another", 'SOFT', "photo", lambda c: (_close(), take(c)), 150))
    total = sum(b[5] for b in buttons) + 10 * len(buttons) + 90
    at = p.width / 2 - total * s / 2
    for id, label, kind, icon, action, width in buttons:
        drawn.button(id, at, line, width * s, 40 * s, label, action, kind=kind, icon=icon, size=14)
        at += (width + 10) * s
    drawn.button("picture.close", at, line, 80 * s, 40 * s, "Close", lambda c: _close(), size=14)
    note = _job["note"] or ("Film saved as {:s}".format(_job["path"]) if film else "{:d} by {:d}, took {:.0f} s".format(
        shown[1], shown[2], _job["seconds"]) if shown else "")
    p.text(p.width / 2, line - 24 * s, note, 12.5, "quiet", align='CENTER', width=p.width * 0.8)
    if credit:
        words = "Name with it: " + "; ".join(_job["credits"])
        wide = min(paint.text_width(words, 12.5 * s), p.width * 0.8 - 84 * s)
        left = p.width / 2 - (wide + 84 * s) / 2
        p.text(left, line - 52 * s, words, 12.5, "ink", width=wide)
        drawn.button("picture.credits", left + wide + 12 * s, line - 60 * s, 72 * s, 26 * s, "Copy", _copy_credits, size=12.5,
                     tip="Something in this scene is free under the condition that its maker is named wherever the work is shown")


def _small(drawn):
    """While the picture is made in the background: its progress, out of the way."""
    p, s = drawn.p, drawn.s
    w, h = 210 * s, 40 * s
    x = parts.MARGIN * s
    y = (parts.MARGIN + 54) * s
    p.sheet(x, y, w, h, 14 * s, lift=0.6)
    drawn.zone("picture.small", x, y, w, h, click=lambda c: setattr(io, "open", "picture"), tip="Look at it")
    p.icon("film" if _job["kind"] == 'FILM' else "camera", x + 10 * s, y + 9 * s, 22 * s)
    p.text(x + 42 * s, y + 20 * s, "Making the film" if _job["kind"] == 'FILM' else "Taking the picture", 12.5, "ink")
    p.rect(x + 42 * s, y + 10 * s, w - 58 * s, 4 * s, "line", 2 * s)
    p.rect(x + 42 * s, y + 10 * s, max((w - 58 * s) * _job["progress"], 4 * s), 4 * s, "accent", 2 * s)


def _copy_credits(context):
    context.window_manager.clipboard = "\n".join(_job["credits"])
    _job["note"] = "Copied. Put it with the picture or film wherever you show it."


def _close():
    _job.update(note="", stopped="")
    io.close()


class ARATASI_OT_studio_save_picture(bpy.types.Operator):
    """Save the picture where you want it"""
    bl_idname = "aratasi.studio_save_picture"
    bl_label = "Save Picture"
    bl_options = {'INTERNAL'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_image: bpy.props.BoolProperty(default=True, options={'HIDDEN'})
    filter_folder: bpy.props.BoolProperty(default=True, options={'HIDDEN'})
    check_existing: bpy.props.BoolProperty(default=True, options={'HIDDEN'})
    filename_ext = ".png"

    def invoke(self, context, _event):
        self.filepath = _suggested()
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def check(self, _context):
        if not self.filepath.lower().endswith(".png"):
            self.filepath += ".png"
            return True
        return False

    def execute(self, _context):
        import shutil
        self.check(_context)
        try:
            shutil.copyfile(_job["path"], self.filepath)
        except OSError as ex:
            self.report({'ERROR'}, "Could not save the picture: {!s}".format(ex))
            return {'CANCELLED'}
        _job["note"] = "Saved as " + self.filepath
        canvas.redraw()
        return {'FINISHED'}


def _suggested(folder=None):
    name = os.path.basename(bpy.data.filepath).removesuffix(".blend") or "Picture"
    folder = folder or parts._place_for("Renders") or os.path.dirname(bpy.data.filepath) or os.path.join(os.path.expanduser("~"), "Pictures")
    path = os.path.join(folder, name + ".png")
    number = 2
    while os.path.exists(path):
        path = os.path.join(folder, "{:s} {:d}.png".format(name, number))
        number += 1
    return path


def _save_picture(_context):
    shell.later(lambda: bpy.ops.aratasi.studio_save_picture('INVOKE_DEFAULT'), 0.02)


def _to_pictures(_context):
    import shutil
    folder = os.path.join(os.path.expanduser("~"), "Pictures")
    if not os.path.isdir(folder):
        _job["note"] = "There is no Pictures folder here. Use Save picture instead."
        return
    path = _suggested(folder)
    try:
        shutil.copyfile(_job["path"], path)
        _job["note"] = "Saved as " + path
    except OSError as ex:
        _job["note"] = "Could not save it: {!s}".format(ex)


def _open_file(_context):
    bpy.ops.wm.path_open(filepath=_job["path"])


def _open_folder(_context):
    bpy.ops.wm.path_open(filepath=os.path.dirname(_job["path"]))


_SEND = (
    ("For the web or a phone: GLB", "phone", "export_scene.gltf"), ("For most programs: OBJ", "box", "wm.obj_export"),
    ("For games and films: FBX", "box", "export_scene.fbx"), ("For film studios: USD", "film", "wm.usd_export"),
    ("For a 3D printer: STL", "printer", "wm.stl_export"),
)


def _export(name):
    group, operator = name.split(".")
    parts._open_dialog(lambda: getattr(getattr(bpy.ops, group), operator)('INVOKE_DEFAULT'))


def send_sheet(drawn):
    if io.open != "send":
        return
    s = drawn.s
    zone = io.zone("bench.send")
    anchor = zone.box[0] if zone else drawn.p.width / 2
    w = 280 * s
    x, top, w = parts._sheet(drawn, min(anchor - 90 * s, drawn.p.width - w - parts.MARGIN * s),
                             (parts.MARGIN + parts.BENCH + 10) * s, w, (len(_SEND) * 38 + 62) * s, title="Save for…")
    for index, (word, icon, name) in enumerate(_SEND):
        drawn.button("send.{:d}".format(index), x, top - (index + 1) * 38 * s + 4 * s, w, 34 * s, word,
                     lambda c, name=name: _export(name), icon=icon, align='LEFT', size=13.5)


# -----------------------------------------------------------------------------

_HANDLERS = (("render_stats", _stats), ("render_complete", _complete), ("render_cancel", _cancelled))


@persistent
def _new_file(*_args):
    # Opening a file ends the picture that was being made. A film goes on: it is made from a copy, apart from this window.
    if _job["kind"] == 'PICTURE':
        bpy.context.preferences.view.render_display_type = _job.get("display", 'WINDOW')
        _job.update(kind="", ended="")
    if _job["kind"] != 'FILM':
        _job.update(result=None, sketch=None, path="", note="", stopped="")


def register():
    bpy.utils.register_class(ARATASI_OT_studio_save_picture)
    bpy.utils.register_class(film.ARATASI_OT_studio_sound)
    for name, function in _HANDLERS:
        getattr(bpy.app.handlers, name).append(function)
    bpy.app.handlers.load_post.append(_new_file)


def unregister():
    for name, function in _HANDLERS:
        getattr(bpy.app.handlers, name).remove(function)
    bpy.app.handlers.load_post.remove(_new_file)
    for timer in (_poll, _follow):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    film_job.stop_all()  # What they made stays, to be continued.
    _job.update(kind="", worker=None)
    bpy.utils.unregister_class(film.ARATASI_OT_studio_sound)
    bpy.utils.unregister_class(ARATASI_OT_studio_save_picture)
