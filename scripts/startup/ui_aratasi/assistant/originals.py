# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
A 3D model the person attached, to work after.

A picture shows a thing from one side. A model tells where its surface is everywhere, so the work can be measured against it all around:
where it is too thick or too thin, what is missing, what is too much. And a surface can be drawn onto it.

The file is read by a second aratasi without a window, which hands over nothing but points, triangles and colours. So nothing of it gets into
the open scene, and a file that is broken or made to do harm does not reach the person's work.
"""

import json
import math
import os
import subprocess
import sys

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

from .. import lighting, project, stages
from . import programs
from .base import ToolError, find, find_mesh, meant, one_line, vector

KINDS = {'MODEL', 'SCENE'}
_SOLID = {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}
_MOST = 400_000  # Triangles that are kept of a scan. More would not tell more, but take minutes.
_LARGEST = 900_000_000  # Bytes.
_PATIENCE = 150  # Seconds.
_NEAR = 0.005  # What counts as the same place, as a share of the size: 9 mm for a grown person.
_FAR = 0.035  # Further away than this, a part has no counterpart.
_known = {}  # What was read, by file and time.
brought = set()  # Files whose things are in the scene themselves.
_stood = {}  # How a model was turned and scaled to lie on the work, so that it lies there the next time too.


class Original:
    """Triangles with colours, in metres."""

    def __init__(self, title, points, triangles, owner, colours, names, faces):
        self.title, self.points, self.triangles, self.owner, self.colours, self.names, self.faces = title, points, triangles, owner, colours, names, faces
        self.low, self.high = points.min(axis=0), points.max(axis=0)
        self.size = self.high - self.low
        self._skin, self._strewn = None, {}

    @property
    def skin(self):
        if self._skin is None:
            self._skin = _Skin(self.points, self.triangles)
        return self._skin


# -----------------------------------------------------------------------------
# Reading

def _tint(material, cache):
    """What a material looks like: ``(colour, small picture or None)``."""
    if material is None:
        return (0.6, 0.6, 0.6), None
    if material.name in cache:
        return cache[material.name]
    colour, picture = tuple(material.diffuse_color[:3]), None
    main = next((n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if material.node_tree else None
    if main is not None:
        entry, seen = main.inputs["Base Color"], 0
        colour = tuple(entry.default_value[:3])
        while entry.is_linked and seen < 6:
            node, seen = entry.links[0].from_node, seen + 1
            if node.type == 'TEX_IMAGE':
                picture = _small(node.image) if node.image else None
                break
            entry = next((s for s in node.inputs if s.type == 'RGBA' and s.is_linked), None) or next((s for s in node.inputs if s.type == 'RGBA'), None)
            if entry is None:
                break
            colour = tuple(entry.default_value[:3])
    cache[material.name] = colour, picture
    return colour, picture


def _small(image):
    """A picture as numbers, small enough to take single colours from."""
    if not image.size[0] or not image.size[1]:
        return None
    if max(image.size) > 512:
        image.scale(*(max(int(side * 512 / max(image.size)), 1) for side in image.size))
    rows = np.empty(image.size[0] * image.size[1] * image.channels, dtype=np.float32)
    image.pixels.foreach_get(rows)
    rows = rows.reshape(image.size[1], image.size[0], image.channels)
    rows = rows[..., :3] if image.channels >= 3 else np.repeat(rows[..., :1], 3, axis=2)
    if image.colorspace_settings.name == 'sRGB':
        rows = np.where(rows <= 0.04045, rows / 12.92, ((rows + 0.055) / 1.055) ** 2.4)
    return rows


def _gather(wanted=None, colours=True):
    """All triangles that are to be seen, or those of some objects: points, triangles, whose they are, colours, names."""
    graph = bpy.context.evaluated_depsgraph_get()
    found, names, cache, many = [], [], {}, 0
    for piece in graph.object_instances:
        obj = piece.object
        source = (piece.parent or obj).original if piece.is_instance else obj.original
        if obj.type not in _SOLID or wanted is not None and source not in wanted or not piece.show_self:
            continue
        try:
            mesh = obj.to_mesh()
        except RuntimeError:
            continue
        if mesh is None or not len(mesh.polygons):
            obj.to_mesh_clear()
            continue
        mesh.calc_loop_triangles()
        count = len(mesh.loop_triangles)
        points, corners = np.empty(len(mesh.vertices) * 3), np.empty(count * 3, dtype=np.int32)
        mesh.vertices.foreach_get("co", points)
        mesh.loop_triangles.foreach_get("vertices", corners)
        matrix = np.array(piece.matrix_world)
        points = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        corners = corners.reshape(-1, 3)
        if np.linalg.det(matrix[:3, :3]) < 0:
            corners = corners[:, ::-1]
        if source.name not in names:
            names.append(source.name)
        tint = np.zeros((count, 3), dtype=np.float32)
        if colours:
            slots = np.empty(count, dtype=np.int32)
            mesh.loop_triangles.foreach_get("material_index", slots)
            layer = mesh.uv_layers.active
            middles = None
            if layer is not None:
                loops, flat = np.empty(count * 3, dtype=np.int32), np.empty(len(mesh.loops) * 2, dtype=np.float32)
                mesh.loop_triangles.foreach_get("loops", loops)
                layer.uv.foreach_get("vector", flat)
                middles = flat.reshape(-1, 2)[loops.reshape(-1, 3)].mean(axis=1)
            for slot in np.unique(slots):
                material = obj.material_slots[slot].material if slot < len(obj.material_slots) else None
                colour, picture = _tint(material, cache)
                those = slots == slot
                tint[those] = colour
                if picture is not None and middles is not None:
                    high, wide = picture.shape[:2]
                    at = np.floor((middles[those] % 1.0) * (wide, high)).astype(int)
                    tint[those] = picture[np.clip(at[:, 1], 0, high - 1), np.clip(at[:, 0], 0, wide - 1)]
        found.append((points, corners + many, np.full(count, names.index(source.name), dtype=np.int32), tint))
        many += len(points)
        obj.to_mesh_clear()
    if not found:
        return None
    return (*(np.concatenate(part) for part in zip(*found)), names)


def hand_over(path, out):
    """In the second aratasi: read a file and write down its surface."""
    try:
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj)
        project.bring(path)
        bpy.context.view_layer.update()
        graph = bpy.context.evaluated_depsgraph_get()
        faces = sum(len(piece.object.data.polygons) for piece in graph.object_instances if piece.object.type == 'MESH')
        if faces > _MOST:
            for obj in bpy.context.scene.objects:
                if obj.type == 'MESH' and len(obj.data.polygons) > 2000:
                    obj.modifiers.new("Fewer", 'DECIMATE').ratio = _MOST / faces / 1.5
            bpy.context.view_layer.update()
        whole = _gather()
        if whole is None:
            raise RuntimeError("there is no surface in it, only {:s}".format(", ".join(sorted({o.type.lower() for o in bpy.context.scene.objects})) or "nothing"))
        points, triangles, owner, tint, names = whole
        np.savez(out, points=points, triangles=triangles, owner=owner, tint=tint, words=np.frombuffer(json.dumps({"names": names, "faces": faces}).encode(), dtype=np.uint8))
    except Exception as ex:
        with open(out + ".txt", "w", encoding="utf-8") as handle:
            handle.write(one_line(ex)[:300])


def read(path):
    """The surface of a file."""
    title = one_line(os.path.basename(path))
    if not os.path.isfile(path):
        raise ToolError("{:s} is no longer there".format(title))
    key = os.path.normcase(os.path.abspath(path)), os.path.getmtime(path), os.path.getsize(path)
    if key in _known:
        return _known[key]
    if key[2] > _LARGEST:
        raise ToolError("{:s} is too large to be read".format(title))
    folder = os.path.join(bpy.app.tempdir, "originals")
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, "original.npz")
    for old in (out, out + ".txt"):
        if os.path.exists(old):
            os.remove(old)
    # It has its own empty settings, so that it cannot touch those of the person.
    own = {**os.environ, "BLENDER_USER_RESOURCES": os.path.join(folder, "settings"), "TEMP": folder, "TMP": folder, "TMPDIR": folder}
    try:
        subprocess.run([bpy.app.binary_path, "--background", "--factory-startup", "--disable-autoexec", "--python-expr",
                        "import sys; from ui_aratasi.assistant import originals; originals.hand_over(*sys.argv[-2:])", "--", os.path.abspath(path), out],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=_PATIENCE, creationflags=programs.NO_WINDOW, env=own, check=False)
    except subprocess.TimeoutExpired:
        raise ToolError("{:s} took too long to read; a smaller file of the same thing would do".format(title)) from None
    except OSError as ex:
        raise ToolError("{:s} could not be read: {:s}".format(title, one_line(ex)[:160])) from None
    if not os.path.isfile(out):
        said = ""
        if os.path.isfile(out + ".txt"):
            with open(out + ".txt", encoding="utf-8") as handle:
                said = handle.read().replace(os.path.dirname(path), "")
        raise ToolError("{:s} could not be read{:s}".format(title, ": " + said if said else ", it may be damaged"))
    with np.load(out, allow_pickle=False) as rows:
        words = json.loads(bytes(rows["words"]).decode())
        found = Original(title, rows["points"].astype(float), rows["triangles"], rows["owner"], rows["tint"], [one_line(n) for n in words["names"]], words["faces"])
    os.remove(out)
    if not np.isfinite(found.points).all() or found.size.max() <= 0:
        raise ToolError("{:s} holds places that are no numbers".format(title))
    while len(_known) >= 3:
        _known.pop(next(iter(_known)))
    _known[key] = found
    return found


def _family(names):
    """Objects with everything that hangs on them."""
    those = []
    for obj in names:
        those += [o for o in (obj, *obj.children_recursive) if o not in those]
    return those


def was_used(title):
    """Whether something was measured against the file, or it was brought into the scene."""
    return any(key[0] == title for key in _stood) or title in brought


def _of_scene(objects, title):
    """The surface of things in the open scene."""
    from . import wardrobe
    bpy.context.view_layer.update()
    # The plain clothes a figure comes in are not part of its form, unless they are what is asked about.
    whole = _gather({o for o in _family(objects) if wardrobe.TAG not in o or o in objects}, colours=False)
    if whole is None:
        raise ToolError("{:s} has no surface to compare".format(title))
    points, triangles, owner, tint, names = whole
    return Original(title, points, triangles, owner, tint, names, len(triangles))


def _meant(which):
    """The model to work after: an attached file, or something else in the scene."""
    from . import attach
    models = [p for p in attach.all_of() if project.kind_of(p) in KINDS]
    if which in (None, ""):
        if not models:
            raise ToolError("the person has not attached a 3D model. compare_picture is for a picture; reference can also name another thing in the scene")
        return read(models[-1])
    try:
        path = attach.path_of(which)
    except ToolError:
        obj = bpy.context.scene.objects.get(meant(str(which)))
        if obj is None:
            raise
        found = _of_scene([obj], obj.name)
        found.colours = found.colours + 0.6
        return found
    if project.kind_of(path) not in KINDS:
        raise ToolError("{:s} is a {:s}, not a 3D model{:s}".format(
            one_line(os.path.basename(path)), project.words_for(project.kind_of(path)), "; compare_picture measures against it" if project.kind_of(path) == 'PICTURE' else ""))
    return read(path)


# -----------------------------------------------------------------------------
# Places on a surface

def _corners(shape, points=None):
    points = shape.points if points is None else points
    return points[shape.triangles[:, 0]], points[shape.triangles[:, 1]], points[shape.triangles[:, 2]]


def _strewn(shape, count):
    """Places spread evenly over a surface: ``(places, normals, triangles they are on)``. Always the same ones."""
    if count not in shape._strewn:
        shape._strewn[count] = _strew(shape, count)
    return shape._strewn[count]


def _strew(shape, count):
    a, b, c = _corners(shape)
    normal = np.cross(b - a, c - a)
    area = np.linalg.norm(normal, axis=1)
    if area.sum() <= 0:
        raise ToolError("{:s} has no surface".format(shape.title))
    rng = np.random.default_rng(3)
    share = np.cumsum(area) / area.sum()
    which = np.minimum(np.searchsorted(share, (np.arange(count) + rng.random(count)) / count), len(area) - 1)
    u, v = np.sqrt(rng.random((count, 1))), rng.random((count, 1))
    return a[which] * (1 - u) + b[which] * u * (1 - v) + c[which] * u * v, normal[which] / np.maximum(area[which], 1e-30)[:, None], which


def _in_sight(shape, count):
    """As ``_strewn``, without the places nobody can see from outside, such as the hollow behind an eyeball."""
    if (count, "seen") not in shape._strewn:
        places, normals, on = _strewn(shape, count)
        tree, start = shape.skin.tree, places - shape.skin.middle
        z = 1 - (2 * np.arange(24) + 1) / 24
        turn = np.arange(24) * 2.399963
        ways = np.stack((np.sqrt(1 - z * z) * np.cos(turn), np.sqrt(1 - z * z) * np.sin(turn), z), axis=1)
        ahead, step = normals @ ways.T, 2e-3 * float(shape.size.max())

        def free(i, side):
            begin, seen = (start[i] + side * step * normals[i]).tolist(), 0
            for k in np.flatnonzero(side * ahead[i] > 0.1).tolist():
                seen += tree.ray_cast(begin, ways[k].tolist())[0] is None
                if seen == 2:
                    return True
            return False
        some = range(0, count, max(count // 150, 1))
        side = 1.0 if sum(free(i, 1.0) for i in some) >= sum(free(i, -1.0) for i in some) else -1.0  # Some files are turned inside out.
        seen = np.array([free(i, side) for i in range(count)])
        if seen.mean() < 0.2:
            seen[:] = True
        shape._strewn[count, "seen"] = places[seen], normals[seen], on[seen]
    return shape._strewn[count, "seen"]


class _Skin:
    """A surface that can be asked for the place nearest to another."""

    def __init__(self, points, triangles):
        self.middle = points.mean(axis=0)  # Far from the middle of the scene small lengths would be lost.
        self.tree = BVHTree.FromPolygons((points - self.middle).tolist(), triangles.tolist())

    def nearest(self, places):
        """``(nearest places, normals there, how far)`` for rows of places."""
        near, facing, far = np.zeros((len(places), 3)), np.zeros((len(places), 3)), np.full(len(places), np.inf)
        ask = self.tree.find_nearest
        for i, place in enumerate((places - self.middle).tolist()):
            at, normal, _face, distance = ask(place)
            if at is not None:
                near[i], facing[i], far[i] = at, normal, distance
        return near + self.middle, facing, far


# -----------------------------------------------------------------------------
# Laying one on the other

def _turn(axis, degrees):
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    return np.array({'X': ((1, 0, 0), (0, c, -s), (0, s, c)), 'Y': ((c, 0, s), (0, 1, 0), (-s, 0, c)), 'Z': ((c, -s, 0), (s, c, 0), (0, 0, 1))}[axis])


# The ways a thing can stand besides as it is: turned about the upright axis, and tipped, because some files have another axis upright.
_QUARTERS = [_turn('Z', yaw) for yaw in (0, 90, 180, 270)]
_BETWEEN = [_turn('Z', yaw) for yaw in range(0, 360, 15) if yaw % 90]
_TIPPED = [np.round(quarter @ tip) for tip in (_turn('X', 90), _turn('X', -90), _turn('X', 180), _turn('Y', 90), _turn('Y', -90)) for quarter in _QUARTERS]


def _onto(places, turn, scale, shift):
    return scale * places @ turn.T + shift


class _Laid:
    """A surface that was turned, scaled and moved, without making it anew."""

    def __init__(self, skin, laid):
        self.skin, (self.turn, self.scale, self.shift) = skin, laid

    def nearest(self, places):
        near, facing, far = self.skin.nearest((places - self.shift) @ self.turn / self.scale)
        return _onto(near, self.turn, self.scale, self.shift), facing @ self.turn.T, far * self.scale


def _pairs(original, work, laid, count):
    """Places of the one with the nearest on the other, asked from both sides, so that neither shrinks into the other."""
    now, own = _onto(_strewn(original, count)[0], *laid), _strewn(work, count)[0]
    there, _facing, far = work.skin.nearest(now)
    back, _facing, other = _Laid(original.skin, laid).nearest(own)
    return np.concatenate((now, back)), np.concatenate((there, own)), np.concatenate((far, other))


def _settle(original, work, laid, span, *, free, rounds, first, last, count):
    """
    Move, scale and, if ``free``, turn the original until it lies on the work. What is farther off than a reach, which goes from ``first`` to
    ``last`` as shares of the size, hardly pulls: it may have no counterpart.
    """
    for i in range(rounds):
        p, q, away = _pairs(original, work, laid, count)
        reach = span * first * (last / first) ** (i / max(rounds - 1, 1))
        weight = (1 / (1 + (away / reach) ** 2) ** 2)[:, None]
        a, b = (p * weight).sum(axis=0) / weight.sum(), (q * weight).sum(axis=0) / weight.sum()
        x, y = p - a, q - b
        turn = np.eye(3)
        if free:
            turn = _turn('Z', math.degrees(math.atan2((weight[:, 0] * (x[:, 0] * y[:, 1] - x[:, 1] * y[:, 0])).sum(), (weight[:, 0] * (x[:, 0] * y[:, 0] + x[:, 1] * y[:, 1])).sum())))
        grown = math.sqrt((weight * y * y).sum() / max((weight * x * x).sum(), 1e-30))
        laid = turn @ laid[0], grown * laid[1], grown * turn @ laid[2] + b - grown * turn @ a
    return laid


def _off(original, work, laid, span, count):
    """How badly it lies there. A part that is missing counts, but not without end."""
    return float(np.minimum(_pairs(original, work, laid, count)[2], 0.12 * span).mean()) + 1e-4 * span


def _place(original, work, names, turned=None):
    """How ``original`` has to be turned, scaled and moved to lie on ``work``."""
    key, span, few = (original.title, tuple(names)), float(work.size.max()), 250
    places = _strewn(original, 2000)[0]

    def start(way):
        now = places @ way.T
        low, high = now.min(axis=0), now.max(axis=0)
        scale = float(np.median(np.maximum(work.size, 1e-9) / np.maximum(high - low, 1e-9)))
        return way, scale, (work.low + work.high) / 2 - scale * (low + high) / 2

    def best_of(ways, many):
        return [row[1] for row in sorted(((_off(original, work, start(way), span, 120), start(way)) for way in ways), key=lambda row: row[0])[:many]]
    # A rough shape hardly tells how it is turned. Another way than the one it has must fit much better to be believed.
    if turned is not None:
        tries = [(1.0, False, start(_turn('Z', turned)))]
    else:
        tries = [(1.0 if i == 0 else 1.5, False, start(way)) for i, way in enumerate(_QUARTERS)]
        tries += [(1.8, False, laid) for laid in best_of(_TIPPED, 3)] + [(2.0, True, laid) for laid in best_of(_BETWEEN, 3)]
        if key in _stood:
            tries.append((0.95, False, _stood[key]))
    settled = []
    for much, free, laid in tries:
        laid = _settle(original, work, laid, span, free=free, rounds=14, first=0.12, last=0.04, count=few)
        settled.append((_off(original, work, laid, span, few) * much, free, laid))
    off, free, laid = min(settled, key=lambda row: row[0])
    if not free:
        other = _settle(original, work, laid, span, free=True, rounds=14, first=0.08, last=0.02, count=few)
        if _off(original, work, other, span, few) * 1.35 < _off(original, work, laid, span, few):
            free, laid = True, other
    laid = turn, scale, shift = _settle(original, work, laid, span, free=free, rounds=12, first=0.03, last=0.004, count=1500)
    if abs(scale - 1) < 0.01:
        shift, scale = shift + (scale - 1) * (turn @ ((original.low + original.high) / 2)), 1.0
    while len(_stood) >= 30:
        _stood.pop(next(iter(_stood)))
    _stood[key] = turn, scale, shift
    return turn, scale, shift


def _bent(points, pivot, axis, angles):
    """Each point turned about an axis through ``pivot``, by an angle of its own."""
    v, c, s = points - pivot, np.cos(angles)[:, None], np.sin(angles)[:, None]
    return pivot + v * c + np.cross(axis, v) * s + (v @ axis)[:, None] * axis * (1 - c)


def _soft(share):
    share = np.clip(share, 0, 1)
    return share * share * (3 - 2 * share)


def _standing(original, laid, work, figure):
    """
    A scanned body often stands with its arms straight out and its legs apart. A copy of it that stands as the figure does, and in words
    what was done; or None if it already stands that way.
    """
    from . import skeleton
    fit, matrix, said = float(figure.get("aratasi_scale", 1.0)), np.array(figure.matrix_world), []
    back = np.linalg.inv(matrix[:3, :3]).T

    def inward(places):
        return (places - matrix[:3, 3]) @ back
    points = inward(_onto(original.points, *laid))
    theirs, own = inward(_onto(_in_sight(original, 7000)[0], *laid)), inward(_in_sight(work, 7000)[0])
    shoulder, hip = np.array(figure[skeleton.LANDMARKS]["shoulder"], dtype=float), np.array((0.095, 0.0, 0.92)) * fit

    def arm(places):
        v = places - shoulder
        v = v[(v[:, 0] > 0.05 * fit) & (places[:, 2] > 0.6 * fit) & (np.linalg.norm(v, axis=1) < 0.9 * fit)]
        if len(v) < 60:
            return None
        length = np.linalg.norm(v, axis=1)
        way = v[length > 0.6 * np.quantile(length, 0.98)].mean(axis=0)
        return way / np.linalg.norm(way)

    def leg(places):
        v = places[(places[:, 0] > 0) & (places[:, 2] < 0.12 * fit)]
        if len(v) < 30:
            return None
        way = (v.mean(axis=0) - hip) * (1, 0, 1)
        return way / np.linalg.norm(way)
    for find_, pivot, word, least, most in ((arm, shoulder, "arms", 6, 120), (leg, hip, "legs", 3, 35)):
        turned = []
        for side in (1, -1):
            flip = np.array((side, 1, 1))
            a, b = find_(theirs * flip), find_(own * flip)
            if a is None or b is None:
                continue
            angle, axis = math.acos(np.clip(a @ b, -1, 1)), np.cross(a, b)
            if not least < math.degrees(angle) < most:
                continue
            for places in (points, theirs):
                mine = places * flip
                v = mine - pivot
                along = v @ a
                if word == "arms":
                    share = _soft((along / fit + 0.02) / 0.09) * _soft((0.2 - np.linalg.norm(v - along[:, None] * a, axis=1) / fit) / 0.06) * _soft((v[:, 0] / fit + 0.02) / 0.03)
                else:
                    share = _soft((0.9 - mine[:, 2] / fit) / 0.14) * (mine[:, 0] > 0)
                places[:] = np.where(share[:, None] > 0, _bent(mine, pivot, axis / np.linalg.norm(axis), angle * share) * flip, places)
            turned.append(math.degrees(angle))
        if turned:
            said.append("its {:s} were moved by {:.0f} degrees".format(word, sum(turned) / len(turned)))
    if not said:
        return None
    return Original(original.title, points @ matrix[:3, :3].T + matrix[:3, 3], original.triangles, original.owner, original.colours, original.names, original.faces), " and ".join(said) + " to stand as the figure does"


def _how(turn, scale, original):
    """In words how the model was laid on the work."""
    said = []
    yaw = math.degrees(math.atan2(turn[1, 0], turn[0, 0]))
    if turn[2, 2] < 0.9:
        said.append("tipped upright")
    elif abs(yaw) > 2:
        said.append("turned by {:.0f} degrees about the upright axis".format(yaw))
    if scale != 1.0:
        said.append("made {:.3g} times as large, as it is {:.4g} by {:.4g} by {:.4g} m in its file".format(scale, *original.size))
    return ", ".join(said)


# -----------------------------------------------------------------------------
# What differs

def _side(place, low, high):
    """Where on a thing a place is, in words."""
    share = (place - low) / np.maximum(high - low, 1e-12)
    words = [("lower", "", "upper")[int(np.digitize(share[2], (0.35, 0.65)))], ("left", "", "right")[int(np.digitize(share[0], (0.38, 0.62)))],
             ("front", "", "back")[int(np.digitize(share[1], (0.38, 0.62)))]]
    return " ".join(w for w in words if w) or "middle"


def _lumps(places, cell):
    """Which places lie together: a number for each."""
    grid = np.floor((places - places.min(axis=0)) / cell).astype(int)
    boxes, inverse = np.unique(grid, axis=0, return_inverse=True)
    inverse = inverse.ravel()
    where = {tuple(box): i for i, box in enumerate(boxes.tolist())}
    lump = list(range(len(boxes)))

    def root(i):
        while lump[i] != i:
            i = lump[i]
        return i
    for box, i in where.items():
        for step in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, 0, 1), (0, 1, 1), (1, -1, 0), (1, 0, -1), (0, 1, -1)):
            j = where.get((box[0] + step[0], box[1] + step[1], box[2] + step[2]))
            if j is not None:
                lump[root(i)] = root(j)
    return np.array([root(i) for i in range(len(boxes))])[inverse]


def _slices(shape, points, heights):
    """How wide and deep a thing is at some heights: rows of ``(width, depth)``, zero where nothing is."""
    a, b, c = _corners(shape, points)
    rows = []
    for z in heights:
        cuts = []
        for p, q in ((a, b), (b, c), (c, a)):
            crosses = (p[:, 2] <= z) != (q[:, 2] <= z)
            p, q = p[crosses], q[crosses]
            cuts.append(p + (q - p) * ((z - p[:, 2]) / (q[:, 2] - p[:, 2]))[:, None])
        cuts = np.concatenate(cuts)
        rows.append(np.ptp(cuts[:, :2], axis=0) if len(cuts) else np.zeros(2))
    return np.array(rows)


class Difference:
    """A model laid on the work, and by how much they differ."""

    def __init__(self, original, work, names, turned=None, laid=None, figure=None, count=7000):
        self.work, self.laid = work, laid or _place(original, work, names, turned)
        self.how = _how(self.laid[0], self.laid[1], original)
        posed = _standing(original, self.laid, work, figure) if figure is not None else None
        if posed is not None:
            original = posed[0]  # The arms had pulled at how it lay.
            self.laid = _settle(original, work, (np.eye(3), 1.0, np.zeros(3)), float(work.size.max()), free=False, rounds=14, first=0.03, last=0.004, count=1500)
            self.how += ("; " if self.how else "") + posed[1]
        self.original = original
        self.turn, self.scale, self.shift = self.laid
        self.points = _onto(original.points, *self.laid)
        self.span = float(work.size.max())
        self.skin = _Laid(original.skin, self.laid)
        self.places, normals, self.on = _in_sight(work, count)
        self.near, facing, self.far = self.skin.nearest(self.places)
        self.out = np.where(((self.places - self.near) * normals).sum(axis=1) >= 0, self.far, -self.far)
        places, _normals, self.theirs_on = _in_sight(original, count)
        self.theirs = _onto(places, *self.laid)
        self.missing = work.skin.nearest(self.theirs)[2]

    @property
    def agreement(self):
        """The share of both surfaces that lies where the other one is."""
        return float(((self.far < _NEAR * self.span).mean() + (self.missing < _NEAR * self.span).mean()) / 2)

    @property
    def mean(self):
        return float((self.far.mean() + self.missing.mean()) / 2)

    def lines(self):
        """The deviations in words, the largest first: ``[(how much, words)]``."""
        found, span = [], self.span
        low, high = self.work.low, self.work.high

        def part(shape, on):
            if len(shape.names) < 2:
                return ""
            return " ({:s})".format(shape.names[int(np.bincount(shape.owner[on]).argmax())])
        for word, places, off, shape, on in (("MISSING: the reference has a part here that the work does not", self.theirs, self.missing, self.original, self.theirs_on),
                                             ("TOO MUCH: the work has a part here that the reference does not", self.places, self.far, self.work, self.on)):
            those = off > _FAR * span
            if those.mean() < 0.002:
                continue
            some, lump = places[those], _lumps(places[those], span / 14)
            for i in np.unique(lump):
                mine = lump == i
                if mine.sum() < max(0.002 * len(places), 4):
                    continue
                a, b = some[mine].min(axis=0), some[mine].max(axis=0)
                found.append((float(mine.sum() / len(places) * off[those][mine].mean() / span * 4), "{:s}{:s}: about {:.3g} by {:.3g} by {:.3g} m around {:s}, {:s}, up to {:.3g} m away from it".format(
                    word, part(shape, on[those][mine]), *(b - a), _at((a + b) / 2), _side((a + b) / 2, low, high), float(off[those][mine].max()))))
        # What has a counterpart, but not in the right place, in boxes of an eighth of the size.
        wrong = (np.abs(self.out) > _NEAR * span) & (self.far <= _FAR * span)
        if wrong.any():
            box = np.floor((self.places[wrong] - low) / (span / 8)).astype(int)
            keys = np.column_stack((box, self.out[wrong] > 0))
            groups, inverse = np.unique(keys, axis=0, return_inverse=True)
            inverse = inverse.ravel()
            for i in range(len(groups)):
                mine = np.flatnonzero(wrong)[inverse == i]
                if len(mine) < max(0.0025 * len(self.places), 4):
                    continue
                by, middle = float(np.abs(self.out[mine]).mean()), np.median(self.places[mine], axis=0)
                spot = mine[np.linalg.norm(self.places[mine] - middle, axis=1).argmin()]
                found.append((len(mine) / len(self.places) * by / span, "{:.3g} m too {:s} at {:s}{:s}, {:s}: the surface there belongs at {:s}".format(
                    by, "thick" if groups[i][3] else "thin", _at(self.places[spot]), part(self.work, self.on[mine]), _side(self.places[spot], low, high), _at(self.near[spot]))))
        return sorted(found, key=lambda row: -row[0])

    def measures(self):
        """Where width and depth differ, from the bottom up."""
        low, high = (min(self.work.low[2], self.points[:, 2].min()), max(self.work.high[2], self.points[:, 2].max()))
        heights = low + (np.arange(12) + 0.5) / 12 * (high - low)
        own, theirs = _slices(self.work, self.work.points, heights), _slices(self.original, self.points, heights)
        rows = []
        for z, a, b in zip(heights, own, theirs):
            if np.abs(a - b).max() > 2 * _NEAR * self.span:
                rows.append("z {:.3g}: {:.3g} wide and {:.3g} deep, should be {:.3g} and {:.3g}".format(z, *a, *b))
        return rows


def _at(place):
    return "[{:s}]".format(", ".join("{:.4g}".format(v if abs(v) > 5e-6 else 0.0) for v in place))


# -----------------------------------------------------------------------------
# To look at

def _shown(shape, points, colours, name="Assistant reference"):
    """A thing of its own for a picture, with a colour for each corner or each triangle. To be thrown away after."""
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(points))
    mesh.vertices.foreach_set("co", np.asarray(points, dtype=np.float32).ravel())
    count = len(shape.triangles)
    mesh.loops.add(count * 3)
    mesh.loops.foreach_set("vertex_index", shape.triangles.astype(np.int32).ravel())
    mesh.polygons.add(count)
    mesh.polygons.foreach_set("loop_start", np.arange(count, dtype=np.int32) * 3)
    mesh.update(calc_edges=True)
    layer = mesh.color_attributes.new("Colour", 'FLOAT_COLOR', 'CORNER')
    each = np.repeat(colours, 3, axis=0) if len(colours) == count else colours[shape.triangles.ravel()]
    layer.data.foreach_set("color", np.column_stack((each, np.ones(len(each)))).astype(np.float32).ravel())
    mesh.color_attributes.active_color = layer
    mesh.shade_smooth()
    mesh.set_sharp_from_angle(angle=math.radians(40))
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _panels(rows, wide, high, span=None, centre=None, corners=None):
    """
    Pictures side by side. ``rows`` is a list of rows of ``(objects, view, how they are coloured)``; everything else is hidden meanwhile.
    """
    from . import views
    scene = bpy.context.scene
    whole = np.ones((len(rows) * (high + 4) - 4, len(rows[0]) * (wide + 4) - 4, 4), dtype=np.float32)
    ways = {view: Vector(views._DIRECTIONS[view]).normalized() for row in rows for _objects, view, _style in row}
    fits = {view: views._fit(corners, way, wide / high) for view, way in ways.items()}
    span = span or max(across for _centre, across in fits.values())
    size = max((Vector(np.ptp(np.array(corners), axis=0))).length, 1e-5)
    hidden = {obj: obj.hide_render for obj in scene.objects}
    with views._kept() as camera:
        shading = scene.display.shading
        shading.light, shading.show_cavity, shading.cavity_type = 'STUDIO', True, 'BOTH'
        try:
            for i, row in enumerate(rows):
                for j, (objects, view, style) in enumerate(row):
                    for obj in hidden:
                        obj.hide_render = obj not in objects
                    shading.color_type = style
                    views._aim(camera, ways[view], centre if centre is not None else fits[view][0], span, size)
                    path = views._taken(os.path.join(bpy.app.tempdir, "assistant_original.png"), 'BLENDER_WORKBENCH', wide, high)
                    top, left = i * (high + 4), j * (wide + 4)
                    whole[top:top + high, left:left + wide] = views.pixels(path)
        finally:
            for obj, was in hidden.items():
                obj.hide_render = was
    whole[:, :, 3] = 1
    return views.encoded(whole, "assistant_original.png"), span


def _box(low, high):
    return [Vector((x, y, z)) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]


def _thrown_away(obj):
    mesh = obj.data
    bpy.data.objects.remove(obj)
    bpy.data.meshes.remove(mesh)


def look(path, args):
    """``look`` with view REFERENCE at a 3D model: from four sides, all of it or around one place."""
    original = read(path)
    centre = vector(args["around"], "around") if "around" in args else None
    width = args.get("width") or (float(original.size.max()) * 0.25 if centre is not None else None)
    obj = _shown(original, original.points, original.colours)
    try:
        only = {obj}
        picture, span = _panels([[(only, "FRONT", 'VERTEX'), (only, "RIGHT", 'VERTEX')], [(only, "BACK" if centre is None else "TOP", 'VERTEX'), (only, "CORNER", 'VERTEX')]],
                                512, 420, width, centre, _box(original.low, original.high))
    finally:
        _thrown_away(obj)
    return "the person's 3D model {:s}, {:.4g} by {:.4g} by {:.4g} m in its file, {:.3g} m across each: top left from the FRONT, top right from the RIGHT, bottom left from the {:s}, bottom right from the CORNER".format(
        original.title, *original.size, span, "BACK" if centre is None else "TOP") + ("" if centre is not None else ". around (a place on it) and width show a part of it larger"), picture


def told(path):
    """``read_reference`` of a 3D model: its measures, to plan from."""
    original = read(path)
    low, high = original.low, original.high
    text = ["{:s}: a 3D model of {:d} faces, {:.4g} wide, {:.4g} deep and {:.4g} m high in its file, from {:s} to {:s}.".format(original.title, original.faces, *original.size, _at(low), _at(high))]
    if original.size.max() > 40 or original.size.max() < 0.02:
        text.append("Files of this kind often do not say what they are measured in. Decide how large the real thing is; the shares below stay right.")
    if len(original.names) > 1:
        rows = []
        for i, name in enumerate(original.names):
            points = original.points[np.unique(original.triangles[original.owner == i])]
            rows.append((float(np.prod(np.ptp(points, axis=0) + 1e-9)), "- {:s}: {:.3g} by {:.3g} by {:.3g} m, middle {:s}".format(name, *np.ptp(points, axis=0), _at((points.min(axis=0) + points.max(axis=0)) / 2))))
        rows.sort(key=lambda row: -row[0])
        text.append("Its {:d} parts{:s}:\n{:s}".format(len(rows), ", the largest" if len(rows) > 30 else "", "\n".join(words for _size, words in rows[:30])))
    other = _strewn(original, 1500)[0] * (-1, 1, 1) + (low[0] + high[0], 0, 0)
    if original.skin.nearest(other)[2].mean() < 0.004 * original.size.max():
        text.append("Left and right are alike.")
    count = 20
    heights = low[2] + (np.arange(count) + 0.5) / count * original.size[2]
    rows = _slices(original, original.points, heights)
    text.append("How wide and deep it is at {:d} heights, from the bottom, in metres:\n{:s}".format(count, "\n".join(
        "- z {:.4g} ({:.0f} %): {:.3g} wide, {:.3g} deep".format(z, 100 * (i + 0.5) / count, *row) for i, (z, row) in enumerate(zip(heights, rows)))))
    text.append("look with view REFERENCE shows it, compare_model says where your work differs from it, follow_model draws a surface onto it.")
    return "\n".join(text)


# -----------------------------------------------------------------------------
# The tools

def _own(args):
    """What of the scene is the work, without grounds and surroundings."""
    objects = [find(name) for name in args.get("names") or ()]
    if not objects:
        objects = [o for o in bpy.context.view_layer.objects if o.type in _SOLID and o.visible_get() and not o.hide_render and lighting.AROUND not in o and lighting.FLOOR_TAG not in o]
    if not objects:
        raise ToolError("there is nothing in the scene to compare")
    return objects


_COLOURS = np.array(((0.05, 0.15, 0.85), (0.35, 0.55, 0.9), (0.62, 0.62, 0.62), (0.95, 0.5, 0.35), (0.8, 0.05, 0.03)))


def compare_model(args):
    """The tool ``compare_model``: words, and a picture of both beside each other."""
    objects = _own(args)
    original = _meant(args.get("reference"))
    if original.title in {o.name for o in objects} and len(objects) == 1:
        raise ToolError("that is the same thing; give names, the work, and reference, what to compare it with")
    objects = [o for o in objects if o.name != original.title]
    names = [o.name for o in objects]
    work = _of_scene(objects, ", ".join(names[:3]))
    from . import skeleton
    figure = next((o for o in objects if skeleton.LANDMARKS in o and skeleton.of(o) is None), None) if len(objects) <= 3 else None
    found = Difference(original, work, names, args.get("turned"), figure=figure)
    text = "{:.0f} % of the surface agrees with {:s} to {:.2g} m; on average they are {:.2g} m apart, at most {:.2g} m.".format(
        found.agreement * 100, original.title, _NEAR * found.span, found.mean, float(max(found.far.max(), found.missing.max())))
    if found.how:
        text += " To lie on the work the reference was {:s}.".format(found.how) if not found.how.startswith("its") else " For this {:s}.".format(found.how)
    size = np.ptp(found.points, axis=0)
    if (np.abs(work.size - size) > 2 * _NEAR * found.span).any():
        text += " The work is {:.4g} by {:.4g} by {:.4g} m, laid on it the reference is {:.4g} by {:.4g} by {:.4g} m.".format(*work.size, *size)
    lines = [words for _much, words in found.lines()]
    if lines:
        text += "\nDEVIATION from the 3D model, the largest first:\n- " + "\n- ".join(lines[:8])
        if len(lines) > 8:
            text += "\n- and {:d} smaller ones".format(len(lines) - 8)
        rows = found.measures()
        if rows:
            text += "\nWidth and depth in metres:\n- " + "\n- ".join(rows[:12])
        text += "\nChange the large forms first, then compare again. follow_model draws a surface onto the reference where it is already near it."
    else:
        text += " Nothing is off by more than that."
    first = args.get("view", "FRONT")
    second = "RIGHT" if first in {"FRONT", "BACK", "CORNER", "TOP", "BOTTOM"} else "FRONT"
    near, facing, far = found.skin.nearest(work.points)
    normals = _normals(work.points, work.triangles)
    out = np.where(((work.points - near) * normals).sum(axis=1) >= 0, far, -far) / (_NEAR * found.span)
    steps = np.interp(out, (-6, -1.5, 0, 1.5, 6), range(5))
    whole = np.clip(steps.astype(int), 0, 3)
    tint = _COLOURS[whole] + (_COLOURS[whole + 1] - _COLOURS[whole]) * (steps - whole)[:, None]
    reference, coloured = None, None
    try:
        reference = _shown(found.original, found.points, original.colours)
        coloured = _shown(work, work.points, tint, "Assistant difference")
        family = set(_family(objects))
        low, high = np.minimum(work.low, found.points.min(axis=0)), np.maximum(work.high, found.points.max(axis=0))
        picture, _span = _panels([[({reference}, view, 'VERTEX'), (family, view, 'MATERIAL'), ({coloured}, view, 'VERTEX')] for view in (first, second)], 400, 440, corners=_box(low, high))
    finally:
        for obj in (reference, coloured):
            if obj is not None:
                _thrown_away(obj)
    return text + "\nPICTURE: left the reference, in the middle the work, right where the work is too thick (red) or too thin (blue); above from the {:s}, below from the {:s}.".format(first, second), picture


# -----------------------------------------------------------------------------
# Drawing a surface onto the model

def _normals(points, triangles):
    a, b, c = points[triangles[:, 0]], points[triangles[:, 1]], points[triangles[:, 2]]
    each, whole = np.cross(b - a, c - a), np.zeros_like(points)
    for corner in range(3):
        for axis in range(3):
            whole[:, axis] += np.bincount(triangles[:, corner], weights=each[:, axis], minlength=len(points))
    return whole / np.maximum(np.linalg.norm(whole, axis=1), 1e-30)[:, None]


class _Net:
    """The points of a mesh with their neighbours, to spread a movement among them."""

    def __init__(self, edges, count):
        self.a, self.b, self.count = edges[:, 0], edges[:, 1], count
        self.many = np.maximum(np.bincount(edges.ravel(), minlength=count), 1)[:, None]

    def around(self, values):
        """The average of the neighbours."""
        total = np.empty_like(values)
        for axis in range(values.shape[1]):
            total[:, axis] = np.bincount(self.a, weights=values[self.b, axis], minlength=self.count) + np.bincount(self.b, weights=values[self.a, axis], minlength=self.count)
        return total / self.many


def _between(points, edges, triangles, some, near):
    """Which of ``some`` points look at the same body again, nearer than ``near``: in a cleft, where nobody can say how a scan goes on, and at its edges."""
    found = np.zeros(len(points), bool)
    those = np.flatnonzero(some)
    around = some[triangles].any(axis=1)
    if not len(those) or not around.any():
        return found
    known, where = np.unique(triangles[around], return_inverse=True)
    tree = BVHTree.FromPolygons(points[known].tolist(), where.reshape(-1, 3).tolist())
    normals = _normals(points, triangles)[those]
    for i, place, way in zip(those.tolist(), (points[those] + normals * near * 0.01).tolist(), normals.tolist()):
        found[i] = tree.ray_cast(place, way, near)[0] is not None
    net = _Net(edges, len(points))
    for _ in range(12):
        found |= net.around(found[:, None].astype(float))[:, 0] > 0
    return found


def _drawn(points, edges, triangles, skin, farthest, moving, rounds=14, last=0.12, away=0.0, calls=None, hidden=None):
    """
    Move points onto a surface. At first all go together, so that a form keeps its order; later each goes to its own place. Points without a
    counterpart that faces the same way go with their neighbours. ``moving`` says which may move at all: the others hold on to those beside them. ``last`` is how much neighbours keep
    together in the end. They stop ``away`` metres before the surface. ``calls`` are places on it that must all be reached: where the work has
    nothing near one, its nearest point is called there, so that a missing nose grows out. What is ``hidden``, such as the skin between two
    legs that touch, only goes with its neighbours.
    """
    net, now, rng = _Net(edges, len(points)), points.copy(), np.random.default_rng(1)
    those, held = np.flatnonzero(moving), ~moving
    some = those if len(those) <= 3000 else rng.choice(those, 3000, replace=False)
    _near, facing, far = skin.nearest(now[some])
    way = (_normals(now, triangles)[some] * facing).sum(axis=1)[far <= np.median(far)]
    way = -1.0 if (way < 0).mean() > 0.7 else 1.0  # Some files have their surface turned inside out.
    for i in range(rounds):
        normals = _normals(now, triangles)
        # Of a great many points only some are asked at first, and the others go with them.
        asked = those if len(those) <= 40_000 or i >= rounds - 2 else rng.choice(those, 40_000, replace=False)
        near, facing, far = skin.nearest(now[asked])
        alike = way * (normals[asked] * facing).sum(axis=1)  # What faces the other way is the far side of something thin, or the next finger.
        trust, want = np.zeros((len(now), 1)), np.zeros_like(now)
        trust[asked, 0] = np.clip((alike - 0.2) / 0.5, 0, 1) * np.clip((1 - far / farthest) / 0.35, 0, 1)
        if hidden is not None:
            trust[hidden] = 0.0
        want[asked] = np.where(far[:, None] < farthest, near + way * away * facing - now[asked], 0.0)
        if calls is not None and i < rounds - 2:
            tree = KDTree(len(now))
            for k, place in enumerate(now.tolist()):
                tree.insert(place, k)
            tree.balance()
            which, lone = np.array([tree.find(place)[1:] for place in calls.tolist()]).T
            which = which.astype(int)
            heard = (lone > away + 0.02 * farthest) & (lone < 1.4 * farthest)
            which, pull = which[heard], (calls - now[which])[heard]
            many = np.bincount(which, minlength=len(now))
            called = many > 0
            for axis in range(3):
                want[called, axis] = np.bincount(which, weights=pull[:, axis], minlength=len(now))[called] / many[called]
            trust[called, 0] = 1.0
        stiff = 12.0 * (1 - i / (rounds - 1)) ** 2 + last
        step = want * trust
        for _ in range(int(4 + (30 if len(now) < 60_000 else 14) * (1 - i / (rounds - 1)))):
            step = (trust * want + stiff * net.around(step)) / (trust + stiff + 1e-3)
            step[held] = 0
        now = now + step
        if i < rounds - 1:  # Along the surface they are kept evenly apart, or they would crowd in the hollows.
            slide = net.around(now) - now
            slide = 0.3 * (slide - (slide * normals).sum(axis=1)[:, None] * normals)
            slide[held] = 0
            now = now + slide
    return now


def _net_of(obj):
    """The points of a mesh in the scene, its edges and triangles, and where it stands."""
    mesh = obj.data
    points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", points)
    matrix = np.array(obj.matrix_world)
    mesh.calc_loop_triangles()
    triangles, edges = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32), np.empty(len(mesh.edges) * 2, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", triangles)
    mesh.edges.foreach_get("vertices", edges)
    if not len(triangles):
        raise ToolError("{:s} has no surface".format(obj.name))
    return points.reshape(-1, 3).astype(float) @ matrix[:3, :3].T + matrix[:3, 3], edges.reshape(-1, 2), triangles.reshape(-1, 3), matrix


def _written(obj, points, matrix):
    obj.data.vertices.foreach_set("co", ((points - matrix[:3, 3]) @ np.linalg.inv(matrix[:3, :3]).T).astype(np.float32).ravel())
    obj.data.update()
    bpy.context.view_layer.update()


def follow_model(args):
    """The tool ``follow_model``: draw the surface of one mesh onto the reference."""
    from . import sculpting, skeleton, wardrobe
    obj = find_mesh(args["name"])
    stages.set_mode('OBJECT')  # What is written into a mesh whose points are open is lost when it is closed.
    original = _meant(args.get("reference"))
    if original.title == obj.name:
        raise ToolError("a thing cannot follow itself")
    if obj.data.shape_keys is not None:
        raise ToolError("{:s} has movements of its own surface (shape keys), which would no longer fit. Let it follow the model before those are made".format(obj.name))
    figure = skeleton.LANDMARKS in obj
    if figure and (skeleton.of(obj) is not None or any(child.type != 'MESH' or "eye" not in child.name and wardrobe.TAG not in child for child in obj.children)):
        raise ToolError("{:s} already has a skeleton, hair or clothes that fit the body as it is. Let the figure follow the model right after add_person".format(obj.name))
    strength = min(max(float(args.get("strength", 1.0)), 0.0), 1.0)
    if "detail" in args:
        if figure:
            raise ToolError("a figure keeps its own points; leave detail out")
        if args["detail"] <= 0:
            raise ToolError("detail must be more than zero")
    work = _of_scene([obj], obj.name)
    before = Difference(original, work, [obj.name], args.get("turned"), figure=obj if figure else None)
    original = before.original
    shares = np.maximum(work.size, 1e-9) / np.maximum(np.ptp(before.points, axis=0), 1e-9)
    if before.mean > 0.09 * before.span or max(shares.max(), 1 / shares.min()) > 1.8:
        raise ToolError("{:s} is still too unlike the reference to be drawn onto it: on average {:.2g} m apart, {:.3g} by {:.3g} by {:.3g} m instead of {:.3g} by {:.3g} by {:.3g} m. Bring the large forms "
                        "into place first; compare_model says where".format(obj.name, before.mean, *work.size, *np.ptp(before.points, axis=0)))
    if obj.data.users > 1:
        obj.data = obj.data.copy()
    if "detail" in args:
        # From coarse to fine, each time with an even skin: what was stretched has points enough again, and what was torn is closed.
        # Meanwhile it stays a little outside: a thin ear between the points would be gone.
        calls = _onto(_in_sight(original, 7000)[0], *before.laid)
        for apart, share in ((before.span / 40, 0.25), (before.span / 40, 0.2), (before.span / 60, 0.15), (before.span / 90, 0.1)):
            if apart > 1.3 * args["detail"]:
                sculpting.rebuilt(obj, apart)
                points, edges, triangles, matrix = _net_of(obj)
                _written(obj, _drawn(points, edges, triangles, before.skin, share * before.span, np.full(len(points), True), last=0.4, away=0.8 * apart, calls=calls), matrix)
        sculpting.rebuilt(obj, args["detail"])
    points, edges, triangles, matrix = _net_of(obj)
    farthest = float(args.get("farthest") or 0.08 * before.span)
    mask = np.full(len(points), strength)
    if "around" in args:
        radius = float(args.get("radius") or 0.15 * before.span)
        if radius <= 0:
            raise ToolError("radius must be more than zero")
        share = np.clip(np.linalg.norm(points - np.array(vector(args["around"], "around")), axis=1) / radius, 0, 1)
        mask *= 1 - share * share * (3 - 2 * share)
        if not mask.any():
            raise ToolError("no point of {:s} is within {:g} m of {:s}".format(obj.name, radius, _at(args["around"])))
    fit = float(obj.get("aratasi_scale", 1.0))
    if figure:
        # Lids, lips and hair are made at the places the head was born with.
        upright = (points - matrix[:3, 3]) @ np.linalg.inv(matrix[:3, :3]).T
        share, aside = np.clip((upright[:, 2] / fit - 1.40) / 0.07, 0, 1), np.clip((np.abs(upright[:, 0]) / fit - 0.07) / 0.05, 0, 1)
        aside *= np.clip((1.48 - upright[:, 2] / fit) / 0.03, 0, 1)  # The shoulders beside the neck are as high as its lower end.
        mask *= 1 - share * share * (3 - 2 * share) * (1 - aside)
    if figure:
        ends = _ends(obj, points, matrix, skeleton.LANDMARKS)
        moving, now, normals = (mask > 0) & np.all([share < 1 for share, _limb in ends], axis=0), points.copy(), _normals(points, triangles)
        hidden = _between(points, edges, triangles, np.abs(upright[:, 0]) < 0.04 * fit, 0.03 * fit)
        first = _drawn(points, edges, triangles, before.skin, farthest, moving, rounds=5, last=2.0, hidden=hidden)
        for share, limb in ends:
            turn, scale, move = _seat(points, first, normals, share, before.skin, before.span)
            now += (scale * points @ turn.T + move - points) * limb[:, None]
        whole = np.max([share * share * (3 - 2 * share) for share, _limb in ends], axis=0)[:, None]  # No seam where they begin.
        moved = (_drawn(now, edges, triangles, before.skin, farthest, moving, last=0.6, hidden=hidden) * (1 - whole) + now * whole - points) * mask[:, None]
    else:
        moved = (_drawn(points, edges, triangles, before.skin, farthest, mask > 0) - points) * mask[:, None]
    went = np.linalg.norm(moved, axis=1)
    back = np.linalg.inv(matrix[:3, :3])
    if figure:
        _with_marks(obj, points, moved, matrix, back, skeleton.LANDMARKS)
    _written(obj, points + moved, matrix)
    after = Difference(original, _of_scene([obj], obj.name), [obj.name], laid=before.laid)  # Measured where it was drawn to.
    if figure:
        wardrobe.refit(obj)  # Its clothes are cut from its skin, which is another now.
    said = "{:s} follows {:s} now: {:.0f} % of the surface agrees to {:.2g} m, it was {:.0f} %".format(obj.name, original.title, after.agreement * 100, _NEAR * after.span, before.agreement * 100)
    if "detail" in args:
        said += ". It has a new skin of {:d} points".format(len(points))
    else:
        said += ". Its points went {:.2g} m on average, at most {:.2g} m".format(float(went.mean()), float(went.max()))
    if figure:
        said += ". The head stayed as it was, shape_face is for the face; hands and feet went along as they are"
    length = float(np.linalg.norm(points[edges[:, 0]] - points[edges[:, 1]], axis=1).mean())
    if length > before.span / 30 and "detail" not in args and not figure:
        said += "\nNOTE: its points are {:.2g} m apart, too far for the forms of the reference. detail, such as {:.2g}, gives it an even skin with more of them first".format(length, before.span / 120)
    left = [words for much, words in after.lines() if words.startswith(("MISSING", "TOO MUCH"))]
    if left:
        said += "\nWhat cannot be drawn into place, but has to be added or taken away:\n- " + "\n- ".join(left[:4])
    return said


def _ends(obj, points, matrix, key):
    """
    The hands and feet of a figure: ``(how much each point belongs to them, how much it goes along with them)``. Fingers and toes are so
    thin and so near each other that each would go to its neighbour. The limb above goes along less and less.
    """
    marks, found = obj[key], []
    fit = float(obj.get("aratasi_scale", 1.0))
    for upper, start, tip in (("elbow", "wrist", "tip of the middle finger"), ("knee", "ankle", "tip of the big toe")):
        for side in (1, -1):
            c, a, b = (matrix[:3, :3] @ (np.array(marks[name], dtype=float) * (side, 1, 1)) + matrix[:3, 3] for name in (upper, start, tip))
            bone, v = (a - c) / np.linalg.norm(a - c), points - a
            aside = np.linalg.norm(v - (v @ bone)[:, None] * bone, axis=1)  # From the forearm or shin: the hip is near the hand, but no part of the arm.
            along = (b - a) / np.linalg.norm(b - a)
            if start == "ankle":  # The whole foot below it, with the heel.
                along, a = -matrix[:3, 2] / np.linalg.norm(matrix[:3, 2]), a - matrix[:3, 2] / np.linalg.norm(matrix[:3, 2]) * 0.01 * fit
            beyond, near = (points - a) @ along, np.linalg.norm(points - (a + b) / 2, axis=1)
            share, limb = np.clip(beyond / (0.05 * fit) + 0.7, 0, 1), np.clip(beyond / (0.2 * fit) + 1, 0, 1)
            share[near > 0.2 * fit], limb[(near > 0.36 * fit) | (share == 0) & (aside > 0.1 * fit)] = 0, 0
            found.append((share, limb * limb * (3 - 2 * limb)))
    return found


def _seat(born, now, normals, share, skin, span):
    """How a hand or foot goes along as a whole: how it is turned a little, scaled and moved to where the surface has the same part."""
    ring, own = (share > 0) & (share < 1), np.flatnonzero(share == 1)
    if not len(own) or not ring.any():
        return np.eye(3), 1.0, np.zeros(3)
    rng = np.random.default_rng(2)
    some = own if len(own) <= 1500 else rng.choice(own, 1500, replace=False)
    shift = (now[ring] - born[ring]).mean(axis=0)
    turn, scale, move = np.eye(3), 1.0, shift
    for _ in range(20):
        p = scale * born[some] @ turn.T + move
        near, facing, far = skin.nearest(p)
        alike = np.clip((normals[some] @ turn.T * facing).sum(axis=1), 0, 1)
        weight = (alike / (1 + (far / (span * 0.012)) ** 2))[:, None]
        if weight.sum() < 0.1 * len(some):
            break
        a, b = (born[some] * weight).sum(axis=0) / weight.sum(), (near * weight).sum(axis=0) / weight.sum()
        x, y = born[some] - a, near - b
        u, size, v = np.linalg.svd((y * weight).T @ x)
        flip = np.diag((1, 1, np.sign(np.linalg.det(u @ v))))
        turn = u @ flip @ v
        scale = float(np.clip(math.sqrt((weight * y * y).sum() / (weight * x * x).sum()), 0.8, 1.25))
        move = b - scale * turn @ a
    angle = math.degrees(math.acos(np.clip((np.trace(turn) - 1) / 2, -1, 1)))
    if angle > 40 or np.linalg.norm(scale * born[some] @ turn.T + move - born[some] - shift, axis=1).mean() > 0.06 * span:
        turn, scale, move = np.eye(3), 1.0, shift  # The reference holds its hand in another way.
    return turn, scale, move


def _with_marks(obj, points, moved, matrix, back, key):
    """The places a figure knows of its body go with the skin around them."""
    marks = {name: np.array(place, dtype=float) for name, place in obj[key].items()}
    for name, place in marks.items():
        far = np.linalg.norm(points - (matrix[:3, :3] @ place + matrix[:3, 3]), axis=1)
        close = np.argpartition(far, 24)[:24]
        weight = 1 / (far[close] + 0.004) ** 2
        marks[name] = place + back @ (moved[close] * weight[:, None]).sum(axis=0) / weight.sum()
    obj[key] = {name: [round(float(v), 4) for v in place] for name, place in marks.items()}


if __name__ == "__main__":
    sys.exit("This file is part of aratasi.")
