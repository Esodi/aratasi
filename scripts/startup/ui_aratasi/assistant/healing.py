# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Taking away what sticks out or lies in: a crease, a wrinkle, a scratch, a dent.

The surface of the region is worked out again from what is round it, as the smoothest one that goes on from there without a
break (it solves for the least bending, not for the least area, so that a cheek stays round). Only its height changes, not where
its points are along it, so that pictures on it stay where they are. How far the region is from that surface is also how uneven it
is, in millimetres, which is what tells whether a crease is gone.
"""

import bpy
import numpy as np

from .base import one_line

_ROUNDS = 1200
_SOFTEN = "aratasi_soften"  # On the points: how much of the fine relief of the material is taken away there.


def _arrays(obj):
    mesh, matrix = obj.data, np.array(obj.matrix_world)
    count = len(mesh.vertices)
    co, normals = np.empty(count * 3, np.float32), np.empty(count * 3, np.float32)
    mesh.vertices.foreach_get("co", co)
    mesh.vertex_normals.foreach_get("vector", normals)
    edges = np.empty(len(mesh.edges) * 2, np.int32)
    mesh.edges.foreach_get("vertices", edges)
    co = co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
    normals = normals.reshape(-1, 3) @ np.linalg.inv(matrix[:3, :3])
    return co, normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12), edges.reshape(-1, 2)


def faired(obj, chosen):
    """
    How the chosen points would move to make their surface even: ``(numbers of the points, where they are in the world, their
    movements there, the height of each movement over the surface)``.
    """
    co, _normals, edges = _arrays(obj)
    inside = np.flatnonzero(chosen)
    both = np.concatenate((edges, edges[:, ::-1]))
    # Where the surface's bending is counted: at the region and one ring about it.
    rows = chosen.copy()
    rows[both[:, 1][chosen[both[:, 0]]]] = True
    used = both[rows[both[:, 0]]]
    involved = rows.copy()
    involved[used[:, 1]] = True
    order = np.flatnonzero(involved)
    local = np.full(len(co), -1)
    local[order] = np.arange(len(order))
    row_of = np.full(len(co), -1)
    row_numbers = np.flatnonzero(rows)
    row_of[row_numbers] = np.arange(len(row_numbers))
    source, target = row_of[used[:, 0]], local[used[:, 1]]
    degree = np.maximum(np.bincount(source, minlength=len(row_numbers)), 1).astype(float)
    centre, free = local[row_numbers], local[inside]
    n, m = len(order), len(row_numbers)

    def bend(x):
        total = np.stack([np.bincount(source, weights=x[target, axis], minlength=m) for axis in range(3)], axis=1)
        return x[centre] - total / degree[:, None]

    def back(r):
        found = np.zeros((n, 3))
        found[centre] += r
        share = r / degree[:, None]
        for axis in range(3):
            found[:, axis] -= np.bincount(target, weights=share[source, axis], minlength=n)
        return found

    def applied(p):
        full = np.zeros((n, 3))
        full[free] = p
        return back(bend(full))[free]

    start = co[order] - co[inside].mean(axis=0)  # About its own middle, for the sake of the sums.
    weight = np.zeros(n)
    weight[centre] = 1.0
    weight += np.bincount(target, weights=(1.0 / degree ** 2)[source], minlength=n)
    precondition = 1.0 / np.maximum(weight[free], 1e-9)[:, None]
    x = start[free].copy()
    residual = -back(bend(start))[free]
    step = residual * precondition
    direction = step.copy()
    size = float((residual * step).sum())
    first = size
    for _ in range(_ROUNDS):
        if size <= first * 1e-10 or size < 1e-18:
            break
        product = applied(direction)
        length = size / max(float((direction * product).sum()), 1e-30)
        x += direction * length
        residual -= product * length
        step = residual * precondition
        new = float((residual * step).sum())
        direction = step + direction * (new / size)
        size = new
    move = x - start[free]
    # Only in height, over the even surface, not over the crease: along it the points stay where they are.
    even = co.copy()
    even[inside] += move
    facing = _normals_of(obj, even)[inside]
    height = (move * facing).sum(axis=1)
    return inside, co[inside], facing * height[:, None], height


def _normals_of(obj, world):
    """Which way each point of the mesh would face if the points were where given, in the world."""
    matrix = np.array(obj.matrix_world)
    local = (world - matrix[:3, 3]) @ np.linalg.inv(matrix[:3, :3]).T
    mesh = obj.data.copy()
    try:
        if mesh.shape_keys is not None:
            mesh.shape_keys.key_blocks[0].data.foreach_set("co", local.astype(np.float32).ravel())
        mesh.vertices.foreach_set("co", local.astype(np.float32).ravel())
        mesh.update()
        found = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertex_normals.foreach_get("vector", found)
    finally:
        bpy.data.meshes.remove(mesh)
    normals = found.reshape(-1, 3) @ np.linalg.inv(matrix[:3, :3])
    return normals / np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)


def unevenness(obj, chosen):
    """``(the most, on the whole)`` in metres that the region is off an even surface."""
    height = faired(obj, chosen)[3]
    if not len(height):
        return 0.0, 0.0
    return float(np.percentile(np.abs(height), 99)), float(np.sqrt((height ** 2).mean()))


def measured(obj, chosen):
    if not isinstance(obj.data, bpy.types.Mesh) or not obj.data.edges or chosen.sum() > 120_000:
        return "not measured"
    most, usual = unevenness(obj, chosen)
    return "{:.2f} mm at most, {:.3f} mm on the whole".format(most * 1000, usual * 1000)


# -----------------------------------------------------------------------------
# The fine relief of the material, which is not in the shape

def soften_relief(obj, chosen, amount=1.0):
    """
    Take the fine relief of the object's materials (the lines and pores that are drawn, not modelled) away where the points are
    chosen, softly at the edge. Returns the names of the materials that have such relief.
    """
    materials = [slot.material for slot in obj.material_slots if slot.material is not None and slot.material.use_nodes]
    having = [m for m in materials if any(n.type in {'BUMP', 'NORMAL_MAP'} for n in m.node_tree.nodes)]
    if not having:
        return []
    mesh = obj.data
    edges = np.empty(len(mesh.edges) * 2, np.int32)
    mesh.edges.foreach_get("vertices", edges)
    edges = edges.reshape(-1, 2)
    both = np.concatenate((edges, edges[:, ::-1]))
    soft = chosen.astype(float)
    for _ in range(6):  # A border that is not seen.
        total = np.bincount(both[:, 0], weights=soft[both[:, 1]], minlength=len(soft))
        soft = np.maximum(soft * chosen, total / np.maximum(np.bincount(both[:, 0], minlength=len(soft)), 1))
    layer = mesh.attributes.get(_SOFTEN) or mesh.attributes.new(_SOFTEN, 'FLOAT', 'POINT')
    old = np.empty(len(mesh.vertices), np.float32)
    layer.data.foreach_get("value", old)
    layer.data.foreach_set("value", np.maximum(old, np.clip(soft * amount, 0, 1)).astype(np.float32))
    mesh.update()
    for material in having:
        _heed(material)
    return [one_line(m.name) for m in having]


def _heed(material):
    """Make the material take the marked amounts from the strength of its relief. Once."""
    tree = material.node_tree
    if tree.nodes.get(_SOFTEN) is not None:
        return
    attribute = tree.nodes.new('ShaderNodeAttribute')
    attribute.name = attribute.label = _SOFTEN
    attribute.attribute_name = _SOFTEN
    keep = tree.nodes.new('ShaderNodeMath')
    keep.operation = 'SUBTRACT'
    keep.inputs[0].default_value = 1.0
    tree.links.new(attribute.outputs["Fac"], keep.inputs[1])
    for node in [n for n in tree.nodes if n.type in {'BUMP', 'NORMAL_MAP'}]:
        strength = node.inputs["Strength"]
        times = tree.nodes.new('ShaderNodeMath')
        times.operation = 'MULTIPLY'
        tree.links.new(keep.outputs[0], times.inputs[1])
        if strength.links:
            source = strength.links[0].from_socket
            tree.links.new(source, times.inputs[0])
        else:
            times.inputs[0].default_value = strength.default_value
        tree.links.new(times.outputs[0], strength)
