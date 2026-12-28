# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The right hand side: what is in the scene, and the few settings that matter now."""

import textwrap

import bpy
from bpy.props import EnumProperty, FloatProperty, PointerProperty

from . import (
    assistant, column, guide, hardware, hooks, icons, lighting, materials, motion, quality, stages, state)


class AratasiScene(bpy.types.PropertyGroup):
    def _adjust(self, _context):
        lighting.adjust(self.id_data, self.brightness, self.softness)

    light_preset: EnumProperty(items=lighting.PRESETS)
    brightness: FloatProperty(
        name="Brightness", subtype='PERCENTAGE', default=100.0, min=0.0, max=300.0, soft_max=200.0, update=_adjust)
    softness: FloatProperty(
        name="Softness", subtype='PERCENTAGE', default=50.0, min=0.0, max=100.0, update=_adjust)


def _wrapped(layout, context, text, *, icon='NONE'):
    """A label broken into as many lines as the panel needs."""
    width = max(int(context.region.width / context.preferences.system.ui_scale / 7.0) - 4, 16)
    col = layout.column(align=True)
    for index, line in enumerate(textwrap.wrap(text, width)):
        col.label(text=line, icon=icon if index == 0 else ('BLANK1' if icon != 'NONE' else 'NONE'))


def _heading(layout, text):
    layout.separator(factor=0.5)
    layout.label(text=text)


def _all_settings(layout, text="All settings"):
    layout.separator()
    row = layout.row()
    row.scale_y = 1.3
    row.operator("aratasi.interface_set", text=text, icon='PREFERENCES').mode = 'FULL'


# -----------------------------------------------------------------------------
# One function per stage

_SWATCHES = (
    ("Oak", "#C29661"), ("Walnut", "#6B4A30"), ("White", "#F3F1EA"),
    ("Pine", "#17664F"), ("Red", "#FF5A6E"), ("Ink", "#111619"),
)

def _draw_material(layout, context, obj):
    _heading(layout, "Material")
    material = obj.active_material
    socket = materials.base_color_socket(material)
    row = layout.row(align=True)
    row.scale_y = 1.3
    if socket is not None:
        swatch = row.row(align=True)
        swatch.ui_units_x = 2
        swatch.prop(socket, "default_value", text="")
    row.menu("ARATASI_MT_materials", text=material.name if material else "Choose a material")


def _draw_model(layout, context):
    obj = context.active_object
    if obj is None or not obj.select_get():
        _wrapped(layout, context, "Nothing selected. Click an object, or press Add on the left.", icon='INFO')
        return
    row = layout.row()
    row.scale_y = 1.3
    row.prop(obj, "name", text="")

    if obj.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}:
        _heading(layout, "Size")
        col = layout.column(align=True)
        for index, label in enumerate(("Width", "Depth", "Height")):
            col.prop(obj, "dimensions", index=index, text=label)
    _heading(layout, "Position")
    col = layout.column(align=True)
    for index, label in enumerate("XYZ"):
        col.prop(obj, "location", index=index, text=label)

    if obj.type == 'MESH':
        _draw_material(layout, context, obj)
        _heading(layout, "Rounded edges")
        bevel = next((m for m in obj.modifiers if m.type == 'BEVEL'), None)
        row = layout.row(align=True)
        if bevel is not None:
            row.prop(bevel, "width", text="")
        on = bevel is not None and bevel.show_viewport
        row.operator("aratasi.rounded_edges", text="On" if on else "Off", depress=on)
        row = layout.row(align=True)
        row.operator("object.shade_smooth", text="Smooth look")
        row.operator("object.shade_flat", text="Flat look")
    elif obj.type == 'LIGHT':
        _draw_lamp(layout, obj)
    elif obj.type == 'CAMERA':
        _heading(layout, "Lens")
        layout.prop(obj.data, "lens", text="Length")
        layout.operator("view3d.camera_to_view", text="Move camera to this view")


def _draw_brush(layout, context, paint, *, color=False):
    from bl_ui.properties_paint_common import UnifiedPaintPanel

    brush = paint.brush
    if brush is None:
        layout.label(text="Choose a brush on the left")
        return
    layout.label(text=brush.name, icon='BRUSH_DATA')
    if color:
        _heading(layout, "Colour")
        grid = layout.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
        for name, swatch in _SWATCHES:
            operator = grid.operator("aratasi.paint_color", text=name, icon_value=icons.swatch(swatch))
            operator.color = materials.hex_color(swatch)[:3]
        row = layout.row()
        row.scale_y = 1.3
        UnifiedPaintPanel.prop_unified_color(row, context, brush, "color", text="")
    col = layout.column(align=True)
    UnifiedPaintPanel.prop_unified(
        col, context, brush, "size", unified_name="use_unified_size", text="Size", slider=True, header=True)
    UnifiedPaintPanel.prop_unified(
        col, context, brush, "strength", unified_name="use_unified_strength", text="Strength", slider=True,
        header=True)


