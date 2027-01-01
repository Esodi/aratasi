# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Pictures of what a surface looks like: worked out by the renderer, for other tools, and as finished textures for games and other programs."""

import contextlib
import math
import os
import re

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from .. import materials, project, stages, weave
from .base import ToolError, find_mesh, one_line

MAPS = ('COLOR', 'ROUGHNESS', 'METAL', 'RELIEF', 'GLOW', 'SHADE')
_PLACES = "Baked"  # The UV map of finished pictures.


@contextlib.contextmanager
def ready(obj, samples, sources=(), reach=0.0, alone=False):
    """
    Everything as it has to be to bake one object, and as it was afterwards. Gives a function: a material that shines what is to be kept,
    a picture and a margin go in, and the picture is filled. With ``sources``, what is seen on those things is caught by ``obj``, from
    as far as ``reach``. ``alone`` leaves all other things out, which is quicker by far in a full scene.
    """
    if not hasattr(bpy.types.Scene, "cycles"):
        raise ToolError("this needs the Cycles renderer, which is switched off in the preferences, under add-ons")
    scene, view = bpy.context.scene, bpy.context.view_layer
    if obj.name not in view.objects:
        raise ToolError("{:s} is in a collection that is switched off".format(one_line(obj.name)))
    bake, cycles = scene.render.bake, scene.cycles
    kept = [(scene.render, "engine"), (cycles, "samples"), (cycles, "use_denoising"), (cycles, "use_adaptive_sampling"), (cycles, "device"), (bake, "margin"), (bake, "margin_type"),
            (bake, "use_clear"), (bake, "target"), (bake, "use_selected_to_active"), (bake, "use_pass_direct"), (bake, "use_pass_indirect"), (bake, "use_pass_color"),
            (bake, "normal_space"), (bake, "cage_extrusion"), (bake, "max_ray_distance"), (bake, "use_cage"), (obj, "hide_render"), (obj, "hide_select")]
    kept += [(source, "hide_render") for source in sources]
    aside = [other for other in scene.objects if other != obj and other not in sources and not other.hide_render] if alone else []
    kept += [(other, "hide_render") for other in aside] + [(scene, "world")] * alone
    kept = [(owner, name, getattr(owner, name)) for owner, name in kept]
    active, chosen = view.objects.active, [o for o in view.objects if o.select_get()]
    hidden, places = obj.hide_get(), obj.data.uv_layers.active_index
    slots = [(slot.link, slot.material) for slot in obj.material_slots]
    others = [(source, source.hide_get(), [(slot.link, slot.material) for slot in source.material_slots]) for source in sources]
    try:
        scene.render.engine, cycles.samples, cycles.device = 'CYCLES', samples, 'CPU'
        cycles.use_denoising = cycles.use_adaptive_sampling = False
        bake.use_clear, bake.target, bake.use_selected_to_active, bake.margin_type = True, 'IMAGE_TEXTURES', bool(sources), 'EXTEND'
        bake.cage_extrusion, bake.max_ray_distance, bake.use_cage, bake.normal_space = reach, reach * 2.2, False, 'TANGENT'
        for other in aside:
            other.hide_render = True
        if alone:
            scene.world = None
        obj.hide_render = obj.hide_select = False
        obj.hide_set(False)
        for other in chosen:
            other.select_set(False)
        for source in sources:
            source.hide_render = False
            source.hide_set(False)
            source.select_set(True)
        obj.select_set(True)
        view.objects.active = obj
        chosen_now = [*sources, obj]

        def shine(material, image, margin, kind='EMIT'):
            """``material`` for all of the thing, or None for the ones it has."""
            if material is not None:
                if not obj.material_slots:
                    obj.data.materials.append(material)
                for slot in obj.material_slots:
                    slot.material = material
            for found in {slot.material for slot in obj.material_slots if slot.material is not None}:
                target = found.node_tree.nodes.new('ShaderNodeTexImage')
                target.image, target.name = image, "Bake here"
                found.node_tree.nodes.active = target
            bake.margin = margin
            try:
                with bpy.context.temp_override(active_object=obj, object=obj, selected_objects=chosen_now, selected_editable_objects=chosen_now):
                    bpy.ops.object.bake(type=kind)
            except RuntimeError as ex:
                raise ToolError("{:s} could not be worked out: {:s}".format(one_line(obj.name), one_line(ex)[:200])) from None
            finally:
                for found in {slot.material for slot in obj.material_slots if slot.material is not None}:
                    for node in [n for n in found.node_tree.nodes if n.name.startswith("Bake here")]:
                        found.node_tree.nodes.remove(node)
        yield shine
    finally:
        if not slots:
            obj.data.materials.clear()
        for slot, (link, material) in zip(obj.material_slots, slots):
            slot.link, slot.material = link, material
        obj.data.uv_layers.active_index = min(places, max(len(obj.data.uv_layers) - 1, 0))
        for source, was_hidden, theirs in others:
            for slot, (link, material) in zip(source.material_slots, theirs):
                slot.link, slot.material = link, material
            source.select_set(False)
            source.hide_set(was_hidden)
        obj.select_set(False)
        obj.hide_set(hidden)
        for owner, name, value in kept:
            setattr(owner, name, value)
        for other in chosen:
            other.select_set(True)
        view.objects.active = active


