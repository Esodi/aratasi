# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Whether the assistant's tools reach everything there is to make: one job from every area, through the tools alone,
and paint and lines measured where they are.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

import common
from common import check
from ui_aratasi import progress
from ui_aratasi.assistant import commands, meshes, tools

bpy.context.preferences.edit.use_global_undo = True


def empty():
    if bpy.context.view_layer.objects.active is not None and bpy.context.view_layer.objects.active.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for data in (bpy.data.objects, bpy.data.materials, bpy.data.images, bpy.data.grease_pencils):
        for item in list(data):
            data.remove(item)


def run(tool, /, **arguments):
    text, _image, bad = tools.run(tool, arguments)
    if bad:
        raise AssertionError("{:s}: {:s}".format(tool, text))
    return text


def command(name, **options):
    return run("run_command", command=name, **options)


def put(*pairs):
    return run("set_settings", changes=[{"path": path, "value": value} for path, value in pairs])


def box(name, x=0.0, z=0.5, shape="CUBE", size=(1, 1, 1)):
    return run("add_object", shape=shape, name=name, size=list(size), location=[x, 0, z])


def thing(name):
    return bpy.data.objects[name]


# -----------------------------------------------------------------------------
# One job from every area

def bones():
    box("Arm", size=(0.3, 0.3, 2), z=1)
    command("object.armature_add")
    put(("object.name", "Rig"))
    command("armature.extrude_move", mode="EDIT", arguments={"TRANSFORM_OT_translate": {"value": [0, 0, 1]}})
    command("object.mode_set", arguments={"mode": "OBJECT"})
    run("add_modifier", name="Arm", kind="ARMATURE", settings={"object": "Rig"})
    put(('data.objects["Rig"].pose.bones["Bone"].rotation_mode', "XYZ"),
        ('data.objects["Rig"].pose.bones["Bone"].rotation_euler', [0.5, 0, 0]))
    return len(thing("Rig").data.bones) == 2 and thing("Arm").modifiers[0].object == thing("Rig") and \
        abs(thing("Rig").pose.bones["Bone"].rotation_euler.x - 0.5) < 1e-5


def falling():
    box("Drop", z=3)
    command("rigidbody.object_add", object="Drop", arguments={"type": "ACTIVE"})
    put(("object.rigid_body.mass", 5))
    return thing("Drop").rigid_body.mass == 5


def cloth():
    box("Cloth", shape="PLANE", size=(2, 2, 0), z=2)
    run("add_modifier", name="Cloth", kind="CLOTH")
    put(("object.modifiers[0].settings.quality", 6))
    return thing("Cloth").modifiers[0].settings.quality == 6


def cutting():
    box("Wall")
    box("Hole", size=(0.2, 3, 0.2))
    run("add_modifier", name="Wall", kind="boolean", settings={"object": "Hole", "operation": "DIFFERENCE"})
    text, _image, bad = tools.run("add_modifier", {"name": "Wall", "kind": "MESH_SEQUENCE_CACHE", "settings": {"nothing": 1}})
    return thing("Wall").modifiers[0].object == thing("Hole") and bad and len(thing("Wall").modifiers) == 1


def smoke():
    box("Fire")
    command("object.quick_smoke", object="Fire", arguments={"style": "FIRE"})
    return any(m.type == 'FLUID' for o in bpy.data.objects for m in o.modifiers)


def snow():
    box("Snow")
    command("object.particle_system_add", object="Snow")
    put(("object.particle_systems[0].settings.count", 200))
    return thing("Snow").particle_systems[0].settings.count == 200


def unwrapping():
    box("Wrap")
    command("mesh.select_all", object="Wrap", mode="EDIT", arguments={"action": "SELECT"})
    command("uv.smart_project")
    return len(thing("Wrap").data.uv_layers) == 1


def expressions():
    box("Face")
    command("object.shape_key_add", object="Face")
    command("object.shape_key_add", object="Face", arguments={"from_mix": False})
    put(("object.data.shape_keys.key_blocks[1].value", 0.5))
    return thing("Face").data.shape_keys.key_blocks[1].value == 0.5


def watching():
    box("Eye")
    box("Aim", x=3)
    command("object.constraint_add", object="Eye", arguments={"type": "TRACK_TO"})
    put(("object.constraints[0].target", "Aim"))
    return thing("Eye").constraints[0].target == thing("Aim")


def curves():
    command("curve.primitive_bezier_circle_add", arguments={"radius": 1})
    put(("object.data.bevel_depth", 0.1))
    return abs(bpy.context.view_layer.objects.active.data.bevel_depth - 0.1) < 1e-6


