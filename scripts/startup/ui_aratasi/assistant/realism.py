# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What gives a computer picture away, measured.

Four things tell the eye at once that something is not real: edges as sharp as a razor, a surface of one colour and one shine, round
things with corners, and pictures on a surface that are too coarse for how close one is. None of these is a matter of taste, so none is left to
the model's opinion: they are measured on the finished shape, with all its modifiers, and go back with the numbers to put them right.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from . import labels
from .base import one_line

_MOST_FACES = 600_000  # Of one thing. Whatever has more is fine enough, and would take seconds.
_MOST_THINGS = 60
_ACROSS = 1000.0  # As many pixels a thing fills when somebody looks at it, unless the camera is nearer.
_SHARP = math.radians(50)  # From here on an edge is meant to be one. Below it, faces go on from each other.
_ROUND = math.radians(4), math.radians(41)  # Between faces that stand for one round surface. A hexagon has 60, an octagon 45.
_VARIES_NOT = {'RGB', 'VALUE', 'BLACKBODY', 'WAVELENGTH'}


class _Form:
    """The faces of a thing as they are seen, in metres, and how each edge lies between two of them."""

    def __init__(self, obj):
        shown = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = shown.to_mesh()
        try:
            self.faces = len(mesh.polygons)
            self.good = 0 < self.faces <= _MOST_FACES
            if self.good:
                self._read(mesh, np.array(obj.matrix_world, dtype=np.float64))
        finally:
            shown.to_mesh_clear()

    def _read(self, mesh, matrix):
        points = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        self.size = points.max(axis=0) - points.min(axis=0)
        starts, totals = np.empty(self.faces, np.int32), np.empty(self.faces, np.int32)
        mesh.polygons.foreach_get("loop_start", starts)
        mesh.polygons.foreach_get("loop_total", totals)
        smooth, slots = np.empty(self.faces, bool), np.empty(self.faces, np.int32)
        mesh.polygons.foreach_get("use_smooth", smooth)
        mesh.polygons.foreach_get("material_index", slots)
        corners, edges = np.empty(len(mesh.loops), np.int32), np.empty(len(mesh.loops), np.int32)
        mesh.loops.foreach_get("vertex_index", corners)
        mesh.loops.foreach_get("edge_index", edges)
        face = np.repeat(np.arange(self.faces), totals)
        after = np.arange(len(corners)) + 1
        after[starts + totals - 1] = starts
        here, there = points[corners], points[corners[after]]
        middle = np.add.reduceat(here, starts, axis=0) / totals[:, None]
        across = np.add.reduceat(np.cross(here - middle[face], there - middle[face]), starts, axis=0) / 2
        self.area = np.linalg.norm(across, axis=1)
        normal = across / np.maximum(self.area, 1e-20)[:, None]
        self.slots = slots

        # Edges with exactly two faces, each once.
        order = np.argsort(edges, kind="stable")
        sorted_ = edges[order]
        first = np.flatnonzero(np.r_[True, sorted_[1:] != sorted_[:-1]])
        count = np.diff(np.r_[first, len(sorted_)])
        pair = first[count == 2]
        one, two = order[pair], order[pair + 1]
        a, b = face[one], face[two]
        real = (self.area[a] > 1e-14) & (self.area[b] > 1e-14)
        one, a, b = one[real], a[real], b[real]
        self.length = np.linalg.norm(there[one] - here[one], axis=1)
        self.turn = np.arccos(np.clip((normal[a] * normal[b]).sum(axis=1), -1, 1))
        self.outward = ((middle[b] - middle[a]) * normal[a]).sum(axis=1) < 0
        self.wide = np.minimum(self.area[a], self.area[b]) / np.maximum(self.length, 1e-12)  # How far the narrower face reaches from the edge.
        self.flat = ~(smooth[a] & smooth[b])


