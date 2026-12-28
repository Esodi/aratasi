# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Colour put exactly where it is wanted: strokes on the surface of a mesh, and lines drawn in space.

A stroke is measured on the thing itself and not on the screen, so that its width is right in metres, whichever way
the surface runs, and it needs no window. The paint is a layer of its own over whatever the material was before.
"""

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from .. import materials, stages
from .base import ToolError, figure, find_mesh, one_line, rounded

_LEAST, _MOST = 1024, 4096  # Pixels along a side of the paint layer: as many as the finest stroke needs.
_MARK = "aratasi_paint"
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


def _new_picture(name, side):
    image = bpy.data.images.new(name, side, side, alpha=True)
    image.generated_color = (0.0, 0.0, 0.0, 0.0)
    image.alpha_mode = 'CHANNEL_PACKED'
    return image


def _painted(obj):
    """``(picture, name of the UV map)`` of the topmost layer of paint, or two Nones."""
    found = None, None
    for slot in obj.material_slots:
        for node in slot.material.node_tree.nodes if slot.material and slot.material.node_tree else ():
            if node.get(_MARK) and node.bl_idname == 'ShaderNodeTexImage' and node.image is not None and node[_MARK] in obj.data.uv_layers:
                found = node.image, node[_MARK]  # The newest comes last.
    return found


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


def _layer(obj, image, places):
    """Lay the picture over the colour of every material of ``obj``."""
    found, left = own_materials(obj)
    if left:
        raise ToolError("the material {:s} has no ordinary surface to paint on".format(left[0]))
    for material in found:
        tree = material.node_tree
        if any(node.get(_MARK) == places for node in tree.nodes):
            continue
        surface, color = surface_of(material), beneath(material)["Base Color"]
        picture = tree.nodes.new('ShaderNodeTexImage')
        picture.image, picture.name, picture.label = image, "Paint", "Paint"
        picture[_MARK] = places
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


def _pixels_of(where, side):
    """For flat triangles, the pixels they cover: ``(triangle, x, y, barycentric)`` in portions."""
    spots = where * side - 0.5
    low = np.floor(spots.min(axis=1) - 1).astype(np.int64)
    span = np.ceil(spots.max(axis=1) + 1).astype(np.int64) - low + 1
    size = np.maximum(span[:, 0], 1) * np.maximum(span[:, 1], 1)
    a, b, c = spots[:, 0], spots[:, 1], spots[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1])
    longest = np.sqrt(np.max(np.stack([((q - p) ** 2).sum(axis=1) for p, q in ((a, b), (b, c), (c, a))]), axis=0))
    usable = np.flatnonzero(np.abs(area) > 1e-9)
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
        yield which[inside], x[inside] % side, y[inside] % side, np.stack([first, second, third], axis=1)[inside]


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
    image, places = _painted(obj)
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

    if not places:
        places = _flat(obj, "Paint")
        corners, where = _triangles(obj, obj.data.uv_layers[places])
    # A stroke is eight pixels wide at least, if the picture may be that large.
    used = max(float(_flat_size(where).sum()) / 2, 1e-6)
    wanted = np.sqrt(size.sum() / 2 / used) / (radius / 4) if strokes else _LEAST
    side = int(min(max(2 ** int(np.ceil(np.log2(max(wanted, 1.0)))), _LEAST), _MOST))
    if image is None:
        image = _new_picture(one_line(obj.name) + " paint", 8)
        pixels = np.zeros((side * side, 4), np.float32)
    else:
        old = image.size[0]
        pixels = np.empty(old * old * 4, np.float32)
        image.pixels.foreach_get(pixels)
        if old < side:  # Finer now than before: what is there is kept.
            pixels = pixels.reshape(old, old, 4).repeat(side // old, axis=0).repeat(side // old, axis=1)
        side = max(side, old)
        pixels = pixels.reshape(-1, 4)
    _layer(obj, image, places)
    earlier = bool((pixels[::7, 3] > 0.02).any())
    if args.get("replace"):
        pixels[:], earlier = 0.0, False
    amount, worth = np.zeros(side * side, np.float32), np.zeros(side * side, np.float32)
    metres = size / np.maximum(_flat_size(where) * side * side, 1e-12)  # Square metres in a pixel of each triangle.

    def cover(some, share_of):
        for which, x, y, weights in _pixels_of(where[some], side):
            which = some[which]
            real = weights.min(axis=1) > -1e-6  # What reaches over the edges is not there on the surface.
            worth[(y * side + x)[real]] = metres[which[real]]
            share = share_of(which, np.einsum('ij,ijk->ik', weights, corners[which]))
            np.maximum.at(amount, y * side + x, share.astype(np.float32))

    if everywhere:
        cover(np.arange(len(corners)), lambda which, _points: np.ones(len(which)))
    middle = corners.mean(axis=1)
    reach = np.linalg.norm(corners - middle[:, None], axis=2).max(axis=1)
    for line, faces in lines:
        near = np.flatnonzero(_distance(middle, line)[0] <= reach + radius)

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
        pixel = np.sqrt(size.sum() / 2 / max(_flat_size(where).sum() / 2 * side * side, 1e-9))
        if strokes and radius < pixel:
            raise ToolError("{:s} is so large that one pixel of its paint is {:s} m, and these strokes are {:s} m wide. Make what carries fine "
                            "paint an object of its own, such as a thin panel just over it, or use edit_nodes".format(
                                one_line(obj.name), figure(pixel), figure(radius * 2)))
        raise ToolError("nothing of the surface is within the radius of these strokes")
    share, old = amount[touched, None], pixels[touched, 3:4]
    if erase:
        pixels[touched, 3:4] = old * (1 - share)
    else:
        alpha = share + old * (1 - share)
        pixels[touched, :3] = (color * share + pixels[touched, :3] * old * (1 - share)) / np.maximum(alpha, 1e-6)
        pixels[touched, 3:4] = alpha
    # Undo does not keep the colours of a picture, only which picture it is and what is packed in it. So there is a new one each time.
    fresh, name = _new_picture(image.name, side), image.name
    fresh.pixels.foreach_set(pixels.ravel())
    fresh.update()
    fresh.pack()
    covered = float(pixels[:, 3].sum())
    image.user_remap(fresh)
    bpy.data.images.remove(image)
    fresh.name = name
    obj.data.update()

    # What it came to, on the surface and not on the picture.
    on_picture = _flat_size(where).sum() / 2 * side * side
    painted = float((amount[touched].astype(np.float64) * worth[touched]).sum())
    finest = np.sqrt(size.sum() / 2 / max(on_picture, 1e-9))
    text = "{:s} {:s}: about {:.4g} square metres in {:s}".format(
        "took paint off" if erase else "painted", one_line(obj.name), painted, args["color"])
    if strokes:
        text += ", {:d} stroke{:s} {:g} m wide".format(len(lines), "" if len(lines) == 1 else "s", radius * 2)
        if radius < finest * 1.5:
            text += ". WARNING: one pixel of the paint is {:.4g} m here, so this is finer than it can show. On something this large, make what " \
                "carries fine paint a separate object, or paint it with nodes".format(finest)
    others = sum(other.data is obj.data for other in bpy.data.objects) - 1
    if others:
        text += ". {:d} other object{:s} its shape and {:s} painted too; object.make_single_user would separate them".format(
            others, " shares" if others == 1 else "s share", "is" if others == 1 else "are")
    if earlier and not erase:
        text += ". The paint from before is still there under and beside it; all paint together covers {:.4g} square metres. If this was meant " \
            "to take its place, paint again with replace".format(covered * finest * finest)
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