def growing():
    box("Geo")
    run("edit_nodes", target="GEOMETRY", name="Geo", add=[{"type": "GeometryNodeSubdivideMesh", "name": "More"}])
    return thing("Geo").modifiers[0].type == 'NODES'


def picture_effects():
    run("edit_nodes", target="COMPOSITOR", add=[{"type": "CompositorNodeGlare", "name": "Glow"}],
        link=[{"from_node": "Taken", "from_output": "Image", "to_node": "Glow", "to_input": "Image"},
              {"from_node": "Glow", "from_output": "Image", "to_node": "Picture", "to_input": "Image"}])
    tree = bpy.context.scene.compositing_node_group
    return tree.nodes["Picture"].inputs[0].links[0].from_node.name == "Glow"


def film():
    command("sequencer.effect_strip_add", arguments={"type": "TEXT", "frame_start": 1, "length": 48, "channel": 1})
    return len(bpy.context.scene.sequence_editor.strips) == 1


def fog():
    run("edit_nodes", target="WORLD", add=[{"type": "ShaderNodeVolumePrincipled", "name": "Fog"}])
    return "Fog" in bpy.context.scene.world.node_tree.nodes


def groups():
    box("C")
    run("update_object", name="C", collection="Set")
    run("update_object", name="c", collection="set")
    return list(bpy.data.collections["Set"].objects) == [thing("C")] and len(thing("C").users_collection) == 1


def lens():
    run("set_camera", location=[0, -5, 1], look_at=[0, 0, 0])
    put(("scene.camera.data.dof.use_dof", True), ("scene.camera.data.dof.aperture_fstop", 1.8))
    return bpy.context.scene.camera.data.dof.use_dof


def clay():
    box("Ball", shape="SPHERE")
    put(("object.data.remesh_voxel_size", 0.05))
    command("object.voxel_remesh", object="Ball")
    return len(thing("Ball").data.vertices) > 500


def every_area():
    for job in (bones, falling, cloth, cutting, smoke, snow, unwrapping, expressions, watching, curves, growing, picture_effects, film, fog,
                groups, lens, clay):
        empty()
        try:
            done, why = job(), ""
        except Exception as ex:
            done, why = False, repr(ex)
        check("it can do: " + job.__name__.replace("_", " "), done, why)
    out = []
    for name in dir(bpy.ops):
        if name.startswith("_") or name == "aratasi":
            continue
        out += ["{:s}.{:s}".format(name, one) for one in dir(getattr(bpy.ops, name)) if not one.startswith("_")]
    known = {command for command, _label, _text in commands._commands()}
    check("every command but aratasi's own buttons can be found", len(out) > 2000 and not set(out) - known, sorted(set(out) - known)[:10])
    check("every tool has a word for what it does", not [t["name"] for t in tools.TOOLS if t["name"] not in progress._WORDS and
                                                        t["name"] != "run_command"], [t["name"] for t in tools.TOOLS if t["name"] not in progress._WORDS])
    still = [name for name in ("animate", "act", "small_motion", "travel", "simulate", "effect", "film") if progress._WORDS[name] not in progress._MOVING]
    check("Play is offered after everything that makes something move", not still, still)


# -----------------------------------------------------------------------------
# Paint

def paint_at(obj, point):
    """``(r, g, b, amount)`` of the paint at a place on the surface."""
    from mathutils import geometry, Vector
    mesh, back = obj.data, obj.matrix_world.inverted()
    _found, spot, _normal, face = obj.closest_point_on_mesh(back @ Vector(point))
    mesh.calc_loop_triangles()
    uv = mesh.uv_layers["Paint"].uv
    best = None
    for triangle in (t for t in mesh.loop_triangles if t.polygon_index == face):
        corners = [mesh.vertices[v].co for v in triangle.vertices]
        flat = [uv[i].vector.to_3d() for i in triangle.loops]
        away = (geometry.closest_point_on_tri(spot, *corners) - spot).length
        if best is None or away < best[0]:
            best = away, geometry.barycentric_transform(spot, *corners, *flat)
    image = next(n.image for n in obj.active_material.node_tree.nodes if n.get("aratasi_paint"))
    side = image.size[0]
    x, y = (min(max(int(v * side), 0), side - 1) for v in best[1][:2])
    at = (y * side + x) * 4
    return [round(v, 3) for v in image.pixels[at:at + 4]]


