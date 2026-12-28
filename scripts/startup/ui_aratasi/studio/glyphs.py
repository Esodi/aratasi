# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The studio's own icons, drawn by code from the folded facets of the logo.

Things (a box, a lamp, a brush) are small solids seen from the same corner under the same light,
in three tones of one colour. Signs (undo, close, search) are plain strokes. Both are described in
a 24 by 24 square with the origin in the lower left, and turned into pixels at the size they are
shown, so nothing is ever scaled.
"""

import functools
import math

import gpu
import numpy as np

from . import look

_GRID = 24.0
_SAMPLES = 4  # Per pixel and direction, for smooth edges.

# Which colours the tones 0 (shaded) to 1 (lit) run through.
_STYLES = {
    'PLAIN': ("shade", "mid", "lit"),
    'ON': ("shade_on", "mid_on", "lit_on"),
    'QUIET': ("quiet", "quiet", "quiet"),
    'INK': ("ink", "ink", "ink"),
    'PAPER': ("on_accent", "on_accent", "on_accent"),
    'WARN': ("warn", "warn", "warn"),
    'BAD': ("bad", "bad", "bad"),
}


# -----------------------------------------------------------------------------
# Solids, seen from one corner

def _norm(v):
    length = math.sqrt(sum(c * c for c in v)) or 1.0
    return tuple(c / length for c in v)


def _cross(a, b):
    return a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]


_EYE = _norm((0.62, -0.78, 0.62))
_RIGHT = _norm(_cross((0.0, 0.0, 1.0), _EYE))
_UP = _cross(_EYE, _RIGHT)
_LIGHT = _norm((-0.35, -0.45, 1.0))


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _solid(faces, *, scale=7.0, at=(12.0, 11.5), tone=0.0):
    """Project flat faces (lists of 3D points, counter-clockwise from outside) into drawable shapes."""
    shapes = []
    for points in faces:
        normal = _norm(_cross([b - a for a, b in zip(points[0], points[1])],
                              [b - a for a, b in zip(points[0], points[2])]))
        if _dot(normal, _EYE) <= 0.001:
            continue
        depth = sum(_dot(p, _EYE) for p in points) / len(points)
        light = min(max(_dot(normal, _LIGHT) * 0.62 + 0.38 + tone, 0.0), 1.0)
        flat = [(at[0] + _dot(p, _RIGHT) * scale, at[1] + _dot(p, _UP) * scale) for p in points]
        shapes.append((depth, ('FILL', flat, light)))
    shapes.sort(key=lambda item: item[0])
    return [shape for _depth, shape in shapes]


def _box(x0, y0, z0, x1, y1, z1):
    a, b, c, d = (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)
    e, f, g, h = (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)
    return [(a, b, f, e), (b, c, g, f), (c, d, h, g), (d, a, e, h), (e, f, g, h), (d, c, b, a)]


def _lathe(profile, sides=10, *, turn=0.0):
    """Turn a list of ``(radius, height)`` from bottom to top around the upright axis."""
    rings = []
    for radius, height in profile:
        rings.append([(math.cos(turn + math.tau * i / sides) * radius,
                       math.sin(turn + math.tau * i / sides) * radius, height) for i in range(sides)])
    faces = []
    for low, high in zip(rings, rings[1:]):
        for i in range(sides):
            j = (i + 1) % sides
            quad = [low[i], low[j], high[j], high[i]]
            unique = [p for k, p in enumerate(quad) if math.dist(p, quad[k - 1]) > 1e-6]
            if len(unique) > 2:
                faces.append(unique)
    if profile[-1][0] > 1e-6:
        faces.append(rings[-1])
    if profile[0][0] > 1e-6:
        faces.append(rings[0][::-1])
    return faces


def _ball(radius=1.0, rows=5, sides=8):
    profile = [(math.cos(-math.pi / 2 + math.pi * i / rows) * radius,
                math.sin(-math.pi / 2 + math.pi * i / rows) * radius) for i in range(rows + 1)]
    profile[0] = (0.0, -radius)
    profile[-1] = (0.0, radius)
    return _lathe(profile, sides, turn=0.2)


def _ring(major=0.95, minor=0.36, sides=14, tube=6):
    faces = []

    def point(i, j):
        a, b = math.tau * i / sides, math.tau * j / tube
        r = major + math.cos(b) * minor
        return math.cos(a) * r, math.sin(a) * r, math.sin(b) * minor
    for i in range(sides):
        for j in range(tube):
            faces.append((point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)))
    return faces


def _moved(faces, x=0.0, y=0.0, z=0.0):
    return [tuple((p[0] + x, p[1] + y, p[2] + z) for p in face) for face in faces]


# -----------------------------------------------------------------------------
# Flat pieces

def _fill(points, tone=0.5):
    return 'FILL', list(points), tone


def _stroke(points, width=2.0, tone=0.5, closed=False):
    return 'STROKE', list(points), tone, width, closed


def _circle(x, y, radius, count=28, start=0.0, end=math.tau):
    steps = count if abs(end - start) >= math.tau - 1e-6 else count + 1
    return [(x + math.cos(start + (end - start) * i / count) * radius,
             y + math.sin(start + (end - start) * i / count) * radius) for i in range(steps)]


def _bump(height, *, dip=0.0, step=False):
    """A cut through clay: how a sculpting brush changes the surface."""
    top = []
    for i in range(25):
        x = 2 + 20 * i / 24
        t = (x - 12) / 6.0
        if step:
            y = height if abs(t) < 1 else 0.0
        else:
            y = height * math.exp(-t * t * 1.6) - dip * math.exp(-t * t * 14)
        top.append((x, 8.5 + y))
    return top


def _clay(top):
    """The surface as a lit band over a shaded body."""
    body = top + [(22, 4), (2, 4)]
    band = top + [(x, y - 2.6) for x, y in reversed(top)]
    return [_fill(body, 0.15), _fill(band, 0.95)]


# -----------------------------------------------------------------------------
# The set

def _define():
    pi = math.pi
    icons = {
        # Shapes to add.
        "box": _solid(_box(-0.8, -0.8, -0.8, 0.8, 0.8, 0.8)),
        "ball": _solid(_ball(1.22), scale=7.4),
        "can": _solid(_lathe([(0.85, -0.95), (0.85, 0.95)], 12)),
        "cone": _solid(_lathe([(1.05, -0.9), (0.0, 1.15)], 10)),
        "ring": _solid(_ring(), scale=6.8),
        "slab": _solid(_box(-1.15, -1.15, -0.12, 1.15, 1.15, 0.12), at=(12.0, 12.0)),
        "wedge": _solid([
            ((-0.9, -0.9, -0.8), (0.9, -0.9, -0.8), (-0.9, -0.9, 0.9)),
            ((0.9, -0.9, -0.8), (0.9, 0.9, -0.8), (-0.9, 0.9, 0.9), (-0.9, -0.9, 0.9)),
            ((0.9, 0.9, -0.8), (-0.9, 0.9, -0.8), (-0.9, 0.9, 0.9))]),
        "words": [_fill([(3, 4), (7, 4), (8.4, 8), (15.6, 8), (17, 4), (21, 4), (14, 21), (10, 21)], 0.5),
                  _fill([(9.6, 11.4), (14.4, 11.4), (12, 18)], None),
                  _fill([(10, 21), (14, 21), (21, 4), (17, 4), (12, 18)], 0.1)],
        "lamp": (_solid(_lathe([(0.55, -1.2), (0.55, -1.05), (0.09, -1.0), (0.09, 0.1)], 10), scale=7.2, at=(12, 12)) +
                 _solid(_lathe([(0.95, 0.05), (0.48, 1.15)], 10), scale=7.2, at=(12, 12), tone=0.25)),
        "bulb": [_fill(_circle(12, 14.6, 6.4), 0.95), _fill([(8.6, 9.8), (15.4, 9.8), (14.4, 7), (9.6, 7)], 0.6),
                 _fill([(9.4, 6.4), (14.6, 6.4), (13.8, 2.6), (10.2, 2.6)], 0.0),
                 _stroke([(9.6, 14.6), (11.2, 12.6), (12.8, 14.6), (14.4, 12.6)], 1.3, 0.3)],
        "panel": [_stroke([(12, 10), (12, 4)], 2.0, 0.0), _stroke([(7, 2.6), (12, 5), (17, 2.6)], 2.0, 0.0),
                  _fill([(2.5, 9), (21.5, 9), (21.5, 21.5), (2.5, 21.5)], 0.1), _fill([(4.4, 10.9), (19.6, 10.9), (19.6, 19.6), (4.4, 19.6)], 1.0)],
        "spot": [_fill([(13.2, 15.6), (6.4, 12.6), (3, 2.5), (21.5, 2.5)], 1.0), _fill([(5.6, 19.4), (11.6, 22.2), (14.4, 15.8), (5.6, 12)], 0.15)],
        "camera": (_solid(_box(-0.55, -0.35, -0.55, 0.75, 0.75, 0.55), scale=7.2) +
                   _solid(_moved(_box(-0.28, -0.3, -0.28, 0.28, 0.0, 0.28), 0.1, -0.62), scale=7.2, tone=0.2)),
        "picture": [_fill([(2, 4), (22, 4), (22, 20), (2, 20)], 0.95),
                    _fill([(4, 6), (20, 6), (20, 18), (4, 18)], 0.5),
                    _fill([(4, 6), (10, 13.5), (15.5, 6)], 0.1), _fill([(12, 6), (16, 11), (20, 6.5), (20, 6)], 0.0),
                    _fill(_circle(16, 14.8, 1.7), 1.0)],
        "file": [_fill([(5, 2), (19, 2), (19, 15), (13, 22), (5, 22)], 0.6), _fill([(13, 22), (13, 15), (19, 15)], 0.05)],
        "folder": [_fill([(2, 4), (22, 4), (22, 17), (12, 17), (10, 20), (2, 20)], 0.75), _fill([(2, 4), (22, 4), (22, 14), (2, 14)], 0.3)],
        "film": [_fill([(2, 5), (22, 5), (22, 19), (2, 19)], 0.2)] +
                [_fill([(4 + i * 4.5, y), (6.5 + i * 4.5, y), (6.5 + i * 4.5, y + 2), (4 + i * 4.5, y + 2)], 1.0)
                 for i in range(4) for y in (6, 16)] +
                [_fill([(4, 9.5), (20, 9.5), (20, 14.5), (4, 14.5)], 0.8)],

        # Working on a shape.
        "points": _solid(_box(-0.8, -0.8, -0.8, 0.8, 0.8, 0.8)) + [
            _fill(_circle(*p, 2.3), 1.0) for p in ((12, 19.4), (4.6, 15.4), (19.0, 15.9))],
        "pull": _solid(_box(-0.8, -0.8, -1.05, 0.8, 0.8, -0.1)) + _solid(
            _box(-0.8, -0.8, 0.25, 0.8, 0.8, 0.45), tone=0.2) + [
            _stroke([(12, 15.2), (12, 22)], 1.8, 0.0), _stroke([(9.6, 19.8), (12, 22.3), (14.4, 19.8)], 1.8, 0.0)],
        "inset": _solid(_box(-0.95, -0.95, -0.55, 0.95, 0.95, 0.45)) + _solid(
            [((-0.5, -0.5, 0.45), (0.5, -0.5, 0.45), (0.5, 0.5, 0.45), (-0.5, 0.5, 0.45))], tone=-0.7),
        "round": _solid(_lathe([(0.8, -0.95), (1.05, -0.7), (1.05, 0.45), (0.8, 0.85), (0.45, 1.0)], 4, turn=pi / 4)),
        "slice": _solid(_box(-0.9, -0.9, -0.8, -0.08, 0.9, 0.8)) + _solid(_box(0.12, -0.9, -0.8, 0.9, 0.9, 0.8)),
        "bridge": _solid(_box(-1.1, -0.6, -0.8, -0.5, 0.6, 0.8)) + _solid(
            _box(-0.5, -0.4, 0.05, 0.5, 0.4, 0.45), tone=0.1) + _solid(_box(0.5, -0.6, -0.8, 1.1, 0.6, 0.8)),
        "smooth_shape": _solid(_ball(1.15, 8, 14), scale=7.4),

        # Clay.
        "draw": _clay(_bump(8.0)),
        "clay": _clay(_bump(5.0, step=True)),
        "inflate": _clay([(2, 8.5), (6.2, 8.5), (5.4, 11), (6.5, 14.8), (9, 17), (12, 17.8), (15, 17), (17.5, 14.8),
                          (18.6, 11), (17.8, 8.5), (22, 8.5)]),
        "grab": _clay([(2, 8.5), (7, 9.2), (11, 12), (13.4, 16.5), (18.4, 19.8), (17.4, 14.5), (16.2, 10.6), (18, 8.9),
                       (22, 8.5)]),
        "smooth": _clay([(2 + i, 10.2 + math.sin(i * 0.95) * (3.2 * (1 - i / 14) if i < 14 else 0.0))
                         for i in range(21)]),
        "flatten": _clay([(2, 8.5), (5, 9.2), (7.5, 12.5), (16.5, 12.5), (19, 9.2), (22, 8.5)]),
        "crease": _clay(_bump(6.0, dip=8.5)),
        "mask": _solid(_ball(1.2), scale=7.4) + [
            _fill([(12 + math.cos(a) * 9, 11.5 + math.sin(a) * 9) for a in
                   [pi * 0.5 + pi * i / 14 for i in range(15)]] + [(9.5, 11.5)], 0.0)],
        "pinch": _clay([(2, 8.5), (8.5, 9.6), (11, 12), (12, 19), (13, 12), (15.5, 9.6), (22, 8.5)]),

        # Paint.
        "brush": [_fill([(13.2, 10.4), (20.5, 20.8), (22, 19.6), (15.6, 8.6)], 0.95),
                  _fill([(11.4, 11.6), (13.2, 10.4), (15.6, 8.6), (13.4, 6.8), (9.6, 9.2)], 0.45),
                  _fill([(9.6, 9.2), (13.4, 6.8), (11.5, 3.4), (7, 2), (2, 2.6), (5.2, 4.6), (6.2, 7.2)], 0.05)],
        "soft_brush": [_fill(_circle(12, 12, 10), 1.0), _fill(_circle(12, 12, 7), 0.6), _fill(_circle(12, 12, 3.8), 0.05)],
        "soften": [_fill([(12, 22), (18.2, 12.5), (18.8, 8.2), (16, 3.9), (12, 2.6), (8, 3.9), (5.2, 8.2), (5.8, 12.5)], 0.6),
                   _fill([(12, 22), (18.2, 12.5), (18.8, 8.2), (16, 3.9), (12, 2.6)], 0.15)],
        "smear": [_fill([(2, 9), (10, 6), (22, 11), (22, 15), (12, 12), (4, 16)], 0.35),
                  _fill([(4, 16), (12, 12), (22, 15), (14, 18)], 0.95)],
        "bucket": _solid(_lathe([(0.62, -0.95), (0.98, 0.55)], 10), at=(11, 11)) + [
            _fill([(17.5, 13), (21.4, 6.5), (20.4, 3.4), (18.2, 3.2), (17, 5.4)], 0.0)],
        "eraser": _solid(_box(-1.0, -0.5, -0.4, 0.3, 0.5, 0.4)) + _solid(_box(0.34, -0.5, -0.4, 1.0, 0.5, 0.4), tone=0.35),

        # Moving pictures.
        "pose": _solid(_box(-0.55, -0.55, -1.0, 0.55, 0.55, 0.1), at=(9.5, 11)) + [
            _fill([(18, 23), (22.4, 18.4), (18, 13.8), (13.6, 18.4)], 1.0), _fill([(18, 23), (22.4, 18.4), (18, 13.8)], 0.1)],
        "steady": [_stroke([(3, 5), (21, 19)], 2.4, 0.5)],
        "gentle": [_stroke([(3 + 18 * i / 20, 5 + 14 * (3 * (i / 20) ** 2 - 2 * (i / 20) ** 3)) for i in range(21)], 2.4, 0.5)],
        "bouncy": [_stroke([(3 + 6 * i / 10, 5 + 14 * (i / 10) ** 2) for i in range(11)] +
                           [(9 + 7 * i / 10, 19 - 26 * (i / 10) * (1 - i / 10)) for i in range(1, 11)] +
                           [(16 + 5 * i / 10, 19 - 12 * (i / 10) * (1 - i / 10)) for i in range(1, 11)], 2.4, 0.5)],

        "mic": [_fill([(12 + math.cos(a) * 3.8, 17.4 + math.sin(a) * 3.8) for a in [pi * i / 12 for i in range(13)]] +
                      [(12 + math.cos(a) * 3.8, 12.2 + math.sin(a) * 3.8) for a in [pi + pi * i / 12 for i in range(13)]], 0.5),
                _stroke([(12 + math.cos(a) * 6.8, 12 + math.sin(a) * 6.8) for a in [pi + pi * i / 16 for i in range(17)]], 2.0, 0.9),
                _stroke([(12, 5.2), (12, 2.2)], 2.0, 0.9), _stroke([(8, 2.2), (16, 2.2)], 2.0, 0.9)],
        "sound": [_fill([(2.5, 9), (6.5, 9), (12, 4), (12, 20), (6.5, 15), (2.5, 15)], 0.5),
                  _stroke([(15 + math.cos(a) * 3.2, 12 + math.sin(a) * 4.2) for a in [-1.0 + 2.0 * i / 10 for i in range(11)]], 2.0, 0.9),
                  _stroke([(15.6 + math.cos(a) * 6.2, 12 + math.sin(a) * 7.6) for a in [-1.0 + 2.0 * i / 14 for i in range(15)]], 2.0, 0.2)],

        # Light setups.
        "studio": [_fill([(2, 3), (22, 3), (22, 21), (2, 21)], 0.8), _fill([(2, 3), (22, 3), (22, 9), (2, 9)], 0.55),
                   _fill([(3.5, 20), (9, 20), (7.6, 15.5), (4.9, 15.5)], 1.0),
                   _fill([(15, 20), (20.5, 20), (19.1, 15.5), (16.4, 15.5)], 1.0), _fill(_circle(12, 10, 4), 0.1),
                   _fill(_circle(11, 11, 1.7), 0.9)],
        "window": [_fill([(2, 3), (22, 3), (22, 21), (2, 21)], 0.1), _fill([(4.5, 9), (11, 9), (11, 19), (4.5, 19)], 1.0),
                   _fill([(7.2, 9), (8.2, 9), (8.2, 19), (7.2, 19)], 0.1), _fill([(4.5, 13.6), (11, 13.6), (11, 14.5), (4.5, 14.5)], 0.1),
                   _fill([(8, 3), (19, 3), (13, 7.4), (6, 7.4)], 0.85)],
        "evening": [_fill([(2, 3), (22, 3), (22, 21), (2, 21)], 0.35), _fill(_circle(12, 9, 5), 1.0),
                    _fill([(2, 3), (22, 3), (22, 9), (2, 9)], 0.0)],

        # Editors for experts.
        "nodes": [_stroke([(6, 16), (11, 16), (13, 8), (18, 8)], 1.8, 0.0),
                  _fill([(2, 12.5), (9, 12.5), (9, 19.5), (2, 19.5)], 0.9), _fill([(15, 4.5), (22, 4.5), (22, 11.5), (15, 11.5)], 0.4)],
        "curves": [_stroke([(3 + 18 * i / 20, 12 + 7 * math.sin(i / 20 * math.tau)) for i in range(21)], 2.2, 0.4),
                   _fill(_circle(3.6, 12, 2.2), 1.0), _fill(_circle(20.4, 12, 2.2), 0.0)],
        "unwrap": [_fill([(9, 2), (15, 2), (15, 8), (9, 8)], 0.2), _fill([(9, 9), (15, 9), (15, 15), (9, 15)], 0.9),
                   _fill([(2, 9), (8, 9), (8, 15), (2, 15)], 0.5), _fill([(16, 9), (22, 9), (22, 15), (16, 15)], 0.5),
                   _fill([(9, 16), (15, 16), (15, 22), (9, 22)], 0.2)],
        "script": [_fill([(3, 3), (21, 3), (21, 21), (3, 21)], 0.25), _stroke([(6.5, 15.5), (10, 12), (6.5, 8.5)], 2.0, 1.0),
                   _stroke([(12, 8.5), (17, 8.5)], 2.0, 1.0)],
        "workshop": _solid(_box(-1.15, -0.55, 0.25, 1.15, 0.55, 0.5)) + _solid(_box(-1.05, -0.45, -1.0, -0.75, 0.45, 0.25)) +
                    _solid(_box(0.75, -0.45, -1.0, 1.05, 0.45, 0.25)),
        "phone": _solid(_box(-0.55, -0.12, -1.1, 0.55, 0.12, 1.1)),
        "printer": _solid(_box(-0.95, -0.8, -1.0, 0.95, 0.8, -0.72)) + _solid(_box(-0.45, -0.35, -0.72, 0.45, 0.45, -0.1), tone=0.2) + [
            _stroke([(4, 8), (4, 20), (20, 20), (20, 8)], 1.6, 0.0), _fill([(10.4, 20), (13.6, 20), (13.6, 16.5), (12, 14.6), (10.4, 16.5)], 0.0)],

        # Signs.
        "photo": [_stroke([(2.6, 6), (21.4, 6), (21.4, 17.4), (16.4, 17.4), (14.6, 20), (9.4, 20), (7.6, 17.4), (2.6, 17.4)], 2.0,
                          closed=True), _stroke(_circle(12, 11.8, 3.4), 2.0, closed=True)],
        "page": [_stroke([(5, 2.5), (19, 2.5), (19, 15.5), (13.5, 21.5), (5, 21.5)], 2.0, closed=True),
                 _stroke([(13.2, 21), (13.2, 15.2), (18.6, 15.2)], 1.8)],
        "folder_sign": [_stroke([(3, 5), (21, 5), (21, 16.5), (12, 16.5), (9.8, 19.5), (3, 19.5)], 2.0, closed=True)],
        "tag": [_stroke([(3, 12), (9.5, 18.5), (21, 18.5), (21, 5.5), (9.5, 5.5)], 2.0, closed=True), _fill(_circle(10.5, 12, 1.7))],
        "pen": [_stroke([(4, 4), (5.2, 9), (16.5, 20.3), (20.3, 16.5), (9, 5.2)], 2.0, closed=True)],
        "tools": [_stroke([(3, 17.5), (21, 17.5)], 2.0), _stroke([(3, 12), (21, 12)], 2.0), _stroke([(3, 6.5), (21, 6.5)], 2.0),
                  _fill(_circle(8, 17.5, 2.9)), _fill(_circle(16, 12, 2.9)), _fill(_circle(9.5, 6.5, 2.9))],
        "panes": [_stroke([(3, 4), (21, 4), (21, 20), (3, 20)], 2.0, closed=True), _stroke([(9, 4), (9, 20)], 1.8),
                  _stroke([(9, 11), (21, 11)], 1.8)],
        "redo": [_stroke([(15.2, 19.6), (19.6, 15.2), (15.2, 10.8)], 2.2),
                 _stroke([(19.2, 15.2), (9.6, 15.2)] + [(24 - x, y) for x, y in _circle(14.4, 10.4, 4.8, 14, pi / 2, -pi / 2)] +
                         [(15, 5.6)], 2.2)],
        "plus": [_stroke([(12, 5), (12, 19)], 2.4), _stroke([(5, 12), (19, 12)], 2.4)],
        "minus": [_stroke([(5, 12), (19, 12)], 2.4)],
        "close": [_stroke([(6.2, 6.2), (17.8, 17.8)], 2.2), _stroke([(6.2, 17.8), (17.8, 6.2)], 2.2)],
        "check": [_stroke([(4.8, 12.2), (10, 6.8), (19.4, 17.4)], 2.6)],
        "undo": [_stroke([(8.8, 19.6), (4.4, 15.2), (8.8, 10.8)], 2.2),
                 _stroke([(4.8, 15.2), (14.4, 15.2)] + _circle(14.4, 10.4, 4.8, 14, pi / 2, -pi / 2) + [(9, 5.6)], 2.2)],
        "search": [_stroke(_circle(10.4, 13.6, 6), 2.2, closed=True), _stroke([(15, 9), (20, 4)], 2.6)],
        "gear": [_stroke(_circle(12, 12, 5.6), 2.4, closed=True)] + [
            _stroke([(12 + math.cos(a) * 6.4, 12 + math.sin(a) * 6.4), (12 + math.cos(a) * 9.6, 12 + math.sin(a) * 9.6)], 3.0)
            for a in [math.tau * i / 8 for i in range(8)]],
        "eye": [_stroke([(2.5, 12), (6.5, 16), (12, 17.8), (17.5, 16), (21.5, 12), (17.5, 8), (12, 6.2), (6.5, 8)], 2.0, closed=True),
                _fill(_circle(12, 12, 3.1), 0.5)],
        "eye_off": [_stroke([(2.5, 13.5), (6.5, 9.6), (12, 8), (17.5, 9.6), (21.5, 13.5)], 2.0), _stroke([(12, 8), (12, 4.6)], 2.0),
                    _stroke([(6.8, 9.4), (4.6, 6.6)], 2.0), _stroke([(17.2, 9.4), (19.4, 6.6)], 2.0)],
        "play": [_fill([(7, 4), (20, 12), (7, 20)], 0.5)],
        "pause": [_fill([(6, 5), (10.2, 5), (10.2, 19), (6, 19)], 0.5), _fill([(13.8, 5), (18, 5), (18, 19), (13.8, 19)], 0.5)],
        "stop": [_fill([(6, 6), (18, 6), (18, 18), (6, 18)], 0.5)],
        "send": [_stroke([(12, 4.5), (12, 19)], 2.4), _stroke([(6, 13.4), (12, 19.4), (18, 13.4)], 2.4)],
        "back": [_stroke([(10.5, 5.5), (4.5, 12), (10.5, 18.5)], 2.4), _stroke([(5, 12), (20, 12)], 2.4)],
        "right": [_stroke([(9, 5.5), (15.5, 12), (9, 18.5)], 2.4)],
        "down": [_stroke([(5.5, 15), (12, 8.5), (18.5, 15)], 2.4)],
        "up": [_stroke([(5.5, 9), (12, 15.5), (18.5, 9)], 2.4)],
        "alert": [_fill([(12, 21.5), (22.5, 3.5), (1.5, 3.5)], 0.5), _stroke([(12, 15.5), (12, 10)], 2.2, None),
                  _fill(_circle(12, 6.7, 1.3), None)],
        "copy": [_stroke([(8, 8), (20, 8), (20, 20), (8, 20)], 2.0, closed=True), _stroke([(16, 4), (4, 4), (4, 16)], 2.0)],
        "bin": [_stroke([(4, 18.5), (20, 18.5)], 2.2), _stroke([(9, 21), (15, 21)], 2.2),
                _stroke([(6, 18), (7, 3.5), (17, 3.5), (18, 18)], 2.2), _stroke([(10.4, 14.5), (10.7, 7)], 1.8), _stroke([(13.6, 14.5), (13.3, 7)], 1.8)],
        "fit": [_stroke([(4, 9), (4, 4), (9, 4)], 2.2), _stroke([(15, 4), (20, 4), (20, 9)], 2.2),
                _stroke([(20, 15), (20, 20), (15, 20)], 2.2), _stroke([(9, 20), (4, 20), (4, 15)], 2.2), _fill(_circle(12, 12, 2.8), 0.5)],
        "drop": [_stroke([(12, 21), (12, 9)], 2.2), _stroke([(6.8, 13.6), (12, 8.4), (17.2, 13.6)], 2.2), _stroke([(4, 4), (20, 4)], 2.2)],
        "sun": [_fill(_circle(12, 12, 4.6), 0.5)] + [
            _stroke([(12 + math.cos(a) * 7.4, 12 + math.sin(a) * 7.4), (12 + math.cos(a) * 10, 12 + math.sin(a) * 10)], 2.0)
            for a in [math.tau * i / 8 for i in range(8)]],
        "moon": [_fill(_circle(12, 12, 9), 0.5), _fill(_circle(16.4, 15, 8), None)],
        "more": [_fill(_circle(x, 12, 1.9), 0.5) for x in (5, 12, 19)],
        "pin": [_fill([(8, 21), (16, 21), (15, 14), (18.5, 10.5), (5.5, 10.5), (9, 14)], 0.5), _stroke([(12, 10.5), (12, 3)], 2.0)],
        "book": [_fill([(3, 5), (11.4, 3), (11.4, 19), (3, 21)], 0.5), _fill([(12.6, 3), (21, 5), (21, 21), (12.6, 19)], 0.5)],
        "spark": [_fill([(12, 23), (14.4, 14.4), (23, 12), (14.4, 9.6), (12, 1), (9.6, 9.6), (1, 12), (9.6, 14.4)], 0.5)],
    }
    icons["leaf"] = [
        _fill([(12, 9.5), (21.5, 22), (13.2, 18)], 1.0), _fill([(12, 9.5), (21.5, 22), (20.5, 13)], 0.45),
        _fill([(12, 9.5), (2.5, 17.5), (9.6, 17.4)], 0.8), _fill([(12, 9.5), (2.5, 17.5), (5, 10.4)], 0.3),
        _fill([(11, 1.5), (13, 1.5), (13, 9.5), (11, 9.5)], 0.1)]
    return icons


@functools.cache
def _icons():
    return _define()


def names():
    return sorted(_icons())


# -----------------------------------------------------------------------------
# To pixels

def is_sign(name):
    """Whether an icon is of one tone. The others would be a blot when drawn in ink."""
    return len({shape[2] for shape in _icons().get(name, ())}) <= 1


def _inside(points, x, y):
    """Which of the samples ``x, y`` are inside a polygon (even-odd rule)."""
    result = np.zeros(x.shape, dtype=bool)
    count = len(points)
    for i in range(count):
        ax, ay = points[i]
        bx, by = points[(i + 1) % count]
        if ay == by:
            continue
        crosses = (ay > y) != (by > y)
        result ^= crosses & (x < (bx - ax) * (y - ay) / (by - ay) + ax)
    return result


def _near(points, closed, width, x, y):
    """Which samples are within half of ``width`` of a line with round ends."""
    result = np.zeros(x.shape, dtype=bool)
    pairs = list(zip(points, points[1:]))
    if closed:
        pairs.append((points[-1], points[0]))
    limit = (width / 2) ** 2
    for (ax, ay), (bx, by) in pairs:
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        t = np.clip(((x - ax) * dx + (y - ay) * dy) / length, 0.0, 1.0) if length > 0 else 0.0
        result |= (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2 <= limit
    return result


def pixels(name, size, style='PLAIN'):
    """Premultiplied linear RGBA of an icon, bottom row first, as an array of ``size, size, 4``."""
    count = size * _SAMPLES
    axis = (np.arange(count, dtype=np.float32) + 0.5) * (_GRID / count)
    x, y = np.meshgrid(axis, axis)
    canvas = np.zeros((count, count, 4), dtype=np.float32)
    ramp = [np.array(look.linear(tone), dtype=np.float32) for tone in _STYLES[style]]
    for shape in _icons()[name]:
        kind, points, tone = shape[:3]
        where = _inside(points, x, y) if kind == 'FILL' else _near(points, shape[4], shape[3], x, y)
        if tone is None:  # Cut a hole.
            canvas[where] = 0.0
            continue
        low, middle, high = ramp
        value = low + (middle - low) * tone * 2 if tone < 0.5 else middle + (high - middle) * (tone - 0.5) * 2
        canvas[where] = value
    return canvas.reshape(size, _SAMPLES, size, _SAMPLES, 4).mean(axis=(1, 3))


def upload(array):
    """A texture from an array of ``height, width, 4`` floats."""
    height, width = array.shape[:2]
    data = np.ascontiguousarray(array, dtype=np.float32).reshape(-1)
    return gpu.types.GPUTexture(
        (width, height), format='RGBA16F', data=gpu.types.Buffer('FLOAT', data.size, data))


_textures = {}


def texture(name, size, style='PLAIN'):
    key = (name, size, style, look.is_night())
    found = _textures.get(key)
    if found is None:
        if name not in _icons():
            raise KeyError("no icon named {!r}".format(name))
        found = _textures[key] = upload(pixels(name, size, style))
    return found


# -----------------------------------------------------------------------------
# Small pictures of materials

def material_ball(hex_code, *, metallic=0.0, roughness=0.5, glass=False, pattern=None, size=64):
    """A ball of a material under a studio lamp, so materials are chosen by sight."""
    key = ("ball", hex_code, metallic, roughness, glass, pattern, size)
    found = _textures.get(key)
    if found is not None:
        return found
    count = size * 3
    axis = (np.arange(count, dtype=np.float32) + 0.5) / count * 2 - 1
    x, y = np.meshgrid(axis * 1.06, axis * 1.06)
    inside = x * x + y * y <= 1.0
    z = np.sqrt(np.clip(1 - x * x - y * y, 0, 1))
    base = np.array(look.linear(hex_code)[:3], dtype=np.float32)
    base = np.broadcast_to(base, (count, count, 3)).copy()
    if pattern == 'WOOD':
        grain = np.sin((y * 9 + np.sin(x * 2.2 + 1) * 1.3) * 3.1) * 0.5 + 0.5
        base *= (0.62 + 0.5 * grain)[..., None]
    elif pattern == 'BRUSHED':
        base *= (0.9 + 0.1 * np.sin(y * 70))[..., None]
    elif pattern == 'STONE':
        rough = np.sin(x * 13 + np.sin(y * 9) * 2) * np.sin(y * 15 + np.sin(x * 11) * 2)
        base *= (0.88 + 0.16 * rough)[..., None]
    lamp = np.array(_norm((-0.5, 0.75, 0.65)))
    shade = np.clip(x * lamp[0] + y * lamp[1] + z * lamp[2], 0, 1)
    # Mirror the viewer's direction about the surface and see how near the lamp it lands.
    mirrored = np.clip(2 * z * (x * lamp[0] + y * lamp[1] + z * lamp[2]) - lamp[2], 0, 1)
    gloss = mirrored ** (2 + 90 * (1 - roughness) ** 2) * (1.15 - roughness)
    rim = (1 - z) ** 3
    if glass:
        color = base * (0.55 + 0.45 * shade[..., None]) + gloss[..., None] * 1.4
        opacity = np.clip(0.28 + rim * 0.9 + gloss, 0, 1)
    elif metallic > 0.5:
        sky = np.clip(0.5 + 0.9 * (2 * z * y), 0, 1) ** 1.6
        color = base * (0.18 + 1.05 * sky[..., None]) + base * gloss[..., None] * 1.6
        opacity = np.ones_like(z)
    else:
        color = base * (0.24 + 0.86 * shade[..., None]) + gloss[..., None] * 0.75 + rim[..., None] * 0.05
        opacity = np.ones_like(z)
    canvas = np.zeros((count, count, 4), dtype=np.float32)
    canvas[..., 3] = opacity * inside
    canvas[..., :3] = np.clip(color, 0, 1) * canvas[..., 3:]
    found = _textures[key] = upload(canvas.reshape(size, 3, size, 3, 4).mean(axis=(1, 3)))
    return found


def forget():
    _textures.clear()
