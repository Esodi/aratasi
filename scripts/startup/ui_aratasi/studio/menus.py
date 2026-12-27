# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
All tools: every menu the program has for what is going on now, behind one button that is
always on screen. The bench and the card have what is used most, this has the rest.
"""

import bpy

from . import shell, ui


class ARATASI_OT_studio_open(bpy.types.Operator):
    """Open another part of the program"""
    bl_idname = "aratasi.studio_open"
    bl_label = "Open"
    bl_options = {'INTERNAL'}

    what: bpy.props.EnumProperty(items=(
        ('SETTINGS', "Every Setting", "The full settings of what is chosen, beside the view"),
        ('WORKSHOP', "Workshop", "The expert editors, one at a time"),
        ('CLASSIC', "Classic Layout", "Many panes at once, as older tutorials show them")))

    @classmethod
    def description(cls, _context, properties):
        return properties.bl_rna.properties["what"].enum_items[properties.what].description

    def execute(self, context):
        from . import parts
        if self.what == 'SETTINGS':
            shell.open_settings()
        elif self.what == 'WORKSHOP':
            ui.io.open = "workshop"
        else:
            parts.classic(context)
        return {'FINISHED'}


class ARATASI_MT_view_aids(bpy.types.Menu):
    bl_label = "Show and Snap"

    def draw(self, context):
        layout = self.layout
        space, tools = context.space_data, context.tool_settings
        if space is None or space.type != 'VIEW_3D':
            return
        layout.prop(tools, "use_snap", text="Snap While Moving")
        layout.prop_menu_enum(tools, "snap_elements", text="Snap To")
        if context.mode == 'OBJECT':
            layout.prop(tools, "use_proportional_edit_objects", text="Neighbours Follow")
        elif context.mode.startswith('EDIT'):
            layout.prop(tools, "use_proportional_edit", text="Neighbours Follow")
        layout.prop_menu_enum(context.scene.transform_orientation_slots[0], "type", text="Directions")
        layout.prop_menu_enum(tools, "transform_pivot_point", text="Turn Around")
        layout.separator()
        layout.prop(space.shading, "show_xray", text="See Through")
        layout.prop(space.overlay, "show_wireframes", text="Show Edges")
        layout.prop(space.overlay, "show_face_orientation", text="Show Which Side Is Out")


class ARATASI_MT_all_tools(bpy.types.Menu):
    bl_label = "All Tools"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        if context.mode == 'OBJECT':
            layout.menu("VIEW3D_MT_add", icon='ADD')
            layout.menu("VIEW3D_MT_object", icon='OBJECT_DATA')
            layout.menu("VIEW3D_MT_select_object", icon='RESTRICT_SELECT_OFF')
            layout.menu("VIEW3D_MT_view", icon='HIDE_OFF')
        else:
            layout.menu_contents("VIEW3D_MT_editor_menus")
        layout.menu("ARATASI_MT_view_aids", icon='SNAP_ON')
        layout.separator()
        layout.menu("TOPBAR_MT_edit", icon='LOOP_BACK')
        layout.menu("TOPBAR_MT_file_import", text="Import", icon='IMPORT')
        layout.menu("TOPBAR_MT_file_export", text="Export", icon='EXPORT')
        layout.menu("TOPBAR_MT_render", icon='RENDER_STILL')
        layout.separator()
        layout.operator("aratasi.studio_open", text="Every Setting", icon='PROPERTIES').what = 'SETTINGS'
        layout.operator("aratasi.studio_open", text="Workshop", icon='TOOL_SETTINGS').what = 'WORKSHOP'
        layout.operator("aratasi.studio_open", text="Classic Layout", icon='WINDOW').what = 'CLASSIC'
        layout.separator()
        layout.operator("wm.search_menu", text="Search Every Command...", icon='VIEWZOOM')


def show(_context=None):
    """At the pointer, from the main loop."""
    ui.io.close()
    shell.later(lambda: bpy.ops.wm.call_menu(name=ARATASI_MT_all_tools.__name__), 0.02)


classes = (ARATASI_OT_studio_open, ARATASI_MT_view_aids, ARATASI_MT_all_tools)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
