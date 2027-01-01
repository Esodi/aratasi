# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The camera as somebody uses it who films: shots one after the other, each with a subject, a size of the picture and a movement.

A shot is worked out frame by frame from where its subject is at that moment. So the subject keeps its place in the picture, the
camera gives way before walls and ground, and what the assistant hears about it was measured.
"""

import contextlib
import json
import math

import bpy
import numpy as np
from mathutils import Euler, Quaternion, Vector

from .. import lighting, motion, stages
from . import acting, breeze, land, skeleton, wardrobe
from .base import ToolError, find, one_line, rounded, vector

MOVES = ('STAY', 'PAN', 'ORBIT', 'PUSH_IN', 'PULL_OUT', 'FOLLOW', 'ALONGSIDE', 'CRANE', 'FLY', 'ZOOM', 'VERTIGO')
FRAMINGS = ('EYES', 'FACE', 'SHOULDERS', 'HALF', 'WHOLE', 'WIDE', 'VERY_WIDE')
TAG = "aratasi_shot"  # On a camera: how its shot was asked for, as JSON.
# How much of a person's height the picture shows, and how high its middle is, both for a height of 1.
_PERSON = {'EYES': (0.075, None), 'FACE': (0.18, None), 'SHOULDERS': (0.32, 0.875), 'HALF': (0.62, 0.74), 'WHOLE': (1.16, 0.51), 'WIDE': (2.4, 0.6), 'VERY_WIDE': (6.0, 0.7)}
_THING = {'EYES': 0.2, 'FACE': 0.35, 'SHOULDERS': 0.55, 'HALF': 0.8, 'WHOLE': 1.25, 'WIDE': 2.6, 'VERY_WIDE': 6.5}


def _rate():
    render = bpy.context.scene.render
    return render.fps / render.fps_base


def _even(table, seconds):
    """A way without its jerks: every value becomes the mean of what is around it."""
    wide = int(round(seconds * _rate()))
    if wide < 1 or len(table) < 3:
        return table
    kernel = np.hanning(2 * wide + 3)[1:-1]
    kernel /= kernel.sum()
    padded = np.concatenate([2 * table[:1] - table[1:wide + 1][::-1] if len(table) > wide else np.repeat(table[:1], wide, axis=0), table,
                             2 * table[-1:] - table[-wide - 1:-1][::-1] if len(table) > wide else np.repeat(table[-1:], wide, axis=0)])
    return np.stack([np.convolve(padded[:, i], kernel, mode="valid") for i in range(table.shape[1])], axis=1)


class _Subject:
    """What is filmed: where its middle is at every frame, how large it is, and which way it faces."""

    def __init__(self, name, point, frames, framing):
        self.obj = find(name) if name else None
        self.rig = skeleton.of(self.obj) if self.obj is not None else None
        self.beast = skeleton.mover(self.obj) if self.obj is not None and self.rig is None else None
        self.person = self.obj is not None and (self.rig is not None or skeleton.LANDMARKS in self.obj)
        self.framing = framing
        self.family = set()
        scene, view = bpy.context.scene, bpy.context.view_layer
        if self.obj is None:
            self.middle = np.tile(np.array(point[:]), (len(frames), 1))
            self.feet = self.middle.copy()
            self.tall = self.wide = 1.0
            self.facing = self.looks = np.tile((0.0, -1.0), (len(frames), 1))
            self.eyes = np.empty((0, 2, 3))
            return
        root = self.rig or self.beast or self.obj
        self.family = {root, self.obj, *root.children_recursive, *self.obj.children_recursive}
        solid = [o for o in self.family if o.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'} and o.visible_get()]
        boxes = [motion._bounds(o) for o in solid] or [motion._bounds(self.obj)]
        moved = self.rig or self.beast
        if moved is not None and skeleton.body(moved) is not None:  # Its skin is not worked out while the shot is planned.
            skin = skeleton.body(moved)
            around = [skin.matrix_world @ Vector(corner) for corner in skin.bound_box]
            boxes = [(Vector([min(p[i] for p in around) for i in range(3)]), Vector([max(p[i] for p in around) for i in range(3)]))]
        low = Vector([min(b[0][i] for b in boxes) for i in range(3)])
        high = Vector([max(b[1][i] for b in boxes) for i in range(3)])
        self.tall, self.wide = max(high.z - low.z, 1e-4), max((high - low).xy.length, 1e-4)
        if self.person and self.rig is None:
            self.tall = float(self.obj.get("aratasi_scale", self.tall / 1.75)) * 1.75
        if self.rig is not None:
            self.tall = float(self.rig["aratasi_height"])
        keep = scene.frame_current
        corners = [Vector((x, y, z)) for x in (low.x, high.x) for y in (low.y, high.y) for z in (low.z, high.z)]
        middle, feet, facing, looks, eyes = [], [], [], [], []
        resting = root.matrix_world.inverted() if self.rig is None else None
        if self.beast is not None:  # Where its middle is, as seen from the middle of its back.
            trunk = self.beast.data.bones["loin bone"]
            off = (low + high) / 2 - self.beast.matrix_world @ trunk.head_local
            flat = self.beast.matrix_world.to_3x3() @ Vector((0, -1, 0))
            off = Vector((off.xy.dot(flat.xy.normalized()), 0, off.z))
        for frame in frames:
            scene.frame_set(int(frame))
            view.update()
            if self.rig is not None:
                bones, into = self.rig.pose.bones, self.rig.matrix_world
                turned = into @ bones["head"].matrix @ self.rig.data.bones["head"].matrix_local.inverted()
                scale = self.tall / 1.75
                face = turned @ (Vector((0, -0.06, 1.632 if framing == 'EYES' else 1.625)) * scale)
                crown = turned @ (Vector((0, 0.014, 1.75)) * scale)
                foot = min((into @ bones["foot." + side].head for side in "LR"), key=lambda p: p.z) - Vector((0, 0, 0.0875 * scale))
                hips = into @ bones["hips"].head
                share = _PERSON[framing][1]
                spot = face if share is None else Vector((hips.x, hips.y, foot.z)).lerp(Vector((crown.x, crown.y, crown.z)), share)
                ahead = ((turned if share is None else into @ bones["hips"].matrix @ self.rig.data.bones["hips"].matrix_local.inverted()).to_3x3() @ Vector((0, -1, 0))).xy
                middle.append(spot[:])
                feet.append((hips.x, hips.y, foot.z))
                eyes.append([(turned @ (Vector((x, -0.081, 1.642)) * scale))[:] for x in (0.0324, -0.0324)])
                looks.append((turned.to_3x3() @ Vector((0, -1, 0))).xy.normalized()[:])
            elif self.beast is not None:
                bones, into = self.beast.pose.bones, self.beast.matrix_world
                ahead = (into.to_3x3() @ (bones["neck bone"].head - bones["pelvis bone"].head)).xy.normalized()
                spot = into @ bones["loin bone"].head + Vector((*(ahead * off.x), off.z))
                feet.append((spot.x, spot.y, min((into @ bones[name + " bone"].head).z for name in ("front toes L", "front toes R", "hind toes L", "hind toes R"))))
                head, view_ = skeleton.looks(self.beast)
                looks.append((view_.xy.normalized() if view_.xy.length > 1e-3 else ahead)[:])
                middle.append((head if framing in {'EYES', 'FACE', 'SHOULDERS'} else spot)[:])
                ahead = view_.xy if framing in {'EYES', 'FACE'} else ahead
            else:
                now = root.matrix_world @ resting
                places = [now @ c for c in corners]
                spot = sum(places, Vector()) / 8
                if self.person:
                    spot.z = low.z + self.tall * (_PERSON[framing][1] or 0.928)
                middle.append(spot[:])
                feet.append((spot.x, spot.y, min(p.z for p in places)))
                ahead = (now.to_3x3() @ (root.matrix_world.to_3x3().normalized() @ Vector((0, -1, 0)) if self.person else Vector((0, -1, 0)))).xy
            facing.append((ahead.normalized() if ahead.length > 1e-3 else Vector((0, -1)))[:])
        scene.frame_set(keep)
        self.middle, self.feet, self.facing = np.array(middle), np.array(feet), np.array(facing)
        self.eyes = np.array(eyes)
        self.looks = np.array(looks) if looks else self.facing  # Where the face looks; the body may be turned another way.

    def shown(self, framing):
        """How many metres the picture has to show, up and across."""
        if self.person:
            up = _PERSON[framing][0] * self.tall
            return up, min(up * 0.8, self.wide * 1.1)
        if self.obj is None:
            return _THING[framing], _THING[framing]
        return _THING[framing] * self.tall, _THING[framing] * self.wide


def face_of(figure):
    """Where the face of a figure is at this moment, and which way it looks."""
    rig, scale = skeleton.of(figure), float(figure.get("aratasi_scale", 1.0))
    turned = rig.matrix_world @ rig.pose.bones["head"].matrix @ rig.data.bones["head"].matrix_local.inverted() if rig is not None else figure.matrix_world
    return turned @ (Vector((0, -0.075, 1.625)) * scale), (turned.to_3x3() @ Vector((0, -1, 0))).normalized()


def round_face(figure):
    """How far round the face the camera stands, in degrees: 0 is in front of it, 180 behind. None if it is not in the picture."""
    from bpy_extras.object_utils import world_to_camera_view
    scene = bpy.context.scene
    if scene.camera is None:
        return None
    face, looks = face_of(figure)
    spot = world_to_camera_view(scene, scene.camera, face)
    if spot.z <= 0 or not (-0.05 <= spot.x <= 1.05 and -0.05 <= spot.y <= 1.05):
        return None
    return math.degrees(looks.angle(scene.camera.matrix_world.translation - face, 0.0))


def cut_head(figure):
    """
    Whether the edge of the picture cuts off the top of a head whose face is in it: (where to look, lens) that show all of it.
    None if nothing is cut, or if the picture is lower than a head and so meant to show a part of it.
    """
    from bpy_extras.object_utils import world_to_camera_view
    scene, marks = bpy.context.scene, figure.get(skeleton.LANDMARKS)
    camera = scene.camera
    if camera is None or camera.data.type != 'PERSP' or marks is None or "top of the head" not in marks or "chin" not in marks or round_face(figure) is None:
        return None
    rig = skeleton.of(figure)
    turned = rig.matrix_world @ rig.pose.bones["head"].matrix @ rig.data.bones["head"].matrix_local.inverted() if rig is not None else figure.matrix_world
    top, chin = Vector(marks["top of the head"]), Vector(marks["chin"])
    for hair in figure.children:
        if hair.type == 'CURVES' and hair.name.endswith("scalp") and len(hair.data.points):
            points = np.empty(len(hair.data.points) * 3, np.float32)
            hair.data.points.foreach_get("position", points)
            top.z = max(top.z, float(np.quantile(points[2::3][::7], 0.998)))
    top.x = chin.x = 0.0
    eye = camera.matrix_world.translation
    top, chin = turned @ top, turned @ chin
    middle = (top + chin) / 2
    _across, up = _angles(camera.data.lens, camera.data.sensor_width)
    shows = 2 * (middle - eye).length * math.tan(up)
    if shows < (top - chin).length:  # It cannot be all in the picture, so nobody meant it to be.
        return None
    spot = world_to_camera_view(scene, camera, top)
    if 0.0 <= spot.x <= 1.0 and 0.0 <= spot.y <= 1.0:
        return None
    return middle, min(camera.data.lens, camera.data.lens * shows / (1.5 * (top - chin).length))


def told_faces():
    """From which side the camera sees the people."""
    said = []
    for figure in [o for o in skeleton.people() if o.visible_get()][:6]:
        round_ = round_face(figure)
        name = one_line(figure.name)
        if round_ is None:
            said.append("the face of {:s} is not in the picture".format(name))
        elif round_ > 100:
            face, looks = face_of(figure)
            said.append("{:s} is seen from BEHIND, without the face; the face looks to {!s}, so a camera at {!s} sees it".format(name, rounded(face + looks), rounded(face + looks * 1.5)))
        else:
            said.append("{:s} is seen from {:s}".format(name, "the front" if round_ < 35 else "the side" if round_ > 65 else "the front at an angle"))
            better = cut_head(figure)
            if better is not None:
                said[-1] += ", and the edge of the picture CUTS OFF the top of the head; look_at {!s} with lens {:.0f} shows all of it".format(rounded(better[0]), better[1])
    return "; " + "; ".join(said) if said else ""


def _angles(lens, sensor):
    """Half the angle the picture shows, across and up."""
    render = bpy.context.scene.render
    x, y = render.resolution_x * render.pixel_aspect_x, render.resolution_y * render.pixel_aspect_y
    wide, tall = (sensor, sensor * y / x) if x >= y else (sensor * x / y, sensor)
    return math.atan(wide / 2 / lens), math.atan(tall / 2 / lens)


def _far(shown, lens, sensor):
    across, up = _angles(lens, sensor)
    return max(shown[0] / 2 / math.tan(up), shown[1] / 2 / math.tan(across))


def _turned(heading, degrees):
    """The direction from a subject to a camera: 0 is in front of it, 90 to the right as one sees who stands in front of it."""
    a = math.radians(degrees)
    x, y = heading[..., 0], heading[..., 1]
    return np.stack([x * np.cos(a) - y * np.sin(a), x * np.sin(a) + y * np.cos(a)], axis=-1)


def shots():
    """The cameras of all shots with their first and last frame, in the order of the film."""
    found = []
    for obj in bpy.context.scene.objects:
        if obj.type == 'CAMERA' and TAG in obj:
            how = json.loads(obj[TAG])
            found.append((how["first"], how["last"], obj))
    return sorted(found, key=lambda row: row[:2])


@contextlib.contextmanager
def only(objects):
    """
    Going through many frames with nothing but ``objects``, and what they hang on or follow, which comes along by itself.
    They are exactly where they are in the film, and a frame costs a thousandth of what it does with everything in it.
    Step and read inside, through ``bpy.context``. The frame the film was at is restored afterwards.
    A rigid body simulation runs only in its own scene, so where there is one, everything comes along.
    """
    real = bpy.context.scene
    keep = real.frame_current
    world = real.rigidbody_world
    if world is not None and world.collection is not None and len(world.collection.objects):
        try:
            with _light_scene():
                yield
        finally:
            real.frame_set(keep)
        return
    scene = real.copy()
    try:
        for child in list(scene.collection.children):
            scene.collection.children.unlink(child)
        for obj in list(scene.collection.objects):
            scene.collection.objects.unlink(obj)
        for obj in dict.fromkeys(objects):
            scene.collection.objects.link(obj)
        with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
            # Asked for, the graph of the new scene writes what it works out back to the objects. Without that, they stay as they were.
            bpy.context.evaluated_depsgraph_get()
            yield
    finally:
        bpy.data.scenes.remove(scene)
        real.frame_set(keep)  # What the objects were given inside belongs to another frame.


@contextlib.contextmanager
def _light_scene():
    """
    Going through many frames without skins and hair, whose half a million points would be worked out anew at each of them.
    Whether somebody is in the way is seen from where their body is. Gives the skeletons of all people.
    """
    rigs = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE' and "aratasi_height" in o]
    heavy = [o for rig in rigs for o in rig.children_recursive if o.type in {'MESH', 'CURVES'}]
    with contextlib.ExitStack() as stack:
        for rig in rigs:
            stack.enter_context(skeleton.lightly(rig))
        stack.enter_context(acting.out_of_sight(heavy))
        yield rigs


def _through_body(rig, eye, target):
    """Whether a line goes through somebody, and at which share of the way from the target."""
    bones, into = rig.pose.bones, rig.matrix_world
    if skeleton.BEAST in rig:
        spots, k = [into @ bones[name].head for name in ("pelvis bone", "neck bone", "head bone")] + [into @ bones["head bone"].tail], rig["aratasi_height"]
        return _crosses(eye, target, ((spots[0], spots[1], 0.36 * k), (spots[1], spots[2], 0.2 * k), (spots[2], spots[3], 0.14 * k)))
    k = rig["aratasi_height"] / 1.75
    spots = [into @ bones[name].head for name in ("hips", "chest", "head")] + [into @ bones["head"].tail]
    feet = sum((into @ bones["foot." + side].head for side in "LR"), Vector()) / 2
    return _crosses(eye, target, ((feet, spots[0], 0.13 * k), (spots[0], spots[1], 0.17 * k), (spots[1], spots[2], 0.17 * k), (spots[2], spots[3], 0.1 * k)))


def _crosses(eye, target, bars):
    """At which share of the way from ``target`` to ``eye`` a line goes through one of the bars: from, to, and how thick it is."""
    from mathutils.geometry import intersect_line_line
    for a, b, wide in bars:
        near = intersect_line_line(target, eye, a, b)
        if near is None:
            continue
        way, bone = eye - target, b - a
        s = min(max((near[0] - target).dot(way) / max(way.length_squared, 1e-12), 0), 1)
        t = min(max((near[1] - a).dot(bone) / max(bone.length_squared, 1e-12), 0), 1)
        if 0.02 < s < 0.98 and (target + way * s - a - bone * t).length < wide:
            return s
    return None


def _blocked(subject, eye, target, others=()):
    """The share of the way from the subject to the camera that is free, and what is in the way."""
    scene = bpy.context.scene
    if subject.obj is not None and subject.obj.get(lighting.AROUND) in {"LAND", "FAR LAND", "SEA"}:
        return 1.0, None  # A landscape is everything that is seen.
    for rig in others:
        share = _through_body(rig, eye, target) if rig != subject.rig else None
        if share is not None:
            return share, skeleton.body(rig) or rig
    depsgraph = bpy.context.evaluated_depsgraph_get()
    way = eye - target
    far = way.length
    if far < 1e-6:
        return 1.0, None
    way.normalize()
    at, left = target.copy(), far
    for _ in range(12):
        hit, place, _normal, _index, obj, _matrix = scene.ray_cast(depsgraph, at, way, distance=left)
        if not hit:
            return 1.0, None
        thing = obj.original if obj is not None else None
        if thing is not None and thing not in subject.family and thing.get("aratasi_plant") not in {'GRASS', 'FLOWERS'}:
            return (place - target).length / far, wardrobe.wearer(thing)
        at = place + way * 1e-3
        left = far - (at - target).length
        if left <= 0:
            return 1.0, None
    return 1.0, None


def _ease(p, how):
    if how == 'STEADY':
        return p
    # A camera gets going, runs evenly, and comes to rest.
    e = 0.22
    top = 1 / (1 - e)
    return np.where(p < e, top * p * p / (2 * e), np.where(p > 1 - e, 1 - top * (1 - p) ** 2 / (2 * e), top * (p - e / 2)))


def _tremble(seconds, seed, much):
    """How a hand moves a camera: turns in degrees and places in shares of the distance."""
    chance = np.random.default_rng(seed)

    def drift(pace, size):
        return size * sum(s * np.sin(math.tau * f * pace * seconds + float(chance.uniform(0, math.tau))) for s, f in ((0.55, 0.43), (0.35, 1.0), (0.2, 2.3), (0.06, 6.1)))
    return (np.stack([drift(0.8, 0.75 * much), drift(0.7, 0.85 * much), drift(0.5, 0.5 * much)], axis=1),
            np.stack([drift(0.5, 0.010 * much), drift(0.45, 0.010 * much), drift(0.9, 0.008 * much)], axis=1))


def _along(points, share):
    """Places on a smooth line through points, by the share of its length."""
    p = np.array([q[:] for q in points], float)
    p = np.concatenate([2 * p[:1] - p[1:2], p, 2 * p[-1:] - p[-2:-1]])
    t = np.linspace(0, 1, 40, endpoint=False)[:, None]
    rows = [0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3) for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]
    line = np.concatenate([*rows, p[-2:-1]])
    gone = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(line, axis=0), axis=1))])
    return np.stack([np.interp(share * gone[-1], gone, line[:, i]) for i in range(3)], axis=1), gone[-1]


def _save(owner, path, frames, table, near):
    """Save values so that straight lines between the kept ones stay within ``near`` of all."""
    table = np.asarray(table, float).reshape(len(frames), -1)
    breeze._forget(owner, path)
    if len(table) and np.ptp(table, axis=0).max() > near * 0.1:
        breeze._write(owner, path, frames, table, near)


def _headings(subject):
    """Which way a subject goes at each frame; while it stands, which way it faces."""
    rate, places = _rate(), _even(subject.feet, 0.4)
    speed = np.gradient(places[:, :2], axis=0) * rate if len(places) > 1 else np.zeros((1, 2))
    fast = np.linalg.norm(speed, axis=1)
    goes = np.clip(fast / (0.25 * max(subject.tall, 0.05)), 0, 1)[:, None]
    if subject.obj is not None and not subject.person and fast.max() > 0.1 * subject.tall:
        # A car has no face that is known: before it starts it looks where it will go.
        moving = np.flatnonzero(goes[:, 0] > 0.5)
        if len(moving):
            nearest = moving[np.abs(moving[None] - np.arange(len(fast))[:, None]).argmin(axis=1)]
            way = speed[nearest] / np.maximum(fast[nearest], 1e-9)[:, None]
        else:
            way = subject.facing
    else:
        way = subject.facing * (1 - goes) + speed / np.maximum(fast, 1e-9)[:, None] * goes
    way = _even(way, 0.7)
    return way / np.maximum(np.linalg.norm(way, axis=1, keepdims=True), 1e-9)


def _mostly(ways):
    """The way somebody faces for most of a shot, also if they turn around in the course of it."""
    few = ways[::max(len(ways) // 60, 1)]
    return few[(few @ few.T > 0.94).sum(axis=1).argmax()][None]


def _sharp_on(name, frames, places):
    """Where something is that is kept sharp, at every frame. Of a person that is the eye nearer to the camera."""
    thing = _Subject(name, None, frames, 'FACE')
    if not len(thing.eyes):
        return thing.middle
    far = np.linalg.norm(thing.eyes - places[:, None], axis=2)
    share = 1 / (1 + np.exp(np.clip((far[:, 0] - far[:, 1]) / 0.004, -50, 50)))[:, None]  # It goes over from one to the other without a jump.
    return thing.eyes[:, 0] * share + thing.eyes[:, 1] * (1 - share)


def _floor(places, subject, frames, shown):
    """No camera goes under the ground: its lowest places are lifted. Returns how many had to be."""
    ground = land.of(bpy.context.scene)
    room = max(0.06 * shown, 0.02 * subject.tall)
    count = 0
    for i in range(len(frames)):
        level = land.height_at(ground, places[i, 0], places[i, 1]) if ground is not None else None
        if level is None:
            if subject.obj is None:
                continue
            level = subject.feet[i, 2]
        if places[i, 2] < level + room:
            places[i, 2] = level + room
            count += 1
    return count


def _make_room(first, last, name):
    """Shots that the new one replaces go, and those it runs into get shorter. Returns what happened to them."""
    said = []
    for begins, ends, camera in shots():
        if begins >= first and ends <= last or begins == first or camera.name == name:
            said.append("it takes the place of {:s}{:s}".format(one_line(camera.name), ", which went on to frame {:d}".format(ends) if ends > last else ""))
            _drop(camera)
        elif begins < first <= ends:
            how = json.loads(camera[TAG])
            how["last"] = first - 1
            camera[TAG] = json.dumps(how)
            said.append("{:s} now ends at frame {:d}".format(one_line(camera.name), first - 1))
        elif first < begins <= last:
            how = json.loads(camera[TAG])
            how["first"] = last + 1
            camera[TAG] = json.dumps(how)
            said.append("{:s} now begins at frame {:d}".format(one_line(camera.name), last + 1))
    return said


def _drop(camera):
    data = camera.data
    for marker in [m for m in bpy.context.scene.timeline_markers if m.camera == camera]:
        bpy.context.scene.timeline_markers.remove(marker)
    if bpy.context.scene.camera == camera:
        bpy.context.scene.camera = None
    bpy.data.objects.remove(camera)
    if not data.users:
        bpy.data.cameras.remove(data)


def _cuts():
    """Each shot begins with a mark that switches to its camera."""
    scene = bpy.context.scene
    for marker in [m for m in scene.timeline_markers if m.camera is not None and TAG in m.camera]:
        scene.timeline_markers.remove(marker)
    known = shots()
    for begins, _ends, camera in known:
        marker = scene.timeline_markers.new(camera.name, frame=begins)
        marker.camera = camera
    if known:
        scene.camera = next((c for a, b, c in known if a <= scene.frame_current <= b), known[0][2])


def film(args):
    """The tool ``film``."""
    scene = bpy.context.scene
    stages.set_mode('OBJECT')
    ended = max((row[1] for row in shots()), default=None)
    if args.get("remove"):
        gone = [row for row in shots() if "first_frame" not in args or row[0] <= args["first_frame"] <= row[1]]
        if not gone:
            raise ToolError("there is no shot{:s}".format(" at that frame" if "first_frame" in args else " in this film yet"))
        for _a, _b, camera in gone:
            _drop(camera)
        _cuts()
        if scene.camera is None:
            scene.camera = next((o for o in scene.objects if o.type == 'CAMERA'), None)
        return "took {:d} shot{:s} away; {:d} left{:s}".format(len(gone), "" if len(gone) == 1 else "s", len(shots()), _shorter(ended))
    from . import footage
    footage.refuse("a shot with another camera")
    known, changes = shots(), ""
    if args.get("move") == 'FLY' and args.get("subject") and find(args["subject"]).get(lighting.AROUND) in {"LAND", "FAR LAND", "SEA"}:
        args = {key: value for key, value in args.items() if key != "subject"}  # Over a land one looks ahead, not back at its middle.
    if known and "first_frame" not in args:
        def same(how):
            return {key: value for key, value in how.items() if key not in {"seconds", "name", "first_frame"}}
        begins, _ends, camera = next((row for row in known if row[2].name == args.get("name")), known[-1])
        if camera.name == args.get("name"):  # That shot, told anew, stays where it is in the film.
            args = {**args, "first_frame": begins}
        elif same(json.loads(camera[TAG]).get("args", {})) == same(args):  # Nobody cuts from a picture to the same picture.
            changes = "\nThis is the same as {:s} but for its length, so it takes its place. For another shot, change framing, angle or move".format(one_line(camera.name))
            args = {**args, "first_frame": begins}
    with _light_scene() as people:
        text = _shoot(args, people)
    return text + changes + _shorter(ended) + _idle()


def _shorter(ended):
    """The film ends with its last shot again, if it did before."""
    scene, now = bpy.context.scene, max((row[1] for row in shots()), default=None)
    if ended is None or now is None or now >= ended or scene.frame_end != ended:
        return ""
    from . import timeline
    scene.frame_end = max(now, math.ceil(timeline.over() or now), scene.frame_start + 1)
    return ". The film now ends at frame {:d}".format(scene.frame_end)


def _idle():
    """What to say of a last shot in which nobody does anything."""
    from . import timeline
    begins, ends, camera = shots()[-1]
    last = timeline.over() if begins > bpy.context.scene.frame_start else None
    if last is None or begins < last or ends - last < 2 * _rate():
        return ""
    return ("\nNOTE: nothing happens in {0:s}: all is over at frame {1:.0f}. To show what happens from there too, take this shot away (remove, first_frame {2:d}) and film with a "
            "first_frame before {1:.0f}: the shot before then ends there. Or let somebody do something in these frames").format(one_line(camera.name), last, begins)


def _shoot(args, people):
    """One shot, planned, saved and measured."""
    scene, rate = bpy.context.scene, _rate()
    move = args.get("move", 'STAY')
    seconds = float(args.get("seconds", 4))
    if not 0.2 <= seconds <= 900:
        raise ToolError("a shot lasts 0.2 to 900 seconds")
    known = shots()
    first = int(args["first_frame"]) if "first_frame" in args else known[-1][1] + 1 if known else scene.frame_start
    last = first + max(int(round(seconds * rate)) - 1, 1)
    frames = np.arange(first, last + 1)
    if len(frames) > 30_000:
        raise ToolError("that is too long for one shot")
    framing, there = args.get("framing", 'WHOLE'), args.get("framing_to")
    path = [vector(p, "path") for p in args.get("path") or ()]
    if move == 'FLY' and len(path) < 2:
        raise ToolError("FLY needs path, two or more points [x, y, z] the camera flies through")
    if not args.get("subject") and "at" not in args and move != 'FLY':
        raise ToolError("say what is filmed: subject, the name of a thing or person, or at, a point")
    if move in {'FOLLOW', 'ALONGSIDE'} and not args.get("subject"):
        raise ToolError("{:s} needs subject, the thing or person it goes along with".format(move))
    sensor = 36.0
    lens = float(args.get("lens", 85 if framing in {'EYES', 'FACE', 'SHOULDERS'} else 28 if framing == 'VERY_WIDE' else 24 if move == 'FLY' else 40))
    lens_to = float(args.get("lens_to", lens * 2.2 if move == 'ZOOM' or lens < 45 else lens * 0.45)) if move in {'ZOOM', 'VERTIGO'} else lens
    if not 8 <= lens <= 400 or not 8 <= lens_to <= 400:
        raise ToolError("lens is from 8 (very wide) to 400 (far away) millimetres; people look natural with 50 to 100")
    blur, shake = float(args.get("blur", 0)) / 100, float(args.get("shake", 0)) / 100
    if not 0 <= blur <= 1 or not 0 <= shake <= 1:
        raise ToolError("blur and shake are in percent, from 0 to 100")

    ahead = move == 'FLY' and not args.get("subject") and "at" not in args
    subject = _Subject(args.get("subject"), vector(args["at"], "at") if "at" in args else path[0] if path else None, frames, framing)
    shown = subject.shown(framing)
    share = _ease(np.arange(len(frames)) / max(len(frames) - 1, 1), args.get("pace", 'SMOOTH'))
    if there and subject.person and there != framing:  # From the whole body to the eyes, it also looks from its middle to the eyes.
        goes = _Subject(args["subject"], None, frames, there).middle
        subject.middle = subject.middle * (1 - share[:, None]) + goes * share[:, None]
    middle = _even(subject.middle, 0.25)
    lenses = lens * (lens_to / lens) ** share
    said = []

    # Where it stands for a subject at the first frame, then how that changes.
    angle = float(args.get("angle", {'FOLLOW': 180, 'ALONGSIDE': 90}.get(move, 25 if subject.person else 35)))
    up = float(args.get("up", {'FOLLOW': 12, 'CRANE': 4}.get(move, 3 if subject.person else 18)))
    if not -80 <= up <= 88:
        raise ToolError("up is in degrees over the horizon, from -80 to 88")
    deep = 0.0 if subject.person or subject.obj is None else 0.4 * subject.wide  # The near side of a thing is nearer than its middle.
    far = _far(shown, lens, sensor) + deep
    fixed = vector(args["location"], "location") if "location" in args else None
    heading = _headings(subject) if move in {'FOLLOW', 'ALONGSIDE'} else np.tile(_mostly(subject.facing), (len(frames), 1))
    if move in {'FOLLOW', 'ALONGSIDE'}:
        way = subject.feet[-1, :2] - subject.feet[0, :2]
        goes = float(np.linalg.norm(np.diff(subject.feet[:, :2], axis=0), axis=1).sum())
        if goes < 0.3 * subject.tall:
            said.append("NOTE: it hardly moves in these frames ({:.2g} m). {:s} is for what travels: take the frames in which it does.".format(goes, move))
        if move == 'ALONGSIDE':
            straight = float(np.linalg.norm(way))
            heading = np.tile(way[None] / straight if straight > 0.3 * subject.tall else _mostly(subject.facing), (len(frames), 1))
    if fixed is not None:
        off = fixed - Vector(middle[0])
        far = off.length
        if far < 1e-4:
            raise ToolError("the camera cannot stand in the middle of what it films")
        up = math.degrees(math.asin(off.z / far))
        angle = math.degrees(math.atan2(off.y, off.x) - math.atan2(heading[0, 1], heading[0, 0]))
        if "framing" in args and "lens" not in args and move not in {'ZOOM', 'VERTIGO'}:
            lens = float(np.clip(lens * max(far - deep, 0.3 * far) / _far(shown, lens, sensor), 10, 300))
            lens_to, lenses = lens, np.full(len(frames), lens)
    distance = np.full(len(frames), far)
    if move in {'PUSH_IN', 'PULL_OUT'}:
        goal = _far(subject.shown(there), lens, sensor) + deep if there else far * (0.5 if move == 'PUSH_IN' else 2.2)
        if (goal < far) != (move == 'PUSH_IN'):
            raise ToolError("{:s} ends {:s} than it begins; from framing {:s} to {:s} it would be the other way".format(move, "nearer" if move == 'PUSH_IN' else "farther away", framing, there or framing))
        distance = far * (goal / far) ** share
    elif move == 'VERTIGO':
        distance = far * lenses / lens
    turned = np.full(len(frames), angle)
    if move == 'ORBIT':
        turned = angle + float(args.get("degrees", 360 if not subject.person else 90)) * share
    center = middle if move in {'ORBIT', 'PUSH_IN', 'PULL_OUT', 'VERTIGO'} else _even(subject.middle, 0.6) if move in {'FOLLOW', 'ALONGSIDE'} else np.tile(middle[:1], (len(frames), 1))

    def stand(distance_):
        flat = np.stack([_turned(h, a) for h, a in zip(heading, turned)])
        slope = math.radians(up)
        places_ = center + np.concatenate([flat * math.cos(slope), np.full((len(frames), 1), math.sin(slope))], axis=1) * distance_[:, None]
        if move == 'CRANE':
            places_[:, 2] += float(args.get("rise", max(1.2 * shown[0], 0.6 * subject.tall))) * share
        return places_
    if move == 'FLY':
        places, _long = _along(path, share)
        look = places + np.gradient(_along(path, np.clip(share + 0.04, 0, 1))[0], axis=0) * rate if ahead else middle
        if ahead:
            later = _along(path + [path[-1] + (path[-1] - path[-2])], np.clip(share, 0, 1) * 0.9 + 0.1)[0]
            look = places + _even(later - places, 0.5)
    else:
        places = stand(distance)
        look = np.tile(middle[:1], (len(frames), 1)) if move == 'STAY' else middle
        lifted = _floor(places, subject, frames, shown[0])
        # Walls: it comes nearer, and a wider lens keeps the size of the picture.
        free, blockers = _free(subject, frames, places, look, people)
        if free < 1 and fixed is None and free > 0.28:
            nearer = max(free * 0.93, 0.26)
            distance = distance * nearer
            wider = np.maximum(lenses * nearer, 12)
            lens, lens_to, lenses = float(wider[0]), float(wider[-1]), wider
            places = stand(distance)
            lifted = _floor(places, subject, frames, shown[0])
            said.append("NOTE: in the way: {:s}. So it stands nearer, with a wider lens of {:.0f} mm.".format(", ".join(blockers), lens))
        if lifted > 0.5 * len(frames) and "up" in args:
            said.append("NOTE: so low it would be in the ground; it stays just over it.")

    # Turn it to its subject, a third to the side if that is wanted, and let a hand hold it.
    roll = math.radians(float(args.get("roll", 0)))
    side = {'LEFT': -1, 'RIGHT': 1}.get(args.get("place"), 0)
    turns, sharp = [], []
    now = np.arange(len(frames)) / rate
    bends, shifts = _tremble(now, int(args.get("seed", 1)), shake) if shake else (np.zeros((len(frames), 3)), np.zeros((len(frames), 3)))
    keen = _sharp_on(args.get("focus") or args["subject"], frames, places) if args.get("focus") or blur and subject.person else subject.middle
    if args.get("focus_to"):
        pull = _ease(np.clip((np.arange(len(frames)) / max(len(frames) - 1, 1) - 0.4) / 0.25, 0, 1), 'SMOOTH')[:, None]
        keen = keen * (1 - pull) + _sharp_on(args["focus_to"], frames, places) * pull
    before = None
    for i in range(len(frames)):
        way = Vector(look[i] - places[i])
        if way.length < 1e-6:
            way = Vector((0, 1, 0))
        faces = way.to_track_quat('-Z', 'Y')
        across, _up = _angles(lenses[i], sensor)
        faces = faces @ Quaternion((0, 1, 0), side * across * 0.36) @ Quaternion((0, 0, 1), roll) @ Quaternion((1, 0, 0), math.radians(bends[i, 0] * 40 / max(lenses[i], 20))) @ Quaternion(
            (0, 1, 0), math.radians(bends[i, 1] * 40 / max(lenses[i], 20))) @ Quaternion((0, 0, 1), math.radians(bends[i, 2]))
        before = faces.to_euler('XYZ', before) if before is not None else faces.to_euler('XYZ')
        turns.append(before[:])
        sharp.append(max(float((Vector(keen[i] - places[i])).dot(faces @ Vector((0, 0, -1)))), 1e-3))
    reach = np.linalg.norm(look - places, axis=1)
    places = places + shifts * np.minimum(reach, 3.0)[:, None]

    said = _make_room(first, last, args.get("name")) + said
    name = args.get("name") or next(word for word in ("Shot {:d}".format(n) for n in range(1, 10_000)) if word not in bpy.data.objects)
    data = bpy.data.cameras.new(name)
    camera = bpy.data.objects.new(name, data)
    scene.collection.objects.link(camera)
    data.sensor_width, data.lens = sensor, float(lenses[0])
    camera.location, camera.rotation_euler = places[0], turns[0]
    near = 0.0015 * float(max(reach.min(), 1e-3))
    _save(camera, "location", frames, places, near)
    _save(camera, "rotation_euler", frames, turns, 0.0004)
    _save(data, "lens", frames, lenses, 0.02)
    data.dof.use_dof = blur > 0
    if blur:
        # Very near, the same opening leaves a few millimetres sharp. Part of what the picture shows is always sharp in depth.
        across, high = _angles(1.0, sensor)
        stops = np.maximum(11 * (1.0 / 11) ** blur, (0.5 - 0.42 * blur) * 2 * math.tan(high) * lenses / (2 * 0.03 * 1000 * np.array(sharp)))
        stops = np.minimum(stops, 90)
        data.dof.aperture_fstop = float(stops[0])
        _save(data, "dof.aperture_fstop", frames, stops, 0.05)
        data.dof.focus_distance = sharp[0]
        _save(data, "dof.focus_distance", frames, sharp, 0.002 * min(sharp))
    camera[TAG] = json.dumps({"first": first, "last": last, "args": args})
    from . import alive
    alive._film(first, last)
    _cuts()

    text, warnings = _measured(camera, subject, frames, places, turns, move, side, ahead, people)
    lowest = 1e-3 if not len(places) else float(np.linalg.norm(np.diff(places, axis=0), axis=1).sum())
    if move == 'FLY':
        warnings += _through(places, frames, subject)
    speed = lowest / max(len(frames) / rate, 1e-6)
    if move == 'FLY' and speed > 30:
        said.append("NOTE: that is {:.0f} m a second, {:s}. A calm flight goes at 3 to 10: give a path of {:.0f} to {:.0f} m past what matters, or more seconds.".format(
            speed, "as fast as an airplane" if speed > 60 else "as fast as a car on a motorway", 3 * len(frames) / rate, 10 * len(frames) / rate))
    kept = scene.frame_current
    _depth(camera, frames, people)
    scene.frame_set(first if not first <= kept <= last else kept)
    words = {'STAY': "stands still", 'PAN': "stands and turns with it", 'ORBIT': "goes around it", 'PUSH_IN': "comes nearer", 'PULL_OUT': "goes away from it", 'FOLLOW': "follows it",
             'ALONGSIDE': "goes along beside it", 'CRANE': "rises", 'FLY': "flies along the path", 'ZOOM': "zooms", 'VERTIGO': "moves while the lens works against it"}[move]
    return "{:s}, frame {:d} to {:d}: the camera {:s}{:s}, from {!s} to {!s}, {:.3g} m of way, lens {:.0f}{:s} mm{:s}. {:s}{:s}".format(
        one_line(name), first, last, words, ", held by hand" if shake else "", rounded(Vector(places[0])), rounded(Vector(places[-1])), lowest, lenses[0],
        " to {:.0f}".format(lenses[-1]) if abs(lenses[-1] - lenses[0]) > 0.5 else "", ", sharp at {:.3g} m, f/{:.1f}{:s}".format(sharp[0], stops[0], " to {:.3g} m, f/{:.1f}".format(sharp[-1], stops[-1]) if abs(sharp[-1] - sharp[0]) > 0.05 * sharp[0] else "") if blur else "", text,
        "".join("\n" + line for line in [*said, *warnings]))


def _through(places, frames, subject):
    """What a flight goes through, and how high the camera has to be there."""
    scene = bpy.context.scene
    depsgraph = bpy.context.evaluated_depsgraph_get()
    steps, met = np.unique(np.linspace(0, len(frames) - 1, min(len(frames), 200)).astype(int)), {}
    ground = land.of(scene)
    for a, b in zip(steps, steps[1:]):
        start, end = Vector(places[a]), Vector(places[b])
        level = land.height_at(ground, *start.xy) if ground is not None else None
        if level is not None and start.z < level + 0.02:
            met.setdefault("the ground", []).append((int(frames[a]), level))
            continue
        way = end - start
        if way.length < 1e-6:
            continue
        hit, at, _n, _i, thing, _m = scene.ray_cast(depsgraph, start, way.normalized(), distance=way.length)
        if hit and thing.original.get("aratasi_plant") not in {'GRASS', 'FLOWERS'} and thing.original not in subject.family:
            name = "the water" if thing.original.get(lighting.AROUND) == "SEA" else "the ground" if thing.original.get(lighting.AROUND) else one_line(wardrobe.wearer(thing.original).name)
            met.setdefault(name, []).append((int(frames[a]), at.z))
    return ["WARNING: the camera flies through {:s} at frame{:s} {!s}{:s}. Give path points beside or above that.".format(
        name, "" if len(rows) == 1 else "s", [row[0] for row in rows[:6]], ", where it reaches z {:.3g}".format(max(row[1] for row in rows)) if name == "the ground" else "") for name, rows in list(met.items())[:4]]


def _samples(frames, most=24):
    return sorted({int(round(i)) for i in np.linspace(0, len(frames) - 1, min(len(frames), most))})


def _free(subject, frames, places, look, people):
    """The smallest free share of the way between subject and camera, and what is in it."""
    scene = bpy.context.scene
    keep, least, names = scene.frame_current, 1.0, []
    for i in _samples(frames):
        scene.frame_set(int(frames[i]))
        share, thing = _blocked(subject, Vector(places[i]), Vector(look[i]), people)
        if thing is not None:
            least = min(least, share)
            if one_line(thing.name) not in names:
                names.append(one_line(thing.name))
    scene.frame_set(keep)
    return least, names[:4]


def _measured(camera, subject, frames, places, turns, move, side, ahead, people):
    """What the finished shot shows, from what is saved: where the subject is in the picture, and what hides it."""
    from bpy_extras.object_utils import world_to_camera_view
    scene = bpy.context.scene
    keep, spots, hidden, names, warnings = scene.frame_current, [], [], [], []
    turning = 0.0
    if len(turns) > 1:
        ways = np.array([np.array(Euler(t).to_matrix())[:, 2] for t in turns])
        turning = float(np.degrees(np.arccos(np.clip((ways[1:] * ways[:-1]).sum(axis=1), -1, 1))).max()) * _rate()
    if not ahead:
        for i in _samples(frames):
            scene.frame_set(int(frames[i]))
            spot = world_to_camera_view(scene, camera, Vector(subject.middle[i]))
            spots.append((int(frames[i]), spot.x, spot.y, spot.z))
            share, thing = _blocked(subject, camera.matrix_world.translation.copy(), Vector(subject.middle[i]), people)
            if thing is not None:
                hidden.append(int(frames[i]))
                if one_line(thing.name) not in names:
                    names.append(one_line(thing.name))
        scene.frame_set(keep)
        outside = [f for f, x, y, z in spots if z <= 0 or not 0 <= x <= 1 or not 0 <= y <= 1]
        if outside:
            warnings.append("WARNING: its middle is out of the picture at frame{:s} {!s}{:s}".format("" if len(outside) == 1 else "s", outside[:8], ". Use move PAN or FOLLOW for what moves." if move in {'STAY', 'CRANE'} else "."))
        if hidden:
            warnings.append("WARNING: {:s} hides it at frame{:s} {!s}. Give another angle, a place with location, or a nearer framing.".format(", ".join(names[:4]), "" if len(hidden) == 1 else "s", hidden[:8]))
    if subject.person and not ahead:
        toward = places[:, :2] - subject.middle[:, :2]
        toward /= np.maximum(np.linalg.norm(toward, axis=1, keepdims=True), 1e-9)
        behind = (toward * subject.looks).sum(axis=1) < -0.17  # More than 100 degrees round, no face is seen.
        if behind.any() and move != 'FOLLOW':
            runs = np.flatnonzero(np.diff(np.concatenate([[0], behind.astype(int), [0]])))
            spans = ", ".join("{:d} to {:d}".format(int(frames[a]), int(frames[b - 1])) for a, b in runs.reshape(-1, 2)[:4])
            warnings.append("NOTE: at frames {:s} it is seen from behind, without its face. If that is not wanted, give another angle.".format(spans))
    if turning > 75:
        warnings.append("NOTE: at its quickest it turns {:.0f} degrees a second; above 60 a picture smears. More seconds make it calmer.".format(turning))
    if ahead:
        return "It looks ahead.", warnings
    x, y = [s[1] for s in spots], [s[2] for s in spots]
    text = "What it films stays {:.0f} to {:.0f} % from the left and {:.0f} to {:.0f} % from the bottom of the picture.".format(100 * min(x), 100 * max(x), 100 * min(y), 100 * max(y))
    return text, warnings


def _depth(camera, frames, people):
    """Nothing near is cut off and nothing far is missing, over the whole shot."""
    scene, view = bpy.context.scene, bpy.context.view_layer
    was, data = scene.camera, camera.data
    scene.camera = camera
    start, end = 0.1, 10.0
    for i in _samples(frames, 8):
        scene.frame_set(int(frames[i]))
        scene.camera = camera
        data.clip_start, data.clip_end = 1e6, 1e6 + 1  # So that it is worked out anew.
        lighting.see_all(scene, view)
        if data.clip_start < 1e5:
            start, end = min(start, data.clip_start), max(end, data.clip_end)
        eye = camera.matrix_world.translation
        for rig in people:  # Their skin is not there now, but it is up to a hand's width around the bones, and the hair a little more.
            near = min((rig.matrix_world @ bone.head - eye).length for bone in rig.pose.bones) - 0.25 * rig["aratasi_height"] / 1.75
            start, end = min(start, max(near * 0.3, 0.005)), max(end, near * 1.5 + 3)
    data.clip_start, data.clip_end = max(start, end * 1e-6), end  # With more than that between them, the picture is black.
    scene.camera = was
