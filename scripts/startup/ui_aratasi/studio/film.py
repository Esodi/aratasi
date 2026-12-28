# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Animate: a film strip with a picture for every saved pose, instead of a timeline of keyframes."""

from .. import motion, stages
from . import parts, thumbs, ui, work
from .ui import io

HEIGHT = 84
SHOTS = 22  # So much higher while the film has shots with cameras of their own.

_pictures = {}  # (object name, frame): texture. Made when the pose is saved, for this session.


def bench_items(context):
    playing = context.screen.is_animation_playing
    obj, frames = work.poses(context)
    style = _style(obj) if frames else None
    here = context.scene.frame_current in frames
    return [
        [("play", "Stop" if playing else "Play", "pause" if playing else "play",
          lambda c: ui.run("screen.animation_play", undo=False), False, "Watch it move (Space)", 'MAIN')],
        [("pose", "Save again" if here else "Save pose", "pose", save_pose, False,
          "Remember how the chosen thing stands at this moment", 'TILE'),
         ("step", "Next", "right", next_moment, False, "Half a second on, ready for the next pose", 'SIGN')],
        [(key.lower(), word, icon, lambda c, key=key: ui.run("aratasi.motion_style", style=key), style == key, tip, 'TILE')
         for (key, _label, tip), word, icon in zip(
             motion.STYLES, ("Steady", "Gentle", "Bouncy"), ("steady", "gentle", "bouncy"))],
    ]


def _style(obj):
    for curve in motion.fcurves(obj):
        for point in curve.keyframe_points:
            return {'LINEAR': 'STEADY', 'BEZIER': 'SMOOTH', 'BOUNCE': 'BOUNCY'}.get(point.interpolation)
    return None


def save_pose(context):
    obj = work.selected(context) or context.view_layer.objects.active
    if obj is None:
        first = next((o for o in context.view_layer.objects if work.is_thing(o) and o.visible_get()), None)
        if first is None:
            return
        obj = first
    if not obj.select_get():
        stages.make_active(context, obj)
    ui.run("aratasi.save_pose")
    try:
        from . import glyphs
        _pictures[(obj.name, context.scene.frame_current)] = glyphs.upload(thumbs.view(context, 128, 96))
    except Exception:
        from .. import hooks
        hooks.record_error("studio pose picture")


def next_moment(context):
    scene = context.scene
    _obj, frames = work.poses(context)
    step = max(round(scene.render.fps / scene.render.fps_base / 2), 1)
    target = scene.frame_current + step
    if frames and scene.frame_current < frames[-1]:
        target = next(f for f in frames if f > scene.frame_current)
    scene.frame_end = max(scene.frame_end, target)
    scene.frame_set(target)


def cuts(scene):
    """The shots of the film: first frame, last frame and camera of each."""
    marks = sorted((m for m in scene.timeline_markers if m.camera is not None), key=lambda m: m.frame)
    ends = [m.frame - 1 for m in marks[1:]] + [max(scene.frame_end, marks[-1].frame)] if marks else []
    return [(m.frame, end, m.camera) for m, end in zip(marks, ends)]


def height(scene):
    return HEIGHT + (SHOTS if cuts(scene) else 0)