def _draw_sculpt(layout, context):
    obj = context.active_object
    if context.mode != 'SCULPT':
        _wrapped(layout, context, "Press Sculpt at the top to start sculpting.", icon='INFO')
        return
    _draw_brush(layout, context, context.tool_settings.sculpt)
    _heading(layout, "Detail")
    layout.label(text="{:,d} points".format(len(obj.data.vertices)))
    row = layout.row(align=True)
    row.operator("aratasi.sculpt_detail", text="Less").action = 'LESS'
    row.operator("aratasi.sculpt_detail", text="More detail").action = 'MORE'
    _wrapped(layout, context, "More detail uses more memory.")


def _draw_paint(layout, context):
    obj = context.active_object
    if obj is None or obj.type != 'MESH':
        _wrapped(layout, context, "Click an object to paint on it.", icon='INFO')
        return
    if stages.paint_image(obj) is None:
        box = layout.box()
        _wrapped(box, context, "{:s} has nothing to paint on yet.".format(obj.name), icon='ERROR')
        row = box.row()
        row.scale_y = 1.5
        row.operator_context = 'INVOKE_DEFAULT'
        row.operator("aratasi.paint_setup", text="Set up painting", depress=True)
        return
    if context.mode != 'PAINT_TEXTURE':
        _wrapped(layout, context, "Press Paint at the top to start painting.", icon='INFO')
        return
    _draw_brush(layout, context, context.tool_settings.image_paint, color=True)


def _draw_animate(layout, context):
    scene = context.scene
    obj = context.active_object
    if obj is None:
        _wrapped(layout, context, "Click an object to animate it.", icon='INFO')
        return
    layout.label(text=obj.name, icon='OBJECT_DATA')
    frames = motion.pose_frames(obj)
    if frames:
        text = "{:d} saved {:s}".format(len(frames), "pose" if len(frames) == 1 else "poses")
        layout.label(text=text + (", one is at this frame" if scene.frame_current in frames else ""))
    else:
        _wrapped(layout, context, "Save a pose, go to a later frame, move it and save again.")
    row = layout.row()
    row.scale_y = 1.4
    row.operator("aratasi.save_pose", icon='KEY_HLT', depress=True)

    _heading(layout, "How it moves")
    row = layout.row(align=True)
    for key, label, _ in motion.STYLES:
        row.operator("aratasi.motion_style", text=label).style = key

    _heading(layout, "Time")
    col = layout.column(align=True)
    col.prop(scene, "frame_current", text="Frame")
    col.prop(scene, "frame_end", text="Last frame")
    playing = context.screen.is_animation_playing
    layout.operator("screen.animation_play", text="Stop" if playing else "Play",
                    icon='PAUSE' if playing else 'PLAY')


def _draw_lamp(layout, obj):
    light = obj.data
    _heading(layout, obj.name)
    col = layout.column(align=True)
    col.prop(light, "color", text="")
    col.prop(light, "energy", text="Power")
    if light.type == 'AREA':
        col.prop(light, "size", text="Size")
    elif light.type == 'SUN':
        col.prop(light, "angle", text="Softness")
    else:
        col.prop(light, "shadow_soft_size", text="Size")


def _draw_light(layout, context):
    settings = context.scene.aratasi
    _heading(layout, "Start from")
    col = layout.column(align=True)
    col.scale_y = 1.4
    has_ours = any(o.type == 'LIGHT' and "aratasi_light" in o for o in context.scene.objects)
    for key, label, _ in lighting.PRESETS:
        col.operator("aratasi.light_preset", text=label,
                     depress=lighting.preset_in_use(context.scene) and settings.light_preset == key).preset = key
    if has_ours:
        col = layout.column(align=True)
        col.prop(settings, "brightness", slider=True)
        col.prop(settings, "softness", slider=True)
    obj = context.active_object
    if obj is not None and obj.type == 'LIGHT':
        _draw_lamp(layout, obj)


def _draw_render(layout, context):
    scene = context.scene
    render = scene.render
    _heading(layout, "Quality")
    col = layout.column(align=True)
    col.scale_y = 1.4
    current = next(
        (key for key, value in quality._SETTINGS.items()
         if render.engine == 'CYCLES' and scene.cycles.samples == value[0]), None)
    for key, label, _ in quality.LEVELS:
        estimate = quality.time_text(quality.estimate(scene, key))
        col.operator(
            "aratasi.render_quality", text=label + ("  ·  " + estimate if estimate else ""),
            depress=current == key).level = key
    if current is None:
        _wrapped(layout, context, "This file uses its own render settings.")

    _heading(layout, "Size")
    col = layout.column(align=True)
    col.prop(render, "resolution_x", text="Width")
    col.prop(render, "resolution_y", text="Height")
    if scene.camera is None:
        _wrapped(layout, context, "There is no camera yet. Rendering adds one.", icon='INFO')
    else:
        layout.operator("aratasi.frame_camera", icon='VIEW_CAMERA')

    layout.separator()
    col = layout.column()
    col.scale_y = 1.4
    col.operator("aratasi.render", text="Render picture", icon='RENDER_STILL', depress=True).animation = False
    col.operator("aratasi.render", text="Render film", icon='RENDER_ANIMATION').animation = True
    layout.operator("render.view_show", text="Show last picture", icon='IMAGE_DATA')


