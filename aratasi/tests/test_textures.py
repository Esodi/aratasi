# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Age and weather that follow a shape, textures out of the person's pictures, labels, and finished pictures: measured on the surface.

    aratasi --background --factory-startup --python-exit-code 1 --python test_textures.py

The environment variable PARTS names the parts to run, so that they can run side by side; without it all of them run.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402
from common import check  # noqa: E402


def run(tool, /, _fails=False, _off=False, **arguments):
    from ui_aratasi.assistant import tools
    text, _image, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments), False, text)
    if "DEVIATION" in text and not _off:
        check("{:s} {!s} does what was asked".format(tool, arguments), False, text)
    return text


def fresh():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    for block in (bpy.data.materials, bpy.data.meshes, bpy.data.images):  # Else pictures of the part before are counted too.
        for one in list(block):
            block.remove(one)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = 1, 250
    scene.render.fps, scene.render.fps_base = 24, 1.0
    scene.frame_set(1)
    return scene


def thing(name, points, faces, location=(0, 0, 0)):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    obj.location = location
    bpy.context.view_layer.update()
    return obj


def ell(name="Ell"):
    """An L of a metre, half a metre high: it has edges and one hollow, and its largest sides look up and down."""
    flat = [(-.5, -.5), (.5, -.5), (.5, -.1), (-.1, -.1), (-.1, .5), (-.5, .5)]
    points = [(x, y, z) for z in (0, .5) for x, y in flat]
    return thing(name, points, [(5, 4, 3, 2, 1, 0), (6, 7, 8, 9, 10, 11), *((i, (i + 1) % 6, 6 + (i + 1) % 6, 6 + i) for i in range(6))])


def cube(name="Cube", size=1.0, location=(0, 0, 0)):
    h = size / 2
    points = [(x, y, z) for x in (-h, h) for y in (-h, h) for z in (-h, h)]
    return thing(name, points, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], location)


def layer_of(obj, kind):
    return obj.active_material.node_tree.nodes["Layer " + kind.lower()]


def seen(obj, socket, side=256):
    """What an output of the nodes of a thing is on its surface: ``(places, where they look, values)``."""
    from ui_aratasi.assistant import baking, painting
    material = obj.active_material.copy()
    tree = material.node_tree
    node = tree.nodes[socket[0]]
    lamp, end = tree.nodes.new('ShaderNodeEmission'), next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL')
    if len(socket) > 2:  # An input: what goes into it, or its own value.
        into = node.inputs[socket[1]]
        if into.is_linked:
            tree.links.new(into.links[0].from_socket, lamp.inputs[0])
        else:
            value = into.default_value
            lamp.inputs[0].default_value = value[:] if hasattr(value, "__len__") else (value, value, value, 1)
    else:
        tree.links.new(node.outputs[socket[1]], lamp.inputs[0])
    tree.links.new(lamp.outputs[0], end.inputs[0])
    name = painting._flat(obj, "Test")
    image = bpy.data.images.new("Test", side, side, float_buffer=True)
    image.colorspace_settings.name = 'Non-Color'
    with baking.ready(obj, 1) as shine:
        obj.data.uv_layers.active = obj.data.uv_layers[name]
        shine(material, image, 0)
    corners, where = painting._triangles(obj, obj.data.uv_layers[name])
    values = baking.pixels_of(image).reshape(side, side, 4)[..., :3]
    normal = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-12)[:, None]
    places, looks, found = [], [], []
    for which, x, y, weights in painting._pixels_of(where, side):
        real = weights.min(axis=1) > 0.002
        places.append(np.einsum('ij,ijk->ik', weights[real], corners[which[real]]))
        looks.append(normal[which[real]])
        found.append(values[y[real], x[real]])
    obj.data.uv_layers.remove(obj.data.uv_layers[name])
    bpy.data.images.remove(image)
    bpy.data.materials.remove(material)
    return np.concatenate(places), np.concatenate(looks), np.concatenate(found)


def decoded(picture):
    """A picture of the assistant as rows from the top."""
    import base64
    from ui_aratasi.assistant import views
    path = os.path.join(bpy.app.tempdir, "decoded.png")
    with open(path, "wb") as handle:
        handle.write(base64.b64decode(picture))
    return np.array(views.pixels(path))


def save(folder, name, values):
    os.makedirs(folder, exist_ok=True)
    high, wide = values.shape[:2]
    pixels = np.ones((high, wide, 4), np.float32)
    pixels[..., :3] = values if values.ndim == 3 else values[..., None]
    image = bpy.data.images.new("t", wide, high, alpha=False)
    image.colorspace_settings.name = 'Non-Color'
    image.pixels.foreach_set(pixels.ravel())
    image.filepath_raw, image.file_format = os.path.join(folder, name), 'PNG'
    image.save()
    bpy.data.images.remove(image)
    return os.path.join(folder, name)


def project_folder(name):
    from ui_aratasi import project
    folder = os.path.join(common.out_folder(), name)
    if os.path.isdir(folder):
        import shutil
        shutil.rmtree(folder)
    os.makedirs(folder)
    project.open_folder(folder)
    return folder


