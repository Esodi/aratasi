# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Rooms, houses and what stands in them, ready made at any size: the everyday things that a scene needs around what it is about.

The front of a thing looks along -Y, its foot is at its origin, and it is exactly as large as was asked for. It can be put
against a wall of a room or around a table by name, so that nobody has to work out where that is.
"""

import json
import math
import types

import bpy
import numpy as np
from mathutils import Matrix, Vector

from .. import lighting, motion, stages
from . import carpentry, land, plants
from .base import ToolError, find, one_line, rounded, soft, vector
from .carpentry import Kit, on_wall, turned

SIZES = {  # Width, depth and height of a usual one.
    'CHAIR': (0.45, 0.53, 0.86), 'STOOL': (0.38, 0.38, 0.46), 'ARMCHAIR': (0.88, 0.88, 0.86), 'SOFA': (2.1, 0.92, 0.82), 'BENCH': (1.4, 0.38, 0.46),
    'TABLE': (1.6, 0.9, 0.74), 'DESK': (1.4, 0.7, 0.74), 'BED': (1.66, 2.12, 1.05), 'SHELF': (0.9, 0.3, 1.9), 'CABINET': (1.2, 0.45, 0.8),
    'LAMP': (0.42, 0.42, 1.6), 'PENDANT': (0.42, 0.42, 0.8), 'STREET_LAMP': (0.45, 1.3, 4.8), 'RUG': (2.4, 1.6, 0.012), 'PICTURE': (0.8, 0.035, 0.6), 'CURTAINS': (1.8, 0.12, 2.3),
    'SCREEN': (1.23, 0.06, 0.71), 'POT_PLANT': (0.6, 0.6, 1.1), 'STAIRS': (1.0, 3.2, 2.7), 'FENCE': (6.0, 0.09, 1.0), 'ROOM': (5.0, 4.0, 2.6), 'HOUSE': (10.0, 8.0, 6.2)}
SEAT = "aratasi_seat"  # On what somebody can sit on.
HUNG = {'PICTURE': 1.2, 'CURTAINS': 0.03, 'SCREEN': 0.95}  # How high above the floor they hang on a wall.
WALLS = ('FRONT', 'RIGHT', 'BACK', 'LEFT')
_TURNS = {'BACK': 0, 'LEFT': 90, 'FRONT': 180, 'RIGHT': -90}  # Of a thing with its back to that wall.
ROOM = "aratasi_room"


# -----------------------------------------------------------------------------
# To sit and to lie on

def _chair(kit, w, d, h, o):
    seat = min(0.455, 0.54 * h)
    leg, x, front, back = 0.036, w / 2 - 0.024, -d / 2 + 0.03, d / 2 - 0.085
    for side in (-1, 1):
        kit.bar(o.wood, (side * x, front, 0), (side * x, front + 0.012, seat - 0.03), leg, leg, 0.006)
        kit.bar(o.wood, (side * x, back + 0.045, 0), (side * x, back, seat), leg, leg, 0.006)
        kit.bar(o.wood, (side * x, back, seat - 0.02), (side * x, d / 2 - 0.022, h), leg, leg * 0.8, 0.006)
        kit.between(o.wood, (side * (x - 0.009), front, seat - 0.085), (side * (x + 0.009), back, seat - 0.028), 0.003, steps=1)
    kit.between(o.wood, (-x, front - 0.008, seat - 0.085), (x, front + 0.01, seat - 0.028), 0.003, steps=1)
    kit.between(o.wood, (-x, back - 0.008, seat - 0.085), (x, back + 0.01, seat - 0.028), 0.003, steps=1)
    if o.color:
        kit.between(o.wood, (-w / 2, -d / 2, seat - 0.03), (w / 2, back - 0.012, seat - 0.014), 0.005)
        kit.box(o.cloth, (0, (back - 0.02 - d / 2) / 2, seat + 0.004), (w - 0.02, back + d / 2 - 0.03, 0.04), 0.016, puff=0.008)
    else:
        kit.between(o.wood, (-w / 2, -d / 2, seat - 0.028), (w / 2, back - 0.012, seat), 0.009, along=0)

    def leaning(z):
        return back + (d / 2 - 0.022 - back) * (z - seat) / (h - seat)
    tilt = turned(x=-math.degrees(math.atan2(d / 2 - 0.022 - back, h - seat)))
    top = h - 0.06
    kit.box(o.wood, (0, leaning(top), top), (2 * x - leg * 0.6, 0.02, 0.1), 0.007, turn=tilt)
    low = seat + 0.35 * (h - seat)
    kit.box(o.wood, (0, leaning(low), low), (2 * x - leg * 0.6, 0.017, 0.035), 0.005, turn=tilt)
    for i in range(4):
        px = (i - 1.5) * (2 * x - 0.08) / 4
        kit.bar(o.wood, (px, leaning(low + 0.01), low + 0.01), (px, leaning(top - 0.04), top - 0.04), 0.03, 0.01, 0.003)


def _stool(kit, w, d, h, o):
    kit.lathe(o.wood, (0, 0, h - 0.035), [(w / 2 - 0.012, 0), (w / 2 - 0.003, 0.006), (w / 2, 0.017), (w / 2 - 0.004, 0.03), (w / 2 - 0.014, 0.035)], 40, along=0)
    for i in range(4):
        a = math.pi / 4 + i * math.pi / 2
        out = np.array([math.cos(a), math.sin(a), 0])
        kit.bar(o.wood, out * (w / 2 - 0.02), out * (w / 2 - 0.085) + (0, 0, h - 0.03), 0.032, 0.032, 0.008)
        b = a + math.pi / 2
        z = 0.32 * h if h < 0.6 else 0.36 * h
        reach = w / 2 - 0.02 - 0.065 * z / h
        kit.bar(o.wood, (math.cos(a) * reach, math.sin(a) * reach, z), (math.cos(b) * reach, math.sin(b) * reach, z), 0.02, 0.02, 0.006)


def _bench(kit, w, d, h, o):
    planks = max(int(round(d / 0.125)), 1)
    wide = d / planks
    for i in range(planks):
        kit.box(o.wood, (0, (i + 0.5) * wide - d / 2, h - 0.02), (w, wide - 0.008, 0.04), 0.007)
    stands = w / 2 - min(0.18, 0.2 * w)
    for x in [side * stands for side in (-1, 1)] + ([0] if w > 2.4 else []):
        kit.between(o.wood, (x - 0.018, -d / 2 + 0.045, 0.35 * h + 0.005), (x + 0.018, d / 2 - 0.045, 0.35 * h + 0.055), 0.005)
        kit.between(o.wood, (x - 0.03, -d / 2 + 0.03, h - 0.09), (x + 0.03, d / 2 - 0.03, h - 0.04), 0.006)
        for side in (-1, 1):
            kit.bar(o.wood, (x, side * (d / 2 - 0.025), 0), (x, side * (d / 2 - 0.075), h - 0.045), 0.055, 0.045, 0.007)
    kit.between(o.wood, (-stands, -0.02, 0.35 * h), (stands, 0.02, 0.35 * h + 0.06), 0.006)


def _sofa(kit, w, d, h, o):
    arm = min(0.2, 0.2 * w)
    legs, base, seat = 0.09, 0.3, min(0.45, 0.55 * h)
    kit.between(o.cloth, (-w / 2 + 0.02, -d / 2 + 0.03, legs), (w / 2 - 0.02, d / 2 - 0.02, base), 0.03)
    for side in (-1, 1):
        kit.between(o.cloth, (side * w / 2, -d / 2 + 0.005, legs + 0.01), (side * (w / 2 - arm), d / 2 - 0.02, min(0.62, 0.76 * h)), 0.055, steps=4)
        for y in (-d / 2 + 0.1, d / 2 - 0.1):
            kit.lathe(o.legs, (side * (w / 2 - 0.1), y, 0), [(0.014, 0), (0.024, legs + 0.02)], 14)
    kit.box(o.cloth, (0, d / 2 - 0.1, (legs + h - 0.05) / 2 + 0.01), (w - 0.06, 0.17, h - 0.07 - legs), 0.055, steps=4)
    inner = w - 2 * arm
    count = max(int(round(inner / 0.72)), 1)
    each = inner / count
    front, back = -d / 2, d / 2 - 0.2
    for i in range(count):
        x = -inner / 2 + (i + 0.5) * each
        kit.box(o.cloth, (x, (front + back) / 2, (base + seat) / 2 + 0.01), (each + 0.003, back - front, seat - base + 0.03), 0.035, steps=4, puff=0.02)
        kit.box(o.cloth, (x, back - 0.05, (seat + h) / 2 + 0.005), (each - 0.012, 0.19, h - seat + 0.01), 0.07, steps=4, turn=turned(x=-9))


def _bed(kit, w, d, h, o):
    rail, lies = 0.3, min(0.52, 0.55 * h)
    kit.between(o.wood, (-w / 2, d / 2 - 0.05, 0.0), (w / 2, d / 2, h), 0.012)
    for side in (-1, 1):
        kit.between(o.wood, (side * w / 2, -d / 2 + 0.02, rail - 0.16), (side * (w / 2 - 0.028), d / 2 - 0.05, rail), 0.006)
        kit.between(o.wood, (side * (w / 2 - 0.002), -d / 2 + 0.002, 0), (side * (w / 2 - 0.07), -d / 2 + 0.07, rail + 0.01), 0.008)
    kit.between(o.wood, (-w / 2 + 0.03, -d / 2, rail - 0.16), (w / 2 - 0.03, -d / 2 + 0.028, rail), 0.006)
    kit.between(o.linen, (-w / 2 + 0.035, -d / 2 + 0.035, rail - 0.1), (w / 2 - 0.035, d / 2 - 0.055, lies), 0.05, steps=4)
    # The blanket hangs over both sides and lies in soft folds.
    long_ = 0.66 * d
    many, wide = 90, 90
    u, v = np.meshgrid(np.linspace(0, 1, many), np.linspace(0, 1, wide), indexing="ij")
    half, drop = w / 2 - 0.012, lies - rail + 0.1
    across = (u - 0.5) * 2 * (half + drop)
    over = np.clip(np.abs(across) - half, 0, None)
    x = np.sign(across) * (np.minimum(np.abs(across), half) + 0.012 * np.sin(np.clip(over / 0.05, 0, math.pi / 2)))
    y = -d / 2 + 0.02 + v * long_
    fold = sum(a * np.sin(p * across + q * y + s) for a, p, q, s in ((0.006, 4.1, 9.0, 0.3), (0.005, 11.0, -5.0, 1.0), (0.0035, 7.0, 21.0, 2.0), (0.002, 31.0, 13.0, 0.5)))
    z = lies + 0.03 - over + (fold + 0.01) * (over <= 0)
    x = x + np.sign(across) * np.where(over > 0, 0.008 * (1 + np.sin(26 * y)), 0)
    edge = np.clip(v * long_ / 0.04, 0, 1)
    z = np.where(over > 0, z, lies + (z - lies) * np.sqrt(edge))
    top = np.stack([x, y, z], axis=2).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(many - 1), np.arange(wide - 1), indexing="ij")
    first = (i * wide + j).ravel()
    grain = np.stack([across.ravel(), y.ravel(), z.ravel() * 0], axis=1)
    kit.put(o.cloth, top, np.stack([first, first + wide, first + wide + 1, first + 1], axis=1), grain, tint=0.5)
    kit.box(o.linen, (0, -d / 2 + 0.02 + long_ + 0.03, lies + 0.032), (2 * half - 0.02, 0.24, 0.066), 0.03, steps=3)
    count = 1 if w < 1.25 else 2
    for i in range(count):
        kit.box(o.linen, ((i - (count - 1) / 2) * (w - 0.1) / count, d / 2 - 0.29, lies + 0.075), (min((w - 0.16) / count, 0.76), 0.42, 0.17), 0.05,
                steps=4, puff=0.07, turn=turned(x=13, z=float(kit.chance.uniform(-3, 3))))


# -----------------------------------------------------------------------------
# To put things on and into

def _table(kit, w, d, h, o):
    if o.round:
        thick = 0.03
        kit.lathe(o.wood, (0, 0, h - thick), [(w / 2 - 0.02, 0), (w / 2 - 0.004, 0.007), (w / 2, 0.018), (w / 2 - 0.006, thick)], 72, along=0)
        foot = min(0.3 * w, 0.4)
        kit.lathe(o.wood, (0, 0, 0), [(foot, 0), (foot, 0.018), (foot * 0.85, 0.032), (0.06, 0.07), (0.042, 0.16), (0.055, 0.5 * h), (0.04, h - 0.12), (0.12, h - thick)], 40)
        return
    thick = 0.032 if h > 0.6 else 0.028
    leg = 0.062 if h > 0.6 else 0.048
    kit.between(o.wood, (-w / 2, -d / 2, h - thick), (w / 2, d / 2, h), 0.006, along=0, steps=3)
    x, y = w / 2 - leg / 2 - 0.045, d / 2 - leg / 2 - 0.045
    deep = 0.08 if h > 0.6 else 0.05
    for a in (-1, 1):
        for b in (-1, 1):
            kit.bar(o.wood, (a * x, b * y, 0), (a * x, b * y, h - thick), leg, leg, 0.007)
        kit.between(o.wood, (-x, a * y - 0.011, h - thick - deep), (x, a * y + 0.011, h - thick), 0.002, steps=1)
        kit.between(o.wood, (a * x - 0.011, -y, h - thick - deep), (a * x + 0.011, y, h - thick), 0.002, steps=1)


def _handle(kit, made, middle, long_, upright=False):
    x, y, z = middle
    half = np.array([0, 0, long_ / 2]) if upright else np.array([long_ / 2, 0, 0])
    at = np.array([x, y, z])
    out = np.array([0, -0.026, 0])
    kit.pipe(made, [at - half + out * 0, at - half + out * 0.8, at - half * 0.94 + out, at + half * 0.94 + out, at + half + out * 0.8, at + half], 0.0052)


def _drawers(kit, o, low, high, count, handles):
    """A chest with drawers in its front."""
    kit.between(o.wood, low, (high[0], high[1], high[2]), 0.003, steps=1)
    tall = (high[2] - low[2]) / count
    for i in range(count):
        z = low[2] + (i + 0.5) * tall
        kit.box(o.wood, ((low[0] + high[0]) / 2, low[1] - 0.007, z), (high[0] - low[0] - 0.012, 0.018, tall - 0.008), 0.003, along=0, steps=1)
        _handle(kit, handles, ((low[0] + high[0]) / 2, low[1] - 0.016, z), min(0.14, 0.4 * (high[0] - low[0])))


def _desk(kit, w, d, h, o):
    kit.between(o.wood, (-w / 2, -d / 2, h - 0.03), (w / 2, d / 2, h), 0.005, along=0, steps=3)
    wide = min(0.42, 0.34 * w)
    _drawers(kit, o, np.array([w / 2 - wide - 0.03, -d / 2 + 0.05, 0.06]), np.array([w / 2 - 0.03, d / 2 - 0.03, h - 0.03]), 3, o.metal)
    for x in (w / 2 - wide, w / 2 - 0.07):
        for y in (-d / 2 + 0.1, d / 2 - 0.08):
            kit.between(o.legs, (x - 0.02, y - 0.02, 0), (x + 0.02, y + 0.02, 0.07), 0.003, steps=1)
    for y in (-d / 2 + 0.06, d / 2 - 0.06):
        kit.bar(o.wood, (-w / 2 + 0.06, y, 0), (-w / 2 + 0.06, y, h - 0.03), 0.05, 0.05, 0.006)
    kit.between(o.wood, (-w / 2 + 0.05, d / 2 - 0.06, h - 0.32), (w / 2 - wide - 0.03, d / 2 - 0.045, h - 0.03), 0.002, steps=1)


def _shelf(kit, w, d, h, o):
    board = 0.022
    for side in (-1, 1):
        kit.between(o.wood, (side * w / 2, -d / 2, 0), (side * (w / 2 - board), d / 2, h), 0.0025, steps=1)
    kit.between(o.wood, (-w / 2 + board, d / 2 - 0.008, 0.06), (w / 2 - board, d / 2 - 0.002, h - 0.01), 0, along=2)
    count = max(int(round((h - 0.08) / 0.34)), 1)
    levels = np.linspace(0.07, h - board / 2, count + 1)
    inner = w - 2 * board
    for z in levels:
        kit.between(o.wood, (-inner / 2, -d / 2 + 0.003, z - board / 2), (inner / 2, d / 2 - 0.008, z + board / 2), 0.002, steps=1)
    if o.empty:
        return
    middles, sizes = [], []
    for low, high in zip(levels, levels[1:]):
        room, floor = high - low - board, low + board / 2
        x, end = -inner / 2 + 0.004, inner / 2 - 0.004
        full = x + (end - x) * kit.chance.uniform(0.55, 1.0)
        while True:
            thick = kit.chance.uniform(0.014, 0.046)
            if x + thick > full:
                break
            tall = min(room - 0.02, kit.chance.uniform(0.19, 0.29))
            deep = min(d - 0.05, tall * kit.chance.uniform(0.66, 0.78))
            middles.append((x + thick / 2, -d / 2 + 0.018 + deep / 2 + kit.chance.uniform(0, 0.012), floor + tall / 2))
            sizes.append((thick - 0.0012, deep, tall))
            x += thick
        left = end - x
        if left > 0.2:  # A small pile lies beside them.
            z = floor
            for _ in range(int(kit.chance.integers(2, 5))):
                thick, wide = kit.chance.uniform(0.016, 0.034), min(left - 0.03, kit.chance.uniform(0.17, 0.24))
                middles.append((end - left / 2 + kit.chance.uniform(-0.006, 0.006), -d / 2 + 0.03 + min(d - 0.06, 0.16) / 2, z + thick / 2))
                sizes.append((wide, min(d - 0.06, 0.16), thick - 0.001))
                z += thick
    kit.many(o.books, middles, sizes, along=2)


def _cabinet(kit, w, d, h, o):
    foot, front = 0.09, -d / 2 + 0.019
    kit.between(o.wood, (-w / 2 + 0.004, front, foot), (w / 2 - 0.004, d / 2, h - 0.024), 0.002, along=2 if h > 1.4 else 0, steps=1)
    kit.between(o.wood, (-w / 2, -d / 2, h - 0.026), (w / 2, d / 2, h), 0.004, along=0)
    for x in (-w / 2 + 0.07, w / 2 - 0.07):
        for y in (-d / 2 + 0.07, d / 2 - 0.06):
            kit.lathe(o.legs, (x, y, 0), [(0.013, 0), (0.021, foot + 0.005)], 14)
    count = max(int(round(w / 0.5)), 1)
    each = (w - 0.012) / count
    low, high = foot + 0.004, h - 0.03
    drawer = 0.17 if 0.7 < h < 1.4 else 0.0
    for i in range(count):
        x = -w / 2 + 0.006 + (i + 0.5) * each
        kit.between(o.wood, (x - each / 2 + 0.002, front - 0.017, low), (x + each / 2 - 0.002, front + 0.001, high - drawer), 0.0025, along=2, steps=1)
        frame = 0.062
        # A raised frame around a field, as doors have it.
        for a, b in (((x - each / 2 + 0.002, low), (x - each / 2 + frame, high - drawer)), ((x + each / 2 - frame, low), (x + each / 2 - 0.002, high - drawer)),
                     ((x - each / 2 + frame, low), (x + each / 2 - frame, low + frame)), ((x - each / 2 + frame, high - drawer - frame), (x + each / 2 - frame, high - drawer))):
            kit.between(o.wood, (a[0], front - 0.0235, a[1]), (b[0], front - 0.016, b[1]), 0.002, steps=1)
        side = 1 if i % 2 == 0 and i < count - 1 or count == 1 else -1
        _handle(kit, o.metal, (x + side * (each / 2 - 0.034), front - 0.022, low + (high - drawer - low) * (0.72 if h < 1.4 else 0.5)), 0.13, True)
        if drawer:
            kit.between(o.wood, (x - each / 2 + 0.002, front - 0.0235, high - drawer + 0.004), (x + each / 2 - 0.002, front + 0.001, high), 0.003, along=0, steps=1)
            _handle(kit, o.metal, (x, front - 0.022, high - drawer / 2), 0.13)


# -----------------------------------------------------------------------------
# Around them

def _lamp(kit, w, d, h, o):
    tall = min(0.27, 0.4 * h) if h > 0.9 else 0.42 * h
    low = h - tall
    if h > 0.9:
        kit.lathe(o.metal, (0, 0, 0), [(0.135, 0), (0.135, 0.012), (0.125, 0.018), (0.02, 0.026), (0.011, 0.05), (0.011, low + 0.06)], 40)
    else:
        kit.lathe(o.glaze, (0, 0, 0), [(0.2 * w, 0), (0.21 * w, 0.012), (0.27 * w, 0.18 * h), (0.25 * w, 0.32 * h), (0.09 * w, 0.48 * h), (0.045 * w, 0.54 * h), (0.045 * w, low + 0.02)], 40)
    one, two, thin = w / 2, 0.36 * w, 0.0025
    turn = np.arange(56) / 56 * math.tau
    rings = [(one, low), (two, h), (two - thin, h), (one - thin, low)]
    points = np.concatenate([np.stack([r * np.cos(turn), r * np.sin(turn), np.full(56, z)], axis=1) for r, z in rings])
    a = np.arange(56)
    b = (a + 1) % 56
    kit.put(o.shade, points, np.concatenate([np.stack([a + 56 * i, b + 56 * i, b + 56 * ((i + 1) % 4), a + 56 * ((i + 1) % 4)], axis=1) for i in range(4)]))
    kit.lathe(o.bulb, (0, 0, low + 0.3 * tall), [(0.012, 0), (0.027, 0.03), (0.03, 0.05), (0.02, 0.075), (0.004, 0.085)], 18)
    for i in range(3):
        turn = i * math.tau / 3
        kit.bar(o.metal, (0, 0, low + 0.045), (math.cos(turn) * (one - 0.004), math.sin(turn) * (one - 0.004), low + 0.012), 0.004, 0.004)
    o.light = (0, 0, low + 0.65 * tall + 0.043, 40.0 if h > 0.9 else 18.0, 'POINT', 0.04)


def _pendant(kit, w, d, h, o):
    """It hangs from the ceiling: its top is there."""
    tall = min(0.24, 0.5 * h)
    kit.lathe(o.legs, (0, 0, h - 0.025), [(0.05, 0), (0.05, 0.02), (0.035, 0.025)], 28)
    kit.pipe(o.legs, [(0, 0, 0.8 * tall), (0, 0, h - 0.02)], 0.0035, 8)
    outline = [(w / 2, 0), (0.49 * w, 0.25 * tall), (0.43 * w, 0.5 * tall), (0.3 * w, 0.75 * tall), (0.13 * w, 0.93 * tall), (0.03, tall)]
    turn = np.arange(56) / 56 * math.tau
    rings = outline + [(max(r - 0.004, 0.01), z - 0.004 if i else 0) for i, (r, z) in reversed(list(enumerate(outline)))]
    points = np.concatenate([np.stack([r * np.cos(turn), r * np.sin(turn), np.full(56, z)], axis=1) for r, z in rings])
    a, b, many = np.arange(56), (np.arange(56) + 1) % 56, len(rings)
    kit.put(o.metal if not o.color else o.glaze, points,
            np.concatenate([np.stack([a + 56 * i, b + 56 * i, b + 56 * ((i + 1) % many), a + 56 * ((i + 1) % many)], axis=1) for i in range(many)]))
    kit.lathe(o.bulb, (0, 0, 0.4 * tall), [(0.004, 0), (0.026, 0.02), (0.03, 0.045), (0.02, 0.075), (0.013, 0.1)], 18)
    o.light = (0, 0, 0.4 * tall - 0.045, 70.0, 'POINT', 0.05)


def _street_lamp(kit, w, d, h, o):
    back = d / 2 - 0.12
    kit.lathe(o.legs, (0, back, 0), [(0.12, 0), (0.12, 0.05), (0.09, 0.09), (0.085, 0.5), (0.055, 0.56), (0.042, h - 0.5)], 24)
    arm = [(0, back, h - 0.55), (0, back - 0.03, h - 0.3), (0, back - 0.16, h - 0.13), (0, back - 0.4, h - 0.07), (0, -d / 2 + 0.35, h - 0.06)]
    kit.pipe(o.legs, arm, 0.028, 14)
    kit.between(o.legs, (-w / 2 + 0.1, -d / 2, h - 0.1), (w / 2 - 0.1, -d / 2 + 0.55, h), 0.03)
    kit.between(o.bulb, (-w / 2 + 0.13, -d / 2 + 0.03, h - 0.112), (w / 2 - 0.13, -d / 2 + 0.52, h - 0.09), 0.004, steps=1)
    kit.between(o.legs, (-w / 2, back - 0.1, 0), (w / 2, back + 0.1, 0.02), 0.005, steps=1)
    o.light = (0, -d / 2 + 0.27, h - 0.2, 350.0, 'SPOT', 0.15)


def _rug(kit, w, d, h, o):
    kit.box(o.cloth, (0, 0, 0.45 * h), (w, d, 0.9 * h), 0.4 * h)
    line = min(0.05, 0.05 * min(w, d))
    for inset in (0.07, 0.115):
        a, b = w / 2 - inset * min(w, d), d / 2 - inset * min(w, d)
        thin = line * (1 if inset < 0.1 else 0.3)
        kit.many(o.linen, [(0, -b, h * 0.9), (0, b, h * 0.9), (-a, 0, h * 0.9), (a, 0, h * 0.9)],
                 [(2 * a + thin, thin, 0.2 * h), (2 * a + thin, thin, 0.2 * h), (thin, 2 * b - thin, 0.2 * h), (thin, 2 * b - thin, 0.2 * h)])


def _picture(kit, w, d, h, o):
    edge = min(0.035, 0.12 * min(w, h))
    for side in (-1, 1):
        kit.between(o.wood, (side * w / 2, -d / 2, 0), (side * (w / 2 - edge), d / 2, h), 0.003, steps=1)
        z = 0 if side < 0 else h
        kit.between(o.wood, (-w / 2 + edge, -d / 2, z), (w / 2 - edge, d / 2, z - side * edge), 0.003, steps=1)
    kit.between(o.linen, (-w / 2 + edge, -d / 2 + 0.012, edge), (w / 2 - edge, d / 2 - 0.004, h - edge))
    rim = edge + 0.1 * min(w, h)
    points = np.array([[-w / 2 + rim, 0, rim], [w / 2 - rim, 0, rim], [w / 2 - rim, 0, h - rim], [-w / 2 + rim, 0, h - rim]]) + (0, -d / 2 + 0.0112, 0)
    kit.put(o.art, points, np.array([[0, 1, 2, 3]]), points[:, [0, 2, 1]] + kit.chance.uniform(-20, 20, 3))


def _curtains(kit, w, d, h, o):
    kit.pipe(o.metal, [(-w / 2 + 0.02, 0, h - 0.025), (w / 2 - 0.02, 0, h - 0.025)], 0.011, 14)
    for side in (-1, 1):
        kit.lathe(o.metal, (side * (w / 2 - 0.018), 0, h - 0.05), [(0.004, 0), (0.017, 0.01), (0.022, 0.025), (0.017, 0.04), (0.004, 0.05)], 16)
        wide = 0.27 * w
        many, tall = 140, 24
        u, v = np.meshgrid(np.linspace(0, 1, many), np.linspace(0, 1, tall), indexing="ij")
        folds = max(int(round(wide / 0.07)), 3)
        deep = min(d / 2 - 0.004, 0.045) * (0.72 + 0.28 * (1 - v)) * (1 + 0.25 * np.sin(5 * u + side))
        y = np.sin(u * math.tau * folds + 0.4 * np.sin(3 * v + u * 9)) * deep / 1.25
        x = side * (w / 2 - 0.03 - wide * u * (0.93 + 0.07 * (1 - v)))
        z = v * (h - 0.04)
        points = np.stack([x, y, z], axis=2).reshape(-1, 3)
        i, j = np.meshgrid(np.arange(many - 1), np.arange(tall - 1), indexing="ij")
        first = (i * tall + j).ravel()
        quad = np.stack([first, first + 1, first + tall + 1, first + tall], axis=1)
        kit.put(o.cloth, points, quad if side > 0 else quad[:, ::-1], np.stack([u * wide * 1.6, v * h, u * 0], axis=2).reshape(-1, 3), tint=0.5)


def _screen(kit, w, d, h, o):
    kit.between(o.legs, (-w / 2, -d / 2, 0), (w / 2, -d / 2 + 0.028, h), 0.004)
    kit.between(o.legs, (-w / 3, -d / 2 + 0.02, 0.2 * h), (w / 3, d / 2, 0.8 * h), 0.008)
    points = np.array([[-w / 2 + 0.01, 0, 0.018], [w / 2 - 0.01, 0, 0.018], [w / 2 - 0.01, 0, h - 0.01], [-w / 2 + 0.01, 0, h - 0.01]]) + (0, -d / 2 - 0.0003, 0)
    kit.put(o.dark, points, np.array([[0, 1, 2, 3]]))


def _pot_plant(kit, w, d, h, o):
    pot = min(0.32 * h, 0.4)
    wide = min(0.21 * h, 0.3 * w + 0.05)
    bark, leaves = plants._bark("Stalks", (0.07, 0.075, 0.03), (0.16, 0.2, 0.07), h), plants._leaf("House plant", (0.02, 0.085, 0.02), (0.07, 0.21, 0.045), 0.2, 0.32)
    kit.look(bark)
    kit.look(leaves)
    begin = len(kit.points)
    plants._broadleaf(kit, h - 0.8 * pot, kit.chance, clear=0.2, thick=0.011, open_=0.7, hang=0.03, leaves=620, leaf=0.15 * h, bare=False, stems=6, wide=0.34)
    kit.points[begin:] = [p + (0, 0, 0.82 * pot) for p in kit.points[begin:]]
    kit.lathe(o.glaze, (0, 0, 0), [(0.7 * wide, 0), (0.72 * wide, 0.01), (0.97 * wide, pot - 0.03), (wide, pot - 0.028), (wide, pot), (0.9 * wide, pot), (0.86 * wide, 0.86 * pot)], 48)
    kit.lathe(o.soil, (0, 0, 0.8 * pot), [(0.88 * wide, 0), (0.88 * wide, 0.05 * pot), (0.3 * wide, 0.09 * pot)], 32)


def _stairs(kit, w, d, h, o):
    steps = max(int(round(h / 0.175)), 1)
    rise, run = h / steps, d / steps
    for i in range(steps):
        low, y = i * rise, -d / 2 + i * run
        kit.between(o.wall, (-w / 2 + 0.015, y + 0.02, 0 if i < 2 else low - rise), (w / 2 - 0.015, d / 2, low + rise - 0.03))
        kit.between(o.wood, (-w / 2, y, low + rise - 0.032), (w / 2, min(y + run + 0.03, d / 2), low + rise), 0.006, along=0, steps=1)
    o.words = "{:d} steps, each {:.3g} m high and {:.3g} m deep; it goes up from its front to its back".format(steps, rise, run)


def _fence(kit, w, d, h, o):
    """Posts, rails and pales along a line, each at the height of the ground there."""
    line = o.line if o.line is not None else [Vector((-w / 2 + 0.05, 0, 0)), Vector((w / 2 - 0.05, 0, 0))]
    pales = []
    for a, b in zip(line, line[1:]):
        long_ = (b - a).to_2d().length
        if long_ < 0.05:
            continue
        way = ((b - a).to_2d() / long_).to_3d()
        angle = turned(z=math.degrees(math.atan2(way.y, way.x)))
        many = max(int(round(long_ / 2.0)), 1)
        spots = [a + way * (long_ * i / many) for i in range(many + 1)]
        spots = [Vector((p.x, p.y, o.level(p.x, p.y))) for p in spots]
        for p in spots:
            kit.box(o.wood, (p.x, p.y, p.z + h / 2 - 0.1), (0.09, 0.09, h + 0.2), 0.008, turn=angle, along=2, steps=1)
        aside = np.array([way.y, -way.x, 0]) * 0.03
        for p, q in zip(spots, spots[1:]):
            for z in (0.25 * h, 0.75 * h):
                kit.bar(o.wood, np.array(p) + (0, 0, z) + aside * 0.2, np.array(q) + (0, 0, z) + aside * 0.2, 0.03, 0.07, 0.003)
        count = max(int(long_ / 0.135), 1)
        for i in range(count):
            p = a + way * (long_ * (i + 0.5) / count)
            pales.append((p, angle, aside))
    for p, angle, aside in pales:
        z = o.level(p.x, p.y)
        tall = h * 0.92 - 0.05 + float(kit.chance.uniform(-0.006, 0.006))
        kit.box(o.wood, np.array((p.x, p.y, z + 0.05 + tall / 2)) + aside, (0.085, 0.018, tall), 0, turn=angle, along=2)


# -----------------------------------------------------------------------------
# Rooms and houses

_USUAL = {'DOOR': (0.95, 2.1, 0.0), 'WINDOW': (1.3, 1.25, 0.9), 'GAP': (1.4, 2.2, 0.0)}


def _along(side, at):
    """From the place on a wall in the directions of the house to metres to the right for someone outside."""
    return at if side in {'FRONT', 'RIGHT'} else -at


def _openings(asked, wide, deep, thick, floor, top, storeys=1, storey=0.0):
    """Doors and windows with their places, checked. Gives for each a dictionary."""
    found = []
    for i, given in enumerate(asked):
        kind, side = given["kind"], given["wall"]
        usual = _USUAL[kind]
        long_ = (wide if side in {'FRONT', 'BACK'} else deep) - 2 * thick
        w, h = float(given.get("width", min(usual[0], 0.8 * long_))), float(given.get("height", usual[1]))
        level = int(given.get("floor", 1)) - 1
        if not 0 <= level < storeys:
            raise ToolError("openings[{:d}] is on floor {:d}, but there are {:d}".format(i, level + 1, storeys))
        base = floor + level * storey
        sill = float(given.get("sill", usual[2])) if kind == 'WINDOW' else 0.0
        limit = (base + storey if storeys > 1 else top) - 0.08
        h = min(h, limit - base - sill) if "height" not in given else h
        at = float(given.get("at", 0.0))
        if abs(at) + w / 2 > long_ / 2 + 1e-6 or base + sill + h > limit + 0.08 + 1e-6 or w <= 0.05 or h <= 0.05:
            raise ToolError("openings[{:d}] does not fit: the {:s} wall reaches from {:.3g} to {:.3g} m and is {:.3g} m high inside. at is the middle of the opening, "
                            "along x for FRONT and BACK and along y for LEFT and RIGHT".format(i, side, -long_ / 2, long_ / 2, limit + 0.08 - base))
        for other in found:
            if other["wall"] == side and abs(other["at"] - at) < (other["width"] + w) / 2 and other["low"] < base + sill + h and base + sill < other["high"]:
                raise ToolError("openings[{:d}] overlaps another one on the {:s} wall".format(i, side))
        found.append({"kind": kind, "wall": side, "at": at, "width": w, "low": base + sill, "high": base + sill + h})
    return found


def _fill(kit, o, wide, deep, thick, openings, floor):
    """Frames, glass and sills into the holes of the walls. Doors are things of their own, so that they can be opened."""
    frames, panes, sills, lit = [], [], [], []

    def piece(kept, side, along, out, z, long_, thin, tall):
        kept.append((on_wall(side, wide, deep, along, out, z), (long_, thin, tall) if side in {'FRONT', 'BACK'} else (thin, long_, tall)))
    for hole in openings:
        side, along, w = hole["wall"], _along(hole["wall"], hole["at"]), hole["width"]
        low, high = hole["low"], hole["high"]
        tall, z = high - low, (low + high) / 2
        if hole["kind"] == 'WINDOW':
            bar = min(0.055, 0.1 * w)
            out = -thick * 0.45
            for s in (-1, 1):
                piece(frames, side, along + s * (w - bar) / 2, out, z, bar, 0.06, tall)
                piece(frames, side, along, out, z + s * (tall - bar) / 2, w - 2 * bar, 0.06, bar)
            across = max(int(round(w / 0.7)), 1)
            for i in range(1, across):
                piece(frames, side, along - w / 2 + w * i / across, out, z, 0.045, 0.05, tall - 2 * bar)
            if tall > 1.0 and not o.plain:
                piece(frames, side, along, out, low + 0.68 * tall, w - 2 * bar, 0.045, 0.03)
            piece(lit if o.lit and kit.chance.random() < 0.6 else panes, side, along, out, z, w - 1.5 * bar, 0.008, tall - 1.5 * bar)
            if o.outside:
                piece(sills, side, along, 0.02, low - 0.018, w + 0.1, 0.09, 0.036)
            if not o.plain:
                piece(sills, side, along, -thick - 0.05, low - 0.014, w + 0.08, 0.16, 0.028)
        elif hole["kind"] == 'DOOR':
            faces = (0.006, -thick - 0.006) if o.outside else (-thick - 0.006,)
            middle, through = (-thick / 2, thick + 0.024) if o.outside else (-thick / 2 - 0.006, thick + 0.012)
            for s in (-1, 1):
                piece(frames, side, along + s * (w / 2 - 0.02), middle, z, 0.04, through, tall)
                for face in faces:
                    piece(frames, side, along + s * (w / 2 + 0.03), face, z + 0.03, 0.07, 0.014, tall + 0.06)
            piece(frames, side, along, middle, high - 0.02, w - 0.08, through, 0.04)
            for face in faces:
                piece(frames, side, along, face, high + 0.03, w - 0.01, 0.014, 0.06)
    for made, kept in ((o.frame, frames), (o.pane, panes), (o.stone, sills), (o.lit, lit)):
        if kept:
            kit.many(made, [k[0] for k in kept], [k[1] for k in kept])


def _door_leaf(name, wide, tall, wood, metal, seed):
    """A door whose origin is at its hinge, at its foot. It reaches along +X, and its outer side looks along -Y."""
    kit = Kit(seed)
    thick = 0.042
    kit.between(wood, (0, -thick / 2 + 0.008, 0.004), (wide, thick / 2 - 0.008, tall), 0.0, along=2)
    edge = min(0.115, 0.18 * wide)
    middle = 0.45 * tall
    for a, b in (((0, 0.004), (edge, tall)), ((wide - edge, 0.004), (wide, tall)), ((edge, 0.004), (wide - edge, 0.2)), ((edge, tall - edge), (wide - edge, tall)),
                 ((edge, middle), (wide - edge, middle + edge))):
        kit.between(wood, (a[0], -thick / 2, a[1]), (b[0], thick / 2, b[1]), 0.003, steps=1)
    z = min(1.03, 0.5 * tall)
    for side in (-1, 1):
        y = side * thick / 2
        kit.lathe_out(metal, (wide - 0.06, y, z), side, 0.026, 0.008)
        kit.pipe(metal, [(wide - 0.06, y, z), (wide - 0.06, y + side * 0.045, z), (wide - 0.075, y + side * 0.052, z), (wide - 0.18, y + side * 0.052, z)], 0.0085, 12)
    return kit.object(name)


def _doors(house, name, wide, deep, thick, openings, o, seed):
    names = []
    for hole in [hole for hole in openings if hole["kind"] == 'DOOR']:
        w, tall = hole["width"] - 0.086, hole["high"] - hole["low"] - 0.044
        leaf = _door_leaf("{:s} door{:s}".format(name, "" if len(names) == 0 else " {:d}".format(len(names) + 1)), w, tall, o.door, o.metal, seed + len(names))
        along = _along(hole["wall"], hole["at"])
        leaf.parent = house
        leaf.location = on_wall(hole["wall"], wide, deep, along - w / 2, -thick / 2, hole["low"])
        leaf.rotation_euler = (0, 0, {'FRONT': 0, 'RIGHT': math.pi / 2, 'BACK': math.pi, 'LEFT': -math.pi / 2}[hole["wall"]])
        names.append(leaf.name)
    return names


def _room(name, w, d, h, o, args, seed):
    kit, thick = Kit(seed), min(0.12, 0.08 * min(w, d))
    asked = args.get("openings")
    left_out = set(args["open"]) if "open" in args else {'FRONT', 'TOP'} - {hole.get("wall") for hole in asked or ()}  # A wall that is to have a window is there.
    if asked is None:
        asked = [{"kind": 'WINDOW', "wall": 'LEFT'}, {"kind": 'DOOR', "wall": 'BACK', "at": min(0.28 * w, w / 2 - thick - 0.6)}]
        asked = [a for a in asked if a["wall"] not in left_out]
    openings = _openings(asked, w, d, thick, 0.0, h)
    for hole in openings:
        if hole["wall"] in left_out:
            raise ToolError("the {0:s} side is left open, so it cannot have a door or window. Put that into another wall ({1:s}), or take {0:s} out of open".format(
                hole["wall"], ", ".join(wall for wall in WALLS if wall not in left_out)))
    holes = {side: [(_along(side, a["at"]) - a["width"] / 2, _along(side, a["at"]) + a["width"] / 2, a["low"], a["high"]) for a in openings if a["wall"] == side] for side in WALLS}
    carpentry.walls(kit, w, d, 0.0, h, thick, holes, o.wall, o.wall, left_out)
    x0, x1 = -w / 2 + (0 if 'LEFT' in left_out else thick * 0.5), w / 2 - (0 if 'RIGHT' in left_out else thick * 0.5)
    y0, y1 = -d / 2 + (0 if 'FRONT' in left_out else thick * 0.5), d / 2 - (0 if 'BACK' in left_out else thick * 0.5)
    points = np.array([[x0, y0, 0.0], [x1, y0, 0], [x1, y1, 0], [x0, y1, 0]])
    kit.put(o.floor, points, np.array([[0, 1, 2, 3]]), points if w >= d else points[:, [1, 0, 2]])
    if 'TOP' not in left_out:
        kit.between(o.ceiling, (x0, y0, h - 0.0), (x1, y1, h - 0.03))
    strips = []
    for side in WALLS:
        if side in left_out:
            continue
        long_ = (w if side in {'FRONT', 'BACK'} else d) / 2 - thick
        begin = -long_
        for a, b in sorted((_along(side, a["at"]) - a["width"] / 2 - 0.065, _along(side, a["at"]) + a["width"] / 2 + 0.065) for a in openings if a["wall"] == side and a["low"] < 0.05) + [(long_, long_)]:
            if a - begin > 0.02:
                strips.append((side, begin, a))
            begin = b
    kit.many(o.frame, [on_wall(s, w, d, (a + b) / 2, -thick - 0.006, 0.04) for s, a, b in strips],
             [(b - a, 0.012, 0.08) if s in {'FRONT', 'BACK'} else (0.012, b - a, 0.08) for s, a, b in strips]) if strips else None
    _fill(kit, o, w, d, thick, openings, 0.0)
    room = kit.object(name)
    inner = [w - 2 * thick, d - 2 * thick, h, 0.0]
    room[ROOM] = json.dumps({"inner": inner, "open": sorted(left_out), "openings": openings})
    doors = _doors(room, name, w, d, thick, openings, o, seed)
    said = "inside x {:.3g} to {:.3g}, y {:.3g} to {:.3g}, floor at z 0 of its own".format(-inner[0] / 2, inner[0] / 2, -inner[1] / 2, inner[1] / 2)
    if left_out:
        said += "; left open to look in: {:s} (open: [] closes it all around)".format(", ".join(sorted(left_out)))
    return room, said + _told(openings, doors) + ". Put things in it with furnish, room and wall"


def _told(openings, doors):
    words = ["{:s} {:s} at {:.3g}".format(a["wall"], a["kind"].lower(), a["at"]) for a in openings[:8]]
    said = "; openings: {:s}{:s}".format(", ".join(words), " and {:d} more".format(len(openings) - 8) if len(openings) > 8 else "") if openings else ""
    if doors:
        said += "; {:s}: closed, with the origin at the hinge, so turning z by 80 to 100 degrees or animating that opens it".format(
            ", ".join('"{:s}"'.format(one_line(name)) for name in doors[:4]))
    return said


def _house(name, w, d, h, o, args, seed):
    kit, thick, floor = Kit(seed), 0.3, 0.12
    if min(w, d) < 2 or h < 2.2:
        raise ToolError("a house is at least 2 by 2 m and 2.2 m high")
    roof = args.get("roof", 'GABLE' if h < 12 else 'FLAT')
    over = 0.0 if roof == 'FLAT' else min(0.45, 0.06 * min(w, d))
    wide, deep = w - 2 * over, d - 2 * over
    asked = args.get("floors")
    pitch = min(0.4 * min(wide, deep), h - floor - 2.1 * int(asked or 1), 0.52 * h) if roof != 'FLAT' else 0.0
    if roof != 'FLAT' and pitch < 0.3:
        raise ToolError("{:.3g} m is too low for {:d} floors and a roof".format(h, int(asked or 1)))
    parapet = min(0.5, 0.1 * h) if roof == 'FLAT' else 0.0
    top = h - pitch - parapet
    storeys = int(asked or max(round((top - floor) / 2.9), 1))
    storey = (top - floor) / storeys
    if not 1.9 <= storey <= 30:
        raise ToolError("{:d} floors of {:.3g} m do not work: people need at least 2 m".format(storeys, storey))
    asked = args.get("openings")
    if asked is None:
        asked = []
        for side in WALLS:
            long_ = (wide if side in {'FRONT', 'BACK'} else deep) - 2 * thick
            count = max(int(long_ / 2.6), 1)
            for level in range(storeys):
                for i in range(count):
                    at = (i + 0.5) * long_ / count - long_ / 2
                    if side == 'FRONT' and level == 0 and i == count // 2:
                        asked.append({"kind": 'DOOR', "wall": side, "at": at, "width": min(1.05, 0.7 * long_ / count)})
                    else:
                        asked.append({"kind": 'WINDOW', "wall": side, "at": at, "floor": level + 1, "width": min(1.35, 0.62 * long_ / count),
                                      "height": min(1.4, 0.5 * storey), "sill": 0.3 * storey})
    openings = _openings(asked, wide, deep, thick, floor, top, storeys, storey)
    holes = {side: [(_along(side, a["at"]) - a["width"] / 2, _along(side, a["at"]) + a["width"] / 2, a["low"], a["high"]) for a in openings if a["wall"] == side] for side in WALLS}
    o.plain = len(openings) > 60
    carpentry.walls(kit, wide, deep, 0.0, top + parapet, thick, holes, o.wall, o.plaster)
    for level in range(storeys + (roof == 'FLAT')):
        z = floor + level * storey
        kit.between(o.floor if level < storeys else o.stone, (-wide / 2 + thick, -deep / 2 + thick, z - (0.12 if level == 0 else 0.2)), (wide / 2 - thick, deep / 2 - thick, z), along=0)
    # The foot of the walls is of stone.
    for a in ('FRONT', 'BACK', 'LEFT', 'RIGHT'):
        long_ = wide + 0.06 if a in {'FRONT', 'BACK'} else deep
        begin = -long_ / 2
        for p, q in sorted((_along(a, e["at"]) - e["width"] / 2, _along(a, e["at"]) + e["width"] / 2) for e in openings if e["wall"] == a and e["low"] < 0.3) + [(long_ / 2, 0)]:
            if p - begin > 0.02:
                kit.many(o.stone, [on_wall(a, wide, deep, (begin + p) / 2, 0.015, 0.15)], [(p - begin, 0.03, 0.3) if a in {'FRONT', 'BACK'} else (0.03, p - begin, 0.3)])
            begin = q
    for e in openings:
        if e["kind"] != 'WINDOW' and e["low"] < 0.3:
            size = (e["width"] + 0.5, 0.75, 0.115) if e["wall"] in {'FRONT', 'BACK'} else (0.75, e["width"] + 0.5, 0.115)
            kit.box(o.stone, on_wall(e["wall"], wide, deep, _along(e["wall"], e["at"]), min(over, 0.375) - 0.375 + 0.03 if over else -0.375, 0.0575), size, 0.01, steps=1)
            sill = (e["width"], thick, 0.01) if e["wall"] in {'FRONT', 'BACK'} else (thick, e["width"], 0.01)
            kit.many(o.stone, [on_wall(e["wall"], wide, deep, _along(e["wall"], e["at"]), -thick / 2, floor - 0.005)], [sill])
    if roof != 'FLAT':
        _roof(kit, o, wide, deep, top, pitch, over, thick, roof == 'HIP')
        if storeys <= 3 and not args.get("lit") == "none" and min(wide, deep) > 4:
            x, y = 0.24 * wide, (0.16 * deep if wide >= deep else 0.0)
            kit.between(o.chimney, (x - 0.3, y - 0.25, top), (x + 0.3, y + 0.25, h - 0.05))
            kit.between(o.stone, (x - 0.36, y - 0.31, h - 0.05), (x + 0.36, y + 0.31, h), 0.01, steps=1)
    else:
        kit.many(o.stone, [on_wall(a, wide, deep, 0, -thick / 2, h - 0.02) for a in WALLS],
                 [(wide, thick, 0.04) if a in {'FRONT', 'BACK'} else (thick * 0.999, deep - 2 * thick, 0.0399) for a in WALLS])
    _fill(kit, o, wide, deep, thick, openings, floor)
    low, high = kit.bounds()
    factor = np.array([w, d, h]) / (high - low)
    middle = np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]])
    kit.points = [(p - middle) * factor for p in kit.points]
    house = kit.object(name)
    # Made to measure, everything moved by a hair: what is remembered and the doors go along.
    inner = [float(v) for v in ((wide - 2 * thick) * factor[0], (deep - 2 * thick) * factor[1], (storey - 0.2) * factor[2], (floor - middle[2]) * factor[2])]
    ground = [dict(e, at=float(e["at"] * factor[0 if e["wall"] in {'FRONT', 'BACK'} else 1]), low=float((e["low"] - middle[2]) * factor[2]),
                   high=float((e["high"] - middle[2]) * factor[2])) for e in openings if e["low"] < floor + storey]
    house[ROOM] = json.dumps({"inner": inner, "open": [], "openings": ground})
    doors = _doors(house, name, wide, deep, thick, openings, o, seed)
    for door in doors:
        leaf = bpy.data.objects[door]
        across = abs(math.sin(leaf.rotation_euler.z)) > 0.5
        leaf.location = [float(v) for v in (np.array(leaf.location) - middle) * factor]
        leaf.data.transform(Matrix.Diagonal((factor[1 if across else 0], factor[0 if across else 1], factor[2], 1.0)))
    said = "{:d} floor{:s} of {:.3g} m, empty inside; walls {:.3g} by {:.3g} m, up to z {:.3g}; its floor is {:.2g} m above the ground; {:s} roof".format(
        storeys, "" if storeys == 1 else "s", storey, wide, deep, top, floor, roof.lower())
    return house, said + _told(openings, doors)


def _roof(kit, o, wide, deep, top, rise, over, thick, hip):
    """The ridge goes along the longer side."""
    turn = wide < deep
    a, b = (deep, wide) if turn else (wide, deep)  # Along the ridge, and across.
    swap = turned(z=90) if turn else np.eye(3)
    slab = 0.16
    slope = math.atan2(rise - slab, b / 2 + over)
    drop = over * math.tan(slope)

    def put(made, points, faces, grain):
        kit.put(made, *carpentry._used(np.asarray(points, float) @ swap.T, np.asarray(faces), np.asarray(grain)))
    long_ = (b / 2 + over) / math.cos(slope)
    peak, eave, half = top + rise, top - drop, b / 2 + over
    if not hip:
        thickness = slab / math.cos(slope)
        for side in (-1, 1):
            ends = [-a / 2 - over, a / 2 + over]
            rim = [(side * half, eave), (0.0, peak - thickness), (0.0, peak), (side * half, eave + thickness)]
            points = [(x, y, z) for x in ends for y, z in rim]
            grain = [(x * side, v, u) for x in ends for v, u in ((0, 0), (long_, 0), (long_, 1), (0, 1))]
            faces = np.array([[3, 2, 6, 7], [0, 4, 5, 1], [0, 3, 7, 4], [0, 1, 2, 3], [4, 7, 6, 5]])
            faces = faces if side < 0 else faces[:, ::-1]
            put(o.roof, points, faces[:1, ::-1], np.array(grain))
            put(o.frame, points, faces[1:, ::-1], np.array(grain))
        line = np.array([(-a / 2 - over, 0, peak - 0.03), (a / 2 + over, 0, peak - 0.03)]) @ swap.T
        kit.pipe(o.roof, line, 0.09, 12)
        # The walls go on up to it at both ends.
        for side in (-1, 1):
            outer, inner = side * a / 2, side * (a / 2 - thick)
            tip = peak - thickness - 0.0
            wall = [(x, y, z) for x in (outer, inner) for y, z in ((-b / 2, top), (b / 2, top), (0, tip))]
            grain = np.array([(y, z, x * 3) for x, y, z in wall])
            caps = np.array([[0, 1, 2], [5, 4, 3]]) if side > 0 else np.array([[2, 1, 0], [3, 4, 5]])
            put(o.wall, wall, caps[:1], grain)
            put(o.plaster, wall, caps[1:], grain)
        return
    ridge = max(a / 2 + over - half, 0.02)
    corners = [(-a / 2 - over, -half, eave), (a / 2 + over, -half, eave), (a / 2 + over, half, eave), (-a / 2 - over, half, eave), (-ridge, 0, peak), (ridge, 0, peak)]
    steep = math.hypot(half, peak - eave)
    end = math.hypot(a / 2 + over - ridge, peak - eave)
    for face, run, up in (((0, 1, 5, 4), 0, steep), ((2, 3, 4, 5), 0, steep), ((1, 2, 5), 1, end), ((3, 0, 4), 1, end)):
        points = [corners[i] for i in face]
        grain = np.array([(p[run], up if i > 3 else 0.0, 0.0) for i, p in zip(face, points)])
        put(o.roof, points, np.arange(len(face))[None], grain)
    put(o.frame, corners[:4], np.array([[3, 2, 1, 0]]), np.array([(p[0], p[1], 0) for p in corners[:4]]))


# -----------------------------------------------------------------------------
# The tool

_MAKE = {'CHAIR': _chair, 'STOOL': _stool, 'BENCH': _bench, 'ARMCHAIR': _sofa, 'SOFA': _sofa, 'BED': _bed, 'TABLE': _table, 'DESK': _desk, 'SHELF': _shelf,
         'CABINET': _cabinet, 'LAMP': _lamp, 'PENDANT': _pendant, 'STREET_LAMP': _street_lamp, 'RUG': _rug, 'PICTURE': _picture, 'CURTAINS': _curtains, 'SCREEN': _screen,
         'POT_PLANT': _pot_plant, 'STAIRS': _stairs, 'FENCE': _fence}
_COLORS = {'SOFA': "#6E7F80", 'ARMCHAIR': "#B0643C", 'BED': "#5F7A8C", 'RUG': "#8A4B3C", 'CURTAINS': "#CFC4B0"}


class _Look(types.SimpleNamespace):
    """What a thing is made of: each material is only made when a part asks for it."""

    def __getattr__(self, name):
        make = object.__getattribute__(self, "_make").get(name)
        if make is None:
            raise AttributeError(name)
        value = make()
        setattr(self, name, value)
        return value


def _look(kind, args):
    color = args.get("color")
    usual = carpentry.color_of(color, _COLORS.get(kind, "#8C8577"))
    wooden = args.get("wood", 'OAK')
    walls = args.get("walls", 'PLASTER')
    house = kind == 'HOUSE'
    facing = {'PLASTER': lambda: carpentry.plaster(carpentry.color_of(color, "#E9E2D3" if house else "#E4DED2")),
              'BRICK': lambda: carpentry.bricks(*((usual,) if color else ())), 'CONCRETE': lambda: carpentry.concrete(*((usual,) if color else ())),
              'WOOD': lambda: carpentry.boards(wooden)}[walls]
    floors = {'BOARDS': lambda: carpentry.boards(wooden if wooden not in {'BLACK'} else 'WALNUT'), 'TILES': lambda: carpentry.tiles((0.62, 0.6, 0.56)),
              'CONCRETE': carpentry.concrete, 'CARPET': lambda: carpentry.cloth((0.36, 0.33, 0.3), "Carpet")}
    look = _Look(color=color, round=args.get("shape") == 'ROUND', empty=bool(args.get("empty")), light=None, words="", line=None, level=lambda x, y: 0.0, plain=False, outside=house)
    look._make = {
        "wood": lambda: carpentry.wood(wooden), "cloth": lambda: carpentry.cloth(usual), "linen": lambda: carpentry.cloth((0.8, 0.78, 0.74), "Linen"),
        "legs": lambda: carpentry.metal('BLACK'), "metal": lambda: carpentry.metal('BRASS' if wooden == 'WALNUT' else 'STEEL'),
        "books": carpentry.books, "shade": lambda: carpentry.shade(*((usual,) if color else ())), "bulb": lambda: _glowing("Bulb", (1.0, 0.72, 0.42), 14.0),
        "glaze": lambda: carpentry.paint("Glaze", usual if color else (0.7, 0.66, 0.58), 0.2), "art": lambda: _art(color), "dark": lambda: carpentry.paint("Dark screen", (0.006, 0.007, 0.009), 0.08),
        "soil": lambda: carpentry.concrete((0.045, 0.03, 0.02)), "wall": facing if kind in {'ROOM', 'HOUSE'} else lambda: carpentry.wood('WHITE'),
        "plaster": lambda: carpentry.plaster((0.76, 0.73, 0.67)), "ceiling": lambda: carpentry.plaster((0.8, 0.79, 0.77), "Ceiling"), "floor": floors[args.get("floor", 'BOARDS')],
        "frame": lambda: carpentry.wood('WHITE'), "pane": carpentry.pane, "stone": lambda: carpentry.concrete((0.36, 0.35, 0.33)), "door": lambda: carpentry.wood(
            args.get("wood", 'WHITE' if kind == 'ROOM' else 'WALNUT')),
        "roof": carpentry.roof_tiles, "chimney": carpentry.bricks, "lit": lambda: _glowing("Lit window", (1.0, 0.62, 0.28), 3.0) if args.get("lit") else None}
    return look


def _glowing(name, color, strength):
    def make():
        from .. import weave
        made, _w, shader = weave.material(name, color)
        shader.inputs["Base Color"].default_value = (*color, 1.0)
        shader.inputs["Emission Color"].default_value = (*color, 1.0)
        shader.inputs["Emission Strength"].default_value = strength
        return made
    return carpentry._once("glow " + name, make)


def _art(color):
    """A picture of soft fields of colour, to be replaced by another one with set_material."""
    def make():
        from .. import weave
        made, w, shader = weave.material("Artwork", (0.5, 0.4, 0.3))
        where = w.node('ShaderNodeAttribute', attribute_name="grain").outputs["Vector"]
        ramp = w.node('ShaderNodeValToRGB', ((0, w.noise(w.vector('MULTIPLY', where, (1.6, 5.0, 1.0)), 1.0, 2.0, 0.4)),))
        ramp.color_ramp.interpolation = 'EASE'
        for i, (at, shade_) in enumerate(((0.36, "#22323C"), (0.46, "#5B7F86"), (0.53, "#E2D6BC"), (0.6, color or "#C9743F"), (0.7, "#7C2F27"))):
            stop = ramp.color_ramp.elements[i] if i < 2 else ramp.color_ramp.elements.new(at)
            stop.position, stop.color = at, (*carpentry.color_of(shade_, "#000000"), 1.0)
        w.tree.links.new(ramp.outputs[0], shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.7
        return made
    return carpentry._once("art {!s}".format(color), make)


def _under(x, y, z, wide=None):
    """What a thing with its foot near ``z`` would stand on: the highest surface from half a metre above down to half a metre below.
    What is ``wide`` as two numbers, such as a rug, does not lie on what is smaller than itself."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    origin = Vector((x, y, z + 0.5))
    for _ in range(20):
        hit, at, normal, _index, thing, _matrix = bpy.context.scene.ray_cast(depsgraph, origin, (0, 0, -1), distance=origin.z - z + 0.5)
        if not hit:
            return None
        small = wide is not None and thing.original.dimensions.x < wide[0] and thing.original.dimensions.y < wide[1]
        if normal.z > 0.7 and not small and not soft(thing.original) and not thing.original.get("aratasi_plant"):
            return at.z
        origin.z = at.z - 1e-4
    return None


