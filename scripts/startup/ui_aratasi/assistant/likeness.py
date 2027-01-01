# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The face of a figure after a photograph.

Whoever looks at the photograph says where things are in it: the eyes, the tip of the nose, the corners of the mouth, the chin. From
these places two things are found at once: how the head was held before the camera, and by how much this face differs from the one the
figure was made with. A single picture does not tell everything, so what it leaves open stays at what is usual: neighbouring places move
together, by a few millimetres, and both sides alike.

What comes out is one smooth movement of all points of the head. It can be undone exactly. That matters, because lids, lips, hair and
the bones of the face are made at the places the figure was born with: while one of them is made (``as_made``), the face goes back to those
places for a moment.
"""

import contextlib
import json
import math
import re

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

from . import details, face, skeleton
from .base import ToolError, find, one_line

TAG = "aratasi_likeness"  # On the skin: the movement, and what it was made from.
_BORN = "aratasi_born"  # On the skin: the movement it got when it was made. Figures of 1.1 and before have none.
_FAR = ".aratasi_face"  # On every point: how far it was moved.
_EYE, _BALL = np.array(face._EYE), face._BALL
_LOW = 1.47  # Nothing below the neck moves. All lengths here are for a height of 1.75 m, as in person.py.

# How faces differ, in metres: a part that neighbours share over a wide reach, and one that is theirs alone.
_WIDE, _WIDE_REACH, _FINE, _FINE_REACH = 0.0026, 0.045, 0.0017, 0.016
_FARTHEST = 0.014  # More than this is no other face, but a wrong place.

# What can be pointed at in a photograph, by how exactly that can be done (1 is usual, more is vaguer).
_ONE = {"NOSE_TIP": 1.0, "NOSE_BASE": 1.0, "NOSE_BRIDGE": 1.3, "LIP_TOP": 1.0, "LIP_LINE": 0.9, "LIP_BOTTOM": 1.0, "CHIN": 1.1, "CHIN_FRONT": 1.2, "FOREHEAD": 1.6,
        "HAIRLINE": 2.5, "HEAD_TOP": 3.0}
_TWO = {"EYE": 0.8, "EYE_INNER": 0.9, "EYE_OUTER": 1.0, "EYE_TOP": 0.8, "EYE_BOTTOM": 0.8, "BROW_INNER": 1.4, "BROW_TOP": 1.3, "BROW_OUTER": 1.6, "NOSE_SIDE": 0.9,
        "MOUTH_CORNER": 0.9, "CHEEK_EDGE": 1.2, "MOUTH_EDGE": 1.2, "JAW_CORNER": 2.0, "EAR_TOP": 1.8, "EAR_BOTTOM": 1.6}
PLACES = (*_ONE, *(side + name for side in ("LEFT_", "RIGHT_") for name in _TWO))
_EDGES = {"CHEEK_EDGE", "MOUTH_EDGE", "CHIN", "JAW_CORNER"}  # Not fixed to the skin: where the face ends as it is seen from there.
_SMILES = {'NEUTRAL': 0.0, 'SMILE': 0.8, 'LAUGHING': 1.0}

# What can be changed by itself: which places go where for a millimetre (of the whole width, where it is a width).
_CHANGES = {
    'FACE_WIDTH': {"CHEEK_EDGE": (0.5, 0, 0), "MOUTH_EDGE": (0.5, 0, 0), "JAW_CORNER": (0.5, 0, 0), "TEMPLE": (0.4, 0, 0), "EAR": (0.5, 0, 0)},
    'CHEEKBONES': {"CHEEK_EDGE": (0.5, 0, 0), "CHEEK": (0.2, -0.3, 0)},
    'CHEEKS': {"CHEEK": (0.1, -1, 0), "MOUTH_EDGE": (0.6, 0, 0)},
    'JAW_WIDTH': {"JAW_CORNER": (0.5, 0, 0), "MOUTH_EDGE": (0.4, 0, 0)},
    'CHIN_LENGTH': {"CHIN": (0, 0, -1), "CHIN_FRONT": (0, 0, -0.75), "JAW_CORNER": (0, 0, -0.25)},
    'CHIN_FORWARD': {"CHIN_FRONT": (0, -1, 0), "CHIN": (0, -0.7, 0)},
    'FOREHEAD_HEIGHT': {"HAIRLINE": (0, 0, 1), "HEAD_TOP": (0, 0, 1), "FOREHEAD": (0, 0, 0.5)},
    'BROW_HEIGHT': {"BROW_INNER": (0, 0, 1), "BROW_TOP": (0, 0, 1), "BROW_OUTER": (0, 0, 1)},
    'BROW_FORWARD': {"BROW_INNER": (0, -1, 0), "BROW_TOP": (0, -1, 0), "BROW_OUTER": (0, -0.7, 0)},
    'EYES_APART': {"EYE": (0.5, 0, 0)}, 'EYE_HEIGHT': {"EYE": (0, 0, 1)}, 'EYE_DEPTH': {"EYE": (0, 1, 0)},
    'NOSE_LENGTH': {"NOSE_TIP": (0, 0, -1), "NOSE_BASE": (0, 0, -1), "NOSE_SIDE": (0, 0, -1)},
    'NOSE_FORWARD': {"NOSE_TIP": (0, -1, 0), "NOSE_BASE": (0, -0.4, 0)}, 'NOSE_WIDTH': {"NOSE_SIDE": (0.5, 0, 0)}, 'NOSE_BRIDGE': {"NOSE_BRIDGE": (0, -1, 0)},
    'NOSE_TIP_UP': {"NOSE_TIP": (0, 0, 1)},
    'MOUTH_WIDTH': {"MOUTH_CORNER": (0.5, 0, 0)}, 'MOUTH_HEIGHT': {"MOUTH_CORNER": (0, 0, 1), "LIP_TOP": (0, 0, 1), "LIP_LINE": (0, 0, 1), "LIP_BOTTOM": (0, 0, 1)},
    'UPPER_LIP': {"LIP_TOP": (0, -0.3, 1)}, 'LOWER_LIP': {"LIP_BOTTOM": (0, -0.3, -1)},
    'EARS_OUT': {"EAR": (1, 0, 0)}, 'EAR_HEIGHT': {"EAR": (0, 0, 1)}, 'MOUTH_CORNERS': {"MOUTH_CORNER": (0, 0, 1)}}
_OF_EYE = {'EYE_SIZE': "size", 'EYE_TILT': "tilt", 'EYE_OPEN': "open"}  # In percent, degrees and percent.
CHANGES = (*_CHANGES, *_OF_EYE)
# The places that carry the movement. Those with a side come twice.
_HELD = ("NOSE_TIP", "NOSE_BASE", "NOSE_BRIDGE", "LIP_TOP", "LIP_LINE", "LIP_BOTTOM", "CHIN", "CHIN_FRONT", "FOREHEAD", "HAIRLINE", "HEAD_TOP")
_HELD_TWICE = ("EYE", "BROW_INNER", "BROW_TOP", "BROW_OUTER", "NOSE_SIDE", "MOUTH_CORNER", "CHEEK", "CHEEK_EDGE", "MOUTH_EDGE", "JAW_CORNER", "TEMPLE", "EAR")
_STILL = ((0, 0.108, 1.66), (0.06, 0.075, 1.66), (0, 0.07, 1.57), (0.05, 0.01, 1.5), (0, -0.05, 1.495), (0, 0.07, 1.5))  # The back of the head and the neck stay.
_FLIP = np.array((-1.0, 1.0, 1.0))


def _smooth(p):
    p = np.clip(p, 0.0, 1.0)
    return p * p * (3 - 2 * p)


# -----------------------------------------------------------------------------
# The movement

def _kernel(a, b):
    far = ((a[:, None, :] - b[None, :, :]) ** 2).sum(axis=2)
    return _WIDE ** 2 * np.exp(-far / (2 * _WIDE_REACH ** 2)) + _FINE ** 2 * np.exp(-far / (2 * _FINE_REACH ** 2))


class Shape:
    """A face that differs from the one the figure was made with. Takes and gives points for a height of 1.75 m."""

    def __init__(self, places, moves, size=1.0, tilt=0.0, open_=1.0):
        self.places = np.asarray(places, float)
        self.goes = np.asarray(moves, float)
        self.size, self.tilt, self.open = float(size), float(tilt), float(open_)
        inner = _kernel(self.places, self.places)
        self.weights = np.linalg.solve(inner + np.eye(len(inner)) * 2e-3 * (_WIDE ** 2 + _FINE ** 2), self.goes)
        self.eyes = [self._field(_EYE[None] * (sign, 1, 1))[0] for sign in (1.0, -1.0)]

    def _field(self, points):
        found = np.zeros((len(points), 3))
        for begin in range(0, len(points), 40000):
            some = slice(begin, begin + 40000)
            found[some] = _kernel(points[some], self.places) @ self.weights
        return found * _smooth((points[:, 2:3] - _LOW) / 0.05)

    def moves(self, points):
        """How far each point goes."""
        found = self._field(points)
        for sign, goes in zip((1.0, -1.0), self.eyes):
            # Around the ball everything goes along with it, or it would come through the lids.
            off = points - _EYE * (sign, 1, 1)
            far = np.linalg.norm(off, axis=1)
            near = np.flatnonzero(far < 0.0285)
            if not len(near):
                continue
            v, share = off[near], (1 - _smooth((far[near] - 0.0175) / 0.011))[:, None]
            up = np.arctan2(v[:, 2], -v[:, 1])
            more = (self.open - 1) * up * (1 - _smooth((np.abs(up) - 0.6) / 0.7))
            out = np.hypot(v[:, 1], v[:, 2])
            v = np.stack([v[:, 0], -np.cos(up + more) * out, np.sin(up + more) * out], axis=1)
            turn = math.radians(self.tilt) * sign
            cos, sin = math.cos(turn), math.sin(turn)
            v = np.stack([v[:, 0] * cos - v[:, 2] * sin, v[:, 1], v[:, 0] * sin + v[:, 2] * cos], axis=1) * self.size
            found[near] = found[near] * (1 - share) + (goes + v - off[near]) * share
        return found

    def there(self, points):
        points = np.asarray(points, float)
        found = points.copy()
        some = np.flatnonzero(self._reached(points))
        if len(some):
            found[some] += self.moves(points[some])
        return found

    def back(self, points):
        """From where a point is to where it was made."""
        points = np.asarray(points, float)
        found = points.copy()
        some = np.flatnonzero(self._reached(points))
        if len(some):
            there, now = points[some], points[some].copy()
            for _ in range(30):
                fresh = there - self.moves(now)
                off = np.abs(fresh - now).max()
                now = fresh
                if off < 1e-8:
                    break
            found[some] = now
        return found

    @staticmethod
    def _reached(points):
        return (points[:, 2] > _LOW - 0.015) & (np.abs(points[:, 0]) < 0.35) & (np.abs(points[:, 1]) < 0.45)


def _kept(figure):
    return json.loads(figure[TAG]) if figure is not None and TAG in figure else None


def shape_of(figure):
    """The movement of a figure's face, or None if it is as it was made."""
    kept = _kept(figure)
    return Shape(kept["places"], kept["moves"], **kept["eyes"]) if kept else None