def ago():
    """Every kind covers as much as was asked, and lies where it does in life."""
    from ui_aratasi.assistant import aging
    fresh()
    ell()
    kinds = {}
    for kind, amount in (("WORN", 15), ("RUST", 30), ("DIRT", 35), ("MOSS", 30), ("STAINS", 25), ("SOOT", 40), ("WET", 50), ("SCRATCHES", 50), ("CRACKS", 50), ("DUST", 60), ("SNOW", 60)):
        run("weather", names=["Ell"], kind=kind, amount=amount)
        obj = bpy.data.objects["Ell"]
        places, looks, share = seen(obj, ("Layer " + kind.lower(), "Share"))
        share = share[:, 0] / {'DUST': .75, 'STAINS': .75, 'DIRT': .9}.get(kind, 1)
        most = aging.KINDS[kind][0]
        up = looks[:, 2] > 0.9
        base = share[up].mean() if kind in aging.FALLS else share.mean()
        check("{:s} covers what was asked".format(kind), abs(base - amount / 100 * most) < 0.035 * max(most, 0.3), (round(float(base), 3), amount / 100 * most))
        kinds[kind] = places, looks, share
        run("weather", names=["Ell"], kind=kind, remove=True)
        check("{:s} is gone again".format(kind), aging.layers_of(obj.active_material) == {} and not [n for n in obj.active_material.node_tree.nodes if aging._NODE in n])
    places, looks, share = kinds["WORN"]
    # How far the nearest outer edge is: of the box around it, and of the two walls of the notch.
    side, up = np.abs(looks[:, 2]) < 0.1, looks[:, 2] > 0.9
    away = np.minimum(places[:, 2], 0.5 - places[:, 2])
    check("paint is worn off at the edges", share[side & (away < 0.01)].mean() > 5 * share[side & (away > 0.15)].mean() + 0.2, (share[side & (away < 0.01)].mean(), share[side & (away > 0.15)].mean()))
    notch = side & (((np.abs(places[:, 0] + .1) < .002) & (places[:, 1] > -.1)) | ((np.abs(places[:, 1] + .1) < .002) & (places[:, 0] > -.1)))
    deep = notch & (np.hypot(places[:, 0] + .1, places[:, 1] + .1) < 0.03)
    middle = away > 0.12
    check("and not in the hollow", share[deep & middle].mean() < 0.05, share[deep & middle].mean())
    places, looks, share = kinds["DIRT"]
    check("dirt gathers in the hollow", share[deep & middle].mean() > 0.9 > 2 * share[notch & middle & ~deep].mean() or share[deep & middle].mean() > share[side & middle & ~notch].mean() + 0.3, share[deep & middle].mean())
    check("and at the bottom", share[side & (places[:, 2] < 0.05)].mean() > share[side & (places[:, 2] > 0.3)].mean() + 0.1)
    for kind in ("MOSS", "DUST", "SNOW"):
        _places, looks, share = kinds[kind]
        check("{:s} lies on top and not below".format(kind), share[looks[:, 2] > 0.9].mean() > 0.5 and share[looks[:, 2] < -0.9].mean() < 0.02, (share[looks[:, 2] > 0.9].mean(), share[looks[:, 2] < -0.9].mean()))
    _places, looks, share = kinds["SNOW"]
    check("snow does not stick to walls", share[np.abs(looks[:, 2]) < 0.1].mean() < 0.02)
    _places, looks, share = kinds["STAINS"]
    check("stains run down the sides", share[side].mean() > 3 * share[up].mean() + 0.1, (share[side].mean(), share[up].mean()))


def turned():
    """What looks up is told in the scene, for things that are turned, stretched or mirrored."""
    fresh()
    for name, rotation, scale in (("Turned", (1.2, 0.4, 0.8), (1, 1, 1)), ("Stretched", (0.5, 0, 0.3), (2, 0.4, 1)), ("Mirrored", (0.3, 0.2, 0), (-1, 1, 1))):
        obj = ell(name)
        obj.rotation_euler, obj.scale = rotation, scale
        bpy.context.view_layer.update()
        run("weather", names=[name], kind="SNOW", amount=80)
        _places, looks, share = seen(obj, ("Layer snow", "Share"))
        if scale[0] < 0:
            looks = -looks
        above, below = looks[:, 2] > 0.75, looks[:, 2] < 0
        check("snow lies on top of a thing that is {:s}".format(name.lower()), share[above, 0].mean() > 0.5 and share[below, 0].mean() < 0.02, (share[above, 0].mean(), share[below, 0].mean()))


