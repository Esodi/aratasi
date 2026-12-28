# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Turning the window into the studio and back.

The studio is one 3D view that fills the window. The program can already show an area that way,
without any of its bars; the studio keeps the window in that state and draws its own controls.
There are three other places to be:

- SETTINGS: the same view with the full settings editor beside it, for what the cards leave out.
- WORKSHOP: one of the editors for experts fills the window.
- CLASSIC: the many-paned layout, chosen in the menu. The studio is off.
"""

import os
import time

import bpy

from .. import brand, hooks, state

TAG = "aratasi_studio"  # On the workspace the studio uses.
STAGE = "aratasi_stage"
NAME = "Studio"  # In the layout file. On screen it is called brand.STUDIO.
LAYOUT_FILE = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "studio.blend")  # See build_studio.py.

_place = {"value": 'SCENE', "changing": False, "off": "", "since": 0.0, "tries": 0, "again": 0.0}


def enabled():
    return state.is_simple() and state.data.get("studio", True) and not _place["off"]


def place():
    return _place["value"]


def is_studio(workspace):
    return workspace is not None and bool(workspace.get(TAG))


def shown(context):
    """Whether the studio draws in the view of ``context``."""
    if not enabled() or not is_studio(context.workspace):
        return False
    area = context.area
    return area is not None and area.type == 'VIEW_3D' and context.window.parent is None


def holds(context):
    """Whether the window is the studio's, so that nothing else may rearrange it."""
    window = context.window
    return enabled() and window is not None and window.parent is None and is_studio(window.workspace)


def shown_anywhere():
    manager = bpy.context.window_manager
    return enabled() and any(is_studio(w.workspace) for w in manager.windows)


def studio_window():
    manager = bpy.context.window_manager
    if manager is None:
        return None
    return next((w for w in manager.windows if w.parent is None and is_studio(w.workspace)),
                manager.windows[0] if manager.windows else None)


def view_area(window):
    areas = [a for a in window.screen.areas if a.type == 'VIEW_3D']
    return max(areas, key=lambda a: a.width * a.height, default=None)


def override(window=None):
    """The context of the studio's 3D view, for operators run from a timer."""
    window = window or studio_window()
    area = view_area(window)
    if area is None:
        return {"window": window}
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return {"window": window, "screen": window.screen, "area": area, "region": region}


def later(function, delay=0.0):
    """
    Run ``function`` from the main loop. Changing what the window shows removes the very
    gizmo whose click asked for it, so that must not happen inside the click.
    """
    def call():
        try:
            window = studio_window()
            if window is not None:
                with bpy.context.temp_override(**override(window)):
                    function()
        except Exception:
            _place["changing"] = False
            hooks.record_error("studio: " + getattr(function, "__name__", "later"))
        return None
    bpy.app.timers.register(call, first_interval=delay)


def stage(context=None):
    workspace = (context or bpy.context).workspace
    return (workspace.get(STAGE) if workspace else None) or 'MODEL'


# -----------------------------------------------------------------------------
# Going in and out

def _ensure_workspace(window):
    for workspace in bpy.data.workspaces:
        if is_studio(workspace):
            workspace.name = brand.STUDIO  # Files from before had another name on this tab.
            return workspace
    try:
        with bpy.data.libraries.load(LAYOUT_FILE, link=False) as (source, target):
            target.workspaces = [name for name in source.workspaces if name == NAME]
        found = next((w for w in target.workspaces if w is not None), None)
    except OSError:
        found = None
    if found is None:
        print("aratasi: the studio's layout is missing, using the present one")
        # Use the present screen: it has a 3D view to fill the window with.
        if view_area(window) is None:
            return None
        found = window.workspace
    found[TAG] = True
    found[STAGE] = 'MODEL'
    found.name = brand.STUDIO
    _place["fresh"] = True
    return found


_BARS = ("header", "tool_header", "toolbar", "ui")


def _bare(area):
    """Take the program's own bars off the 3D view, and make one view of four."""
    space = area.spaces.active
    # With the area in the context these would fade out, and a fade that is interrupted by the
    # next one leaves its region on screen.
    with bpy.context.temp_override(area=None, region=None):
        for name in _BARS + ("hud", "asset_shelf"):
            name = "show_region_" + name
            if hasattr(space, name) and not space.is_property_readonly(name):
                setattr(space, name, False)
    if len(space.region_quadviews):
        region = next(r for r in area.regions if r.type == 'WINDOW')
        with bpy.context.temp_override(window=studio_window(), area=area, region=region):
            bpy.ops.screen.region_quadview()


