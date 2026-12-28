# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What furniture and houses are put together from: boards with rounded edges, cushions, turned legs, walls with holes in
them, and what those are made of.

Every part carries its own directions in metres (the attribute ``grain``: along it, across it, and how deep), so the grain of
wood runs along each board, no two boards look the same, and bricks lie level on every wall.
"""

import math

import bpy
import numpy as np

from .. import materials, weave
from . import plants

WOODS = {'OAK': ((0.42, 0.25, 0.115), (0.56, 0.36, 0.18)), 'WALNUT': ((0.085, 0.043, 0.022), (0.2, 0.105, 0.055)),
         'PINE': ((0.6, 0.37, 0.17), (0.72, 0.49, 0.26)), 'WHITE': ((0.76, 0.75, 0.72), (0.82, 0.81, 0.78)), 'BLACK': ((0.014, 0.013, 0.013), (0.026, 0.025, 0.024))}


def turned(x=0.0, y=0.0, z=0.0):
    """The matrix that turns by these angles, in degrees, one after the other."""
    a, b, c = (math.radians(v) for v in (x, y, z))
    one = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])
    two = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]])
    three = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]])
    return three @ two @ one


class Kit(plants._Parts):
    """Parts of several materials that become one thing."""

    def __init__(self, seed=1):
        super().__init__()
        self.grains, self.looks, self.chance = [], [], np.random.default_rng(seed)

    def look(self, made):
        """The number of a material in this thing."""
        if made not in self.looks:
            self.looks.append(made)
        return self.looks.index(made)

    def add(self, points, faces, material, tint=None, grain=None):
        """As :class:`plants._Parts` does it, so that plants can be grown into it."""
        points = np.asarray(points, float).reshape(-1, 3)
        super().add(points, faces, material, tint)
        self.grains.append(points + self.chance.uniform(-40, 40, 3) if grain is None else np.asarray(grain, float))

    def put(self, made, points, faces, grain=None, along=None, tint=None):
        """Add a part. Without ``grain`` it runs along the longest side, or along the axis ``along``."""
        points = np.asarray(points, float).reshape(-1, 3)
        if grain is None:
            sides = points.max(axis=0) - points.min(axis=0)
            order = [int(np.argmax(sides)) if along is None else along]
            order += sorted((i for i in range(3) if i != order[0]), key=lambda i: -sides[i])
            grain = points[:, order] + self.chance.uniform(-40, 40, 3)
        self.add(points, faces, self.look(made), np.full(len(points), self.chance.random() if tint is None else tint), grain)

    def box(self, made, middle, size, round_=0.0, turn=None, along=None, steps=2, puff=0.0, tint=None):
        """
        A board, with edges rounded by ``round_`` metres. ``puff`` makes it bulge upwards like a cushion, within its size.
        ``turn`` is a matrix that turns it about its middle.
        """
        size = np.maximum(np.asarray(size, float), 1e-5)
        half = size / 2
        points, faces = _rounded(half, min(round_, 0.49 * size.min()), steps, 8 if puff else 0)
        if puff:
            share = np.clip(1 - (points[:, 0] / half[0]) ** 2, 0, 1) * np.clip(1 - (points[:, 1] / half[1]) ** 2, 0, 1)
            over = points[:, 2] > 0
            points[over, 2] *= (1 - puff / size[2] * 2) + 2 * puff / size[2] * share[over] ** 0.5
        order = [int(np.argmax(size)) if along is None else along]
        order += sorted((i for i in range(3) if i != order[0]), key=lambda i: -size[i])
        grain = points[:, order] + self.chance.uniform(-40, 40, 3)
        if turn is not None:
            points = points @ np.asarray(turn).T
        self.put(made, points + np.asarray(middle, float), faces, grain, tint=tint)

    def between(self, made, low, high, round_=0.0, **more):
        """A board from one corner to the opposite one."""
        low, high = np.minimum(low, high), np.maximum(low, high)
        self.box(made, (low + high) / 2, high - low, round_, **more)

    def bar(self, made, a, b, wide, deep, round_=0.0, steps=1):
        """A straight bar from one point to another, ``wide`` sideways and ``deep`` the other way."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        way = (b - a) / np.linalg.norm(b - a)
        side = np.cross((0, 0, 1.0), way) if abs(way[2]) < 0.999 else np.array([1.0, 0, 0])
        if abs(way[2]) >= 0.7:  # An upright: its sides look the way the thing does.
            side = np.array([1.0, 0, 0]) - way * way[0]
        side /= np.linalg.norm(side)
        self.box(made, (a + b) / 2, (wide, deep, np.linalg.norm(b - a)), round_, turn=np.stack([side, np.cross(way, side), way], axis=1), along=2, steps=steps)

    def lathe(self, made, foot, outline, sides=28, along=2):
        """What a lathe makes: ``outline`` is the radius and the height at every step, from below to above."""
        turn = np.arange(sides) / sides * math.tau
        outline = np.asarray(outline, float)
        points = np.concatenate([np.stack([r * np.cos(turn), r * np.sin(turn), np.full(sides, z)], axis=1) for r, z in outline])
        a = np.arange(sides)
        b = (a + 1) % sides
        faces = np.concatenate([np.stack([a + sides * i, b + sides * i, b + sides * (i + 1), a + sides * (i + 1)], axis=1) for i in range(len(outline) - 1)])
        points = points + np.asarray(foot, float)
        grain = np.stack([points[:, 2], points[:, 0], points[:, 1]], axis=1) + self.chance.uniform(-40, 40, 3)
        if along != 2:
            grain = grain[:, [1, 2, 0]]
        shade = self.chance.random()
        self.put(made, points, faces, grain, tint=shade)
        last = len(points) - sides
        for start, order in ((0, a[::-1]), (last, a)):  # Both ends are closed.
            if outline[0 if start == 0 else -1][0] > 1e-6:
                self.put(made, points[start:start + sides], order[None], grain[start:start + sides], tint=shade)

    def lathe_out(self, made, at, side, radius, thick):
        """A flat disc on an upright face that looks along ``side`` times Y."""
        turn = np.arange(24) / 24 * math.tau
        rings = [np.stack([at[0] + r * np.cos(turn), np.full(24, at[1] + side * y), at[2] + r * np.sin(turn)], axis=1) for r, y in ((radius, 0), (radius, thick * 0.7), (radius * 0.9, thick))]
        a = np.arange(24)
        b = (a + 1) % 24
        faces = np.concatenate([np.stack([a + 24 * i, a + 24 * (i + 1), b + 24 * (i + 1), b + 24 * i], axis=1) for i in range(2)])
        points = np.concatenate(rings)
        self.put(made, points, faces if side < 0 else faces[:, ::-1])
        self.put(made, points[-24:], (a if side < 0 else a[::-1])[None])

    def pipe(self, made, line, radius, sides=10):
        """A round bar along a line."""
        self.tube(line, np.full(len(line), radius), sides, self.look(made))
        points, ends = self.points[-1], np.arange(sides)
        self.put(made, points[:sides], ends[::-1][None])
        self.put(made, points[-sides:], ends[None])

    def many(self, made, middles, sizes, along=0, tints=None):
        """Many plain boxes at once, such as bars of windows or books."""
        middles = np.asarray(middles, float).reshape(-1, 3)
        if not len(middles):
            return
        sizes = np.broadcast_to(np.asarray(sizes, float), middles.shape)
        corner = np.array([[x, y, z] for z in (-0.5, 0.5) for y in (-0.5, 0.5) for x in (-0.5, 0.5)])
        points = middles[:, None] + corner[None] * sizes[:, None]
        sides = np.array([[0, 2, 3, 1], [4, 5, 7, 6], [0, 1, 5, 4], [2, 6, 7, 3], [0, 4, 6, 2], [1, 3, 7, 5]])
        faces = (sides[None] + 8 * np.arange(len(middles))[:, None, None]).reshape(-1, 4)
        order = [along, *(i for i in range(3) if i != along)]
        grain = points[:, :, order] + self.chance.uniform(-40, 40, (len(middles), 1, 3))
        tints = self.chance.random(len(middles)) if tints is None else np.asarray(tints)
        self.put(made, points.reshape(-1, 3), faces, grain.reshape(-1, 3), tint=np.repeat(tints, 8))

    def bounds(self):
        points = np.concatenate(self.points)
        return points.min(axis=0), points.max(axis=0)

    def fit(self, size):
        """Make it exactly this large, its foot at 0 and its middle over the origin."""
        low, high = self.bounds()
        factor = np.asarray(size, float) / np.maximum(high - low, 1e-9)
        middle = np.array([(low[0] + high[0]) / 2, (low[1] + high[1]) / 2, low[2]])
        self.points = [(p - middle) * factor for p in self.points]

    def object(self, name):
        """The finished thing, in the scene."""
        mesh = super().mesh(name, self.looks)
        mesh.attributes.new("grain", 'FLOAT_VECTOR', 'POINT').data.foreach_set("vector", np.concatenate(self.grains).astype(np.float32).ravel())
        mesh.set_sharp_from_angle(angle=math.radians(50))
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        return obj


