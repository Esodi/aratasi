# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Top bar: menus, the six stages, search, Guide, Assistant, Focus and the Render button."""

import bpy

from . import brand, hooks, quality, stages, state

PROJECT_URL = "https://github.com/Esodi/aratasi"


def _draw_left(self, context):
    layout = self.layout
    screen = context.screen

    layout.menu("ARATASI_MT_app", text="", icon_value=brand.logo_icon())
    layout.menu("TOPBAR_MT_file")
    layout.menu("TOPBAR_MT_edit")
    layout.separator(type='LINE')

    if screen.show_fullscreen:
        layout.operator("screen.back_to_previous", icon='SCREEN_BACK', text="Back")
    else:
        # Nothing is highlighted in a workspace that is not one of the stages.
        current = stages.workspace_stage(context.workspace) if context.workspace else None
        row = layout.row(align=True)
        for key, label, _ in stages.STAGES:
            row.operator("aratasi.stage", text=label, depress=(key == current)).stage = key

    layout.separator(type='LINE')
    row = layout.row()
    row.ui_units_x = 12
    text = "Search or ask for anything" if state.data["assistant_enabled"] else "Search for anything"
    row.operator("aratasi.search", text=text, icon='VIEWZOOM')


def _draw_right(self, context):
    layout = self.layout
    screen = context.screen
    scene = context.window.scene

    if not screen.show_statusbar:
        layout.template_reports_banner()
        layout.template_running_jobs()

    layout.operator("aratasi.guide_toggle", text="Guide", icon='HELP', depress=state.data["guide"])
    # Focus view has no side column for the assistant to appear in.
    if not screen.show_fullscreen:
        layout.operator("aratasi.assistant_toggle", text="Assistant", icon='SHADERFX',
                        depress=state.data["assistant_enabled"])
    layout.operator("aratasi.focus", text="Focus", icon='FULLSCREEN_ENTER')
    layout.separator(type='LINE')

    if quality.is_rendering():
        layout.label(text="Rendering… Esc stops it", icon='RENDER_STILL')
        return
    estimate = quality.time_text(quality.estimate(scene))
    text = "Render picture" + (" · " + estimate if estimate else "")
    layout.operator("aratasi.render", text=text, icon='RENDER_STILL', depress=True).animation = False


def _upper_bar(self, context, _original):
    from .studio import shell
    if shell.enabled() and shell.is_studio(context.workspace) and not context.screen.show_fullscreen:
        # Beside the settings the view has its own controls: only say what this is.
        if context.region.alignment != 'RIGHT':
            self.layout.label(text="Every setting", icon_value=brand.logo_icon())
        else:
            self.layout.template_running_jobs()
        return
    if context.region.alignment == 'RIGHT':
        _draw_right(self, context)
    else:
        _draw_left(self, context)


def _return_button(self, context):
    """While every control is shown, offer the way back."""
    if context.region.alignment == 'RIGHT' and not state.is_simple():
        self.layout.operator("aratasi.interface_set", text="aratasi view", icon='LOOP_BACK').mode = 'SIMPLE'


def _help_menu(self, _context, _original):
    layout = self.layout
    layout.operator("aratasi.guide_toggle", text="Guide", icon='HELP')
    layout.operator("wm.search_menu", text="Find an Action...", icon='VIEWZOOM')
    layout.separator()
    layout.operator("wm.url_open", text="aratasi on GitHub", icon='URL').url = PROJECT_URL
    layout.operator("wm.save_userpref", text="Save Settings")
    layout.separator()
    layout.operator("wm.splash_about", text="About aratasi")


class ARATASI_MT_app(bpy.types.Menu):
    bl_label = "aratasi"

    def draw(self, _context):
        layout = self.layout
        layout.operator("wm.splash_about", text="About aratasi")
        layout.operator("wm.splash", text="Welcome Screen")
        layout.separator()
        layout.operator("screen.userpref_show", text="Preferences...", icon='PREFERENCES')
        layout.operator("aratasi.interface_set", text="Show Every Control").mode = 'FULL'
        layout.separator()
        layout.menu("TOPBAR_MT_render")
        layout.menu("TOPBAR_MT_window")
        layout.menu("TOPBAR_MT_help")


classes = (ARATASI_MT_app,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    hooks.override_draw("TOPBAR_HT_upper_bar", _upper_bar)
    hooks.override_draw("TOPBAR_MT_help", _help_menu)
    bpy.types.TOPBAR_HT_upper_bar.append(_return_button)


def unregister():
    bpy.types.TOPBAR_HT_upper_bar.remove(_return_button)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