# Where these places are on the usual face, near enough to tell how far they lie elsewhere on another one.
_USUALLY = {"NOSE_TIP": (0, -0.113, 1.607), "NOSE_BASE": (0, -0.0924, 1.59), "NOSE_BRIDGE": (0, -0.088, 1.652), "LIP_TOP": (0, -0.095, 1.583), "LIP_LINE": (0, -0.0935, 1.573),
            "LIP_BOTTOM": (0, -0.0925, 1.561), "CHIN": (0, -0.076, 1.519), "CHIN_FRONT": (0, -0.093, 1.537), "FOREHEAD": (0, -0.085, 1.69), "HAIRLINE": (0, -0.08, 1.705),
            "HEAD_TOP": (0, 0.0165, 1.75), "BROW_INNER": (0.0125, -0.089, 1.665), "BROW_TOP": (0.036, -0.086, 1.671), "BROW_OUTER": (0.0495, -0.073, 1.6675),
            "NOSE_SIDE": (0.019, -0.088, 1.598), "MOUTH_CORNER": (0.0243, -0.086, 1.573), "CHEEK": (0.04, -0.082, 1.6), "CHEEK_EDGE": (0.06, 0.0015, 1.593),
            "MOUTH_EDGE": (0.057, -0.0065, 1.5735), "JAW_CORNER": (0.055, -0.0127, 1.556), "TEMPLE": (0.069, -0.03, 1.675), "EAR": (0.0822, 0.0225, 1.635)}


def apart(points, usual, eyes):
    """By how much the places of a face lie elsewhere than on the usual one, as a movement. The same points of both are given."""
    def goes(place):
        far = np.linalg.norm(usual - place, axis=1)
        near = np.argpartition(far, 5)[:5]
        share = 1 / (far[near] + 1e-4)
        return share @ (points[near] - usual[near]) / share.sum()
    places, moves = [], []
    for name in (*_HELD, *_HELD_TWICE):
        if name == "EYE":
            place, move = _EYE, np.array(eyes, float)
        else:
            place = np.array(_USUALLY[name], float)
            move = (goes(place) + goes(place * _FLIP) * _FLIP) / 2
        move = move * min(1.0, _FARTHEST / max(float(np.linalg.norm(move)), 1e-9))
        for side in (np.ones(3), _FLIP) if name in _HELD_TWICE else (np.array((0.0, 1.0, 1.0)),):
            places.append(place * side)
            moves.append(move * side)
    still = [np.array(p, float) * side for p in _STILL for side in ((np.ones(3), _FLIP) if p[0] else (np.ones(3),))]
    some = usual[(usual[:, 2] > _LOW) & (usual[:, 1] < 0.03)]
    moves = np.array(moves + [np.zeros(3)] * len(still))
    for _ in range(8):  # So far that nothing folds over.
        shape = Shape(places + still, moves)
        if _least_room(shape, some) > 0.3:
            break
        moves = moves * 0.88
    return shape


