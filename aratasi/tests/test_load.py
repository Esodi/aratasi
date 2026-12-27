"""The package loads, replaces the screens it means to and can be removed again."""

import os
import sys
import traceback

import bpy

package = sys.modules.get("ui_aratasi")
print("loaded:", package is not None and package.__file__)
if package is None:
    sys.exit("ui_aratasi was not loaded")

from ui_aratasi import brand, hooks, state

# One version of aratasi, written in three places.
root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
for name, line in (
        ("source/blender/blenkernel/BKE_aratasi_version.h", '#define ARATASI_VERSION_STRING "{:s}"'),
        ("release/windows/icons/winblender.rc", 'VALUE "ProductVersion", "{:s}"'),
):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        if line.format(brand.VERSION) not in handle.read():
            sys.exit("{:s} does not say version {:s}".format(name, brand.VERSION))
print("version:", brand.VERSION)

print("errors:", hooks.errors)
for name in ("TOPBAR_HT_upper_bar", "TOPBAR_MT_help", "STATUSBAR_HT_header", "VIEW3D_HT_header",
             "VIEW3D_PT_tools_active", "PROPERTIES_HT_header", "PROPERTIES_PT_navigation_bar",
             "OUTLINER_HT_header", "WM_MT_splash", "WM_MT_splash_quick_setup", "WM_MT_splash_about"):
    cls = getattr(bpy.types, name)
    swapped = [f for f in cls._dyn_ui_initialize() if f.__module__.startswith("ui_aratasi")]
    print("{:32s} {:s}".format(name, ", ".join(f.__module__ + "." + f.__name__ for f in swapped) or "NOT REPLACED"))

print("tool tab panels hidden in the settings column:", sum(len(classes) for classes, _ in hooks._wrapped_panels))
print("simple:", state.is_simple())

# Unregistering must put everything back, registering again must work.
try:
    package.unregister()
    left = [f for f in bpy.types.VIEW3D_HT_header._dyn_ui_initialize() if f.__module__.startswith("ui_aratasi")]
    print("after unregister, still replaced:", left)
    package.register()
    print("registered again, errors:", hooks.errors)
except Exception:
    traceback.print_exc()
    sys.exit(1)