def on_the_surface():
    empty()
    run("add_object", shape="CUBE", name="Box", size=[1, 1, 1], location=[0, 0, 0.5])
    run("add_object", shape="CUBE", name="Twin", size=[1, 1, 1], location=[3, 0, 0.5])
    run("set_material", names=["Box", "Twin"], color="#3366CC", material="Blue")
    text = run("paint", name="Box", color="#FF8000", radius=0.05, softness=0, strokes=[{"points": [[-0.5, -0.5, 0.5], [0.5, -0.5, 0.5]]}])
    print("     " + text.splitlines()[0])
    obj = thing("Box")
    check("the stroke is where it was put", paint_at(obj, (0.1, -0.5, 0.52)) == [1.0, 0.502, 0.0, 1.0], paint_at(obj, (0.1, -0.5, 0.52)))
    check("as wide as it was asked for", paint_at(obj, (0.1, -0.5, 0.548))[3] == 1 and paint_at(obj, (0.1, -0.5, 0.553))[3] == 0,
          (paint_at(obj, (0.1, -0.5, 0.548)), paint_at(obj, (0.1, -0.5, 0.553))))
    area = float(text.split("about ")[1].split()[0])
    check("and measured, with its round ends", abs(area - (0.1 + 3.14159 * 0.05 ** 2)) < 0.002, area)
    check("the other sides stay clean", paint_at(obj, (0, 0.5, 0.5))[3] == 0 and paint_at(obj, (0, 0, 1))[3] == 0)
    check("the colour below is kept", obj.active_material.node_tree.nodes["Paint over"].inputs[6].default_value[2] > 0.5)
    check("what shares the material does not get the paint", thing("Twin").active_material != obj.active_material and
          "Paint" not in thing("Twin").active_material.node_tree.nodes)
    run("paint", name="Box", color="#00FF00", radius=0.02, softness=0, strokes=[{"points": [[0, -0.5, 0.5]]}])
    check("paint goes over paint", paint_at(obj, (0, -0.5, 0.5))[:3] == [0.0, 1.0, 0.0] and paint_at(obj, (0.1, -0.5, 0.5))[:3] == [1.0, 0.502, 0.0])
    check("in one layer", sum(bool(n.get("aratasi_paint")) for n in obj.active_material.node_tree.nodes) == 1 and len(bpy.data.images) == 1)
    text = run("paint", name="Twin", color="#00FF00", radius=0.1, softness=0, strokes=[{"points": [[3, -0.5, 0.5]]}])
    check("the first paint has none before it", "from before" not in text, text)
    text = run("paint", name="Twin", color="#00FF00", radius=0.02, softness=0, strokes=[{"points": [[3, -0.5, 0.5]]}])
    check("paint that stays under new paint is said", "from before" in text and "with replace" in text, text)
    text = run("paint", name="Twin", color="#00FF00", radius=0.02, softness=0, replace=True, strokes=[{"points": [[3, -0.5, 0.5]]}])
    check("and can be replaced", "from before" not in text and paint_at(thing("Twin"), (3.05, -0.5, 0.5))[3] == 0, text)
    bpy.data.objects.remove(thing("Twin"))
    run("paint", name="Box", color="#000000", radius=0.05, softness=0, erase=True, strokes=[{"points": [[0.3, -0.5, 0.5]]}])
    check("and comes off again", paint_at(obj, (0.3, -0.5, 0.5))[3] == 0 and paint_at(obj, (0.1, -0.5, 0.5))[3] == 1)
    text, _image, bad = tools.run("paint", {"name": "Box", "color": "#FFFFFF", "radius": 0.05, "strokes": [{"points": [[0, -2, 0.5]]}]})
    check("a stroke beside the thing is refused, with the distance", bad and "1.5 m away" in text, text)

    run("add_object", shape="CUBE", name="Card", size=[1, 0.004, 1], location=[0, 5, 0.5])
    run("paint", name="Card", color="#FF0000", radius=0.1, strokes=[{"points": [[0, 4.998, 0.5]]}])
    check("it does not go through something thin", paint_at(thing("Card"), (0, 4.998, 0.5))[3] == 1 and
          paint_at(thing("Card"), (0, 5.002, 0.5))[3] == 0)
    run("add_object", shape="SPHERE", name="Head", size=[1, 1, 1], location=[0, -5, 0.5])
    run("update_object", name="Head", rotation=[0, 0, 30])
    head = thing("Head")
    spot = head.matrix_world @ head.closest_point_on_mesh((0.3, -0.9, 0.2))[1]
    run("paint", name="Head", color="#FF0000", radius=0.05, symmetry=["X"], strokes=[{"points": [list(spot)]}])
    own = head.matrix_world.inverted() @ spot
    own.x = -own.x
    check("symmetry follows the thing's own axes", paint_at(head, spot)[3] == 1 and paint_at(head, head.matrix_world @ own)[3] == 1)
    run("paint", name="Head", color="#FFFFFF", fill=True)
    check("fill takes all of it", all(paint_at(head, head.matrix_world @ v.co)[3] == 1 for v in list(head.data.vertices)[::37]))

    bpy.ops.ed.undo_push(message="before")
    run("paint", name="Box", color="#123456", radius=0.1, strokes=[{"points": [[-0.3, -0.5, 0.2]]}])
    bpy.ops.ed.undo_push(message="painted")
    painted = paint_at(thing("Box"), (-0.3, -0.5, 0.2))[3]
    bpy.ops.ed.undo()
    check("undo takes the paint back", painted == 1 and paint_at(thing("Box"), (-0.3, -0.5, 0.2))[3] == 0 and
          paint_at(thing("Box"), (0.1, -0.5, 0.5))[3] == 1, painted)


