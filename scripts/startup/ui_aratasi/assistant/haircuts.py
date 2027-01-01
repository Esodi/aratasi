# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Haircuts that sit right at once.

A person asks for "a woman with a bob", and no number for direction, clump and lie_down makes one. Here every strand is led along the skull the
way its cut is worn: from the parting or the crown, in layers over the hair below, off the skin, the ears and the shoulders, until it reaches
the line where a hairdresser would cut. Hair that is tied goes to its knot first, and becomes a tail, a coil or a plait from there.

Everything is in metres on the standard figure (scale 1), which looks towards -Y.
"""

import math

import numpy as np

HEAD, RADII = np.array((0, 0.014, 1.656)), np.array((0.0765, 0.0955, 0.0935))
CROWN = np.array((0.008, 0.055, 1.742))
DOWN = np.array((0.0, 0.0, -1.0))
LED = 13000  # So many strands are led exactly; the others do as their nearest one does.
MOST_POINTS = 2400000  # What a graphics card with 6 GB still takes beside a scene.

# style: strands, longest or how far it hangs from the top, points, how far the comb holds it, volume, clump, wave (width, length), rise at the root
_CUTS = {
    'BUZZ': (150000, 0.005, 4, 1.0, 0.0, 0.0, None, 0.6),
    'CROP': (110000, 0.038, 8, 0.2, 0.004, 0.12, None, 0.62),
    'SIDE_PART': (110000, 0.078, 14, 0.3, 0.008, 0.45, (0.0012, 0.06), 0.4),
    'SWEPT_BACK': (90000, 0.12, 16, 0.4, 0.010, 0.45, (0.0015, 0.07), 0.45),
    'BALDING': (30000, 0.022, 7, 0.2, 0.002, 0.2, None, 0.4),
    'PIXIE': (90000, 0.065, 12, 0.07, 0.010, 0.45, (0.0015, 0.05), 0.35),
    'SHORT_WAVES': (85000, 0.095, 24, 0.12, 0.022, 0.55, (0.0055, 0.042), 0.55),
    'BOB': (95000, 0.17, 22, 0.05, 0.014, 0.4, (0.0015, 0.09), 0.3),
    'SHOULDER': (95000, 0.27, 28, 0.05, 0.015, 0.45, (0.003, 0.085), 0.3),
    'LONG': (90000, 0.44, 40, 0.05, 0.016, 0.5, (0.005, 0.1), 0.3),
    'PONYTAIL': (85000, 0.3, 34, 0, 0.004, 0.3, (0.002, 0.09), 0),
    'BUN': (80000, 0.0, 40, 0, 0.004, 0.3, None, 0),
    'BRAID': (85000, 0.36, 64, 0, 0.004, 0.3, None, 0),
    'CURLS': (46000, 0.15, 52, 0.03, 0.024, 0.86, (0.0062, 0.024), 0.7),
    'AFRO': (44000, 0.05, 54, 1.0, 0.0, 0.1, (0.0032, 0.0078), 1.0),
}
STYLES = tuple(_CUTS)
TIED = {'PONYTAIL', 'BUN', 'BRAID'}


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def _smooth(x, a, b):
    """From 0 at ``a`` to 1 at ``b`` without corners."""
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def top_of_ears(p):
    """The height at which the ears end, found from what stands out at the side of the head."""
    stands = (np.abs(p[:, 0]) > 0.0815) & (np.abs(p[:, 1] - 0.008) < 0.035) & (p[:, 2] > 1.6) & (p[:, 2] < 1.69)
    return float(np.quantile(p[stands, 2], 0.98)) if stands.sum() > 5 else 1.655


def hairline(p, kind="", ears=1.655):
    """How far a place on the head lies within the hair, in metres: 0 at its edge. From the forehead over the temples, round the ears, to the neck."""
    side = np.abs(p[:, 0])
    line = np.interp(p[:, 1], [-0.078, -0.055, -0.042, -0.032, -0.026, -0.013, -0.008, 0.033, 0.042, 0.05, 0.09],
                     [1.708, 1.7, 1.685, 1.662, 1.636, 1.632, ears + 0.002, ears + 0.001, 1.625, 1.603, 1.576])
    line = line - np.where(p[:, 1] < -0.045, np.clip((side - 0.02) / 0.03, 0, 1) * -0.004, 0)
    # It is never drawn with a ruler.
    line = line + 0.0016 * np.sin(p[:, 0] * 420 + 1.3) + 0.0012 * np.sin(p[:, 0] * 910 + p[:, 1] * 760)
    within = p[:, 2] - line
    if kind == 'BALDING':  # A wreath round the back of the head.
        above = np.interp(p[:, 1], [-0.03, -0.01, 0.03, 0.07, 0.1], [1.655, 1.678, 1.7, 1.712, 1.706]) - p[:, 2] + 0.004 * np.sin(p[:, 0] * 130 + p[:, 1] * 210)
        within = np.minimum(within, above * 0.32)  # It thins out slowly towards the top.
    ear = (side > 0.0815) & (np.abs(p[:, 1] - 0.012) < 0.03) & (p[:, 2] < ears + 0.004)
    return np.where(ear, -1.0, within)


class Skin:
    """How far places are from the skin, and which way leads away from it: known on a grid, so that all strands can ask at once."""

    def __init__(self, corners, low, high, cell=0.0075):
        from mathutils.bvhtree import BVHTree
        near = corners[((corners > np.array(low) - 0.06) & (corners < np.array(high) + 0.06)).all(axis=2).any(axis=1)]
        tree = BVHTree.FromPolygons(near.reshape(-1, 3).tolist(), np.arange(len(near) * 3).reshape(-1, 3).tolist())
        self.low, self.cell = np.array(low, float), cell
        self.shape = tuple(int(math.ceil((b - a) / cell)) + 1 for a, b in zip(low, high))
        far = np.empty(self.shape, np.float32)
        axes = [(self.low[i] + cell * np.arange(self.shape[i])).tolist() for i in range(3)]
        find = tree.find_nearest
        most = 0.075
        for i, x in enumerate(axes[0]):
            for j, y in enumerate(axes[1]):
                row = far[i, j]
                for k, z in enumerate(axes[2]):
                    at, facing, _index, away = find((x, y, z), most)
                    if at is None:
                        row[k] = most
                    else:
                        row[k] = away if (x - at[0]) * facing[0] + (y - at[1]) * facing[1] + (z - at[2]) * facing[2] >= 0 else -away
        slopes = np.gradient(far, cell)
        self.table = np.stack([far, *slopes], axis=3).reshape(-1, 4).astype(np.float32)

    def __call__(self, p):
        """``(distances, ways out)`` of places ``(n, 3)``."""
        at = np.clip((p - self.low) / self.cell, 0, np.array(self.shape) - 1.001)
        whole = at.astype(np.int64)
        part = (at - whole).astype(np.float32)
        rows, layer = self.shape[1] * self.shape[2], self.shape[2]
        base = whole[:, 0] * rows + whole[:, 1] * layer + whole[:, 2]
        found = np.zeros((len(p), 4), np.float32)
        for i in (0, 1):
            x = part[:, 0] if i else 1 - part[:, 0]
            for j in (0, 1):
                y = x * (part[:, 1] if j else 1 - part[:, 1])
                for k in (0, 1):
                    found += self.table[base + i * rows + j * layer + k] * (y * (part[:, 2] if k else 1 - part[:, 2]))[:, None]
        return found[:, 0].astype(float), _unit(found[:, 1:].astype(float))


class _Locks:
    """Neighbours that lie alike: hair is made of locks, and what is random differs from lock to lock more than from strand to strand."""

    def __init__(self, root, side, many, random):
        from mathutils.kdtree import KDTree
        many = min(many, len(root))
        self.leaders = random.choice(len(root), many, replace=False)
        apart = root + side[:, None] * np.array((0.2, 0, 0))  # Nobody leads over the parting.
        tree = KDTree(many)
        for i, place in enumerate(apart[self.leaders]):
            tree.insert(place, i)
        tree.balance()
        _cells, first, where = np.unique(np.floor(apart / 0.0022).astype(np.int64), axis=0, return_index=True, return_inverse=True)
        self.of = np.array([tree.find(apart[i])[1] for i in first])[where.ravel()]
        self.random = random

    def normal(self, much, own=0.25):
        """A random number for each strand, mostly that of its lock."""
        return self.random.normal(0, much, len(self.leaders))[self.of] + self.random.normal(0, much * own, len(self.of))


def _resampled(strands, share, steps):
    """The first ``share`` of every strand, in evenly spaced points."""
    count, many = strands.shape[:2]
    at = np.linspace(0, 1, steps)[None] * share[:, None] * (many - 1)
    low = np.minimum(at.astype(np.int64), many - 2)
    part = (at - low)[:, :, None]
    rows = np.arange(count)[:, None]
    return strands[rows, low] * (1 - part) + strands[rows, low + 1] * part


def _flow(style, p, root, side, fringe, whorl):
    """Which way hair is combed at the places ``p``."""
    away = _unit(p - CROWN - whorl)
    n = len(p)
    top = _smooth(p[:, 2], 1.66, 1.725)[:, None]
    if style in {'BUZZ', 'CROP', 'BALDING'}:
        way = away + np.array((0, -0.25, 0)) * top + np.array((0, 0, -0.5)) * (1 - top)
    elif style == 'SWEPT_BACK':
        behind = _smooth(p[:, 1], 0.035, 0.085)
        way = np.stack([p[:, 0] * (2.5 - 9 * behind), 1 - 0.6 * behind, -0.08 - 1.3 * behind], axis=1) + np.array((0, 0, -0.35)) * (1 - top)
    elif style == 'SHORT_WAVES':
        way = np.stack([np.sign(p[:, 0]) * 0.5, np.full(n, 0.9), np.full(n, 0.1)], axis=1) * _smooth(-p[:, 1], -0.05, 0.02)[:, None]
        way = way + away * 0.6 + np.array((0, 0, -0.35)) * (1 - top)
    elif style == 'PIXIE':
        way = away + np.stack([-side * 0.55, np.full(n, -0.55), np.zeros(n)], axis=1) * top + np.array((0, 0.12, -0.6)) * (1 - top)
    else:  # From the parting to both sides in front, from the crown to all sides behind.
        front = _smooth(0.05 - root[:, 1], 0.0, 0.05)[:, None]
        back = 1.15 if style == 'SIDE_PART' else 0.28
        aside = np.stack([side, np.full(n, back), np.full(n, -0.05)], axis=1)
        way = (away + DOWN * 0.15) * (1 - front) + aside * front
        if style == 'CURLS':
            way = way * 0.6 + away
    if fringe is not None:
        way = np.where(fringe[:, None], np.stack([p[:, 0] * 3, np.full(n, -1.0), np.full(n, -0.6)], axis=1), way)
    return way


def _lengths(style, root, longest):
    """How long hair is where it grows, for cuts that are not cut at one height."""
    x, y, z = root.T
    top = _smooth(z, 1.665, 1.722)
    if style == 'BUZZ':
        return np.full(len(root), longest)
    if style == 'CROP':  # Short at the sides and shorter towards neck and ears.
        return longest * (0.2 + 0.18 * _smooth(z, 1.6, 1.67) + 0.62 * top * (0.86 + 0.14 * _smooth(-y, 0.0, 0.07)))
    if style == 'SIDE_PART':
        return longest * (0.15 + 0.17 * _smooth(z, 1.6, 1.67) + 0.68 * _smooth(z, 1.685, 1.726))
    if style == 'SWEPT_BACK':
        return longest * (0.3 + 0.25 * _smooth(z, 1.6, 1.67) + 0.45 * top)
    if style == 'BALDING':
        return longest * (0.45 + 0.55 * _smooth(z, 1.6, 1.67))
    if style == 'PIXIE':
        return longest * (0.42 + 0.3 * _smooth(z, 1.6, 1.68) + 0.28 * top)
    if style == 'SHORT_WAVES':
        return longest * (0.5 + 0.2 * _smooth(z, 1.6, 1.68) + 0.3 * top)
    if style == 'CURLS':
        return longest * (0.72 + 0.28 * top)
    return np.full(len(root), longest)


def grow(style, root, normal, corners, random, *, length=None, count=None, parting=None, fringe=False, curl=None, clump=None, frizz=0.1):
    """
    The points of all strands ``(strands, points, 3)`` and how fine each of them is, for a haircut on the places ``root`` of the scalp.
    """
    _count, longest, steps, hold, volume, usual_clump, wave, rise = _CUTS[style]
    given = length if length else longest
    clump = usual_clump if clump is None else clump
    everywhere, facing = root, normal
    root, normal = root[:LED], normal[:LED]  # They come in no order, so the first are spread over the whole head.
    n = len(root)
    hangs = style in {'BOB', 'SHOULDER', 'LONG'}
    default = {'SIDE_PART': "LEFT", 'PIXIE': "LEFT", 'BOB': "LEFT", 'SHOULDER': "MIDDLE", 'LONG': "MIDDLE", 'CURLS': "MIDDLE"}.get(style, "NONE")
    line = {"LEFT": 0.031, "MIDDLE": 0.0, "RIGHT": -0.031}.get(parting or default, 0.0)
    line = line + 0.0013 * np.sin(root[:, 1] * 260) + 0.0009 * np.sin(root[:, 1] * 690)
    side = np.where(root[:, 0] >= line, 1.0, -1.0)
    if style == 'PIXIE':
        side = np.full(n, 1.0 if (parting or default) != "RIGHT" else -1.0)
    lowest = min(1.5, 1.70 - given - 0.12) if hangs else 1.12 if style in {'PONYTAIL', 'BRAID'} else 1.42
    skin = Skin(corners, (-0.27, -0.2, max(lowest, 0.9)), (0.27, 0.26, 1.88 if style in {'AFRO', 'CURLS', 'BUN'} else 1.82))
    big, small = _Locks(root, side, 170, random), _Locks(root, side, max(n // (52 if style == 'CURLS' else 10), 1), random)  # Ringlets are thick locks.
    if style in TIED:
        strands = _tied(style, root, normal, skin, random, given, steps, volume, big, small)
    else:
        strands = _led(style, root, normal, skin, random, given, steps, hold, volume, rise, side, line, big, small, hangs, fringe)
    if wave is not None and curl != 0:
        strands = _waved(strands, skin, wave, 1.0 if curl is None else curl / 0.3 if style not in {'CURLS', 'AFRO'} else 0.5 + curl, small, big, random, style)
    if style == 'CURLS' and not fringe:  # Ringlets swing about, so only now.
        strands = _off_the_forehead(strands, root, side, None)
    t = np.linspace(0, 1, strands.shape[1])[None, :, None]
    # Strands stand together in locks, more so towards the ends.
    lead = strands[small.leaders[small.of]]
    long = np.minimum(np.linalg.norm(np.diff(strands, axis=1), axis=2).sum(axis=1) / 0.05, 1)  # Short hair stands by itself.
    strands = strands + (lead - strands) * (clump * long * (0.75 + 0.25 * random.random(n)))[:, None, None] * t ** 1.4 * (0.2 if style in TIED else 1.0)
    if len(everywhere) > n:
        strands, root, n = _followed(strands, root, everywhere, line, style, random), everywhere, len(everywhere)
        t = np.linspace(0, 1, strands.shape[1])[None, :, None]
    if frizz > 0:  # A few single hairs stand off, and none is quite like the next.
        own = np.linalg.norm(np.diff(strands, axis=1), axis=2).sum(axis=1)
        loose = np.where(random.random(n) < 0.012 + 0.05 * frizz, 1.0, 0.10)
        bend = random.normal(0, 1, (n, 1, 3)) * t ** 2 + random.normal(0, 0.5, (n, 1, 3)) * np.sin(t * 5 + random.random((n, 1, 1)) * 6) * t
        strands = strands + bend * (np.minimum(own, 0.16) * 0.10 * (0.5 + 5 * frizz) * loose)[:, None, None]
    strands = _off_the_skin(strands, skin, 0.0006, 1)
    if style not in TIED:
        # No single hair trails far beyond the cut: one that lost its way is as long as the longest of the others.
        own = np.linalg.norm(np.diff(strands, axis=1), axis=2).sum(axis=1)
        limit = np.percentile(own, 95) * 1.25
        stray = own > limit
        if stray.any():
            strands[stray] = _resampled(strands[stray], limit / own[stray], strands.shape[1])
    # The first hairs at the edge are thin and short.
    edge = np.clip(hairline(root, style, top_of_ears(corners[:, 0])) / 0.011, 0, 1)
    baby = (random.random(n) > 0.25 + 0.75 * edge) & (style not in TIED | {'BUZZ'})
    if baby.any():
        strands[baby] = _resampled(strands[baby], random.uniform(0.12, 0.5, int(baby.sum())), strands.shape[1])
    fine = np.where(baby, 0.55, 0.72 + 0.28 * edge) * {'BUZZ': 1.35, 'CROP': 1.15, 'BALDING': 1.1, 'AFRO': 1.2}.get(style, 1.0)
    return strands, fine


def _followed(led, begun, root, line, style, random):
    """The strands between those that were led: each goes beside its nearest one, and comes a little closer to it on the way."""
    from mathutils.kdtree import KDTree
    middle = float(np.mean(line)) if style not in TIED else 9.0
    apart = lambda p: p + np.where(p[:, :1] >= middle, 1.0, -1.0) * np.array((0.2, 0, 0))
    tree = KDTree(len(begun))
    for i, place in enumerate(apart(begun)):
        tree.insert(place, i)
    tree.balance()
    far = apart(root)
    _cells, first, where = np.unique(np.floor(far / 0.0011).astype(np.int64), axis=0, return_index=True, return_inverse=True)
    of = np.array([tree.find(far[i])[1] for i in first])[where.ravel()]
    of[:len(begun)] = np.arange(len(begun))
    n, steps = len(root), led.shape[1]
    t = np.linspace(0, 1, steps)[None, :, None]
    loose = random.normal(0, 0.0004 if style in TIED or style == 'CURLS' else 0.0011, (n, 1, 3)) * np.minimum(t * 3, 1)
    loose[:len(begun)] = 0
    strands = led[of] + ((root - begun[of])[:, None] + loose) * (1 - 0.45 * t)
    share = np.where(random.random(n) < 0.2, random.uniform(0.75, 1.0, n), random.uniform(0.95, 1.0, n))
    share[:len(begun)] = 1.0
    if style in {'BUN'}:
        return strands
    return _resampled(strands, share, steps)


def _led(style, root, normal, skin, random, longest, steps, hold, volume, rise, side, line, big, small, hangs, fringe):
    """Lead strands along the head until gravity takes them, all at once."""
    n = len(root)
    most = np.full(n, longest * 1.28 + 0.05) if hangs else _lengths(style, root, longest) * (1 + np.clip(small.normal(0.1, 0.6), -0.3, 0.3))
    before = None
    if fringe:
        before = (root[:, 1] < -0.036) & (np.abs(root[:, 0]) < 0.047)
        most = np.where(before, 0.085, most)
    p, step = root.copy(), most / (steps - 1)
    # Hair from higher up lies over the hair from below.
    over_ear = _smooth(root[:, 2], 1.6, 1.735)
    rank = np.clip(over_ear * 0.82 + 0.18 * random.random(n) + small.normal(0.05), 0, 1.1)
    if style == 'SWEPT_BACK':
        rank = np.clip(0.25 + 4.0 * (0.04 - root[:, 1]) * over_ear + 0.2 * random.random(n), 0, 1.1)
    even = style == 'CROP'  # Short hair hides no gap: locks that part from each other would show the skin.
    turn = small.normal(0.07 if even else 0.16)
    whorl = np.stack([small.normal(0.005 if even else 0.017), small.normal(0.005 if even else 0.014), np.zeros(n)], axis=1)  # No two locks turn round the same point, else there is a dot of skin.
    ahead_of = root[:, 1] + small.normal(0.012) < 0.004  # Before the shoulder or behind it.
    ahead = _smooth(-root[:, 1], -0.02, 0.04) * _smooth(root[:, 2], 1.68, 1.72) if style == 'CROP' else np.zeros(n)
    if style == 'CROP':  # In front it lies forward. If it stood up, whoever looks from there would look along the strands at the skin.
        rise = (rise * (1 - 0.8 * ahead))[:, None]
    now = _unit(normal * rise + _unit(_flow(style, p, root, side, before, whorl)) * (1 - rise * 0.6))
    points = [p]
    if style == 'AFRO':
        way = _unit(root - np.array((0, 0.02, 1.665)) + random.normal(0, 0.03, (n, 3)))
        return root[:, None] + way[:, None] * (np.linspace(0, 1, steps)[None] * most[:, None])[:, :, None]
    far, out = skin(p)
    for i in range(1, steps):
        s = i * step
        way = _flow(style, p, root, side, before, whorl)
        across = np.stack([-way[:, 1], way[:, 0], np.zeros(n)], axis=1)
        way = _unit(way + across * turn[:, None])
        held = np.exp(-s / hold)[:, None]
        if hangs or style == 'CURLS':  # Round the face, not before it.
            ahead = _smooth(-p[:, 1], 0.03, 0.055) * _smooth(0.079 - np.abs(p[:, 0]), 0.0, 0.016) * (p[:, 2] < 1.712)
            if before is not None:
                ahead = ahead * ~before
            guard = np.stack([side * 1.1, np.full(n, 0.55), np.zeros(n)], axis=1) * ahead[:, None] * 1.5
            # It hangs straight down from the widest place of the head, and does not stand out like a skirt.
            wide = np.stack([p[:, 0] / (0.0945 + volume * rank), (p[:, 1] - 0.018) / (0.112 + volume * rank), np.zeros(n)], axis=1)
            narrower = 0.12 * _smooth(1.615 - p[:, 2], 0.0, 0.07) if style != 'CURLS' else 0.0
            beyond = np.linalg.norm(wide, axis=1) - 1.0 + narrower
            guard = guard - _unit(wide) * (np.clip(beyond * 5, 0, 1.2) * _smooth(1.68 - p[:, 2], 0.0, 0.08) * (p[:, 2] > 1.5))[:, None]
            if style in {'SHOULDER', 'LONG'}:  # It lies before the shoulder or behind it, not across the arm.
                low = _smooth(1.55 - p[:, 2], 0.0, 0.06) * (p[:, 2] > 1.36)
                guard = guard + np.stack([-side_of(p) * np.clip((np.abs(p[:, 0]) - 0.075) * 22, 0, 1.6), np.where(ahead_of, -1.3, 1.1) * (np.abs(p[:, 1] - 0.01) < 0.1), np.zeros(n)], axis=1) * low[:, None]
        else:
            guard = 0.0
        aim = way * (0.25 + held) + DOWN * (0.12 + 1.15 * (1 - held)) + guard
        close = np.clip(1 - far / 0.03, 0, 1)[:, None]  # Near the head it follows its shape.
        aim = aim - out * np.minimum((aim * out).sum(axis=1), 0)[:, None] * close
        now = _unit(now * 0.9 + _unit(aim) * 0.75)
        goal = p + now * step[:, None]
        far, out = skin(goal)
        # The layer it lies in: thin at the parting and where the hair ends before the face.
        rim = 0.22 + 0.78 * _smooth(goal[:, 1], -0.068, -0.012)
        if style in {'SHORT_WAVES', 'SWEPT_BACK', 'PIXIE', 'CURLS', 'SIDE_PART', 'CROP'}:
            rim = 0.6 + 0.4 * rim
        layer = 0.0009 + (0.0012 + volume * rank) * np.minimum(s / 0.022, 1) * rim
        goal = goal + out * np.maximum(layer - far, 0)[:, None]
        if style == 'CROP':
            goal = goal - out * (np.clip(far - layer, 0, 0.004) * 0.6 * ahead)[:, None]
        elif style != 'CURLS':  # What is combed lies down.
            close = style in {'SIDE_PART', 'SWEPT_BACK', 'BALDING'}
            lies = np.where(goal[:, 2] > (1.56 if close else 1.6), 0.35 if hangs else 0.85 if close else 0.5, 0.0) * np.exp(-s / (0.4 if close else 0.14))
            goal = goal - out * (np.clip(far - layer, 0, 0.012 if close else 0.004) * lies)[:, None]
        now = _unit(goal - p)
        p = p + now * step[:, None]
        points.append(p)
    strands = np.stack(points, axis=1)
    if hangs:
        strands = _off_the_forehead(strands, root, side, before)
    if hangs or before is not None:
        strands = _cut(strands, root, longest, small, random, before, hangs, style)
    return strands


def _off_the_forehead(strands, root, side, before):
    """The few strands that lost their way across the forehead go as their nearest neighbour does that went round it."""
    from mathutils.kdtree import KDTree
    lost = ((np.abs(strands[..., 0]) < 0.045) & (strands[..., 1] < -0.055) & (strands[..., 2] > 1.6) & (strands[..., 2] < 1.695)).any(axis=1)
    if before is not None:
        lost &= ~before
    if not lost.any() or lost.mean() > 0.2:
        return strands
    apart = root + side[:, None] * np.array((0.2, 0, 0))  # Never one from beyond the parting.
    good = np.flatnonzero(~lost if before is None else ~lost & ~before)
    tree = KDTree(len(good))
    for i, place in enumerate(apart[good]):
        tree.insert(place, i)
    tree.balance()
    of = good[[tree.find(place)[1] for place in apart[lost]]]
    t = np.linspace(0, 1, strands.shape[1])[None, :, None]
    strands = strands.copy()
    strands[lost] = strands[of] + (root[lost] - root[of])[:, None] * (1 - t) ** 2
    return strands


def side_of(p):
    return np.where(p[:, 0] >= 0, 1.0, -1.0)


def _cut(strands, root, longest, small, random, before, hangs, style):
    """End every strand where it passes the line of the scissors."""
    n, steps = strands.shape[:2]
    height = np.full(n, 1.71 - longest) if hangs else np.full(n, -9.0)
    uneven = {'BOB': 0.0028, 'SHOULDER': 0.009, 'LONG': 0.02}.get(style, 0.003)
    height = height + small.normal(uneven, 0.6) + (0.05 * np.abs(root[:, 0]) / 0.07 if style == 'LONG' else 0.0)
    if before is not None:
        height = np.where(before, 1.669 + 0.004 * np.abs(root[:, 0]) / 0.04 + small.normal(0.0022, 0.8), height)
    past = strands[:, :, 2] < height[:, None]
    past[:, 0] = False
    first = np.where(past.any(axis=1), past.argmax(axis=1), steps - 1)
    rows = np.arange(n)
    a, b = strands[rows, first - 1, 2], strands[rows, first, 2]
    part = np.where(past.any(axis=1), np.clip((a - height) / np.maximum(a - b, 1e-6), 0, 1), 1.0)
    share = np.clip((first - 1 + part) / (steps - 1), 0.05, 1)
    if hangs:  # Not every hair has grown as long as the longest.
        share = share * np.where(random.random(n) < 0.12, random.uniform(0.6, 1.0, n), 1.0)
    return _resampled(strands, share, steps)


def _waved(strands, skin, wave, much, small, big, random, style):
    """Waves and curls: locks swing together, tight ones wind round like springs."""
    wide, long = wave
    wide = wide * min(much, 3.0)
    n, steps = strands.shape[:2]
    pieces = np.linalg.norm(np.diff(strands, axis=1), axis=2)
    s = np.concatenate([np.zeros((n, 1)), np.cumsum(pieces, axis=1)], axis=1)
    along = _unit(np.gradient(strands, axis=1))
    _far, out = skin(strands.reshape(-1, 3))
    out = out.reshape(strands.shape)
    out = _unit(out - along * (out * along).sum(axis=2, keepdims=True))
    across = np.cross(along, out)
    curls = style in {'CURLS', 'AFRO'}
    phase = (random.random(len(small.leaders))[small.of] if curls else 0.16 * random.normal(0, 1, len(small.leaders))[small.of] + 0.1 * random.normal(0, 1, len(big.leaders))[big.of]) * 2 * math.pi
    if style == 'AFRO':
        phase = random.random(n) * 2 * math.pi
    stretch = 1 + np.clip(small.normal(0.12, 0.3), -0.3, 0.3)
    angle = 2 * math.pi * s / (long * stretch)[:, None] + phase[:, None]
    begin = np.minimum(s / (0.006 if curls else 0.03), 1)
    size = wide * begin * (1 + small.normal(0.15, 0.2))[:, None]
    lift = np.cos(angle) if curls else 0.45 * np.cos(angle + 0.8)
    return strands + across * (np.sin(angle) * size)[:, :, None] + out * (lift * size)[:, :, None]


def _off_the_skin(strands, skin, least, times=2):
    """Nothing runs through a head, an ear or a shoulder."""
    n, steps = strands.shape[:2]
    rest = strands[:, 1:].reshape(-1, 3)
    for _again in range(times):
        far, out = skin(rest)
        rest = rest + out * np.maximum(least - far, 0)[:, None]
    strands = strands.copy()
    strands[:, 1:] = rest.reshape(n, steps - 1, 3)
    return strands


def _tied(style, root, normal, skin, random, longest, steps, volume, big, small):
    """Hair that is combed to a knot, and what becomes of it from there."""
    n = len(root)
    knot = np.array({'PONYTAIL': (0.0, 0.104, 1.712), 'BUN': (0.0, 0.094, 1.735), 'BRAID': (0.0, 0.098, 1.618)}[style])
    first = 13
    # Over the head to the knot, on the shortest way.
    a, b = _unit((root - HEAD) / RADII), _unit((knot - HEAD) / RADII)
    angle = np.arccos(np.clip((a * b).sum(axis=1), -1, 1))[:, None, None]
    t = np.linspace(0, 1, first)[None, :, None]
    over = np.sin(np.maximum(angle, 1e-4))
    path = (np.sin((1 - t) * angle) * a[:, None] + np.sin(t * angle) * b) / over
    head = HEAD + _unit(path) * RADII * 1.01
    layer = 0.0009 + 0.0008 * random.random(n) + volume * np.clip(angle[:, 0, 0] / 1.8, 0, 1) * (0.5 + 0.5 * random.random(n)) + np.abs(small.normal(0.0006))
    sag = np.sin(np.pi * t[0, :, 0])
    flat = head.reshape(-1, 3)
    want = (0.0008 + layer[:, None] * np.minimum(np.linspace(0, 1, first) * 5, 1)[None] + 0.0015 * volume / 0.004 * sag[None]).ravel()
    for _again in range(3):
        far, out = skin(flat)
        flat = flat + out * (want - far)[:, None]
    head = flat.reshape(n, first, 3)
    head[:, 0] = root
    # Where it goes through the band.
    _far, out = skin(knot[None])
    out = out[0]
    right = _unit(np.cross(np.array((0, 0, 1.0)), out))
    up = np.cross(out, right)
    turn = np.arctan2((head[:, first - 4] - knot) @ up, (head[:, first - 4] - knot) @ right)
    wide = np.sqrt(random.random(n))
    band = 0.0095
    disc = (np.cos(turn) * wide)[:, None] * right + (np.sin(turn) * wide)[:, None] * up
    knot = knot + out * 0.006
    through = knot + disc * band
    ease = _smooth(t[0, :, 0], 0.55, 1.0)[None, :, None]
    head = head * (1 - ease) + (through[:, None] + (head - head[:, -1:]) * (1 - ease)) * ease
    rest = steps - first
    s = np.linspace(0, 1, rest + 1)[1:]
    if style == 'BUN':  # A rope of hair laid round in a coil.
        middle, ring, rope = knot + out * 0.013, 0.0165, 0.0155 * wide
        a = 2 * math.pi * 1.7 * s[None] + big.normal(0.05)[:, None]
        b = turn[:, None] + 2.3 * a + small.normal(0.12)[:, None]
        swell = np.minimum(s * 6, 1)[None]
        reach = ring + rope[:, None] * np.cos(b)
        tail = middle + ((reach * np.cos(a))[:, :, None] * right + (reach * np.sin(a))[:, :, None] * up) + (rope[:, None] * np.sin(b))[:, :, None] * out
        tail = through[:, None] * (1 - swell[:, :, None]) + tail * swell[:, :, None]
        return np.concatenate([head, tail], axis=1)
    # The middle of the tail: away from the head first, then down, off neck and back.
    many = 120
    gap, way, line = longest * 1.06 / many, _unit(out * (1.0 if style == 'PONYTAIL' else 0.25) + np.array((0, 0, 0.25 if style == 'PONYTAIL' else -1.0))), [knot]
    for i in range(many):
        way = _unit(way + DOWN * (0.16 if style == 'PONYTAIL' else 0.3))
        goal = line[-1] + way * gap
        far, away = skin(goal[None])
        if far[0] < 0.02:
            goal = goal + away[0] * (0.02 - far[0]) * min(1, (i + 1) / 12)
        way = _unit(goal - line[-1])
        line.append(line[-1] + way * gap)
    line = np.array(line)
    ends = np.where(random.random(n) < 0.35, random.uniform(0.72, 1.0, n), random.uniform(0.93, 1.0, n))
    at = s[None] * ends[:, None] * (many - 1)
    low = at.astype(np.int64)
    part = (at - low)[:, :, None]
    center = line[low] * (1 - part) + line[low + 1] * part
    along = _unit(np.gradient(line, axis=0))
    flat_side = np.array((1.0, 0, 0))
    front = _unit(np.cross(along, flat_side))
    front = front[low]
    u = at / (many - 1)
    if style == 'PONYTAIL':
        size = np.interp(u, [0, 0.05, 0.22, 0.6, 0.9, 1.0], [0.0095, 0.014, 0.024, 0.021, 0.012, 0.005])
        x, y = np.cos(turn) * wide, np.sin(turn) * wide
        tail = center + (x[:, None] * size)[:, :, None] * flat_side + (y[:, None] * size * 0.8)[:, :, None] * front
        return np.concatenate([head, tail], axis=1)
    # A plait: three parts that change places.
    whose = (np.floor((turn / (2 * math.pi) + 0.5) * 3).astype(int) % 3) * 2 * math.pi / 3
    angle = 2 * math.pi * (u * longest / 0.062) + whose[:, None]
    fade = np.interp(u, [0, 0.06, 0.86, 0.93, 1.0], [0.4, 1, 0.75, 0.35, 0.5])
    spin = random.random(n) * 2 * math.pi
    thick = 0.0092 * wide[:, None] * fade
    x = 0.0125 * np.sin(angle) * fade + thick * np.cos(spin)[:, None]
    y = 0.0072 * np.sin(2 * angle) * fade + thick * np.sin(spin)[:, None] * 0.85
    tail = center + x[:, :, None] * flat_side + y[:, :, None] * front
    return np.concatenate([head, tail], axis=1)
