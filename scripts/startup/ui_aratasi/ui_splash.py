# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""First run, the welcome screen and About."""

import os

import bpy
from bpy.props import EnumProperty

from . import brand, guide, hardware, hooks, state

PROJECT_URL = "https://github.com/Esodi/aratasi"
LICENSE_URL = "https://www.gnu.org/licenses/gpl-3.0.html"
UPSTREAM_CREDITS_URL = "https://www.blender.org/about/credits/"

_KEYMAPS = {'CLASSIC': "Blender", 'MOUSE': "Industry_Compatible"}


def apply_keys(style):
    """Use one of the two keyboard layouts that ship with the program."""
    name = _KEYMAPS[style]
    for folder in bpy.utils.preset_paths("keyconfig"):
        path = os.path.join(folder, name + ".py")
        if os.path.exists(path):
            bpy.ops.preferences.keyconfig_activate(filepath=path)
            return True
    return False


class ARATASI_OT_use_gpu(bpy.types.Operator):
    """Use the graphics card for rendering"""
    bl_idname = "aratasi.use_gpu"
    bl_label = "Use the graphics card"

    def execute(self, context):
        state.put("use_gpu", not state.data["use_gpu"])
        if state.data["use_gpu"]:
            hardware.enable_gpu()
        hardware.use_gpu_in_scene(context.scene)
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_keys(bpy.types.Operator):
    bl_idname = "aratasi.keys"
    bl_label = "Shortcuts"

    style: EnumProperty(items=(
        ('CLASSIC', "Classic 3D", "G moves, R turns, S scales"),
        ('MOUSE', "Mouse first", "Shortcuts common to other 3D programs: W moves, E turns, R scales"),
    ))

    @classmethod
    def description(cls, _context, properties):
        return "G moves, R turns, S scales" if properties.style == 'CLASSIC' else \
            "Shortcuts common to other 3D programs: W moves, E turns, R scales"

    def execute(self, _context):
        if not apply_keys(self.style):
            self.report({'WARNING'}, "That keyboard layout is not installed")
            return {'CANCELLED'}
        state.put("keys", self.style)
        return {'FINISHED'}


class ARATASI_OT_first_run_finish(bpy.types.Operator):
    """Keep these choices and start"""
    bl_idname = "aratasi.first_run_finish"
    bl_label = "Start making"

    def execute(self, context):
        state.put("first_run_done", True)
        if state.data["use_gpu"]:
            hardware.enable_gpu()
        hardware.use_gpu_in_scene(context.scene)
        if not bpy.app.factory_startup:
            bpy.ops.wm.save_userpref()
        return {'FINISHED'}


def _setting(layout, title, detail):
    """One first-run row: words on the left, the control on the right."""
    split = layout.split(factor=0.62)
    words = split.column(align=True)
    words.label(text=title)
    sub = words.row()
    sub.active = False
    sub.label(text=detail)
    control = split.row(align=True)
    control.scale_y = 1.3
    return control


def _first_run(self, context, _original):
    layout = self.layout
    layout.operator_context = 'EXEC_DEFAULT'

    old_version = bpy.types.PREFERENCES_OT_copy_prev.previous_version()
    if bpy.types.PREFERENCES_OT_copy_prev.poll(context) and old_version:
        layout.operator(
            "preferences.copy_prev", text="Bring my settings from an earlier version")
        layout.separator(type='LINE')

    split = layout.split(factor=0.04)
    split.label()
    col = split.split(factor=0.96).column()

    _choices(col)

    col.separator()
    row = col.row()
    row.scale_y = 1.8
    row.operator("aratasi.first_run_finish", depress=True)
    sub = row.row()
    sub.operator_context = 'INVOKE_DEFAULT'
    sub.operator("wm.open_mainfile", text="Open a file")
    layout.separator()


def _layout_choice(control):
    simple = state.is_simple()
    control.operator("aratasi.interface_set", text=brand.STUDIO, depress=simple).mode = 'SIMPLE'
    control.operator("aratasi.interface_set", text="Classic", depress=not simple).mode = 'FULL'


def _in_preferences(self, _context):
    """First on the first page of the Preferences."""
    layout = self.layout.column()
    layout.use_property_split = False
    _layout_choice(_setting(layout, "Layout", brand.STUDIO + ": one scene fills the window. Classic: many panes."))
    layout.separator(type='LINE')


