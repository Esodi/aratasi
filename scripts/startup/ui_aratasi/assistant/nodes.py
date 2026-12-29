# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Build and adjust the node trees of materials, the world and geometry nodes."""

import bpy

from . import commands
from .base import ToolError, find, one_line

# A script node runs code, and a file output node writes files when rendering.
_REFUSED = ("Script", "OutputFile")


# These read a file from the computer, whose text or shape then is in the scene for the model to see.
_READS = "GeometryNodeImport"


def _has_reader(tree, seen=()):
    return tree is not None and tree.name not in seen and any(
        node.bl_idname.startswith(_READS) or _has_reader(getattr(node, "node_tree", None), (*seen, tree.name))
        for node in tree.nodes)


def reads_files(args):
    """Whether this edit could make the scene read a file: by a new node, or in a tree that has such a node."""
    for item in args.get("add") or ():
        if str(item.get("type", "")).startswith(_READS):
            return True
        group = (item.get("settings") or {}).get("node_tree")
        if isinstance(group, str) and _has_reader(bpy.data.node_groups.get(group)):
            return True
    for item in args.get("set") or ():
        group = (item.get("settings") or {}).get("node_tree")
        if isinstance(group, str) and _has_reader(bpy.data.node_groups.get(group)):
            return True
    if args.get("target") != 'GEOMETRY':
        return False
    obj = bpy.context.scene.objects.get(args.get("name", ""))
    return obj is not None and any(m.type == 'NODES' and _has_reader(m.node_group) for m in obj.modifiers)


def _tree(target, name):
    if target == 'WORLD':
        world = bpy.context.scene.world
        if world is None:
            world = bpy.context.scene.world = bpy.data.worlds.new("World")
        if world.node_tree is None:
            world.use_nodes = True
        return world.node_tree, "the world"
    if target == 'COMPOSITOR':
        scene = bpy.context.scene
        tree = scene.compositing_node_group
        if tree is None:
            tree = scene.compositing_node_group = bpy.data.node_groups.new("Picture effects", 'CompositorNodeTree')
            tree.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
            taken, out = tree.nodes.new('CompositorNodeRLayers'), tree.nodes.new('NodeGroupOutput')
            taken.name = taken.label = "Taken"
            out.name = out.label = "Picture"
            taken.location, out.location = (-400, 0), (400, 0)
            tree.links.new(taken.outputs[0], out.inputs[0])
        return tree, "the effects on the picture"
    if not name:
        raise ToolError("give the name of the material, or of the object for geometry nodes")
    if target == 'MATERIAL':
        material = bpy.data.materials.get(name)
        if material is None:
            material = bpy.data.materials.new(name)
        if material.node_tree is None:
            material.use_nodes = True
        return material.node_tree, "material " + material.name
    obj = find(name)
    modifier = next((m for m in obj.modifiers if m.type == 'NODES' and m.node_group is not None), None)
    if modifier is None:
        tree = bpy.data.node_groups.new(obj.name + " nodes", 'GeometryNodeTree')
        tree.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
        tree.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
        entry = tree.nodes.new('NodeGroupInput')
        exit_node = tree.nodes.new('NodeGroupOutput')
        entry.location, exit_node.location = (-300, 0), (300, 0)
        tree.links.new(entry.outputs[0], exit_node.inputs[0])
        modifier = obj.modifiers.new("Geometry Nodes", 'NODES')
        if modifier is None:
            raise ToolError("{:s} cannot take geometry nodes".format(obj.name))
        modifier.node_group = tree
    return modifier.node_group, "geometry nodes of " + obj.name


def _socket(sockets, name, node):
    found = sockets.get(name) or next((s for s in sockets if s.identifier == name), None)
    if found is None:
        raise ToolError("{:s} has no socket {!r}; it has: {:s}".format(
            node.name, name, ", ".join(s.name for s in sockets if s.enabled)))
    return found


def _node(tree, name):
    node = tree.nodes.get(name)
    if node is None:
        raise ToolError("there is no node {!r}; there are: {:s}".format(name, ", ".join(n.name for n in tree.nodes)))
    return node


