# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Point at it: the person circles a place in their window, or draws along it, and the assistant works exactly there.

What lies under the stroke becomes a named part of the object. It shows in red until the request is sent, which carries its name,
so that nobody has to put into words where a thing is.
"""

import blf
import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from . import pointing
from .base import ToolError, one_line

pending = []  # (object name, part name): marked and not yet sent.
_drawn = {"handle": None, "places": []}


def view_shot(region, rv3d):
    """How the person's own view sees, so that what is drawn on it can be followed into the scene."""
    view = rv3d.view_matrix.copy()
    return {"window": True, "matrix": view.inverted(), "view": view, "project": rv3d.perspective_matrix.copy(), "size": (region.width, region.height),
            "perspective": rv3d.is_perspective, "scene": bpy.context.scene.name}


def _metres_a_pixel(region, rv3d, place):
    across = rv3d.window_matrix[0][0] * region.width
    if not rv3d.is_perspective:
        return 2.0 / across
    depth = abs((rv3d.view_matrix @ place).z)
    return 2.0 * depth / across


def kind_of(points):
    """Whether a stroke of places in pixels is a spot, a line or an outline round something."""
    points = np.array(points, float)
    steps = np.linalg.norm(np.diff(points, axis=0), axis=1)
    length = float(steps.sum())
    if length < 10:
        return 'SPOT'
    span = points.max(axis=0) - points.min(axis=0)
    ends = float(np.linalg.norm(points[-1] - points[0]))
    if ends < max(0.18 * length, 14) and min(span) > max(0.25 * max(span), 18):
        return 'OUTLINE'
    return 'LINE'


