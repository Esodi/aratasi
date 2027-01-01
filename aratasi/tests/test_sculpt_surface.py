"""
Sculpting on things whose surface reads a value the shape does not carry itself, such as aratasi's own skin, rust and
laid-on pictures. aratasi 1.1.0 closed by itself there. Needs ``run.ps1 ... -Window``: only a view that is drawn shows
the fault, and then the program is gone, so the last line printed tells which case it was.
"""

import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
import ui_aratasi
from common import check

from ui_aratasi import stages, state

OUT = common.out_folder()
# The studio chooses how things are shown by itself; here it has to stay as it is set.
state.data["studio"] = False
state.data["interface_chosen"] = True
prefs = bpy.context.preferences
prefs.use_preferences_save = False
prefs.view.use_save_prompt = False
prefs.view.show_splash = False  # The welcome of a first start would lie over the view,
ui_aratasi._session.pop("splash", None)  # and aratasi would bring it back.


def window():
    return bpy.context.window_manager.windows[0]


def view():
    return stages.view3d_area(window().screen)


def in_view(run, *args, **more):
    with bpy.context.temp_override(**stages.view3d_override(window())):
        return run(*args, **more)


def ball(reads, rest=False):
    """A ball, alone in the scene, that glows in the colour of the value its surface reads."""
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        in_view(bpy.ops.object.mode_set, mode='OBJECT')
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    in_view(bpy.ops.mesh.primitive_uv_sphere_add, segments=64, ring_count=32)
    obj = bpy.context.object
    material = bpy.data.materials.new("Reads " + reads)
    nodes, links = material.node_tree.nodes, material.node_tree.links
    nodes.clear()
    value, glow, end = (nodes.new("ShaderNode" + kind) for kind in ("Attribute", "Emission", "OutputMaterial"))
    value.attribute_name = reads
    links.new(value.outputs["Vector"], glow.inputs["Color"])
    links.new(glow.outputs[0], end.inputs["Surface"])
    obj.data.materials.append(material)
    obj.add_rest_position_attribute = rest
    space = view().spaces.active
    space.shading.type = 'MATERIAL'
    space.overlay.show_overlays = False
    in_view(bpy.ops.view3d.view_axis, type='TOP')
    in_view(bpy.ops.view3d.view_selected)
    return obj


def colours(name):
    """What is seen a little beside the middle of the view, to the right and to the left of it."""
    path = os.path.join(OUT, name + ".png")
    with bpy.context.temp_override(window=window(), screen=window().screen):
        bpy.ops.screen.screenshot(filepath=path)
    image = bpy.data.images.load(path)
    (width, height), pixels = image.size, image.pixels[:]
    bpy.data.images.remove(image)
    region = next(r for r in view().regions if r.type == 'WINDOW')
    scale = width / window().width
    row = int((region.y + region.height * 0.5) * scale)
    seen = []
    for side in (0.06, -0.06):
        at = (row * width + int((region.x + region.width * 0.5 + region.height * side) * scale)) * 4
        seen.append(tuple(round(c, 3) for c in pixels[at:at + 3]))
    return seen


def drawn():
    """Shown with its surfaces. What is entered or added changes how things are shown a moment later, so it is set after that."""
    yield 1.6
    view().spaces.active.shading.type = 'MATERIAL'
    for _ in range(4):
        view().tag_redraw()
        yield 0.4


def sculpting(name, more=None):
    print("     sculpting:", name)
    in_view(bpy.ops.object.mode_set, mode='SCULPT')
    if more:
        in_view(more)
    yield from drawn()
    now = bpy.context.object.mode, view().spaces.active.shading.type
    check(name, now == ('SCULPT', 'MATERIAL'), now)


def tour():
    yield 3.0

    ball("rest_position", rest=True)
    yield from drawn()
    before = colours("surface_before")
    yield from sculpting("a surface that sits on the shape at rest")
    after = colours("surface_sculpting")
    check("it looks the same while sculpting", before[0] != before[1] and all(
        abs(a - b) < 0.03 for one, two in zip(before, after) for a, b in zip(one, two)), (before, after))

    ball("rest_position")
    yield from sculpting("the same surface without the shape at rest")

    ball("nobody has this")
    yield from sculpting("a value that is not there")

    obj = ball("on edges")
    obj.data.attributes.new("on edges", 'FLOAT', 'EDGE')
    yield from sculpting("a value on edges")

    obj = ball("on edges")
    obj.data.attributes.new("on edges", 'FLOAT', 'EDGE')
    yield from sculpting("a value on edges, with detail that grows", bpy.ops.sculpt.dynamic_topology_toggle)

    ball("rest_position", rest=True)
    yield from sculpting("the shape at rest, with detail that grows", bpy.ops.sculpt.dynamic_topology_toggle)

    obj = ball("rest_position", rest=True)
    in_view(obj.modifiers.new, "Levels", 'MULTIRES')
    in_view(bpy.ops.object.multires_subdivide, modifier="Levels")
    yield from sculpting("the shape at rest, with levels of detail")


steps = tour()


def go():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        common.failures.append("the test itself")
        traceback.print_exc()
    try:
        common.finish()
    except SystemExit as ex:
        sys.stdout.flush()
        os._exit(ex.code or 0)


bpy.app.timers.register(go, first_interval=1.0)
