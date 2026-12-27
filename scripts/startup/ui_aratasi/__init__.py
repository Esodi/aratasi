# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The aratasi interface.

Everything lives in this folder so that merging newer upstream releases does not
conflict. The folder name matters: startup modules load in alphabetical order and
this one has to come after ``bl_ui``, whose screens it replaces.
"""

import bpy
from bpy.app.handlers import persistent

from . import assistant, brand, column, doctor, guide, hardware, hooks, icons, ops, quality, stages, state
from . import studio, ui_inspector, ui_splash, ui_statusbar, ui_topbar, ui_viewport

_modules = (
    brand, quality, stages, guide, ops,
    ui_topbar, ui_statusbar, ui_viewport, ui_inspector, ui_splash,
    assistant, icons, studio)

_session = {"started": False}


def apply_preferences():
    """Look, graphics card and memory limits. Safe to call more than once."""
    if state.data["theme_version"] < brand.THEME_VERSION or brand.theme_is_upstream_default():
        studio.skin.apply()
        state.put("theme_version", brand.THEME_VERSION)
    brand.apply_font()
    if state.data["use_gpu"] and not hardware.gpu_enabled():
        hardware.enable_gpu()
    hardware.apply_profile_preferences()


def _has_own_startup_file():
    import os
    if bpy.app.factory_startup:
        return False
    return os.path.exists(os.path.join(bpy.utils.user_resource('CONFIG'), "startup.blend"))


def prepare_new_file(window):
    """A new, unsaved file: our layout and settings that suit this computer."""
    if _has_own_startup_file():
        return  # Someone saved their own defaults, keep them.
    scene = window.scene
    hardware.apply_profile_scene(scene)
    quality.apply(scene, state.data["quality"])
    # A template such as 2D Animation brings its own screens.
    if state.is_simple() and not bpy.context.preferences.app_template and not studio.shell.enabled():
        with bpy.context.temp_override(window=window):
            stages.switch(window, 'MODEL')


def _after_load():
    manager = bpy.context.window_manager
    if manager is None or not manager.windows:
        return None
    window = manager.windows[0]
    try:
        starting = not _session["started"]
        if starting:
            _session["started"] = True
            _restore_splash()
            try:
                apply_preferences()
            except Exception:
                hooks.record_error("preferences")  # Colours are no reason to leave the window empty.
        if studio.shell.enabled() and not bpy.context.preferences.app_template:
            if not bpy.data.filepath:
                prepare_new_file(window)
            studio.start(greet=not bpy.data.filepath)
            return None
        if not bpy.data.filepath:
            prepare_new_file(window)
            # Changing screens closes the welcome screen the program opened with, show it again.
            if starting and bpy.context.preferences.view.show_splash:
                bpy.app.timers.register(_show_welcome, first_interval=0.4)
        if state.is_simple() and not bpy.context.preferences.app_template:
            stages.prepare_editors(window.screen)
        # After any change of screen asked for above.
        bpy.app.timers.register(lambda: column.request(bpy.context.window_manager.windows[0]), first_interval=0.15)
        state.redraw()
    except Exception:
        hooks.record_error("after load")
    return None


def _hold_splash():
    """The studio greets with its home page, so the program's own welcome screen stays closed at the start."""
    view = bpy.context.preferences.view
    if view.show_splash and studio.shell.enabled() and not bpy.context.preferences.app_template:
        dirty = bpy.context.preferences.is_dirty
        view.show_splash = False
        bpy.context.preferences.is_dirty = dirty
        _session["splash"] = True


def _restore_splash():
    if _session.pop("splash", False):
        dirty = bpy.context.preferences.is_dirty
        bpy.context.preferences.view.show_splash = True
        bpy.context.preferences.is_dirty = dirty


def _show_welcome():
    try:
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            bpy.ops.wm.splash('INVOKE_DEFAULT')
    except Exception:
        hooks.record_error("welcome screen")
    return None


@persistent
def _load_post(*_args):
    # Scripts and command line renders must see files as they are.
    if bpy.app.background:
        return
    doctor.issues.clear()
    if not bpy.app.timers.is_registered(_after_load):
        bpy.app.timers.register(_after_load, first_interval=0.1)


def _keep():
    """Keep the studio on screen."""
    try:
        if not bpy.app.timers.is_registered(_after_load):  # That arranges the window itself.
            studio.shell.watch()
    except Exception:
        hooks.record_error("keeping the studio")
    return 0.3


def _watch():
    """Keep the health bar current."""
    try:
        manager = bpy.context.window_manager
        if manager is not None and manager.windows:
            # A workspace can be changed in other ways than the stage buttons.
            window = manager.windows[0]
            if _session.get("workspace") != window.workspace.name:
                _session["workspace"] = window.workspace.name
                column.request(window)
        if manager is not None and manager.windows and state.is_simple() and not quality.is_rendering():
            with bpy.context.temp_override(window=manager.windows[0]):
                if doctor.scan(bpy.context):
                    state.redraw()
    except Exception:
        hooks.record_error("health check")
    return 2.0


def register():
    state.load()
    # Closing the assistant lasts until aratasi is closed, unless the person chose otherwise.
    state.data["assistant_enabled"] = state.data["assistant_at_start"]
    for module in _modules:
        module.register()
    bpy.app.handlers.load_post.append(_load_post)
    if not bpy.app.background:
        _hold_splash()
        bpy.app.timers.register(_after_load, first_interval=0.1, persistent=True)
        bpy.app.timers.register(_watch, first_interval=1.0, persistent=True)
        bpy.app.timers.register(_keep, first_interval=1.0, persistent=True)


def unregister():
    for timer in (_after_load, _watch, _keep):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    bpy.app.handlers.load_post.remove(_load_post)
    for module in reversed(_modules):
        module.unregister()
    hooks.unregister()
