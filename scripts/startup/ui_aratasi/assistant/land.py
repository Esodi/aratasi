# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Land to stand on: plains, hills, mountains, dunes, an island, a canyon, a valley.

The ground is flat where things already stand or where something will be built, roads are laid
through it, water fills it up to a level, and beyond its edge the land goes on to the horizon.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Vector

from .. import copies, lighting, materials, motion, sky, stages, weave
from . import travel
from .base import ToolError, one_line, rounded

KINDS = {  # How high it usually is for its width, and what covers it.
    'PLAIN': (0.012, 'GRASS'), 'HILLS': (0.08, 'GRASS'), 'MOUNTAINS': (0.4, 'GRASS'), 'DUNES': (0.05, 'SAND'), 'ISLAND': (0.12, 'GRASS'),
    'CANYON': (0.2, 'ROCK'), 'VALLEY': (0.25, 'GRASS'), 'LAKE': (0.03, 'GRASS')}
_LAKE = 0.3, 0.17  # How far behind the middle the lake lies and half its width, as shares of the size.
COVERS = {  # Two colours that lie mixed, how rough, and how strong its unevenness is.
    'GRASS': ((0.055, 0.105, 0.018), (0.115, 0.15, 0.035), 0.95, 0.5), 'SAND': ((0.52, 0.36, 0.19), (0.66, 0.49, 0.29), 0.9, 0.25),
    'SNOW': ((0.78, 0.83, 0.9), (0.9, 0.93, 0.97), 0.55, 0.15), 'SOIL': ((0.07, 0.042, 0.022), (0.13, 0.085, 0.05), 0.95, 0.6),
    'ROCK': ((0.13, 0.115, 0.1), (0.27, 0.245, 0.215), 0.9, 1.0)}
TAG = "aratasi_land"  # Its water level, or a very low number.
_DRY = -1e9


# -----------------------------------------------------------------------------
# Heights

def _noise(x, y, seed):
    """Smooth chance over a plane, about -1 to 1, the same for the same place."""
    chance = np.random.default_rng(seed)
    order = np.tile(chance.permutation(256), 2)
    angle = chance.random(256) * math.tau
    gx, gy = np.cos(angle), np.sin(angle)
    xi, yi = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    xf, yf = x - xi, y - yi

    def corner(i, j):
        which = order[order[(xi + i) & 255] + ((yi + j) & 255)]
        return gx[which] * (xf - i) + gy[which] * (yf - j)
    u, v = (t * t * t * (t * (t * 6 - 15) + 10) for t in (xf, yf))
    low = corner(0, 0) * (1 - u) + corner(1, 0) * u
    high = corner(0, 1) * (1 - u) + corner(1, 1) * u
    return (low * (1 - v) + high * v) * 1.5


def _layers(x, y, seed, count, gain=0.45, sharp=False, cell=0.0):
    """
    Large forms with smaller ones on them. ``sharp`` makes ridges, whose slopes stay calmer than their edges. What is too
    small for points ``cell`` apart is left out: it would only show as spikes.
    """
    total, size, whole, last = np.zeros_like(x), 1.0, 0.0, 1.0
    for i in range(count):
        turn = 0.6 * i
        a, b = (x * math.cos(turn) - y * math.sin(turn)) * 2.03 ** i, (x * math.sin(turn) + y * math.cos(turn)) * 2.03 ** i
        value = _noise(a + 17.3 * i, b - 9.1 * i, seed + i)
        fits = np.clip(0.4 / np.maximum(cell * 2.03 ** i, 1e-9) - 0.6, 0, 1)
        if sharp:
            value = 0.55 + ((1 - np.abs(value)) ** 2 - 0.55) * fits
            value, last = value * last, np.clip(value * 1.6, 0, 1)
        else:
            value = value * fits
        total += value * size
        whole += size
        size *= gain
    return total / whole


def _step(value, low, high):
    p = np.clip((value - low) / (high - low), 0, 1)
    return p * p * (3 - 2 * p)


