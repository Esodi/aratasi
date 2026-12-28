# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Colour put exactly where it is wanted: strokes on the surface of a mesh, and lines drawn in space.

A stroke is measured on the thing itself and not on the screen, so that its width is right in metres, whichever way
the surface runs, and it needs no window. The paint is a layer of its own over whatever the material was before.

One picture for the whole of a field or a ship cannot show a line as wide as a finger. Such strokes get a patch: a small sharp picture
that lies only where they are.
"""

import json

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from .. import materials, stages
from . import room
from .base import ToolError, figure, find_mesh, one_line, rounded

_LEAST, _MOST = 1024, 4096  # Pixels along a side of the paint layer: as many as the finest stroke needs. More where nothing else helps.
_MARK = "aratasi_paint"
_PATCH = "aratasi_patch"  # On the picture of a patch: where it lies on the thing, as JSON.
_NOWHERE = -9.0
_CHUNK = 400_000  # Pixels looked at together.


# -----------------------------------------------------------------------------
# The layer

def _flat(obj, name):
    """A new place on a picture for every bit of the surface, each its own and none twice, beside the places its textures use."""
    mesh = obj.data
    kept = mesh.uv_layers.active_index
    shown = next((i for i, layer in enumerate(mesh.uv_layers) if layer.active_render), 0)
    layer = mesh.uv_layers.new(name=name, do_init=False)
    if layer is None:
        raise ToolError("{:s} has eight UV maps already, which is the most; remove one with mesh.uv_texture_remove".format(one_line(obj.name)))
    name = layer.name
    mesh.uv_layers.active = layer
    view_layer = bpy.context.view_layer
    active, chosen = view_layer.objects.active, [o for o in view_layer.objects if o.select_get()]
    # Every square metre gets as many pixels, also on something that is stretched: it is laid out in its real form.
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    scale = np.array(obj.matrix_world.to_scale(), np.float32)
    stretched = mesh.shape_keys is None and abs(scale).min() > 0
    if stretched:
        mesh.vertices.foreach_set("co", (points.reshape(-1, 3) * scale / abs(scale).max()).ravel())
        mesh.update()
    try:
        for other in chosen:
            other.select_set(False)
        obj.select_set(True)
        view_layer.objects.active = obj
        with bpy.context.temp_override(active_object=obj, object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
            bpy.ops.object.mode_set(mode='EDIT')
            bpy.ops.mesh.reveal(select=False)
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.smart_project(island_margin=0.004)
            bpy.ops.object.mode_set(mode='OBJECT')
    finally:
        if obj.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        if stretched:
            mesh.vertices.foreach_set("co", points)
            mesh.update()
        obj.select_set(False)
        for other in chosen:
            other.select_set(True)
        view_layer.objects.active = active
    if len(mesh.uv_layers) > 1:  # What was there goes on being what textures use.
        mesh.uv_layers.active_index = kept
        mesh.uv_layers[shown].active_render = True
    return name


def _new_picture(name, wide, high=0):
    image = bpy.data.images.new(name, wide, high or wide, alpha=True)
    image.generated_color = (0.0, 0.0, 0.0, 0.0)
    image.alpha_mode = 'CHANNEL_PACKED'
    return image


def _painted(obj):
    """The layers of paint, the newest last: ``(picture, name of the UV map, where it lies if it is a patch)``."""
    found = {}
    for slot in obj.material_slots:
        for node in slot.material.node_tree.nodes if slot.material and slot.material.node_tree else ():
            if node.get(_MARK) and node.bl_idname == 'ShaderNodeTexImage' and node.image is not None and node[_MARK] in obj.data.uv_layers:
                found[node[_MARK]] = node.image, node[_MARK], json.loads(node[_PATCH]) if _PATCH in node else None
    return list(found.values())


def surface_of(material):
    """The ordinary surface of a material, or None."""
    tree = material.node_tree
    return next((n for n in tree.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled'), None) if tree is not None else None


def beneath(material):
    """The inputs that hold the colour, the roughness and the metal of the thing itself: under the rust, the dirt and the snow, if there are any."""
    from . import aging
    first, shader = aging.lowest(material), surface_of(material)
    return {name: first.inputs[word] if first is not None else shader.inputs[name] for word, name in aging.ENDS}


def own_materials(obj, strange=()):
    """
    The materials of a thing, each for this shape alone, so that what is laid on them is seen nowhere else, and the names of those that
    have no ordinary surface to lay it on. ``strange`` are names of materials with the wear of another shape, which is taken off.
    """
    from . import aging
    if not any(slot.material for slot in obj.material_slots):
        made = materials.create(obj.name, (0.6, 0.6, 0.6, 1.0))
        if obj.material_slots:
            obj.material_slots[0].material = made
        else:
            obj.data.materials.append(made)
    found, left = [], []
    for slot in obj.material_slots:
        material = slot.material
        if material is None:
            continue
        if material.node_tree is None:
            material.use_nodes = True
        if surface_of(material) is None:
            left.append(one_line(material.name))
            continue
        if any(other.data is not obj.data and any(s.material == material for s in other.material_slots) for other in bpy.data.objects if other.data is not None) or material.library is not None:
            known = next((m for m in found if m.get("aratasi_from") == material.name), None)
            if known is None:
                known = material.copy()
                known["aratasi_from"] = material.name
                for tag in (materials._TAG, "aratasi_made_of", "aratasi_pattern"):
                    if tag in known:
                        del known[tag]
            if material.name in strange:
                aging.strip(known)
            material = slot.material = known
        elif material.name in strange:
            aging.strip(material)
        if material not in found:
            found.append(material)
    return found, left


def _layer(obj, image, places, patch=None):
    """Lay the picture over the colour of every material of ``obj``."""
    found, left = own_materials(obj)
    if left:
        raise ToolError("the material {:s} has no ordinary surface to paint on".format(left[0]))
    for material in found:
        tree = material.node_tree
        there = next((node for node in tree.nodes if node.get(_MARK) == places), None)
        if there is not None:
            if patch is not None:
                there[_PATCH] = json.dumps(patch)
            continue
        surface, color = surface_of(material), beneath(material)["Base Color"]
        picture = tree.nodes.new('ShaderNodeTexImage')
        picture.image, picture.name, picture.label = image, "Paint", "Paint"
        picture[_MARK] = places
        if patch is not None:
            picture[_PATCH], picture.extension = json.dumps(patch), 'CLIP'
        where = tree.nodes.new('ShaderNodeUVMap')
        where.uv_map = places
        mix = tree.nodes.new('ShaderNodeMix')
        mix.data_type, mix.name, mix.label = 'RGBA', "Paint over", "Paint over"
        where.location = surface.location.x - 900, surface.location.y + 150
        picture.location = surface.location.x - 700, surface.location.y + 250
        mix.location = surface.location.x - 250, surface.location.y + 150
        below, above, share = mix.inputs[6], mix.inputs[7], mix.inputs[0]
        below.default_value = color.default_value
        if color.is_linked:
            tree.links.new(color.links[0].from_socket, below)
        tree.links.new(where.outputs[0], picture.inputs[0])
        tree.links.new(picture.outputs["Color"], above)
        tree.links.new(picture.outputs["Alpha"], share)
        tree.links.new(mix.outputs[2], color)


def _unlay(obj, image, places):
    """Take a layer of paint away as if it had never been there."""
    for slot in obj.material_slots:
        tree = slot.material.node_tree if slot.material is not None else None
        for picture in [node for node in tree.nodes if node.get(_MARK) == places] if tree is not None else ():
            over = {link.to_node for output in picture.outputs for link in output.links}
            for mix in over:
                below = mix.inputs[6]
                for link in list(mix.outputs[2].links):
                    if below.is_linked:
                        tree.links.new(below.links[0].from_socket, link.to_socket)
                    else:
                        target = link.to_socket
                        tree.links.remove(link)
                        target.default_value = below.default_value
                tree.nodes.remove(mix)
            for link in list(picture.inputs[0].links):
                tree.nodes.remove(link.from_node)
            tree.nodes.remove(picture)
    if places in obj.data.uv_layers:
        obj.data.uv_layers.remove(obj.data.uv_layers[places])
    if not image.users:
        bpy.data.images.remove(image)


# -----------------------------------------------------------------------------
# Patches. One is a frame on a plane beside the surface, kept as three rows of numbers that turn a point of the thing (as its mesh has it)
# into shares of the width and of the height and into metres in front of the plane.

def _frame_of(obj, lines, radius, before):
    """
    The patch for some strokes: a new one, or one that takes in an older patch beside them. Returns ``(patch, older one)`` or two Nones,
    if they lie too far apart to be seen sharply in one picture, or go around the thing.
    """
    facing = np.concatenate([faces for _line, faces in lines])
    points = np.concatenate([line for line, _faces in lines])
    way = facing.mean(axis=0)
    if np.linalg.norm(way) < 0.5 or (facing @ (way / np.linalg.norm(way))).min() < 0.45:
        return None, None
    matrix = np.array(obj.matrix_world, np.float64)
    for older in [*reversed(before), None]:  # Beside an older one, if that goes, so that they do not become more and more.
        if older is None:
            out = way / np.linalg.norm(way)
            right = np.cross((0.0, 0.0, 1.0), out)
            right = np.array((1.0, 0.0, 0.0)) if np.linalg.norm(right) < 1e-3 else right / np.linalg.norm(right)
            right -= out * (right @ out)
            right /= np.linalg.norm(right)
            up, zero, old = np.cross(out, right), points.mean(axis=0), None
        else:
            old = older[2]
            rows = np.array(old["rows"]) @ np.linalg.inv(matrix)  # Of points in the scene.
            wide, high = (1 / np.linalg.norm(rows[i, :3]) for i in (0, 1))
            right, up, out = rows[0, :3] * wide, rows[1, :3] * high, rows[2, :3] / np.linalg.norm(rows[2, :3])
            if (facing @ out).min() < 0.45 or abs(right @ up) > 1e-3:
                continue
            zero = np.linalg.solve(np.stack([right, up, out]), np.array([-rows[0, 3] * wide, -rows[1, 3] * high, -rows[2, 3] / np.linalg.norm(rows[2, :3])]))
        flat = np.stack([(points - zero) @ right, (points - zero) @ up], axis=1)
        away = (points - zero) @ out
        edge = 2.0 * radius
        low, top = flat.min(axis=0) - edge, flat.max(axis=0) + edge
        deep = float(abs(away).max() * 1.5 + 4 * radius)
        if old is not None:
            low, top, deep = np.minimum(low, 0.0), np.maximum(top, (wide, high)), max(deep, old["deep"])
        size = top - low
        pixel = max(radius / 4, float(size.max()) / _MOST)
        if old is not None:
            pixel = max(min(pixel, old["pixel"]), float(size.max()) / _MOST)
        if pixel > radius / 1.6:
            continue
        pixels = [int(np.clip(np.ceil(v / pixel / 4) * 4, 32, _MOST)) for v in size]
        rows = np.eye(4)[:3]
        for i, along in enumerate((right, up)):
            rows[i, :3], rows[i, 3] = along / size[i], -((zero @ along) + low[i]) / size[i]
        rows[2, :3], rows[2, 3] = out, -(zero @ out)
        return {"rows": (rows @ matrix).tolist(), "size": size.tolist(), "pixels": pixels, "pixel": pixel, "deep": deep}, older
    return None, None


def _lay(obj, places, patch):
    """Write where each corner of the mesh is on a patch. Returns which faces are on it."""
    mesh, rows = obj.data, np.array(patch["rows"])
    points, loops = np.empty(len(mesh.vertices) * 3, np.float32), np.empty(len(mesh.loops), np.int32)
    normals = np.empty(len(mesh.polygons) * 3, np.float32)
    starts, totals = np.empty(len(mesh.polygons), np.int32), np.empty(len(mesh.polygons), np.int32)
    mesh.vertices.foreach_get("co", points)
    mesh.loops.foreach_get("vertex_index", loops)
    mesh.polygons.foreach_get("normal", normals)
    mesh.polygons.foreach_get("loop_start", starts)
    mesh.polygons.foreach_get("loop_total", totals)
    turn = np.linalg.inv(np.array(obj.matrix_world, np.float64)[:3, :3])  # Normals go the other way round.
    normals = normals.reshape(-1, 3).astype(np.float64) @ turn
    out = rows[2, :3] @ turn
    facing = normals @ (out / np.linalg.norm(out)) > 0.2 * np.linalg.norm(normals, axis=1)
    there = (points.reshape(-1, 3).astype(np.float64) @ rows[:, :3].T + rows[:, 3])[loops]
    low, top = (step.reduceat(there, starts) for step in (np.minimum, np.maximum))
    on = facing & (low[:, :2] < 1).all(axis=1) & (top[:, :2] > 0).all(axis=1) & (low[:, 2] < patch["deep"]) & (top[:, 2] > -patch["deep"])
    flat = np.where(np.repeat(on, totals)[:, None], there[:, :2], _NOWHERE)
    layer = mesh.uv_layers.get(places) if places else None
    if layer is None:
        kept, shown = mesh.uv_layers.active_index, next((i for i, other in enumerate(mesh.uv_layers) if other.active_render), 0)
        layer = mesh.uv_layers.new(name="Fine paint", do_init=False)
        if layer is None:
            raise ToolError("{:s} has eight UV maps already, which is the most, so there is no place for fine paint here; remove one with "
                            "mesh.uv_texture_remove, or paint with replace".format(one_line(obj.name)))
        if len(mesh.uv_layers) > 1:
            mesh.uv_layers.active_index = kept
            mesh.uv_layers[shown].active_render = True
    layer.uv.foreach_set("vector", flat.astype(np.float32).ravel())
    return layer.name, on


def _moved(pixels, old, patch):
    """What was painted on an older patch, on a new one that takes it in."""
    wide, high = patch["pixels"]
    a, b = np.linalg.solve(np.vstack([np.array(patch["rows"]), (0, 0, 0, 1)]).T, np.vstack([np.array(old["rows"]), (0, 0, 0, 1)]).T).T[:2]
    x, y = (np.arange(wide) + 0.5) / wide, (np.arange(high) + 0.5) / high
    across, along = a[0] * x + a[3], b[1] * y + b[3]
    before = pixels.reshape(old["pixels"][1], old["pixels"][0], 4)
    column, row = np.floor(across * before.shape[1]).astype(int), np.floor(along * before.shape[0]).astype(int)
    inside = (row >= 0) & (row < before.shape[0])
    found = np.zeros((high, wide, 4), np.float32)
    found[inside] = np.where(((column >= 0) & (column < before.shape[1]))[None, :, None], before[row[inside]][:, np.clip(column, 0, before.shape[1] - 1)], 0.0)
    return found.reshape(-1, 4)


# -----------------------------------------------------------------------------
# Where a stroke meets the surface

def _triangles(obj, uv):
    mesh = obj.data
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    if not count:
        raise ToolError("{:s} has no surface".format(one_line(obj.name)))
    corners, loops = np.empty(count * 3, np.int32), np.empty(count * 3, np.int32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    mesh.loop_triangles.foreach_get("loops", loops)
    points = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", points)
    matrix = np.array(obj.matrix_world, np.float64)
    points = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
    if uv is None:
        return points[corners].reshape(-1, 3, 3), None
    flat = np.empty(len(mesh.loops) * 2, np.float32)
    uv.uv.foreach_get("vector", flat)
    return points[corners].reshape(-1, 3, 3), flat.reshape(-1, 2)[loops].reshape(-1, 3, 2).astype(np.float64)


def _flat_size(where):
    """Twice the area of flat triangles."""
    one, other = where[:, 1] - where[:, 0], where[:, 2] - where[:, 0]
    return np.abs(one[:, 0] * other[:, 1] - one[:, 1] * other[:, 0])


def _pixels_of(where, side, clip=False):
    """For flat triangles, the pixels they cover: ``(triangle, x, y, barycentric)`` in portions. With ``clip`` only those in the picture."""
    side = np.broadcast_to(np.array(side), 2)
    spots = where * side - 0.5
    low, top = np.floor(spots.min(axis=1) - 1), np.ceil(spots.max(axis=1) + 1)
    if clip:
        low, top = np.maximum(low, 0), np.minimum(top, side - 1)
    low, span = low.astype(np.int64), np.maximum((top - low).astype(np.int64) + 1, 0)
    owner = np.arange(len(where))
    if (span[:, 0] * span[:, 1]).max(initial=0) > _CHUNK:  # Large ones in bands, or the memory would not do.
        rows = np.maximum(_CHUNK // np.maximum(span[:, 0], 1), 1)
        bands = np.maximum(-(-span[:, 1] // rows), 1)
        owner = np.repeat(owner, bands)
        step = np.arange(len(owner)) - np.repeat(np.cumsum(bands) - bands, bands)
        begin, rest = low[owner, 1] + step * rows[owner], span[owner, 1] - step * rows[owner]
        low, span = np.stack([low[owner, 0], begin], axis=1), np.stack([span[owner, 0], np.minimum(rows[owner], rest)], axis=1)
        spots = spots[owner]
    size = span[:, 0] * span[:, 1]
    a, b, c = spots[:, 0], spots[:, 1], spots[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    longest = np.sqrt(np.max(np.stack([((q - p) ** 2).sum(axis=1) for p, q in ((a, b), (b, c), (c, a))]), axis=0))
    usable = np.flatnonzero((np.abs(area) > 1e-9) & (size > 0))
    begin = 0
    while begin < len(usable):
        ends = np.cumsum(size[usable[begin:]])
        take = max(int(np.searchsorted(ends, _CHUNK, side='right')), 1)
        some = usable[begin:begin + take]
        begin += take
        which = np.repeat(some, size[some])
        step = np.arange(len(which)) - np.repeat(np.cumsum(size[some]) - size[some], size[some])
        x = low[which, 0] + step % span[which, 0]
        y = low[which, 1] + step // span[which, 0]
        first = ((b[which, 0] - x) * (c[which, 1] - y) - (c[which, 0] - x) * (b[which, 1] - y)) / area[which]
        second = ((c[which, 0] - x) * (a[which, 1] - y) - (a[which, 0] - x) * (c[which, 1] - y)) / area[which]
        third = 1.0 - first - second
        # A pixel and a half over the edge, so that no seam shows.
        over = -1.5 * longest[which] / np.abs(area[which])
        inside = (first >= over) & (second >= over) & (third >= over)
        yield owner[which[inside]], x[inside] % side[0], y[inside] % side[1], np.stack([first, second, third], axis=1)[inside]


def _distance(points, line):
    """How far each point is from a line through ``line``, and the piece of it that is nearest."""
    nearest, piece = np.full(len(points), np.inf), np.zeros(len(points), np.int64)
    pieces = [(line[0], line[0])] if len(line) == 1 else list(zip(line[:-1], line[1:]))
    for index, (start, end) in enumerate(pieces):
        along = end - start
        length = float(along @ along)
        share = np.clip((points - start) @ along / length, 0.0, 1.0) if length > 0 else np.zeros(len(points))
        away = np.linalg.norm(points - (start + share[:, None] * along), axis=1)
        closer = away < nearest
        nearest[closer], piece[closer] = away[closer], index
    return nearest, piece


def paint(args):
    """The tool ``paint``."""
    obj = find_mesh(args["name"])
    color = np.array(materials.hex_color(args["color"])[:3])
    # The picture holds what a hex code writes; nodes take it as linear light by themselves.
    color = np.where(color <= 0.0031308, color * 12.92, 1.055 * np.maximum(color, 1e-9) ** (1 / 2.4) - 0.055)
    strokes, everywhere = args.get("strokes") or [], bool(args.get("fill"))
    if not strokes and not everywhere:
        raise ToolError("give strokes, or fill true for the whole surface")
    radius = args["width"] / 2 if "width" in args else args.get("radius", 0.0)
    if strokes and not radius > 0:
        raise ToolError("give width, the full width of the stroke in metres")
    strength, soft = min(max(args.get("strength", 1.0), 0.0), 1.0), min(max(args.get("softness", 0.2), 0.0), 1.0)
    erase = bool(args.get("erase"))
    stages.set_mode('OBJECT')
    bpy.context.view_layer.update()
    layers = _painted(obj)
    image, places, _none = next((row for row in reversed(layers) if row[2] is None), (None, None, None))
    patches = [row for row in layers if row[2] is not None]
    corners, where = _triangles(obj, obj.data.uv_layers[places] if places else None)
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    size = np.linalg.norm(normal, axis=1)
    if places and size[_flat_size(where) <= 1e-12].sum() > size.sum() * 1e-3:
        image = places = None  # Its form was changed since, and the new parts have no place on that picture. A new layer goes on top.
    normal = normal / np.maximum(size, 1e-20)[:, None]

    extent = (corners.reshape(-1, 3).max(axis=0) - corners.reshape(-1, 3).min(axis=0)).max()
    lines = []
    if strokes:
        tree = BVHTree.FromPolygons(corners.reshape(-1, 3).tolist(), np.arange(len(corners) * 3).reshape(-1, 3).tolist())
        for number, stroke in enumerate(strokes, 1):
            line, faces = np.array(stroke["points"], np.float64), []
            if not len(line):
                raise ToolError("stroke {:d} has no points".format(number))
            for point in line:
                spot, _normal, face, away = tree.find_nearest(point.tolist())
                if spot is None or away > max(radius * 2, min(2e-3, extent * 0.02)):
                    raise ToolError("stroke {:d}: the point {!s} is {:.4g} m away from the surface of {:s}; read_mesh with points gives places "
                                    "on it".format(number, rounded(point.tolist()), away or 0.0, one_line(obj.name)))
                faces.append(normal[face])
                point[:] = spot
            for axis in args.get("symmetry") or [""]:
                lines.append((line, np.array(faces)))
                if axis:
                    flip = np.ones(3)
                    flip["XYZ".index(axis)] = -1
                    matrix = np.array(obj.matrix_world)
                    back = np.linalg.inv(matrix)
                    own = (line @ back[:3, :3].T + back[:3, 3]) * flip
                    faces_own = np.array(faces) @ matrix[:3, :3] * flip
                    turned = faces_own @ back[:3, :3]
                    lines.append((own @ matrix[:3, :3].T + matrix[:3, 3],
                                  turned / np.maximum(np.linalg.norm(turned, axis=1), 1e-20)[:, None]))

    replace = bool(args.get("replace"))
    if patches and (replace or everywhere and strength > 0.999):  # Nothing of them would be left to see.
        for row in patches:
            _unlay(obj, *row[:2])
        patches = []
    # What one picture for all of it can show at the best. Where that is too coarse for a stroke, it gets a patch.
    laid_out = float(_flat_size(where).sum()) / 2 if places else 0.6
    coarsest = float(np.sqrt(size.sum() / 2 / max(laid_out, 1e-6)))  # Metres along the whole side of the picture.
    fine, most = None, _MOST
    if strokes and not everywhere and not erase and radius < 2 * coarsest / _MOST:
        fine, older = _frame_of(obj, lines, radius, patches)
        if fine is None:
            most = room.side()

    middle = corners.mean(axis=1)
    reach = np.linalg.norm(corners - middle[:, None], axis=2).max(axis=1)

    def put(places, where, sides, pixels, clip=False, some=None, beneath_too=False):
        """
        Paint on one picture. Returns the square metres that were painted, or None if nothing of it is touched. If what lies beneath is
        painted as well (``beneath_too``), this one only takes on the colour where it has paint: both together would count twice.
        """
        count = sides[0] * sides[1]
        amount, worth = np.zeros(count, np.float32), np.zeros(count, np.float32)
        metres = size / np.maximum(_flat_size(where) * count, 1e-12)  # Square metres in a pixel of each triangle.

        def cover(some, share_of):
            for which, x, y, weights in _pixels_of(where[some], sides, clip):
                which = some[which]
                real = weights.min(axis=1) > -1e-6  # What reaches over the edges is not there on the surface.
                worth[(y * sides[0] + x)[real]] = metres[which[real]]
                share = share_of(which, np.einsum('ij,ijk->ik', weights, corners[which]))
                np.maximum.at(amount, y * sides[0] + x, share.astype(np.float32))

        usable = np.ones(len(corners), bool) if some is None else some
        if everywhere:
            cover(np.flatnonzero(usable), lambda which, _points: np.ones(len(which)))
        for line, faces in lines:
            near = np.flatnonzero(usable & (_distance(middle, line)[0] <= reach + radius))

            def share_of(which, points, line=line, faces=faces):
                away, piece = _distance(points, line)
                share = np.clip((radius - away) / max(radius * soft, 1e-9), 0.0, 1.0)
                share = share * share * (3 - 2 * share)
                # Not through to the other side of something thin.
                return np.where((normal[which] * faces[piece]).sum(axis=1) > -0.2, share, 0.0)
            cover(near, share_of)
        amount *= strength
        touched = np.flatnonzero(amount > 0)
        if not len(touched):
            return None
        share, old = amount[touched, None], pixels[touched, 3:4]
        if erase:
            pixels[touched, 3:4] = old * (1 - share)
        elif beneath_too:
            pixels[touched, :3] = color * share + pixels[touched, :3] * (1 - share)
        else:
            alpha = share + old * (1 - share)
            pixels[touched, :3] = (color * share + pixels[touched, :3] * old * (1 - share)) / np.maximum(alpha, 1e-6)
            pixels[touched, 3:4] = alpha
        return float((amount[touched].astype(np.float64) * worth[touched]).sum())

    def on_patch(name, patch, pixels, **more):
        """The same on a patch. Returns its UV map and what was painted."""
        name, on = _lay(obj, name, patch)
        obj.data.calc_loop_triangles()
        belongs = np.empty(len(obj.data.loop_triangles), np.int32)
        obj.data.loop_triangles.foreach_get("polygon_index", belongs)
        rows = np.array(patch["rows"]) @ np.linalg.inv(np.array(obj.matrix_world, np.float64))
        flat = corners @ rows[:2, :3].T + rows[:2, 3]
        return name, put(name, flat, patch["pixels"], pixels, clip=True, some=on[belongs], **more)

    def read(image):
        pixels = np.empty(image.size[0] * image.size[1] * 4, np.float32)
        image.pixels.foreach_get(pixels)
        return pixels.reshape(-1, 4)

    def keep(image, sides, pixels):
        """Undo does not keep the colours of a picture, only which picture it is and what is packed in it. So there is a new one each time."""
        fresh, name = _new_picture(image.name, *sides), image.name
        fresh.pixels.foreach_set(pixels.ravel())
        fresh.update()
        fresh.pack()
        image.user_remap(fresh)
        bpy.data.images.remove(image)
        fresh.name = name

    said, earlier, painted, finest, covered = "", False, None, 0.0, 0.0
    if fine is not None:
        # What lies under the new paint is hidden by it; what lies over it takes on its colour.
        patches = patches[next(i for i, row in enumerate(patches) if row is older) + 1:] if older is not None else []
        wide, high = fine["pixels"]
        if older is None:
            picture_, name, pixels = _new_picture(one_line(obj.name) + " fine paint", 8), None, np.zeros((wide * high, 4), np.float32)
        else:
            picture_, name, _old = older
            pixels, earlier = _moved(read(picture_), older[2], fine), True
        name, painted = on_patch(name, fine, pixels)
        _layer(obj, picture_, name, fine)
        keep(picture_, (wide, high), pixels)
        finest = fine["pixel"]
        covered = float(pixels[:, 3].sum()) * finest * finest
        said = ". The paint for the whole of it would be too coarse for this, so it is on a sharp picture of its own there, {:.3g} by {:.3g} m, where one pixel is {:s} m".format(
            *fine["size"], figure(finest))
        if painted is None:
            _unlay(obj, next(row[0] for row in _painted(obj) if row[1] == name), name)
    for picture_, name, patch in patches:
        if strokes and radius < patch["pixel"]:
            continue  # It would only become a row of dots there.
        pixels = read(picture_)
        _name, there = on_patch(name, patch, pixels, beneath_too=True)
        if there is not None:
            keep(picture_, patch["pixels"], pixels)
            painted = max(painted or 0.0, there)
            earlier = True
    if fine is None:
        if not places:
            places = _flat(obj, "Paint")
            corners, where = _triangles(obj, obj.data.uv_layers[places])
        # A stroke is eight pixels wide at least, if the picture may be that large.
        used = max(float(_flat_size(where).sum()) / 2, 1e-6)
        wanted = np.sqrt(size.sum() / 2 / used) / (radius / 4) if strokes else _LEAST
        side = int(min(max(2 ** int(np.ceil(np.log2(max(wanted, 1.0)))), _LEAST), most))
        if image is None:
            image = _new_picture(one_line(obj.name) + " paint", 8)
            pixels = np.zeros((side * side, 4), np.float32)
        else:
            old = image.size[0]
            pixels = read(image)
            if old < side:  # Finer now than before: what is there is kept.
                pixels = pixels.reshape(old, old, 4).repeat(side // old, axis=0).repeat(side // old, axis=1)
            side = max(side, old)
            pixels = pixels.reshape(-1, 4)
        _layer(obj, image, places)
        if replace:
            pixels[:] = 0.0
        earlier = earlier or bool((pixels[::7, 3] > 0.02).any())
        there = put(places, where, (side, side), pixels)
        finest = float(np.sqrt(size.sum() / 2 / max(_flat_size(where).sum() / 2 * side * side, 1e-9)))
        if there is not None:
            keep(image, (side, side), pixels)
            painted = there
            covered = float(pixels[:, 3].sum()) * finest * finest
    if painted is None:
        if strokes and radius < finest:
            raise ToolError("{:s} is so large that one pixel of its paint is {:s} m, and these strokes are {:s} m wide and reach too far for a sharp "
                            "picture of their own. Paint fewer of them at a time, those that are near each other and on one side".format(
                                one_line(obj.name), figure(finest), figure(radius * 2)))
        raise ToolError("nothing of the surface is within the radius of these strokes")
    obj.data.update()

    # What it came to, on the surface and not on the picture.
    text = "{:s} {:s}: about {:.4g} square metres in {:s}".format(
        "took paint off" if erase else "painted", one_line(obj.name), painted, args["color"])
    if strokes:
        text += ", {:d} stroke{:s} {:g} m wide".format(len(lines), "" if len(lines) == 1 else "s", radius * 2)
        if radius < finest * 1.5:
            text += ". WARNING: one pixel of the paint is {:.4g} m here, so this is finer than it can show. Paint fewer strokes at a time, those that " \
                "are near each other and on one side: then they get a sharp picture of their own".format(finest)
    text += said
    others = sum(other.data is obj.data for other in bpy.data.objects) - 1
    if others:
        text += ". {:d} other object{:s} its shape and {:s} painted too; object.make_single_user would separate them".format(
            others, " shares" if others == 1 else "s share", "is" if others == 1 else "are")
    if earlier and not erase:
        text += ". The paint from before is still there under and beside it; all paint together covers {:.4g} square metres{:s}. If this was meant " \
            "to take its place, paint again with replace".format(covered, " on that picture" if fine is not None or patches else "")
    return text


# -----------------------------------------------------------------------------
# Lines in space

def draw(args):
    """The tool ``draw``: strokes with grease pencil, in metres, also one drawing for each frame."""
    name = args.get("name") or "Drawing"
    obj = bpy.context.scene.objects.get(name)
    if obj is not None and obj.type != 'GREASEPENCIL':
        raise ToolError("{:s} is not a drawing; give another name".format(one_line(name)))
    strokes = args["strokes"]
    if not strokes or any(len(stroke["points"]) < 2 for stroke in strokes):
        raise ToolError("give strokes with at least two points each")
    radius = args["width"] / 2 if "width" in args else args.get("radius", 0.005)
    if not radius > 0:
        raise ToolError("width must be more than zero, in metres")
    line = materials.hex_color(args["color"])
    fill = materials.hex_color(args["fill_color"]) if args.get("fill_color") else None
    if obj is None:
        obj = bpy.data.objects.new(name, bpy.data.grease_pencils.new(name))
        bpy.context.scene.collection.objects.link(obj)
    data = obj.data
    wanted = "{:s} {:s}{:s}".format(one_line(name), args["color"].upper(), " " + args["fill_color"].upper() if fill else "")
    slot = next((i for i, m in enumerate(data.materials) if m is not None and m.name.split(".")[0] == wanted), None)
    if slot is None:
        material = bpy.data.materials.new(wanted)
        bpy.data.materials.create_gpencil_data(material)
        style = material.grease_pencil
        style.color, style.show_stroke, style.show_fill = (*line[:3], 1.0), True, fill is not None
        if fill:
            style.fill_color = (*fill[:3], 1.0)
        data.materials.append(material)
        slot = len(data.materials) - 1
    label = args.get("layer") or "Lines"
    layer = next((item for item in data.layers if item.name == label), None) or data.layers.new(label)
    number = int(args.get("frame", bpy.context.scene.frame_start))
    frame = next((item for item in layer.frames if item.frame_number == number), None) or layer.frames.new(number)
    drawing = frame.drawing
    if args.get("replace"):
        drawing.remove_strokes()
    first = len(drawing.strokes)
    drawing.add_strokes([len(stroke["points"]) for stroke in strokes])
    back = obj.matrix_world.inverted()
    length = 0.0
    from mathutils import Vector
    for index, stroke in enumerate(strokes):
        made = drawing.strokes[first + index]
        made.material_index, made.cyclic = slot, bool(stroke.get("closed"))
        points = [Vector(point) for point in stroke["points"]]
        length += sum((b - a).length for a, b in zip(points, points[1:]))
        for point, spot in zip(made.points, points):
            point.position, point.radius, point.opacity = back @ spot, radius, 1.0
    data.update_tag()
    return "drew {:d} stroke{:s} in {:s}, layer {:s}, frame {:d}: {:.4g} m long in all, {:g} m wide. The drawing has {:d} strokes there now".format(
        len(strokes), "" if len(strokes) == 1 else "s", one_line(obj.name), one_line(label), number, length, radius * 2, len(drawing.strokes))