def _choices(col):
    """What to make, and the settings worth seeing on the first day."""
    _layout_choice(_setting(col, "Layout", brand.STUDIO + ": one scene. Classic: many panes."))
    col.separator(type='LINE')
    col.label(text="What are you making first?")
    row = col.row(align=True)
    row.scale_y = 2.2
    for key, label, _ in guide.PROJECTS:
        row.operator("aratasi.guide_project", text=label, depress=state.data["project"] == key).project = key
    col.separator(type='LINE')

    found = hardware.find_gpu()
    if found:
        memory = hardware.vram_gb()
        title = "Graphics card found: {:s}".format(hardware.gpu_label())
        if memory:
            title += ", {:.0f} GB".format(memory)
        control = _setting(col, title, "Rendering uses it. No setup needed.")
        on = state.data["use_gpu"]
        control.operator("aratasi.use_gpu", text="On" if on else "Off", depress=on)
    else:
        _setting(col, "No supported graphics card", "Rendering uses the processor, which is slower.")

    control = _setting(col, "Shortcuts", "You can change this at any time.")
    control.operator("aratasi.keys", text="Classic 3D", depress=state.data["keys"] == 'CLASSIC').style = 'CLASSIC'
    control.operator("aratasi.keys", text="Mouse first", depress=state.data["keys"] == 'MOUSE').style = 'MOUSE'

    control = _setting(col, "Guide", "Step by step through your first project.")
    on = state.data["guide"]
    control.operator("aratasi.guide_toggle", text="On" if on else "Off", depress=on)

    on = state.data["assistant_enabled"]
    control = _setting(col, "Assistant", "On, in a column of its own on the right." if on else
                       "Off. Turn it on for help in your own words.")
    control.operator("aratasi.assistant_toggle", text="On" if on else "Turn on", depress=on)


class ARATASI_OT_setup(bpy.types.Operator):
    """Change what you chose when you first started"""
    bl_idname = "aratasi.setup"
    bl_label = "Set Up aratasi"

    def invoke(self, context, _event):
        # Each choice applies as it is made, so there is nothing to confirm or cancel.
        return context.window_manager.invoke_popup(self, width=520)

    def draw(self, _context):
        layout = self.layout
        layout.operator_context = 'EXEC_DEFAULT'
        layout.label(text="Set Up aratasi")
        layout.separator(type='LINE')
        _choices(layout.column())
        layout.separator()

    def execute(self, _context):
        return {'FINISHED'}


def _welcome(self, context, original):
    if not state.data["first_run_done"]:
        _first_run(self, context, original)
        return
    layout = self.layout
    layout.operator_context = 'EXEC_DEFAULT'
    layout.emboss = 'PULLDOWN_MENU'

    split = layout.split()
    col = split.column()
    col.label(text="New")
    bpy.types.TOPBAR_MT_file_new.draw_ex(col, context, use_splash=True)

    col = split.column()
    title = col.row()
    if col.template_recent_files(rows=5):
        title.label(text="Recent")
    else:
        title.label(text="Getting started")
        col.operator("aratasi.guide_toggle", text="Guide on or off", icon='HELP')
        col.operator("wm.url_open", text="aratasi on GitHub", icon='URL').url = PROJECT_URL

    layout.separator(type='LINE')
    split = layout.split()
    col = split.column()
    row = col.row()
    row.operator_context = 'INVOKE_DEFAULT'
    row.operator("wm.open_mainfile", text="Open...", icon='FILE_FOLDER')
    col.operator("wm.recover_last_session", icon='RECOVER_LAST')
    col = split.column()
    sub = col.column()
    sub.operator_context = 'INVOKE_DEFAULT'  # A dialog: there is nothing to run without showing it.
    sub.operator("aratasi.setup", icon='PREFERENCES')
    col.operator("wm.splash_about", text="About aratasi", icon='INFO')
    layout.separator()


def _about(self, _context, _original):
    layout = self.layout
    layout.operator_context = 'EXEC_DEFAULT'
    split = layout.split(factor=0.65)

    col = split.column(align=True)
    scripts, program = brand.build_codes()
    col.label(text="aratasi {:s}{:s}".format(brand.VERSION, ", build {:s}".format(scripts) if scripts else ""), translate=False)
    col.label(text="Made by {:s}".format(brand.COMPANY), translate=False)
    col.label(text="Core {:s}".format(bpy.app.version_string), translate=False)
    col.label(text="Program of {:s}{:s}".format(
        bpy.app.build_date.decode("utf-8", "replace"),
        ", build {:s}".format(program) if program and program != scripts else ""), translate=False)
    col.separator(factor=2.0)
    col.label(text="aratasi is free software,")
    col.label(text="licensed under the GNU General Public License.")
    col.label(text="It is built on Blender, by the Blender")
    col.label(text="Foundation and contributors. aratasi is not")
    col.label(text="affiliated with or endorsed by them.")

    col = split.column(align=True)
    col.emboss = 'PULLDOWN_MENU'
    col.operator("wm.url_open", text="License", icon='URL').url = LICENSE_URL
    col.operator("wm.url_open", text="Source Code", icon='URL').url = PROJECT_URL
    col.operator("wm.url_open", text="Original Authors", icon='URL').url = UPSTREAM_CREDITS_URL


classes = (
    ARATASI_OT_use_gpu,
    ARATASI_OT_keys,
    ARATASI_OT_first_run_finish,
    ARATASI_OT_setup,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    hooks.override_draw("WM_MT_splash_quick_setup", _first_run)
    hooks.override_draw("WM_MT_splash", _welcome)
    hooks.override_draw("WM_MT_splash_about", _about)
    bpy.types.USERPREF_PT_interface_display.prepend(_in_preferences)


def unregister():
    bpy.types.USERPREF_PT_interface_display.remove(_in_preferences)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