def _taken(room, side, deep, tall, up, inner, family):
    """Which parts of a wall are taken: from and to, along x for the front and the back and along y for the sides, and by what."""
    into = room.matrix_world.inverted()
    across = 0 if side in {'FRONT', 'BACK'} else 1
    face = inner[1 - across] / 2
    sign = 1 if side in {'BACK', 'RIGHT'} else -1
    found = []
    for obj in bpy.context.scene.objects:
        if obj in family or obj.type not in {'MESH', 'CURVE'} or lighting.AROUND in obj or not obj.visible_get():
            continue
        corners = [into @ (obj.matrix_world @ Vector(c)) for c in obj.bound_box]
        low, high = [min(c[i] for c in corners) for i in range(3)], [max(c[i] for c in corners) for i in range(3)]
        near, far = sorted((sign * low[1 - across], sign * high[1 - across]))
        if far > face - deep + 0.005 and near < face - 0.002 and high[2] > inner[3] + up + 0.02 and low[2] < inner[3] + up + tall - 0.005 and \
                abs(low[across] + high[across]) < inner[across] + high[across] - low[across]:
            found.append((low[across], high[across], obj.name))
    return found


def _against(kind, size, args):
    """Where a thing stands with its back to a wall of a room, how it is turned, and what to say about it."""
    room = find(args["room"])
    if ROOM not in room:
        raise ToolError("{:s} was not made with furnish as a ROOM or HOUSE. Give location and turn instead".format(one_line(room.name)))
    about = json.loads(room[ROOM])
    side, inner = args["wall"], about["inner"]
    if side in about["open"]:
        raise ToolError("the {:s} side of {:s} is open; it has the walls {:s}".format(side, one_line(room.name), ", ".join(s for s in WALLS if s not in about["open"])))
    bpy.context.view_layer.update()
    across = 0 if side in {'FRONT', 'BACK'} else 1
    windows = [a for a in about["openings"] if a["wall"] == side and a["kind"] == 'WINDOW']
    up = float(args.get("up", HUNG.get(kind, 0.0)))
    at = args.get("along")
    if kind == 'CURTAINS' and windows and at is None:
        window = windows[0]
        at = window["at"]
        if "size" not in args:
            size = (window["width"] + 0.55, SIZES[kind][1], min(window["high"] - inner[3] + 0.17, inner[2] - 0.05) - up)
    limit = (inner[across] - size[0]) / 2
    if limit < -1e-6:
        raise ToolError("{:.3g} m is too wide for the {:s} wall, which is {:.3g} m inside".format(size[0], side, inner[across]))
    family = {room, *room.children_recursive}
    taken = _taken(room, side, size[1], size[2], up, inner, family)
    for a in about["openings"]:
        if a["wall"] == side and kind != 'CURTAINS' and a["low"] < inner[3] + up + size[2] - 0.02 and a["high"] > inner[3] + up:
            taken.append((a["at"] - a["width"] / 2 - 0.05, a["at"] + a["width"] / 2 + 0.05, "the " + a["kind"].lower()))
    free, begin = [], -limit
    for low, high in sorted((low - size[0] / 2, high + size[0] / 2) for low, high, _name in taken):
        if low > begin:
            free.append((begin, min(low, limit)))
        begin = max(begin, high)
    if begin <= limit:
        free.append((begin, limit))
    spots = ", ".join("{:.2f} to {:.2f}".format(*pair) for pair in free) or "nowhere"
    note = ""
    if at is None:
        if not free:
            raise ToolError("there is no place left for {:.3g} m at the {:s} wall: {:s} are there. Take another wall or a smaller size".format(
                size[0], side, ", ".join(sorted({one_line(name) for _a, _b, name in taken}))))
        wished = min(free, key=lambda pair: abs(min(max(0.0, pair[0]), pair[1])))
        at = min(max(0.0, wished[0]), wished[1])
    else:
        at = float(at)
        if abs(at) > limit + 1e-6:
            raise ToolError("along {:.3g} does not fit: its middle can be from {:.3g} to {:.3g} on this wall".format(at, -limit, limit))
        hit = [name for low, high, name in taken if low - size[0] / 2 < at - 0.004 and at + 0.004 < high + size[0] / 2]
        if hit:
            note = "\nNOTE: there it is in the way of {:s}. Free for its middle on this wall: {:s}".format(", ".join(one_line(name) for name in hit), spots)
    gap = 0.0005 if up > 0.1 or kind == 'RUG' else 0.016  # In front of the skirting board.
    out = inner[1 - across] / 2 - gap - size[1] / 2
    place = [at, out if side == 'BACK' else -out] if across == 0 else [out if side == 'RIGHT' else -out, at]
    where = room.matrix_world @ Vector((*place, inner[3] + up))
    turn = math.degrees(room.matrix_world.to_euler().z) + _TURNS[side]
    return size, where, turn, " at the {:s} wall of {:s}, along {:.3g}".format(side, one_line(room.name), at) + note


