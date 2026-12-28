# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Things that break into pieces, as real things do: glass in shards around the place it was hit, wood in splinters along its grain,
stone in rough lumps. The pieces fill exactly the shape that was there, and fly, fall and come to rest by themselves.

The space is divided into cells around chosen points, each cell takes its share out of the thing, and the pieces are then let go
in a small world of their own. What came of it is saved as movement, so that nothing has to be worked out again later.
"""

import math

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector, noise
from mathutils.bvhtree import BVHTree

from .. import materials, motion, weave
from . import breeze, physics
from .base import ToolError, one_line

STUFF = ('GLASS', 'CERAMIC', 'STONE', 'WOOD', 'METAL', 'ICE')
TAG = "aratasi_broken"  # On a piece: the name of what it was a part of.
# Pieces if nothing is said, how rough the faces of a break are (in sizes of a piece), how long splinters are, kilograms in a cubic metre, bounce.
_HOW = {'GLASS': (70, 0.0, 1.0, 2500, 0.12), 'CERAMIC': (45, 0.03, 1.0, 2300, 0.18), 'STONE': (55, 0.13, 1.0, 2400, 0.08),
        'WOOD': (40, 0.06, 7.0, 600, 0.22), 'METAL': (24, 0.05, 1.0, 7800, 0.15), 'ICE': (50, 0.02, 1.0, 917, 0.1)}
_MOST = 400
_LED = 3  # For so many frames a piece is led, so that it leaves with a speed.
_FINE = 4  # So many steps of their own for one frame of the film.


# -----------------------------------------------------------------------------
# Cells

def _box(low, high):
    """The faces of a box, each as its corners in order, seen from outside against the clock."""
    x, y, z = zip(low, high)
    p = np.array([(x[i & 1], y[i >> 1 & 1], z[i >> 2 & 1]) for i in range(8)], float)
    return [p[list(face)] for face in ((0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5))]


def _cut(faces, point, normal):
    """What is left of a cell on the side of a plane that ``normal`` points away from."""
    left, rim = [], []
    for corners in faces:
        far = (corners - point) @ normal
        inside = far <= 0
        if inside.all():
            left.append(corners)
            continue
        if not inside.any():
            continue
        kept = []
        for i in range(len(corners)):
            j = (i + 1) % len(corners)
            if inside[i]:
                kept.append(corners[i])
            if inside[i] != inside[j]:
                spot = corners[i] + (corners[j] - corners[i]) * (far[i] / (far[i] - far[j]))
                kept.append(spot)
                rim.append(spot)
        if len(kept) >= 3:
            left.append(np.array(kept))
    if len(rim) < 3:
        return left if left else faces
    rim = np.array(rim)
    middle = rim.mean(axis=0)
    one = np.cross(normal, (1.0, 0, 0) if abs(normal[0]) < 0.8 else (0, 1.0, 0))
    one /= np.linalg.norm(one)
    other = np.cross(normal, one)
    around = np.arctan2((rim - middle) @ other, (rim - middle) @ one)
    rim = rim[np.argsort(around)]
    apart = np.linalg.norm(rim - np.roll(rim, 1, axis=0), axis=1) > 1e-9 * max(np.ptp(rim, axis=0).max(), 1e-9)
    if apart.sum() >= 3:
        left.append(rim[apart])
    return left


def cells(points, low, high):
    """The part of a box that is nearest to each of the points, as faces."""
    found = []
    for i, point in enumerate(points):
        faces = _box(low, high)
        far = np.linalg.norm(points - point, axis=1)
        for j in np.argsort(far)[1:]:
            reach = max(np.linalg.norm(corners - point, axis=1).max() for corners in faces)
            if far[j] / 2 > reach:
                break
            if far[j] > 1e-9:
                faces = _cut(faces, (points[j] + point) / 2, (points[j] - point) / far[j])
        found.append(faces)
    return found


def _rough(faces, much, wide, fine):
    """The faces of a cell with a surface like broken stone. Two neighbours get the same one, because it depends on the place alone."""
    points, triangles = [], []
    for corners in faces:
        middle = corners.mean(axis=0)
        for i in range(len(corners)):
            a, b = corners[i], corners[(i + 1) % len(corners)]
            start = len(points)
            for u in range(fine + 1):
                for v in range(fine + 1 - u):
                    points.append(middle + (a - middle) * u / fine + (b - middle) * v / fine)
            row = lambda u, v, start=start: start + u * (fine + 1) - u * (u - 1) // 2 + v
            for u in range(fine):
                for v in range(fine - u):
                    triangles.append((row(u, v), row(u + 1, v), row(u, v + 1)))
                    if v < fine - u - 1:
                        triangles.append((row(u + 1, v), row(u + 1, v + 1), row(u, v + 1)))
    points = np.array(points)
    whole, back = np.unique(np.round(points / (wide * 1e-5)).astype(np.int64), axis=0, return_inverse=True)
    first = np.zeros(len(whole), int)
    first[back.ravel()[::-1]] = np.arange(len(points))[::-1]
    points = points[first]
    triangles = back.ravel()[np.array(triangles)]
    triangles = triangles[(triangles[:, 0] != triangles[:, 1]) & (triangles[:, 1] != triangles[:, 2]) & (triangles[:, 0] != triangles[:, 2])]
    noise.seed_set(7)  # Or it would come from the clock, and the same thing break in another way each time.
    points = points + much * np.array([noise.turbulence_vector(Vector(p / wide), 3, False)[:] for p in points])
    return points, triangles


def _as_mesh(faces):
    """Points and faces of a cell, with every corner only once."""
    points = np.concatenate(faces)
    size = max(np.ptp(points, axis=0).max(), 1e-9)
    whole, back = np.unique(np.round(points / (size * 1e-6)).astype(np.int64), axis=0, return_inverse=True)
    first = np.zeros(len(whole), int)
    first[back.ravel()[::-1]] = np.arange(len(points))[::-1]
    numbers, at = [], 0
    for corners in faces:
        ring = list(dict.fromkeys(back.ravel()[at:at + len(corners)].tolist()))
        at += len(corners)
        if len(ring) >= 3:
            numbers.append(ring)
    return points[first], numbers


# -----------------------------------------------------------------------------
# Where the points are

class _Shape:
    """The outside of a thing in the world, as triangles."""

    def __init__(self, obj):
        seen = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = seen.to_mesh()
        mesh.calc_loop_triangles()
        corners = np.empty(len(mesh.loop_triangles) * 3, np.int32)
        mesh.loop_triangles.foreach_get("vertices", corners)
        points = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", points)
        into = np.array(obj.matrix_world)
        self.points = points.reshape(-1, 3).astype(float) @ into[:3, :3].T + into[:3, 3]
        self.triangles = corners.reshape(-1, 3)
        edges = np.sort(np.concatenate([self.triangles[:, [0, 1]], self.triangles[:, [1, 2]], self.triangles[:, [2, 0]]]), axis=1)
        count = np.unique(edges, axis=0, return_counts=True)[1] if len(edges) else np.zeros(1, int)
        self.closed = bool(len(edges)) and bool((count == 2).all())
        seen.to_mesh_clear()
        a, b, c = (self.points[self.triangles[:, i]] for i in range(3))
        self.areas = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
        self.volume = abs(float((a * np.cross(b, c)).sum() / 6))
        self.low, self.high = self.points.min(axis=0), self.points.max(axis=0)
        self.tree = BVHTree.FromPolygons(self.points.tolist(), self.triangles.tolist())

    def on(self, count, chance):
        """Points spread evenly over the surface."""
        chosen = chance.choice(len(self.triangles), count, p=self.areas / self.areas.sum())
        u, v = chance.random((2, count))
        u, v = np.where(u + v > 1, 1 - u, u), np.where(u + v > 1, 1 - v, v)
        a, b, c = (self.points[self.triangles[chosen, i]] for i in range(3))
        return a + (b - a) * u[:, None] + (c - a) * v[:, None]

    def inside(self, points):
        """Which points are inside, by how often a line from them passes through the surface."""
        way = Vector((0.2938, 0.4117, 0.8626)).normalized()
        found = np.zeros(len(points), bool)
        for i, point in enumerate(points):
            start, times = Vector(point), 0
            while times < 64:
                spot, _normal, _face, far = self.tree.ray_cast(start, way)
                if spot is None:
                    break
                times += 1
                start = spot + way * 1e-5 * max(float((self.high - self.low).max()), 1e-6)
            found[i] = times % 2 == 1
        return found


def _spread(choice, count, near, chance):
    """``count`` out of many points so that they keep a distance, which is ``near`` (a share, 1 is usual) of the usual one at each point."""
    kept = [int(chance.integers(len(choice)))]
    far = np.linalg.norm(choice - choice[kept[0]], axis=1) / near
    for _ in range(count - 1):
        best = int(np.argmax(far * chance.uniform(0.75, 1.0, len(far))))
        if far[best] <= 0:
            break
        kept.append(best)
        far = np.minimum(far, np.linalg.norm(choice - choice[best], axis=1) / near)
    return choice[kept]


def _centres(shape, stuff, many, hit, chance):
    """Around which points the pieces are, in the world."""
    size = shape.high - shape.low
    thin = int(np.argmin(size))
    order = np.sort(size)
    if stuff in {'GLASS', 'ICE'} and hit is not None and order[0] < 0.12 * order[1]:
        # A pane: cracks go out from the place it was hit, and rings around it.
        flat = [i for i in range(3) if i != thin]
        reach = max(np.linalg.norm(corner - hit[flat]) for corner in [(a, b) for a in (shape.low[flat[0]], shape.high[flat[0]]) for b in (shape.low[flat[1]], shape.high[flat[1]])])
        spokes = int(np.clip(round(math.sqrt(many) * 1.35), 6, 26))
        rings = max(int(round(many / spokes * 1.35)), 2)  # Some of them are beyond the edge.
        first = reach * 0.045
        points = []
        for k in range(rings):
            far = first * (reach / first) ** (k / max(rings - 1, 1))
            turn = chance.uniform(0, 2 * math.pi)
            for s in range(spokes):
                angle = turn + 2 * math.pi * (s + chance.uniform(-0.28, 0.28)) / spokes
                spot = np.array(shape.low + shape.high) / 2
                spot[flat] = hit[flat] + np.array((math.cos(angle), math.sin(angle))) * far * chance.uniform(0.82, 1.2)
                if all(shape.low[i] <= spot[i] <= shape.high[i] for i in flat):
                    points.append(spot)
        return np.array(points)
    solid = shape.closed and shape.volume > 0.25 * float(np.prod(size))
    if solid:
        choice = shape.low + size * chance.random((many * 40, 3))
        choice = choice[shape.inside(choice)]
        if len(choice) < many * 3:
            solid = False
    if not solid:
        choice = shape.on(max(many * 25, 600), chance)
    near = np.ones(len(choice))
    if hit is not None:  # Smaller where it was struck.
        near = 0.28 + 0.95 * np.clip(np.linalg.norm(choice - hit, axis=1) / (0.6 * float(np.linalg.norm(size))), 0, 1)
    return _spread(choice, many, near, chance)


# -----------------------------------------------------------------------------
# Pieces

class Piece:
    """One piece: its mesh, counted from its own middle, and where that middle is in the thing before it broke."""

    def __init__(self, mesh, middle, volume, source):
        self.mesh, self.middle, self.volume, self.source, self.obj = mesh, middle, volume, source, None


def _numbers(mesh):
    """Points, triangles and which face each triangle is from, as arrays."""
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    corners, faces = np.empty(count * 3, np.int32), np.empty(count, np.int32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    mesh.loop_triangles.foreach_get("polygon_index", faces)
    return points.reshape(-1, 3).astype(float), corners.reshape(-1, 3), faces


def _apart(count, triangles):
    """To which connected part each point belongs."""
    part = np.arange(count)
    while True:
        low = part[triangles].min(axis=1)
        new = part.copy()
        for i in range(3):
            np.minimum.at(new, triangles[:, i], low)
        new = new[new]
        if (new == part).all():
            return part
        part = new


def _weigh(points, triangles):
    """Volume and middle of a closed shape."""
    if not len(triangles):
        return 0.0, None
    a, b, c = (points[triangles[:, i]] for i in range(3))
    share = (a * np.cross(b, c)).sum(axis=1) / 6
    whole = float(share.sum())
    if abs(whole) < 1e-18:
        return 0.0, None
    return abs(whole), ((a + b + c) / 4 * share[:, None]).sum(axis=0) / whole


def _inside_of(stuff, obj):
    """The material of the faces where something broke."""
    first = next((slot.material for slot in obj.material_slots if slot.material is not None), None)
    if stuff in {'GLASS', 'ICE', 'METAL'} and first is not None:
        return first
    name = "Broken " + stuff.lower()
    known = bpy.data.materials.get(name)
    if known is not None and stuff != 'STONE':
        return known
    color, rough, grain = {'GLASS': ((0.55, 0.75, 0.7), 0.05, 0), 'ICE': ((0.75, 0.88, 0.95), 0.15, 0), 'METAL': ((0.55, 0.55, 0.56), 0.35, 60),
                           'CERAMIC': ((0.78, 0.72, 0.64), 0.75, 90), 'WOOD': ((0.72, 0.5, 0.3), 0.7, 30), 'STONE': ((0.42, 0.4, 0.38), 0.95, 26)}[stuff]
    if stuff == 'STONE' and first is not None:
        own = np.array(first.diffuse_color[:3])
        color = tuple(float(v) for v in np.clip(0.55 * own + 0.45 * own.mean() * 1.05, 0.02, 0.9))
    material, w, shader = weave.material(name, color)
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = rough
    if stuff in {'GLASS', 'ICE'}:
        shader.inputs["Transmission Weight"].default_value = 0.9
        shader.inputs["IOR"].default_value = 1.5 if stuff == 'GLASS' else 1.31
        materials.see_through(material)
    if grain:
        place = w.out('ShaderNodeTexCoord')
        place = next(n for n in w.tree.nodes if n.type == 'TEX_COORD').outputs["Object"]
        size = max(max(obj.dimensions), 1e-6)
        place = w.scaled(place, 1 / size)
        if stuff == 'WOOD':
            place = w.vector('MULTIPLY', place, tuple(0.12 if i == int(np.argmax(obj.dimensions)) else 1.0 for i in range(3)))
        rough_ = w.noise(place, grain, 8.0, 0.65)
        w.tree.links.new(w.mix(rough_, tuple(v * 0.62 for v in color), tuple(min(v * 1.3, 1) for v in color)), shader.inputs["Base Color"])
        bump = w.out('ShaderNodeBump', (("Strength", 0.55), ("Distance", size * 0.01), ("Height", rough_)))
        w.tree.links.new(bump, shader.inputs["Normal"])
    return material


def _along(shape, stuff, factor):
    """Splinters are long along the grain, which goes along the thing: the cells are made in a space that is pressed together that way."""
    press = np.ones(3)
    if factor > 1:
        press[int(np.argmax(shape.high - shape.low))] = 1 / factor
    return press


def pieces_of(obj, stuff, many, hit, chance):
    """The pieces of a thing where it is now, and how much of it they hold (1 is all)."""
    scene, said = bpy.context.scene, ""
    source, made = obj, []
    shape = _Shape(obj)
    if not len(shape.triangles) or float((shape.high - shape.low).max()) <= 0:
        raise ToolError("{:s} has no faces to break".format(one_line(obj.name)))
    if not shape.closed:
        # A sheet has nothing inside. It gets a little thickness first.
        size = np.sort(shape.high - shape.low)
        thick = float(max(0.012 * size[2], 1e-4))
        depsgraph, place = bpy.context.evaluated_depsgraph_get(), obj.matrix_world.copy()
        # A new thing of the same shape: a copy would still fall, move or hang on something.
        source = bpy.data.objects.new("source", bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), depsgraph=depsgraph))
        scene.collection.objects.link(source)
        source.matrix_world = place
        weld = source.modifiers.new("Weld", 'WELD')
        weld.merge_threshold = float(size[2]) * 1e-5
        solid = source.modifiers.new("Thick", 'SOLIDIFY')
        solid.thickness, solid.offset = thick / max(np.mean(place.to_scale()), 1e-9), 0
        bpy.context.view_layer.update()
        whole = _Shape(source)
        if whole.closed:
            shape = whole
            said = "{:s} was only a surface, so it was given a thickness of {:.3g} m".format(one_line(obj.name), thick)
    kind = _HOW[stuff]
    press = _along(shape, stuff, kind[2])
    pressed = shape
    if (press != 1).any():
        pressed = object.__new__(_Shape)
        pressed.__dict__.update(shape.__dict__)
        pressed.low, pressed.high, pressed.points = shape.low * press, shape.high * press, shape.points * press
        a, b, c = (pressed.points[shape.triangles[:, i]] for i in range(3))
        pressed.areas = np.linalg.norm(np.cross(b - a, c - a), axis=1) / 2
        pressed.volume = shape.volume * float(np.prod(press))
        pressed.tree = BVHTree.FromPolygons(pressed.points.tolist(), shape.triangles.tolist())
    size = pressed.high - pressed.low
    centres = _centres(pressed, stuff, many, None if hit is None else np.asarray(hit) * press, chance)
    pad = 0.04 * float(size.max()) + 1e-6
    wide = float((np.prod(np.maximum(size, 0.02 * size.max())) / max(len(centres), 1)) ** (1 / 3))
    inside = _inside_of(stuff, obj)
    holders = []
    for faces in cells(centres, pressed.low - pad, pressed.high + pad):
        if kind[1] > 0:
            points, numbers = _rough(faces, kind[1] * wide, wide * 0.9, 4 if len(centres) < 150 else 3)
        else:
            points, numbers = _as_mesh(faces)
        mesh = bpy.data.meshes.new("cell")
        mesh.from_pydata((points / press).tolist(), [], [[int(i) for i in face] for face in numbers])
        mesh.materials.append(inside)
        holder = bpy.data.objects.new("cell", mesh)
        scene.collection.objects.link(holder)
        cut = holder.modifiers.new("Take", 'BOOLEAN')
        cut.operation, cut.object, cut.solver, cut.material_mode = 'INTERSECT', source, 'MANIFOLD', 'TRANSFER'
        holders.append(holder)
    try:
        for solver in ('MANIFOLD', 'EXACT'):
            for holder in holders:
                holder.modifiers[0].solver = solver
                if solver == 'EXACT':
                    holder.modifiers[0].use_self = holder.modifiers[0].use_hole_tolerant = True
            depsgraph = bpy.context.evaluated_depsgraph_get()
            depsgraph.update()
            made, held = [], 0.0
            for holder in holders:
                mesh = bpy.data.meshes.new_from_object(holder.evaluated_get(depsgraph), depsgraph=depsgraph)
                parts = _parted(mesh, obj, stuff)
                held += sum(part.volume for part in parts)
                made += parts
            if abs(held - shape.volume) < 0.02 * shape.volume:
                break
            if solver == 'MANIFOLD':
                for part in made:
                    bpy.data.meshes.remove(part.mesh)
    finally:
        for holder in holders:
            mesh = holder.data
            bpy.data.objects.remove(holder)
            bpy.data.meshes.remove(mesh)
        if source is not obj:
            mesh = source.data
            bpy.data.objects.remove(source)
            bpy.data.meshes.remove(mesh)
    if not made:
        raise ToolError("{:s} could not be broken: its shape is not closed. Look at it with check_scene and close its holes".format(one_line(obj.name)))
    return made, held / max(shape.volume, 1e-18), said


def _parted(mesh, source, stuff):
    """A mesh cut out by one cell, as its parts that hang together, each counted from its own middle."""
    points, triangles, _faces = _numbers(mesh)
    if not len(triangles):
        bpy.data.meshes.remove(mesh)
        return []
    if any(face.use_smooth for face in mesh.polygons) or stuff in {'STONE', 'WOOD', 'CERAMIC', 'METAL'}:
        inner = next((i for i, m in enumerate(mesh.materials) if m is not None and m.name.startswith("Broken")), -1)
        smooth = np.empty(len(mesh.polygons), bool)
        mesh.polygons.foreach_get("use_smooth", smooth)
        which = np.empty(len(mesh.polygons), np.int32)
        mesh.polygons.foreach_get("material_index", which)
        mesh.polygons.foreach_set("use_smooth", smooth | (which == inner))
        mesh.set_sharp_from_angle(angle=math.radians(38))
    part = _apart(len(points), triangles)
    names = np.unique(part[triangles[:, 0]])
    found = []
    for name in names:
        volume, middle = _weigh(points, triangles[part[triangles[:, 0]] == name])
        if middle is None:
            continue
        own = mesh
        if len(names) > 1:
            own = mesh.copy()
            form = bmesh.new()
            form.from_mesh(own)
            form.verts.ensure_lookup_table()
            bmesh.ops.delete(form, geom=[v for v, p in zip(form.verts, part) if p != name], context='VERTS')
            form.to_mesh(own)
            form.free()
        own.transform(Matrix.Translation(-Vector(middle)))
        found.append(Piece(own, np.array(middle), volume, source))
    if len(names) > 1 or not found:
        bpy.data.meshes.remove(mesh)
    return found


# -----------------------------------------------------------------------------
# Letting them go

def _rate():
    render = bpy.context.scene.render
    return render.fps / render.fps_base


def _hulls(piece, share):
    """Only the outermost points of a piece, a little smaller, so that neighbours do not push each other away before they move."""
    form = bmesh.new()
    form.from_mesh(piece.mesh)
    found = bmesh.ops.convex_hull(form, input=form.verts[:], use_existing_faces=False)
    loose = {e for e in found["geom_interior"] + found["geom_unused"] if isinstance(e, bmesh.types.BMVert)}
    points = np.array([v.co[:] for v in form.verts if v not in loose]) if len(form.verts) > len(loose) else np.array([v.co[:] for v in form.verts])
    form.free()
    if len(points) > 64:
        ways = np.array([(math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a)) for a in np.linspace(0, math.pi, 7) for b in np.linspace(0, 2 * math.pi, 10, endpoint=False)])
        points = points[sorted({int(i) for i in (points @ ways.T).argmax(axis=0)})]
    mesh = bpy.data.meshes.new("hull")
    mesh.from_pydata((points * share).tolist(), [], [])
    return mesh


def let_go(pieces, still, frames, speeds, spins, stuff, held=()):
    """
    Let pieces fly and fall from the first of ``frames`` on, in a small world of their own, so that nothing else in the scene is
    changed. Returns where each of them is at every frame, and how it is turned.
    """
    main = bpy.context.scene
    ways = _collider_ways(still, frames)
    speeds = _off_walls(pieces, speeds, still)
    begins = 1  # It has frames of its own, _FINE of them for one of the film.
    ends = begins + (len(frames) - 1) * _FINE
    scene = bpy.data.scenes.new("aratasi breaking")
    made, meshes, held = [], [], set(held)
    try:
        scene.render.fps, scene.render.fps_base = main.render.fps * _FINE, main.render.fps_base
        scene.gravity, scene.use_gravity = main.gravity, True
        scene.frame_start, scene.frame_end = begins, ends
        view = scene.view_layers[0]
        with bpy.context.temp_override(scene=scene, view_layer=view):
            bpy.ops.rigidbody.world_add()
        world = scene.rigidbody_world
        world.collection = bpy.data.collections.new("aratasi breaking")
        world.point_cache.frame_start, world.point_cache.frame_end = begins, ends + 1
        fall = np.array(main.gravity)
        smallest = min(max(float(min(np.ptp(np.array([c[:] for c in _corners(p.mesh)]), axis=0))), 1e-5) for p in pieces)
        fastest = max(float(np.linalg.norm(speeds, axis=1).max()) if len(speeds) else 0, 3.0)
        world.substeps_per_frame = int(np.clip(math.ceil(fastest / _rate() / _FINE / max(0.6 * smallest, 0.002)), 4, 24))
        world.solver_iterations = 20
        _pieces_count, _rough_, _long, weight, bounce = _HOW[stuff]
        share = 0.9 if _rough_ > 0.1 else 0.96
        bodies = []
        for number, piece in enumerate(pieces):
            mesh = _hulls(piece, share)
            obj = bpy.data.objects.new("piece", mesh)
            meshes.append(mesh)
            made.append(obj)
            obj.location = piece.middle
            obj.rotation_mode = 'QUATERNION'
            scene.collection.objects.link(obj)
            world.collection.objects.link(obj)
            body = obj.rigid_body
            body.type = 'PASSIVE' if number in held else 'ACTIVE'
            body.collision_shape = 'CONVEX_HULL'
            body.mass = max(piece.volume * weight, 1e-6)
            body.friction, body.restitution = 0.65, bounce
            body.linear_damping, body.angular_damping = 0.03, 0.12
            body.use_margin, body.collision_margin = True, min(0.04 * smallest, 0.002)
            bodies.append(obj)
            if number in held:
                continue
            speed, spin = np.asarray(speeds[number], float), Vector(spins[number])
            for step in range(_LED + 3):  # Led for a moment, it leaves with the speed it had.
                t = step / _rate() / _FINE
                obj.location = piece.middle + speed * t + fall * t * t / 2
                obj.rotation_quaternion = Quaternion(spin.normalized(), spin.length * t) if spin.length > 1e-9 else Quaternion()
                obj.keyframe_insert("location", frame=begins + step)
                obj.keyframe_insert("rotation_quaternion", frame=begins + step)
            for curve in motion.fcurves(obj):
                for point in curve.keyframe_points:
                    point.interpolation = 'LINEAR'
                curve.extrapolation = 'LINEAR'
            body.kinematic = True
            body.keyframe_insert("kinematic", frame=begins)
            body.kinematic = False
            body.keyframe_insert("kinematic", frame=begins + _LED)
        for thing, (mesh, places, turns, scale) in ways.items():
            obj = bpy.data.objects.new("still", mesh)
            meshes.append(mesh)
            made.append(obj)
            obj.rotation_mode = 'QUATERNION'
            obj.location, obj.rotation_quaternion, obj.scale = places[0], turns[0], scale
            scene.collection.objects.link(obj)
            world.collection.objects.link(obj)
            view.update()
            body = obj.rigid_body
            body.type = 'PASSIVE'
            body.collision_shape = 'BOX' if physics._box_like(obj) else 'CONVEX_HULL' if len(places) > 1 and len(mesh.vertices) < 5000 and physics._round_like(obj) else 'MESH'
            if body.collision_shape == 'MESH':
                body.mesh_source = 'BASE'
            body.use_margin, body.collision_margin = True, 0.0005
            body.friction, body.restitution = 0.65, 0.2
            if len(places) > 1:
                own = begins + np.arange(len(places)) * _FINE
                breeze._write(obj, "location", own, np.array(places), 1e-5)
                breeze._write(obj, "rotation_quaternion", own, np.array(turns), 1e-5)
                body.kinematic = True
        table, turned = np.zeros((len(frames), len(pieces), 3)), np.zeros((len(frames), len(pieces), 4))
        with bpy.context.temp_override(scene=scene, view_layer=view):
            for frame in range(begins, ends + 1):
                scene.frame_set(frame)
                f, between = divmod(frame - begins, _FINE)
                if between:
                    continue
                depsgraph = bpy.context.evaluated_depsgraph_get()
                for i, obj in enumerate(bodies):
                    place = obj.evaluated_get(depsgraph).matrix_world
                    table[f, i], turned[f, i] = place.translation[:], place.to_quaternion()[:]
        return table, turned
    finally:
        collection = scene.rigidbody_world.collection if scene.rigidbody_world else None
        actions = [o.animation_data.action for o in made if o.animation_data and o.animation_data.action]
        for obj in made:
            bpy.data.objects.remove(obj)
        for mesh in meshes:
            bpy.data.meshes.remove(mesh)
        for action in actions:
            bpy.data.actions.remove(action)
        bpy.data.scenes.remove(scene)
        if collection is not None:
            bpy.data.collections.remove(collection)


def _off_walls(pieces, speeds, still):
    """While pieces are led nothing stops them, so none may be sent into a floor or a wall: it leaves it like a ball instead."""
    speeds = np.array(speeds, float)
    trees = [_Shape(obj) for obj in still if len(obj.data.polygons)]
    for i, piece in enumerate(pieces):
        size = float(np.linalg.norm(np.subtract(*_corners(piece.mesh)))) / 2
        for _ in range(3):
            fast = float(np.linalg.norm(speeds[i]))
            if fast < 0.05:
                break
            way, hit = Vector(speeds[i] / fast), None
            for shape in trees:
                spot, normal, _face, far = shape.tree.ray_cast(Vector(piece.middle), way, fast * (_LED + 1) / _rate() / _FINE + size)
                if spot is not None and (hit is None or far < hit[1]):
                    hit = np.array(normal if normal.dot(way) < 0 else -normal), far
            if hit is None:
                break
            speeds[i] -= 1.35 * (speeds[i] @ hit[0]) * hit[0]
    return speeds


def _corners(mesh):
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)
    return points.min(axis=0), points.max(axis=0)


def _collider_ways(still, frames):
    """The shape of everything that can be hit, and where it is at every frame."""
    found = {}
    depsgraph = bpy.context.evaluated_depsgraph_get()
    moving = [o for o in still if o.animation_data and o.animation_data.action or o.parent or o.constraints or o.rigid_body and o.rigid_body.type == 'ACTIVE']
    meshes = {o: bpy.data.meshes.new_from_object(o.evaluated_get(depsgraph), depsgraph=depsgraph) for o in still}
    places, turns = physics._watch(moving, frames) if moving else (None, None)
    for obj in still:
        scale = obj.matrix_world.to_scale()
        if obj in moving:
            i = moving.index(obj)
            steady = np.ptp(places[:, i], axis=0).max() < 1e-6 and np.ptp(np.abs(turns[:, i]), axis=0).max() < 1e-6
            quats = turns[:, i].copy()
            for f in range(1, len(quats)):
                if quats[f] @ quats[f - 1] < 0:
                    quats[f] *= -1
            found[obj] = meshes[obj], places[:1, i] if steady else places[:, i], quats[:1] if steady else quats, scale
        else:
            found[obj] = meshes[obj], np.array([obj.matrix_world.translation[:]]), np.array([obj.matrix_world.to_quaternion()[:]]), scale
    return found
