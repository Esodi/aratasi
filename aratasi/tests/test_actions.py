"""What the buttons do: guide projects, lights, materials, quality, the health check, dead-end fixes."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
from mathutils import Vector

import common
from common import check

from ui_aratasi import doctor, guide, lighting, materials, motion, quality, stages, state
from ui_aratasi.assistant import tools


def small_pictures():
    render = bpy.context.scene.render
    render.resolution_x, render.resolution_y = 160, 90


def guide_projects():
    for key, _label, _title in guide.PROJECTS:
        common.new_file()
        state.put("project", key)
        guide._ticked.clear()
        small_pictures()
        with bpy.context.temp_override(window=common.window()):
            for index, step in enumerate(guide.steps()):
                result = bpy.ops.aratasi.guide_do(index=index)
                check("guide {:s} step {:d} runs".format(key, index), result == {'FINISHED'}, step.title)
                if step.done is not None:
                    check("guide {:s} step {:d} counts as done".format(key, index),
                          guide.is_done(bpy.context, index), step.title)
            check("guide {:s} is complete".format(key), guide.current_step(bpy.context) is None,
                  guide.current_step(bpy.context))
            if key == 'FURNITURE':
                scene = bpy.context.scene
                bpy.context.view_layer.update()
                _center, radius = lighting.scene_bounds(scene, bpy.context.view_layer)
                check("the floor does not count when framing", radius < 1.0, radius)
                check("the camera moved in to the chair", scene.camera.location.length < 5.0,
                      tuple(scene.camera.location))


def lights_and_materials():
    common.new_file()
    context = bpy.context
    for key, _label, _text in lighting.PRESETS:
        check("light " + key, bpy.ops.aratasi.light_preset(preset=key) == {'FINISHED'})
        lamps = [o for o in context.scene.objects if o.type == 'LIGHT' and "aratasi_light" in o]
        check("light {:s} made lamps".format(key), lamps)
    lamps = [o for o in context.scene.objects if o.type == 'LIGHT' and "aratasi_light" in o]
    before = sum(o.data.energy for o in lamps)
    context.scene.aratasi.brightness = 200.0
    after = sum(o.data.energy for o in lamps)
    check("brightness doubles the power", abs(after - 2 * before) < 0.01 * before, (before, after))
    context.scene.aratasi.softness = 100.0
    context.scene.aratasi.softness = 0.0
    check("only one set of preset lamps",
          len([o for o in context.scene.objects if "aratasi_light" in o]) == len(lamps))

    cube = context.scene.objects["Cube"]
    stages.make_active(context, cube)
    for key in materials.PRESETS:
        check("material " + key, bpy.ops.aratasi.material_set(preset=key) == {'FINISHED'})
        check("material {:s} is on the object".format(key), cube.active_material is not None)
    check("rounded edges on", bpy.ops.aratasi.rounded_edges() == {'FINISHED'} and
          any(m.type == 'BEVEL' for m in cube.modifiers))
    bpy.ops.aratasi.rounded_edges()
    check("rounded edges off", not cube.modifiers[0].show_viewport)


def quality_levels():
    common.new_file()
    scene = bpy.context.scene
    for key, _label, _text in quality.LEVELS:
        bpy.ops.aratasi.render_quality(level=key)
        check("quality " + key, scene.render.engine == 'CYCLES' and scene.cycles.samples == quality._SETTINGS[key][0])
    small_pictures()
    bpy.ops.aratasi.render_quality(level='DRAFT')
    with bpy.context.temp_override(window=common.window()):
        bpy.ops.aratasi.render()
    estimate = quality.estimate(scene, 'DRAFT')
    check("an estimate exists after a render", estimate is not None and estimate >= 0, estimate)
    check("estimate reads as words", bool(quality.time_text(estimate)), quality.time_text(estimate))


def keys():
    return [issue.key for issue in doctor.issues]


def health_check():
    common.new_file()
    context = bpy.context
    scene = context.scene
    cube = scene.objects["Cube"]

    for name in ("Camera", "Light"):
        bpy.data.objects.remove(scene.objects[name])
    scene.world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.0
    doctor.scan(context)
    check("notices there is no camera", 'camera' in keys(), keys())
    check("notices there is no light", 'light' in keys(), keys())
    for key in ('camera', 'light'):
        bpy.ops.aratasi.doctor_fix(key=key)
        check("fixes " + key, key not in keys(), keys())

    lamp = bpy.data.objects.new("Lamp", bpy.data.lights.new("Lamp", 'POINT'))
    scene.collection.objects.link(lamp)
    context.view_layer.update()
    doctor.scan(context)
    inside = [k for k in keys() if k.startswith("inside")]
    check("notices a lamp inside the cube", inside, keys())
    if inside:
        with context.temp_override(window=common.window()):
            check("show me works", bpy.ops.aratasi.doctor_show(key=inside[0]) == {'FINISHED'})
        bpy.ops.aratasi.doctor_fix(key=inside[0])
        context.view_layer.update()
        doctor.scan(context)
        check("moves the lamp out", not [k for k in keys() if k.startswith("inside")], keys())

    image = bpy.data.images.new("gone", 4, 4)
    image.source = 'FILE'
    image.filepath = "//not_there.png"
    material = materials.create("m", (1, 0, 0, 1))
    node = material.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    materials.assign(cube, material)
    doctor.scan(context)
    check("notices a missing picture", 'images' in keys(), keys())

    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 4096
    doctor.scan(context)
    check("notices very high samples", 'samples' in keys(), keys())
    bpy.ops.aratasi.doctor_fix(key='samples')
    check("lowers the samples", 'samples' not in keys() and scene.cycles.samples < 1500, scene.cycles.samples)

    modifier = cube.modifiers.new("s", 'SUBSURF')
    modifier.subdivision_type = 'SIMPLE'
    modifier.levels = 9
    scene.render.use_simplify = False
    doctor.scan(context)
    check("notices heavy geometry", 'heavy' in keys(), keys())
    if 'heavy' in keys():
        bpy.ops.aratasi.doctor_fix(key='heavy')
        check("simplifies it", 'heavy' not in keys(), keys())


def dead_ends():
    common.new_file()
    context = bpy.context
    cube = context.scene.objects["Cube"]
    stages.make_active(context, cube)

    check("a cube has little detail", stages.has_little_detail(cube))
    bpy.ops.aratasi.sculpt_detail(action='ADD')
    added = len(cube.data.vertices)
    check("add detail gives points", added > 2000, added)
    bpy.ops.aratasi.sculpt_detail(action='MORE')
    more = len(cube.data.vertices)
    check("more detail gives more", more > added, (added, more))
    bpy.ops.aratasi.sculpt_detail(action='LESS')
    check("less detail gives fewer", len(cube.data.vertices) < more)

    common.new_file()
    context = bpy.context
    cube = context.scene.objects["Cube"]
    stages.make_active(context, cube)
    cube.data.uv_layers.remove(cube.data.uv_layers[0])
    materials.assign(cube, materials.preset('OAK'))
    check("nothing to paint on at first", stages.paint_image(cube) is None)
    check("paint setup runs", bpy.ops.aratasi.paint_setup(size='1024') == {'FINISHED'})
    check("now there is a picture to paint", stages.paint_image(cube) is not None)
    check("the oak is still seen where nothing is painted", stages.paint_image(cube).pixels[3] == 0 and materials.own_socket(cube.active_material, "Base Color", plain=False).is_linked)
    check("and we are painting", cube.mode == 'TEXTURE_PAINT', cube.mode)
    image = stages.paint_image(cube)
    image.pixels[0]  # Make the pixels exist, then change one as a brush stroke would.
    pixels = list(image.pixels)
    pixels[0:4] = [1.0, 0.0, 0.0, 1.0]
    image.pixels[:] = pixels
    image.update()
    name = image.name
    path = os.path.join(common.out_folder(), "painted.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
    bpy.ops.wm.open_mainfile(filepath=path)
    kept = [round(v, 2) for v in bpy.data.images[name].pixels[0:4]]
    check("a brush stroke survives save and reopen", kept == [1.0, 0.0, 0.0, 1.0], kept)


def stage_switching():
    common.new_file()
    with bpy.context.temp_override(window=common.window()):
        for key, _label, _text in stages.STAGES:
            check("go to " + key, bpy.ops.aratasi.stage(stage=key) == {'FINISHED'})


def animation():
    common.new_file()
    context = bpy.context
    cube = context.scene.objects["Cube"]
    stages.make_active(context, cube)
    context.scene.frame_set(1)
    check("save pose", bpy.ops.aratasi.save_pose() == {'FINISHED'})
    context.scene.frame_set(24)
    cube.location.x = 3.0
    bpy.ops.aratasi.save_pose()
    check("two poses", motion.pose_frames(cube) == [1, 24], motion.pose_frames(cube))
    for key, _label, _text in motion.STYLES:
        check("motion " + key, bpy.ops.aratasi.motion_style(style=key) == {'FINISHED'})


for function in (guide_projects, lights_and_materials, quality_levels, health_check, dead_ends,
                 stage_switching, animation):
    common.section(function)
bpy.ops.mesh.primitive_cube_add()
bpy.context.object.name = "Loose one"
text, _picture, bad = tools.run("run_command", {"command": "object.shade_smooth", "arguments": {"object": "Loose one"}})
check("a thing named among the arguments of a command is meant for the tool", not bad and all(p.use_smooth for p in bpy.data.objects["Loose one"].data.polygons), text)
common.finish()
