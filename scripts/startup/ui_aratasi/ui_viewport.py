# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The viewport header and the labelled tool rail."""

import bpy
from bpy.app.translations import contexts as i18n_contexts, pgettext_iface as iface_

from . import hooks, stages

_BRUSHES = "brushes/essentials_brushes-mesh_{:s}.blend/Brush/{:s}"

_SCULPT_BRUSHES = (
    ("Draw", "Draw"), ("Inflate", "Inflate/Deflate"), ("Smooth", "Smooth"), ("Grab", "Grab"),
    ("Flatten", "Flatten/Contrast"), ("Crease", "Crease Polish"), ("Clay", "Clay Strips"),
)
_PAINT_BRUSHES = (
    ("Brush", "Paint Hard"), ("Soft brush", "Paint Soft"), ("Soften", "Blur"), ("Smear", "Smear"),
    ("Fill", "Fill"), ("Erase", "Erase Hard"),
)


def _view3d_header(self, context, _original):
    layout = self.layout
    view = context.space_data
    obj = context.active_object
    mode = 'OBJECT' if obj is None else obj.mode

    item = bpy.types.Object.bl_rna.properties["mode"].enum_items[mode]
    row = layout.row(align=True)
    row.operator_menu_enum(
        "object.mode_set", "mode",
        text=iface_(item.name, i18n_contexts.id_object), icon=item.icon)

    bpy.types.VIEW3D_MT_editor_menus.draw_collapsible(context, layout)
    layout.separator_spacer()

    if obj is not None and obj.type == 'MESH' and mode != 'EDIT':
        layout.label(text="{:s}, {:,d} points".format(obj.name, len(obj.data.vertices)))
        layout.separator_spacer()

    layout.prop(view.overlay, "show_overlays", icon='OVERLAY', text="")
    if mode == 'EDIT':
        layout.prop(view.shading, "show_xray", icon='XRAY', text="")
    row = layout.row(align=True)
    for value, label in (('SOLID', "Solid"), ('MATERIAL', "Preview"), ('RENDERED', "Rendered")):
        row.prop_enum(view.shading, "type", value, text=label, icon='NONE')


def _icon(handle):
    from bl_ui.space_toolsystem_common import ToolSelectPanelHelper
    return ToolSelectPanelHelper._icon_value_from_icon_handle(handle)


class _Rail:
    """Draws the rail's buttons; icons only when someone has made it narrow."""

    def __init__(self, layout, context):
        region = context.region
        self.wide = region.width / context.preferences.system.ui_scale >= 76
        self.column = layout.column()
        self.column.scale_y = 2.0
        tool = context.workspace.tools.from_space_view3d_mode(context.mode, create=False)
        self.active_tool = tool.idname if tool else ""

    def text(self, label):
        return label if self.wide else ""

    def tool(self, label, idname, handle):
        op = self.column.operator(
            "wm.tool_set_by_id", text=self.text(label), depress=self.active_tool == idname, icon_value=_icon(handle))
        op.name = idname

    def brush(self, label, kind, asset, active_name):
        # Without a label there is nothing to tell brushes apart, so keep the text.
        op = self.column.operator("brush.asset_activate", text=label, depress=active_name == asset)
        op.asset_library_type = 'ESSENTIALS'
        op.relative_asset_identifier = _BRUSHES.format(kind, asset)

    def gap(self):
        self.column.separator(factor=0.4)


def _transform_tools(rail):
    rail.tool("Move", "builtin.move", "ops.transform.translate")
    rail.tool("Turn", "builtin.rotate", "ops.transform.rotate")
    rail.tool("Scale", "builtin.scale", "ops.transform.resize")


def _tool_rail(self, context, original):
    mode = context.mode
    if mode not in {'OBJECT', 'EDIT_MESH', 'SCULPT', 'PAINT_TEXTURE', 'POSE'}:
        original(self, context)  # Curves, weight painting and so on keep their full toolbars.
        return

    stage = stages.current_stage(context)
    rail = _Rail(self.layout, context)
    col = rail.column

    if mode == 'OBJECT':
        rail.tool("Select", "builtin.select_box", "ops.generic.select_box")
        _transform_tools(rail)
        rail.gap()
        if stage == 'LIGHT':
            col.operator_menu_enum("object.light_add", "type", text=rail.text("Lamp"), icon='LIGHT')
        else:
            col.operator("wm.call_menu", text=rail.text("Add"), icon='ADD').name = "VIEW3D_MT_add"
        if stage == 'ANIMATE':
            col.operator("aratasi.save_pose", text=rail.text("Save pose"), icon='KEY_HLT')
        elif context.active_object is not None and context.active_object.type == 'MESH':
            col.operator("object.mode_set", text=rail.text("Edit points"), icon='EDITMODE_HLT').mode = 'EDIT'
    elif mode == 'EDIT_MESH':
        rail.tool("Select", "builtin.select_box", "ops.generic.select_box")
        _transform_tools(rail)
        rail.gap()
        col.operator("wm.call_menu", text=rail.text("Add"), icon='ADD').name = "VIEW3D_MT_mesh_add"
        rail.tool("Extrude", "builtin.extrude_region", "ops.mesh.extrude_region_move")
        rail.tool("Inset", "builtin.inset_faces", "ops.mesh.inset")
        rail.tool("Round", "builtin.bevel", "ops.mesh.bevel")
        rail.tool("Cut loop", "builtin.loop_cut", "ops.mesh.loopcut_slide")
        rail.gap()
        col.operator("object.mode_set", text=rail.text("Done"), icon='CHECKMARK').mode = 'OBJECT'
    elif mode == 'SCULPT':
        brush = context.tool_settings.sculpt.brush
        for label, asset in _SCULPT_BRUSHES:
            rail.brush(label, "sculpt", asset, brush.name if brush else "")
        rail.gap()
        rail.brush("Mask", "sculpt", "Mask", brush.name if brush else "")
    elif mode == 'PAINT_TEXTURE':
        brush = context.tool_settings.image_paint.brush
        for label, asset in _PAINT_BRUSHES:
            rail.brush(label, "texture", asset, brush.name if brush else "")
    elif mode == 'POSE':
        _transform_tools(rail)
        rail.gap()
        col.operator("aratasi.save_pose", text=rail.text("Save pose"), icon='KEY_HLT')


def register():
    hooks.override_draw("VIEW3D_HT_header", _view3d_header)
    hooks.override_draw("VIEW3D_PT_tools_active", _tool_rail)


def unregister():
    pass  # hooks.unregister() restores the originals.