def strip(drawn):
    p, s, context = drawn.p, drawn.s, drawn.context
    scene = context.scene
    first, last = scene.frame_start, max(scene.frame_end, scene.frame_start + 1)
    obj, frames = work.poses(context)
    free = parts.free_area(p.width, p.height, s)
    w = min(free[2] - 20 * s, 980 * s)
    shots = cuts(scene)
    h = height(scene) * s
    arrive = ui.appear("strip")
    x = min(max(parts.middle(drawn) - w / 2, parts.edge(p.width, s) + parts.MARGIN * s), p.width - w - parts.MARGIN * s)
    y = (parts.MARGIN + parts.BENCH + 10) * s - (1 - arrive) * 14 * s
    p.fade = arrive
    p.sheet(x, y, w, h, 18 * s, lift=0.7)
    drawn.block("strip", x, y, w, h)

    left, length = x + 44 * s, w - 160 * s

    def at(frame):
        return left + (frame - first) / (last - first) * length

    def frame_at(position):
        return min(max(round(first + (position - left) / length * (last - first)), first), last)

    def scrub(_context, _start, _dx, _dy, event):
        if hasattr(event, "mouse_region_x"):
            scene.frame_set(frame_at(event.mouse_region_x))
    drawn.zone("film", left - 30 * s, y, length + 60 * s, h, drag=scrub,
               click=lambda c: scene.frame_set(frame_at(io.pointer[0])))

    # Seconds along the lower edge.
    fps = scene.render.fps / scene.render.fps_base
    seconds = (last - first) / fps
    step = next((k for k in (0.5, 1, 2, 5, 10, 30, 60, 120) if seconds / k <= 10), 300)
    base = y + 17 * s
    p.rect(left, base, length, 2 * s, "line", 1 * s)
    moment = 0.0
    while moment <= seconds + 1e-6:
        px = at(first + moment * fps)
        p.rect(px - 0.75 * s, base - 3 * s, 1.5 * s, 6 * s, "line")
        p.text(px, y + 4 * s, "{:g} s".format(moment), 10.5, "quiet", align='CENTER')
        moment += step

    # The shots, along the upper edge.
    top = y + h - (SHOTS + 5) * s
    for number, (begins, ends, camera) in enumerate(shots, 1):
        if ends < first or begins > last:
            continue
        a, b = at(max(begins, first)), at(min(ends + 1, last))
        wide = max(b - a - 2 * s, 3 * s)
        here = begins <= scene.frame_current <= ends
        over = drawn.zone("shot.{:d}".format(number), a, top, wide, 19 * s, click=lambda c, begins=begins: scene.frame_set(max(begins, first)),
                          tip="{:s}, {:.3g} s long. Click to go to where it begins".format(camera.name, (ends - begins + 1) / fps))
        p.rect(a, top, wide, 19 * s, "accent" if here else "hover" if over else "well", 6 * s)
        if wide > 22 * s:
            p.text(a + wide / 2, top + 5 * s, camera.name if wide > 60 * s else str(number), 11, "on_accent" if here else "ink", align='CENTER', width=wide - 6 * s)

    # The poses: a picture when there is one, otherwise a numbered card.
    cell_w, cell_h = 62 * s, 46 * s
    if len(frames) > 1:
        cell_w = min(cell_w, max(min(at(b) - at(a) for a, b in zip(frames, frames[1:])) - 3 * s, 16 * s))
    current = scene.frame_current
    if not frames:
        p.text(left + length / 2, y + HEIGHT * s / 2 + 2 * s,
               "Save a pose, pick a later moment here, move the thing and save again.",
               13, "quiet", align='CENTER', width=length)
    for index, frame in enumerate(frames):
        if not first <= frame <= last:
            continue
        px, py = at(frame) - cell_w / 2, y + 27 * s

        def move(_context, start, dx, _dy, _event):
            io.readout_frame = frame_at(left + (start - first) / (last - first) * length + dx)

        def moved(_context, frame=frame):
            target = getattr(io, "readout_frame", frame)
            io.readout_frame = None
            if target != frame:
                work.move_pose(obj, frame, target)
                if (obj.name, frame) in _pictures:
                    _pictures[(obj.name, target)] = _pictures.pop((obj.name, frame))
                scene.frame_set(target)
                ui.undo_step("Move pose")
        id = "pose.{:d}".format(frame)
        moving = io.pressed == id and io.dragging
        if moving and getattr(io, "readout_frame", None) is not None:
            px = at(io.readout_frame) - cell_w / 2
            p.layer()
        hover = drawn.zone(id, px, py, cell_w, cell_h, drag=move, release=moved, field=frame,
                           click=lambda c, frame=frame: scene.frame_set(frame),
                           tip="Pose {:d}. Drag it to another moment".format(index + 1))
        here = frame == current
        picture = _pictures.get((obj.name, frame)) if obj else None
        p.rect(px - 2 * s, py - 2 * s, cell_w + 4 * s, cell_h + 4 * s, "accent" if here or moving else "line", 9 * s)
        if picture is not None and cell_w > 24 * s:
            # The middle of the picture, in the shape of the cell.
            share = min((cell_w / cell_h) / (128 / 96), 1.0)
            p.picture(picture, px, py, cell_w, cell_h, radius=7 * s, crop=(0.5 - share / 2, 0.0, 0.5 + share / 2, 1.0),
                      encoded=True)
        else:
            p.rect(px, py, cell_w, cell_h, "well", 7 * s)
            p.text(px + cell_w / 2, py + cell_h / 2 - 5 * s, str(index + 1), 14, "ink", bold=True, align='CENTER')
        if hover and not io.dragging and cell_w > 34 * s:
            p.layer()
            drawn.sign("pose.bin{:d}".format(frame), px + cell_w - 19 * s, py + cell_h - 19 * s, 20 * s, "close",
                       lambda c, frame=frame: _remove(c, obj, frame), tip="Forget this pose")
        elif io.hover == "pose.bin{:d}".format(frame):
            p.layer()
            p.rect(px + cell_w - 19 * s, py + cell_h - 19 * s, 20 * s, 20 * s, "paper", 10 * s)
            drawn.sign("pose.bin{:d}".format(frame), px + cell_w - 19 * s, py + cell_h - 19 * s, 20 * s, "close",
                       lambda c, frame=frame: _remove(c, obj, frame), tip="Forget this pose")

    # The present moment.
    p.layer()
    now = at(min(max(current, first), last))
    p.rect(now - 1 * s, y + 8 * s, 2 * s, h - 14 * s, "point", 1 * s)
    p.rect(now - 5 * s, base - 4 * s, 10 * s, 10 * s, "point", 5 * s)

    # How long the film is.
    right = x + w - 66 * s

    def longer(value):
        scene.frame_end = max(first + round(value * fps), first + 1)
    drawn.zone("film.length", right - 6 * s, y + 20 * s, 60 * s, h - 34 * s, tip="How long the film is. Drag to change it",
               field=seconds, drag=lambda c, start, dx, dy, e: longer(max(start + dx / s * 0.05, 0.2)),
               release=lambda c: ui.undo_step("Length"))
    if io.hover == "film.length":
        p.rect(right - 6 * s, y + 20 * s, 60 * s, h - 34 * s, "hover", 10 * s)
    p.text(right + 24 * s, y + h / 2 + 2 * s, "{:.1f} s".format(seconds), 15, "ink", bold=True, align='CENTER')
    p.text(right + 24 * s, y + h / 2 - 14 * s, "long", 11.5, "quiet", align='CENTER')
    p.fade = 1.0


def _remove(context, obj, frame):
    work.delete_pose(obj, frame)
    _pictures.pop((obj.name, frame), None)
    context.scene.frame_set(context.scene.frame_current)


def forget():
    _pictures.clear()
