# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Close pictures of one place: with it marked, and before and after a change to it.

A picture of a whole figure does not show a crease of two centimetres. These are taken as close as the place is small, from where
its surface faces and from the side of that, so that what is sunk or raised casts its shade.
"""

import contextlib
import os

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import pointing, views

_SIDE = 440  # Pixels of each picture.
_TINT = "aratasi_marked"
_SEEN_AS_ONE = 0.4  # A change to more of the thing than this share of it is seen well enough from far.


def _directions(normals, chosen):
    """From where the place faces, and the same from well to one side."""
    facing = Vector(normals[chosen].mean(axis=0))
    if facing.length < 0.2:
        facing = Vector((0, -1, 0))
    facing.normalize()
    turn = Matrix.Rotation(0.9, 3, 'Z') if abs(facing.z) < 0.9 else Matrix.Rotation(0.9, 3, 'X')
    return facing, (turn @ facing).normalized()


def _frame(points, chosen, least):
    picked = points[chosen]
    low, high = picked.min(axis=0), picked.max(axis=0)
    return Vector((low + high) / 2), max(float(np.linalg.norm(high - low)) * 1.7, least)


@contextlib.contextmanager
def _alone(obj):
    """Nothing is in the way of the place that is looked at: hair, clothes and the other eye of a figure are left out."""
    hidden = [other for other in bpy.context.scene.objects
              if other != obj and other.type in views._SEEN and not other.hide_render and not (other.parent == obj and "eye" in other.name.lower())]
    try:
        for other in hidden:
            other.hide_render = True
        yield
    finally:
        for other in hidden:
            other.hide_render = False


def _take(obj, centre, span, directions, *, colors=False, real=False):
    """One picture for each direction, as rows of pixels."""
    found = []
    size = max(obj.dimensions.length, 0.1)
    with _alone(obj), views._kept() as camera:
        scene = bpy.context.scene
        shading = scene.display.shading
        shading.light, shading.show_cavity, shading.cavity_type = 'STUDIO', True, 'BOTH'
        shading.color_type = 'VERTEX' if colors else 'MATERIAL'
        for i, direction in enumerate(directions):
            views._aim(camera, direction, centre, span, size)
            path = os.path.join(bpy.app.tempdir, "assistant_close_{:d}.png".format(i))
            if real:
                with views._even_light() as lamp:
                    # Less light from all round and more from low on one side, so that a shallow line casts its shade.
                    for node in scene.world.node_tree.nodes:
                        if node.type == 'BACKGROUND':
                            node.inputs["Strength"].default_value = 0.2
                    lamp.data.energy = 3.4
                    bpy.context.view_layer.update()
                    lamp.matrix_world = camera.matrix_world @ Matrix.Rotation(-0.6, 4, 'X') @ Matrix.Rotation(-0.95, 4, 'Y')
                    path = views._taken(path, 'BLENDER_EEVEE', _SIDE, _SIDE)
            else:
                path = views._taken(path, 'BLENDER_WORKBENCH', _SIDE, _SIDE)
            found.append(views.pixels(path))
    return found


def _sheet(rows):
    """Pictures in rows, with a white line between."""
    gap = 6
    high = len(rows) * _SIDE + (len(rows) - 1) * gap
    wide = len(rows[0]) * _SIDE + (len(rows[0]) - 1) * gap
    whole = np.ones((high, wide, 4), np.float32)
    for r, row in enumerate(rows):
        for c, picture in enumerate(row):
            top, left = r * (_SIDE + gap), c * (_SIDE + gap)
            whole[top:top + _SIDE, left:left + _SIDE] = picture
    whole[:, :, 3] = 1
    return views.encoded(whole, "assistant_close.png")


def marked(obj, chosen):
    """The chosen points in red, from where they face and from the side, as base64 PNG, or None where it cannot be drawn."""
    if not isinstance(obj.data, bpy.types.Mesh) or not chosen.any():
        return None
    points, normals = pointing.shape(obj)
    centre, span = _frame(points, chosen, obj.dimensions.length * 0.03)
    mesh = obj.data
    colors = np.tile(np.array((0.55, 0.55, 0.57, 1.0), np.float32), (len(mesh.vertices), 1))
    colors[chosen] = (0.85, 0.10, 0.08, 1.0)
    before = mesh.color_attributes.active_color.name if mesh.color_attributes.active_color else ""
    layer = mesh.color_attributes.new(_TINT, 'FLOAT_COLOR', 'POINT')
    name = layer.name
    try:
        mesh.color_attributes[name].data.foreach_set("color", colors.ravel())
        mesh.color_attributes.active_color = mesh.color_attributes[name]
        mesh.color_attributes.render_color_index = mesh.color_attributes.active_color_index
        mesh.update()
        return _sheet([_take(obj, centre, span, _directions(normals, chosen), colors=True)])
    except (RuntimeError, KeyError) as ex:
        print("aratasi: no picture of the mark:", ex)
        return None
    finally:
        mesh.color_attributes.remove(mesh.color_attributes[name])
        if before:
            mesh.color_attributes.active_color = mesh.color_attributes[before]
        mesh.update()


# -----------------------------------------------------------------------------
# Before and after

def _points(mesh):
    found = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get("co", found)
    return found.reshape(-1, 3)


def _softened(mesh):
    layer = mesh.attributes.get("aratasi_soften")
    if layer is None:
        return None
    found = np.empty(len(mesh.vertices), np.float32)
    layer.data.foreach_get("value", found)
    return found


def _put(mesh, points):
    """The points of a mesh where they are given, expressions and all."""
    if mesh.shape_keys is not None:
        change = points - _points(mesh)
        for key in mesh.shape_keys.key_blocks:
            kept = np.empty(len(mesh.vertices) * 3, np.float32)
            key.data.foreach_get("co", kept)
            key.data.foreach_set("co", (kept.reshape(-1, 3) + change).ravel())
    mesh.vertices.foreach_set("co", points.ravel())
    mesh.update()


def watch(names):
    """Note how these meshes are, before a tool changes them."""
    found = {}
    for name in names:
        obj = bpy.context.scene.objects.get(name) if isinstance(name, str) else None
        if obj is not None and obj.type == 'MESH' and 3 <= len(obj.data.vertices) <= 600_000:
            found[obj.name] = _points(obj.data).copy(), _softened(obj.data)
    return found


def changed(state):
    """
    ``(words, base64 PNG)`` of the one place that was changed, before and after from two sides, or None if nothing was, or so
    much that a picture of the whole thing says more.
    """
    for name, (points, soft) in state.items():
        obj = bpy.context.scene.objects.get(name)
        if obj is None or obj.type != 'MESH' or len(obj.data.vertices) != len(points):
            continue
        mesh = obj.data
        now, soft_now = _points(mesh), _softened(mesh)
        moved = np.linalg.norm(now - points, axis=1) > max(1e-6, 2e-5 * obj.dimensions.length / max(max(abs(s) for s in obj.scale), 1e-6))
        if soft_now is not None:
            moved |= np.abs(soft_now - (soft if soft is not None else 0.0)) > 0.05
        if moved.sum() < 3:
            continue
        world, normals = pointing.shape(obj)
        extent = float(np.linalg.norm(np.ptp(world[moved], axis=0)))
        if extent > _SEEN_AS_ONE * float(np.linalg.norm(np.ptp(world, axis=0))):
            continue
        centre, span = _frame(world, moved, obj.dimensions.length * 0.03)
        directions = _directions(normals, moved)
        real = any(slot.material is not None and slot.material.use_nodes and any(n.type in {'BUMP', 'NORMAL_MAP'} for n in slot.material.node_tree.nodes)
                   for slot in obj.material_slots)
        after = _take(obj, centre, span, directions, real=real)
        layer = mesh.attributes.get("aratasi_soften")
        try:
            _put(mesh, points)
            if layer is not None:
                mesh.attributes["aratasi_soften"].data.foreach_set("value", soft if soft is not None else np.zeros(len(mesh.vertices), np.float32))
                mesh.update()
            before = _take(obj, centre, span, directions, real=real)
        finally:
            _put(mesh, now)
            if layer is not None:
                mesh.attributes["aratasi_soften"].data.foreach_set("value", soft_now)
                mesh.update()
        moves = np.linalg.norm(now - points, axis=1) * max(abs(s) for s in obj.scale)
        return ("PICTURE of what changed on {:s}, {:.0f} mm across each: top row before, bottom row after, each from where the surface faces and from its "
                "side. {:d} points moved, the furthest {:.2f} mm. Judge whether the change is the one that was meant: if not, undo and do it otherwise.").format(
                    obj.name, span * 1000, int(moved.sum()), float(moves.max()) * 1000), _sheet([before, after])
    return None