def pixels_of(image):
    found = np.empty(image.size[0] * image.size[1] * 4, np.float32)
    image.pixels.foreach_get(found)
    return found.reshape(-1, 4)


def shining(name):
    """A material that only shines, to bake a number: its weave, and what to call with the colour to shine."""
    made = bpy.data.materials.new(name)
    made.use_nodes = True
    made.node_tree.nodes.clear()
    w = weave.Weave(made.node_tree)
    lamp, end = w.node('ShaderNodeEmission'), w.node('ShaderNodeOutputMaterial')
    made.node_tree.links.new(lamp.outputs[0], end.inputs[0])
    return made, w, lamp.inputs[0]


# -----------------------------------------------------------------------------
# Finished textures

def _picture(name, side, colored, exact=False):
    image = bpy.data.images.new(name, side, side, alpha=True, float_buffer=exact)
    image.colorspace_settings.name = 'sRGB' if colored and not exact else 'Linear Rec.709' if colored else 'Non-Color'
    image.alpha_mode = 'CHANNEL_PACKED'
    return image


def _showing(material, name):
    """A copy of a material that shines one of its own inputs, unlit. The strength of a glow goes into it."""
    from . import painting
    made = material.copy()
    tree, shader = made.node_tree, painting.surface_of(made)
    lamp = tree.nodes.new('ShaderNodeEmission')
    source = shader.inputs[name]
    if source.is_linked:
        tree.links.new(source.links[0].from_socket, lamp.inputs[0])
    else:
        value = source.default_value
        lamp.inputs[0].default_value = value[:] if hasattr(value, "__len__") else (value, value, value, 1.0)
    if name == "Emission Color":
        strength = shader.inputs["Emission Strength"]
        if strength.is_linked:
            tree.links.new(strength.links[0].from_socket, lamp.inputs[1])
        else:
            lamp.inputs[1].default_value = strength.default_value
    for end in [n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL']:
        tree.links.new(lamp.outputs[0], end.inputs["Surface"])
    return made


def _has(found, name, least=0.0):
    """Whether any of these materials uses this input."""
    from . import painting
    return any(socket.is_linked or not hasattr(socket.default_value, "__len__") and socket.default_value > least for socket in (painting.surface_of(m).inputs[name] for m in found))


def _apart(obj, sources):
    """How far the fine thing is from the simple one, at most: ``(largest distance, share of the simple one that is near it)``."""
    def shape(one):
        seen = one.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = seen.to_mesh()
        mesh.calc_loop_triangles()
        points, corners = np.empty(len(mesh.vertices) * 3, np.float32), np.empty(len(mesh.loop_triangles) * 3, np.int32)
        mesh.vertices.foreach_get("co", points)
        mesh.loop_triangles.foreach_get("vertices", corners)
        seen.to_mesh_clear()
        matrix = np.array(one.matrix_world)
        return points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3], corners.reshape(-1, 3)
    trees = [BVHTree.FromPolygons(p.tolist(), c.tolist()) for p, c in map(shape, sources)]
    points, corners = shape(obj)
    middles = np.concatenate([points, points[corners].mean(axis=1)])
    middles = middles[np.linspace(0, len(middles) - 1, min(len(middles), 3000)).astype(int)]
    away = np.array([min((tree.find_nearest(p)[3] or 0.0) for tree in trees) for p in middles.tolist()])
    return float(away.max()), float((away < 0.1 * max(obj.dimensions)).mean())


def _first(mesh, name):
    """Make a UV map the first one, because games look at that one."""
    kept = []
    for layer in mesh.uv_layers:
        table = np.empty(len(mesh.loops) * 2, np.float32)
        layer.uv.foreach_get("vector", table)
        kept.append((layer.name, table))
    if kept[0][0] == name:
        return
    for word, _table in kept:
        mesh.uv_layers.remove(mesh.uv_layers[word])
    for word, table in sorted(kept, key=lambda pair: pair[0] != name):
        mesh.uv_layers.new(name=word, do_init=False).uv.foreach_set("vector", table)


