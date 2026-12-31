# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The studio: aratasi's own screen.

One scene fills the window, with your things standing on its floor and light falling on them. There are
no panes, no bars and no rows of tabs. Everything around the scene is drawn here:

- :mod:`look` colours, :mod:`paint` drawing, :mod:`glyphs` icons, :mod:`thumbs` small pictures
- :mod:`ui` controls, :mod:`canvas` pointer and keyboard, :mod:`shell` the window
- :mod:`work` what the controls do, :mod:`hand` the one tool, :mod:`handles` on the chosen thing
- :mod:`parts`, :mod:`tree`, :mod:`floor`, :mod:`film`, :mod:`finish`, :mod:`home`, :mod:`talk` what is on screen

It is built on what the program offers to scripts, so it needs no change of the program itself.
If it cannot start, the plain screens of ``ui_aratasi`` are used.
"""

import bpy
from bpy.app.handlers import persistent

from .. import seldom
from . import canvas, film, finish, floor, hand, handles, home, look, menus, paint, parts, shell, skin, talk, thumbs, tree, ui, voice, work


@persistent
def _file_read(*_args):
    paint.forget_words()  # Its fonts were unloaded, and their numbers may mean other fonts now.
    seldom.forget()
    voice.forget()
    film.forget()  # The pictures of poses belong to the file that was open.


def _prepare(drawn):
    paint.check_fonts()
    if home.shown():
        from .. import assistant
        if any(one.busy for one in assistant.conversations()):
            home.hide()  # What it makes is in the scene.
    thumbs.new_frame()
    parts.forget_sheets()
    if ui.io.open not in {"picture"} and home.shown() and ui.io.open not in {None, "talk", "find"}:
        ui.io.close()


class ARATASI_OT_studio_back(bpy.types.Operator):
    """Close this and go back to your scene"""
    bl_idname = "aratasi.studio_back"
    bl_label = "Back to your scene"

    def execute(self, context):
        from .. import state
        if not state.is_simple():
            state.put("interface", 'SIMPLE')
            shell.enter()
        else:
            shell.back()
        return {'FINISHED'}


def _back_button(self, context):
    """In the headers of the editors that fill the window. Beside the settings, the view itself has the button."""
    if shell.place() != 'WORKSHOP' or not shell.is_studio(context.workspace) or context.window.parent is not None:
        return
    self.layout.operator("aratasi.studio_back", icon='BACK', depress=True)
    self.layout.separator()


_HEADERS = ("NODE_HT_header", "IMAGE_HT_header", "GRAPH_HT_header", "DOPESHEET_HT_header", "SEQUENCER_HT_header",
            "TEXT_HT_header", "PROPERTIES_HT_header", "OUTLINER_HT_header", "INFO_HT_header", "NLA_HT_header")


def start(*, greet):
    """Open the studio in the first window. ``greet`` shows the home page first."""
    if greet:
        home.show()
    else:
        home.hide()
    home.go_on(greet)
    shell.enter()


def register():
    canvas.scene_parts[:] = [floor.draw]
    canvas.parts[:] = [
        _prepare, finish.mat, home.draw, tree.names, handles.draw_lamps, handles.draw, handles.draw_points,
        parts.stage_list, tree.panel, parts.header, parts.guide_note, parts.card, parts.bench, parts.strip, parts.health,
        parts.invitation, parts.objects_button, parts.view_pill, talk.column, parts.wait_note, parts.toast,
        tree.entry_sheet, parts.view_sheet, parts.bring_sheet, parts.menu_sheet, parts.materials_sheet, parts.color_sheet,
        parts.workshop_sheet, finish.send_sheet, voice.choices, voice.panel, talk.setup_sheet, finish.sheet, parts.context_sheet, parts.find_sheet,
        home.choice,
    ]
    bpy.app.handlers.load_post.insert(0, _file_read)
    shell.hide_brush_shelf()
    canvas.register()
    thumbs.register()
    finish.register()
    hand.register()
    menus.register()
    tree.register()
    bpy.utils.register_class(ui.ARATASI_OT_studio_step)
    bpy.utils.register_class(ARATASI_OT_studio_back)
    for name in _HEADERS:
        header = getattr(bpy.types, name, None)
        if header is not None:
            header.prepend(_back_button)


def unregister():
    for name in _HEADERS:
        header = getattr(bpy.types, name, None)
        if header is not None:
            header.remove(_back_button)
    bpy.utils.unregister_class(ARATASI_OT_studio_back)
    bpy.utils.unregister_class(ui.ARATASI_OT_studio_step)
    tree.unregister()
    menus.unregister()
    hand.unregister()
    finish.unregister()
    thumbs.unregister()
    canvas.unregister()
    bpy.app.handlers.load_post.remove(_file_read)
    shell.show_brush_shelf()
    film.forget()
    voice.forget()