def _rounded(half, radius, steps, fill):
    """The points and faces of a box with rounded edges, closed all around."""
    lines = []
    for h in half:
        if radius <= 0:
            line = np.array([-h, h])
        else:
            curve = radius * np.tan(np.linspace(0, math.pi / 4, steps + 1))
            inner = h - radius
            # A narrow border beside the edge keeps the large sides flat to the eye.
            border = [inner - 0.35 * radius] if inner > 0.5 * radius else []
            line = np.concatenate([-(inner + curve[::-1]), [-b for b in border], border, inner + curve])
        if fill:
            line = np.union1d(np.round(line, 9), np.round(np.linspace(-h, h, fill + 2)[1:-1], 9))
        lines.append(line)
    points, faces, count = [], [], 0
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        for sign in (-1, 1):
            a, b = np.meshgrid(lines[u], lines[v], indexing="ij")
            side = np.empty((a.size, 3))
            side[:, axis], side[:, u], side[:, v] = sign * half[axis], a.ravel(), b.ravel()
            many, wide = len(lines[u]), len(lines[v])
            i, j = np.meshgrid(np.arange(many - 1), np.arange(wide - 1), indexing="ij")
            first = (i * wide + j).ravel()
            quad = np.stack([first, first + wide, first + wide + 1, first + 1], axis=1)
            faces.append((quad if sign > 0 else quad[:, ::-1]) + count)
            points.append(side)
            count += len(side)
    points, faces = np.concatenate(points), np.concatenate(faces)
    _same, first, which = np.unique(np.round(points / max(half.max(), 1e-9), 7), axis=0, return_index=True, return_inverse=True)
    points, faces = points[first], which.reshape(-1)[faces]
    if radius > 0:
        inner = np.clip(points, -(half - radius), half - radius)
        out = points - inner
        points = inner + radius * out / np.maximum(np.linalg.norm(out, axis=1), 1e-12)[:, None]
    return points, faces


