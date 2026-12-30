# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Finish: take a picture, make a film, send the work to a printer or to someone else."""

import os
import re
import time

import bpy
from bpy.app.handlers import persistent
from mathutils import Vector

from .. import hardware, hooks, lighting, materials, quality, state
from ..assistant import library, paper
from . import canvas, film, paint, parts, shell, thumbs, ui, work
from .ui import io

SHAPES = (
    ('WIDE', "Wide", 1920, 1080), ('SQUARE', "Square", 1440, 1440), ('TALL', "Tall", 1080, 1350),
    ('PHONE', "Phone", 1080, 1920))

# What the render thread reports, and what the canvas shows of it.
_job = {"kind": "", "started": 0.0, "progress": 0.0, "ended": "", "result": None, "sketch": None, "path": "",
        "note": "", "saved": {}, "seconds": 0.0, "credits": []}


# -----------------------------------------------------------------------------
# The bench and the strip

def bench_items(context):
    frames = any(o.animation_data is not None and o.animation_data.action is not None for o in context.scene.objects)
    return [
        [("take", "Take it", "photo", take, False, "Work out the light and make a picture", 'MAIN')],
        [("frame", "Fit it all in", "fit", frame, False, "Move the camera so that everything is in the picture", 'SIGN'),
         ("last", "Last picture", "picture", show_last, False,
          "Look at the last picture again" if _job["result"] else "No picture yet", 'TILE')],
        [("film", "Make film", "film", take_film, False,
          "Make a film of the movement" if frames else "Save some poses in Animate first", 'TILE'),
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
    render, output = scene.render, scene.render.image_settings
    _job["saved"] = {"filepath": render.filepath, "engine": render.engine, "media": output.media_type,
                     "format": output.file_format}
    folder = os.path.dirname(bpy.data.filepath) or os.path.join(os.path.expanduser("~"), "Videos")
    if not os.path.isdir(folder):
        folder = bpy.app.tempdir
    name = os.path.basename(bpy.data.filepath).removesuffix(".blend") or "Film"
    path = os.path.join(folder, name + ".mp4")
    number = 2
    while os.path.exists(path):  # Never over an earlier film.
        path = os.path.join(folder, "{:s} {:d}.mp4".format(name, number))
        number += 1
    output.media_type = 'VIDEO'
    output.file_format = 'FFMPEG'
    render.ffmpeg.format = 'MPEG4'
    render.ffmpeg.codec = 'H264'
    render.ffmpeg.constant_rate_factor = 'HIGH'
    from ..assistant import mixing
    mixing.settle(always=True)
    editor = scene.sequence_editor
    if editor is not None and any(strip.type == 'SOUND' and not strip.mute for strip in editor.strips_all):
        render.ffmpeg.audio_codec, render.ffmpeg.audio_bitrate = 'AAC', 192
        render.ffmpeg.audio_channels, render.ffmpeg.audio_mixrate = 'STEREO', 48000
    render.filepath = path
    if state.data["quality"] != 'BEST':
        render.engine = 'BLENDER_EEVEE'  # Hundreds of pictures: the fast way.
    _job["path"] = path
    _start(context, 'FILM')


def _start(context, kind):
    scene = context.scene
    preferences = context.preferences.view
    _job.update(kind=kind, started=time.monotonic(), progress=0.0, ended="", note="", sketch=None)
    try:
        from ..assistant import footage
        footage.follow()  # The light may have been changed by hand since the scene was put into a real film.
    except Exception:
        hooks.record_error("real film")
    _job["display"] = preferences.render_display_type
    preferences.render_display_type = 'NONE'  # The studio shows it, not a second window.
    try:
        wide = 640
        high = max(int(wide * scene.render.resolution_y / scene.render.resolution_x), 16)
        from . import glyphs
        _job["sketch"] = glyphs.upload(thumbs.view(context, wide, high, camera=True)), wide, high
    except Exception:
        hooks.record_error("studio sketch")
    io.open = "picture"
    ui.gone("picture.shown")

    def begin():
        hardware.use_gpu_in_scene(scene)
        result = bpy.ops.render.render('INVOKE_DEFAULT', animation=kind == 'FILM')
        if 'CANCELLED' in result:
            _job["ended"] = "cancelled"
        bpy.app.timers.register(_poll, first_interval=0.1)
    shell.later(begin, 0.05)


@persistent
def _stats(*args):
    """From the render's own thread: only note numbers here."""
    text = next((a for a in args if isinstance(a, str)), "")
    found = re.search(r"Sample (\d+)/(\d+)", text)
    if found and _job["kind"] == 'PICTURE':
        _job["progress"] = int(found[1]) / max(int(found[2]), 1)


@persistent
def _wrote(scene, *_args):
    if _job["kind"] == 'FILM':
        count = max(scene.frame_end - scene.frame_start + 1, 1)
        _job["progress"] = (scene.frame_current - scene.frame_start + 1) / count


@persistent
def _complete(*_args):
    if _job["kind"]:
        _job["ended"] = _job["ended"] or "done"


@persistent
def _cancelled(*_args):
    if _job["kind"]:
        _job["ended"] = "cancelled"


def _poll():
    try:
        canvas.redraw()
        if not _job["kind"]:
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
    kind, ended = _job["kind"], _job["ended"]
    scene = bpy.context.scene or bpy.data.scenes[0]
    bpy.context.preferences.view.render_display_type = _job.get("display", 'WINDOW')
    saved = _job["saved"]
    if saved:
        render, output = scene.render, scene.render.image_settings
        output.media_type, output.file_format = saved["media"], saved["format"]
        render.filepath, render.engine = saved["filepath"], saved["engine"]
        _job["saved"] = {}
    _job["kind"] = ""
    _job["seconds"] = time.monotonic() - _job["started"]
    if ended != "done":
        if io.open == "picture":
            io.close()
        work.say("Stopped. Nothing was saved." if kind == 'PICTURE' else "Stopped. The film is not complete.")
        return
    _job["credits"] = library.credits()
    if kind == 'PICTURE':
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
        if progress > 0.04:
            rest = waited / progress * (1 - progress)
            words = "{:.0f}%, {:s} to go".format(progress * 100, quality.time_text(rest))
        else:
            words = "Getting ready…"
        words = _job["note"] or ("Making the film. " if film else "") + words
        p.text(left, line + 10 * s, words, 14, "ink")
        # Only the Esc key stops the program's own render, and a script cannot press it.
        p.text(left + width, line + 10 * s, "Esc stops it", 13, "quiet", align='RIGHT')
        drawn.button("picture.hide", left + width - 196 * s, line - 2 * s, 110 * s, 32 * s, "Keep working",
                     lambda c: io.close(), size=13, tip="It goes on in the background")
        io.restless = True
        return
    buttons = (("picture.open", "Watch it", 'MAIN', "play", _open_file, 130), ("picture.folder", "Show the file", 'SOFT', "page", _open_folder, 150)) if film else \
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
    _job["note"] = ""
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

_HANDLERS = (("render_stats", _stats), ("render_post", _wrote), ("render_complete", _complete), ("render_cancel", _cancelled))


@persistent
def _new_file(*_args):
    if not _job["kind"]:
        _job.update(result=None, sketch=None, path="", note="")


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
    if bpy.app.timers.is_registered(_poll):
        bpy.app.timers.unregister(_poll)
    bpy.utils.unregister_class(film.ARATASI_OT_studio_sound)
    bpy.utils.unregister_class(ARATASI_OT_studio_save_picture)
