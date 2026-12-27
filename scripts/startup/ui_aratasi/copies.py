# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
One thing shown at very many places without the weight of as many things: a hundred thousand bricks cost little more
than one. The places are the points of a mesh, with how each copy is turned and how large it is.
"""

import contextlib

import bpy
import numpy
from mathutils import Euler, Matrix, Vector

TAG = "aratasi_copies"
_TURN, _SIZE = "copy_turn", "copy_size"
_known = {}  # What was worked out for a thing, as long as nothing about it changes.


def _group(name, sources, origin):
    """The nodes that put ``sources`` at every point, as they stand around ``origin``."""
    tree = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    tree.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    tree.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    nodes, links = tree.nodes, tree.links
    start, end = nodes.new('NodeGroupInput'), nodes.new('NodeGroupOutput')
    put = nodes.new('GeometryNodeInstanceOnPoints')
    whole = nodes.new('GeometryNodeGeometryToInstance')
    start.location, put.location, end.location, whole.location = (-200, 200), (300, 100), (550, 100), (50, 0)
    for number, source in enumerate(sources):
        info = nodes.new('GeometryNodeObjectInfo')
        info.inputs['Object'].default_value = source
        info.inputs['As Instance'].default_value = True
        place = nodes.new('GeometryNodeTransform')
        at, turn, size = (Matrix.Translation(-origin) @ source.matrix_world).decompose()
        place.inputs['Translation'].default_value = at
        place.inputs['Rotation'].default_value = turn.to_euler()
        place.inputs['Scale'].default_value = size
        info.location, place.location = (-500, -220 * number), (-250, -220 * number)
        links.new(info.outputs['Geometry'], place.inputs['Geometry'])
        links.new(place.outputs['Geometry'], whole.inputs['Geometry'])
    links.new(start.outputs[0], put.inputs['Points'])
    links.new(whole.outputs[0], put.inputs['Instance'])
    for number, (name, socket) in enumerate(((_TURN, 'Rotation'), (_SIZE, 'Scale'))):
        read = nodes.new('GeometryNodeInputNamedAttribute')
        read.data_type = 'FLOAT_VECTOR'
        read.inputs['Name'].default_value = name
        read.location = (50, -200 - 160 * number)
        links.new(next(s for s in read.outputs if s.enabled and s.name == 'Attribute'), put.inputs[socket])
    links.new(put.outputs[0], end.inputs[0])
    return tree


def make(name, sources, places, turns, sizes):
    """One object that shows ``sources`` at each of ``places``. The first source is what stands exactly there."""
    count = len(places)
    middle = numpy.asarray(places, numpy.float64).mean(axis=0)  # Near its own points, numbers are at their most exact.
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(count)
    mesh.vertices.foreach_set("co", (numpy.asarray(places, numpy.float64) - middle).astype(numpy.float32).ravel())
    for key, values in ((_TURN, turns), (_SIZE, numpy.repeat(numpy.asarray(sizes, numpy.float32)[:, None], 3, axis=1))):
        mesh.attributes.new(key, 'FLOAT_VECTOR', 'POINT').data.foreach_set("vector", numpy.asarray(values, numpy.float32).ravel())
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = Vector(middle)
    obj[TAG] = count
    bpy.context.scene.collection.objects.link(obj)
    modifier = obj.modifiers.new("Copies", 'NODES')
    modifier.node_group = _group(name, sources, sources[0].matrix_world.translation.copy())
    return obj


def sources(obj):
    """What a thing made by :func:`make` shows, as ``(object, place, turn, size)``, or nothing."""
    if TAG not in obj or obj.type != 'MESH':
        return []
    tree = next((m.node_group for m in obj.modifiers if m.type == 'NODES' and m.node_group), None)
    found = []
    for node in tree.nodes if tree else ():
        if node.bl_idname == 'GeometryNodeTransform' and node.inputs['Geometry'].is_linked:
            source = node.inputs['Geometry'].links[0].from_node.inputs['Object'].default_value
            if source is not None:
                found.append((source, *(node.inputs[key].default_value for key in ('Translation', 'Rotation', 'Scale'))))
    return found


def shown_by(obj):
    """The things of many copies that ``obj`` is drawn in. Without it, they would be empty."""
    return [other for other in bpy.context.scene.objects if TAG in other and any(shown[0] == obj for shown in sources(other))]


def change(obj, source, done):
    """``source``, one of the things that ``obj`` shows, was changed by the matrix ``done``, seen from itself. Show it like that."""
    tree = next((m.node_group for m in obj.modifiers if m.type == 'NODES' and m.node_group), None)
    for node in tree.nodes if tree else ():
        if node.bl_idname != 'GeometryNodeTransform' or not node.inputs['Geometry'].is_linked or \
                node.inputs['Geometry'].links[0].from_node.inputs['Object'].default_value != source:
            continue
        at, turn, size = (node.inputs[key] for key in ('Translation', 'Rotation', 'Scale'))
        now = Matrix.LocRotScale(Vector(at.default_value), Euler(turn.default_value), Vector(size.default_value)) @ done
        where, angles, scale = now.decompose()
        at.default_value, turn.default_value, size.default_value = where, angles.to_euler(), scale
    obj.update_tag()


@contextlib.contextmanager
def solid(obj):
    """While this lasts, the copies are a real shape, which others can be cut with."""
    tree = next((m.node_group for m in obj.modifiers if m.type == 'NODES' and m.node_group), None) if TAG in obj else None
    end = next((node for node in tree.nodes if node.bl_idname == 'NodeGroupOutput'), None) if tree else None
    if end is None or not end.inputs[0].is_linked:
        yield
        return
    source = end.inputs[0].links[0].from_socket
    real = tree.nodes.new('GeometryNodeRealizeInstances')
    tree.links.new(source, real.inputs[0])
    tree.links.new(real.outputs[0], end.inputs[0])
    try:
        yield
    finally:
        tree.links.new(source, end.inputs[0])
        tree.nodes.remove(real)


def _box(low, high):
    return numpy.array([(x, y, z) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])], numpy.float64)


def reach(obj):
    """The lowest and highest corner in the scene of all copies: the box the program itself keeps leaves out their size."""
    shown = sources(obj)
    if not shown or not len(obj.data.vertices) or _TURN not in obj.data.attributes:
        return None
    count = len(obj.data.vertices)
    if any(key not in obj.data.attributes or len(obj.data.attributes[key].data) != count for key in (_TURN, _SIZE)):
        # While its points are being edited, how the copies are turned cannot be read. Until then it is where it was.
        known = _known.get(obj.name)
        return (known[1].copy(), known[2].copy()) if known else None

    def read(items, name):
        values = numpy.empty(count * 3, numpy.float32)
        items.foreach_get(name, values)
        return values.reshape(-1, 3)

    where, turn = read(obj.data.vertices, "co"), read(obj.data.attributes[_TURN].data, "vector")
    size = read(obj.data.attributes[_SIZE].data, "vector")
    boxes = [(tuple(map(tuple, source.bound_box)), tuple(at), tuple(angles), tuple(scale)) for source, at, angles, scale in shown]
    key = (hash(where.tobytes()), hash(turn.tobytes()), hash(size.tobytes()), hash(tuple(boxes)), hash(tuple(map(tuple, obj.matrix_world))))
    if _known.get(obj.name, (None,))[0] != key:
        low, high = numpy.full(3, numpy.inf), numpy.full(3, -numpy.inf)
        for box, at, angles, scale in boxes:
            matrix = numpy.array(Matrix.LocRotScale(Vector(at), Euler(angles), Vector(scale)))
            corners = numpy.array(box, numpy.float64) @ matrix[:3, :3].T + matrix[:3, 3]
            corners = _box(corners.min(axis=0), corners.max(axis=0))
            low, high = numpy.minimum(low, corners.min(axis=0)), numpy.maximum(high, corners.max(axis=0))
        corners = _box(low, high)
        world = numpy.array(obj.matrix_world, numpy.float64)
        cos, sin = numpy.cos(turn.astype(numpy.float64)), numpy.sin(turn.astype(numpy.float64))
        lowest, highest = numpy.full(3, numpy.inf), numpy.full(3, -numpy.inf)
        for corner in corners:
            x, y, z = (corner * size).T
            y, z = y * cos[:, 0] - z * sin[:, 0], y * sin[:, 0] + z * cos[:, 0]
            x, z = x * cos[:, 1] + z * sin[:, 1], -x * sin[:, 1] + z * cos[:, 1]
            x, y = x * cos[:, 2] - y * sin[:, 2], x * sin[:, 2] + y * cos[:, 2]
            points = (numpy.stack([x, y, z], axis=1) + where) @ world[:3, :3].T + world[:3, 3]
            lowest, highest = numpy.minimum(lowest, points.min(axis=0)), numpy.maximum(highest, points.max(axis=0))
        _known[obj.name] = key, Vector(lowest), Vector(highest)
    _key, low, high = _known[obj.name]
    return low.copy(), high.copy()