# -----------------------------------------------------------------------------
# Walls

SIDES = {'FRONT': ((-1, -1), (1, 0)), 'RIGHT': ((1, -1), (0, 1)), 'BACK': ((1, 1), (-1, 0)), 'LEFT': ((-1, 1), (0, -1))}
_ROUND = list(SIDES)


def on_wall(side, wide, deep, along, out, z):
    """
    A place by a wall of a house ``wide`` by ``deep``: ``along`` metres to the right of the wall's middle for someone who looks at
    it from outside, and ``out`` metres outside its outer face.
    """
    (_cx, _cy), (sx, sy) = SIDES[side]
    ox, oy = sy, -sx
    return np.array([sx * along + ox * (wide / 2 + out), sy * along + oy * (deep / 2 + out), z])


def walls(kit, wide, deep, bottom, top, thick, holes, outside, inside, left_out=()):
    """
    Four walls around a room, in one piece. ``holes`` gives for each side the holes in it: from, to (metres from the middle of the
    wall, seen from outside) and from, to in height. Sides in ``left_out`` are open.
    """
    heights = np.unique(np.round([bottom, top, *(z for side in holes for hole in holes[side] for z in hole[2:])], 6))
    for number, side in enumerate(_ROUND):
        if side in left_out:
            continue
        long_ = wide if side in {'FRONT', 'BACK'} else deep
        before, after = _ROUND[number - 1] not in left_out, _ROUND[(number + 1) % 4] not in left_out
        cuts = np.unique(np.round([-long_ / 2, long_ / 2, *(x for hole in holes.get(side, ()) for x in hole[:2])], 6))
        solid = np.ones((len(cuts) - 1, len(heights) - 1), bool)
        for a, b, low, high in holes.get(side, ()):
            solid[np.ix_((cuts[:-1] > a - 1e-5) & (cuts[1:] < b + 1e-5), (heights[:-1] > low - 1e-5) & (heights[1:] < high + 1e-5))] = False
        within = cuts.copy()  # Where the inner face is cut: corners are mitred, so that neighbours meet.
        within[0] += thick if before else 0
        within[-1] -= thick if after else 0
        many, tall = len(cuts), len(heights)
        across = [on_wall(side, wide, deep, s, 0, 0)[:2] for s in cuts]
        inner = [on_wall(side, wide, deep, s, -thick, 0)[:2] for s in within]

        def sheet(spots, along):
            points = np.array([[*spots[i], z] for i in range(many) for z in heights])
            grain = np.array([[along[i], z, number * 7.3] for i in range(many) for z in heights])
            return points, grain
        i, j = np.nonzero(solid)
        first = i * tall + j
        quad = np.stack([first, first + tall, first + tall + 1, first + 1], axis=1)
        out_points, out_grain = sheet(across, cuts)
        in_points, in_grain = sheet(inner, within)
        kit.put(outside, *_used(out_points, quad, out_grain))
        kit.put(inside, *_used(in_points, quad[:, ::-1], in_grain))
        # What is seen of the wall's thickness: around holes, at the top, at the bottom and at free ends.
        rims = []
        filled = np.zeros((many + 1, tall + 1), bool)
        filled[1:-1, 1:-1] = solid
        shift = many * tall
        for a in range(many):
            for b in range(tall - 1):
                left, right = filled[a, b + 1], filled[a + 1, b + 1]
                if left == right or a == 0 and before or a == many - 1 and after:
                    continue
                one, two = a * tall + b, a * tall + b + 1
                rims.append([one, one + shift, two + shift, two] if right else [one, two, two + shift, one + shift])
        for a in range(many - 1):
            for b in range(tall):
                below, above = filled[a + 1, b], filled[a + 1, b + 1]
                if below != above:
                    one, two = a * tall + b, (a + 1) * tall + b
                    rims.append([one, two, two + shift, one + shift] if below else [one, one + shift, two + shift, two])
        if rims:
            grain = np.concatenate([out_grain, in_grain + (0, 0, thick)])
            kit.put(inside, *_used(np.concatenate([out_points, in_points]), np.array(rims), grain))


