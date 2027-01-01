# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Real brush strokes, placed by 3D points.

The stroke is made the way a person makes it: the view turns to face the spot,
and the brush travels across the screen. Each stroke is run by the program's own
sculpting command, so every brush behaves exactly as it does by hand.
"""

import math

import bpy
import numpy
from bpy_extras.view3d_utils import location_3d_to_region_2d
from mathutils import Vector

from .. import stages
from . import healing, pointing, room
from .base import ToolError, brushed, figure, find_mesh, rounded, vector

_LIBRARY = "brushes/essentials_brushes-mesh_sculpt.blend/Brush/"
# Those that a list of points can drive: a twist needs a circling hand, and is left to transform.rotate.
BRUSHES = (
    "Draw", "Draw Sharp", "Clay", "Clay Strips", "Clay Thumb", "Layer", "Inflate/Deflate", "Blob",
    "Crease Sharp", "Crease Polish", "Smooth", "Flatten/Contrast", "Fill/Deepen", "Scrape/Fill",
    "Scrape Multiplane", "Plateau", "Pinch/Magnify", "Grab", "Snake Hook", "Elastic Grab", "Pull", "Thumb",
    "Nudge", "Trim", "Mask",
)
# These drag what is under the first point towards the last one.
_DRAGS = frozenset(("Grab", "Snake Hook", "Elastic Grab", "Pull", "Thumb", "Nudge"))
# Of those, these carry on where the drag leaves the surface; the rest are placed on what is under them.
_LEAVES_SURFACE = _DRAGS - {"Nudge"}
_MAX_DABS = 2000


def _positions(mesh):
    values = numpy.empty(len(mesh.vertices) * 3, numpy.float32)
    mesh.vertices.foreach_get("co", values)
    return values.reshape(-1, 3)


def rebuilt(obj, apart):
    """Give ``obj`` one even skin whose points are ``apart`` metres from each other. Returns how many it has."""
    scale = obj.matrix_world.to_scale()
    if not min(map(abs, scale)) > 0:
        raise ToolError("{:s} has no size".format(obj.name))
    corners = numpy.array([obj.matrix_world @ Vector(c) for c in obj.bound_box])
    extent = float((corners.max(axis=0) - corners.min(axis=0)).max())
    if not apart > 0 or apart > extent / 8:
        raise ToolError("detail {:s} m is too coarse for {:s}, which is {:s} m big: its form would be lost. About {:s} is good for the whole "
                        "form, {:s} for fine work".format(figure(apart), obj.name, figure(extent), figure(extent / 60), figure(extent / 200)))
    if max(map(abs, scale)) > min(map(abs, scale)) * 1.001:  # Its cells have to be even in the scene.
        with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj], selected_editable_objects=[obj]):
            if obj.data.users > 1:
                obj.data = obj.data.copy()
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        bpy.context.view_layer.update()
        scale = obj.matrix_world.to_scale()
    factor = sum(map(abs, scale)) / 3
    area = sum(p.area for p in obj.data.polygons) if len(obj.data.polygons) < 100_000 else _area(obj.data)
    wanted, most = 1.5 * area * factor * factor / (apart * apart), room.points()
    if wanted > most:
        raise ToolError("detail {:s} m would make about {:d} million points of {:s}. It can be {:s}. The finest here is {:s} m. For "
                        "finer work in one place, make that place an object of its own".format(
                            figure(apart), round(wanted / 1e6), obj.name, room.told(most), figure(math.sqrt(1.5 * area / most) * factor * 1.02)))
    if any(m.type == 'MULTIRES' for m in obj.modifiers):
        raise ToolError("{:s} has a multiresolution modifier, which holds its details; leave out detail".format(obj.name))
    stages.set_mode('OBJECT')
    obj.data.remesh_voxel_size = apart / factor
    before = len(obj.data.vertices)
    with bpy.context.temp_override(object=obj, active_object=obj):
        bpy.ops.object.voxel_remesh()
    if not len(obj.data.vertices):
        raise ToolError("{:s} could not be rebuilt: it has to be a solid, closed shape; undo this step".format(obj.name))
    return before, len(obj.data.vertices)


def _area(mesh):
    areas = numpy.empty(len(mesh.polygons), numpy.float32)
    mesh.polygons.foreach_get("area", areas)
    return float(areas.sum())


def _surface(obj, point):
    """The nearest point of the surface to ``point``, and which way it faces."""
    matrix = obj.matrix_world
    found, location, normal, _face = obj.closest_point_on_mesh(matrix.inverted_safe() @ point)
    if not found:
        raise ToolError("{:s} has no surface to sculpt".format(obj.name))
    return matrix @ location, (matrix.to_3x3().inverted_safe().transposed() @ normal).normalized()


def _where_aimed(obj, strokes, radius):
    """Which points lie within the brush of the strokes, before anything is done."""
    if not len(obj.data.vertices) or len(obj.data.vertices) > 1_500_000:
        return None
    points = _positions(obj.data) @ numpy.array(obj.matrix_world.to_3x3(), numpy.float32).T + numpy.array(obj.matrix_world.translation, numpy.float32)
    chosen = numpy.zeros(len(points), bool)
    for stroke in strokes:
        chosen |= pointing._along(points, numpy.array(stroke, float)) <= radius
    return chosen


def _unevenness(obj, chosen):
    """How far off an even surface those points are on the whole, in metres, or None where that cannot be told."""
    if chosen is None or not 20 <= chosen.sum() <= 60_000 or not obj.data.edges:
        return None
    try:
        return healing.unevenness(obj, chosen)[1]
    except (ValueError, IndexError):
        return None


def _told(obj, before, after, strokes, radius, brush, symmetry, there, was):
    """What the strokes did, beyond how many points went: where, which way, and whether the surface got more or less even."""
    matrix = numpy.array(obj.matrix_world.to_3x3(), numpy.float32)
    change = (after - before) @ matrix.T
    steps = numpy.linalg.norm(change, axis=1)
    moved = steps > min(1e-6, radius * 1e-4)
    if not moved.any():
        return ""
    words = ""
    mesh = obj.data
    normals = numpy.empty(len(mesh.vertices) * 3, numpy.float32)
    mesh.vertex_normals.foreach_get("vector", normals)
    normals = normals.reshape(-1, 3) @ numpy.linalg.inv(numpy.array(obj.matrix_world.to_3x3()))
    normals /= numpy.maximum(numpy.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
    way = float((change[moved] * normals[moved]).sum(axis=1).sum() / steps[moved].sum())
    words += ". Mostly {:s}".format("outwards" if way > 0.35 else "inwards" if way < -0.35 else "along the surface")
    if brush not in _DRAGS and not symmetry:
        # Measured from where the points were, and to whichever stroke is nearest.
        places = before[moved] @ matrix.T + numpy.array(obj.matrix_world.translation, numpy.float32)
        away = numpy.min([pointing._along(places, numpy.array(stroke, float)) for stroke in strokes], axis=0)
        off = float((away * steps[moved]).sum() / steps[moved].sum())
        words += ", on average {:s} m from your stroke".format(figure(off))
        if off > radius * 0.9:
            words += ". WARNING: that is not where you aimed; mark the place on a picture and use its points"
    if brush in _DRAGS:
        dragged = float((strokes[0][-1] - strokes[0][0]).length)
        if float(steps.max()) < 0.35 * dragged:
            words += ". WARNING: you dragged {:s} m but it went {:s} m only: raise strength, or use a larger radius".format(figure(dragged), figure(float(steps.max())))
    elif float(steps.max()) < 0.03 * radius:
        words += ". WARNING: almost nothing changed. Raise strength, go over it several times, or for taking a crease or bump away use mark and edit_part with do HEAL"
    now = _unevenness(obj, there)
    if was is not None and now is not None:
        words += ". Unevenness under the brush: {:.2f} mm before, {:.2f} mm now".format(was * 1000, now * 1000)
    return words


def _facing(obj, brush, points, radius):
    """The direction to look from, and the points the stroke really goes through."""
    start, normal = _surface(obj, points[0])
    if brush in _DRAGS:
        if len(points) < 2 or (points[-1] - points[0]).length < radius * 1e-3:
            raise ToolError("{:s} needs where to take hold and where to drag to".format(brush))
        drag = (points[-1] - points[0]).normalized()
        side = normal - drag * normal.dot(drag)
        if side.length < 0.3:
            # Pulling straight out: look from the side, tipped so the spot stays in sight.
            side = drag.orthogonal().normalized() + normal * 0.2
        offset = start - points[0]
        return side.normalized(), [point + offset for point in points]
    snapped, total = [], Vector()
    for point in points:
        on_surface, normal = _surface(obj, point)
        if (on_surface - point).length > radius * 2:
            raise ToolError("{!s} is {:s} m from the surface; take points from read_mesh with points".format(
                rounded(point), figure((on_surface - point).length)))
        snapped.append(on_surface)
        total += normal
    if total.length < 0.3 * len(points):
        raise ToolError("the stroke goes round to a side that faces away; split it into shorter strokes")
    return total.normalized(), snapped


def _stroke(obj, area, region, brush, direction, points, radius, pressure):
    view = area.spaces.active.region_3d
    centre = sum(points, Vector()) / len(points)
    reach = max((p - centre).length for p in points)
    view.view_perspective = 'ORTHO'
    view.view_rotation = direction.to_track_quat('Z', 'Y')
    view.view_location = centre
    view.view_distance = (reach + radius * 2) * 3
    # In a view without perspective this counts to both sides of what is looked at.
    area.spaces.active.clip_start, area.spaces.active.clip_end = view.view_distance * 1e-3, max(view.view_distance, max(obj.dimensions)) * 20

    dabs = [points[0]]
    for a, b in zip(points, points[1:]):
        steps = max(1, int((b - a).length / (radius * 0.2)))
        dabs += [a.lerp(b, i / steps) for i in range(1, steps + 1)]
    if len(dabs) > _MAX_DABS:
        raise ToolError("that stroke is {:.0f} times as long as the brush is wide, and at most {:.0f} is possible; split it or use a larger "
                        "radius".format(len(dabs) * 0.1, _MAX_DABS * 0.1))

    for _attempt in range(8):
        view.update()
        screen = [location_3d_to_region_2d(region, view, p) for p in dabs]
        if all(co is not None and 0 < co.x < region.width and 0 < co.y < region.height for co in screen):
            break
        view.view_distance *= 1.6
    else:
        raise ToolError("the stroke could not be brought into view")

    edge = location_3d_to_region_2d(region, view, centre + view.view_rotation @ Vector((radius, 0, 0)))
    pixels = max((edge - location_3d_to_region_2d(region, view, centre)).length, 1.0)
    elements = [
        {"name": "", "mouse": co, "mouse_event": co, "location": point, "is_start": index == 0,
         "pressure": pressure, "size": pixels, "time": index * 0.02, "x_tilt": 0, "y_tilt": 0}
        for index, (point, co) in enumerate(zip(dabs, screen))]
    # No undo step of its own: the assistant records one for the whole action.
    # With override_location a dab that misses the mesh is skipped, which would end a pull outwards at once.
    brushed[0] = True
    return bpy.ops.sculpt.brush_stroke(
        'EXEC_DEFAULT', stroke=elements, override_location=brush not in _LEAVES_SURFACE)


def sculpt(args):
    if bpy.app.background:
        raise ToolError("sculpting needs the aratasi window")
    obj = find_mesh(args["name"])
    brush_name = args["brush"]
    radius = args["radius"]
    if radius <= 0:
        raise ToolError("radius must be more than zero")
    strokes = [[vector(p, "point") for p in stroke["points"]] for stroke in args["strokes"]]
    if not strokes or len(strokes) > 60 or any(not s for s in strokes):
        raise ToolError("give 1 to 60 strokes, each with at least one point")
    strength = min(max(args.get("strength", 0.5), 0.0), 1.0)
    pressure = min(max(args.get("pressure", 1.0), 0.01), 1.0)
    symmetry = set(args.get("symmetry", ()))

    window = bpy.context.window or bpy.context.window_manager.windows[0]
    area = stages.view3d_area(window.screen)
    if area is None:
        raise ToolError("there is no 3D view to sculpt in")
    region = next(r for r in area.regions if r.type == 'WINDOW')

    with bpy.context.temp_override(window=window, area=area, region=region):
        stages.make_active(bpy.context, obj)
        new = rebuilt(obj, args["detail"]) if "detail" in args else None
        stages.set_mode('SCULPT')
        if obj.mode != 'SCULPT':
            raise ToolError("{:s} cannot be sculpted".format(obj.name))
        if bpy.ops.brush.asset_activate(
                asset_library_type='ESSENTIALS', relative_asset_identifier=_LIBRARY + brush_name) != {'FINISHED'}:
            raise ToolError("the {:s} brush could not be picked up".format(brush_name))
        paint = bpy.context.scene.tool_settings.sculpt
        brush = paint.brush
        shared = paint.unified_paint_settings

        view = area.spaces.active.region_3d
        old_view = (view.view_perspective, view.view_location.copy(), view.view_rotation.copy(), view.view_distance)
        space = area.spaces.active
        old_clip = space.clip_start, space.clip_end
        kept = [(owner, name, getattr(owner, name)) for owner in (brush, shared)
                for name in ("use_locked_size", "unprojected_size", "strength")]
        kept.append((brush, "direction", brush.direction))
        mirrors = [(name, getattr(obj.data, name)) for name in ("use_mirror_x", "use_mirror_y", "use_mirror_z")]
        for owner in (brush, shared):
            owner.use_locked_size = 'SCENE'
            owner.unprojected_size = radius * 2
            owner.strength = strength
        if args.get("invert"):
            try:
                brush.direction = 'SUBTRACT'
            except TypeError:
                raise ToolError("the {:s} brush has no opposite direction".format(brush_name)) from None
        for axis, (name, _value) in zip("XYZ", mirrors):
            setattr(obj.data, name, axis in symmetry)

        before = _positions(obj.data)
        # How the surface is where the brush is to go, to say afterwards what the strokes did to it.
        there = _where_aimed(obj, strokes, radius)
        was = _unevenness(obj, there)
        done = 0
        gone = []  # The strokes as they really went, on the surface.
        try:
            for points in strokes:
                bpy.context.view_layer.update()
                direction, points = _facing(obj, brush_name, points, radius)
                gone.append(points)
                if _stroke(obj, area, region, brush_name, direction, points, radius, pressure) == {'FINISHED'}:
                    done += 1
        finally:
            for owner, name, value in kept:
                try:
                    setattr(owner, name, value)
                except TypeError:
                    pass
            for name, value in mirrors:
                setattr(obj.data, name, value)
            view.view_perspective, view.view_location, view.view_rotation, view.view_distance = old_view
            space.clip_start, space.clip_end = old_clip

    after = _positions(obj.data)
    moved, furthest = 0, 0.0
    if len(after) == len(before):
        steps = numpy.linalg.norm((after - before) @ numpy.array(obj.matrix_world.to_3x3(), numpy.float32).T, axis=1)
        moved, furthest = int((steps > min(1e-6, radius * 1e-4)).sum()), float(steps.max(initial=0.0))
    result = "{:d} of {:d} strokes made with {:s}".format(done, len(strokes), brush_name)
    if new:
        result = "rebuilt {:s} evenly, {:d} -> {:d} points, {:s} m apart; ".format(obj.name, *new, figure(args["detail"])) + result
    if brush_name == "Mask":
        return result
    if any(m.type == 'MULTIRES' for m in obj.modifiers) or bpy.context.sculpt_object and \
            bpy.context.sculpt_object.use_dynamic_topology_sculpting:
        return result + ". Look to check it: changes at this level cannot be measured"
    if not moved:
        return result + (". Nothing moved: either the mesh is too coarse for this radius (give detail {:s}, which rebuilds it with points that "
                         "far apart) or this brush has nothing to do on such a surface".format(figure(radius / 8)))
    result += ". {:d} of {:d} points moved, the furthest by {:s} m".format(moved, len(after), figure(furthest))
    if len(after) == len(before):
        result += _told(obj, before, after, gone, radius, brush_name, symmetry, there, was)
    if moved < 40 * len(strokes):
        result += ". WARNING: that is too few points for a clean form. detail {:s} rebuilds the mesh with points that far apart".format(
            figure(radius / 8))
    return result
