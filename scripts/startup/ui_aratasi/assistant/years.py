# SPDX-FileCopyrightText: 2027 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What time does to a figure that is there already: its age can be changed, and with it the skin folds, and single things of a face that
are no proportion (the folds from nose to mouth, bags under the eyes, a sagging jaw) can be made more or less.

Both only move points of the skin, by how far they differ, so that what was shaped or sculpted before stays.
"""

import json
import math
import zlib

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from . import details, folds, healing, human, likeness, pointing, skeleton, wardrobe
from .base import ToolError, find, one_line

BORN_AS = "aratasi_born_as"  # On a figure: the build, origin and face number it was made with.
FEATURES = ('NOSE_FOLDS', 'EYE_BAGS', 'JOWLS')
_MOST_MM = 6.0


def _smooth(p):
    p = np.clip(p, 0.0, 1.0)
    return p * p * (3 - 2 * p)


def born_as(figure, build, origin, face):
    figure[BORN_AS] = json.dumps({"build": build, "origin": origin, "face": face})


def _figure(name):
    figure = find(name)
    if figure.type != 'MESH' or skeleton.LANDMARKS not in figure or "aratasi_scale" not in figure:
        raise ToolError("{:s} is not a figure from add_person".format(one_line(figure.name)))
    if figure.data.shape_keys is not None:
        raise ToolError("{:s} has shape keys, which move its points in their own way".format(one_line(figure.name)))
    return figure


def _read(mesh):
    found = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", found)
    return found.reshape(-1, 3).astype(float)


def _normals(mesh):
    found = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertex_normals.foreach_get("vector", found)
    return found.reshape(-1, 3).astype(float)


def _write(figure, places):
    if figure.data.users > 1:
        figure.data = figure.data.copy()
    figure.data.vertices.foreach_set("co", places.astype(np.float32).ravel())
    figure.data.update()
    figure.data.update_tag()


# -----------------------------------------------------------------------------
# Another age

def _of_age(kind, build, age, origin, face):
    """The finer skin somebody of that age is made with, for a height of 1.75 m, and its landmarks."""
    from . import person
    points, usual, joints, usually = human.person(kind, build, age, origin, face)
    shape = likeness.apart(points, usual, joints["eye"] - usually["eye"])
    mesh = person._net("aratasi age", shape.there(human.finished(shape.back(points))))
    skin = _read(mesh)
    bpy.data.meshes.remove(mesh)
    skin[:, 2] -= skin[:, 2].min()
    return skin, human.marks(skin, joints)


def _strands(figure):
    return [obj for obj in figure.children if obj.type == 'CURVES' and "skin_point" in obj.data.attributes]


def _take_strands(figure, moved):
    """Hair goes where the skin it grows from went."""
    for obj in _strands(figure):
        known = np.empty(len(obj.data.attributes["skin_point"].data), np.int32)
        obj.data.attributes["skin_point"].data.foreach_get("value", known)
        points = obj.data.points
        places = np.empty(len(points) * 3, np.float32)
        points.foreach_get("position", places)
        places = places.reshape(-1, 3)
        if not len(known) or known.max() >= len(moved):
            continue
        many = len(places) // len(known)
        if many * len(known) != len(places):
            continue
        matrix = np.array(figure.matrix_world.inverted() @ obj.matrix_world)[:3, :3]
        places += np.repeat(moved[known] @ np.linalg.inv(matrix).T, many, axis=0).astype(np.float32)
        points.foreach_set("position", places.ravel())
        obj.data.update_tag()
    likeness._rest_again(figure, _strands(figure))


def _skin_lines(figure, before, age):
    """The folds that are drawn into the skin, as many as the new age has, unless their number was asked for."""
    material = next((slot.material for slot in figure.material_slots if slot.material is not None and details._SKIN in slot.material), None)
    if material is None:
        return ""
    known = json.loads(material[details._SKIN])
    if abs(known.get("wrinkles", 0.0) - round(folds.usual(before), 2)) > 0.011:
        return ". The lines drawn in the skin stay as you asked for them (add_skin wrinkles changes them)"
    known["wrinkles"] = round(folds.usual(age), 2)
    material[details._SKIN] = json.dumps(known)
    # Lines that were smoothed away at the other age are no part of this one.
    soft = figure.data.attributes.get(healing._SOFTEN)
    if soft is not None:
        soft.data.foreach_set("value", np.zeros(len(soft.data), np.float32))
    drawn = folds.NAME in figure.data.attributes
    shape, points = likeness.shape_of(figure), _read(figure.data) / float(figure["aratasi_scale"])
    folds.lay(figure, known["wrinkles"], points if shape is None else shape.back(points))
    if not drawn:
        details.add_skin({"name": figure.name})
    return ", and the lines drawn in the skin are those of the new age"


def set_age(args):
    """The tool ``set_age``."""
    figure = _figure(args["name"])
    age = int(args["age"])
    if not 18 <= age <= 100:
        raise ToolError("a figure is an adult: age is between 18 and 100")
    before = int(figure.get("aratasi_age", 30))
    if age == before:
        raise ToolError("{:s} is {:d} already".format(one_line(figure.name), age))
    kept = json.loads(figure[BORN_AS]) if BORN_AS in figure else None
    guessed = kept is None
    if guessed:
        kept = {"build": args.get("build", "AVERAGE"), "origin": args.get("origin", "MIXED"),
                "face": int(args["face"]) if "face" in args else zlib.crc32(figure.name.encode("utf-8")) % 99991 + 1}
    kind = figure.get("aratasi_kind", "MAN")
    old, old_marks = _of_age(kind, kept["build"], before, kept["origin"], kept["face"])
    new, new_marks = _of_age(kind, kept["build"], age, kept["origin"], kept["face"])
    scale = float(figure["aratasi_scale"])
    old *= scale
    new *= scale * old[:, 2].max() / (new[:, 2].max() * scale)  # As tall as before.
    change = new - old
    # The lids stay on their balls.
    for side in (1.0, -1.0):
        place, ball = likeness.eye(figure, side)
        far = np.linalg.norm(old - np.array(place), axis=1)
        change *= _smooth((far - ball * 1.15) / (ball * 0.9))[:, None]

    places = _read(figure.data)
    if len(places) == len(old) and figure.get(human.NET) == len(places):
        moved = change
    else:  # The surface was made anew: each point goes as the nearest of the figure's own did.
        tree = KDTree(len(old))
        for i, point in enumerate(old):
            tree.insert(point, i)
        tree.balance()
        moved = np.zeros_like(places)
        for i, point in enumerate(places):
            some = tree.find_n(point, 3)
            share = np.array([1 / (far + 1e-5) for _at, _number, far in some])
            moved[i] = share @ change[[number for _at, number, _far in some]] / share.sum()
    floor = places[:, 2].min()
    moved = moved.copy()
    moved[:, 2] += floor - (places + moved)[:, 2].min()  # Still on the floor.
    _write(figure, places + moved)
    _take_strands(figure, moved)

    shifts = {word: (np.array(new_marks[word]) - np.array(old_marks[word])) * scale for word in new_marks if word in old_marks and word != "eye"}

    def shifted(marks):
        return {word: [round(float(v), 4) for v in np.array(at) + shifts.get(word, 0.0)] for word, at in marks.items()}
    figure[skeleton.LANDMARKS] = shifted({word: list(at) for word, at in figure[skeleton.LANDMARKS].items()})
    for key in (likeness.TAG, likeness._BORN):
        if key in figure:
            told = json.loads(figure[key])
            told["marks"] = shifted(told["marks"])
            figure[key] = json.dumps(told)
    figure["aratasi_age"] = age
    lines = _skin_lines(figure, before, age)
    wardrobe.refit(figure)
    bpy.context.view_layer.update()
    text = "{:s} is now {:d} years old instead of {:d}, as tall as before; {:d} points moved, the furthest by {:.1f} mm{:s}. What was shaped or sculpted stays".format(
        one_line(figure.name), age, before, int((np.linalg.norm(moved, axis=1) > 1e-5).sum()), float(np.linalg.norm(moved, axis=1).max()) * 1000, lines)
    if guessed:
        text += ". This figure was made by an earlier version, so its build and origin were taken as {:s} and {:s}: give build and origin if they were others".format(
            kept["build"], kept["origin"])
    return text


# -----------------------------------------------------------------------------
# Single things of a face

def _on_skin(tree, point):
    """The first skin seen from the front at that place, or the nearest."""
    hit = tree.ray_cast(Vector((point[0], point[1] - 0.08, point[2])), Vector((0, 1, 0)), 0.2)[0]
    return np.array(hit if hit is not None else tree.find_nearest(Vector(point))[0])


def _moved_for(figure, part, by, places, normals, tree):
    """How far each point of the skin goes for one feature, ``by`` in local metres."""
    marks = {key: np.array(value) for key, value in figure[skeleton.LANDMARKS].items()}
    unit = float(figure.get("aratasi_scale", 1.0))
    moved = np.zeros_like(places)
    facing = normals[:, 1] < 0.35  # The front of the head, not its back.
    if part == 'NOSE_FOLDS':
        paths, _wide, _both = pointing._paths(figure, 'NOSE_FOLDS')
        wide = 0.0034 * unit
        top, middle, bottom = (np.array(p, float) for p in paths[0])
        bend = 2 * middle - (top + bottom) / 2  # A curve that runs through the middle one, with no corner.
        for side in (1.0, -1.0):
            share = np.linspace(0.0, 1.0, 60)[:, None]
            curve = (1 - share) ** 2 * top + 2 * share * (1 - share) * bend + share ** 2 * bottom
            line = np.array([_on_skin(tree, p * (side, 1, 1)) for p in curve])
            near = np.flatnonzero(facing & (np.linalg.norm(places - line.mean(axis=0), axis=1) < 0.06 * unit))
            # How far from the line, how far along it, and on which side.
            apart = np.linalg.norm(places[near][:, None, :] - line[None, :, :], axis=2)
            nearest = apart.argmin(axis=1)
            far, along = apart[np.arange(len(near)), nearest], share[:, 0][nearest]
            down = line[::-1]
            across = np.interp(places[near, 2], down[:, 2], down[:, 0])
            outside = _smooth((places[near, 0] - across) * side / (0.003 * unit) + 0.5)
            # Deepest below the nose, gone where it ends.
            full = _smooth(along / 0.18) * _smooth((1 - along) / 0.5) * _smooth((0.014 * unit - far) / (0.006 * unit))
            profile = -np.exp(-(far / wide) ** 2) + 0.28 * np.exp(-((far - 1.7 * wide) / wide) ** 2) * outside
            moved[near] += normals[near] * (profile * full * by)[:, None]
    elif part == 'EYE_BAGS':
        for side in (1.0, -1.0):
            eye = marks["eye"] * (side, 1, 1)
            middle = _on_skin(tree, eye + np.array((0.001 * side, -0.03, -0.0145)) * unit)
            off = places - middle
            near = np.flatnonzero(facing & (np.linalg.norm(off, axis=1) < 0.03 * unit))
            bulge = _smooth(1.25 - np.sqrt((off[near, 0] / (0.0135 * unit)) ** 2 + (off[near, 2] / (0.0062 * unit)) ** 2))
            groove = np.exp(-((off[near, 2] + 0.0075 * unit) / (0.0028 * unit)) ** 2) * np.exp(-(off[near, 0] / (0.012 * unit)) ** 2)
            # The lids themselves stay where they are.
            lids = _smooth((np.linalg.norm(places[near] - eye, axis=1) - 0.0145 * unit) / (0.005 * unit))
            moved[near] += normals[near] * ((bulge - 0.4 * groove) * lids * by)[:, None]
    elif part == 'JOWLS':
        chin = marks["chin"]
        for side in (1.0, -1.0):
            middle = np.array(tree.find_nearest(Vector((0.04 * unit * side, chin[1] + 0.028 * unit, chin[2] + 0.008 * unit)))[0])
            far = np.linalg.norm((places - middle) * (1.0, 0.8, 1.15), axis=1)
            share = _smooth(1 - far / (0.03 * unit))
            moved += share[:, None] * (np.array((0.0, 0.0, -1.0)) * by + normals * (0.55 * by))
    return moved


def features(name, items):
    """The parts of ``shape_face`` CHANGE that are no proportion. Returns words."""
    figure = _figure(name)
    scale = max(float(sum(abs(s) for s in figure.matrix_world.to_scale()) / 3), 1e-9)
    said = []
    for item in items:
        part, by = item["part"], min(max(float(item["by"]), -_MOST_MM), _MOST_MM)
        if not by:
            continue
        places, normals = _read(figure.data), _normals(figure.data)
        mesh = figure.data
        tree = BVHTree.FromPolygons([v.co[:] for v in mesh.vertices], [p.vertices[:] for p in mesh.polygons])
        words = ""
        if by < 0 and part in {'NOSE_FOLDS', 'EYE_BAGS'}:  # Less of it: the surface is made even there.
            # Wide enough for all of a fold and what bulges beside it.
            chosen, _width = pointing.named_place(figure, 'NOSE_FOLDS' if part == 'NOSE_FOLDS' else 'UNDER_EYES',
                                                  (0.02 if part == 'NOSE_FOLDS' else 0.014) * float(figure.get("aratasi_scale", 1.0)))
            strength = min(-by / 1.5, 1.0)
            inside, world, ways, _height = healing.faired(figure, chosen)
            was = healing.measured(figure, chosen)
            matrix = np.array(figure.matrix_world.inverted())
            moved = np.zeros_like(places)
            moved[inside] = (world + ways * strength) @ matrix[:3, :3].T + matrix[:3, 3] - places[inside]
            _write(figure, places + moved)
            healing.soften_relief(figure, chosen, strength)
            words = "made even by {:.0f} %, unevenness {:s} before and {:s} now".format(strength * 100, was, healing.measured(figure, chosen))
        else:
            moved = _moved_for(figure, part, by / 1000 / scale, places, normals, tree)
            _write(figure, places + moved)
        _take_strands(figure, moved)
        said.append("{:s} {:+g} mm: {:s}{:d} points moved, the furthest by {:.1f} mm".format(
            part, by, words + "; " if words else "", int((np.linalg.norm(moved, axis=1) > 1e-6).sum()), float(np.linalg.norm(moved, axis=1).max()) * scale * 1000))
    return ". ".join(said)