def marked(region, rv3d, stroke, brush=18):
    """
    Make a part of what lies under a stroke drawn in the view, in pixels of the region from its lower left. Returns
    ``(object, part, the sentence that says what was marked)``.
    """
    shot = view_shot(region, rv3d)
    kind = kind_of(stroke)
    step = max(len(stroke) // 60, 1)
    taken = stroke[::step] + ([stroke[-1]] if (len(stroke) - 1) % step else [])
    if kind == 'SPOT':
        taken = [stroke[len(stroke) // 2]]
    flat = [(min(max(x / region.width, 0.0), 1.0), min(max(1.0 - y / region.height, 0.0), 1.0)) for x, y in taken]
    first = None
    for u, v in flat:
        first = pointing.hit(shot, u, v, None)
        if first is not None:
            break
    if first is None:
        raise ToolError("nothing is there: draw on the thing that is meant")
    obj = first[1]
    width = None if kind == 'OUTLINE' else brush * _metres_a_pixel(region, rv3d, first[0]) / max(max(abs(s) for s in obj.scale), 1e-6)
    obj, chosen, said, _along = pointing.region(shot, flat, obj, kind, width, False)
    name = pointing.next_name(obj, "your mark")
    pointing.name_part(obj, chosen, name)
    pending.append((obj.name, name))
    show(_skin(obj, chosen))
    return obj, name, "{:s} on {:s}, {:d} points".format(name, one_line(obj.name), int(chosen.sum()))


def _skin(obj, chosen):
    """The marked part of the surface as triangles in the world, lifted a hair so that it is not hidden in the surface."""
    points, normals = pointing.shape(obj)
    mesh = obj.data
    mesh.calc_loop_triangles()
    corners = np.empty(len(mesh.loop_triangles) * 3, np.int32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    corners = corners.reshape(-1, 3)
    inside = chosen[corners].sum(axis=1) >= 2
    lift = obj.dimensions.length * 2e-4
    return (points + normals * lift)[corners[inside]].reshape(-1, 3)


def note():
    """What goes with the next request, and forgets it."""
    words = []
    for object_name, part in pending:
        obj = bpy.context.scene.objects.get(object_name)
        if obj is None or obj.vertex_groups.get(part) is None:
            continue
        group = obj.vertex_groups[part].index
        inside = np.array([any(g.group == group for g in v.groups) for v in obj.data.vertices])
        if not inside.any():
            continue
        points, _normals = pointing.shape(obj)
        picked = points[inside]
        words.append("the part {!r} of {:s} ({:s}, its middle at {!s})".format(
            part, one_line(object_name), pointing.size_of(picked), [round(float(v), 4) for v in picked.mean(axis=0)]))
    if not words:
        return ""
    return ("(The person pointed in their window at the place they mean: {:s}. Work exactly there, giving part; mark with name and part shows it to you. "
            "What the words of the request ask for is meant for that place.)").format(", and ".join(words))


def forget():
    pending.clear()
    _drawn["places"] = []
    if _drawn["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_drawn["handle"], 'WINDOW')
        _drawn["handle"] = None
    _redraw()


def _redraw():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()


def _dots():
    if not _drawn["places"]:
        return
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('LESS_EQUAL')
    for places in _drawn["places"]:
        batch = batch_for_shader(shader, 'TRIS', {"pos": places})
        shader.uniform_float("color", (0.95, 0.16, 0.10, 0.5))
        batch.draw(shader)
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('NONE')


def show(places):
    """The marked places shaded red, in every 3D view, until the request is sent."""
    if bpy.app.background:
        return
    places = places if len(places) <= 60000 else places[:60000]
    _drawn["places"].append([tuple(float(v) for v in place) for place in places])
    if _drawn["handle"] is None:
        _drawn["handle"] = bpy.types.SpaceView3D.draw_handler_add(_dots, (), 'WINDOW', 'POST_VIEW')
    _redraw()


class ARATASI_OT_point_at(bpy.types.Operator):
    """Circle the place you mean, or draw along it: the assistant then works exactly there"""
    bl_idname = "aratasi.point_at"
    bl_label = "Point at It"
    bl_options = {'REGISTER', 'UNDO'}

    def _find(self, context):
        area = context.area if context.area is not None and context.area.type == 'VIEW_3D' else None
        if area is None:
            area = next((a for a in context.window.screen.areas if a.type == 'VIEW_3D'), None)
        if area is None:
            return False
        self.area = area
        self.region = next(r for r in area.regions if r.type == 'WINDOW')
        self.rv3d = area.spaces.active.region_3d
        return True

    def invoke(self, context, _event):
        if not self._find(context):
            self.report({'WARNING'}, "There is no view of the scene to point in")
            return {'CANCELLED'}
        self.stroke, self.pressed, self.brush, self.pointer, self.problem = [], False, 18, (0, 0), ""
        self.handle = bpy.types.SpaceView3D.draw_handler_add(self._draw, (), 'WINDOW', 'POST_PIXEL')
        context.window_manager.modal_handler_add(self)
        context.window.cursor_modal_set('PAINT_BRUSH')
        self.area.tag_redraw()
        return {'RUNNING_MODAL'}

    def _done(self, context):
        bpy.types.SpaceView3D.draw_handler_remove(self.handle, 'WINDOW')
        context.window.cursor_modal_restore()
        self.area.tag_redraw()

    def modal(self, context, event):
        place = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
        self.pointer = place
        self.area.tag_redraw()
        if event.type in {'ESC', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self._done(context)
            return {'CANCELLED'}
        if event.type in {'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'TRACKPADPAN', 'TRACKPADZOOM', 'MOUSEROTATE'} and not self.pressed:
            return {'PASS_THROUGH'}  # The view can still be turned, to get at the place.
        if event.type in {'LEFT_BRACKET', 'RIGHT_BRACKET'} and event.value == 'PRESS':
            self.brush = min(max(self.brush + (4 if event.type == 'RIGHT_BRACKET' else -4), 6), 90)
        elif event.type == 'LEFTMOUSE' and event.value == 'PRESS':
            self.stroke, self.pressed, self.problem = [place], True, ""
        elif event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'} and self.pressed:
            if (place[0] - self.stroke[-1][0]) ** 2 + (place[1] - self.stroke[-1][1]) ** 2 > 9:
                self.stroke.append(place)
        elif event.type == 'LEFTMOUSE' and event.value == 'RELEASE' and self.pressed:
            self.pressed = False
            try:
                _obj, _part, said = marked(self.region, self.rv3d, self.stroke, self.brush)
            except ToolError as ex:
                self.problem, self.stroke = str(ex), []
                return {'RUNNING_MODAL'}
            self._done(context)
            self.report({'INFO'}, "Marked {:s}. Now say what to change there".format(said))
            return {'FINISHED'}
        return {'RUNNING_MODAL'}

    def _draw(self):
        if bpy.context.region != self.region:
            return
        shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        gpu.state.blend_set('ALPHA')
        x, y = self.pointer
        if len(self.stroke) > 1:
            batch = batch_for_shader(shader, 'LINE_STRIP', {"pos": [(px, py, 0) for px, py in self.stroke]})
            shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
            shader.uniform_float("lineWidth", self.brush)
            shader.uniform_float("color", (0.95, 0.16, 0.10, 0.45))
            batch.draw(shader)
        ring = [(x + np.cos(a) * self.brush / 2, y + np.sin(a) * self.brush / 2, 0) for a in np.linspace(0, 2 * np.pi, 33)]
        batch = batch_for_shader(shader, 'LINE_STRIP', {"pos": ring})
        shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        shader.uniform_float("lineWidth", 1.5)
        shader.uniform_float("color", (1.0, 1.0, 1.0, 0.9))
        batch.draw(shader)
        words = self.problem or "Circle the place, or draw along it.   [ ] size   Esc cancels"
        ui = bpy.context.preferences.system.ui_scale
        blf.size(0, 13 * ui)
        wide, high = blf.dimensions(0, words)
        left, base = min(max(x + 22 * ui, 8), self.region.width - wide - 12), min(max(y - 34 * ui, 12), self.region.height - high - 12)
        flat = gpu.shader.from_builtin('UNIFORM_COLOR')
        corners = [(left - 8, base - 7), (left + wide + 8, base - 7), (left + wide + 8, base + high + 7), (left - 8, base + high + 7)]
        flat.uniform_float("color", (0.08, 0.08, 0.09, 0.86))
        batch_for_shader(flat, 'TRI_FAN', {"pos": corners}).draw(flat)
        blf.position(0, left, base, 0)
        blf.color(0, 1.0, 1.0, 1.0, 1.0)
        blf.draw(0, words)
        gpu.state.blend_set('NONE')


classes = (ARATASI_OT_point_at,)
