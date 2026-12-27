# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The studio's colours for everything the program draws itself: the light behind the scene,
outlines of chosen things, pop-ups, dialogs and the editors in the workshop.
"""

import os

import bpy

from .. import brand
from . import look


def _day_theme(context):
    """The light theme that ships with the program, as a base for ours."""
    import _rna_xml as rna_xml
    for folder in bpy.utils.preset_paths("interface_theme"):
        for name in os.listdir(folder):
            if name.lower().endswith("_light.xml"):
                rna_xml.xml_file_run(
                    context, os.path.join(folder, name), bpy.types.USERPREF_MT_interface_theme_presets.preset_xml_map)
                return True
    return False


def _view(theme):
    view = theme.view_3d
    put = brand._put
    colors = look.palette()
    gradient = view.space.gradients
    gradient.background_type = 'RADIAL'
    gradient.high_gradient = look.srgb(colors["backdrop"])
    gradient.gradient = look.srgb(colors["backdrop_edge"])
    for name in ("object_selected", "object_active", "vertex_select", "edge_select", "edge_mode_select",
                 "face_mode_select", "bone_pose", "bone_pose_active", "text_strip_cursor"):
        put(view, name, colors["accent"])
    for name in ("vertex_active", "editmesh_active"):
        put(view, name, colors["point"])
    put(view, "face_select", colors["accent"])
    put(view, "grid", colors["grid"])
    if not look.is_night():
        # The axes on the floor, dark enough to be seen on a light one.
        put(theme.user_interface, "axis_x", "#D8404F")
        put(theme.user_interface, "axis_y", "#4C9A2A")
        for name in ("wire_edit", "wire", "vertex", "face_dot", "facedot"):
            put(view, name, "#4B5551")


def _popups(theme):
    colors = look.palette()
    put = brand._put
    interface = theme.user_interface
    paper, ink, accent = colors["paper"], colors["ink"], colors["accent"]
    for name in ("wcol_menu_back", "wcol_tooltip", "wcol_box"):
        put(interface, name + ".inner", paper)
        put(interface, name + ".outline", colors["line"])
        put(interface, name + ".text", ink)
    for name in ("wcol_regular", "wcol_tool", "wcol_text", "wcol_num", "wcol_numslider", "wcol_menu", "wcol_radio",
                 "wcol_toggle", "wcol_option", "wcol_toolbar_item", "wcol_tab", "wcol_pie_menu"):
        put(interface, name + ".inner", colors["well"])
        put(interface, name + ".outline", colors["line"])
        put(interface, name + ".text", ink)
        put(interface, name + ".inner_sel", accent)
        put(interface, name + ".text_sel", colors["on_accent"])
        widget = getattr(interface, name, None)
        if widget is not None:
            widget.roundness = 0.6
    put(interface, "wcol_option.text_sel", ink)
    put(interface, "wcol_numslider.item", colors["tint"])
    for name in ("wcol_menu_item", "wcol_pulldown", "wcol_list_item"):
        put(interface, name + ".text", ink)
        put(interface, name + ".inner_sel", accent)
        put(interface, name + ".text_sel", colors["on_accent"])
    interface.wcol_menu_back.roundness = 0.5
    put(interface, "widget_text_cursor", accent)


def _editors(theme):
    """The same light in the editors of the workshop."""
    colors = look.palette()
    put = brand._put
    for name in ("node_editor", "dopesheet_editor", "graph_editor", "image_editor", "sequence_editor", "text_editor",
                 "nla_editor", "properties", "outliner", "topbar", "statusbar", "preferences", "file_browser", "info", "console"):
        editor = getattr(theme, name, None)
        if editor is None:
            continue
        put(editor, "space.back", colors["paper" if name in {"text_editor", "properties", "outliner"} else "backdrop"])
        put(editor, "space.header", colors["paper"])
        for word in ("title", "text", "text_hi", "header_text", "header_text_hi"):
            put(editor, "space." + word, colors["ink"])
        put(editor, "grid", colors["line"])
    # The names of what is chosen, in the list of the classic layout.
    for name in ("active_object", "selected_object"):
        put(theme.outliner, name, colors["accent"])
    for name in ("active", "selected_highlight"):
        put(theme.outliner, name, colors["tint"])
    nodes = theme.node_editor
    if not look.is_night():
        paper = look.srgb(colors["paper"])
        for prop in nodes.bl_rna.properties:
            if prop.identifier.endswith(("_node", "_zone")) and prop.type == 'FLOAT':
                value = list(getattr(nodes, prop.identifier))
                # Pale enough for dark words, and still told apart by colour.
                value[:3] = [v * 0.4 + white * 0.6 for v, white in zip(value, paper)]
                setattr(nodes, prop.identifier, value)
        put(nodes, "node_backdrop", colors["paper"])
    put(theme, "common.anim.playhead", colors["accent"])
    put(theme, "common.anim.keyframe", colors["quiet"])
    put(theme, "common.anim.keyframe_selected", colors["accent"])
    put(theme, "dopesheet_editor.summary", colors["tint"])
    for name in ("channels", "channels_sub", "channel_group", "channel", "channel_selected", "channel_group_active"):
        put(theme, "common.anim." + name, colors["tint" if "active" in name or "selected" in name else "well"])
    for part in ("channels", "scrubbing", "sidebars"):
        put(theme.regions, part + ".back", colors["paper"])
        for word in ("text", "text_selected"):
            put(theme.regions, part + "." + word, colors["ink"])
    put(theme.regions, "sidebars.tab_back", colors["well"])
    put(theme.regions, "asset_shelf.back", colors["paper"])
    put(theme.regions, "asset_shelf.header_back", colors["well"])


def apply():
    """Dress the program in the look that is chosen."""
    context = bpy.context
    preferences = context.preferences
    dirty = preferences.is_dirty
    if look.is_night():
        bpy.ops.preferences.reset_default_theme()
        brand.apply_theme()
    elif _day_theme(context):
        brand._recolor(preferences.themes[0])
    theme = preferences.themes[0]
    _view(theme)
    _popups(theme)
    _editors(theme)
    preferences.is_dirty = dirty
