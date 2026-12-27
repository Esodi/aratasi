# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The actions behind the aratasi buttons."""

import os

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatVectorProperty, StringProperty

from . import column, doctor, hardware, lighting, materials, motion, quality, stages, state


def rescan(context):
    doctor.scan(context)
    state.redraw()


def set_interface(context, mode):
    state.put("interface", mode)
    state.put("interface_chosen", True)
    if state.data["studio"] and not bpy.app.background:
        from .studio import shell
        if mode == 'SIMPLE':
            shell.enter()
            return
        shell.leave()
        return
    screen = context.screen
    if screen is not None:
        for area in screen.areas:
            if area.type == 'PROPERTIES':
                space = area.spaces.active
                try:
                    space.context = 'TOOL' if mode == 'SIMPLE' else 'OBJECT'
                except TypeError:
                    pass
                space.show_region_header = mode == 'FULL'
                space.outliner_sync = 'NEVER' if mode == 'SIMPLE' else 'AUTO'
    column.request(context.window)
    state.redraw()


class ARATASI_OT_interface_set(bpy.types.Operator):
    """Switch between the aratasi screens and every control"""
    bl_idname = "aratasi.interface_set"
    bl_label = "Show every control"

    mode: EnumProperty(items=(('SIMPLE', "aratasi", ""), ('FULL', "Every control", "")))

    @classmethod
    def description(cls, _context, properties):
        if properties.mode == 'FULL':
            return "Show every editor, tab and setting"
        return "Go back to the aratasi screens"

    def execute(self, context):
        set_interface(context, self.mode)
        return {'FINISHED'}


class ARATASI_OT_guide_toggle(bpy.types.Operator):
    """Show or hide the step by step guide"""
    bl_idname = "aratasi.guide_toggle"
    bl_label = "Guide"

    def execute(self, _context):
        state.put("guide", not state.data["guide"])
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_search(bpy.types.Operator):
    """Find any action by name, or ask the assistant"""
    bl_idname = "aratasi.search"
    bl_label = "Search"

    def execute(self, context):
        if state.data["assistant_enabled"]:
            return bpy.ops.aratasi.assistant_ask('INVOKE_DEFAULT')
        return bpy.ops.wm.search_menu('INVOKE_DEFAULT')


class ARATASI_OT_render(bpy.types.Operator):
    """Turn what the camera sees into a picture"""
    bl_idname = "aratasi.render"
    bl_label = "Render picture"

    animation: BoolProperty(default=False, options={'SKIP_SAVE'})

    @classmethod
    def description(cls, _context, properties):
        if properties.animation:
            return "Render every frame of the animation"
        return "Turn what the camera sees into a picture. Esc stops it"

    def invoke(self, context, event):
        return self.execute(context)

    def execute(self, context):
        scene = context.scene
        if quality.is_rendering():
            self.report({'WARNING'}, "A render is already running")
            return {'CANCELLED'}
        if scene.camera is None:
            lighting.add_framing_camera(context)
            self.report({'INFO'}, "Added a camera that sees the whole scene")
        hardware.use_gpu_in_scene(scene)
        mode = 'EXEC_DEFAULT' if bpy.app.background else 'INVOKE_DEFAULT'
        bpy.ops.render.render(mode, animation=self.animation, write_still=False)
        return {'FINISHED'}


class ARATASI_OT_frame_camera(bpy.types.Operator):
    """Move the camera so that everything you made is in the picture. Ctrl Z takes it back"""
    bl_idname = "aratasi.frame_camera"
    bl_label = "Point camera at my work"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        context.view_layer.update()
        lighting.add_framing_camera(context)
        return {'FINISHED'}


class ARATASI_OT_render_quality(bpy.types.Operator):
    bl_idname = "aratasi.render_quality"
    bl_label = "Quality"
    bl_options = {'REGISTER', 'UNDO'}

    level: EnumProperty(items=quality.LEVELS)

    @classmethod
    def description(cls, _context, properties):
        return next(text for key, _label, text in quality.LEVELS if key == properties.level)

    def execute(self, context):
        quality.apply(context.scene, self.level)
        state.put("quality", self.level)
        rescan(context)
        return {'FINISHED'}


class ARATASI_OT_doctor_fix(bpy.types.Operator):
    """Apply the suggested fix"""
    bl_idname = "aratasi.doctor_fix"
    bl_label = "Fix it"
    bl_options = {'REGISTER', 'UNDO'}

    key: StringProperty()

    def execute(self, context):
        message = doctor.fix(context, self.key)
        self.report({'INFO'}, message)
        rescan(context)
        return {'FINISHED'}


class ARATASI_OT_doctor_show(bpy.types.Operator):
    """Select what this is about and bring it into view"""
    bl_idname = "aratasi.doctor_show"
    bl_label = "Show me"

    key: StringProperty()

    def execute(self, context):
        issue = next((i for i in doctor.issues if i.key == self.key), None)
        if issue is None:
            return {'CANCELLED'}
        found = [context.view_layer.objects.get(name) for name in issue.objects]
        found = [obj for obj in found if obj is not None]
        if not found:
            return {'CANCELLED'}
        stages.set_mode('OBJECT')
        stages.make_active(context, found[0])
        for obj in found[1:]:
            obj.select_set(True)
        with context.temp_override(**stages.view3d_override(context.window)):
            if bpy.ops.view3d.view_selected.poll():
                bpy.ops.view3d.view_selected()
        return {'FINISHED'}


