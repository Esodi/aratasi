# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The body every person starts from.

The net, its shapes and the painted weights come from MakeHuman (CC0 1.0) and are packed by ``aratasi/tools/human_base.py``. Here a person
of any age, build and origin is made from them, each with a face of their own, standing with the arms a little away from the body.

Lids, lips, hair, skin and the bones of the face look for their places where every figure of aratasi has them. So the usual face is laid
exactly there, and what is different about this one person is told apart: by how much its eyes, nose, mouth and chin lie elsewhere is
given back as movements of these places (likeness.py takes them over), everything finer is already in the skin.

This module only counts: numbers in, numbers out, in metres for a height of about 1.75 m, looking along -Y. person.py makes the objects.
"""

import functools
import math
import pathlib

import numpy as np

_FILE = pathlib.Path(__file__).resolve().parents[1] / "assets" / "human" / "body.npz"
_FLIP = np.array((-1.0, 1.0, 1.0))
LIPS = "aratasi_lips"  # On the points of the skin: how red the lips are there.
NET = "aratasi_net"  # On a figure: how many points its skin was made with. While it has as many, they are the ones of this net.
EYE, BALL = np.array((0.032, -0.0685, 1.6415)), 0.0125  # As in face.py.
_LINE, _CORNER, _WIDE = 1.5729, -0.0875, 0.0243  # Where the lips meet and how far they reach to the side.
_INNER, _OUTER, _OPEN = np.array((-0.0120, -0.0090, -0.0015)), np.array((0.0123, -0.0050, 0.0008)), (0.0064, 0.0046)  # The corners of the lids from the middle of the ball, and how far these open.
_REACH = 0.017  # As far from the edge of the lids something still goes along with them.
_BACK = 0.045  # How far the body stands behind where the net has it, so that it stands over the middle.
BUILDS = {'SLIM': (0.42, 0.24), 'AVERAGE': (0.5, 0.5), 'MUSCULAR': (0.92, 0.55), 'HEAVY': (0.42, 1.0)}  # Muscle and weight, from 0 to 1.
ORIGINS = {'AFRICAN': (1.0, 0.0, 0.0), 'EAST_ASIAN': (0.0, 1.0, 0.0), 'EUROPEAN': (0.0, 0.0, 1.0), 'MIXED': (1 / 3, 1 / 3, 1 / 3)}
_NOSE = {ORIGINS['AFRICAN']: 1.3, ORIGINS['EAST_ASIAN']: 0.9, ORIGINS['EUROPEAN']: 0.4, ORIGINS['MIXED']: 1.4}  # The noses of the net are a little flat, compared with measured ones.
_NETS = ("african", "asian", "caucasian")

# What makes one face different from the next: a shape for less, one for more, and how strongly it usually differs.
_TRAITS = (
    ("nose-scale-horiz-decr", "nose-scale-horiz-incr", 0.35), ("nose-scale-vert-decr", "nose-scale-vert-incr", 0.3), ("nose-scale-depth-decr", "nose-scale-depth-incr", 0.3),
    ("nose-hump-decr", "nose-hump-incr", 0.35), ("nose-curve-concave", "nose-curve-convex", 0.3), ("nose-point-down", "nose-point-up", 0.3),
    ("nose-point-width-decr", "nose-point-width-incr", 0.4), ("nose-width1-decr", "nose-width1-incr", 0.35), ("nose-width2-decr", "nose-width2-incr", 0.35),
    ("nose-width3-decr", "nose-width3-incr", 0.35), ("nose-flaring-decr", "nose-flaring-incr", 0.35), ("nose-base-down", "nose-base-up", 0.25),
    ("nose-volume-decr", "nose-volume-incr", 0.25), ("nose-septumangle-decr", "nose-septumangle-incr", 0.3), ("nose-greek-decr", "nose-greek-incr", 0.2),
    ("mouth-scale-horiz-decr", "mouth-scale-horiz-incr", 0.35), ("mouth-upperlip-height-decr", "mouth-upperlip-height-incr", 0.35),
    ("mouth-lowerlip-height-decr", "mouth-lowerlip-height-incr", 0.35), ("mouth-upperlip-volume-decr", "mouth-upperlip-volume-incr", 0.35),
    ("mouth-lowerlip-volume-decr", "mouth-lowerlip-volume-incr", 0.35), ("mouth-cupidsbow-decr", "mouth-cupidsbow-incr", 0.4), ("mouth-angles-down", "mouth-angles-up", 0.25),
    ("mouth-philtrum-volume-decr", "mouth-philtrum-volume-incr", 0.35), ("mouth-trans-down", "mouth-trans-up", 0.2), ("mouth-laugh-lines-in", "mouth-laugh-lines-out", 0.25),
    ("chin-height-decr", "chin-height-incr", 0.2), ("chin-width-decr", "chin-width-incr", 0.35), ("chin-prominent-decr", "chin-prominent-incr", 0.35),
    ("chin-prognathism-decr", "chin-prognathism-incr", 0.2), ("chin-bones-decr", "chin-bones-incr", 0.35), ("chin-jaw-drop-decr", "chin-jaw-drop-incr", 0.25),
    ("chin-cleft-decr", "chin-cleft-incr", 0.2), ("cheek-bones-decr", "cheek-bones-incr", 0.4), ("cheek-volume-decr", "cheek-volume-incr", 0.35),
    ("cheek-inner-decr", "cheek-inner-incr", 0.3), ("cheek-trans-down", "cheek-trans-up", 0.3), ("forehead-scale-vert-decr", "forehead-scale-vert-incr", 0.11),
    ("forehead-nubian-decr", "forehead-nubian-incr", 0.06), ("forehead-temple-decr", "forehead-temple-incr", 0.3), ("forehead-trans-backward", "forehead-trans-forward", 0.25),
    ("eyebrows-trans-down", "eyebrows-trans-up", 0.3), ("eyebrows-trans-backward", "eyebrows-trans-forward", 0.3), ("eyebrows-angle-down", "eyebrows-angle-up", 0.3),
    ("eye-corner1-down", "eye-corner1-up", 0.25), ("eye-corner2-down", "eye-corner2-up", 0.3), ("eye-eyefold-down", "eye-eyefold-up", 0.3),
    ("eye-eyefold-concave", "eye-eyefold-convex", 0.3), ("eye-height2-decr", "eye-height2-incr", 0.2), ("eye-trans-in", "eye-trans-out", 0.25), ("eye-bag-decr", "eye-bag-incr", 0.2),
    ("head-scale-horiz-decr", "head-scale-horiz-incr", 0.25), ("head-scale-depth-decr", "head-scale-depth-incr", 0.2), ("head-fat-decr", "head-fat-incr", 0.25),
    ("ear-scale-decr", "ear-scale-incr", 0.3), ("ear-wing-decr", "ear-wing-incr", 0.35), ("ear-lobe-decr", "ear-lobe-incr", 0.4), ("ear-flap-decr", "ear-flap-incr", 0.3),
    ("neck-scale-horiz-decr", "neck-scale-horiz-incr", 0.2))
_OUTLINES = ("head-oval", "head-round", "head-rectangular", "head-square", "head-triangular", "head-invertedtriangular", "head-diamond")


def _smooth(p):
    p = np.clip(p, 0.0, 1.0)
    return p * p * (3 - 2 * p)


class _Pack:
    """What is in the file."""

    def __init__(self):
        with np.load(_FILE, allow_pickle=False) as kept:
            for key in kept.files:
                setattr(self, key, kept[key])
        self.shapes = {str(name): i for i, name in enumerate(self.shapes)}
        self.points = self.points.astype(float)
        self.skin = len(self.points) - len(self.joints) - 6  # What follows are joints, the eye, and the six outermost points of its ball.
        self.joint = {str(name): self.skin + i for i, name in enumerate(self.joints)}
        self.bones = [str(name) for name in self.bones]
        self.ends = np.cumsum(self.many.astype(int))
        self.faces = [face.tolist() for face in np.split(self.corner.astype(int), self.ends[:-1])]
        self.table = np.zeros((self.skin, len(self.bones)), np.float32)
        self.table[self.held_point, self.held_bone] = self.held
        self.table /= np.maximum(self.table.sum(axis=1, keepdims=True), 1e-9)
        a, b = self.corner.astype(int), np.concatenate([np.roll(face, -1) for face in self.faces])
        self.edges = np.unique(np.sort(np.stack([a, b], axis=1), axis=1), axis=0)
        order = np.lexsort(np.round(self.points[:self.skin] * (1, 1, 1), 5).T)
        mirrored = np.lexsort(np.round(self.points[:self.skin] * _FLIP, 5).T)
        self.other = np.empty(self.skin, int)  # The same point on the other side.
        self.other[order] = mirrored

    def add(self, points, name, share):
        """Add a share of a shape."""
        if abs(share) < 1e-6:
            return
        number = self.shapes[name]
        some = slice(self.shape_start[number], self.shape_start[number + 1])
        points[self.shape_point[some]] += self.shape_move[some].astype(float) * (float(self.shape_size[number]) / 32767 * share)

    def of(self, words):
        """How much each point is held by the bones whose names begin with one of ``words``."""
        return self.table[:, [i for i, name in enumerate(self.bones) if name.startswith(words)]].sum(axis=1)[:, None]

    def even(self, points, some, rounds):
        """Take the small forms out of a place: ``some`` says where, from 0 to 1."""
        many = np.bincount(self.edges.ravel(), minlength=self.skin)[:, None]
        for _ in range(rounds):
            total = np.zeros((self.skin, 3))
            np.add.at(total, self.edges[:, 0], points[self.edges[:, 1]])
            np.add.at(total, self.edges[:, 1], points[self.edges[:, 0]])
            points[:self.skin] += (total / many - points[:self.skin]) * some[:, None] * 0.7


@functools.lru_cache(maxsize=1)
def pack():
    return _Pack()


# -----------------------------------------------------------------------------
# One person

def _shares(least, middle, most, at):
    """Between three shapes: ``at`` runs from 0 to 1."""
    return ((least, max(0.0, 1 - 2 * at)), (middle, 1 - abs(2 * at - 1)), (most, max(0.0, 2 * at - 1)))


def _raw(woman, age, muscle, weight, origin):
    """The net as MakeHuman has it."""
    kept, sex = pack(), "female" if woman else "male"
    points = kept.points.copy()
    old = min(max((age - 25) / 65, 0.0), 1.0)
    for when, part in (("young", 1 - old), ("old", old)):
        for net, share in zip(_NETS, origin):
            kept.add(points, "{:s}-{:s}-{:s}".format(net, sex, when), part * share)
        for first, one in _shares("minmuscle", "averagemuscle", "maxmuscle", muscle):
            for second, two in _shares("minweight", "averageweight", "maxweight", weight):
                kept.add(points, "universal-{:s}-{:s}-{:s}-{:s}".format(sex, when, first, second), part * one * two)
    kept.add(points, "nose-scale-depth-incr", _NOSE[origin] * (0.7 if woman else 1.0))
    return points


def _traits(points, seed, strength=1.0):
    """A face of its own. The same number always gives the same face."""
    chance, kept = np.random.default_rng(seed), pack()
    before = points.copy()
    for less, more, usual in _TRAITS:
        by = float(np.clip(chance.normal(0, usual), -1.8 * usual, 1.8 * usual)) * strength
        kept.add(points, more if by > 0 else less, abs(by))
    first, second = chance.choice(len(_OUTLINES), 2, replace=False)
    kept.add(points, _OUTLINES[first], float(chance.uniform(0.06, 0.3)) * strength)
    kept.add(points, _OUTLINES[second], float(chance.uniform(0.0, 0.15)) * strength)
    # No face has two equal sides: a little of what was done is more on one side than on the other.
    uneven = float(chance.uniform(0.05, 0.13)) * (1 if chance.random() < 0.5 else -1) * strength
    far = points[:kept.skin] - before[:kept.skin]
    points[:kept.skin] = before[:kept.skin] + far * (1 + uneven * np.tanh(before[:kept.skin, :1] / 0.02))


def _between(a, b):
    """The smallest turn that takes direction a to direction b."""
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    axis, cos = np.cross(a, b), float(a @ b)
    cross = np.array(((0, -axis[2], axis[1]), (axis[2], 0, -axis[0]), (-axis[1], axis[0], 0)))
    return np.eye(3) + cross + cross @ cross / (1 + cos)


def _about(axis, angle):
    x, y, z = axis / np.linalg.norm(axis)
    cos, sin = math.cos(angle), math.sin(angle)
    return np.eye(3) * cos + sin * np.array(((0, -z, y), (z, 0, -x), (-y, x, 0))) + (1 - cos) * np.outer((x, y, z), (x, y, z))


_UPPER = (math.sin(math.radians(32)), 0.02, -math.cos(math.radians(32)))
_FORE = (math.sin(math.radians(27)), -0.12, -math.cos(math.radians(27)))
_HAND = (0.186, -0.133, -0.974)


def _stand(points):
    """From the pose of the net to ours: arms closer to the body, thumbs to the front, feet under the hips."""
    kept = pack()
    points[:, 2] -= points[:kept.skin, 2].min()
    points *= 1.75 / points[:kept.skin, 2].max()
    at = {name: points[i].copy() for name, i in kept.joint.items()}
    turns = {}  # Bones of the left side: which way they turn, and about which place before and after.

    def chain(names, first, start):
        """Each bone is turned as told and hangs on the end of the one before."""
        place = start
        for bones, turn, joint, end in names:
            turns[bones] = turn, at[joint], place
            place = place + turn @ (at[end] - at[joint])
        return place
    upper = _between(at["elbow"] - at["shoulder"], np.array(_UPPER))
    fore = _between(upper @ (at["wrist"] - at["elbow"]), np.array(_FORE)) @ upper
    hand = _between(fore @ (at["finger 3-4"] - at["wrist"]), np.array(_HAND)) @ fore
    along = np.array(_HAND) / np.linalg.norm(_HAND)
    across = hand @ (at["finger 2-1"] - at["finger 5-1"])
    across -= along * (across @ along)
    wanted = np.array((-0.12, -1.0, 0.0)) - along * (np.array((-0.12, -1.0, 0.0)) @ along)
    twist = math.atan2(float(np.cross(across, wanted) @ along), float(across @ wanted))
    hand = _about(along, twist) @ hand
    lower = _about(np.array(_FORE), twist * 0.55) @ fore
    wrist = chain([(("upperarm",), upper, "shoulder", "elbow"), (("lowerarm01",), _about(np.array(_FORE), twist * 0.15) @ fore, "elbow", "wrist")], None, at["shoulder"])
    turns["lowerarm02",] = lower, at["wrist"], wrist
    turns["wrist", "metacarpal", "finger"] = hand, at["wrist"], wrist
    # The legs turn to the side only, the feet stay flat on the ground.
    knee, ankle = 0.098, 0.103
    for _ in range(12):
        moved = {}
        thigh = at["knee"] - at["hip"]
        leg = _about(np.array((0.0, 1.0, 0.0)), math.atan2(thigh[0], -thigh[2]) - math.atan2(knee - at["hip"][0], -thigh[2]))
        kneed = at["hip"] + leg @ thigh
        shin = at["ankle"] - at["knee"]
        low = _about(np.array((0.0, 1.0, 0.0)), math.atan2(shin[0], -shin[2]) - math.atan2(ankle - kneed[0], -shin[2]))
        ankled = kneed + low @ shin
        moved["upperleg",] = leg, at["hip"], at["hip"]
        moved["lowerleg",] = low, at["knee"], kneed
        moved["foot", "toe"] = np.eye(3), at["ankle"], ankled
        found = _held(kept, points, {**turns, **moved})
        inner = found[:kept.skin][(kept.table[:, [i for i, name in enumerate(kept.bones) if name.startswith(("upperleg", "lowerleg")) and name.endswith(".L")]].sum(axis=1) > 0.75)]
        room = float(inner[:, 0].min())
        if room > 0.0035:  # The legs do not touch.
            break
        knee, ankle = knee + 0.006, ankle + 0.006
    points[:kept.skin] = found[:kept.skin]
    for name, i in kept.joint.items():
        for bones, (turn, before, after) in {**turns, **moved}.items():
            if name in _HANGS[bones[0]] or (bones[0] == "wrist" and name.startswith("finger")):
                points[i] = after + turn @ (at[name] - before)


_HANGS = {"upperarm": ("elbow",), "lowerarm01": ("wrist",), "lowerarm02": (), "wrist": (), "upperleg": ("knee",), "lowerleg": ("ankle",), "foot": ("ball", "toe")}


def _held(kept, points, turns):
    """The skin when the bones have turned."""
    skin = points[:kept.skin]
    found = np.zeros_like(skin)
    left = np.ones(kept.skin)
    for bones, (turn, before, after) in turns.items():
        for side, flip in ((".L", np.ones(3)), (".R", _FLIP)):
            share = kept.table[:, [i for i, name in enumerate(kept.bones) if name.startswith(bones) and name.endswith(side)]].sum(axis=1)
            some = np.flatnonzero(share > 0)
            there = ((skin[some] * flip - before) @ turn.T + after) * flip
            found[some] += there * share[some, None]
            left[some] -= share[some]
    return found + skin * np.clip(left, 0, 1)[:, None]


def _placed(points):
    """Feet on the ground, eyes at their height, the head over the middle. Returns how large the ball of the eye is in the net."""
    kept = pack()
    points[:, 2] -= points[:kept.skin, 2].min()
    eye = kept.joint["eye"]
    points *= EYE[2] / points[eye, 2]
    head = _smooth((points[:, 2] - 1.4) / 0.13)
    points[:, 1] += _BACK + (EYE[1] - points[eye, 1] - _BACK) * head
    outermost = points[-6:]
    return float(np.linalg.norm(outermost[3:] - outermost[:3], axis=1).mean() / 2)


def _kernel(a, b):
    return np.sqrt(((a[:, None] - b[None]) ** 2).sum(axis=2) + 0.006 ** 2)


def _carried(places, goes, points):
    """A smooth movement of everything that takes ``places`` exactly as far as told."""
    many = len(places)
    flat = np.concatenate([np.ones((many, 1)), places], axis=1)
    table = np.block([[_kernel(places, places), flat], [flat.T, np.zeros((4, 4))]])
    weights = np.linalg.solve(table, np.concatenate([goes, np.zeros((4, 3))]))
    return _kernel(points, places) @ weights[:many] + np.concatenate([np.ones((len(points), 1)), points], axis=1) @ weights[many:]


@functools.lru_cache(maxsize=2)
def _usual(woman):
    """
    The usual man or woman, and the movement that lays the face where aratasi looks for it: the lids on the ball, the lips on their
    line, the ears at their height.
    """
    kept = pack()
    points = _raw(woman, 25, 0.5, 0.5, ORIGINS['MIXED'])
    _stand(points)
    ball = _placed(points)
    eye, places, goes = points[kept.joint["eye"]], [], []
    for side in (np.ones(3), _FLIP):
        far = np.array([(0, 0, 0), (-0.02, -0.012, 0.024), (0.004, -0.014, 0.027), (0.026, 0.0, 0.02), (0.03, 0.006, -0.004), (0.018, -0.008, -0.024), (-0.012, -0.018, -0.026), (-0.018, -0.014, 0.0)])
        places.append((eye + far) * side)
        goes.append(np.tile((EYE - eye) * side, (len(far), 1)))
    lips, height = _lips(points)
    there = lips.copy()
    there[:, 0] *= _WIDE / np.abs(lips[:, 0]).max()
    there[:, 1] += _CORNER - lips[np.abs(lips[:, 0]).argmax(), 1]
    line = float(height[np.abs(lips[:, 0]).argmin()])
    there[:, 2] += _LINE - line  # The lips go there as they are. What is left between them is closed afterwards.
    places.append(lips)
    goes.append(there - lips)
    # From the eyes down to the lips everything comes closer together or further apart alike, and the chin goes along.
    skin, share = points[:kept.skin], (EYE[2] - _LINE) / (EYE[2] - line)
    for x, z in ((0, 1.62), (0, 1.605), (0, 1.592), (0.016, 1.598), (-0.016, 1.598), (0.045, 1.6), (-0.045, 1.6), (0.05, 1.57), (-0.05, 1.57), (0, 1.545), (0.03, 1.54), (-0.03, 1.54), (0, 1.53)):
        near = skin[(skin[:, 1] < -0.03)]
        place = near[((near[:, (0, 2)] - (x, z)) ** 2).sum(axis=1).argmin()]
        places.append(place[None])
        goes.append(np.array(((0.0, 0.0, (EYE[2] - place[2]) * (1 - share) if place[2] > line else _LINE - line),)))
    ear = skin[(skin[:, 0] > 0.074) & (skin[:, 2] > 1.56) & (skin[:, 2] < 1.7)]
    top, low = ear[ear[:, 2].argmax()], ear[ear[:, 2].argmin()]
    for place, height in ((top, 1.663), (low, 1.6)):
        for side in (np.ones(3), _FLIP):
            places.append((place * side)[None])
            goes.append(np.array((0.0, 0.0, height - place[2]))[None])
    # The rest stays: the crown, the back of the head, the chin and the neck.
    middle = skin[np.abs(skin[:, 0]) < 1e-4]
    front = middle[(middle[:, 1] < -0.02)]
    still = [middle[middle[:, 2].argmax()], middle[(middle[:, 2] > 1.6)][:, :][middle[middle[:, 2] > 1.6][:, 1].argmax()]]
    still += [front[np.abs(front[:, 2] - z).argmin()] for z in (1.7, 1.45)]
    still += [np.array((x, y, z)) for x, y, z in ((0.075, 0.01, 1.72), (-0.075, 0.01, 1.72), (0.06, 0.02, 1.48), (-0.06, 0.02, 1.48), (0, 0.08, 1.48), (0.15, 0, 1.4), (-0.15, 0, 1.4), (0, -0.08, 1.36), (0, 0.1, 1.36))]
    places.append(np.array(still))
    goes.append(np.zeros((len(still), 3)))
    moved = _carried(np.concatenate(places), np.concatenate(goes), points) * _smooth((points[:, 2:3] - 1.42) / 0.07)
    return points, moved + _lids(points + moved)


def _lids(points, open_=True):
    """How far the lids go so that their edge lies on our ball, and with ``open_`` as far open as eyes are. What is around goes along, less and less."""
    kept, moved = pack(), np.zeros_like(points)
    ring = kept.lids[1].astype(int)
    edge = points[ring] - EYE
    outer, inner = edge[edge[:, 0].argmax()], edge[edge[:, 0].argmin()]
    along = (edge[:, 0] - inner[0]) / (outer[0] - inner[0])
    up = edge[:, 2] - (inner[2] + (outer[2] - inner[2]) * along)
    there = edge.copy()
    if open_:
        there[:, 0] = _INNER[0] + (_OUTER[0] - _INNER[0]) * along
        # Like an almond: highest a little towards the nose above, lowest a little away from it below, and closing towards the corners.
        high, low = (np.sin(math.pi * np.clip(along, 0, 1) ** by) ** 1.15 for by in (0.9, 1.12))
        there[:, 2] = _INNER[2] + (_OUTER[2] - _INNER[2]) * along + np.where(up > 0, high * _OPEN[0], -low * _OPEN[1])
    depth = np.sqrt(np.maximum((BALL * 1.02) ** 2 - there[:, 0] ** 2 - there[:, 2] ** 2, 0))
    there[:, 1] = -np.maximum(depth, -_INNER[1] + (_INNER[1] - _OUTER[1]) * along)
    for side in (np.ones(3), _FLIP):
        if side is _FLIP and not open_:  # No two eyes of one face are the same.
            edge = points[kept.other[ring]] * _FLIP - EYE
            there = edge.copy()
            depth = np.sqrt(np.maximum((BALL * 1.02) ** 2 - there[:, 0] ** 2 - there[:, 2] ** 2, 0))
            there[:, 1] = -np.maximum(depth, -_INNER[1] + (_INNER[1] - _OUTER[1]) * along)
        off = points[:kept.skin] * side - EYE
        far = np.linalg.norm(off[:, None] - edge[None], axis=2)
        near = np.flatnonzero(far.min(axis=1) < _REACH)
        share = 1 / (far[near] + 2e-4) ** 3
        moved[near] = (share @ (there - edge)) / share.sum(axis=1, keepdims=True) * (1 - _smooth(far[near].min(axis=1) / _REACH))[:, None] * side
    return moved


def _lips(points):
    """The ring where the lips meet, and at which height they do so at each of its points."""
    kept = pack()
    upper, lower = (points[row.astype(int)] for row in (kept.lip_upper, kept.lip_lower))
    ring = np.concatenate([upper, lower[1:-1]])
    middle = [np.interp(ring[:, 0], *row[np.argsort(row[:, 0])][:, (0, 2)].T) for row in (upper, lower)]
    return ring, (middle[0] + middle[1]) / 2


@functools.lru_cache(maxsize=1)
def lips():
    """How much each point of the coarse net belongs to the red of the lips: the rings of the net run along their edge."""
    kept, found = pack(), {}
    ring = set(kept.lip_upper.astype(int).tolist()) | set(kept.lip_lower.astype(int).tolist())
    beside = {}
    for a, b in kept.edges.tolist():
        beside.setdefault(a, set()).add(b)
        beside.setdefault(b, set()).add(a)
    for red in (1.0, 1.0, 1.0, 1.0, 0.92, 0.3):
        found.update({i: red for i in ring})
        ring = {j for i in ring for j in beside[i]} - found.keys()
    much = np.zeros(kept.skin, np.float32)
    much[list(found)] = list(found.values())
    return much


def _closed(points):
    """The lips lie on each other, along the line where aratasi opens them."""
    kept = pack()
    ring, _height = _lips(points)
    skin = points[:kept.skin]
    far = np.linalg.norm(skin[:, None] - ring[None], axis=2)
    near = np.flatnonzero(far.min(axis=1) < 0.009)
    off = ring[:, 2] - _LINE - np.where(np.arange(len(ring)) < len(kept.lip_upper), 0.0001, -0.0001)
    share = 1 / (far[near] + 1e-5) ** 3
    points[near, 2] -= (share @ off) / share.sum(axis=1) * (1 - _smooth(far[near].min(axis=1) / 0.009))


def _bald(points):
    """A mannequin: the small forms of the breasts and between the legs are taken out."""
    kept = pack()
    skin = points[:kept.skin]
    bust = kept.of(("breast",))[:, 0]
    some = np.zeros(kept.skin)
    for side in (1, -1):
        mine = np.flatnonzero((bust > 0.4) & (skin[:, 0] * side > 0.02))
        peak = skin[mine[skin[mine, 1].argmin()]]
        some = np.maximum(some, 1 - _smooth((np.linalg.norm(skin - peak, axis=1) - 0.016) / 0.016))
    crotch = skin[(np.abs(skin[:, 0]) < 1e-3) & (skin[:, 2] > 0.7) & (skin[:, 2] < 0.95)]
    if len(crotch):
        low = crotch[crotch[:, 2].argmin()]
        some = np.maximum(some, 1 - _smooth((np.linalg.norm((skin - low - (0, -0.02, 0.02)) * (1.4, 1, 1), axis=1) - 0.03) / 0.03))
    kept.even(points, some, 14)
    for side in (1, -1, 1, -1):  # What is left of a point there goes into the curve of what is around it.
        mine = np.flatnonzero((bust > 0.4) & (skin[:, 0] * side > 0.02))
        _capped(skin, skin[mine[skin[mine, 1].argmin()]].copy())


def _beside(skin, peak, wide=0.046):
    """The places around ``peak`` as seen from straight above it: which points, their two coordinates, and their heights."""
    near = np.flatnonzero(np.linalg.norm(skin - peak, axis=1) < wide)
    middle = skin[near].mean(axis=0)
    _u, _s, axes = np.linalg.svd(skin[near] - middle, full_matrices=False)
    flat = (skin[near] - peak) @ axes.T
    return near, flat[:, :2], flat[:, 2], axes[2]


def _curve(flat, high, ring):
    """The heights of the smooth curve through the points of ``ring``."""
    x, y = flat[:, 0] / 0.04, flat[:, 1] / 0.04
    terms = np.stack([np.ones(len(x)), x, y, x * x, x * y, y * y], axis=1)
    return terms @ np.linalg.lstsq(terms[ring], high[ring], rcond=None)[0]


def _capped(skin, peak):
    near, flat, high, up = _beside(skin, peak)
    far = np.linalg.norm(flat, axis=1)
    off = _curve(flat, high, far > 0.02) - high
    skin[near] += (off * (1 - _smooth((far - 0.018) / 0.018)))[:, None] * up


def person(kind='MAN', build='AVERAGE', age=30, origin='MIXED', face=1):
    """
    The points of one person's skin, those of the usual one of that kind, and where the joints of the left side of both are.
    """
    kept, woman = pack(), kind == 'WOMAN'
    usual, moved = _usual(woman)
    muscle, weight = BUILDS[build]
    points = _raw(woman, age, muscle, weight, ORIGINS[origin])
    if face:
        _traits(points, face)
    _bald(points)
    _stand(points)
    _placed(points)
    points, usual = points + moved, usual + moved
    return points[:kept.skin], usual[:kept.skin], {name: points[i] for name, i in kept.joint.items()}, {name: usual[i] for name, i in kept.joint.items()}


def finished(points):
    """Lips that lie on each other and lids that lie on the ball, on a face whose places are the usual ones. Changes ``points``."""
    _closed(points)
    points += _lids(points, open_=False)[:len(points)]
    kept = pack()
    lids = np.concatenate([kept.lids[1:].ravel(), kept.other[kept.lids[1:].astype(int)].ravel()]).astype(int)
    for side in (1, -1):  # The pocket behind the lids lies on the ball as well, so that nothing is hollow there.
        off = points - EYE * (side, 1, 1)
        far = np.linalg.norm(off, axis=1)
        low = np.setdiff1d(np.flatnonzero(far < BALL * 1.03), lids)
        points[low] += off[low] * (BALL * 1.03 / np.maximum(far[low], 1e-6) - 1)[:, None]
    return points


def marks(skin, joints):
    """Where everything is that somebody may look for, on the finer skin of a figure as it was made: for the left side."""
    front = skin[(skin[:, 1] < -0.02) & (np.abs(skin[:, 0]) < 0.12)]
    across, up = front[:, 0], front[:, 2]

    def at(x, z, low=0.0035):
        near = front[(np.abs(across - x) < low) & (np.abs(up - z) < low)]
        if not len(near):
            near = front[[((front[:, (0, 2)] - (x, z)) ** 2).sum(axis=1).argmin()]]
        return np.array((x, near[:, 1].min(), z))
    middle = skin[np.abs(skin[:, 0]) < 0.0015]

    def among(low, high, axis, sign):
        some = middle[(middle[:, 2] > low) & (middle[:, 2] < high) & (middle[:, 1] < -0.02)]
        return some[(some[:, axis] * sign).argmax()] * (0, 1, 1)
    belly = middle[(middle[:, 2] > joints["hip"][2] + 0.08) & (middle[:, 2] < joints["hip"][2] + 0.2) & (middle[:, 1] < 0)]
    order = belly[np.argsort(belly[:, 2])]
    hollow = order[:, 1] - np.interp(order[:, 2], order[[0, -1], 2], order[[0, -1], 1])
    knee, toe = joints["knee"], skin[(skin[:, 0] > 0) & (skin[:, 2] < 0.05)]
    ahead = skin[(np.abs(skin[:, 0] - knee[0]) < 0.006) & (np.abs(skin[:, 2] - knee[2]) < 0.006)]
    under = middle[(middle[:, 1] < -0.055) & (middle[:, 1] > -0.085) & (middle[:, 2] > 1.48) & (middle[:, 2] < 1.55)]
    ear = skin[(skin[:, 0] > 0.0775) & (skin[:, 1] > -0.02) & (skin[:, 1] < 0.045) & (skin[:, 2] > 1.585) & (skin[:, 2] < 1.675)]
    return {"navel": order[int(hollow.argmax())] * (0, 1, 1), "chest": at(0, joints["shoulder"][2] - 0.075), "neck front": at(0, 1.5),
            "shoulder": joints["shoulder"], "elbow": joints["elbow"], "wrist": joints["wrist"], "tip of the middle finger": joints["finger 3-4"], "tip of the thumb": joints["finger 1-4"],
            "hip": joints["hip"], "knee": np.array((knee[0], ahead[:, 1].min(), knee[2])), "ankle": joints["ankle"], "tip of the big toe": toe[toe[:, 1].argmin()],
            "top of the head": skin[skin[:, 2].argmax()] * (0, 1, 1), "hairline": at(0, 1.707), "middle of the brow": at(0.03, 1.669), "eye": EYE,
            "tip of the nose": among(1.595, 1.618, 1, -1), "mouth": at(0, 1.575), "corner of the mouth": at(0.025, 1.575), "chin": at(0, 1.537),
            "underside of the chin": under[under[:, 2].argmin()] * (0, 1, 1) if len(under) else np.array((0, -0.068, 1.521)),
            "ear": np.array((ear[:, 0].max(), ear[:, 1].mean(), ear[:, 2].mean())) if len(ear) else np.array((0.083, 0.012, 1.636)), "cheek": at(0.045, 1.602)}


# Which bones of the painted weights are which of ours.
_OURS = (("hips", ("root", "pelvis", "spine05")), ("spine", ("spine04", "spine03")), ("chest", ("spine02", "spine01", "breast")), ("neck", ("neck",)),
         ("shoulder", ("clavicle", "shoulder01")), ("upper arm", ("upperarm",)), ("forearm", ("lowerarm",)), ("hand", ("wrist", "metacarpal", "finger1")),
         ("fingers", ("finger2", "finger3", "finger4", "finger5")), ("thigh", ("upperleg",)), ("shin", ("lowerleg",)), ("foot", ("foot",)), ("toes", ("toe",)))


def weights():
    """How much each of our bones holds each point of the coarse net: ``{bone: shares}``. Painted by hand, not calculated."""
    kept, found = pack(), {}
    for ours, theirs in _OURS:
        for side in ("L", "R") if ours not in {"hips", "spine", "chest", "neck"} else ("",):
            some = [i for i, name in enumerate(kept.bones) if name.startswith(theirs) and (not side or name.endswith("." + side))]
            found[ours + ("." + side if side else "")] = kept.table[:, some].sum(axis=1)
    # The skull moves as one piece, jaw and ears included: all that is above a line from below the chin to the nape.
    points = sum(_usual(False)[:2])[:kept.skin]
    line = np.interp(points[:, 1], (-0.10, -0.075, -0.02, 0.03, 0.10), (1.520, 1.522, 1.541, 1.576, 1.606))
    skull = _smooth((points[:, 2] - line + 0.012) / 0.024) * (np.abs(points[:, 0]) < 0.12)
    for name in found:
        found[name] = found[name] * (1 - skull)
    found["head"] = np.clip(1 - sum(found.values()), 0, 1)  # The bones of a face are ours, not theirs.
    return found