def _finished(obj, pictures, strength):
    """A material that shows nothing but the pictures."""
    material, w, shader = weave.material(obj.name + " finished")
    tree = w.tree
    where = w.node('ShaderNodeUVMap', uv_map=_PLACES).outputs[0]
    nodes = {}
    for i, (kind, image) in enumerate(pictures.items()):
        nodes[kind] = node = w.node('ShaderNodeTexImage', (("Vector", where),))
        node.image, node.label, node.location = image, kind.capitalize(), (-700, 400 - 290 * i)
    for kind, name in (('COLOR', "Base Color"), ('ROUGHNESS', "Roughness"), ('METAL', "Metallic"), ('GLOW', "Emission Color")):
        if kind in nodes:
            tree.links.new(nodes[kind].outputs["Color"], shader.inputs[name])
    if 'COLOR' in nodes:
        pixels = pixels_of(pictures['COLOR'])
        if pixels[:, 3].min() < 0.99:
            tree.links.new(nodes['COLOR'].outputs["Alpha"], shader.inputs["Alpha"])
        material.diffuse_color = (*(float(v) ** 2.2 for v in pixels[pixels[:, :3].max(axis=1) > 0][:, :3].mean(axis=0)), 1.0) if (pixels[:, :3] > 0).any() else (0, 0, 0, 1)
    if 'GLOW' in nodes:
        shader.inputs["Emission Strength"].default_value = strength
    if 'RELIEF' in nodes:
        relief = w.node('ShaderNodeNormalMap', (("Color", nodes['RELIEF'].outputs["Color"]),), uv_map=_PLACES)
        relief.location = -330, -300
        tree.links.new(relief.outputs[0], shader.inputs["Normal"])
    return material


def _saved(obj, pictures):
    """Write the pictures into the project's folder, beside what is there and never over it. Returns the folder's name."""
    root = project.root()
    if not root:
        raise ToolError("no project folder is open, so there is no place for the files; the person can open one in the Project list. Without save, the pictures stay in the scene")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", obj.name).strip(" .") or "Thing"
    folder = os.path.join(root, "Pictures", name + " textures")
    number = 1
    while os.path.exists(folder):
        number += 1
        folder = os.path.join(root, "Pictures", "{:s} textures {:d}".format(name, number))
    os.makedirs(folder)
    for kind, image in pictures.items():
        image.filepath_raw, image.file_format = os.path.join(folder, "{:s}_{:s}.png".format(name, kind.lower())), 'PNG'
        image.save()
    project.forget()
    return project.relative(folder)


def asks(args):
    """Files are only written with a yes."""
    return bool(args.get("save"))