def _raw(kind, x, y, size, seed, cell=0.0):
    """The bare form, as a share of its height, for points about ``cell`` apart."""
    c = cell / size
    if kind == 'PLAIN':
        return _layers(x / size * 3, y / size * 3, seed, 4, cell=3 * c)
    if kind == 'HILLS':
        return _layers(x / size * 3.2, y / size * 3.2, seed, 5, 0.36, cell=3.2 * c)
    away = np.hypot(x, y) / size
    if kind == 'MOUNTAINS':
        bend = _noise(x / size * 2, y / size * 2, seed + 50) * 0.35, _noise(x / size * 2 + 7, y / size * 2, seed + 51) * 0.35
        peaks = _layers(x / size * 2.4 + bend[0], y / size * 2.4 + bend[1], seed, 8, 0.48, True, 2.4 * c)
        return peaks * (0.1 + 0.9 * _step(away, 0.08, 0.5)) + 0.04 * _layers(x / size * 9, y / size * 9, seed + 60, 4, cell=9 * c)
    if kind == 'DUNES':
        along = x / size * 7 + _noise(x / size * 2, y / size * 2.5, seed) * 1.6 + y / size * 1.2
        share = along - np.floor(along)
        wave = np.where(share < 0.74, _step(share, 0, 0.8) / 0.976, 1 - _step(share, 0.72, 1.0))
        wave = 0.5 + (wave - 0.5) * np.clip(0.25 / np.maximum(7 * c, 1e-9) - 0.6, 0, 1)
        return wave * (0.55 + 0.45 * _noise(x / size * 3, y / size * 3, seed + 9)) + 0.15 * _noise(x / size * 1.5, y / size * 1.5, seed + 4)
    if kind == 'ISLAND':
        shore = 0.36 + 0.09 * _layers(np.cos(np.arctan2(y, x)) * 1.6 + 5, np.sin(np.arctan2(y, x)) * 1.6, seed, 4)
        inland = 1 - _step(away, shore * 0.25, shore)
        return inland * (0.55 + 0.6 * (_layers(x / size * 4, y / size * 4, seed + 3, 5, 0.42, cell=4 * c) + 0.35)) + 0.05 - 0.55 * _step(away, shore * 0.8, shore * 1.7)
    if kind == 'LAKE':  # A meadow, and one lake behind its middle.
        y = y - _LAKE[0] * size
        turn = np.arctan2(y, x)
        shore = _LAKE[1] * (1 + 0.3 * _layers(np.cos(turn) * 1.6 + 5, np.sin(turn) * 1.6, seed, 4))
        away = np.hypot(x, y) / size
        rise = _step(away, shore, shore * 3)
        return 0.05 - 0.55 * (1 - _step(away, shore * 0.45, shore * 1.08)) + rise * (0.2 + 0.5 * np.clip(_layers(x / size * 4, y / size * 4, seed + 3, 5, 0.42, cell=4 * c) + 0.5, 0, None))
    if kind == 'CANYON':
        river = _noise(y / size * 1.6, np.zeros_like(y), seed) * 0.22 * size
        off = np.abs(x - river + _layers(x / size * 6, y / size * 6, seed + 5, 4, cell=6 * c) * 0.09 * size) / size
        wall = _step(off, 0.05, 0.2)
        steps = 5.0  # Layers of rock that wear down to terraces.
        part = wall * steps
        wall = (np.floor(part) + _step(part - np.floor(part), 0.55, 1.0)) / steps
        return wall + 0.05 * _layers(x / size * 8, y / size * 8, seed + 8, 5, cell=8 * c)
    river = _noise(y / size * 1.3, np.zeros_like(y), seed) * 0.15 * size  # A valley.
    off = np.abs(x - river) / size
    return _step(off, 0.04, 0.55) * (0.75 + 0.5 * _layers(x / size * 4, y / size * 4, seed + 2, 6, 0.45, cell=4 * c)) + 0.03 * _layers(x / size * 8, y / size * 8, seed + 3, 4, cell=8 * c)