def in_a_full_scene():
    """What else is there has no say in how a thing ages, and stays as it is."""
    fresh()
    cube("Alone")
    alone = run("weather", names=["Alone"], kind="WORN", amount=20)
    fresh()
    cube("Alone")
    for i in range(40):
        cube("Other {:d}".format(i), 1.0, (1.02 * (i % 8 - 4 or 9), 1.02 * (i // 8 - 2), 0))
    bpy.data.objects["Other 3"].hide_render = True
    world = bpy.context.scene.world
    among = run("weather", names=["Alone"], kind="WORN", amount=20)
    check("a thing among many ages as it does alone", among.split("MEASURED")[0] == alone.split("MEASURED")[0], (alone[:200], among[:200]))
    check("and the others are seen as before", [o.name for o in bpy.context.scene.objects if o.hide_render] == ["Other 3"] and bpy.context.scene.world == world,
          [o.name for o in bpy.context.scene.objects if o.hide_render])


def together():
    """Layers on each other, things that share, another material, another shape, and a film."""
    from ui_aratasi.assistant import aging
    scene = fresh()
    first, second = ell("One"), ell("Two")
    second.location.x = 2
    run("set_material", names=["One", "Two"], color="#2255AA", roughness=0.3, metallic=0.0)
    paint = first.active_material
    run("weather", names=["One"], kind="DUST", amount=50)
    run("weather", names=["One"], kind="WORN", amount=20)
    run("weather", names=["One"], kind="RUST", amount=30)
    check("the other thing with this material stays new", second.active_material == paint and first.active_material != paint and not aging.layers_of(paint))
    order = []
    node = next(n for n in first.active_material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs["Base Color"].links[0].from_node
    while node is not None and aging._NODE in node:
        order.append(node[aging._NODE])
        node = node.inputs["Color"].links[0].from_node if node.inputs["Color"].is_linked else None
    check("dust lies on rust, and rust on bare metal", order == ["DUST", "RUST", "WORN"], order)
    pictures = [i for i in bpy.data.images if aging._MAP in i]
    check("one picture of the edges serves them all", len(pictures) == 1, len(pictures))
    places, _looks, color = seen(first, ("Principled BSDF", "Metallic", "input"))
    share = seen(first, ("Layer worn", "Share"))[2][:, 0]
    check("bare metal is metal, and paint is not", color[share > 0.99, 0].max() > 0.9 and color[(share < 0.01), 0].mean() < 0.05)
    text = run("set_material", names=["One"], color="#AA2222", roughness=0.5, metallic=0.0)
    check("a new colour keeps what time left", set(aging.layers_of(first.active_material)) == {"DUST", "WORN", "RUST"} and "keeps its" in text, text)
    # An aged material on something else: its edges are elsewhere.
    box = cube("Box", 0.6, (0, 2, 0.3))
    box.data.materials.append(first.active_material)
    run("weather", names=["Box"], kind="MOSS", amount=30)
    check("the wear of one thing is not taken over by another", set(aging.layers_of(box.active_material)) == {"MOSS"} and set(aging.layers_of(first.active_material)) == {"DUST", "WORN", "RUST"})
    check("nothing to fix", "another shape" not in run("check_scene"))
    for vertex in first.data.vertices[:3]:
        vertex.co.x *= 1.4
    check("a changed shape is noticed", "another shape" in run("check_scene"))
    run("weather", names=["One"], kind="RUST", amount=30)
    check("and put right", "another shape" not in run("check_scene"))
    run("weather", names=["One"], remove=True)
    color = next(n for n in first.active_material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs["Base Color"]
    check("without its layers it is as it was", not color.is_linked and abs(color.default_value[0] - 0.402) < 0.01, tuple(color.default_value))
    # In a film.
    run("weather", names=["Two"], kind="RUST", amount=70, grows_from=5, first_frame=10, seconds=2)
    shares = []
    for frame in (10, 34, 58):
        scene.frame_set(frame)
        shares.append(float(seen(second, ("Layer rust", "Share"))[2][:, 0].mean()))
    check("rust spreads evenly in a film", all(abs(a - b) < 0.05 for a, b in zip(shares, (0.05, 0.375, 0.7))), shares)
    run("weather", names=["Two"], kind="RUST", amount=20)
    scene.frame_set(58)
    check("and stands still when it is set again", abs(float(seen(second, ("Layer rust", "Share"))[2][:, 0].mean()) - 0.2) < 0.04)
    copy = second.copy()
    scene.collection.objects.link(copy)
    check("things of one shape share it", "1 more of the same shape" in run("weather", names=["Two"], kind="DIRT"))
    for arguments, word in (({"names": ["Two"], "kind": "RUST", "amount": 140}, "percent"), ({"names": ["Two"]}, "give kind"), ({"names": ["Two"], "kind": "SNOW", "remove": True}, "no snow"), ({"names": ["Nobody"], "kind": "RUST"}, "Nobody")):
        text = run("weather", _fails=True, **arguments)
        check("a wrong call says why: {:s}".format(word), word in text, text)


def bricks(wide=0.9, count=512):
    """A wall of bricks 0.225 m long and 0.075 m high, with joints 8 mm deep: its colour and its heights."""
    y, x = (np.mgrid[:count, :count] + 0.5) / count * wide
    row = np.floor(y / 0.075)
    along = (x + (row % 2) * 0.1125) % 0.225
    near = np.minimum(np.minimum(along, 0.225 - along), np.minimum(y % 0.075, 0.075 - y % 0.075))
    t = np.clip((near - 0.003) / 0.007, 0, 1)
    t = t * t * (3 - 2 * t)
    return np.where(t[..., None] > 0.5, (0.6, 0.25, 0.2), (0.75, 0.72, 0.7)), t * 0.008, t


def normals(heights, wide, down=False):
    step = 2 * wide / heights.shape[1]
    gx, gy = (np.roll(heights, -1, 1) - np.roll(heights, 1, 1)) / step, (np.roll(heights, -1, 0) - np.roll(heights, 1, 0)) / step
    up = 1 / np.sqrt(1 + gx ** 2 + gy ** 2)
    return np.stack([-gx * up, (gy if down else -gy) * up, up], -1) * 0.5 + 0.5


def pictures():
    """A texture set: told apart, in its real size, with its real relief."""
    from ui_aratasi import desk, project
    from ui_aratasi.assistant import dressing, tools
    fresh()
    for name, kind in (("Metal032_1K-JPG_Color.jpg", 'COLOR'), ("Metal032_1K-JPG_Metalness.jpg", 'METAL'), ("wood_nor_gl_4k.exr", 'NORMAL'), ("T_Wall_N.png", 'NORMAL'), ("T_Wall_R.png", 'ROUGHNESS'),
                       ("fabric-ambientOcclusion.png", 'SHADE'), ("PavingStones_Displacement.png", 'HEIGHT'), ("tex_ORM.png", 'ARM'), ("Rough_Wood_basecolor.png", 'COLOR'), ("rusty_metal_rough_2k.png", 'ROUGHNESS'),
                       ("wall-metallic-roughness.png", 'MR'), ("leaf_opacity.png", 'OPACITY'), ("lampEmissive.png", 'GLOW'), ("marble.jpg", ''), ("plaster_diff_1k.jpg", 'COLOR'), ("Glossiness.tga", 'GLOSS')):
        check("{:s} is told by its name".format(name), dressing._kind_by_name(name) == kind, dressing._kind_by_name(name))
    folder = project_folder("textures")
    color, heights, t = bricks()
    inside = os.path.join(folder, "Old bricks")
    save(inside, "OldBricks_BaseColor.png", color)
    save(inside, "OldBricks_NormalDX.png", normals(heights, 0.9, True))
    save(inside, "OldBricks_Glossiness.png", np.where(t > 0.5, 0.3, 0.1))
    save(inside, "OldBricks_AO.png", 0.5 + 0.5 * t)
    save(folder, "rusty_metal.png", np.stack([0.5 + 0.2 * t, 0.3 * t + 0.1, 0.2 * t], -1))
    project.forget()
    wall = cube("Wall", 1.0, (0, 0, 1))
    wall.scale = 1.8, 0.2, 2.0
    bpy.context.view_layer.update()
    asked = tools.needs_approval("use_textures", False, {"names": ["Wall"], "files": ["Old bricks"]})
    desk.now().pointed.add(project.find_file("Old bricks").path)
    check("files the person did not point at need a yes", asked and not tools.needs_approval("use_textures", False, {"names": ["Wall"], "files": ["Old bricks"]}))
    text = run("use_textures", names=["Wall"], files=["Old bricks"], size=0.9)
    check("every picture finds its use", all(word in text for word in ("colour", "relief", "gloss, turned into roughness", "shade in the hollows")), text)
    check("green that runs downwards is put right", "DirectX" in text, text)
    check("the relief is as deep as it was", 7.4 < float(text.split("The relief is ")[1].split(" mm")[0]) < 8.7, text)
    places, looks, found = seen(wall, ("Principled BSDF", "Base Color", "input"), 1024)
    front = looks[:, 1] < -0.9
    mortar = found[:, 1] > 0.2
    # Joints lie flat every 75 mm, whatever the thing was stretched to.
    lines = [np.mean(np.minimum((places[front & mortar, 2] + s) % 0.075, 0.075 - (places[front & mortar, 2] + s) % 0.075) < 0.006) for s in np.linspace(0, 0.074, 38)]
    check("bricks have their real height", max(lines) > 0.65, max(lines))
    wall.scale.x = 3.6  # Made longer later: more bricks, and not longer ones.
    bpy.context.view_layer.update()
    places, looks, found = seen(wall, ("Principled BSDF", "Base Color", "input"), 1024)
    front, mortar = looks[:, 1] < -0.9, found[:, 1] > 0.2
    halves = []
    for row in range(6):
        up = (places[:, 2] - 1) / 0.075  # Its middle is a metre high.
        middle = front & (np.abs(up % 1 - 0.5) < 0.25) & (np.floor(up) == row - 3)
        halves.append(max(np.mean(np.minimum((places[middle & mortar, 0] + s) % 0.225, 0.225 - (places[middle & mortar, 0] + s) % 0.225) < 0.008) for s in np.linspace(0, 0.224, 60)))
    check("and their real length, also when the wall is made longer", np.median(halves) > 0.9, halves)
    rough = seen(wall, ("Principled BSDF", "Roughness", "input"), 256)[2]
    check("gloss became roughness", 0.68 < np.median(rough) < 0.72, np.median(rough))
    # The relief by itself, against heights that are known.
    n = 256
    y, x = np.mgrid[:n, :n] / n
    made = 0.004 * np.sin(2 * np.pi * 3 * x) * np.cos(2 * np.pi * 2 * y) + 0.001 * np.sin(2 * np.pi * (7 * x + 3 * y))
    for down in (False, True):
        back, turned_ = dressing.heights(np.round(normals(made, 0.5, down) * 255) / 255, 0.5)
        check("a normal map gives back its heights{:s}".format(", green down" if down else ""), turned_ == down and np.abs(back - (made - made.mean())).max() < 0.0002, (turned_, np.abs(back - made).max()))
    # Around a tower, without a seam.
    run("create_surface", name="Tower", profile=[[0.5, 0], [0.5, 1.5]], location=[4, 0, 0])
    text = run("use_textures", names=["Tower"], files=["Old bricks"], size=0.9)
    check("a round thing is gone round", "without a seam" in text, text)
    tower = bpy.data.objects["Tower"]
    places, looks, found = seen(tower, ("Principled BSDF", "Base Color", "input"), 1024)
    row = np.abs((places[:, 2] / 0.075) % 1 - 0.5) < 0.2
    angle = np.arctan2(places[:, 0] - 4, -places[:, 1])
    behind = row & (np.abs(np.abs(angle) - np.pi) < 0.35)
    half = np.pi / (round(2 * np.pi * 0.5 / 0.9) * 4)  # Half a brick: the rows are set off by as much.
    joints = angle[behind & (found[:, 1] > 0.2)]
    good = max(np.mean(np.minimum((joints + s) % half, half - (joints + s) % half) < 0.02) for s in np.linspace(0, half, 80))
    check("the bricks meet behind it", good > 0.9, good)
    # A single picture whose name speaks of metal, and wrong calls.
    text = run("use_textures", names=["Wall"], files=["rusty_metal.png"])
    check("a picture of metal is a colour", "rusty_metal.png is the colour" in text and "guess" in text, text)
    for arguments, word in (({"files": ["nothing.png"]}, "nothing.png"), ({"files": []}, "give files"), ({"files": ["Old bricks"], "size": -1}, "size"), ({"files": ["OldBricks_NormalDX.png"]}, "no picture with the colour")):
        text = run("use_textures", names=["Wall"], _fails=True, **arguments)
        check("a wrong call says why: {:s}".format(word), word in text, text)
    check("a colour and a relief do", "relief" in run("use_textures", names=["Wall"], files=["OldBricks_NormalDX.png"], color="#777777", size=0.9))


def stickers():
    """Labels: their size and form on the surface, on flat, round and doubly bent things, and what happens to them later."""
    from ui_aratasi.assistant import aging, labels
    fresh()
    folder = project_folder("labels")
    n, m = 300, 200
    y, x = np.mgrid[:m, :n]
    save(folder, "check.png", np.stack([x / n, y / m, np.full((m, n), 0.5)], -1).astype(np.float32))
    from ui_aratasi import project
    project.forget()

    def lies(obj, name, width, height, side=512):
        """Where the label says it is, against where the surface really is."""
        attribute = "Label " + name
        node = next(k for k in obj.active_material.node_tree.nodes if k.get("aratasi_label") == attribute and k.bl_idname == 'ShaderNodeAttribute')
        places, looks, found = seen(obj, (node.name, "Vector"), side)
        on = (found[:, 2] > 0.99) & (found[:, 0] > 0) & (found[:, 0] < 1) & (found[:, 1] > 0) & (found[:, 1] < 1)
        return places[on], looks[on], (found[on, :2] - 0.5) * (width, height)

    box = cube("Box", 0.4, (0, 0, 0.2))
    text = run("add_label", name="Box", file="check.png", side="FRONT", width=0.18, turn=30)
    places, _looks, flat = lies(box, "check", 0.18, 0.12)
    turn = math.radians(30)
    wanted = np.stack([flat[:, 0] * math.cos(turn) - flat[:, 1] * math.sin(turn), np.full(len(flat), -0.2), flat[:, 0] * math.sin(turn) + flat[:, 1] * math.cos(turn) + 0.2], 1)
    check("a label lies where it should, turned and in its size", len(flat) > 100 and np.abs(places - wanted).max() < 0.001 and "keeps its form" in text, (len(flat), np.abs(places - wanted).max(), text))
    for side, axis, sign in (("TOP", 2, 1), ("RIGHT", 0, 1), ("LEFT", 0, -1), ("BACK", 1, 1), ("BOTTOM", 2, -1)):
        run("add_label", name="Box", text=side, side=side, width=0.2)
        size = labels.known(box.data)["Label " + side]
        places, looks, flat = lies(box, side, size["width"], size["height"])
        across = places[np.argmax(flat[:, 0])] - places[np.argmin(flat[:, 0])]
        right = np.cross((0, 1, 0) if axis == 2 else (0, 0, 1), np.eye(3)[axis] * sign)
        check("{:s} is on that side, and not mirrored".format(side), (looks[:, axis] * sign).min() > 0.99 and across @ right > 0.15, across)
    # Around a bottle: along the surface and not across.
    run("create_surface", name="Bottle", profile=[[0.04, 0], [0.04, 0.2]], location=[1, 0, 0])
    bottle = bpy.data.objects["Bottle"]
    text = run("add_label", name="Bottle", file="check.png", at=[1, -0.04, 0.1], width=0.12)
    places, _looks, flat = lies(bottle, "check", 0.12, 0.08)
    angle = np.arctan2(places[:, 0] - 1, -places[:, 1])
    check("a label goes around a bottle in its full width", np.abs(angle * 0.04 - flat[:, 0]).max() < 0.0012 and np.abs(places[:, 2] - 0.1 - flat[:, 1]).max() < 0.0006, (np.abs(angle * 0.04 - flat[:, 0]).max(), text))
    # On a ball it is stretched, and the answer says how much.
    bpy.ops.mesh.primitive_uv_sphere_add(radius=0.1, segments=48, ring_count=24, location=(2, 0, 0.1))
    ball = bpy.context.object
    ball.name = "Ball"
    text = run("add_label", name="Ball", file="check.png", width=0.1)
    places, looks, flat = lies(ball, "check", 0.1, 0.0667)
    away = np.arccos(np.clip(-(places[:, 1]) / 0.1, -1, 1)) * 0.1
    check("on a ball it is hardly stretched", np.abs(np.hypot(*flat.T) - away).max() < 0.006 and "bent both ways" in text, (np.abs(np.hypot(*flat.T) - away).max(), text))
    # Over the edge of the surface, and over a fence with gaps.
    text = run("add_label", name="Box", file="check.png", at=[0.2, -0.2, 0.39], width=0.1, label="corner", _off=True)
    check("a label that does not fit is reported", "WARNING: only" in text and "DEVIATION" in text, text)
    points, faces = [], []
    for i in range(6):
        b = len(points)
        points += [(x, y, z) for x in (i * 0.1, i * 0.1 + 0.09) for y in (0, 0.02) for z in (0, 0.5)]
        faces += [tuple(b + k for k in f) for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))]
    thing("Fence", points, faces, (3, 0, 0))
    text = run("add_label", name="Fence", text="NO\nENTRY", side="FRONT", width=0.4)
    check("writing goes on across gaps", "across the gaps" in text and "falls into the gaps" in text and "WARNING" not in text, text)
    # What becomes of it.
    run("weather", names=["Bottle"], kind="DIRT", amount=30)
    order = aging.lowest(bottle.active_material).inputs["Color"]
    check("dirt lies over the label", order.is_linked and order.links[0].from_node.get("aratasi_label") == "Label check")
    text = run("set_material", names=["Bottle"], preset="GLASS")
    order = aging.lowest(bottle.active_material).inputs["Color"]
    check("another material keeps label and dirt", "dirt and label" in text and order.is_linked and order.links[0].from_node.get("aratasi_label") == "Label check", text)
    run("add_label", name="Bottle", file="check.png", at=[1, -0.04, 0.12], width=0.06)
    check("the same label again takes the place of the first", [k for k in bottle.data.attributes.keys() if k.startswith("Label")] == ["Label check"] and labels.known(bottle.data)["Label check"]["width"] == 0.06)
    run("add_label", name="Bottle", label="check", remove=True)
    check("a label comes off without a trace", not [k for k in bottle.data.attributes.keys() if k.startswith("Label")] and not [n for n in bottle.active_material.node_tree.nodes if "aratasi_label" in n]
          and not aging.lowest(bottle.active_material).inputs["Color"].is_linked)
    # The assistant sees and is told what it put on.
    from ui_aratasi.assistant import tools, views
    drum = "Seen drum"
    run("add_object", shape="CYLINDER", name=drum, size=[0.6, 0.6, 0.88], location=[5, 0, 0.44])
    barrel = bpy.data.objects[drum]
    round_ = {bool(p.use_smooth) for p in barrel.data.polygons}
    sharp = sum(e.use_edge_sharp for e in barrel.data.edges)
    check("a drum is round, with sharp ends", round_ == {True} and sharp == 96, (round_, sharp))
    text = run("add_label", name=drum, label="OIL", side="FRONT", width=0.3, color="#FFFF00")
    check("what it is called is written on it, and that nothing is behind it is said", "letters #FFFF00 on the bare surface" in text and "give background" in text, text)
    run("add_label", name=drum, text="OIL", side="FRONT", width=0.3, color="#101010", background="#F2C230")
    run("weather", names=[drum], kind="RUST", amount=25)
    told = labels.told(barrel)
    check("what lies on it is told", "rust on 25 % of it" in told and "label OIL, 0.3 m wide, letters #101010 on a label of #F2C230" in told, told)
    kept = bpy.context.scene.world, len(bpy.data.worlds), len(bpy.data.lights), len(bpy.data.objects), bpy.context.scene.render.engine
    for style, wanted in ((None, True), ("SOLID", False)):
        words, picture, failed = tools.run("look", {"view": "FRONT", "focus": drum, **({"style": style} if style else {})})
        rows = decoded(picture)
        yellow = float(((rows[..., 0] > 0.55) & (rows[..., 1] > 0.4) & (rows[..., 2] < 0.45)).mean())
        check("a look {:s} the sticker".format("shows" if wanted else "for the form leaves out"), not failed and (yellow > 0.01) == wanted and ("with its textures" in words) == wanted, (words, yellow))
    words, picture = views.sheet([drum])
    rows = decoded(picture)
    yellow = [float(((part[..., 0] > 0.55) & (part[..., 1] > 0.4) & (part[..., 2] < 0.45)).mean()) for part in (rows[:384, :512], rows[:384, 516:], rows[388:, :512], rows[388:, 516:])]
    check("so does the picture after each turn", yellow[0] > 0.003 and yellow[3] > 0.001 and yellow[1] < 1e-4 and "show its textures" in words, (yellow, words))
    check("and leaves the scene as it was", kept == (bpy.context.scene.world, len(bpy.data.worlds), len(bpy.data.lights), len(bpy.data.objects), bpy.context.scene.render.engine))
    run("delete_objects", names=[drum])
    # The studio paints under the label, on a layout of its own.
    from ui_aratasi import materials
    run("set_material", names=["Box"], color="#336699", roughness=0.5, metallic=0.0)
    check("its own colour is known under a label", abs(materials.base_color_socket(box.active_material).default_value[2] - 0.319) < 0.01)
    run("weather", names=["Box"], kind="DUST")
    check("and under dust", abs(materials.base_color_socket(box.active_material).default_value[2] - 0.319) < 0.01)
    bpy.context.view_layer.objects.active = box
    bpy.ops.aratasi.paint_setup()
    bpy.ops.object.mode_set(mode='OBJECT')
    shader = next(n for n in box.active_material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    deepest = materials.own_socket(box.active_material, "Base Color", plain=False)
    check("painting by hand keeps dust and labels", shader.inputs["Base Color"].links[0].from_node.get("aratasi_layer") == "DUST" and deepest.links[0].from_node.type == 'TEX_IMAGE'
          and box.data.uv_layers.active.name == "UVMap" and len(labels.keep(box)) == 7, (box.data.uv_layers.active.name, len(labels.keep(box))))
    from ui_aratasi import stages
    check("and paints on a picture of its own", stages.paint_image(box) == deepest.links[0].from_node.image)
    run("set_material", names=["Fence"], preset="OAK")
    fence = bpy.data.objects["Fence"]
    check("a label is no picture to paint on", stages.paint_image(fence) is None)
    grain = materials.own_socket(fence.active_material, "Base Color", plain=False).links[0].from_socket
    bpy.context.view_layer.objects.active = fence
    bpy.ops.aratasi.paint_setup()
    bpy.ops.object.mode_set(mode='OBJECT')
    mix = materials.own_socket(fence.active_material, "Base Color", plain=False)
    check("the grain of wood stays under the paint", mix.is_linked and mix.links[0].from_socket == grain and stages.paint_image(fence) is not None and tuple(stages.paint_image(fence).generated_color) == (0, 0, 0, 0))
    # Words.
    image, ratio = labels.written("t", "AB", "#FFFFFF", "", 0)
    ink = np.empty(len(image.pixels), np.float32)
    image.pixels.foreach_get(ink)
    ink = ink.reshape(image.size[1], image.size[0], 4)[..., 3]
    halves = ink[:, :image.size[0] // 2], ink[:, image.size[0] // 2:]
    check("words are written in the right order", all(0.1 < half.mean() < 0.7 for half in halves) and abs(image.size[1] / image.size[0] - ratio) < 0.01
          and ink[:, :30].mean() < 0.5, [float(half.mean()) for half in halves])
    for arguments, word in (({"text": "x"}, "width"), ({"width": 0.1}, "either file"), ({"text": "x", "width": 0.1, "at": [0, 0, 9]}, "away from the surface"), ({"label": "none", "remove": True}, "no label")):
        text = run("add_label", name="Box", _fails=True, **arguments)
        check("a wrong call says why: {:s}".format(word), word in text, text)


def finished():
    """Finished pictures look like the material they were made of, also in another program."""
    from ui_aratasi import project
    from ui_aratasi.assistant import tools
    scene = fresh()
    folder = project_folder("game")
    obj = ell("Crate")
    run("set_material", names=["Crate"], color="#3366AA", roughness=0.4, metallic=0.0)
    run("weather", names=["Crate"], kind="WORN", amount=20)
    run("weather", names=["Crate"], kind="RUST", amount=30)
    run("add_label", name="Crate", text="No. 7", side="FRONT", width=0.5, color="#F0F0E0")
    before = {name: seen(obj, ("Principled BSDF", name, "input")) for name in ("Base Color", "Roughness", "Metallic")}
    old = obj.active_material
    check("files are only written with a yes", tools.needs_approval("bake_textures", False, {"names": ["Crate"], "save": True}) and not tools.needs_approval("bake_textures", False, {"names": ["Crate"]}))
    text = run("bake_textures", names=["Crate"], size=1024, save=True)
    for name in before:
        found = seen(obj, ("Principled BSDF", name, "input"))[2]
        off = np.abs(found[:, :3] - before[name][2][:, :3]).mean()
        check("the finished {:s} is the same".format(name.lower()), off < 0.02, float(off))
    check("there is one picture for each", all(word in text for word in ("color", "roughness", "metal", "relief", "1024")), text)
    files = sorted(e.name for e in project.everything() if e.kind == 'PICTURE')
    check("they are in the project's folder", files == ["Crate_color.png", "Crate_metal.png", "Crate_relief.png", "Crate_roughness.png"], files)
    check("the old material is kept", old.use_fake_user, old.name)
    check("games find their places first", obj.data.uv_layers[0].name == "Baked", [layer.name for layer in obj.data.uv_layers])
    run("bake_textures", names=["Crate"], size=256, save=True)
    check("files are never written over", len([e for e in project.everything() if e.kind == 'PICTURE']) == 8 and "Crate textures 2" in str([project.relative(e.path) for e in project.everything()]))
    path = os.path.join(folder, "crate.glb")
    bpy.ops.export_scene.gltf(filepath=path)
    names = set(bpy.data.objects.keys())
    bpy.ops.import_scene.gltf(filepath=path)
    came = next(o for o in bpy.data.objects if o.name not in names and o.type == 'MESH')
    shader = next(n for n in came.active_material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    check("a game file carries all of them", all(shader.inputs[name].is_linked for name in ("Base Color", "Roughness", "Metallic", "Normal")))
    # Fine detail on a simple shape.
    fresh()
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=160, y_subdivisions=160, size=1)
    fine = bpy.context.object
    fine.name = "Fine"
    for vertex in fine.data.vertices:
        vertex.co.z = 0.02 * math.sin(vertex.co.x * 25)
    run("set_material", names=["Fine"], color="#884422", roughness=0.7, metallic=0.0)
    thing("Simple", [(-.5, -.5, 0), (.5, -.5, 0), (.5, .5, 0), (-.5, .5, 0)], [(0, 1, 2, 3)])
    fine.hide_render = True
    run("bake_textures", names=["Simple"], detail_from=["Fine"], size=512)
    simple = bpy.data.objects["Simple"]
    node = next(n for n in simple.active_material.node_tree.nodes if n.type == 'NORMAL_MAP')
    places, _looks, slope = seen(simple, (node.name, "Color", "input"))
    slope = slope * 2 - 1
    wanted = -0.5 * np.cos(places[:, 0] * 25)
    wanted = wanted / np.sqrt(1 + wanted ** 2)
    inner = np.abs(places[:, :2]).max(axis=1) < 0.47
    # Which way is right on the picture depends on how it was laid flat.
    axis = slope[inner, int(slope[inner, 1].std() > slope[inner, 0].std())]
    fits = abs(np.corrcoef(axis, wanted[inner])[0, 1])
    check("a simple shape gets the relief of the fine one", fits > 0.98 and abs(np.abs(slope[inner, :2]).max() - np.abs(wanted).max()) < 0.03, fits)
    check("what was hidden is hidden again", fine.hide_render and fine.active_material.name.startswith("Colour"))
    cube("Far", 1, (9, 0, 0))
    check("things in different places are refused", "same place" in run("bake_textures", names=["Far"], detail_from=["Fine"], _fails=True))
    check("a thing without a material is refused", "no material" in run("bake_textures", names=["Far"], _fails=True))
    # Glow and holes.
    lamp = cube("Lamp", 0.3, (0, 3, 0))
    run("set_material", names=["Lamp"], color="#FFAA33", glow=5)
    run("bake_textures", names=["Lamp"], size=256)
    shader = next(n for n in lamp.active_material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    check("a glow stays as strong", shader.inputs["Emission Color"].is_linked and abs(shader.inputs["Emission Strength"].default_value - 5) < 0.1, shader.inputs["Emission Strength"].default_value)
    check("the renderer is as it was", scene.render.engine != 'CYCLES' or scene.cycles.samples > 48, scene.render.engine)


def people():
    """On a person that moves, and on plants, houses and copies."""
    fresh()
    run("add_person", kind="MAN", name="Tom", height=1.8, location=[0, 0, 0])
    text = run("weather", names=["Tom"], kind="DIRT", amount=20)
    check("a person can get dirty", "dirt on" in text, text)
    run("furnish", kind="TABLE", name="Table", location=[3, 0, 0])
    table = [o.name for o in bpy.context.scene.objects if o.name.startswith("Table")]
    text = run("weather", names=table[:1], kind="DUST")
    check("furniture gets dusty", "dust on" in text and "sides that look up" in text, text)
    bpy.ops.curve.primitive_bezier_circle_add(location=(6, 0, 0))
    bpy.context.object.name = "Ring"
    check("a curve is refused with a way out", "object.convert" in run("weather", names=["Ring"], kind="RUST", _fails=True))


for part in (ago, turned, in_a_full_scene, together, pictures, stickers, finished, people):
    if part.__name__ in os.environ.get("PARTS", part.__name__).split():
        common.section(part)
common.finish()
