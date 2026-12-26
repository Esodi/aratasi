"""
Make ``scripts/startup/ui_aratasi/assets/layout.blend``: one workspace per stage.

Run it with a window, on a released Blender of the same version, without the
aratasi scripts:

    blender --factory-startup --enable-event-simulate --window-geometry 0 0 1600 940
        --python aratasi/tools/build_layout.py -- C:/Users/Public/aratasi_layout.blend

then copy the result into the assets folder. The path is stored inside the file,
so save somewhere that does not contain your user name.
"""

import sys
import traceback

import bpy

OUTPUT = sys.argv[sys.argv.index("--") + 1]

# Stage label: (factory workspace to copy, width of the right column as part of the window).
STAGES = (
    ("Model", "Modeling"),
    ("Sculpt", "Sculpting"),
    ("Paint", "Modeling"),
    ("Animate", "Layout"),
    ("Light", "Modeling"),
    ("Render", "Modeling"),
)
SIDE_WIDTH = 0.215
TOOLBAR_UNITS = 86
TIMELINE_UNITS = 120

prefs = bpy.context.preferences
prefs.use_preferences_save = False
prefs.view.use_save_prompt = False
prefs.view.show_splash = False


def window():
    return bpy.context.window_manager.windows[0]


def area(kind):
    return max((a for a in window().screen.areas if a.type == kind), key=lambda a: a.width * a.height, default=None)


def region(found, kind):
    return next(r for r in found.regions if r.type == kind)


def override(found, region_type='WINDOW'):
    return bpy.context.temp_override(
        window=window(), screen=window().screen, area=found, region=region(found, region_type))


def move_edge(x, y, delta):
    with bpy.context.temp_override(window=window(), screen=window().screen):
        bpy.ops.screen.area_move('EXEC_DEFAULT', x=x, y=y, delta=delta)


def event(kind, value, x, y):
    window().event_simulate(type=kind, value=value, x=int(x), y=int(y))


def drag_region_edge(tools, target):
    """Drag the right edge of the tool strip until it is ``target`` pixels wide."""
    x = tools.x + tools.width - 1
    y = tools.y + tools.height // 2
    delta = target - tools.width
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.3
    event('LEFTMOUSE', 'PRESS', x, y)
    yield 0.3
    for step in (0.3, 0.6, 1.0):
        event('MOUSEMOVE', 'NOTHING', x + delta * step, y)
        yield 0.2
    event('LEFTMOUSE', 'RELEASE', x + delta, y)
    yield 0.5


def configure(label):
    scale = prefs.system.ui_scale
    view = area('VIEW_3D')
    space = view.spaces.active
    space.show_region_tool_header = False
    if not space.is_property_readonly("show_region_asset_shelf"):
        space.show_region_asset_shelf = False  # Only there in the sculpting and painting screens.
    space.show_region_ui = False
    space.show_region_toolbar = True
    space.overlay.show_text = False
    space.overlay.show_stats = False
    space.shading.type = 'RENDERED' if label == "Light" else 'MATERIAL' if label == "Paint" else 'SOLID'
    if label == "Render":
        space.region_3d.view_perspective = 'CAMERA'
    for found in window().screen.areas:
        space = found.spaces.active
        if found.type == 'PROPERTIES':
            space.context = 'TOOL'
            space.outliner_sync = 'NEVER'
            space.show_region_header = False
        elif found.type == 'OUTLINER':
            for name in ("enable", "select", "viewport", "render", "holdout", "indirect_only"):
                setattr(space, "show_restrict_column_" + name, False)
            space.show_restrict_column_hide = True
    yield 0.6

    # Right column.
    view = area('VIEW_3D')
    side = area('PROPERTIES')
    wanted = int(window().width * SIDE_WIDTH)
    move_edge(view.x + view.width + 1, view.y + view.height // 2, -(wanted - side.width))
    yield 0.6

    if label == "Animate":
        timeline = area('DOPESHEET_EDITOR')
        view = area('VIEW_3D')
        move_edge(view.x + view.width // 2, timeline.y + timeline.height + 1,
                  int(TIMELINE_UNITS * scale) - timeline.height)
        yield 0.6



def widen_tools(label):
    scale = prefs.system.ui_scale
    tools = region(area('VIEW_3D'), 'TOOLS')
    yield from drag_region_edge(tools, int(TOOLBAR_UNITS * scale))
    tools = region(area('VIEW_3D'), 'TOOLS')
    print("LAYOUT {:s}: tool strip {:.0f} units, side column {:d} px of {:d}".format(
        label, tools.width / scale, area('PROPERTIES').width, window().width))


def build():
    yield 2.0
    for label, base in STAGES:
        window().workspace = bpy.data.workspaces[base]
        yield 0.6
        before = set(bpy.data.workspaces.keys())
        with bpy.context.temp_override(window=window()):
            bpy.ops.workspace.duplicate()
        yield 0.6
        (new,) = set(bpy.data.workspaces.keys()) - before
        workspace = bpy.data.workspaces[new]
        window().workspace = workspace
        yield 0.6
        workspace.name = label
        workspace.object_mode = 'OBJECT'
        yield from configure(label)
        if label == "Model":
            found = area('VIEW_3D')
            with override(found):
                bpy.ops.wm.tool_set_by_id(name="builtin.move")

    # Only now drag: once the pointer is over a region, areas can no longer be moved from a script.
    for label, _base in STAGES:
        window().workspace = bpy.data.workspaces[label]
        yield 0.8
        yield from widen_tools(label)

    window().workspace = bpy.data.workspaces["Model"]
    yield 1.0
    keep = {label for label, _base in STAGES}
    bpy.data.batch_remove([w for w in bpy.data.workspaces if w.name not in keep])
    bpy.data.batch_remove(list(bpy.data.objects))
    for _ in range(3):
        bpy.data.orphans_purge(do_recursive=True)
    yield 1.0
    bpy.ops.wm.save_as_mainfile(filepath=OUTPUT, compress=True)
    print("LAYOUT saved", sorted(w.name for w in bpy.data.workspaces))


steps = build()


def tick():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
