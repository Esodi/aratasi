# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Handles on the selected object, all at once and without choosing a tool first: a ring on the
floor turns it, dots on its sides stretch it, a corner resizes it and an arrow lifts it. Moving
needs no handle, the object itself is dragged over the floor.
"""

import math

import bmesh
from bpy_extras import view3d_utils
from mathutils import Matrix, Vector

from .. import lighting
from . import shell, ui, work
from .ui import io

LAMP_ICONS = {'AREA': "panel", 'POINT': "bulb", 'SPOT': "spot", 'SUN': "sun"}

_start = {}


def _away():
    """Whether something other than the scene is in front."""
    from . import home
    return home.shown() or shell.place() != 'SCENE'


def _to_screen(context, point):
    return view3d_utils.location_3d_to_region_2d(context.region, context.region_data, point)


def _on_plane(context, x, y, height):
    """Where the line of sight through a pixel meets the level ``height``."""
    region, region_3d = context.region, context.region_data
    origin = view3d_utils.region_2d_to_origin_3d(region, region_3d, (x, y))
    direction = view3d_utils.region_2d_to_vector_3d(region, region_3d, (x, y))
    if abs(direction.z) < 0.02:
        return None
    distance = (height - origin.z) / direction.z
    return origin + direction * distance if distance > 0 else None


def _along(context, point, axis):
    """How many pixels, and in which direction, one unit along ``axis`` is at ``point``."""
    size = max(context.region_data.view_distance * 0.05, 1e-5)
    a, b = _to_screen(context, point), _to_screen(context, point + axis * size)
    if a is None or b is None:
        return None
    return (b - a) / size


def _end_on(context, point, run):
    """Whether an axis points at the eye: there a small step of the hand would be a very long way along it."""
    aside = _along(context, point, context.region_data.view_rotation @ Vector((1.0, 0.0, 0.0)))
    return run is None or aside is None or run.length < 0.2 * aside.length


def _begin(obj):
    """Remember how things were, once per drag."""
    if not io.dragging or "matrix" in _start:
        pass
    if "matrix" not in _start:
        low, high = work.world_bounds(obj)
        _start.update(matrix=obj.matrix_world.copy(), scale=obj.scale.copy(), low=low, high=high,
                      center=(low + high) / 2, dimensions=obj.dimensions.copy())
    return _start


def _finish(name):
    def release(_context):
        _start.clear()
        io.readout = ""
        ui.undo_step(name)
    return release


def _dot(drawn, id, at, tip, drag, release, *, icon=None, size=11.0):
    p, s = drawn.p, drawn.s
    reach = 26 * s
    hover = drawn.zone(id, at.x - reach / 2, at.y - reach / 2, reach, reach, drag=drag, release=release, tip=tip)
    active = hover or io.pressed == id
    width = (size + (3 if active else 0)) * s
    if icon:
        width = (24 if active else 22) * s
    p.shadow(at.x - width / 2, at.y - width / 2, width, width, width / 2, 5 * s, 0.3, 1.5 * s)
    p.rect(at.x - width / 2, at.y - width / 2, width, width, "accent" if active else "paper", width / 2,
           edge="accent", edge_width=2 * s)
    if icon:
        inner = width * 0.6
        p.icon(icon, at.x - inner / 2, at.y - inner / 2, inner, 'PAPER' if active else 'INK')


def _readout(drawn, at, text):
    p, s = drawn.p, drawn.s
    from . import paint
    width = paint.text_width(text, round(13 * s, 1), True) + 20 * s
    p.layer()
    p.rect(at.x - width / 2, at.y + 20 * s, width, 26 * s, "ink", 13 * s)
    p.text(at.x, at.y + 28.5 * s, text, 13, "paper", bold=True, align='CENTER')


def _scaled(obj, factors, fixed):
    """``obj`` stretched by ``factors`` along its own axes from how it was, with ``fixed`` staying in place."""
    begun = _start
    matrix = begun["matrix"] @ Matrix.Diagonal((*factors, 1.0))
    # Where the fixed point went, and back.
    local = begun["matrix"].inverted() @ fixed
    matrix.translation += fixed - matrix @ local
    obj.matrix_world = matrix


def draw(drawn):
    context = drawn.context
    if _away() or context.mode != 'OBJECT' or shell.stage(context) not in {'MODEL', 'LIGHT', 'ANIMATE'} or io.open or \
            context.region_data.view_perspective == 'CAMERA':
        return
    if any(o.bl_idname.startswith("TRANSFORM_OT") for o in context.window.modal_operators):
        return
    obj = work.selected(context)
    if obj is None or not work.is_thing(obj) or len(context.selected_objects) != 1 or obj.library is not None:
        return
    p, s = drawn.p, drawn.s
    low, high = work.world_bounds(obj)
    center = (low + high) / 2
    matrix = obj.matrix_world
    half = max((high - low).xy.length / 2, 1e-5)
    if not io.pressed or not io.pressed.startswith("handle."):
        _start.clear()

    # The ring on the floor.
    reach = half * 1.14
    floor = Vector((center.x, center.y, low.z))
    points = [_to_screen(context, floor + Vector((math.cos(a), math.sin(a), 0.0)) * reach)
              for a in [math.tau * i / 48 for i in range(48)]]
    if all(point is not None for point in points):
        busy = io.pressed == "handle.turn"
        p.line(points, (2.6 if busy else 1.6) * s, "accent", alpha=0.95 if busy else 0.45, closed=True)

        eye = context.region_data.view_matrix.inverted().to_quaternion() @ Vector((0.0, 0.0, 1.0))
        base = math.atan2(eye.y, eye.x) - 0.62
        turned = _start.get("turned", 0.0) if busy else 0.0
        knob = _to_screen(context, floor + Vector((math.cos(base + turned), math.sin(base + turned), 0.0)) * reach)

        def turn(context, _value, _dx, _dy, event):
            begun = _begin(obj)
            x, y = getattr(event, "mouse_region_x", None), getattr(event, "mouse_region_y", None)
            pivot = Vector((begun["center"].x, begun["center"].y, begun["low"].z))
            angle = 0.0
            if x is not None:
                hit = _on_plane(context, x, y, pivot.z)
                if hit is not None:
                    now = math.atan2(hit.y - pivot.y, hit.x - pivot.x)
                    angle = now - begun.setdefault("from", now)
                    angle = (angle + math.pi) % math.tau - math.pi
            degrees = math.degrees(angle)
            if event.ctrl:
                degrees = round(degrees / 15) * 15
            elif abs(degrees - round(degrees / 45) * 45) < 3.5 and not event.shift:
                degrees = round(degrees / 45) * 45  # Straight is nearly always what is meant.
            begun["turned"] = math.radians(degrees)
            obj.matrix_world = (Matrix.Translation(pivot) @ Matrix.Rotation(math.radians(degrees), 4, 'Z') @
                                Matrix.Translation(-pivot) @ begun["matrix"])
            io.readout = "{:.0f}°".format(degrees)
        if knob is not None:
            _dot(drawn, "handle.turn", knob, "Drag to turn it", turn, _finish("Turn"))
            if busy:
                _readout(drawn, knob, io.readout)

    # Stretching: one dot on each side that faces us, and one on top.
    axes = [matrix.to_3x3().col[i].copy() for i in range(3)]
    box_low = Vector([min(c[i] for c in obj.bound_box) for i in range(3)])
    box_high = Vector([max(c[i] for c in obj.bound_box) for i in range(3)])
    middle = (box_low + box_high) / 2
    eye = context.region_data.view_matrix.inverted().translation
    names = ("Width", "Depth", "Height")
    for axis in range(3):
        if box_high[axis] - box_low[axis] < 1e-7:
            continue
        outward = axes[axis].normalized()
        sign = 1.0 if axis == 2 and outward.z >= 0 else (1.0 if outward.dot(eye - matrix @ middle) > 0 else -1.0)
        local = middle.copy()
        local[axis] = box_high[axis] if sign > 0 else box_low[axis]
        face = matrix @ local
        local[axis] = box_low[axis] if sign > 0 else box_high[axis]
        opposite = matrix @ local
        at = _to_screen(context, face)
        run = _along(context, face, outward * sign)
        if at is None or _end_on(context, face, run):
            continue
        id = "handle.stretch{:d}".format(axis)

        def stretch(_context, _value, dx, dy, event, axis=axis, run=run, opposite=opposite):
            begun = _begin(obj)
            pull = begun.setdefault("run", run)
            anchor = begun.setdefault("anchor", opposite)
            moved = (dx * pull.x + dy * pull.y) / pull.length_squared
            size = begun["dimensions"][axis]
            target = max(size + moved, size * 0.01)
            if event.ctrl:
                step = 10 ** math.floor(math.log10(max(size, 1e-6))) / 2
                target = max(round(target / step), 1) * step
            factors = [1.0, 1.0, 1.0]
            factors[axis] = target / size if size else 1.0
            _scaled(obj, factors, anchor)
            io.readout = "{:s} {:s}".format(names[axis], work.show_length(target))
        _dot(drawn, id, at, "Drag to change the {:s}".format(names[axis].lower()), stretch, _finish(names[axis]))
        if io.pressed == id and io.dragging:
            _readout(drawn, at, io.readout)

    # Lifting and resizing, above it.
    top = _to_screen(context, Vector((center.x, center.y, high.z)))
    run = _along(context, center, Vector((0.0, 0.0, 1.0)))
    if top is not None and not _end_on(context, center, run):
        up = run.normalized()
        at = top + up * 40 * s

        def lift(_context, _value, dx, dy, event):
            begun = _begin(obj)
            pull = begun.setdefault("run", run)
            moved = (dx * pull.x + dy * pull.y) / pull.length_squared
            height = begun["low"].z + moved
            if abs(height) * pull.length < 9 and not event.shift:
                height = 0.0  # The floor is where most things belong.
            placed = begun["matrix"].copy()
            placed.translation.z += height - begun["low"].z
            obj.matrix_world = placed
            io.readout = "On the floor" if abs(height) < 1e-6 else work.show_length(height) + " up"
        p.line((top + up * 8 * s, at), 1.6 * s, "accent", alpha=0.45)
        _dot(drawn, "handle.lift", at, "Drag to lift it off the floor", lift, _finish("Lift"), icon="up")
        if io.pressed == "handle.lift" and io.dragging:
            _readout(drawn, at, io.readout)

    corners = [_to_screen(context, matrix @ Vector(c)) for c in obj.bound_box]
    corners = [c for c in corners if c is not None]
    if corners and top is not None:
        at = max(corners, key=lambda c: c.x * 0.8 + c.y) + Vector((15 * s, 15 * s))
        pivot = _to_screen(context, center)

        def resize(_context, _value, dx, dy, event):
            begun = _begin(obj)
            grip = begun.setdefault("grip", (at - pivot))
            factor = max(((grip + Vector((dx, dy))).dot(grip)) / max(grip.length_squared, 1.0), 0.01)
            if event.ctrl:
                factor = max(round(factor * 10) / 10, 0.1)
            _scaled(obj, (factor,) * 3, Vector((begun["center"].x, begun["center"].y, begun["low"].z)))
            io.readout = "{:.0f}%".format(factor * 100)
        if pivot is not None and (at - pivot).length > 12:
            _dot(drawn, "handle.size", at, "Drag to resize it", resize, _finish("Resize"), icon="fit")
            if io.pressed == "handle.size" and io.dragging:
                _readout(drawn, at, io.readout)


def draw_lamps(drawn):
    """Lamps and cameras as things in the scene, in the stages where they matter."""
    context = drawn.context
    stage = shell.stage(context)
    if _away() or stage not in {'LIGHT', 'ANIMATE'} or context.mode != 'OBJECT' or \
            context.region_data.view_perspective == 'CAMERA':
        return
    p, s = drawn.p, drawn.s
    center = work.centre(context)
    aim = _to_screen(context, center)
    from . import parts
    left, low, wide, tall = parts.free_area(p.width, p.height, s)
    right, high = left + wide, low + tall
    for obj in context.view_layer.objects:
        if obj.type not in {'LIGHT', 'CAMERA'} or not obj.visible_get() or (obj.type == 'LIGHT' and stage != 'LIGHT'):
            continue
        at = _to_screen(context, obj.matrix_world.translation)
        if at is None:
            continue
        # Lamps often hang outside the view: those wait at its edge, on the side where they are.
        held = Vector((min(max(at.x, left + 30 * s), right - 30 * s), min(max(at.y, low + 30 * s), high - 30 * s)))
        outside = (held - at).length > 1
        true_place, at = at, held
        id = "lamp." + obj.name
        chosen = work.selected(context) == obj
        size = 44 * s

        def drag(context, _value, dx, dy, _event, obj=obj, at=true_place):
            begun = _start
            if begun.get("name") != obj.name:
                begun.clear()
                begun.update(name=obj.name, place=obj.matrix_world.translation.copy(), at=at.copy(), aim=center.copy())
                stages_active(context, obj)
            target = view3d_utils.region_2d_to_location_3d(
                context.region, context.region_data, begun["at"] + Vector((dx, dy)), begun["place"])
            obj.matrix_world.translation = target
            context.view_layer.update()
            if obj.type == 'CAMERA' or obj.data.type != 'POINT':
                lighting._point_at(obj, begun["aim"])  # It keeps looking at the work.
        hover = drawn.zone(id, at.x - size / 2, at.y - size / 2, size, size, drag=drag, release=_finish("Move " + obj.name),
                           click=lambda c, obj=obj: stages_active(c, obj),
                           tip="{:s}. Drag to move it, it keeps pointing at your work".format(obj.name))
        if aim is not None and (chosen or hover):
            p.line((at, aim), 1.4 * s, "accent", alpha=0.35)
        if outside:
            way = (true_place - held).normalized()
            side = Vector((-way.y, way.x))
            tip = held + way * 34 * s
            p.line((tip - way * 6 * s + side * 6 * s, tip, tip - way * 6 * s - side * 6 * s), 2.4 * s, "accent")
        glow = "accent" if chosen else "paper"
        p.shadow(at.x - size / 2, at.y - size / 2, size, size, size / 2, 8 * s, 0.25, 2 * s)
        p.rect(at.x - size / 2, at.y - size / 2, size, size, "hover" if hover and not chosen else glow, size / 2)
        inner = size * 0.68
        p.icon(LAMP_ICONS[obj.data.type] if obj.type == 'LIGHT' else "camera", at.x - inner / 2, at.y - inner / 2, inner,
               'ON' if chosen else 'PLAIN')
        if obj.type == 'LIGHT':  # The colour it shines in.
            dot = 11 * s
            color = [look_srgb(c) for c in obj.data.color]
            p.rect(at.x + size * 0.22, at.y - size * 0.42, dot, dot, color, dot / 2, edge="paper", edge_width=2 * s)


def look_srgb(value):
    from ..materials import linear_to_srgb
    return min(max(linear_to_srgb(max(value, 0.0)), 0.0), 1.0)


def stages_active(context, obj):
    from .. import stages
    stages.make_active(context, obj)


def draw_points(drawn):
    """In shape editing: three short arrows at what is chosen, one for each direction."""
    context = drawn.context
    obj = context.edit_object
    if _away() or context.mode != 'EDIT_MESH' or obj is None or io.open or \
            any(o.bl_idname.startswith(("TRANSFORM_OT", "MESH_OT")) for o in context.window.modal_operators):
        return
    if len(obj.data.vertices) > 60_000:
        return  # Finding the middle of the choice would slow every redraw.
    mesh = bmesh.from_edit_mesh(obj.data)
    total, count = Vector(), 0
    for vertex in mesh.verts:
        if vertex.select:
            total += vertex.co
            count += 1
    if not count:
        return
    if not (io.pressed or "").startswith("handle."):
        _start.clear()
    p, s = drawn.p, drawn.s
    center = obj.matrix_world @ (total / count)
    at = _to_screen(context, center)
    if at is None:
        return
    for axis, name in enumerate(("sideways", "to the front or back", "up or down")):
        direction = Vector([1.0 if i == axis else 0.0 for i in range(3)])
        run = _along(context, center, direction)
        if run is None or run.length_squared < 100:
            continue
        way = run.normalized()
        tip = at + way * 62 * s
        p.line((at + way * 9 * s, tip), 2 * s, "accent", alpha=0.7)
        id = "handle.point{:d}".format(axis)

        def drag(_context, _value, dx, dy, event, axis=axis, run=run, obj=obj):
            if "points" not in _start:
                chosen = [v for v in bmesh.from_edit_mesh(obj.data).verts if v.select]
                _start.update(points=[(v.index, v.co.copy()) for v in chosen], run=run,
                              turn=obj.matrix_world.to_3x3().inverted_safe())
            pull = _start["run"]
            moved = (dx * pull.x + dy * pull.y) / pull.length_squared
            if event.ctrl:
                step = 10 ** math.floor(math.log10(60 / pull.length))  # What fits a finger's width on screen.
                moved = round(moved / step) * step
            offset = _start["turn"] @ Vector([moved if i == axis else 0.0 for i in range(3)])
            edited = bmesh.from_edit_mesh(obj.data)
            edited.verts.ensure_lookup_table()
            for index, place in _start["points"]:
                edited.verts[index].co = place + offset
            edited.normal_update()
            bmesh.update_edit_mesh(obj.data, destructive=False)
            io.readout = work.show_length(moved)
        _dot(drawn, id, tip, "Drag to move the chosen points {:s}".format(name), drag, _finish("Move points"), size=13.0)
        if io.pressed == id and io.dragging:
            _readout(drawn, tip, io.readout)
    p.rect(at.x - 5 * s, at.y - 5 * s, 10 * s, 10 * s, "point", 5 * s, edge="paper", edge_width=1.5 * s)
