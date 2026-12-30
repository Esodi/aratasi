# SPDX-FileCopyrightText: 2026 Xplosion Studio
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The lines that life draws into a face: across the forehead, between the brows, beside and below the eyes, from the nose to the mouth, over
the lips and round the neck.

A line is finer than the net of the skin. So each point only knows where it is between two lines, how deep they are and how wide; the
material draws them from that, as sharp as they are. Places are for a height of 1.75 m, on the face every figure has before it becomes
somebody.
"""

import numpy as np

NAME = "aratasi_folds"  # On the points of the skin: where between two lines, how deep in metres, how wide as a share of their distance.


def usual(age):
    """How many wrinkles somebody of an age has, from 0 to 1."""
    return float(np.interp(age, (18, 25, 35, 45, 55, 65, 75, 90), (0.04, 0.08, 0.16, 0.3, 0.48, 0.68, 0.86, 1.0)))


def _smooth(p):
    p = np.clip(p, 0.0, 1.0)
    return p * p * (3 - 2 * p)


def _within(value, low, high, soft):
    return _smooth((value - low) / soft + 0.5) * _smooth((high - value) / soft + 0.5)


def _drawn(points):
    """``{kind: (where between two lines, how deep at most, how wide)}`` for each point of a skin."""
    x, y, z = points.T
    aside = np.abs(x)
    found = {}
    front = _smooth((-0.03 - y) / 0.02)

    arch = z - 1.4 * (aside - 0.022) ** 2 * np.where(aside > 0.022, 1.0, -0.6)  # They follow the brows.
    found["forehead"] = arch / 0.0098, 0.00042 * front * _within(z, 1.677, 1.712, 0.012) * _within(aside, -1, 0.05, 0.022), 0.13

    found["frown"] = (aside - 0.0068 - 0.12 * (z - 1.655)) / 0.03 + 0.5, 0.0005 * front * _within(z, 1.647, 1.672, 0.01) * _within(aside, 0.002, 0.012, 0.005), 0.06

    off = points * (np.where(x < 0, -1, 1)[:, None] * (1, 0, 0) + (0, 1, 1)) - (0.0452, -0.0715, 1.6412)
    outwards = np.hypot(off[:, 0], off[:, 1]) * np.sign(off[:, 0] + 0.4 * off[:, 1])
    far, angle = np.linalg.norm(off, axis=1), np.degrees(np.arctan2(off[:, 2], outwards))
    found["eye"] = angle / 14.5 + 0.2, 0.0004 * _within(far, 0.005, 0.03, 0.01) * _within(angle, -52, 46, 16), 0.13

    ring = np.hypot((aside - 0.0315) / 0.0185, (z - 1.6415) / 0.0128)
    found["bags"] = (ring - 1.02) / 0.42 + 0.5, 0.0004 * front * _within(ring, 0.86, 1.75, 0.2) * _smooth((1.6375 - z) / 0.006) * _within(aside, 0.015, 0.046, 0.008), 0.11

    down = np.interp(z, (1.548, 1.560, 1.572, 1.588, 1.600, 1.607), (0.0345, 0.0355, 0.0350, 0.0300, 0.0222, 0.0185))
    found["cheek"] = (aside - down) / 0.05 + 0.5, 0.0011 * front * _within(z, 1.556, 1.603, 0.012) * _within(aside - down, -0.011, 0.011, 0.006), 0.045

    down = np.interp(z, (1.530, 1.545, 1.5685), (0.0315, 0.0295, 0.0262))
    found["mouth"] = (aside - down) / 0.05 + 0.5, 0.0007 * front * _within(z, 1.541, 1.566, 0.01) * _within(aside - down, -0.0045, 0.009, 0.005), 0.035

    found["lips"] = x * (1 - 8 * (z - 1.58)) / 0.0036, 0.00022 * front * (_within(z, 1.5795, 1.590, 0.005) + 0.6 * _within(z, 1.553, 1.5635, 0.005)) * _within(aside, -1, 0.021, 0.008), 0.17

    found["neck"] = (z - 0.5 * y + 2.0 * aside ** 2) / 0.021, 0.0006 * _within(z, 1.445, 1.512, 0.02) * _smooth((0.03 - y) / 0.03) * _within(aside, -1, 0.062, 0.02), 0.07
    return found


# From how many wrinkles on each kind is seen, and from how many it is at its deepest.
_COMES = {"forehead": (0.05, 0.95), "frown": (0.12, 0.9), "eye": (0.06, 0.9), "bags": (0.15, 0.95), "cheek": (0.0, 1.0), "mouth": (0.3, 1.0), "lips": (0.45, 1.0), "neck": (0.1, 1.0)}


def lay(figure, much, points):
    """Write the lines onto the skin. ``points`` are those of its skin on the face every figure has at first, for a height of 1.75 m."""
    table, which = np.zeros((len(points), 3), np.float32), np.zeros(len(points), np.int8)
    head = np.flatnonzero((points[:, 2] > 1.43) & (points[:, 1] < 0.06))
    best = np.zeros(len(head))
    for number, (kind, (where, deep, wide)) in enumerate(_drawn(points[head]).items(), 1):
        first, last = _COMES[kind]
        deep = deep * np.clip((much - first) / (last - first), 0, 1.15)
        wins = deep > best
        best[wins] = deep[wins]
        which[head[wins]] = number
        table[head[wins]] = np.stack([where[wins], deep[wins], np.full(int(wins.sum()), wide)], axis=1)
    # Where two kinds meet, both end: between them there is no way to say where a point is.
    edges = np.empty(len(figure.data.edges) * 2, np.int32)
    figure.data.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    room = np.ones(len(points), np.float32)
    room[edges[which[edges[:, 0]] != which[edges[:, 1]]].ravel()] = 0.0
    for share in (0.35, 0.7):
        beside = np.ones(len(points), np.float32)
        for a, b in ((0, 1), (1, 0)):
            np.minimum.at(beside, edges[:, a], room[edges[:, b]])
        room = np.where((beside < share) & (room > share), share, room).astype(np.float32)
    table[:, 1] *= room
    kept = figure.data.attributes.get(NAME)
    if kept is None or kept.domain != 'POINT' or kept.data_type != 'FLOAT_VECTOR':
        if kept is not None:
            figure.data.attributes.remove(kept)
        kept = figure.data.attributes.new(NAME, 'FLOAT_VECTOR', 'POINT')
    kept.data.foreach_set("vector", table.ravel())
    return float(best.max(initial=0.0))


def relief(new, link, where):
    """The nodes that draw them: ``(height in metres, how much of a line is at a place)``. ``where`` is the place on the resting skin in metres."""
    told = new("Attribute", attribute_name=NAME)
    parts = new("SeparateXYZ")
    link(told.outputs["Vector"], parts.inputs[0])
    wander, broken = new("TexNoise", in_Scale=95.0, in_Detail=2.0), new("TexNoise", in_Scale=60.0, in_Detail=1.0)
    for noise in (wander, broken):
        link(where, noise.inputs["Vector"])

    def math_(operation, a, b=None, c=None):
        node = new("Math", operation=operation)
        for socket, value in zip(node.inputs, (a, b, c)):
            if isinstance(value, (int, float)):
                socket.default_value = value
            elif value is not None:
                link(value, socket)
        return node.outputs[0]
    # No line is straight: it wanders by a part of the distance to the next, and it is not equally deep all along.
    wide = math_('MAXIMUM', parts.outputs[2], 0.01)
    swing = math_('MULTIPLY', math_('SUBTRACT', wander.outputs[0], 0.5), math_('MINIMUM', math_('MULTIPLY', wide, 2.4), 0.5))
    off = math_('ABSOLUTE', math_('SUBTRACT', math_('FRACT', math_('ADD', parts.outputs[0], swing)), 0.5))
    near = math_('DIVIDE', off, wide)
    line = math_('EXPONENT', math_('MULTIPLY', near, -1.6))  # Sharp at the bottom, soft at the sides, as skin folds.
    uneven = new("MapRange", in_From_Min=0.33, in_From_Max=0.62, in_To_Min=0.25, in_To_Max=1.1)
    link(broken.outputs[0], uneven.inputs["Value"])
    deep = math_('MULTIPLY', math_('MULTIPLY', parts.outputs[1], uneven.outputs[0]), line)
    return math_('MULTIPLY', deep, -1.0), math_('MINIMUM', math_('MULTIPLY', deep, 1100.0), 1.0)