def in_one_piece():
    empty()
    box("Seat", z=0.5, size=(1, 1, 0.2))
    box("Hole", z=0.5, size=(0.2, 0.2, 0.2))
    text = run("combine", name="Seat", other="Hole", how="CUT")
    print("     " + text.splitlines()[0])
    seat = thing("Seat")
    volume, closed = meshes._volume(seat)
    check("a hole goes right through, also where both end alike", abs(volume - (0.2 - 0.008)) < 1e-6 and closed, (volume, closed))
    hit = seat.ray_cast(seat.matrix_world.inverted() @ Vector((0, 0, 2)), (0, 0, -1))
    check("and is open", not hit[0], hit)
    check("what cut it is gone, and its size said", "Hole" not in bpy.data.objects and "0.2 m wide in x" in text and not seat.modifiers, text)
    box("Far", x=5)
    text, _image, bad = tools.run("combine", {"name": "Seat", "other": "Far", "how": "CUT"})
    check("one that touches nothing is refused, and nothing is lost", bad and "do not touch" in text and "Far" in bpy.data.objects, text)
    box("Knob", z=0.65, size=(0.3, 0.3, 0.2))
    volume = meshes._volume(seat)[0]
    run("combine", name="Seat", other="Knob", how="JOIN", keep=True)
    check("two are melted together", meshes._volume(seat)[0] > volume + 0.005 and "Knob" in bpy.data.objects)

    text, _image, bad = tools.run("add_modifier", {"name": "Edge", "object": "Seat", "kind": "BEVEL", "amount": 0.01})
    check("the object under another key is found", not bad and [m.type for m in seat.modifiers] == ['BEVEL'], text)
    text, _image, bad = tools.run("add_modifier", {"name": "Edge", "kind": "BEVEL"})
    check("or it is said what name means", bad and "not a new name" in text and "Seat" in text, text)


def on_a_person():
    empty()
    run("add_person", kind="WOMAN", name="Ada")
    obj = thing("Ada")
    marks = obj["aratasi_landmarks"]
    point = next(marks[key] for key in marks.keys() if "chin" in key)
    began = time.perf_counter()
    run("paint", name="Ada", color="#AA2244", radius=0.004, strokes=[{"points": [list(point)]}])
    took = time.perf_counter() - began
    print("     a dot of 8 mm on a figure of {:d} points: {:.1f} s".format(len(obj.data.vertices), took))
    check("the finest paint works on a figure", took < 25, took)


def in_space():
    empty()
    square = [[0, 0, 0], [1, 0, 0], [1, 0, 1], [0, 0, 1]]
    text = run("draw", name="Sketch", color="#000000", fill_color="#FFCC00", radius=0.01, strokes=[{"points": square, "closed": True}])
    check("lines are drawn and measured", "3 m long" in text and "0.02 m wide" in text, text)
    data = thing("Sketch").data
    stroke = data.layers[0].frames[0].drawing.strokes[0]
    check("where they were put", [[round(v, 5) for v in p.position] for p in stroke.points] == square and stroke.cyclic)
    run("draw", name="Sketch", color="#000000", frame=10, strokes=[{"points": [[0, 0, 0], [0, 0, 2]]}])
    check("one drawing for each frame makes a film", [f.frame_number for f in data.layers[0].frames] == [1, 10])
    run("draw", name="Sketch", color="#000000", frame=10, replace=True, strokes=[{"points": [[0, 0, 0], [0, 0, 3]]}])
    check("a frame can be drawn again", len(data.layers[0].frames[1].drawing.strokes) == 1 and len(data.materials) == 2)


for part in (every_area, on_the_surface, in_one_piece, on_a_person, in_space):
    common.section(part)
common.finish()
