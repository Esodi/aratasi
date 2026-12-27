# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The assistant's own column, full height down the left of the 3D view, so that it
does not share one with the tools and settings on the right.

It is a settings editor marked as the assistant's (see ``state.is_assistant_column``),
split off the 3D view and closed again with the assistant.
"""

import bpy

from . import hooks, stages, state

_WIDTH = 330  # In interface units.
_SMALLEST_VIEW = 460  # Never squeeze the 3D view below this.


def find(screen):
    return next((area for area in screen.areas if state.is_assistant_column(area)), None)


def wanted():
    from .studio import shell  # The studio draws a column of its own.
    if shell.shown_anywhere():
        return False
    # An application template brings its own screens, which are left as they are.
    return state.data["assistant_enabled"] and state.is_simple() and not bpy.context.preferences.app_template


def sync(window):
    """Give the window's screen the column, or take it away, as the settings say."""
    if bpy.app.background or window is None or window.screen.show_fullscreen:
        return
    area = find(window.screen)
    if wanted() and area is None:
        _add(window)
        state.redraw()
    elif not wanted() and area is not None:
        # Closing an area redraws by itself. Refreshing the status bar in the same moment, as
        # ``state.redraw`` does, crashes the program.
        _remove(window, area)


def request(window):
    """
    :func:`sync` in a moment. Buttons must use this: closing the area a button is
    in while its click is still being handled would crash.
    """
    if bpy.app.background or window is None:
        return
    pointer = window.as_pointer()

    def later():
        try:
            found = next((w for w in bpy.context.window_manager.windows if w.as_pointer() == pointer), None)
            sync(found)
        except Exception:
            hooks.record_error("assistant column")
        return None

    bpy.app.timers.register(later, first_interval=0.05)


def _override(window, area):
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return bpy.context.temp_override(window=window, screen=window.screen, area=area, region=region)


def _add(window):
    screen = window.screen
    view = stages.view3d_area(screen)
    if view is None:
        return
    scale = bpy.context.preferences.system.ui_scale
    width = _WIDTH * scale
    if view.width - width < _SMALLEST_VIEW * scale:
        return  # No room: the panel stays in the column on the right.
    before = {area.as_pointer() for area in screen.areas}
    with _override(window, view):
        # With a factor under a half, the new area is the one on the left.
        if bpy.ops.screen.area_split(direction='VERTICAL', factor=width / view.width) != {'FINISHED'}:
            return
    area = next(a for a in screen.areas if a.as_pointer() not in before)
    area.type = 'PROPERTIES'
    space = area.spaces.active
    state.mark_assistant_column(space)
    space.outliner_sync = 'NEVER'
    space.show_region_header = False
    try:
        space.context = 'TOOL'
    except TypeError:
        pass  # The list of tabs is not ready yet; ``stages.prepare_editors`` runs again.

    def settle():
        try:
            stages.prepare_editors(screen)
            state.redraw()
        except Exception:
            hooks.record_error("assistant column")
        return None

    bpy.app.timers.register(settle, first_interval=0.1)


def _remove(window, area):
    with _override(window, area):
        if bpy.ops.screen.area_close.poll():
            bpy.ops.screen.area_close()