def born(figure, shape):
    """Give a figure that was just made the face it is to have. It can be brought back to it at any time."""
    marks, edges = _found_on(figure)
    solver = _Solver(marks, edges, [], {})
    amounts = solver.amounts(shape.moves(solver.places))
    amounts, shape, _mine, _ready, _off = _solved(marks, edges, {}, {}, {"amounts": amounts}, None, _some(figure))
    plain = {word: list(place) for word, place in figure[skeleton.LANDMARKS].items()}
    _told(figure, shape, amounts, {}, {}, plain)
    figure[_BORN] = figure[TAG]
    _move(figure, shape, back=False)
    figure[skeleton.LANDMARKS] = _marks_there(plain, shape, float(figure["aratasi_scale"]))


def _told(figure, shape, amounts, photos, changes, marks):
    figure[TAG] = json.dumps({"places": shape.places.tolist(), "moves": shape.goes.tolist(), "eyes": {"size": shape.size, "tilt": shape.tilt, "open_": shape.open},
                              "amounts": np.round(amounts, 5).tolist(), "photos": photos, "changes": changes, "marks": marks})


def eye(figure, sign):
    """Where the middle of an eye is on the figure at rest, and how large its ball is, in the figure's own space."""
    scale, place, ball = float(figure.get("aratasi_scale", 1.0)), _EYE * (sign, 1, 1), _BALL
    shape = shape_of(figure)
    if shape is not None:
        place, ball = place + shape.eyes[0 if sign > 0 else 1], ball * shape.size
    return Vector(place) * scale, ball * scale


# -----------------------------------------------------------------------------
# Moving a figure

_open = set()  # Figures that are as they were made for the moment.


def _is_eye(obj):
    return obj.type == 'MESH' and re.search(r"\b(left|right) eye(\.\d+)?$", obj.name) is not None


def lips(figure):
    """How much wider and higher the lips are than they were made."""
    shape = shape_of(figure)
    if shape is None or figure.as_pointer() in _open:
        return 1.0, 1.0
    corner, top, low = shape.there(np.array(((0.0243, -0.0868, 1.573), (0, -0.096, 1.5828), (0, -0.095, 1.5608))))
    return float(np.clip(corner[0] / 0.0243, 0.5, 2)), float(np.clip((top[2] - low[2]) / 0.022, 0.4, 2.5))


def _read(obj):
    points = obj.data.vertices if obj.type == 'MESH' else obj.data.points
    found = np.empty(len(points) * 3, np.float32)
    points.foreach_get("co" if obj.type == 'MESH' else "position", found)
    return found.reshape(-1, 3).astype(float)


def _write(obj, places):
    if obj.data.users > 1:  # Another thing of this form stays as it is.
        obj.data = obj.data.copy()
    points, key = (obj.data.vertices, "co") if obj.type == 'MESH' else (obj.data.points, "position")
    points.foreach_set(key, places.astype(np.float32).ravel())
    if obj.type == 'MESH':
        obj.data.update()
    obj.data.update_tag()


def _by(matrix, points):
    matrix = np.array(matrix, float)
    return points @ matrix[:3, :3].T + matrix[:3, 3]


