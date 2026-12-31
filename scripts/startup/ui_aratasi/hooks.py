# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Replace parts of the built-in interface without editing the built-in files.

Only the draw function is swapped. The class, its identifier and anything that
add-ons append or prepend to it stay as they are. If one of our draw functions
fails (for example after an upstream API change) the original is drawn instead,
so a merge can never leave a blank header.
"""

import sys
import traceback

import bpy

from . import state

_draws = []  # (draw_funcs, index, original)
_wrapped_panels = []  # (classes, originals)

# Filled when something goes wrong, so tests can assert it stays empty.
errors = []


def record_error(where):
    # Each failing place is kept and printed once: draw functions run many times a second.
    if any(name == where for name, _ in errors):
        return
    text = traceback.format_exc()
    errors.append((where, text))
    print("aratasi: {:s} failed\n{:s}".format(where, text))


def override_draw(cls_name, draw):
    """
    Draw ``cls_name`` with ``draw(self, context, original)`` while the simple
    interface is on.
    """
    cls = getattr(bpy.types, cls_name, None)
    if cls is None:
        errors.append((cls_name, "no such class"))
        print("aratasi: cannot replace {:s}, it no longer exists".format(cls_name))
        return False

    funcs = cls._dyn_ui_initialize()
    for index, func in enumerate(funcs):
        if getattr(func, "__name__", "") == "draw":
            break
    else:
        index = 0
    original = funcs[index]

    def replacement(self, context):
        if state.is_simple():
            try:
                draw(self, context, original)
                return
            except Exception:
                record_error(cls_name)
        original(self, context)

    replacement.__name__ = "draw"
    replacement.__module__ = draw.__module__
    funcs[index] = replacement
    _draws.append((funcs, index, original))
    return True


def _tool_tab_panels():
    """
    The panels the settings editor's tool tab borrows from the 3D viewport
    sidebar, in the order they were registered (parents before children).
    """
    found = []
    names = set()
    for module_name in list(sys.modules):
        if not module_name.startswith("bl_ui."):
            continue
        for cls in getattr(sys.modules[module_name], "classes", ()):
            if not (issubclass(cls, bpy.types.Panel) and cls.is_registered):
                continue
            if getattr(cls, "bl_space_type", "") != 'VIEW_3D' or getattr(cls, "bl_region_type", "") != 'UI':
                continue
            if getattr(cls, "bl_category", "") == "Tool" or getattr(cls, "bl_parent_id", "") in names:
                found.append(cls)
                names.add(getattr(cls, "bl_idname", cls.__name__))
    return found


def _simple_poll(original):
    def poll(cls, context):
        area = context.area
        if state.is_assistant_column(area) or (
                area is not None and area.type == 'PROPERTIES' and state.column_fits(context)):
            return False
        return True if original is None else original.__func__(cls, context)
    return classmethod(poll)


def clear_tool_tab():
    """Leave only our panels in the settings editor's tool tab while the simple interface is on."""
    classes = _tool_tab_panels()
    if not classes:
        return 0

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)

    originals = []
    for cls in classes:
        originals.append(cls.__dict__.get("poll"))
        # A bound classmethod, so inherited polls (from mix-ins) keep working.
        cls.poll = _simple_poll(getattr(cls, "poll", None))

    for cls in classes:
        bpy.utils.register_class(cls)

    _wrapped_panels.append((classes, originals))
    return len(classes)


def unregister():
    for funcs, index, original in reversed(_draws):
        if index < len(funcs):
            funcs[index] = original
    _draws.clear()

    for classes, originals in reversed(_wrapped_panels):
        for cls in reversed(classes):
            bpy.utils.unregister_class(cls)
        for cls, original in zip(classes, originals):
            if original is None:
                del cls.poll
            else:
                cls.poll = original
        for cls in classes:
            bpy.utils.register_class(cls)
    _wrapped_panels.clear()