def clean_view(area):
    """Take everything off the 3D view that the studio does in its own way."""
    if area is None or area.type != 'VIEW_3D':
        return  # Another editor is open by now.
    space = area.spaces.active
    _bare(area)
    space.show_gizmo = True
    space.show_gizmo_navigate = False
    space.show_gizmo_tool = True
    space.show_gizmo_context = True
    overlay = space.overlay
    overlay.show_overlays = True
    overlay.show_text = False
    overlay.show_stats = False
    overlay.show_cursor = False
    from . import floor
    floor.show(overlay, stage())
    overlay.show_object_origins = False
    overlay.show_relationship_lines = False
    overlay.show_camera_guides = overlay.show_camera_passepartout = False  # See finish.mat().
    shading = space.shading
    shading.light = 'STUDIO'
    try:
        shading.studio_light = 'paint.sl'  # Bright and even, so colours look like themselves.
        shading.use_world_space_lighting = True  # It stays with the scene when the view turns.
    except TypeError:
        pass
    shading.show_cavity = True
    shading.cavity_type = 'SCREEN'
    shading.curvature_ridge_factor = 0.4
    shading.curvature_valley_factor = 0.6
    shading.background_type = 'THEME'
    space.lens = 50.0
    space.clip_start = min(space.clip_start, 0.01)


def hide_brush_shelf():
    """The studio's bench has the brushes. Everywhere else the strip of all brushes stays as it is."""
    from bl_ui.properties_paint_common import BrushAssetShelf
    original = BrushAssetShelf.__dict__["poll"]
    if getattr(original.__func__, "aratasi", False):
        return

    def poll(cls, context):
        return False if shown(context) else original.__func__(cls, context)
    poll.aratasi = original
    BrushAssetShelf.poll = classmethod(poll)


def show_brush_shelf():
    from bl_ui.properties_paint_common import BrushAssetShelf
    original = getattr(BrushAssetShelf.__dict__["poll"].__func__, "aratasi", None)
    if original is not None:
        BrushAssetShelf.poll = original


def is_full(window):
    return window.screen.show_fullscreen


def _toggle_full(window):
    with bpy.context.temp_override(**override(window)):
        bpy.ops.screen.screen_full_area(use_hide_panels=True)


def enter(done=None):
    """Make the first window the studio. ``done`` runs when it is ready."""
    window = studio_window()
    if window is None or not enabled() or bpy.app.background:
        return
    _place["changing"] = True
    if is_full(window) and not is_studio(window.workspace):
        _toggle_full(window)
    workspace = _ensure_workspace(window)
    if workspace is None:
        _place.update(changing=False, off="no 3D view to work in")
        print("aratasi: the studio needs a 3D view, using the plain screens")
        return
    window.workspace = workspace

    def settle():
        # The new screen is only there once the workspace has changed.
        window = studio_window()
        area = view_area(window)
        if area is None:  # Left on one of the editors for experts.
            area = max(window.screen.areas, key=lambda a: a.width * a.height)
            area.type = 'VIEW_3D'
        if not is_full(window):
            with bpy.context.temp_override(**override(window)):
                bpy.ops.screen.screen_full_area(use_hide_panels=True)

        def finish():
            area = view_area(studio_window())
            clean_view(area)
            _place.update(value='SCENE', changing=False)
            from . import work
            work.arrive(bpy.context)
            if _place.pop("fresh", False):
                # This file was never in the studio before: show all of it.
                work.settle(bpy.context)
            if done is not None:
                done()
            state.redraw()
        later(finish, 0.02)
    later(settle, 0.02)


def leave():
    """Back to the classic layout."""
    _place["changing"] = True

    def step():
        window = studio_window()
        if is_full(window):
            _toggle_full(window)
        _place["value"] = 'SCENE'

        def other():
            window = studio_window()
            found = next((w for w in bpy.data.workspaces if not is_studio(w) and w.name == "Layout"), None) or \
                next((w for w in bpy.data.workspaces if not is_studio(w)), None)
            if found is not None:
                window.workspace = found
            _place["changing"] = False
            state.redraw()
        later(other, 0.02)
    later(step)


def open_settings():
    """The settings editor beside the view."""
    def step():
        if _place["changing"]:
            later(step, 0.05)  # Still on the way to the studio.
            return
        window = studio_window()
        if is_full(window):
            _toggle_full(window)
        _place["value"] = 'SETTINGS'

        def finish():
            window = studio_window()
            window.screen.show_statusbar = False
            area = view_area(window)
            clean_view(area)
            for other in window.screen.areas:
                if other.type == 'PROPERTIES':
                    space = other.spaces.active
                    space.show_region_header = True
                    space.outliner_sync = 'AUTO'
                    for context in ('MODIFIER', 'OBJECT', 'SCENE'):
                        try:
                            space.context = context
                            break
                        except TypeError:
                            continue
            state.redraw()
        later(finish, 0.02)
    later(step)


def _something_to_connect(context):
    """The materials editor shows the chosen thing's material, so give it one if it has none."""
    obj = context.view_layer.objects.active
    if obj is None or not hasattr(obj.data, "materials") or obj.active_material is not None:
        return
    obj.active_material = bpy.data.materials.new(obj.name)
    if obj.active_material.node_tree is None:
        obj.active_material.use_nodes = True
    from . import ui
    ui.undo_step("New material")