class ARATASI_OT_light_preset(bpy.types.Operator):
    bl_idname = "aratasi.light_preset"
    bl_label = "Light the scene"
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(items=lighting.PRESETS)

    @classmethod
    def description(cls, _context, properties):
        return next(text for key, _label, text in lighting.PRESETS if key == properties.preset)

    def execute(self, context):
        context.scene.aratasi.light_preset = self.preset
        lighting.apply_preset(context, self.preset)
        rescan(context)
        return {'FINISHED'}


class ARATASI_OT_material_set(bpy.types.Operator):
    """Give the selected objects this material"""
    bl_idname = "aratasi.material_set"
    bl_label = "Material"
    bl_options = {'REGISTER', 'UNDO'}

    preset: EnumProperty(items=[(key, value[0], "") for key, value in materials.PRESETS.items()])

    def execute(self, context):
        targets = [o for o in context.selected_objects if o.data and hasattr(o.data, "materials")]
        active = context.active_object
        if active is not None and active not in targets and hasattr(active.data, "materials"):
            targets.append(active)
        if not targets:
            self.report({'WARNING'}, "Select an object first")
            return {'CANCELLED'}
        material = materials.preset(self.preset)
        for obj in targets:
            materials.assign(obj, material)
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_rounded_edges(bpy.types.Operator):
    """Round the sharp edges a little, so they catch the light"""
    bl_idname = "aratasi.rounded_edges"
    bl_label = "Rounded edges"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            return {'CANCELLED'}
        modifier = next((m for m in obj.modifiers if m.type == 'BEVEL'), None)
        if modifier is None:
            modifier = obj.modifiers.new("Rounded edges", 'BEVEL')
            modifier.width = max(min(obj.dimensions) * 0.012, 0.001)
            modifier.segments = 3
        else:
            shown = not modifier.show_viewport
            modifier.show_viewport = modifier.show_render = shown
        return {'FINISHED'}


class ARATASI_OT_save_pose(bpy.types.Operator):
    """Remember where the selected objects are at this moment"""
    bl_idname = "aratasi.save_pose"
    bl_label = "Save pose"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        if context.mode == 'POSE':
            return bpy.ops.anim.keyframe_insert()
        targets = context.selected_objects or ([context.active_object] if context.active_object else [])
        if not targets:
            self.report({'WARNING'}, "Select an object first")
            return {'CANCELLED'}
        for obj in targets:
            motion.save_pose(obj, context.scene.frame_current)
        self.report({'INFO'}, "Pose saved at frame {:d}".format(context.scene.frame_current))
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_motion_style(bpy.types.Operator):
    bl_idname = "aratasi.motion_style"
    bl_label = "How it moves"
    bl_options = {'REGISTER', 'UNDO'}

    style: EnumProperty(items=motion.STYLES)

    @classmethod
    def description(cls, _context, properties):
        return next(text for key, _label, text in motion.STYLES if key == properties.style)

    def execute(self, context):
        targets = [o for o in (context.selected_objects or [context.active_object]) if o and motion.fcurves(o)]
        if not targets:
            self.report({'WARNING'}, "Save two poses first")
            return {'CANCELLED'}
        for obj in targets:
            motion.set_style(obj, self.style)
        return {'FINISHED'}


class ARATASI_OT_paint_color(bpy.types.Operator):
    """Paint with this colour"""
    bl_idname = "aratasi.paint_color"
    bl_label = "Colour"

    color: FloatVectorProperty(size=3, subtype='COLOR', min=0.0, max=1.0)

    def execute(self, context):
        paint = context.tool_settings.image_paint
        brush = paint.brush
        if brush is None:
            return {'CANCELLED'}
        unified = paint.unified_paint_settings
        owner = unified if unified.use_unified_color else brush
        owner.color = self.color
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_open_folder(bpy.types.Operator):
    """Open the folder rendered pictures are saved to"""
    bl_idname = "aratasi.open_renders"
    bl_label = "Open picture folder"

    def execute(self, context):
        path = os.path.dirname(bpy.path.abspath(context.scene.render.filepath)) or bpy.app.tempdir
        if not os.path.isdir(path):
            path = bpy.app.tempdir
        bpy.ops.wm.path_open(filepath=path)
        return {'FINISHED'}


classes = (
    ARATASI_OT_interface_set,
    ARATASI_OT_guide_toggle,
    ARATASI_OT_search,
    ARATASI_OT_render,
    ARATASI_OT_frame_camera,
    ARATASI_OT_render_quality,
    ARATASI_OT_doctor_fix,
    ARATASI_OT_doctor_show,
    ARATASI_OT_light_preset,
    ARATASI_OT_material_set,
    ARATASI_OT_rounded_edges,
    ARATASI_OT_save_pose,
    ARATASI_OT_motion_style,
    ARATASI_OT_paint_color,
    ARATASI_OT_open_folder,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