def _apply(node, inputs, settings):
    for key, value in (settings or {}).items():
        prop = node.bl_rna.properties.get(key)
        if prop is None or key in {"script", "filepath", "base_path", "directory"}:
            raise ToolError("{:s} has no setting {!r}".format(node.name, key))
        if prop.type == 'POINTER':
            collection = {"Image": "images", "NodeTree": "node_groups", "Object": "objects"}.get(
                prop.fixed_type.identifier)
            target = getattr(bpy.data, collection).get(value) if collection else None
            if target is None:
                raise ToolError("there is nothing called {!r} for {:s}".format(value, key))
            setattr(node, key, target)
        else:
            setattr(node, key, commands.convert(prop, value, key))
    for key, value in (inputs or {}).items():
        socket = _socket(node.inputs, key, node)
        prop = socket.bl_rna.properties.get("default_value")
        if prop is None:
            raise ToolError("{:s} of {:s} takes a link, not a value".format(key, node.name))
        if prop.type == 'POINTER':
            raise ToolError("{:s} takes a link, not a value".format(key))
        socket.default_value = commands.convert(prop, value, key)


def _value(socket):
    value = getattr(socket, "default_value", None)
    if value is None:
        return ""
    if isinstance(value, float):
        return "={:g}".format(round(value, 6))
    if isinstance(value, (bool, int, str)):
        return "={!r}".format(value)
    try:
        return "=[{:s}]".format(", ".join("{:g}".format(round(v, 5)) for v in value))
    except TypeError:
        return "={:s}".format(getattr(value, "name", ""))


def listing(tree):
    lines = []
    for node in tree.nodes:
        inputs = []
        for socket in node.inputs:
            if not socket.enabled or socket.hide_value and not socket.is_linked:
                continue
            if socket.is_linked:
                link = socket.links[0]
                inputs.append("{:s}<-{:s}.{:s}".format(socket.name, link.from_node.name, link.from_socket.name))
            else:
                inputs.append(socket.name + _value(socket))
        outputs = ", ".join(s.name for s in node.outputs if s.enabled)
        lines.append("{:s} [{:s}] inputs: {:s}; outputs: {:s}".format(
            node.name, node.bl_idname, "; ".join(inputs[:40]) or "none", outputs or "none"))
    return "\n".join(lines)


def _shown(name, tree):
    """The plain working view has a colour of its own, which is to be the one that was just given to the surface."""
    material = bpy.data.materials.get(name)
    shader = next((node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED'), None)
    if material is None or shader is None or shader.inputs["Base Color"].is_linked:
        return
    color = tuple(shader.inputs["Base Color"].default_value)[:3]
    if max(abs(a - b) for a, b in zip(color, material.diffuse_color)) > 1e-4:
        material.diffuse_color = (*color, material.diffuse_color[3])


def edit_nodes(args):
    tree, label = _tree(args["target"], args.get("name", ""))
    added = args.get("add", ())
    for item in added:
        kind = item["type"]
        if any(word in kind for word in _REFUSED):
            raise ToolError("that kind of node runs code or writes files, which the assistant does not add")
        cls = getattr(bpy.types, kind, None)
        if cls is None or not issubclass(cls, bpy.types.Node):
            raise ToolError("there is no node type {!r}; names are like ShaderNodeTexNoise".format(kind))
    for index, item in enumerate(added):
        try:
            node = tree.nodes.new(item["type"])
        except RuntimeError as ex:
            raise ToolError("{:s} cannot go in {:s}: {!s}".format(item["type"], label, ex)) from None
        if item.get("name"):
            node.name = node.label = item["name"]
        node.location = item.get("location") or (-300 * (1 + index % 3), -250 * (index // 3))
        _apply(node, item.get("inputs"), item.get("settings"))
    for item in args.get("set", ()):
        _apply(_node(tree, item["node"]), item.get("inputs"), item.get("settings"))
    for item in args.get("link", ()):
        source, target = _node(tree, item["from_node"]), _node(tree, item["to_node"])
        link = tree.links.new(
            _socket(source.outputs, item["from_output"], source), _socket(target.inputs, item["to_input"], target))
        if not link.is_valid:
            tree.links.remove(link)
            raise ToolError("{:s} cannot feed {:s}".format(item["from_output"], item["to_input"]))
    for name in args.get("remove", ()):
        tree.nodes.remove(_node(tree, name))
    if args["target"] == 'MATERIAL':
        _shown(args["name"], tree)
    text = "{:s} now has:\n{:s}".format(label, listing(tree))
    return text if len(text) <= 7000 else text[:7000] + "\n..."


def describe(args):
    parts = [word for word, key in (("adding", "add"), ("setting", "set"), ("linking", "link"), ("removing", "remove"))
             if args.get(key)]
    return "Editing nodes of {:s}{:s}".format(
        one_line(args.get("name", "")) or "the world", " ({:s})".format(", ".join(parts)) if parts else "")