_STAGE_DRAW = {
    'MODEL': _draw_model,
    'SCULPT': _draw_sculpt,
    'PAINT': _draw_paint,
    'ANIMATE': _draw_animate,
    'LIGHT': _draw_light,
    'RENDER': _draw_render,
}


def _draw_guide(layout, context):
    box = layout.box()
    row = box.row()
    row.operator_menu_enum(
        "aratasi.guide_project", "project", text=guide.TITLES.get(state.data["project"], "Make a chair"))
    row.operator("aratasi.guide_toggle", text="", icon='X', emboss=False)
    current = guide.current_step(context)
    for index, step in enumerate(guide.steps()):
        done = guide.is_done(context, index)
        if index != current:
            row = box.row()
            row.active = not done
            row.label(text=step.title, icon='CHECKMARK' if done else 'RADIOBUT_OFF')
            continue
        inner = box.box()
        inner.label(text=step.title, icon='RADIOBUT_ON')
        _wrapped(inner, context, step.why)
        row = inner.row()
        row.scale_y = 1.4
        row.operator("aratasi.guide_do", text=step.do_label, depress=True).index = index
        row = inner.row(align=True)
        row.operator("aratasi.guide_how", text="Show me how").index = index
        if step.done is None:
            row.operator("aratasi.guide_tick", text="Done").index = index
    if current is None:
        _wrapped(box, context, "You made it. Choose another project above.", icon='FUND')


def _assistant_has_no_column(context):
    """The window is too narrow for two columns: the assistant joins the one on the right."""
    return state.data["assistant_enabled"] and column.find(context.screen) is None


class ARATASI_PT_side(bpy.types.Panel):
    """The right hand column (guide and the settings of the stage), and the assistant's own column"""
    bl_label = "Settings"
    # The settings editor's tool tab shows the viewport's "Tool" panels, and unlike
    # the other tabs it has no title row naming the scene.
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Tool"
    bl_options = {'HIDE_HEADER'}

    @classmethod
    def poll(cls, context):
        if context.area is None or context.area.type != 'PROPERTIES' or not state.is_simple():
            return False
        if state.is_assistant_column(context.area):
            return True
        return state.column_fits(context) or _assistant_has_no_column(context)

    def draw(self, context):
        layout = self.layout
        layout.use_property_split = False
        layout.use_property_decorate = False
        try:
            self._draw_column(layout, context)
        except Exception:
            # A half drawn column would leave no way to anything: say so and offer every control.
            hooks.record_error("side panel")
            layout.label(text="Part of this could not be shown.", icon='ERROR')
            _all_settings(layout, "All settings")

    def _draw_column(self, layout, context):
        if state.is_assistant_column(context.area):
            assistant.draw_panel(layout, context)
            return
        if _assistant_has_no_column(context):
            assistant.draw_panel(layout, context)
            layout.separator()
        if not state.column_fits(context):
            return
        if state.data["guide"]:
            _draw_guide(layout, context)
            layout.separator()
        stage = stages.current_stage(context)
        _STAGE_DRAW[stage](layout, context)
        _all_settings(layout, "All brush settings" if stage in {'SCULPT', 'PAINT'} else "All settings")


# -----------------------------------------------------------------------------
# Built-in editors

class ARATASI_MT_materials(bpy.types.Menu):
    bl_label = "Materials"

    def draw(self, _context):
        layout = self.layout
        for key, value in materials.PRESETS.items():
            layout.operator("aratasi.material_set", text=value[0], icon_value=icons.swatch(value[1])).preset = key


def _properties_header(self, context, original):
    if state.is_assistant_column(context.area):
        return
    if context.space_data.context != 'TOOL' or not state.column_fits(context):
        original(self, context)
        return
    self.layout.label(text=stages.LABELS[stages.current_stage(context)])


def _properties_tabs(self, context, original):
    if state.is_assistant_column(context.area):
        return
    if context.space_data.context != 'TOOL' or not state.column_fits(context):
        # Not our column, for example another tab in a file made elsewhere: keep the tabs,
        # so there is a way back.
        original(self, context)
        return
    col = self.layout.column()
    col.scale_x = col.scale_y = 1.4
    col.operator("aratasi.interface_set", text="", icon='PREFERENCES').mode = 'FULL'


def _outliner_header(self, context, _original):
    layout = self.layout
    layout.label(text="In this scene")
    layout.separator_spacer()
    layout.prop(context.space_data, "filter_text", icon='VIEWZOOM', text="")


classes = (
    AratasiScene,
    ARATASI_MT_materials,
    ARATASI_PT_side,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.aratasi = PointerProperty(type=AratasiScene)
    hooks.override_draw("PROPERTIES_HT_header", _properties_header)
    hooks.override_draw("PROPERTIES_PT_navigation_bar", _properties_tabs)
    hooks.override_draw("OUTLINER_HT_header", _outliner_header)
    hooks.clear_tool_tab()


def unregister():
    del bpy.types.Scene.aratasi
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