def open_editor(kind):
    """One of the editors for experts fills the window. ``kind`` is an area's ``ui_type``."""
    def step():
        if _place["changing"]:
            later(step, 0.05)  # Still on the way to the studio.
            return
        window = studio_window()
        area = view_area(window)
        if area is None:
            return
        if kind == 'ShaderNodeTree':
            _something_to_connect(bpy.context)
        area.ui_type = kind
        _place["value"] = 'WORKSHOP'

        def finish():
            area = studio_window().screen.areas[0]
            space = area.spaces.active
            if hasattr(space, "show_region_header"):
                space.show_region_header = True
            if kind == 'ShaderNodeTree' and hasattr(space, "shader_type"):
                space.shader_type = 'OBJECT'
            if hasattr(space, "show_region_ui"):
                space.show_region_ui = False

            def show_all():
                region = next(r for r in area.regions if r.type == 'WINDOW')
                with bpy.context.temp_override(window=studio_window(), area=area, region=region):
                    for name in ("node.view_all", "graph.view_all", "action.view_all", "sequencer.view_all"):
                        operator = getattr(getattr(bpy.ops, name.split(".")[0]), name.split(".")[1])
                        if operator.poll():
                            operator()
            later(show_all, 0.1)
            state.redraw()
        later(finish, 0.02)
    later(step)


def back():
    """From settings or an editor back to the scene."""
    def step():
        window = studio_window()
        if _place["value"] == 'WORKSHOP':
            area = max(window.screen.areas, key=lambda a: a.width * a.height)
            area.type = 'VIEW_3D'
        enter()
    # The editor in front may not be a 3D view: do not ask for one.
    def call():
        try:
            step()
        except Exception:
            hooks.record_error("studio: back")
        return None
    bpy.app.timers.register(call, first_interval=0.0)


def _asks(area):
    """Whether the program shows something of its own for a moment, such as the choice of a file."""
    space = area.spaces.active
    if area.type == 'FILE_BROWSER':
        return space.active_operator is not None
    return area.type == 'IMAGE_EDITOR' and space.image is not None and space.image.type == 'RENDER_RESULT'


def _fill(window, area):
    region = next(r for r in area.regions if r.type == 'WINDOW')
    with bpy.context.temp_override(window=window, screen=window.screen, area=area, region=region):
        bpy.ops.screen.screen_full_area(use_hide_panels=True)


_reach = {"next": 0.0, "centre": None, "radius": 0.0}


def _see_all(context, space):
    """Let the view show a ring held close as well as a town: it only draws what is between two distances."""
    from .. import lighting
    now = time.monotonic()
    if now >= _reach["next"]:
        _reach["centre"], _reach["radius"] = lighting.scene_bounds(context.scene, context.view_layer)
        _reach["land"] = lighting.far_off(context.scene)
        _reach["next"] = now + max(2.0, (time.monotonic() - now) * 50)
    region = space.region_3d
    away = region.view_distance
    start = min(max(away * 0.002, 1e-5), 100.0)
    end = max(away * 100, ((region.view_location - _reach["centre"]).length + _reach["radius"] + away) * 4, 1000.0 if away > 0.05 else 50.0,
              _reach["land"] if away > 0.05 else 0.0)
    if not 0.6 < space.clip_start / start < 1.6:
        space.clip_start = start
    if not 0.7 < space.clip_end / end < 1.5:
        space.clip_end = end


def watch():
    """
    Keep the studio on screen. The corner of a full window, some keys and many commands show the program's own
    layout instead. Who did not choose the classic layout is brought back from there, whatever led to it.
    """
    now = time.monotonic()
    if _place["changing"]:
        _place["since"] = _place["since"] or now
        if now - _place["since"] < 5.0:
            return
        _place["changing"] = False  # Something went wrong on the way.
    _place["since"] = 0.0
    window = studio_window()
    if not state.is_simple() and state.data.get("studio", True) and not _place["off"] and window is not None and \
            is_studio(window.workspace):
        # In the classic layout the studio is one of the tabs at the top, and that tab was chosen.
        state.put("interface", 'SIMPLE')
        enter()
        return
    if not enabled() or window is None or bpy.context.preferences.app_template or window.modal_operators:
        return
    area = max(window.screen.areas, key=lambda a: a.width * a.height, default=None)
    where = _place["value"]
    away = not is_studio(window.workspace)
    if area is None or not away and (where == 'SETTINGS' or _asks(area)):
        return
    if not away and is_full(window) and (where == 'WORKSHOP' or area.type == 'VIEW_3D'):
        _place.update(tries=0, again=0.0)
        space = area.spaces.active
        if where == 'SCENE' and (len(space.region_quadviews) or any(getattr(space, "show_region_" + name) for name in _BARS)):
            _bare(area)
        if space.type == 'VIEW_3D':
            _see_all(bpy.context, space)
        return
    if now < _place["again"]:
        return  # It did not work a moment ago: no flicker.
    _place.update(tries=_place["tries"] + 1, again=now + min(0.5 * 2 ** _place["tries"], 20.0))
    if where == 'WORKSHOP' and not away:
        _fill(window, area)
    else:
        enter()


def fail(reason):
    """Something the studio cannot do without is missing here: use the plain screens."""
    _place["off"] = reason
    print("aratasi: the studio is off:", reason)