def _to_line(x, y, line):
    """How far every place is from a line, and which of its points is nearest."""
    far, near = np.empty(len(x)), np.empty(len(x), np.int64)
    for i in range(0, len(x), 8192):
        off = (x[i:i + 8192, None] - line[None, :, 0]) ** 2 + (y[i:i + 8192, None] - line[None, :, 1]) ** 2
        near[i:i + 8192] = off.argmin(axis=1)
        far[i:i + 8192] = np.sqrt(off.min(axis=1))
    return far, near


class _Form:
    """The land as a rule: the height of any place, near or far."""

    def __init__(self, kind, size, height, seed, middle):
        self.kind, self.size, self.height, self.seed, self.middle = kind, size, height, seed, middle
        self.spots, self.roads = [], []
        self.base = 0.0
        if kind not in {'ISLAND', 'CANYON'}:
            self.base = float(self.bare(np.array([middle[0]]), np.array([middle[1]]))[0])

    def bare(self, x, y, cell=0.0):
        return _raw(self.kind, x - self.middle[0], y - self.middle[1], self.size, self.seed, cell) * self.height - self.base

    def spot(self, x, y, radius, z=None):
        if z is None:
            around = np.linspace(0, math.tau, 24, endpoint=False)
            z = float(self.at(x + np.cos(around) * radius * 0.6, y + np.sin(around) * radius * 0.6)[0].mean())
        self.spots.append((x, y, radius, z))
        return z

    def road(self, points, width, loop):
        line = travel.smooth_line([(*p[:2], 0.0) for p in points], loop)
        far = travel.lengths(line)
        line = travel.along(line, far, np.linspace(0, far[-1], min(max(int(far[-1] / max(width / 3, self.size / 1500)), 8), 3000)))
        heights = self.at(line[:, 0], line[:, 1])[0]
        gap = far[-1] / (len(line) - 1)
        ground, reach = heights, 2 * width / gap
        while True:  # So many of its points are evened out together, until a car can drive there: through a hill, not over it.
            many = min(int(reach), len(ground) - 1)
            window = np.hanning(2 * many + 3)[1:-1]
            wide = np.pad(ground, many, mode='wrap') if loop else np.pad(ground, many, mode='reflect', reflect_type='odd')
            heights = np.convolve(wide, window / window.sum(), 'valid')
            steep = np.abs(np.diff(heights)) / gap
            if steep.max() <= 0.14 or many >= len(ground) // 3:
                break
            reach *= 1.5
        self.roads.append((line[:, :2], heights, width))
        return float(far[-1]), float(steep.max())

    def at(self, x, y, cell=0.0):
        """The heights, how much each place is road, and how much of it was built on."""
        z, road, built = self.bare(x, y, cell), np.zeros_like(x), np.zeros_like(x)
        for line, heights, width in self.roads:
            near = (x > line[:, 0].min() - 9 * width) & (x < line[:, 0].max() + 9 * width) & (y > line[:, 1].min() - 9 * width) & (y < line[:, 1].max() + 9 * width)
            if not near.any():
                continue
            far, which = _to_line(x[near], y[near], line)
            aim = heights[which]
            bank = np.clip(np.abs(z[near] - aim) / 0.6, width * 0.6, width * 8)
            share = 1 - _step(far, width * 0.62, width * 0.62 + bank)
            z[near] += (aim - z[near]) * share
            road[near] = np.maximum(road[near], 1 - _step(far, width * 0.42, width * 0.58))
        for a, b, radius, level in self.spots:
            off = np.hypot(x - a, y - b)
            bank = np.clip(np.abs(z - level) / 0.6, radius * 0.4, radius * 4 + 5)
            share = 1 - _step(off, radius, radius + bank)
            z += (level - z) * share
            built = np.maximum(built, 1 - _step(off, radius * 0.95, radius * 1.1))
        return z, road, built