def _around(table, count, size):
    """Places and turns of chairs around a table."""
    low, high = Vector(table.bound_box[0]), Vector(table.bound_box[6])
    scale = table.matrix_world.to_scale()
    w, d = (high.x - low.x) * scale.x, (high.y - low.y) * scale.y
    middle = table.matrix_world @ ((low + high) / 2)
    foot = min((table.matrix_world @ Vector(c)).z for c in table.bound_box)
    angle = table.matrix_world.to_euler().z
    tuck = size[1] / 2 - 0.1  # The front edge of the seats is a little under the top.
    spots = []
    if table.get("aratasi_round"):
        if count * (size[0] + 0.05) > math.pi * (w + 2 * tuck):
            raise ToolError("{:d} chairs do not fit around a table {:.3g} m across".format(count, w))
        for i in range(count):
            a = math.tau * i / count - math.pi / 2
            spots.append((math.cos(a) * (w / 2 + tuck), math.sin(a) * (w / 2 + tuck), a - math.pi / 2))
    else:
        sides = [(w, 0, d), (d, 1, w)] if w >= d else [(d, 1, w), (w, 0, d)]
        room = [int((long_ - 0.02) / (size[0] + 0.06)) for long_, _axis, _deep in sides]
        first = min(count // 2, max(room[0], 1))
        rest = count - 2 * first
        if count == 1:
            first, rest = 0, 1
            sides, room = sides[::-1], room[::-1]
        if rest > 2 * max(room[1], 0) and not (rest <= 2 and sides[1][0] >= size[0]):
            raise ToolError("{:d} chairs do not fit around {:s}; {:d} do".format(count, one_line(table.name), 2 * room[0] + 2 * max(room[1], 0)))
        for (long_, axis, deep), many in zip(sides, ((first, first), ((rest + 1) // 2, rest // 2))):
            for side, number in zip((-1, 1), many):
                for i in range(number):
                    along, out = ((i + 0.5) / number - 0.5) * long_, side * (deep / 2 + tuck)
                    turn = (math.pi if side < 0 else 0) if axis == 0 else (math.pi / 2 if side < 0 else -math.pi / 2)
                    spots.append(((along, out) if axis == 0 else (out, along)) + (turn,))
    turned_ = Matrix.Rotation(angle, 3, 'Z')
    return [(Vector((middle.x, middle.y, foot)) + turned_ @ Vector((x, y, 0)), math.degrees(angle + turn)) for x, y, turn in spots]


def _shine(obj, light):
    """The light of a lamp, tied to it."""
    x, y, z, watts, kind, soft_ = light
    data = bpy.data.lights.new(obj.name + " light", kind)
    data.energy, data.color, data.shadow_soft_size = watts, (1.0, 0.76, 0.5), soft_
    if kind == 'SPOT':
        data.spot_size, data.spot_blend = math.radians(130), 0.6
    lamp = bpy.data.objects.new(obj.name + " light", data)
    bpy.context.scene.collection.objects.link(lamp)
    lamp.parent, lamp.location = obj, (x, y, z)
    return lamp


def furnish(args):
    """The tool ``furnish``."""
    kind = args["kind"]
    usual = SIZES[kind]
    asked = args.get("size")
    size = tuple(float(v) for v in asked) if asked else usual
    if len(size) != 3 or min(size) <= 0.004 or max(size) > 500:
        raise ToolError("size is [width, depth, height] in metres; a usual {:s} is {!s}".format(kind.lower(), list(usual)))
    if kind == 'TABLE' and args.get("shape") == 'ROUND':
        size = (size[0], size[0] if not asked else size[1], size[2])
    if kind not in {'ROOM', 'HOUSE', 'RUG', 'PICTURE', 'FENCE', 'STAIRS', 'STREET_LAMP'} and any(not 0.15 <= a / b <= 6 for a, b in zip(size, usual)):
        raise ToolError("{!s} is not the size of a {:s}. It is [width, depth, height] in metres; a usual one is {!s}".format(rounded(size), kind.lower(), list(usual)))
    seed = int(args.get("seed", 1))
    name = args.get("name") or kind.replace("_", " ").capitalize()
    count = int(args.get("count", 1))
    if "wall" in args and "room" not in args:
        rooms = [o for o in bpy.context.scene.objects if ROOM in o]
        if len(rooms) != 1:
            raise ToolError("say in room whose wall that is" if rooms else "there is no room yet: make one with kind ROOM, or give location and turn")
        args = {**args, "room": rooms[0].name}
    stages.set_mode('OBJECT')
    look = _look(kind, args)
    turn, note, spots = float(args.get("turn", 0)), "", None
    if args.get("around") and ROOM in find(args["around"]):  # A room has its chairs inside.
        room = find(args["around"])
        args = {key: value for key, value in args.items() if key not in {"around", "count"}}
        count, note = 1, ". NOTE: around is for tables, so one was put into {:s}. Move it with location, or give room and wall".format(one_line(room.name))
        if "location" not in args:
            args["location"] = list(room.matrix_world @ Vector((0.0, 0.0, 0.0)))
    if args.get("around"):
        if kind not in {'CHAIR', 'STOOL', 'ARMCHAIR', 'BENCH'}:
            raise ToolError("around is for seats around a table")
        spots = _around(find(args["around"]), max(count, 1), size)
    elif count != 1:
        raise ToolError("count is for seats: give around, the name of the table. For anything else use repeat")
    elif "wall" in args:
        if kind in {'ROOM', 'HOUSE', 'FENCE'}:
            raise ToolError("a {:s} does not stand at a wall; give location".format(kind.lower()))
        size, where, turn, note = _against(kind, size, args)
        spots = [(where, turn)]
    elif kind == 'PENDANT' and "location" not in args:
        room = find(args["room"]) if "room" in args else next((o for o in bpy.context.scene.objects if ROOM in o), None)
        if room is None or ROOM not in room:
            raise ToolError("say in room which room it hangs in, or give location: that is its lower end")
        inner = json.loads(room[ROOM])["inner"]
        spots = [(room.matrix_world @ Vector((0, 0, inner[3] + inner[2] - size[2])), turn)]
        note = " from the ceiling of {:s}".format(one_line(room.name)) if 'TOP' not in json.loads(room[ROOM])["open"] else \
            ". NOTE: {:s} has no ceiling to hang from; its cable ends where that would be".format(one_line(room.name))
    if kind == 'FENCE' and args.get("points"):
        line = [vector(p, "points[{:d}]".format(i)) for i, p in enumerate(args["points"])]
        if len(line) < 2:
            raise ToolError("points needs at least 2 places")
        here = land.of(bpy.context.scene)
        foot = line[0].copy()
        if here is not None:
            foot.z = land.height_at(here, foot.x, foot.y) or 0.0
            look.level = lambda x, y: (land.height_at(here, x + foot.x, y + foot.y) or 0.0) - foot.z
        look.line = [p - foot for p in line]
        spots = [(foot, 0.0)]
    if spots is None:
        place = vector(args.get("location", (0, 0, 0)), "location")
        level = None
        if not (kind in HUNG and place.z > 0 or kind == 'PENDANT'):
            level = _under(place.x, place.y, place.z, size[:2] if kind == 'RUG' else None)
        if kind in {'ROOM', 'HOUSE'} and level is not None:
            here = land.of(bpy.context.scene)
            around = [land.height_at(here, place.x + a * size[0] / 2, place.y + b * size[1] / 2) for a in (-1, 0, 1) for b in (-1, 0, 1)] if here is not None else []
            heights = [z for z in around if z is not None]
            if heights and max(heights) - min(heights) > 0.12:
                note = ("\nNOTE: the ground under it is not level: {:.2f} to {:.2f}. Make the land again with landscape and the same kind and seed: it "
                        "levels the ground under what stands there").format(min(heights), max(heights))
            level = max(heights, default=level) + (0.006 if kind == 'ROOM' else 0.0)  # Its floor lies on the ground, not in it.
        elif level is None and place.z <= 0:
            level = place.z
        spots = [(Vector((place.x, place.y, place.z if level is None else level)), turn)]
    if kind in {'ROOM', 'HOUSE'}:
        obj, said = (_room if kind == 'ROOM' else _house)(name, *size, look, args, seed)
        made = [obj]
    else:
        kit = Kit(seed)
        _MAKE[kind](kit, *size, look)
        if look.line is None:
            kit.fit(size)
        obj = kit.object(name if len(spots) == 1 else name + " 1")
        said, made = look.words, [obj]
        if look.round:
            obj["aratasi_round"] = True
        if kind in {'CHAIR', 'STOOL', 'ARMCHAIR', 'SOFA', 'BENCH', 'BED'}:
            obj[SEAT] = kind
        if kind in {'FENCE', 'STREET_LAMP'}:
            obj["aratasi_rooted"] = True
        if kind == 'PENDANT':
            obj["aratasi_hangs"] = True
        for i in range(1, len(spots)):
            other = bpy.data.objects.new("{:s} {:d}".format(name, i + 1), obj.data)
            bpy.context.scene.collection.objects.link(other)
            made.append(other)
    for thing, (where, angle) in zip(made, spots):
        thing.location, thing.rotation_euler = where, (0, 0, math.radians(angle))
        if look.light and args.get("lit", True):
            _shine(thing, look.light)
    bpy.context.view_layer.update()
    low, high = motion._bounds(made[0])
    if kind in {'CHAIR', 'STOOL', 'ARMCHAIR', 'SOFA', 'BENCH', 'BED'}:
        x, y = (low.x + high.x) / 2, (low.y + high.y) / 2  # In the middle there may be a groove.
        top = max((z for z in (_under(x + a, y + b, made[0].location.z + 0.45) for a, b in ((0, 0), (0.08, 0), (0, 0.08))) if z is not None), default=None)
        said = "its seat is {:.3g} m high".format(top - made[0].location.z) if top and kind != 'BED' else said
        if top and kind in {'CHAIR', 'SOFA', 'ARMCHAIR'} and top - made[0].location.z < 0.36:
            said += ". NOTE: that is too low for a grown person to sit on well. The last number of size is the height with the back, {:g} m as a rule; leave size out for the usual one".format(SIZES[kind][2])
    if look.light:
        said = "it is lit by {:s} light, {:.0f} W".format(one_line(made[0].name), look.light[3]) if args.get("lit", True) else "it is off"
    words = "made {:s}{:s}, {:.3g} by {:.3g} by {:.3g} m".format(", ".join(one_line(o.name) for o in made[:12]), " and more" if len(made) > 12 else "", *(size if look.line is None else high - low))
    if len(made) == 1:
        front = made[0].matrix_world.to_3x3() @ Vector((0, -1, 0))
        words += ", its foot at {!s}, its front to {:s}{:.2g}, {:.2g}{:s}".format(rounded(made[0].location), "[", front.x + 0.0, front.y + 0.0, "]")
    else:
        words += " each, around {:s}, looking at it".format(one_line(args["around"]))
    return words + ("; " + said if said else "") + note