def _as_long(obj, places, there):
    """Strands that were moved, each piece of them as long as before."""
    many, strands = len(places), len(obj.data.curves)
    if not strands or many % strands or "stops" in obj.data.attributes or any(curve.points_length != many // strands for curve in obj.data.curves):
        return there  # The way of a drop lies on the skin all along.
    before, after = places.reshape(strands, -1, 3), there.reshape(strands, -1, 3)
    if before.shape[1] < 2:
        return there
    was, now = np.diff(before, axis=1), np.diff(after, axis=1)
    now *= np.linalg.norm(was, axis=2, keepdims=True) / np.maximum(np.linalg.norm(now, axis=2, keepdims=True), 1e-12)
    return np.concatenate([after[:, :1], after[:, :1] + np.cumsum(now, axis=1)], axis=1).reshape(-1, 3)


def _went(obj, many):
    """How far each point was moved by the shape of the face, as it was kept on the points, or None."""
    kept = obj.data.attributes.get(_FAR)
    if kept is None or kept.domain != 'POINT' or kept.data_type != 'FLOAT_VECTOR' or len(kept.data) != many:
        return None
    found = np.empty(many * 3, np.float32)
    kept.data.foreach_get("vector", found)
    return found.reshape(-1, 3).astype(float)


def _keep(obj, far):
    kept = obj.data.attributes.get(_FAR)
    if far is None:
        if kept is not None:
            obj.data.attributes.remove(kept)
        return
    if kept is None:
        kept = obj.data.attributes.new(_FAR, 'FLOAT_VECTOR', 'POINT')
    kept.data.foreach_set("vector", far.astype(np.float32).ravel())


def _with_the_head(figure, rig, scale):
    """What goes along with the face: ``(eyes, everything else)``. What is held in a hand does not."""
    eyes, things = [], []
    for obj in {obj for one in (figure, rig) if one is not None for obj in one.children_recursive} - {figure}:
        if obj.parent_type == 'BONE' and obj.parent_bone != "head" and not skeleton.on_face(obj.parent_bone):
            continue
        if _is_eye(obj):
            eyes.append(obj)
        elif obj.type in {'MESH', 'CURVES'} and len(obj.data.vertices if obj.type == 'MESH' else obj.data.points):
            things.append(obj)
    return sorted(eyes, key=lambda o: o.name), sorted(things, key=lambda o: o.name)


def _move(figure, shape, *, back, known=None):
    """
    Take everything on the head of a figure through the movement, or back. Returns where everything was and where it went, by which
    the way to ``known`` places is exact: what nobody touched meanwhile is put where it was.
    """
    if figure.data.shape_keys is not None:
        raise ToolError("{:s} has shape keys, which move its points in their own way. Its face can only be shaped without them".format(one_line(figure.name)))
    scale = float(figure.get("aratasi_scale", 1.0))
    rig = skeleton.of(figure)
    known, ways = known or {}, {}
    was = skeleton._at_rest(rig) if rig is not None else None

    def go(obj, places):
        if places[:, 2].max() < (_LOW - 0.02) * scale:
            return None
        before = known.get(obj.as_pointer())
        if before is not None and len(before[1]) == len(places) and np.abs(before[1] - places).max() < 2e-6:
            return before[0]
        if not back:
            there = shape.there(places / scale) * scale
            return _as_long(obj, places, there) if obj.type == 'CURVES' else there
        far = _went(obj, len(places))
        return places - far if far is not None else shape.back(places / scale) * scale
    try:
        bpy.context.view_layer.update()
        whole = figure.matrix_world.copy()
        eyes, things = _with_the_head(figure, rig, scale)
        eyes = [(obj, whole.inverted() @ obj.matrix_world) for obj in eyes]
        moved = []
        for obj in [figure, *things]:
            places = _read(obj) if obj == figure else _by(whole.inverted() @ obj.matrix_world, _read(obj))
            there = go(obj, places)
            if there is not None:
                moved.append((obj, places, there))
                ways[obj.as_pointer()] = places, there
        if rig is not None and any(skeleton.on_face(bone.name) for bone in rig.data.bones):
            with skeleton._only(rig):
                bpy.ops.object.mode_set(mode='EDIT')
                for bone in rig.data.edit_bones:
                    if skeleton.on_face(bone.name):
                        along, roll = bone.tail - bone.head, bone.roll
                        at = np.array(bone.head, float)[None] / scale
                        bone.head = Vector((shape.back(at) if back else shape.there(at))[0] * scale)
                        bone.tail, bone.roll = bone.head + along, roll
                bpy.ops.object.mode_set(mode='OBJECT')
        bpy.context.view_layer.update()
        for obj, matrix in eyes:
            place, turn, size = matrix.decompose()
            at = np.array(place, float)[None] / scale
            place = Vector((shape.back(at) if back else shape.there(at))[0] * scale)
            obj.matrix_world = whole @ Matrix.LocRotScale(place, turn, size / shape.size if back else size * shape.size)
        for obj, places, there in moved:
            _write(obj, there if obj == figure else _by(obj.matrix_world.inverted() @ whole, there))
            _keep(obj, None if back else there - places)
        _rest_again(figure, [obj for obj, _places, _there in moved if obj.type == 'CURVES'])
    finally:
        if rig is not None:
            skeleton._put_back(rig, was)
    bpy.context.view_layer.update()
    return ways


def _rest_again(figure, curves):
    """Strands that go with the skin know how it lies at rest."""
    skin, normals = _read(figure), None
    for obj in curves:
        known, rest, facing = (obj.data.attributes.get(name) for name in ("skin_point", "skin_rest", "skin_facing"))
        if known is None or rest is None or facing is None:
            continue
        if normals is None:
            normals = np.empty(len(skin) * 3, np.float32)
            figure.data.vertex_normals.foreach_get("vector", normals)
            normals = normals.reshape(-1, 3)
        index = np.empty(len(known.data), np.int32)
        known.data.foreach_get("value", index)
        rest.data.foreach_set("vector", skin[index].astype(np.float32).ravel())
        facing.data.foreach_set("vector", normals[index].ravel())


@contextlib.contextmanager
def _undone(figure):
    """While this is open, the face is the one it was made with. Afterwards everything takes on the shape that is noted then."""
    if figure.as_pointer() in _open:
        yield
        return
    kept, before, ways = figure.get(TAG), shape_of(figure), {}
    old = {word: list(place) for word, place in figure[skeleton.LANDMARKS].items()}
    if kept is not None:
        ways = _move(figure, before, back=True)
        figure[skeleton.LANDMARKS] = json.loads(kept)["marks"]
    mark = figure.as_pointer()
    _open.add(mark)
    try:
        yield
    finally:
        _open.discard(mark)
        now = figure.get(TAG)
        if now is not None:
            shape = shape_of(figure)
            _move(figure, shape, back=False, known={key: way for key, way in ways.items()} if now == kept else None)
            figure[skeleton.LANDMARKS] = old if now == kept else _marks_there(json.loads(now)["marks"], shape, float(figure.get("aratasi_scale", 1.0)))


@contextlib.contextmanager
def as_made(figure):
    """While this is open, the face of the figure is the one it was made with. What is made meanwhile takes on its shape afterwards."""
    if TAG not in figure:
        yield
        return
    with _undone(figure):
        yield


def _marks_there(marks, shape, scale):
    return {word: [round(float(v), 4) for v in shape.there(np.array(place, float)[None] / scale)[0] * scale] for word, place in marks.items()}


# -----------------------------------------------------------------------------
# Where things are on the face a figure was made with

def _found_on(figure):
    """Every place of the photograph on the skin, as made: ``({name: place}, {name: places the edge may be at})``, for the side with x > 0."""
    scale = float(figure.get("aratasi_scale", 1.0))
    points = _read(figure) / scale
    skin = face._Skin(figure.data, points)
    head = points[points[:, 2] > 1.5]
    tree = skin.near((0, -0.02, 1.62), 0.2)

    def seen(at, way):
        """The first skin from outside."""
        at, way = Vector(at), Vector(way).normalized()
        hit = tree.ray_cast(at - way * 0.3, way)[0]
        return np.array(hit) if hit is not None else np.array(at)

    def front(x, z):
        return seen((x, -0.1, z), (0, 1, 0))
    middle = head[(np.abs(head[:, 0]) < 0.0035) & (head[:, 1] < -0.03)]

    def among(low, high):
        return middle[(middle[:, 2] > low) & (middle[:, 2] < high)]
    marks = {}
    tip = among(1.595, 1.618)
    marks["NOSE_TIP"] = tip[tip[:, 1].argmin()] * (0, 1, 1)
    base = among(1.586, 1.597)
    marks["NOSE_BASE"] = base[base[:, 1].argmax()] * (0, 1, 1)
    bridge = among(1.64, 1.66)
    marks["NOSE_BRIDGE"] = bridge[bridge[:, 1].argmax()] * (0, 1, 1)
    marks["LIP_TOP"], marks["LIP_LINE"], marks["LIP_BOTTOM"] = front(0, 1.5828), front(0, 1.5729), front(0, 1.5608)
    chin = among(1.522, 1.55)
    marks["CHIN_FRONT"] = chin[chin[:, 1].argmin()] * (0, 1, 1)
    marks["FOREHEAD"], marks["HAIRLINE"] = front(0, 1.69), front(0, 1.705)
    marks["HEAD_TOP"] = head[head[:, 2].argmax()] * (0, 1, 1)
    opening = face._opening(skin.near(_EYE, 0.034), Vector(_EYE), _BALL)
    if opening is None:
        raise ToolError("the eyes of {:s} are not where they were made, so its face cannot be compared with a picture".format(one_line(figure.name)))
    across, top, low = opening
    def on_ball(i, angle):
        out = math.sqrt(max(_BALL ** 2 - across[i] ** 2, 0.0))
        return _EYE + (across[i], -math.cos(math.radians(angle)) * out, math.sin(math.radians(angle)) * out)
    marks["EYE_INNER"], marks["EYE_OUTER"] = front(0.0183, 1.6399), front(0.0458, 1.6427)  # Where the lids meet.
    centre = int(np.abs(across - 0.0005).argmin())
    marks["EYE_TOP"], marks["EYE_BOTTOM"], marks["EYE"] = on_ball(centre, top[centre]), on_ball(centre, low[centre]), _EYE.copy()
    marks["BROW_INNER"], marks["BROW_TOP"], marks["BROW_OUTER"] = front(0.0125, 1.665), front(0.036, 1.6712), front(0.0495, 1.6675)
    wing = head[(head[:, 0] > 0) & (head[:, 0] < 0.024) & (head[:, 1] < -0.088) & (head[:, 2] > 1.597) & (head[:, 2] < 1.611)]
    marks["NOSE_SIDE"] = wing[wing[:, 0].argmax()]
    marks["MOUTH_CORNER"] = front(0.0243, 1.573)
    marks["CHEEK"] = front(0.04, 1.6)
    marks["TEMPLE"], marks["JAW_CORNER"] = seen((0.05, -0.03, 1.675), (-1, 0, 0)), seen((0.05, -0.012, 1.556), (-1, 0.15, 0))
    ear = head[(head[:, 0] > 0.0775) & (head[:, 1] > -0.02) & (head[:, 1] < 0.045) & (head[:, 2] > 1.58) & (head[:, 2] < 1.69)]
    if not len(ear):
        ear = np.array(((0.08, 0.018, 1.6655), (0.0775, 0.006, 1.5985)))
    marks["EAR"], marks["EAR_TOP"], marks["EAR_BOTTOM"] = ear.mean(axis=0), ear[ear[:, 2].argmax()], ear[ear[:, 2].argmin()]
    # Seen from the front, the face ends where its skin turns away. That is another point from every direction.
    under = among(1.505, 1.55)
    edges = {"CHIN": under[under[:, 1] < -0.07][::3] * (0, 1, 1)}
    for name, height in (("CHEEK_EDGE", 1.592), ("MOUTH_EDGE", 1.573), ("JAW_CORNER", 1.556)):
        ring = head[(np.abs(head[:, 2] - height) < 0.0016) & (head[:, 0] > 0.02) & (head[:, 0] < 0.069) & (head[:, 1] > -0.085) & (head[:, 1] < 0.02)]
        edges[name] = ring[:: max(len(ring) // 90, 1)]
        if name != "JAW_CORNER":
            marks[name] = ring[ring[:, 0].argmax()]
    marks["CHIN"] = edges["CHIN"][edges["CHIN"][:, 2].argmin()]
    return marks, edges


# -----------------------------------------------------------------------------
# From the photograph to the face

class _Solver:
    """
    Unknown are the places that carry the movement (as amounts of what is usual), the eyes, and for every photograph how the camera
    stood. Looked for is what agrees with the places in the photographs and is as usual as possible.
    """

    def __init__(self, marks, edges, photos, changes):
        self.marks, self.edges, self.photos, self.changes = marks, edges, photos, changes
        free, rows = [], []  # Which numbers there are, and where they go: (place among all, axis, sign).
        self.places = []
        for name in _HELD:
            self.places.append(marks[name] * (0, 1, 1))
            for axis in (1, 2):
                rows.append([(len(self.places) - 1, axis, 1.0)])
                free.append((name, axis))
        for name in _HELD_TWICE:
            self.places += [marks[name], marks[name] * _FLIP]
            for axis in range(3):
                rows.append([(len(self.places) - 2, axis, 1.0), (len(self.places) - 1, axis, -1.0 if axis == 0 else 1.0)])
                free.append((name, axis))
        still = [np.array(p) for p in _STILL] + [np.array(p) * _FLIP for p in _STILL if p[0]]
        self.places = np.array(self.places + still)
        self.free = {key: i for i, key in enumerate(free)}
        self.spread = np.zeros((len(self.places) * 3, len(rows)))
        for column, goes in enumerate(rows):
            for place, axis, sign in goes:
                self.spread[place * 3 + axis, column] = sign
        inner = np.linalg.inv(_kernel(self.places, self.places) + np.eye(len(self.places)) * 2e-3 * (_WIDE ** 2 + _FINE ** 2))
        precise = self.spread.T @ np.kron(inner, np.eye(3)) @ self.spread
        # Of a movement that is the same on both sides each side was counted.
        low = np.linalg.cholesky(precise * 0.5 + np.eye(len(rows)) * 1e-9)
        self.usual = np.linalg.inv(low).T  # Amounts of one are as frequent as anybody.
        self.many = len(rows)

    def amounts(self, moves):
        """The amounts that stand for a movement of the places."""
        found = np.linalg.lstsq(self.spread, np.asarray(moves).ravel(), rcond=None)[0]
        return np.concatenate([np.linalg.solve(self.usual, found), np.zeros(3)])

    def moves(self, amounts, changed=True):
        found = self.usual @ amounts[:self.many]
        for part, by in self.changes.items() if changed else ():
            for name, way in _CHANGES.get(part, {}).items():
                for axis in range(3):
                    if way[axis]:
                        found[self.free[name, axis]] += way[axis] * by * 0.001
        return (self.spread @ found).reshape(-1, 3)

    def shape(self, amounts, changed=True):
        size, tilt, open_ = 1 + 0.05 * amounts[self.many], 3.0 * amounts[self.many + 1], 1 + 0.12 * amounts[self.many + 2]
        if changed:
            size, tilt, open_ = size * (1 + self.changes.get('EYE_SIZE', 0) / 100), tilt + self.changes.get('EYE_TILT', 0), open_ * (1 + self.changes.get('EYE_OPEN', 0) / 100)
        return Shape(self.places, self.moves(amounts, changed), min(max(size, 0.8), 1.25), min(max(tilt, -12), 12), min(max(open_, 0.55), 1.25))

    @staticmethod
    def seen(points, camera, ratio):
        """Shares from the left and from the top. ``camera``: turned to the side, up and over, size, place, distance."""
        aside, up, over, size, x, y, far = camera
        turn = _turn(aside, up, over)
        p = (points - (0, -0.05, 1.62)) @ turn.T
        away = np.exp(far)
        big = np.exp(size) * away / np.maximum(away + p[:, 1], 0.05)
        return np.stack([x + big * p[:, 0], y - big * p[:, 2] * ratio], axis=1)

    def _points(self, shape, photo, camera, smile):
        """The places of one photograph on a face, as they are seen."""
        names = list(photo["places"])
        base, sides = [], []
        for name in names:
            side = -1.0 if name.startswith("LEFT_") else 1.0  # In the picture of somebody who looks at us, their right is on the left.
            side = side * photo["mirrored"]
            plain = name.partition("_")[2] if name.startswith(("LEFT_", "RIGHT_")) else name
            sides.append(side)
            if plain in self.edges:
                choice = self.edges[plain] * (side if plain != "CHIN" else 1.0, 1, 1)
                flat = self.seen(choice + shape.moves(choice), camera, photo["ratio"])
                best = flat[:, 1].argmax() if plain == "CHIN" else (flat[:, 0] * side).argmax()
                base.append(choice[best])
            else:
                base.append(self.marks[plain] * (side if plain in _TWO else 1.0, 1, 1))
        base = np.array(base)
        there = base + shape.moves(base)
        if smile:  # Corners of the mouth outwards, back and up, and the cheeks with them.
            for i, name in enumerate(names):
                if name.endswith("MOUTH_CORNER"):
                    there[i] += smile * np.array((sides[i] * 0.0064, 0.0034, 0.0064))
                elif name in {"LIP_TOP", "LIP_LINE"}:
                    there[i] += smile * np.array((0, 0.001, 0.0016))
                elif name in {"LIP_BOTTOM", "CHIN"} and photo["expression"] == 'LAUGHING':
                    there[i] += smile * np.array((0, 0.003, -0.009))
                elif name.endswith("EYE_BOTTOM"):
                    there[i, 2] += smile * 0.0012
        return self.seen(there, camera, photo["ratio"])

    def _misses(self, unknown, only_camera=None):
        """What is wrong with a guess, as numbers whose squares are to be small."""
        shape = self._shape_for(unknown, only_camera)
        found = [] if only_camera is not None else [unknown[:self.many + 3]]
        for i, photo in enumerate(self.photos):
            if only_camera is not None and only_camera != i:
                continue
            camera = unknown[:8] if only_camera is not None else unknown[self.many + 3 + i * 8:self.many + 11 + i * 8]
            smile = camera[7]
            at = self._points(shape, photo, camera[:7], smile)
            off = (at - photo["at"]) * (1, 1 / photo["ratio"]) / np.exp(camera[3])  # In metres on the face.
            far = np.linalg.norm(off, axis=1) / photo["exact"]
            # Beyond twice what is usual a place counts less and less: somebody may have pointed at something else.
            weight = np.where(far > 2, np.sqrt(np.maximum(4 * far - 4, 0)) / np.maximum(far, 1e-9), 1.0)
            found.append((off / photo["exact"][:, None] * weight[:, None]).ravel())
            usual = _SMILES[photo["expression"]]
            found.append(np.array((camera[1] / 0.35, camera[2] / 0.5, (camera[6] - math.log(1.1)) / 0.5, (smile - usual) / (0.3 if usual else 0.02))))
        return np.concatenate(found)

    def _shape_for(self, unknown, only_camera):
        return self.shape(np.zeros(self.many + 3) if only_camera is not None else unknown[:self.many + 3], changed=False)

    def _settle(self, unknown, rounds, only_camera=None):
        held, now = 1e-2, self._misses(unknown, only_camera)
        for _ in range(rounds):
            slope = np.empty((len(now), len(unknown)))
            for i in range(len(unknown)):
                step = np.zeros(len(unknown))
                step[i] = 1e-4
                slope[:, i] = (self._misses(unknown + step, only_camera) - now) / 1e-4
            square, down = slope.T @ slope, slope.T @ now
            better = False
            for _try in range(6):
                fresh = unknown - np.linalg.solve(square + held * np.diag(np.diag(square) + 1e-9), down)
                then = self._misses(fresh, only_camera)
                if np.isfinite(then).all() and then @ then < now @ now:
                    better = (now @ now - then @ then) > 1e-5 * (now @ now)
                    unknown, now, held = fresh, then, max(held * 0.3, 1e-7)
                    break
                held *= 6
            if not better:
                break
        return unknown, float(now @ now)

    def solve(self):
        cameras = []
        for i, photo in enumerate(self.photos):
            one_sided = {name.partition("_")[0] for name in photo["places"] if name.startswith(("LEFT_", "RIGHT_"))}
            best = None
            for mirrored in (1.0, -1.0) if len(one_sided) == 1 else (1.0,):  # In a profile nobody can say which eye it is.
                photo["mirrored"] = mirrored
                for aside in (0, -25, 25, -50, 50, -80, 80):
                    middle = photo["at"].mean(axis=0)
                    apart = np.ptp(photo["at"] * (1, 1 / photo["ratio"]), axis=0).max()
                    start = np.array((math.radians(aside), 0, 0, math.log(max(apart, 0.01) / 0.12), *middle, math.log(1.1), _SMILES[photo["expression"]]))
                    guess, cost = self._settle(start, 14, only_camera=i)
                    if best is None or cost < best[1]:
                        best = guess, cost, mirrored
            photo["mirrored"] = best[2]
            cameras.append(best[0])
        unknown, _cost = self._settle(np.concatenate([np.zeros(self.many + 3), *cameras]), 14)
        amounts = unknown[:self.many + 3]
        for i, photo in enumerate(self.photos):
            photo["camera"] = unknown[self.many + 3 + i * 8:self.many + 11 + i * 8]
            shape = self.shape(amounts, changed=False)
            photo["now"] = self._points(shape, photo, photo["camera"][:7], photo["camera"][7])
            photo["off"] = np.linalg.norm((photo["now"] - photo["at"]) * (1, 1 / photo["ratio"]), axis=1) / np.exp(photo["camera"][3])
        return amounts


def _turn(aside, up, over):
    """The head as the camera sees it: turned to a side, nodding, tilted."""
    a, b, c = (math.cos(v) for v in (aside, up, over))
    p, q, r = (math.sin(v) for v in (aside, up, over))
    first = np.array(((a, -p, 0), (p, a, 0), (0, 0, 1)))
    then = np.array(((1, 0, 0), (0, b, -q), (0, q, b)))
    last = np.array(((c, 0, r), (0, 1, 0), (-r, 0, c)))
    return last @ then @ first


# -----------------------------------------------------------------------------
# What a photograph shows besides

def _hex(color):
    return "#{:02X}{:02X}{:02X}".format(*(int(round(min(max(float(v), 0), 1) * 255)) for v in color[:3]))


def _colours(rows, photo):
    """The colour of the skin, of the iris and of the hair in the photograph, as written with #."""
    at, high, wide = dict(zip(photo["places"], photo["at"])), rows.shape[0], rows.shape[1]
    big = float(np.exp(photo["camera"][3])) * wide  # Pixels for a metre on the face.

    def around(place, metres, ring=0.0):
        x, y, reach = place[0] * wide, place[1] * high, max(metres * big, 1.0)
        a, b = max(int(y - reach), 0), max(int(x - reach), 0)
        part = rows[a:int(y + reach) + 1, b:int(x + reach) + 1, :3]
        if not part.size:
            return None
        far = np.hypot(np.arange(part.shape[1])[None] + b - x, np.arange(part.shape[0])[:, None] + a - y)
        some = part[(far <= reach) & (far >= ring * big)]
        return some if len(some) else None
    said = []
    skin = []
    for side in ("LEFT_", "RIGHT_"):
        if side + "EYE" in at and side + "MOUTH_CORNER" in at:
            some = around(at[side + "EYE"] * 0.45 + at[side + "MOUTH_CORNER"] * 0.55, 0.009)
            if some is not None:
                skin.append(some)
    if skin:
        some = np.concatenate(skin)
        said.append("the skin of the cheeks {:s}".format(_hex(np.median(some, axis=0))))
    iris = [some for side in ("LEFT_", "RIGHT_") if side + "EYE" in at and (some := around(at[side + "EYE"], 0.0048, 0.0026)) is not None and len(some) > 6]
    if iris:
        some = np.concatenate(iris)
        bright = some.sum(axis=1)
        said.append("the iris about {:s}".format(_hex(np.median(some[bright <= np.quantile(bright, 0.6)], axis=0))))
    if "HAIRLINE" in at and "CHIN" in at:
        way = at["HAIRLINE"] - at["CHIN"]
        some = around(at["HAIRLINE"] + way * 0.09, 0.009)
        if some is not None:
            said.append("just above the hairline {:s}".format(_hex(np.median(some, axis=0))))
    return "In the light of the photograph, " + ", ".join(said) + "; what is in shade there is lighter in truth" if said else ""


def _side_by_side(figure, rows, photo):
    """The photograph and the figure, seen from the same place, with what was pointed at on both."""
    from . import views
    at, now, ratio = photo["at"], photo["now"], photo["ratio"]
    low, top = np.minimum(at, now).min(axis=0), np.maximum(at, now).max(axis=0)
    middle, half = (low + top) / 2, max((top - low)[0], (top - low)[1] / ratio) * 0.72
    left, right, upper, lower = middle[0] - half, middle[0] + half, middle[1] - half * ratio, middle[1] + half * ratio
    side = 620
    cut = views.cut_out(rows, (left, upper, right, lower), side, side)
    aside, up, over, size, x, y, far = photo["camera"][:7]
    scale = float(figure.get("aratasi_scale", 1.0))
    turn, away = _turn(aside, up, over), math.exp(far)
    with views._kept() as camera:
        data = camera.data
        data.type, data.sensor_fit, data.sensor_width = 'PERSP', 'HORIZONTAL', 36.0
        focal = math.exp(size) * away / (right - left)
        data.lens = min(max(focal * 36.0, 1.0), 5000.0)
        data.shift_x, data.shift_y = -((x - left) / (right - left) - 0.5), (y - upper) / (lower - upper) - 0.5
        # Looking along +Y with X to the right: that is the camera's own space turned by a right angle.
        to_head = np.eye(4)
        to_head[:3, :3] = turn.T
        to_head[:3, 3] = np.array((0, -0.05, 1.62)) + turn.T @ np.array((0, -away, 0))
        to_head[:3, 3] *= scale
        looks = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))
        camera.matrix_world = figure.matrix_world @ Matrix(to_head.tolist()) @ looks
        data.clip_start, data.clip_end = away * scale * 0.05, away * scale * 20
        belongs = {figure, *figure.children_recursive} | (set(skeleton.of(figure).children_recursive) if skeleton.of(figure) is not None else set())
        hidden = [obj for obj in bpy.context.scene.objects if obj not in belongs and not obj.hide_render]
        try:
            for obj in hidden:
                obj.hide_render = True
            bpy.context.scene.camera = camera
            with views._even_light() as lamp:
                bpy.context.view_layer.update()
                lamp.matrix_world = camera.matrix_world @ Euler((-0.6, -0.5, 0.0)).to_matrix().to_4x4()
                shot = views.pixels(views._taken(views.os.path.join(bpy.app.tempdir, "assistant_face.png"), 'BLENDER_EEVEE', side, side))
        finally:
            for obj in hidden:
                obj.hide_render = False
    shot = shot[:, :, :3] if shot.shape[2] >= 3 else np.repeat(shot[:, :, :1], 3, axis=2)
    both = np.ones((side, side * 2 + 8, 4), np.float32)
    both[:, :side, :3], both[:, side + 8:, :3] = cut, shot
    span = np.array((right - left, lower - upper))
    for start, places, color in ((0, at, (0.1, 1.0, 0.2)), (0, now, (1.0, 0.15, 0.1)), (side + 8, now, (1.0, 0.15, 0.1))):
        for place in places:
            px, py = ((place - (left, upper)) / span * side).astype(int)
            if 3 <= px < side - 3 and 3 <= py < side - 3:
                both[py, start + px - 3:start + px + 4, :3] = color
                both[py - 3:py + 4, start + px, :3] = color
    return views.encoded(both, "assistant_face_pair.png")


# -----------------------------------------------------------------------------
# The tool

def _some(figure):
    """Some points of the front of the head, to see whether the skin stays whole."""
    points = _read(figure) / float(figure.get("aratasi_scale", 1.0))
    points = points[(points[:, 2] > _LOW) & (points[:, 1] < 0.03)]
    return points[:: max(len(points) // 6000, 1)]


def _least_room(shape, points):
    """The least that is left of any small piece of the skin: 1 is as it was, and below 0 it is turned inside out."""
    step, at = 2e-4, shape.moves(points)
    slope = np.stack([(shape.moves(points + np.eye(3)[axis] * step) - at) / step for axis in range(3)], axis=2) + np.eye(3)
    return float(np.linalg.det(slope).min())


def _solved(marks, edges, photos, changes, kept, title, some):
    """The face that agrees best with all photographs and changes: ``(amounts, its shape, the photograph asked about, all of them, how far off)``."""
    ready = []
    for name, told in photos.items():
        names = [part for part in told["places"] if part in PLACES]
        exact = np.array([0.0018 * (_ONE[part] if part in _ONE else _TWO[part.partition("_")[2]]) for part in names])
        ready.append({"title": name, "places": names, "at": np.array([told["places"][part] for part in names], float), "ratio": told["ratio"], "expression": told["expression"],
                      "mirrored": 1.0, "exact": exact})
    solver = _Solver(marks, edges, ready, changes)
    amounts = solver.solve() if title and ready else np.array(kept["amounts"]) if kept else np.zeros(solver.many + 3)
    mine, off = None, 0.0
    if title:
        mine = next(photo for photo in ready if photo["title"] == title)
        off = float(np.sqrt((mine["off"] ** 2).mean())) * 1000
        if off > 9:
            raise ToolError("these places do not belong to one face: they are {:.0f} mm off on average. LEFT and RIGHT are sides of the picture, and at is [from the left, from the top]. "
                            "Look at the face again, large and with rulers: look, view REFERENCE, region".format(off))
    shape = solver.shape(amounts)
    moves = solver.moves(amounts)
    moves *= np.minimum(1.0, _FARTHEST / np.maximum(np.linalg.norm(moves, axis=1), 1e-9))[:, None]
    for _ in range(8):  # So far that nothing folds over.
        shape = Shape(np.round(solver.places, 6), np.round(moves, 7), round(shape.size, 5), round(shape.tilt, 4), round(shape.open, 5))
        if _least_room(shape, some) > 0.25:
            break
        moves, shape = moves * 0.88, Shape(solver.places, moves, 1 + (shape.size - 1) * 0.88, shape.tilt * 0.88, 1 + (shape.open - 1) * 0.88)
    return amounts, shape, mine, ready, off


def _measures(marks, shape):
    """What a face measures, in millimetres, for the height of the figure."""
    at = {name: place + shape.moves(place[None])[0] if shape is not None else place for name, place in marks.items()}

    def wide(name):
        return 2000 * at[name][0]

    def far(a, b):
        return 1000 * float(np.linalg.norm(at[a] - at[b]))
    return {"between the pupils": wide("EYE"), "nose long": far("NOSE_BRIDGE", "NOSE_BASE"), "nose wide": wide("NOSE_SIDE"), "nose out": 1000 * (at["NOSE_BASE"][1] - at["NOSE_TIP"][1]),
            "mouth wide": wide("MOUTH_CORNER"), "lips high": far("LIP_TOP", "LIP_BOTTOM"), "face wide at the cheeks": wide("CHEEK_EDGE"), "jaw wide": wide("JAW_CORNER"),
            "nose to chin": 1000 * (at["NOSE_BASE"][2] - at["CHIN"][2]), "eye wide": far("EYE_INNER", "EYE_OUTER"), "eye open": far("EYE_TOP", "EYE_BOTTOM")}


def _figure(name):
    obj = find(name)
    figure = obj if skeleton.LANDMARKS in obj else skeleton.body(obj) if obj.type == 'ARMATURE' else obj.parent if obj.parent is not None and skeleton.LANDMARKS in obj.parent else None
    if figure is None:
        raise ToolError("{:s} is no figure of add_person. Only those know where their face is".format(one_line(obj.name)))
    return figure


def shape_face(args):
    """The tool ``shape_face``."""
    from . import attach, views, years
    figure = _figure(args["name"])
    kind = args["kind"]
    if kind == 'CHANGE' and args.get("change"):
        # Folds, bags and jowls are no proportions: they are made on the skin itself, before or after the rest.
        single = [item for item in args["change"] if item["part"] in years.FEATURES]
        if single:
            others = [item for item in args["change"] if item["part"] not in years.FEATURES]
            said = shape_face({**args, "change": others}) + ". " if others else ""
            return said + years.features(args["name"], single) + ". These are taken back by the opposite number or by undo, not by AS_MADE"
    kept = _kept(figure)
    scale = float(figure.get("aratasi_scale", 1.0))
    if kind == 'AS_MADE':
        first = figure.get(_BORN)
        if kept is None or first == figure[TAG]:
            raise ToolError("the face of {:s} is as it was made".format(one_line(figure.name)))
        shape = shape_of(figure)
        with _undone(figure):
            if first is None:
                del figure[TAG]
            else:
                figure[TAG] = first
        fresh = shape_of(figure)
        details.go_along(figure, lambda places: (fresh.there(shape.back(places / scale)) if fresh is not None else shape.back(places / scale)) * scale)
        return "the face of {:s} is again the one it was made with".format(one_line(figure.name))
    photos, changes = dict(kept["photos"]) if kept else {}, dict(kept["changes"]) if kept else {}
    path = ""
    if kind == 'FROM_PHOTO':
        path = attach.path_of(args.get("reference"), 'PICTURE')
        title = one_line(views.os.path.basename(path))
        rows = views.pixels(path, 2400)
        rows = rows[:, :, :3] if rows.shape[2] >= 3 else np.repeat(rows[:, :, :1], 3, axis=2)
        told = photos.get(title, {"places": {}, "expression": 'NEUTRAL'})
        for item in args.get("places") or ():
            spot = [float(v) for v in item["at"]]
            if len(spot) != 2 or not all(-0.2 <= v <= 1.2 for v in spot):
                raise ToolError("{:s}: at is [from the left, from the top] as shares of the picture from 0 to 1".format(item["part"]))
            told["places"][item["part"]] = spot
        for part in args.get("forget") or ():
            told["places"].pop(part, None)
        if "expression" in args:
            told["expression"] = args["expression"]
        many = len(told["places"])
        if many < 7:
            raise ToolError("{:d} place{:s} are too few to tell a face. Look at the face large (look, view REFERENCE, region [left, top, right, bottom] around it, which shows rulers), "
                            "and give at least the eyes, the tip and sides of the nose, the corners of the mouth and the chin".format(many, "" if many == 1 else "s"))
        told["ratio"] = rows.shape[1] / rows.shape[0]
        photos[title] = told
    elif kind == 'CHANGE':
        if not args.get("change"):
            raise ToolError("give change: a list of part and by, in millimetres")
        for item in args["change"]:
            most = 25.0 if item["part"] in _OF_EYE else 15.0
            changes[item["part"]] = min(max(changes.get(item["part"], 0.0) + float(item["by"]), -most), most)
    old = shape_of(figure)
    with _undone(figure):
        marks, edges = _found_on(figure)
        amounts, shape, mine, ready, off = _solved(marks, edges, photos, changes, kept, title if kind == 'FROM_PHOTO' else None, _some(figure))
        plain = {word: list(place) for word, place in figure[skeleton.LANDMARKS].items()}
        _told(figure, shape, amounts, photos, changes, plain)
    details.go_along(figure, lambda places: shape.there((old.back(places / scale) if old is not None else places / scale)) * scale)
    before = _measures(marks, old)
    now = _measures(marks, shape)
    changed = ["{:s} {:.1f} mm{:s}".format(word, value * scale, " (was {:.1f})".format(before[word] * scale) if abs(value - before[word]) >= 0.1 else "") for word, value in now.items()]
    text = "The face of {:s} now measures: {:s}".format(one_line(figure.name), ", ".join(changed))
    here = {word: [round(v, 4) for v in figure.matrix_world @ Vector(place)] for word, place in figure[skeleton.LANDMARKS].items()
            if word in {"eye", "tip of the nose", "corner of the mouth", "chin", "middle of the brow"}}
    text += ". Its landmarks are now at " + ", ".join("{:s} {!s}".format(word, place) for word, place in here.items())
    if kind != 'FROM_PHOTO':
        return text
    aside = math.degrees(mine["camera"][0])
    text = "{:s}: {:d} places, which the figure now meets to {:.1f} mm on average; the head is {:s} there. {:s}".format(
        title, len(mine["places"]), off, "seen from the front" if abs(aside) < 8 else "turned by {:.0f} degrees{:s}".format(abs(aside), ", a profile" if abs(aside) > 70 else ""), text)
    worst = [(o, n) for o, n in sorted(zip(mine["off"] * 1000, mine["places"]), reverse=True) if o > 4.5][:5]
    if worst:
        text += ". LOOK AGAIN at " + ", ".join("{:s} ({:.0f} mm off)".format(n, o) for o, n in worst) + ": give them once more, or forget them"
    if len(ready) == 1:
        text += ". One picture {:s}. A second one from {:s} would tell that".format(
            *(("does not tell how far nose, chin and brow stand out, so those are as usual", "the side") if abs(aside) < 35 else ("from the side tells nothing about widths, so those are as usual", "the front")))
    colours = _colours(rows, mine)
    if colours:
        text += ". " + colours
    text += ". In the picture: left the photograph with the places given (green) and where they are on the figure (red), right the figure from the same place. This is alike in proportions, not a portrait: " \
        "go on with skin, hair and sculpt"
    return text, _side_by_side(figure, rows, mine)