# -----------------------------------------------------------------------------
# What it looks like

def _ground(name, cover, kind, low, high, water, size):
    made, w, shader = weave.material(name, (0.42, 0.18, 0.09) if kind == 'CANYON' else COVERS[cover][1])
    place = w.node('ShaderNodeNewGeometry')
    where, up = place.outputs["Position"], w.node('ShaderNodeSeparateXYZ', ((0, place.outputs["Normal"]),)).outputs[2]
    z = w.node('ShaderNodeSeparateXYZ', ((0, where),)).outputs[2]
    broad, middling, fine = w.noise(where, 9.0 / size, 5.0), w.noise(where, 70.0 / size, 9.0, 0.62), w.noise(where, 2.5, 6.0, 0.6)
    uneven = w.math('ADD', w.math('MULTIPLY', w.math('SUBTRACT', middling, 0.5), 1.5), w.math('MULTIPLY', w.math('SUBTRACT', fine, 0.5), 0.5))

    def covered(key):
        one, other, _rough, _bump = COVERS[key]
        return w.mix(w.ramp(w.math('ADD', w.math('MULTIPLY', w.math('ADD', broad, middling), 0.32), w.math('MULTIPLY', fine, 0.36)), 0.38, 0.62), one, other)
    color = covered(cover)
    rock = covered('ROCK')
    if kind == 'CANYON':  # Layers of red stone.
        layer = w.math('FRACT', w.math('MULTIPLY', w.math('ADD', z, w.math('MULTIPLY', uneven, 0.06 * (high - low))), 7.0 / max(high - low, 1e-6)))
        rock = w.mix(w.ramp(layer, 0.2, 0.8), (0.32, 0.11, 0.05), (0.52, 0.25, 0.13))
        color = w.mix(w.ramp(up, 0.8, 0.95), rock, (0.45, 0.25, 0.14))
    elif cover not in {'SNOW', 'ROCK'}:
        steep = w.math('ADD', up, w.math('MULTIPLY', uneven, 0.22))
        limit = (0.86, 0.8) if kind in {'MOUNTAINS', 'VALLEY'} else (0.76, 0.7)
        if cover != 'SAND':
            color = w.mix(w.ramp(steep, *limit), color, rock)
    if kind == 'MOUNTAINS' and cover != 'SNOW':
        line = low + 0.52 * (high - low)
        lying = w.math('MULTIPLY', w.ramp(w.math('ADD', z, w.math('MULTIPLY', uneven, 0.22 * (high - low))), line, line + 0.07 * (high - low)), w.ramp(up, 0.55, 0.72))
        color = w.mix(lying, color, COVERS['SNOW'][1])
    if water > _DRY and cover in {'GRASS', 'SOIL'}:
        beach = max(0.03 * (high - low), 0.15)
        color = w.mix(w.ramp(w.math('ADD', z, w.math('MULTIPLY', uneven, beach)), water + beach * 1.6, water + beach * 0.8), color, covered('SAND'))
    road = w.node('ShaderNodeAttribute', attribute_name="path").outputs["Fac"]
    worn = w.ramp(w.math('ADD', road, w.math('MULTIPLY', w.math('SUBTRACT', fine, 0.5), 0.5)), 0.4, 0.6)
    color = w.mix(worn, color, w.mix(fine, (0.16, 0.125, 0.09), (0.3, 0.25, 0.19)))
    w.tree.links.new(color, shader.inputs["Base Color"])
    _one, _other, rough, bump = COVERS[cover]
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Specular IOR Level"].default_value = 0.2
    relief = w.math('ADD', w.math('MULTIPLY', w.noise(where, 6.0, 5.0, 0.65), 0.06), w.math('MULTIPLY', w.noise(where, 0.6, 4.0), 0.3))
    if cover == 'SAND':  # Ripples across the wind.
        ripple = w.node('ShaderNodeTexWave', (("Vector", where), ("Scale", 2.2), ("Distortion", 5.0), ("Detail", 2.0), ("Detail Scale", 0.6))).outputs[1]
        relief = w.math('ADD', relief, w.math('MULTIPLY', ripple, 0.03))
    w.tree.links.new(w.out('ShaderNodeBump', (("Strength", bump), ("Distance", 1.0), ("Height", relief))), shader.inputs["Normal"])
    sky.hazy(made, w)
    return made


