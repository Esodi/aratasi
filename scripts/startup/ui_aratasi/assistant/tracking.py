# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
How the camera moved that took a real film, worked out from the film itself.

Small places that can be told apart are followed from picture to picture. If near ones moved more than far ones, the camera went
somewhere, and its way and the places in space follow from that. If they all moved as one, it only turned; if they did not move, it
stood. Then the ground is looked for, which is large, level, and below the camera.

Everything here is numbers: nothing of the scene is changed.
"""

import contextlib
import math

import bpy
import numpy as np

from .base import ToolError

_LIVE = 70  # So many places are followed at the same time.
_GUESSES = (28.0, 42.0, 60.0)  # Lenses to begin with: a phone, a camera, one that is zoomed in.


class Solved:
    """What was found: ``kind`` MOVES, TURNS or STILL, ``cameras`` (n, 4, 4) from frame 1 on, ``points`` (m, 3), ``lens`` for a width of 36 mm."""

    def __init__(self, kind, lens, cameras, points, seen, error, size):
        self.kind, self.lens, self.cameras, self.points, self.seen, self.error, self.size = kind, lens, cameras, points, seen, error, size

    def rays(self, places, frame):
        """From where and in which directions one looks at ``places`` of the picture, given as shares from the left and from the top."""
        matrix, places = self.cameras[frame], np.atleast_2d(np.asarray(places, float))
        wide, high = self.size
        d = np.stack([(places[:, 0] - 0.5) * 36 / self.lens, (0.5 - places[:, 1]) * 36 / self.lens * high / wide, -np.ones(len(places))], axis=1)
        d = d @ matrix[:3, :3].T
        return matrix[:3, 3], d / np.linalg.norm(d, axis=1, keepdims=True)

    def places(self, points, frame):
        """Where ``points`` are in the picture, as shares from the left and from the top; ``nan`` behind the camera."""
        matrix = self.cameras[frame]
        p = (np.atleast_2d(points) - matrix[:3, 3]) @ matrix[:3, :3]
        depth = np.where(p[:, 2] < -1e-9, -p[:, 2], np.nan)
        wide, high = self.size
        return np.stack([0.5 + p[:, 0] / depth * self.lens / 36, 0.5 - p[:, 1] / depth * self.lens / 36 * wide / high], axis=1)


# -----------------------------------------------------------------------------
# Following places

@contextlib.contextmanager
def _editor(clip):
    """The commands for this only work in the editor for films, so one pane becomes that for a moment."""
    window = bpy.context.window or bpy.context.window_manager.windows[0]
    area = max(window.screen.areas, key=lambda a: a.width * a.height)
    was, scene = area.ui_type, bpy.context.scene
    kept = scene.frame_current, scene.frame_start, scene.frame_end, scene.active_clip, scene.camera
    try:
        area.type = 'CLIP_EDITOR'
        space = area.spaces.active
        space.clip, space.mode = clip, 'TRACKING'
        scene.camera = None  # The solver would change its lens.
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(window=window, screen=window.screen, area=area, region=region, space_data=space):
            yield scene, space
    finally:
        area.ui_type = was
        scene.frame_start, scene.frame_end = kept[1], kept[2]
        scene.active_clip, scene.camera = kept[3], kept[4]
        scene.frame_set(kept[0])


def _at(track, frame):
    marker = track.markers.find_frame(frame)
    return None if marker is None or marker.mute else marker


def follow(clip, last):
    """Follow places through the film. Returns their positions in pixels, ``(places, frames, 2)`` with ``nan`` where one is not seen."""
    wide, high = clip.size
    tracks = clip.tracking.tracks
    settings = clip.tracking.settings
    settings.speed, settings.default_motion_model, settings.use_default_normalization = 'FASTEST', 'LocRot', True
    settings.default_pattern_size = max(int(0.023 * wide) | 1, 15)
    settings.default_search_size = max(int(0.095 * wide) | 1, 51)
    settings.default_correlation_min, settings.default_frames_limit, settings.default_margin = 0.78, 0, 0
    settings.default_pattern_match = 'PREV_FRAME'
    wide_apart = 0.045 * wide
    step = int(np.clip(last / 8, 10, 24))
    with _editor(clip) as (scene, space):
        scene.frame_start = 1
        for begin in range(1, max(last, 2), step):
            scene.frame_set(begin)
            space.clip_user.frame_current = begin
            live = [t for t in tracks if _at(t, begin) is not None]
            known = [np.array(_at(t, begin).co) * (wide, high) for t in live]
            for threshold, apart in ((0.5, wide_apart), (0.05, wide_apart), (0.005, wide_apart), (0.0005, wide_apart), (0.002, wide_apart / 2), (0.0002, wide_apart / 2)):
                if len(live) >= _LIVE:
                    break
                before = set(tracks.keys())
                bpy.ops.clip.detect_features(placement='FRAME', margin=int(0.03 * wide), threshold=threshold, min_distance=int(apart))
                bad = []
                for track in [t for t in tracks if t.name not in before]:
                    place = np.array(_at(track, begin).co) * (wide, high)
                    if len(live) >= _LIVE or known and np.linalg.norm(np.array(known) - place, axis=1).min() < apart * 0.8:
                        bad.append(track.name)
                    else:
                        live.append(track)
                        known.append(place)
                _forget(tracks, bad)
                live = [t for t in tracks if _at(t, begin) is not None]
            end = min(begin + step, last)
            if end <= begin:
                break
            for track in tracks:
                track.select = track.select_anchor = _at(track, begin) is not None
            scene.frame_end = end
            if any(t.select for t in tracks):
                bpy.ops.clip.track_markers(backwards=False, sequence=True)
    out = np.full((len(tracks), last, 2), np.nan)
    for i, track in enumerate(tracks):
        for marker in track.markers:
            if not marker.mute and 1 <= marker.frame <= last:
                out[i, marker.frame - 1] = marker.co[0] * wide, marker.co[1] * high
    return out


def _forget(tracks, names):
    if not names:
        return
    for track in tracks:
        track.select = track.select_anchor = track.name in names
    bpy.ops.clip.delete_track()


# -----------------------------------------------------------------------------
# What kind of movement it is

def _bend(a, b, rng):
    """How far places stay off the best way to lay one picture over the other, in pixels: the middle of all of them."""
    def fit(p, q):
        """The 3 by 3 matrix that takes ``p`` to ``q``."""
        rows = np.zeros((2 * len(p), 9))
        rows[0::2, 0:2], rows[0::2, 2], rows[0::2, 6:8], rows[0::2, 8] = p, 1, -q[:, :1] * p, -q[:, 0]
        rows[1::2, 3:5], rows[1::2, 5], rows[1::2, 6:8], rows[1::2, 8] = p, 1, -q[:, 1:] * p, -q[:, 1]
        return np.linalg.svd(rows)[2][-1].reshape(3, 3)

    middle, size = a.mean(axis=0), a.std() + 1e-9
    p, q = (a - middle) / size, (b - middle) / size
    best = np.inf
    for _ in range(120):
        with np.errstate(all="ignore"):
            to = np.c_[p, np.ones(len(p))] @ fit(p[(pick := rng.choice(len(p), 4, replace=False))], q[pick]).T
            off = np.linalg.norm(to[:, :2] / to[:, 2:] - q, axis=1)
        score = np.nanmedian(np.where(np.isfinite(off), off, 1e9))
        best = min(best, score)
    return best * size


def kind_of(places, wide):
    """STILL, TURNS or MOVES, and how far the picture went in all, in pixels."""
    count, rng = places.shape[1], np.random.default_rng(1)
    if len(places) < 8 or count < 3:
        return 'STILL', 0.0
    hop = max(1, min(6, count // 4))
    way, far = np.zeros(2), 0.0
    for f in range(0, count - hop, hop):
        moved = places[:, f + hop] - places[:, f]
        moved = moved[np.isfinite(moved[:, 0])]
        if len(moved) >= 4:
            way = way + np.median(moved, axis=0)
            spread = np.median(np.linalg.norm(moved, axis=1))  # Going nearer moves all places away from the middle, and none on the whole.
            far = max(far, float(np.linalg.norm(way)), float(spread) * 0.7)
    if far < 0.003 * wide:
        return 'STILL', far
    # Two pictures as far apart as they can be and still have enough places in common.
    bends = []
    for gap in {count - 1, count * 2 // 3, count // 2, count // 3, min(24, count - 1)}:
        for f in np.linspace(0, count - 1 - gap, 3).astype(int):
            both = np.isfinite(places[:, f, 0]) & np.isfinite(places[:, f + gap, 0])
            if both.sum() >= 12:
                bends.append(_bend(places[both, f], places[both, f + gap], rng))
    if not bends:
        return 'MOVES', far
    return ('MOVES' if max(bends) > 0.0016 * wide else 'TURNS'), far


# -----------------------------------------------------------------------------
# Where the camera was

def _solve(clip, turns, lens, fixed):
    settings = clip.tracking.settings
    settings.use_tripod_solver, settings.use_keyframe_selection = turns, not turns
    settings.refine_intrinsics_focal_length = not fixed
    settings.refine_intrinsics_principal_point = settings.refine_intrinsics_radial_distortion = settings.refine_intrinsics_tangential_distortion = False
    clip.tracking.camera.focal_length = lens
    with contextlib.suppress(RuntimeError):  # It says so in its report when it did not find anything.
        bpy.ops.clip.solve_camera()
    found = clip.tracking.reconstruction
    return found.average_error if found.is_valid and len(found.cameras) else math.inf


def work_out(clip, last, lens=None):
    """Follow places in ``clip`` up to frame ``last`` and find out how the camera moved."""
    wide, high = clip.size
    camera = clip.tracking.camera
    camera.sensor_width, camera.units = 36.0, 'MILLIMETERS'
    places = follow(clip, last)
    kind, _far = kind_of(places, wide)
    still = Solved('STILL', lens or 28.0, np.repeat(np.eye(4)[None], last, axis=0), np.zeros((0, 3)), places, 0.0, (wide, high))
    if kind == 'STILL':
        return still
    tracks, turns = clip.tracking.tracks, kind == 'TURNS'
    with _editor(clip):
        # What is seen only for a moment tells little and is often wrong.
        _forget(tracks, [t.name for t in tracks if sum(not m.mute for m in t.markers) < min(8, last // 2)])
        if len(tracks) < 8:
            raise ToolError("only {:d} places could be followed in this film: it is too dark, blurred or plain to find out how the camera moved. Another film, or "
                            "camera STILL if it stands on a tripod".format(len(tracks)))
        tries = sorted((_solve(clip, turns, guess, lens is not None), i, guess) for i, guess in enumerate((lens,) if lens else _GUESSES))
        error = _solve(clip, turns, tries[0][2], lens is not None)
        for _ in range(4):  # Places on people, water and leaves move by themselves. They fit worst.
            if not math.isfinite(error):
                break
            wrong = np.array([t.average_error if t.has_bundle or turns else 1e9 for t in tracks])
            limit = max(2.2 * float(np.median(wrong)), 0.0009 * wide)
            bad = [t.name for t, e in zip(tracks, wrong) if e > limit]
            if not bad or len(tracks) - len(bad) < 10:
                break
            _forget(tracks, bad)
            error = _solve(clip, turns, camera.focal_length, lens is not None)
        found = clip.tracking.reconstruction
        if not math.isfinite(error) or len(found.cameras) < last * 0.6:
            raise ToolError("the way of the camera could not be worked out from this film. It helps if much of the ground and of things that stand still is seen, and if "
                            "the camera goes sideways and not only turns. With camera STILL it is taken as one that stands")
        cameras = np.full((last, 4, 4), np.nan)
        for one in found.cameras:
            if 1 <= one.frame <= last:
                cameras[one.frame - 1] = np.array(one.matrix)
        points = np.array([t.bundle[:] for t in tracks if t.has_bundle] or np.zeros((0, 3)))
    known = np.flatnonzero(np.isfinite(cameras[:, 0, 0]))
    for f in range(last):  # A picture in between that could not be placed takes the place of its neighbour.
        if not np.isfinite(cameras[f, 0, 0]):
            cameras[f] = cameras[known[np.abs(known - f).argmin()]]
    return Solved(kind, float(camera.focal_length), cameras, points if not turns else np.zeros((0, 3)), places, error, (wide, high))


# -----------------------------------------------------------------------------
# Upright, in metres, on the ground

def _upright(cameras):
    """Which way is up, if the camera turned enough to tell: people hold it level, so its side always lies in the plane of the ground."""
    sides = cameras[:, :3, 0]
    _u, s, v = np.linalg.svd(sides, full_matrices=False)
    up = v[2] * np.sign(v[2] @ cameras[:, :3, 1].mean(axis=0) or 1.0)
    return up, s[1] / math.sqrt(len(sides)) > 0.07 and s[2] < 0.35 * s[1]


def _ground(solved, up, sure, points):
    """The plane of the ground among ``points``: ``(up, height along it, how many lie on it)`` or None."""
    if len(points) < 3:
        return None
    rng, eyes = np.random.default_rng(3), solved.cameras[:, :3, 3]
    x, y = solved.cameras[:, :3, 0].mean(axis=0), solved.cameras[:, :3, 1].mean(axis=0)
    x, y = x / np.linalg.norm(x), y / np.linalg.norm(y)
    away = np.median(np.linalg.norm(points[:, None] - eyes[None, ::max(len(eyes) // 10, 1)], axis=2), axis=1)
    near = 0.012 * np.median(away)
    pick = np.array([rng.choice(len(points), 3, replace=False) for _ in range(3000)])
    a, b, c = points[pick[:, 0]], points[pick[:, 1]], points[pick[:, 2]]
    n = np.cross(b - a, c - a)
    long_ = np.linalg.norm(n, axis=1)
    n = n / np.maximum(long_, 1e-12)[:, None]
    n *= np.where(n @ y < 0, -1.0, 1.0)[:, None]
    good = (long_ > 1e-9) & ((n @ up > math.cos(math.radians(12))) if sure else (np.abs(n @ x) < 0.16) & (n @ y > 0.45))
    n, a = n[good], a[good]
    if not len(n):
        return None
    h = (n * a).sum(axis=1)
    over = points @ n.T - h  # (points, planes)
    eye = (eyes @ n.T - h).min(axis=0)
    score = (np.abs(over) < near).sum(axis=0) - 2.0 * (over < -3 * near).sum(axis=0) - 1e6 * (eye <= 5 * near)
    best = int(score.argmax())
    if score[best] < max(3, 0.08 * len(points)) and len(points) > 4:
        return None
    on = points[np.abs(over[:, best]) < near * 1.5]
    if len(on) >= 4:  # The best plane through all of them, if it does not tip over.
        fine = np.linalg.svd(on - on.mean(axis=0))[2][2]
        fine = fine * np.sign(fine @ n[best])
        if fine @ n[best] > math.cos(math.radians(6)):
            return fine, float(fine @ on.mean(axis=0)), len(on)
    return n[best], float(h[best]), len(on)


def meet(eye, ways, up, height, most):
    """Where looks from ``eye`` meet the ground, ``nan`` where they do not or only farther than ``most``."""
    down = ways @ up
    with np.errstate(all="ignore"):
        far = (height - eye @ up) / down
    out = eye + ways * far[:, None]
    out[~((far > 0) & (far < most))] = np.nan
    return out


def stand(solved, camera_height=1.6, horizon=None, ground=None, frame=0, known=None):
    """
    Put what was found upright, in metres, with the ground at height 0 and the middle of what is seen of it at the origin. Changes
    ``solved``. ``ground`` are places in the picture of ``frame`` that lie on the ground, ``known`` is ``(place, place, metres)``.
    Returns what is worth telling: how the ground was found, and warnings.
    """
    said, wide_high = [], solved.size[0] / solved.size[1]
    first = solved.cameras[0]
    up, sure = _upright(solved.cameras)
    plane = None
    if solved.kind == 'MOVES':
        points = solved.points
        if ground is not None and len(ground) >= 3:
            seen, area = solved.places(points, frame), np.asarray(ground, float)
            middle, reach = area.mean(axis=0), np.linalg.norm(area - area.mean(axis=0), axis=1).max() * 1.15 + 0.02
            near = np.linalg.norm(seen - middle, axis=1) < reach
            if near.sum() >= 3:
                points = points[near]
            else:
                said.append("WARNING: too few places were followed on the ground that you pointed at, so it was looked for in the whole picture")
        plane = _ground(solved, up, sure, points)
        if plane is None:
            said.append("WARNING: no level ground was found among the {:d} places that were followed, so it was taken to be where a camera held level would have it. Give "
                        "ground, three or more places of the picture that lie on it".format(len(solved.points)))
        else:
            up = plane[0]
            said.append("the ground was found from {:d} places".format(plane[2]))
    if plane is None and (not sure or solved.kind != 'MOVES'):
        # One look only: the horizon says how far the camera looks down.
        given = horizon is not None
        horizon = 0.42 if horizon is None else float(horizon)
        tip = math.atan((0.5 - horizon) * 36 / solved.lens / wide_high)  # Above the middle: it looks down.
        if solved.kind == 'STILL' or not sure or given:
            y, back = first[:3, 1], first[:3, 2]
            up = y * math.cos(tip) + back * math.sin(tip)
            said.append("the horizon was {:s} at {:.2f} of the height from the top".format("set" if given else "taken to be", horizon) + (
                "" if given else ". Look at the film, and give horizon if it is elsewhere: the height at which things as high as the camera are seen"))
    up = up / np.linalg.norm(up)
    eye = first[:3, 3]
    height = plane[1] if plane is not None else float(eye @ up) - (np.median(np.linalg.norm(solved.points - eye, axis=1)) * 0.25 if len(solved.points) else 1.0)
    tall = float(eye @ up) - height
    scale = camera_height / tall
    if known is not None:
        ends = meet(*solved.rays(known[:2], frame), up, height, 1e9)
        long_ = float(np.linalg.norm(ends[0] - ends[1]))
        if not np.isfinite(long_) or long_ < 1e-9:
            raise ToolError("known: both places have to lie on the ground, below the horizon")
        scale = known[2] / long_
        said.append("the scale comes from the {:g} m that you gave, which makes the camera {:.2f} m high".format(known[2], tall * scale))
    else:
        said.append("the scale comes from a camera {:g} m above the ground".format(camera_height))
    look = -first[:3, 2]
    ahead = look - up * (look @ up)
    if np.linalg.norm(ahead) < 0.05:
        ahead = first[:3, 1] - up * (first[:3, 1] @ up)
    ahead = ahead / np.linalg.norm(ahead)
    turn = np.stack([np.cross(ahead, up), ahead, up])  # Rows: what becomes x, y and z.
    spots = meet(*solved.rays([(0.5, s) for s in np.arange(0.4, 0.99, 0.05)], 0), up, height, 4.2 * tall)
    spots = spots[np.isfinite(spots[:, 0])]
    origin = spots[0] if len(spots) else eye - up * tall + ahead * 4 * tall
    cameras = np.repeat(np.eye(4)[None], len(solved.cameras), axis=0)
    cameras[:, :3, :3] = turn @ solved.cameras[:, :3, :3]
    cameras[:, :3, 3] = (solved.cameras[:, :3, 3] - origin) @ turn.T * scale
    solved.cameras, solved.points = cameras, (solved.points - origin) @ turn.T * scale
    return said


def on_ground(solved, places, frame, most=500.0):
    """Where ``places`` of the picture are on the ground, in metres."""
    eye, ways = solved.rays(places, frame)
    return meet(eye, ways, np.array((0.0, 0.0, 1.0)), 0.0, most)