def _used(points, faces, grain):
    kept, which = np.unique(faces, return_inverse=True)
    return points[kept], which.reshape(faces.shape), grain[kept]


# -----------------------------------------------------------------------------
# What things are made of. Each is made once in a file and used again.

_TAG = "aratasi_made_of"


def _once(key, make):
    for made in bpy.data.materials:
        if made.get(_TAG) == key and made.library is None:
            return made
    made = make()
    made[_TAG] = key
    return made


def color_of(text, usual):
    return tuple(materials.hex_color(text or usual)[:3])


def _tone(color, factor):
    return tuple(min(c * factor, 1.0) for c in color)


def _grain(w):
    return w.node('ShaderNodeAttribute', attribute_name="grain").outputs["Vector"]


def _tint(w):
    return w.node('ShaderNodeAttribute', attribute_name="tint").outputs["Fac"]


def _bump(w, shader, height, strength, distance):
    w.tree.links.new(w.out('ShaderNodeBump', (("Strength", strength), ("Distance", distance), ("Height", height))), shader.inputs["Normal"])


def wood(kind='OAK'):
    dark, light = WOODS[kind]
    painted = kind in {'WHITE', 'BLACK'}

    def make():
        made, w, shader = weave.material({'WHITE': "White paint", 'BLACK': "Black paint"}.get(kind, "{:s} wood".format(kind.title())), _tone(light, 0.9))
        where = _grain(w)
        rings = w.noise(w.vector('MULTIPLY', where, (0.9, 13, 13)), 1.0, 4.0, 0.55)
        pores = w.noise(w.vector('MULTIPLY', where, (9, 260, 260)), 1.0, 2.0, 0.6)
        color = w.mix(w.ramp(rings, 0.32, 0.68), dark, light)
        if not painted:
            color = w.mix(w.math('MULTIPLY', w.ramp(pores, 0.55, 0.75), 0.35), color, _tone(dark, 0.6))
            color = w.mix(w.math('MULTIPLY', _tint(w), 0.3), color, _tone(dark, 0.9))  # Every board is a little different.
        w.tree.links.new(color, shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.38 if painted else 0.46
        _bump(w, shader, pores, 0.05 if painted else 0.14, 0.0006)
        return made
    return _once("wood " + kind, make)


def paint(name, color, rough=0.5):
    def make():
        made, _w, shader = weave.material(name, color)
        shader.inputs["Base Color"].default_value = (*color, 1.0)
        shader.inputs["Roughness"].default_value = rough
        return made
    return _once("paint {:s} {:.3f} {:.3f} {:.3f}".format(name, *color), make)


def plaster(color, name="Wall"):
    def make():
        made, w, shader = weave.material(name, color)
        where = _grain(w)
        cloud = w.noise(where, 0.8, 3.0)
        w.tree.links.new(w.mix(w.ramp(cloud, 0.3, 0.7), _tone(color, 0.95), _tone(color, 1.03)), shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.88
        _bump(w, shader, w.noise(where, 130, 3.0, 0.6), 0.12, 0.002)
        return made
    return _once("plaster {:s} {:.3f} {:.3f} {:.3f}".format(name, *color), make)


def _laid(w, where, wide, tall, gap, offset=0.5, soft=0.1):
    """Bricks, boards or tiles laid in rows: a number of its own for each, and how much of a joint there is."""
    node = w.node('ShaderNodeTexBrick', (("Vector", where), ("Color1", (0, 0, 0, 1)), ("Color2", (1, 1, 1, 1)), ("Mortar", (0.5, 0.5, 0.5, 1)), ("Scale", 1.0),
                                         ("Mortar Size", gap / 2), ("Mortar Smooth", soft), ("Bias", 0.0), ("Brick Width", wide), ("Row Height", tall)))
    node.offset, node.offset_frequency, node.squash = offset, 2, 1.0
    return node.outputs[0], node.outputs["Fac"]


def boards(kind='OAK'):
    """A floor of boards."""
    dark, light = WOODS[kind]

    def make():
        made, w, shader = weave.material("{:s} floor".format(kind.title()), _tone(light, 0.85))
        where = _grain(w)
        each, joint = _laid(w, where, 1.7, 0.135, 0.0022, 0.37)
        apart = w.vector('ADD', where, w.scaled(w.out('ShaderNodeCombineXYZ', ((0, each), (1, each), (2, each))), 31.0))
        rings = w.noise(w.vector('MULTIPLY', apart, (0.8, 11, 11)), 1.0, 5.0, 0.6)
        color = w.mix(w.ramp(rings, 0.3, 0.7), dark, light)
        color = w.mix(w.math('MULTIPLY', each, 0.38), color, _tone(dark, 0.85))
        w.tree.links.new(w.mix(joint, color, _tone(dark, 0.18)), shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.36
        _bump(w, shader, w.math('SUBTRACT', w.math('MULTIPLY', rings, 0.12), joint), 0.35, 0.0015)
        return made
    return _once("boards " + kind, make)


def tiles(color, wide=0.3, tall=0.3, name="Tiles"):
    def make():
        made, w, shader = weave.material(name, color)
        where = _grain(w)
        each, joint = _laid(w, where, wide, tall, 0.004, 0.0)
        body = w.mix(each, _tone(color, 0.9), _tone(color, 1.06))
        w.tree.links.new(w.mix(joint, body, (0.32, 0.31, 0.29)), shader.inputs["Base Color"])
        w.tree.links.new(w.math('ADD', 0.16, w.math('MULTIPLY', joint, 0.7)), shader.inputs["Roughness"])
        _bump(w, shader, w.math('SUBTRACT', 1.0, joint), 0.4, 0.002)
        return made
    return _once("tiles {:s} {:.3f} {:.3f} {:.3f} {:.3f}".format(name, wide, *color), make)


def bricks(color=(0.36, 0.115, 0.06)):
    def make():
        made, w, shader = weave.material("Bricks", color)
        where = _grain(w)
        each, joint = _laid(w, where, 0.225, 0.075, 0.01, soft=0.3)
        rough = w.noise(where, 60, 5.0, 0.65)
        body = w.mix(each, _tone(color, 0.6), _tone(color, 1.25))
        body = w.mix(w.math('MULTIPLY', w.ramp(rough, 0.4, 0.75), 0.4), body, _tone(color, 0.45))
        w.tree.links.new(w.mix(joint, body, (0.42, 0.4, 0.36)), shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.9
        _bump(w, shader, w.math('ADD', w.math('MULTIPLY', rough, 0.35), w.math('SUBTRACT', 1.0, joint)), 0.6, 0.006)
        return made
    return _once("bricks {:.3f} {:.3f} {:.3f}".format(*color), make)


def roof_tiles(color=(0.24, 0.075, 0.045)):
    def make():
        made, w, shader = weave.material("Roof tiles", color)
        where = _grain(w)
        each, joint = _laid(w, where, 0.24, 0.31, 0.012, soft=0.5)
        parts = w.node('ShaderNodeSeparateXYZ', ((0, where),))
        # Every row lies on the one below it, and every tile is curved.
        row = w.math('FRACT', w.math('DIVIDE', parts.outputs[1], 0.31))
        wave = w.math('ABSOLUTE', w.math('SINE', w.math('MULTIPLY', parts.outputs[0], math.pi / 0.24)))
        body = w.mix(each, _tone(color, 0.65), _tone(color, 1.3))
        body = w.mix(w.math('MULTIPLY', w.ramp(w.noise(where, 3.0, 5.0), 0.5, 0.75), 0.5), body, _tone(color, 0.4))
        w.tree.links.new(w.mix(joint, body, _tone(color, 0.2)), shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.8
        _bump(w, shader, w.math('ADD', w.math('MULTIPLY', w.math('SUBTRACT', 1.0, row), 0.8), wave), 0.8, 0.03)
        return made
    return _once("roof {:.3f} {:.3f} {:.3f}".format(*color), make)


def concrete(color=(0.42, 0.41, 0.39)):
    def make():
        made, w, shader = weave.material("Concrete", color)
        where = _grain(w)
        cloud = w.noise(where, 1.3, 8.0, 0.65)
        w.tree.links.new(w.mix(w.ramp(cloud, 0.3, 0.7), _tone(color, 0.75), _tone(color, 1.15)), shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.85
        _bump(w, shader, w.noise(where, 40, 5.0, 0.7), 0.2, 0.004)
        return made
    return _once("concrete {:.3f} {:.3f} {:.3f}".format(*color), make)


def cloth(color, name="Cloth"):
    def make():
        made, w, shader = weave.material(name, color)
        where = _grain(w)
        parts = w.node('ShaderNodeSeparateXYZ', ((0, where),))
        threads = [w.math('SINE', w.math('MULTIPLY', parts.outputs[i], math.tau / 0.0032)) for i in range(3)]
        weft = w.math('MULTIPLY', w.math('ADD', threads[0], threads[1]), threads[2])
        cloud = w.noise(where, 9.0, 5.0, 0.6)
        w.tree.links.new(w.mix(w.ramp(cloud, 0.3, 0.7), _tone(color, 0.92), _tone(color, 1.05)), shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.95
        shader.inputs["Sheen Weight"].default_value = 0.35
        _bump(w, shader, w.math('ADD', weft, w.math('MULTIPLY', cloud, 5.0)), 0.25, 0.0008)
        return made
    return _once("cloth {:s} {:.3f} {:.3f} {:.3f}".format(name, *color), make)


def metal(kind='STEEL'):
    color, rough = {'STEEL': ((0.62, 0.63, 0.64), 0.28), 'BLACK': ((0.022, 0.022, 0.024), 0.42), 'BRASS': ((0.68, 0.46, 0.18), 0.25)}[kind]

    def make():
        made, _w, shader = weave.material("Black metal" if kind == 'BLACK' else kind.title(), color)
        shader.inputs["Base Color"].default_value = (*color, 1.0)
        shader.inputs["Metallic"].default_value = 0.4 if kind == 'BLACK' else 1.0
        shader.inputs["Roughness"].default_value = rough
        return made
    return _once("metal " + kind, make)


def pane():
    """Window glass: thin, so light goes straight through it, and it mirrors what is seen at a flat angle."""
    def make():
        made, w, shader = weave.material("Window glass", (0.55, 0.68, 0.72))
        tree = w.tree
        clear = w.node('ShaderNodeBsdfTransparent', (("Color", (0.93, 0.97, 0.96, 1)),))
        mirror = w.node('ShaderNodeBsdfGlossy', (("Color", (1, 1, 1, 1)), ("Roughness", 0.02)))
        both = w.node('ShaderNodeMixShader', ((0, w.math('ADD', 0.03, w.math('MULTIPLY', w.node('ShaderNodeFresnel', (("IOR", 1.45),)).outputs[0], 0.9))),))
        tree.links.new(clear.outputs[0], both.inputs[1])
        tree.links.new(mirror.outputs[0], both.inputs[2])
        tree.links.new(both.outputs[0], next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL').inputs["Surface"])
        tree.nodes.remove(shader)
        made.use_transparent_shadow = True
        made.surface_render_method = 'BLENDED'  # Without it, what is behind the glass is grainy.
        return made
    return _once("pane", make)


def books():
    """Backs of books, each in a colour of its own."""
    def make():
        made, w, shader = weave.material("Books", (0.3, 0.16, 0.11))
        ramp = w.node('ShaderNodeValToRGB', ((0, _tint(w)),))
        ramp.color_ramp.interpolation = 'CONSTANT'
        colors = ("#7A2E26", "#2F4858", "#D9CDB4", "#3E5641", "#B98B3E", "#23262B", "#8C5A3C", "#ECE7DC", "#54708A", "#A34A3B")
        for i, text in enumerate(colors):
            stop = ramp.color_ramp.elements[i] if i < 2 else ramp.color_ramp.elements.new(i / len(colors))
            stop.position, stop.color = i / len(colors), materials.hex_color(text)
        w.tree.links.new(ramp.outputs[0], shader.inputs["Base Color"])
        shader.inputs["Roughness"].default_value = 0.6
        return made
    return _once("books", make)


def shade(color=(0.95, 0.86, 0.7)):
    """A lamp shade that light comes through."""
    def make():
        made, _w, shader = weave.material("Lamp shade", color)
        shader.inputs["Base Color"].default_value = (*color, 1.0)
        shader.inputs["Roughness"].default_value = 0.9
        shader.inputs["Emission Color"].default_value = (1.0, 0.72, 0.42, 1.0)
        shader.inputs["Emission Strength"].default_value = 1.6
        return made
    return _once("shade {:.3f} {:.3f} {:.3f}".format(*color), make)