def _bake_one(obj, args, sources):
    from . import painting
    found = []
    for one in sources or [obj]:
        for slot in one.material_slots:
            if slot.material is not None and slot.material not in found:
                found.append(slot.material)
    if not found:
        raise ToolError("{:s} has no material yet, so there is nothing to make pictures of".format(one_line((sources or [obj])[0].name)))
    strange = [one_line(m.name) for m in found if painting.surface_of(m) is None]
    if strange:
        raise ToolError("{:s} is no ordinary surface but built of nodes of its own, and has no colour or roughness that a picture could hold".format(", ".join(strange)))
    maps = [kind for kind in MAPS if kind in args["maps"]] if args.get("maps") else [
        'COLOR', 'ROUGHNESS', *(['METAL'] if _has(found, "Metallic") else []), 'RELIEF', *(['GLOW'] if _has(found, "Emission Strength") and _has(found, "Emission Strength", 1e-6) else [])]
    if _PLACES in obj.data.uv_layers:
        obj.data.uv_layers.remove(obj.data.uv_layers[_PLACES])
    painting._flat(obj, _PLACES)
    corners, where = painting._triangles(obj, obj.data.uv_layers[_PLACES])
    area = float(np.linalg.norm(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1).sum() / 2)
    side = int(args.get("size") or 2048)
    side = min(max(2 ** round(math.log2(max(side, 1))), 128), 4096)
    pixel = math.sqrt(area / max(painting._flat_size(where).sum() / 2, 1e-9)) / side
    margin, reach = max(side // 128, 4), 0.0
    if sources:
        reach, near = _apart(obj, sources)
        if near < 0.5:
            raise ToolError("{:s} and {:s} do not lie in the same place: put the simple one exactly where the fine one is".format(one_line(obj.name), ", ".join(one_line(s.name) for s in sources)))
        reach = reach * 1.15 + 0.002 * max(obj.dimensions)
    pictures, temporary, strength = {}, [], 1.0
    name = one_line(obj.name)
    blank = bpy.data.materials.new("Blank")
    blank.use_nodes = True
    temporary.append(blank)

    def shown(kind, image, soft, samples):
        """Bake one input of all the materials."""
        copies = {m: _showing(m, kind) for m in found}
        temporary.extend(copies.values())
        with ready(obj, samples, sources, reach) as shine:
            obj.data.uv_layers.active = obj.data.uv_layers[_PLACES]
            for one in sources or [obj]:
                for slot in one.material_slots:
                    if slot.material is not None:
                        slot.material = copies[slot.material]
            shine(blank if sources else None, image, soft)
    try:
        for kind in maps:
            if kind in {'COLOR', 'ROUGHNESS', 'METAL'}:
                image = pictures[kind] = _picture("{:s} {:s}".format(name, kind.lower()), side, kind == 'COLOR')
                shown({'COLOR': "Base Color", 'ROUGHNESS': "Roughness", 'METAL': "Metallic"}[kind], image, margin, 8)
                if kind == 'COLOR' and any(painting.surface_of(m).inputs["Alpha"].is_linked or painting.surface_of(m).inputs["Alpha"].default_value < 1 for m in found):
                    clear = _picture("clear", side, False)
                    shown("Alpha", clear, margin, 8)
                    both = pixels_of(image)
                    both[:, 3] = pixels_of(clear)[:, 0]
                    bpy.data.images.remove(clear)
                    image.pixels.foreach_set(both.ravel())
            elif kind == 'GLOW':
                exact = _picture("glow", side, True, True)
                shown("Emission Color", exact, margin, 8)
                glow = pixels_of(exact)[:, :3]
                bpy.data.images.remove(exact)
                strength = max(float(glow.max()), 1e-6)
                image = pictures[kind] = _picture("{:s} glow".format(name), side, True)
                share = glow / strength
                image.pixels.foreach_set(np.concatenate([np.where(share <= 0.0031308, share * 12.92, 1.055 * np.maximum(share, 1e-9) ** (1 / 2.4) - 0.055), np.ones((len(share), 1), np.float32)], axis=1).ravel())
            else:
                image = pictures[kind] = _picture("{:s} {:s}".format(name, kind.lower()), side, False)
                with ready(obj, 8 if kind == 'RELIEF' else 48, sources, reach) as shine:
                    obj.data.uv_layers.active = obj.data.uv_layers[_PLACES]
                    shine(blank if sources else None, image, margin, 'NORMAL' if kind == 'RELIEF' else 'AO')
            image.update()
            image.pack()
        folder = _saved(obj, pictures) if args.get("save") else ""
    except Exception:
        for image in pictures.values():
            bpy.data.images.remove(image)
        raise
    finally:
        for material in temporary:
            bpy.data.materials.remove(material)
    text = "{:s}: {:s}, {:d} x {:d} pixels, one is {:.2g} mm on the surface".format(name, ", ".join(kind.lower() for kind in pictures), side, side, pixel * 1000)
    if folder:
        text += ", saved in {:s}".format(one_line(folder))
    if args.get("apply", True):
        _first(obj.data, _PLACES)
        obj.data.uv_layers.active = obj.data.uv_layers[_PLACES]
        obj.data.uv_layers[_PLACES].active_render = True
        old = [one_line(m.name) for m in {slot.material for slot in obj.material_slots} if m is not None]
        for slot in obj.material_slots:
            if slot.material is not None:
                slot.material.use_fake_user = True  # So that it can be put back and worked on.
        made = _finished(obj, pictures, strength)
        if obj.material_slots:
            for slot in obj.material_slots:
                slot.material = made
        else:
            materials.assign(obj, made)
        text += ". It wears them now, as {:s}{:s}".format(one_line(made.name), "; what it had is kept as {:s}".format(", ".join(old)) if old else "")
    return text


def bake_textures(args):
    """The tool ``bake_textures``."""
    stages.set_mode('OBJECT')
    bpy.context.view_layer.update()
    things = [find_mesh(name) for name in args["names"]]
    sources = [find_mesh(name) for name in args.get("detail_from") or ()]
    if sources and len(things) != 1:
        raise ToolError("detail_from is caught by one simple thing at a time")
    if any(source in things for source in sources):
        raise ToolError("a thing cannot take its detail from itself: names has the simple one, detail_from the fine one")
    if len(things) > 12:
        raise ToolError("at most 12 things at once")
    if args.get("save") and not project.root():
        _saved(things[0], {})  # Says why not, before all the work.
    shared, said = set(), []
    for obj in things:
        if obj.data in shared:
            continue
        shared.add(obj.data)
        said.append(_bake_one(obj, args, sources))
    return ". ".join(said)
