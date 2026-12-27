"""
Make ``scripts/startup/ui_aratasi/assets/studio.blend``: the screen the studio works in,
one 3D view with the settings editor beside it.

Run it with a window, on a build of the same version:

    aratasi --factory-startup --window-geometry 0 0 1600 940
        --python aratasi/tools/build_studio.py -- C:/Users/Public/aratasi_studio.blend

then copy the result into the assets folder. The path is stored inside the file,
so save somewhere that does not contain your user name.
"""

import os
import sys
import traceback

import bpy

OUTPUT = sys.argv[sys.argv.index("--") + 1]
NAME = "Studio"

if "ui_aratasi" in sys.modules:
    aratasi = sys.modules["ui_aratasi"]
    aratasi.unregister()  # Its screens must not end up in the file.
    aratasi.unregister = lambda: None  # The program would do it again at the end.

prefs = bpy.context.preferences
prefs.use_preferences_save = False
prefs.view.use_save_prompt = False
prefs.view.show_splash = False


def window():
    return bpy.context.window_manager.windows[0]


def build():
    yield 1.0
    window().workspace = bpy.data.workspaces["Modeling"]
    yield 0.5
    with bpy.context.temp_override(window=window()):
        bpy.ops.workspace.duplicate()
    yield 0.5
    window().workspace.name = NAME
    outliner = next(a for a in window().screen.areas if a.type == 'OUTLINER')
    with bpy.context.temp_override(window=window(), screen=window().screen, area=outliner):
        bpy.ops.screen.area_close()
    yield 0.5
    window().workspace.object_mode = 'OBJECT'
    kinds = sorted(a.type for a in window().screen.areas)
    if kinds != ['PROPERTIES', 'VIEW_3D']:
        raise RuntimeError("unexpected areas: {!r}".format(kinds))
    bpy.data.batch_remove([w for w in bpy.data.workspaces if w.name != NAME])
    bpy.data.batch_remove(list(bpy.data.objects))
    for _ in range(3):
        bpy.data.orphans_purge(do_recursive=True)
    yield 0.5
    bpy.ops.wm.save_as_mainfile(filepath=OUTPUT, compress=True)
    print("STUDIO saved", [w.name for w in bpy.data.workspaces], os.path.getsize(OUTPUT))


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
