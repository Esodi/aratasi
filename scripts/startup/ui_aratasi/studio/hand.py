# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The hand: the one tool for working with whole objects.

Click a thing to choose it, drag it to move it over the floor, drag the empty air to look
around. The usual mouse buttons and shortcuts for turning the view go on working.
"""

import bpy
from bpy_extras import view3d_utils
from mathutils import Vector

from .. import stages
from . import canvas, shell, ui
from .ui import io


def thing_under(context, x, y):
    region, region_3d = context.region, context.region_data
    origin = view3d_utils.region_2d_to_origin_3d(region, region_3d, (x, y))
    direction = view3d_utils.region_2d_to_vector_3d(region, region_3d, (x, y))
    hit, _place, _normal, _index, obj, _matrix = context.scene.ray_cast(
        context.evaluated_depsgraph_get(), origin, direction)
    if not hit or obj is None:
        return None
    return context.view_layer.objects.get(obj.name)


class ARATASI_OT_studio_hold(bpy.types.Operator):
    """Move what is under the pointer over the floor, or look around"""
    bl_idname = "aratasi.studio_hold"
    bl_label = "Move or look around"
    bl_options = {'INTERNAL'}

    extend: bpy.props.BoolProperty()

    def invoke(self, context, event):
        region = context.region
        x, y = event.mouse_prev_press_x - region.x, event.mouse_prev_press_y - region.y
        # Through the camera, dragging anywhere composes the picture.
        obj = thing_under(context, x, y) if shell.stage(context) != 'RENDER' else None
        if obj is None:
            if self.extend and shell.stage(context) != 'RENDER':
                return self._hand_over(bpy.ops.view3d.select_box('INVOKE_DEFAULT', mode='ADD', wait_for_input=False))
            return self._hand_over(bpy.ops.view3d.rotate('INVOKE_DEFAULT'))
        if not obj.select_get():
            stages.make_active(context, obj)
        elif context.view_layer.objects.active != obj:
            context.view_layer.objects.active = obj
        # Along the floor, unless it is seen from the edge. Shift is slower, Ctrl snaps, Z goes up.
        # What is as high as the eye is seen so too, however the view is tilted: a small step would be a very long way.
        eye = context.region_data.view_rotation @ Vector((0.0, 0.0, 1.0))
        ray = view3d_utils.region_2d_to_vector_3d(region, context.region_data, (x, y))
        along = {} if abs(eye.z) < 0.09 or abs(ray.z) < 0.16 else {"orient_type": 'GLOBAL', "constraint_axis": (True, True, False)}
        return self._hand_over(bpy.ops.transform.translate('INVOKE_DEFAULT', True, release_confirm=True, **along))

    @staticmethod
    def _hand_over(result):
        return {'FINISHED'} if 'RUNNING_MODAL' in result or 'FINISHED' in result else {'CANCELLED'}


class ARATASI_OT_studio_look(bpy.types.Operator):
    """Beside the object there is nothing to sculpt or paint: look around instead"""
    bl_idname = "aratasi.studio_look"
    bl_label = "Look around"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        if not shell.shown(context) or context.region.type != 'WINDOW' or \
                thing_under(context, event.mouse_region_x, event.mouse_region_y) is not None:
            return {'PASS_THROUGH'}
        bpy.ops.view3d.rotate('INVOKE_DEFAULT')
        return {'FINISHED'}


class ARATASI_OT_studio_ask(bpy.types.Operator):
    """Ask the assistant, or find anything by name"""
    bl_idname = "aratasi.studio_ask"
    bl_label = "Ask or search"
    bl_options = {'INTERNAL'}

    def invoke(self, context, _event):
        # Where things move, Space plays and stops, as everywhere else.
        if not shell.shown(context) or shell.stage(context) == 'ANIMATE':
            return {'PASS_THROUGH'}
        from . import home
        if home.shown():
            ui.begin_typing("talk.prompt", context.window_manager.aratasi_prompt)
            return {'FINISHED'}
        io.open = "find"
        ui.begin_typing("find")
        canvas.redraw()
        return {'FINISHED'}


class ARATASI_OT_studio_delete(bpy.types.Operator):
    """Remove what is chosen. Undo brings it back"""
    bl_idname = "aratasi.studio_delete"
    bl_label = "Delete"
    bl_options = {'INTERNAL'}

    def invoke(self, context, _event):
        if not shell.shown(context) or context.mode != 'OBJECT' or not context.selected_objects:
            return {'PASS_THROUGH'}
        from . import work
        work.delete_selection(context)
        return {'FINISHED'}


class ARATASI_OT_studio_menu(bpy.types.Operator):
    """What can be done with the thing under the pointer"""
    bl_idname = "aratasi.studio_menu"
    bl_label = "What can be done here"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        if not shell.shown(context) or context.region.type != 'WINDOW' or shell.place() != 'SCENE':
            return {'PASS_THROUGH'}
        from . import home
        x, y = event.mouse_region_x, event.mouse_region_y
        if home.shown() or io.zone_at(x, y) is not None:
            return {'FINISHED'}
        there = True
        if context.mode == 'OBJECT':
            obj = thing_under(context, x, y)
            there = obj is not None
            if there and not obj.select_get():
                stages.make_active(context, obj)
            elif there:
                context.view_layer.objects.active = obj
        io.open, io.open_data = "context", (x, y, there)
        canvas.redraw()
        return {'FINISHED'}


class AratasiHand(bpy.types.WorkSpaceTool):
    bl_space_type = 'VIEW_3D'
    bl_context_mode = 'OBJECT'
    bl_idname = "aratasi.hand"
    bl_label = "Hand"
    bl_description = "Click to choose, drag to move over the floor, drag beside it to look around"
    bl_icon = "ops.generic.select"
    bl_keymap = (
        ("view3d.select", {"type": 'LEFTMOUSE', "value": 'CLICK'}, {"properties": [("deselect_all", True)]}),
        ("view3d.select", {"type": 'LEFTMOUSE', "value": 'CLICK', "shift": True}, {"properties": [("toggle", True)]}),
        ("aratasi.studio_hold", {"type": 'LEFTMOUSE', "value": 'CLICK_DRAG'}, None),
        ("aratasi.studio_hold", {"type": 'LEFTMOUSE', "value": 'CLICK_DRAG', "shift": True},
         {"properties": [("extend", True)]}),
    )


classes = (ARATASI_OT_studio_hold, ARATASI_OT_studio_look, ARATASI_OT_studio_ask, ARATASI_OT_studio_delete,
           ARATASI_OT_studio_menu)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    if bpy.app.background:
        return  # Without a window there are no tools and no keys.
    bpy.utils.register_tool(AratasiHand, separator=True)
    for keymap in ("Object Mode", "Mesh", "Sculpt", "Image Paint"):
        canvas.add_key(keymap, "aratasi.studio_menu", 'RIGHTMOUSE', 'PRESS')
    for keymap in ("Sculpt", "Image Paint"):
        canvas.add_key(keymap, "aratasi.studio_look", 'LEFTMOUSE', 'PRESS')
    # Per mode: playing the animation has this key too, and comes before what is set for the whole view.
    for keymap in ("Object Mode", "Mesh", "Sculpt", "Image Paint", "Pose"):
        canvas.add_key(keymap, "aratasi.studio_ask", 'SPACE', 'PRESS')
    for key in ('DEL', 'X', 'BACK_SPACE'):
        canvas.add_key("Object Mode", "aratasi.studio_delete", key, 'PRESS')


def unregister():
    if not bpy.app.background:
        bpy.utils.unregister_tool(AratasiHand)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