def _water_look(wide):
    made, w, shader = weave.material("Open water", (0.05, 0.17, 0.22))
    where = w.node('ShaderNodeNewGeometry').outputs["Position"]
    for key, value in (("Base Color", (0.012, 0.075, 0.085, 1)), ("Roughness", 0.06), ("IOR", 1.333), ("Transmission Weight", 0.35)):
        shader.inputs[key].default_value = value
    waves = w.math('ADD', w.math('MULTIPLY', w.noise(where, 0.35, 3.0), 0.25), w.math('MULTIPLY', w.noise(where, 2.4, 3.0), 0.05))
    if wide > 500:
        waves = w.math('ADD', waves, w.math('MULTIPLY', w.noise(where, 0.04, 2.0), 1.2))
    w.tree.links.new(w.out('ShaderNodeBump', (("Strength", 0.35), ("Distance", 1.0), ("Height", waves))), shader.inputs["Normal"])
    materials.see_through(made)
    sky.hazy(made, w)
    return made


# -----------------------------------------------------------------------------
# The shapes

def _mesh(name, points, faces, road=None, grow=None):
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(points))
    mesh.vertices.foreach_set("co", np.asarray(points, np.float32).ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.astype(np.int32).ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    mesh.shade_smooth()
    for key, values in (("path", road), ("grow", grow)):
        if values is not None:
            mesh.attributes.new(key, 'FLOAT', 'POINT').data.foreach_set("value", np.asarray(values, np.float32))
    return mesh


def _put(name, mesh, at, mark):
    obj = bpy.data.objects.new(name, mesh)
    obj.location = at
    lighting.surround(bpy.context.scene, obj, mark)
    return obj


def _set_down(form, grid, water):
    """Plants that grew on the land before stand on the new one, except where there is now a road, a house or water."""
    count = gone = 0
    many = len(grid) - 1

    def height(x, y, otherwise):
        """That of the mesh itself, between its points, which is what one sees."""
        a, b = ((v - m + form.size / 2) / form.size * many for v, m in zip((x, y), form.middle))
        i, j = (np.clip(np.floor(v).astype(np.int64), 0, many - 1) for v in (a, b))
        u, v = a - i, b - j
        z = (grid[j, i] * (1 - u) + grid[j, i + 1] * u) * (1 - v) + (grid[j + 1, i] * (1 - u) + grid[j + 1, i + 1] * u) * v
        return np.where((a >= 0) & (a <= many) & (b >= 0) & (b <= many), z, otherwise)
    for obj in [o for o in bpy.context.scene.objects if o.get(lighting.AROUND) == "PLANTS"]:
        if copies.TAG not in obj:
            x, y = np.array([obj.location.x]), np.array([obj.location.y])
            obj.location.z = height(x, y, form.at(x, y)[0])[0]
            continue
        size = len(obj.data.vertices)
        places = np.empty(size * 3, np.float32)
        obj.data.vertices.foreach_get("co", places)
        places = places.reshape(-1, 3).astype(np.float64) + np.array(obj.location)
        z, road, built = form.at(places[:, 0], places[:, 1])
        places[:, 2] = z = height(places[:, 0], places[:, 1], z)
        obj.data.vertices.foreach_set("co", (places - np.array(obj.location)).astype(np.float32).ravel())
        drop = (road > 0.3) | (built > 0.5) | (z < water)
        if drop.any():
            changed = bmesh.new()
            changed.from_mesh(obj.data)
            changed.verts.ensure_lookup_table()
            bmesh.ops.delete(changed, geom=[changed.verts[i] for i in np.nonzero(drop)[0]], context='VERTS')
            changed.to_mesh(obj.data)
            changed.free()
        obj.data.update()
        obj[copies.TAG] = len(obj.data.vertices)
        count, gone = count + size - int(drop.sum()), gone + int(drop.sum())
    if not count and not gone:
        return ""
    return "{:d} plants and rocks that were there stand on the new ground{:s}".format(
        count, "; {:d} are gone, where a path, a building or water is now".format(gone) if gone else "")


TREES = {'OAK', 'BIRCH', 'PINE', 'PALM', 'CACTUS'}


def footing(obj, wide=0.05):
    """
    The room a thing takes up where it stands. Of a tree that is the foot of its trunk, not its crown, and its roots are in the
    ground: ``wide`` is the share of its height kept free around it.
    """
    low, high = motion._bounds(obj)
    if obj.get("aratasi_grown") not in TREES:
        return low, high
    foot = obj.matrix_world.translation
    wide *= high.z - low.z
    return Vector((foot.x - wide, foot.y - wide, foot.z)), Vector((foot.x + wide, foot.y + wide, high.z))


def _standing(old):
    """
    Where things stand already: the middle and half the width of each, and the height of its foot. ``old`` is the land
    they stand on so far; without one, the ground is where most of them stand, by the room they take up.
    """
    found = []
    things = [o for o in bpy.context.scene.objects if o.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'} and o.visible_get()
              and lighting.AROUND not in o and lighting.FLOOR_TAG not in o]
    boxes = [footing(o) for o in things]
    def standing_at(level):
        return sum((high.x - low.x) * (high.y - low.y) for low, high in boxes if abs(low.z - level) < 0.3)
    ground_ = max((low.z for low, _high in boxes), key=lambda level: (round(standing_at(level), 3), -level), default=0.0)
    for low, high in boxes:
        x, y = (low.x + high.x) / 2, (low.y + high.y) / 2
        if any(a.z < low.z - 0.01 and a.x < x < b.x and a.y < y < b.y and high.z <= b.z + 0.01 for a, b in boxes if (b - a).length > (high - low).length):
            continue  # The door of a house and the table in it stand on its floor, not on the ground.
        ground = height_at(old, x, y) if old is not None else None
        if ground is None and abs(low.z - ground_) < 0.3 or ground is not None and low.z < ground + 0.3:
            found.append((x, y, (high - low).xy.length / 2 * 1.05 + 0.3, low.z))
    return found, things, boxes


def of(scene):
    """The land of a scene, or None."""
    return next((o for o in scene.objects if TAG in o and o.type == 'MESH'), None)


def height_at(obj, x, y):
    """The height of the land at a place, or None beside it."""
    into = obj.matrix_world.inverted()
    # From just above the highest point: a ray from far away is only exact to a centimetre.
    top = max((obj.matrix_world @ Vector(c)).z for c in obj.bound_box) + 1
    start, way = into @ Vector((x, y, top)), into.to_3x3() @ Vector((0, 0, -1))
    hit, at, _normal, _index = obj.ray_cast(start, way)
    return (obj.matrix_world @ at).z if hit else None


def landscape(args):
    """The tool ``landscape``."""
    kind = args["kind"]
    size = float(args.get("size", 300))
    if not 5 <= size <= 50_000:
        raise ToolError("size is the width of the land in metres, from 5 to 50000")
    usual, cover = KINDS[kind]
    height = float(args.get("height", usual * size))
    if not 0 <= height <= size:
        raise ToolError("height is that of the highest hills in metres, from 0 to the size of the land, {:g}".format(size))
    cover = args.get("cover", cover)
    stages.set_mode('OBJECT')
    scene = bpy.context.scene
    bpy.context.view_layer.update()
    old = of(scene)
    spots, things, boxes = _standing(old)
    middle = (0.0, 0.0) if old is None else tuple(old.location.xy)
    for one in [o for o in scene.objects if o.get(lighting.AROUND) in {"LAND", "FAR LAND", "SEA"}]:
        mesh = one.data
        bpy.data.objects.remove(one)
        if not mesh.users:
            bpy.data.meshes.remove(mesh)
    if boxes and (old is None or not all(abs(v - m) < 0.45 * size for box in boxes for corner in box for v, m in zip(corner.xy, middle))):
        low, high = (Vector([pick(box[side][i] for box in boxes) for i in range(2)]) for side, pick in ((0, min), (1, max)))
        middle = tuple((low + high) / 2)
        if (high - low).length > size:
            raise ToolError("what stands here is {:.3g} m wide; the land has to be larger than that".format((high - low).length))
    form = _Form(kind, size, height, int(args.get("seed", 1)), middle)
    said = []
    for spot in args.get("flat") or ():
        radius = float(spot.get("radius", 10))
        if not 0 < radius < size:
            raise ToolError("the radius of a flat place has to be more than 0 and less than the size of the land")
        z = form.spot(float(spot["at"][0]), float(spot["at"][1]), radius, spot["at"][2] if len(spot["at"]) > 2 and spot["at"][2] else None)
        said.append("flat ground of radius {:.3g} m around [{:.4g}, {:.4g}] at z {:.4g}".format(radius, spot["at"][0], spot["at"][1], z))
    for x, y, radius, z in spots[:200]:
        form.spot(x, y, radius, z)
    if spots:
        said.append("the ground is flat under the {:d} thing{:s} that stand{:s} there already".format(len(spots), "" if len(spots) == 1 else "s", "s" if len(spots) == 1 else ""))
    narrow = size
    for road in args.get("paths") or ():
        width = float(road.get("width", 3))
        if len(road["points"]) < 2 or not 0 < width < size / 2:
            raise ToolError("a path needs two points or more, and a width in metres")
        long_, steep = form.road(road["points"], width, bool(road.get("loop")))
        narrow = min(narrow, width)
        said.append("a path {:.4g} m long and {:.3g} m wide, at most {:.0f} % steep".format(long_, width, 100 * steep))
    detail = min(max(int(args.get("detail", 2)), 1), 3)
    count = int(np.clip(size / (narrow / 3), {1: 160, 2: 300, 3: 520}[detail], {1: 260, 2: 520, 3: 900}[detail]))
    water = float(args["water"]) if "water" in args and kind != 'LAKE' else -form.base if kind == 'LAKE' else 0.0 if kind == 'ISLAND' else _DRY
    # The land itself: a fine grid.
    line = np.linspace(-size / 2, size / 2, count + 1)
    gx, gy = (g.ravel() + m for g, m in zip(np.meshgrid(line, line), middle))
    cell = size / count
    z, road, built = form.at(gx, gy, cell)
    lowest, highest = float(z.min()), float(z.max())
    grid = z.reshape(count + 1, count + 1)
    slope = np.hypot(*np.gradient(grid, cell)).ravel()
    grow = (1 - _step(road, 0.05, 0.3)) * (1 - built) * _step(z, water, water + max(0.02 * height, 0.1)) if water > _DRY else (1 - _step(road, 0.05, 0.3)) * (1 - built)
    grow = grow * (1 - _step(slope, 0.7, 1.1))
    if kind == 'MOUNTAINS':
        grow = grow * (1 - _step(z, lowest + 0.38 * (highest - lowest), lowest + 0.5 * (highest - lowest)))
    index = np.arange((count + 1) ** 2).reshape(count + 1, count + 1)
    faces = np.stack([index[:-1, :-1], index[:-1, 1:], index[1:, 1:], index[1:, :-1]], axis=-1).reshape(-1, 4)
    at = Vector((*middle, 0.0))
    look = _ground("{:s} ground".format(kind.title()), cover, kind, lowest, highest, water, size)
    land = _put("Landscape", _mesh("Landscape", np.stack([gx - middle[0], gy - middle[1], z], axis=1), faces, road, grow), at, "LAND")
    land[TAG] = water
    land.data.materials.append(look)
    # Beyond its edge: rings that grow, from exactly the points of the edge.
    edge = np.concatenate([index[0, :-1], index[:-1, -1], index[-1, :0:-1], index[:0:-1, 0]])
    rings = [np.stack([gx[edge] - middle[0], gy[edge] - middle[1]], axis=1) * 1.06 ** i for i in range(48)]
    flat_rings = np.concatenate(rings)
    wider = np.repeat([size * 0.06 * 1.06 ** i for i in range(len(rings))], len(edge))  # The way from ring to ring.
    far = form.at(flat_rings[:, 0] + middle[0], flat_rings[:, 1] + middle[1], wider)[0]
    far[:len(edge)] = z[edge]
    many = len(edge)
    a = np.arange(many)
    b = (a + 1) % many
    faces = np.concatenate([np.stack([a + many * i, a + many * (i + 1), b + many * (i + 1), b + many * i], axis=1) for i in range(len(rings) - 1)])
    beyond = _put("Far land", _mesh("Far land", np.column_stack([flat_rings, far]), faces, np.zeros(len(far)), np.zeros(len(far))), at, "FAR LAND")
    beyond.data.materials.append(look)
    replanted = _set_down(form, grid, water)
    if replanted:
        said.append(replanted)
    if water > _DRY:
        wide = size * 1.06 ** (len(rings) - 1) / 2
        sea = _put("Open water", _mesh("Open water", [(-wide, -wide, 0), (wide, -wide, 0), (wide, wide, 0), (-wide, wide, 0)], np.array([[0, 1, 2, 3]])), at + Vector((0, 0, water)), "SEA")
        sea.data.materials.append(_water_look(size))
        share = float((z < water).mean())
        said.append("water up to z {:.4g} covers {:.0f} % of it, {:.3g} m deep at most".format(water, 100 * share, max(water - lowest, 0)))
        if kind == 'LAKE':
            wet = z < water
            said[-1] += ": one lake from x {:.0f} to {:.0f} and y {:.0f} to {:.0f}, with the meadow all around it".format(gx[wet].min(), gx[wet].max(), gy[wet].min(), gy[wet].max())
        if share < 0.001:
            said[-1] += ". WARNING: none of the land lies below that, so no water is seen; its lowest place is z {:.4g}".format(lowest)
        elif share > 0.6 and kind != 'ISLAND':
            said[-1] += ". NOTE: that is more water than land. For one lake in a meadow, call it again with kind LAKE; or with water {:.3g}, which covers about a quarter".format(float(np.quantile(z, 0.25)))
        drowned = [one_line(o.name) for o, (low, _high) in zip(things, boxes) if low.z < water - 0.02]
        if drowned:
            said.append("WARNING: {:s} stand{:s} in the water".format(", ".join(drowned[:6]), "s" if len(drowned) == 1 else ""))
    sky.tint(scene)
    bpy.context.view_layer.update()
    middle_z = height_at(land, *middle)
    text = "made {:s} of {:.4g} by {:.4g} m, from z {:.4g} to {:.4g}, in cells of {:.3g} m, covered with {:s}; it goes on to the horizon. In the middle, {!s}, the ground is at z {:.4g}.".format(
        kind.lower(), size, size, lowest, highest, cell, cover.lower(), rounded(middle), middle_z if middle_z is not None else 0.0)
    if said:
        text += "\n- " + "\n- ".join(said)
    if kind not in {'PLAIN'} and not args.get("flat") and not spots:
        text += "\nTo build on it, call landscape again with flat places, which tell their z. Plants and rocks: grow. Sky: set_lighting with DAY, SUNSET, NIGHT or OVERCAST."
    return text