def _principled(material):
    tree = material.node_tree if material is not None else None
    if tree is None:
        return None, None
    return tree, next((node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED'), None)


def _varies(socket):
    """Whether what goes in is more than one value."""
    return socket is not None and any(link.from_node.type not in _VARIES_NOT and not link.is_muted for link in socket.links)


def _rounds_by_itself(material):
    """Whether the surface pretends to have round edges."""
    tree = material.node_tree if material is not None else None
    return tree is not None and any(node.type == 'BEVEL' for node in tree.nodes)


def evenness(material):
    """What of a surface is the same everywhere, as a set of COLOR, SHINE and RELIEF; None where that is right, as with glass or a lamp."""
    tree, node = _principled(material)
    if tree is None:
        return {'COLOR', 'SHINE', 'RELIEF'}
    if node is None:
        return None  # Something of its own making.

    def value(name):
        socket = node.inputs.get(name)
        return socket.default_value if socket is not None and not socket.links else 0.0
    if value("Transmission Weight") > 0.5 or value("Alpha") and value("Alpha") < 0.9 or value("Emission Strength") > 0.3 and max(node.inputs["Emission Color"].default_value[:3]) > 0.01:
        return None
    even = {word for word, name in (('COLOR', "Base Color"), ('SHINE', "Roughness"), ('RELIEF', "Normal")) if not _varies(node.inputs.get(name))}
    output = next((n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL' and n.is_active_output), None)
    if 'RELIEF' in even and output is not None and _varies(output.inputs.get("Displacement")):
        even.discard('RELIEF')
    return even


def _edges(name, form):
    """Edges like a razor."""
    size, thin = float(form.size.max()), float(form.size.min())
    if not 0.01 <= size <= 6.0 or thin < 0.0015:  # Paper, cloth and glass panes have no room for one, and nobody sees it on a house.
        return None
    sharp = form.outward & (form.turn > _SHARP) & (form.turn < math.radians(170)) & (form.wide > 0.002 * size)
    length = float(form.length[sharp].sum())
    if length < 0.8 * size:
        return None
    width = min(max(0.012 * float(np.sort(form.size)[1]), 0.0005), 0.004, 0.2 * thin)
    return ("The edges of {:s} are as sharp as a razor: {:.3g} m of them turn by {:.0f} degrees at once. No real edge is like that, and without the thin line of light on "
            "it a thing looks like a computer drawing. Round them: add_modifier BEVEL with width {:.2g} and 3 segments, limited by angle, or what the real thing has.".format(
                one_line(name), length, math.degrees(float(np.median(form.turn[sharp]))), width)), length / size


def _corners(name, form, frame=0.0):
    """Round things on which the single faces are seen, in a picture that shows ``frame`` metres."""
    size = float(form.size.max())
    if not 0.005 <= size <= 25.0:
        return None
    bent = (form.turn > _ROUND[0]) & (form.turn < _ROUND[1])
    total = float(form.length[bent].sum())
    if total < 0.5 * size:
        return None
    off = form.wide / 2 * np.tan(form.turn / 4)  # How far the flat face lies from the round surface it stands for.
    # Shaded flat, a face shows as soon as it is a few pixels wide; else only where the outline has a corner.
    frame = max(size, frame)
    seen = bent & ((off > 0.8 * frame / _ACROSS) | form.flat & (form.wide > 6 * frame / _ACROSS))
    share = float(form.length[seen].sum()) / total
    if share < 0.3 or float(form.length[seen].sum()) < 0.5 * size:
        return None
    turn = math.degrees(float(np.median(form.turn[seen])))
    flat = float(form.length[seen & form.flat].sum()) > 0.5 * float(form.length[seen].sum())
    return ("Round parts of {:s} show corners: their faces turn by {:.0f} degrees from one to the next{:s}. {:s}, until they turn by less than 5 degrees.".format(
        one_line(name), turn, ", and each is shaded flat" if flat else "",
        ("Shade it smooth and make it finer" if flat else "Make it finer") + ": a SUBSURF modifier with creases or a bevel at the edges that stay, or the same shape with "
        "{:d} or more segments".format(int(math.ceil(360 / 5 / 8)) * 8))), share


def _coarse(name, obj, form, near):
    """Pictures on a surface whose single dots are seen."""
    found = None
    for index, slot in enumerate(obj.material_slots):
        tree, node = _principled(slot.material)
        if node is None or not node.inputs["Base Color"].links:
            continue
        images = [n for n in tree.nodes if n.type == 'TEX_IMAGE' and n.image is not None and n.image.size[0] > 1 and not n.mute]
        if not images or labels.told(obj):
            continue
        wide = _width_of_picture(obj, slot.material, images[0])
        if not wide:
            continue
        dots = max(n.image.size[0] for n in images) / wide  # In a metre.
        if dots < 0.45 * near:
            found = ("The picture on {:s} is too coarse for how large it is seen: {:.0f} dots in a metre, where the finished picture has {:.0f}. It will look blurred. Use a "
                     "finer picture, or let it be {:.2g} m wide instead of {:.2g} m.".format(one_line(name), dots, near, wide * dots / near, wide)), near / dots
    return found


def _width_of_picture(obj, material, node):
    """How many metres one width of the picture covers, or None if that cannot be told."""
    try:
        if float(material.get("aratasi_laid", 0)) > 0:
            return float(material["aratasi_laid"])
    except (TypeError, ValueError):
        pass
    if obj.type != 'MESH' or obj.data.uv_layers.active is None or len(obj.data.polygons) > 200_000 or (node.inputs["Vector"].links and node.inputs["Vector"].links[0].from_node.type != 'UVMAP'):
        return None
    mesh = obj.data
    uv = np.empty(len(mesh.loops) * 2, np.float32)
    mesh.uv_layers.active.uv.foreach_get("vector", uv)
    uv = uv.reshape(-1, 2)
    corners = np.empty(len(mesh.loops), np.int32)
    mesh.loops.foreach_get("vertex_index", corners)
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3) @ np.array(obj.matrix_world, dtype=np.float64)[:3, :3].T
    starts, totals = np.empty(len(mesh.polygons), np.int32), np.empty(len(mesh.polygons), np.int32)
    mesh.polygons.foreach_get("loop_start", starts)
    mesh.polygons.foreach_get("loop_total", totals)
    after = np.arange(len(corners)) + 1
    after[starts + totals - 1] = starts
    flat = np.abs(np.add.reduceat(uv[:, 0] * uv[after, 1] - uv[after, 0] * uv[:, 1], starts)) / 2
    area = np.linalg.norm(np.add.reduceat(np.cross(points[corners], points[corners[after]]), starts, axis=0), axis=1) / 2
    laid = flat > 1e-12
    return float(math.sqrt(area[laid].sum() / flat[laid].sum())) if laid.any() else None


def dots_in_a_metre(obj, size):
    """How finely the finished picture shows a thing: as the camera sees it, or else as if it filled the picture."""
    scene = bpy.context.scene
    usual = _ACROSS / max(size, 1e-6)
    camera = scene.camera
    if camera is None or camera.data.type != 'PERSP':
        return usual
    away = min((camera.matrix_world.translation - obj.matrix_world @ Vector(corner)).length for corner in obj.bound_box)
    away = max(away, camera.data.clip_start, 0.02)
    return scene.render.resolution_x * camera.data.lens / (camera.data.sensor_width * away)


def _frames(objects):
    """
    How many metres the closest picture shows that somebody takes of each thing: ``{name: metres}``. Of the foot of a chair nobody takes one by itself, but one of
    a quarter of the chair; and what stands before a camera is seen as that sees it.
    """
    corners = np.array([obj.matrix_world @ Vector(corner) for obj in objects for corner in obj.bound_box]) if objects else np.zeros((1, 3))
    whole = min(float((corners.max(axis=0) - corners.min(axis=0)).max()), 4.0)
    frames = {}
    for obj in objects:
        size = max(max(obj.dimensions), 1e-6)
        frames[obj.name] = max(size, min(whole / 4, _ACROSS / dots_in_a_metre(obj, whole / 4)))
    return frames


def faults(names, *, surfaces=True):
    """What gives the things called ``names`` away: ``{("real", what, name): sentence}``, the plainest first."""
    objects = [bpy.context.scene.objects[name] for name in names[:_MOST_THINGS] if name in bpy.context.scene.objects]
    found, even = [], {}
    seen = set()
    frames = _frames([obj for obj in objects if obj.type == 'MESH'])
    for obj in objects:
        if obj.type != 'MESH':
            continue
        same = (obj.data.name, tuple(round(v, 5) for v in obj.dimensions), tuple(m.type for m in obj.modifiers))
        if same in seen:  # Four legs of one shape are told of once.
            continue
        seen.add(same)
        form = _Form(obj)
        if not form.good:
            continue
        frame = frames[obj.name]
        tiny = float(form.size.max()) < frame / 8  # A screw, a glide under a foot.
        figure = "aratasi_kind" in obj or obj.parent is not None and "aratasi_kind" in obj.parent  # The body, and the eyes in it.
        if not figure and not tiny:
            if not all(_rounds_by_itself(slot.material) for slot in obj.material_slots) or not obj.material_slots:
                sharp = _edges(obj.name, form)
                if sharp:
                    found.append((2.0 + min(sharp[1] / 10, 1.0), ("real", "edges", obj.name), sharp[0]))
            corners = _corners(obj.name, form, frame)
            if corners:
                found.append((2.5 + corners[1], ("real", "corners", obj.name), corners[0]))
        if not surfaces:
            continue
        coarse = _coarse(obj.name, obj, form, dots_in_a_metre(obj, float(form.size.max())))
        if coarse:
            found.append((1.5 + min(coarse[1] / 10, 1.0), ("real", "coarse", obj.name), coarse[0]))
        for index, slot in enumerate(obj.material_slots if not figure else ()):
            if slot.material is None:
                continue  # That is told of by itself.
            same = evenness(slot.material)
            if same and ('SHINE' in same and ('COLOR' in same or 'RELIEF' in same)):
                share = float(form.area[np.minimum(form.slots, len(obj.material_slots) - 1) == index].sum())
                row = even.setdefault(slot.material.name, [0.0, same, [], True])
                row[0] += share
                row[3] = row[3] and tiny
                row[2].append(obj.name)
    whole = sum(row[0] for row in even.values()) or 1.0
    for name, (area, same, things, tiny) in even.items():
        if tiny or area < 0.02 * whole and area < 0.01:
            continue  # Screws and the like.
        words = [word for key, word in (('COLOR', "one colour"), ('SHINE', "one shine"), ('RELIEF', "no relief")) if key in same]
        found.append((3.0 + area / whole, ("real", "even", name), (
            "The surface {:s} on {:s} is the same everywhere: {:s}. That is what plastic toys in a computer look like. Give it what the real one has: a photographed surface "
            "from the library, or edit_nodes with roughness that varies by 0.1 to 0.2 in patches, slightly uneven colour, and a fine bump at its real scale.".format(
                one_line(name), ", ".join(one_line(thing) for thing in things[:3]) + (" and {:d} more".format(len(things) - 3) if len(things) > 3 else ""), ", ".join(words)))))
    found.sort(key=lambda row: -row[0])
    return {key: text for _weight, key, text in found[:8]}
