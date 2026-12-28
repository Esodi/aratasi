# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Nodes written like sums, so that a material or a shape made of thirty of them can still be read."""

import bpy


class Weave:
    def __init__(self, tree):
        self.tree = tree

    def node(self, kind, inputs=(), **settings):
        """A node. ``inputs`` are pairs of a name or number and a value, or an output to be joined to it."""
        made = self.tree.nodes.new(kind)
        for key, value in settings.items():
            setattr(made, key, value)
        for key, value in inputs:
            socket = made.inputs[key] if isinstance(key, int) else next(s for s in made.inputs if s.enabled and s.name == key)
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, socket)
            else:
                socket.default_value = value
        return made

    def out(self, kind, inputs=(), **settings):
        """The first output of a node that is in use."""
        return next(s for s in self.node(kind, inputs, **settings).outputs if s.enabled)

    def math(self, operation, one, other=0.0, third=None):
        pairs = [(0, one), (1, other)] + ([(2, third)] if third is not None else [])
        return self.out('ShaderNodeMath', pairs, operation=operation)

    def vector(self, operation, one, other=(0, 0, 0)):
        return self.out('ShaderNodeVectorMath', ((0, one), (1, other)), operation=operation)

    def scaled(self, vector, factor):
        return self.out('ShaderNodeVectorMath', ((0, vector), ("Scale", factor)), operation='SCALE')

    def ramp(self, value, low, high):
        """0 below ``low``, 1 above ``high``, smooth between. ``low`` may be the larger one."""
        flip = low > high
        found = self.node('ShaderNodeMapRange', ((0, value), (1, min(low, high)), (2, max(low, high)), (3, 0.0), (4, 1.0)), interpolation_type='SMOOTHSTEP').outputs[0]
        return self.math('SUBTRACT', 1.0, found) if flip else found

    def mix(self, factor, one, other):
        """Between two colours."""
        made = self.node('ShaderNodeMix', data_type='RGBA')
        for key, value in (("Factor", factor), ("A", one), ("B", other)):
            socket = next(s for s in made.inputs if s.enabled and s.name == key)
            if isinstance(value, bpy.types.NodeSocket):
                self.tree.links.new(value, socket)
            else:
                socket.default_value = (*value, 1.0) if key != "Factor" and len(value) == 3 else value
        return next(s for s in made.outputs if s.enabled)

    def noise(self, place, scale, detail=4.0, rough=0.5):
        return self.node('ShaderNodeTexNoise', (("Vector", place), ("Scale", scale), ("Detail", detail), ("Roughness", rough))).outputs[0]


def material(name, color=(0.5, 0.5, 0.5)):
    """A new material, its weave and its shader. ``color`` is what it looks like where materials are not worked out."""
    made = bpy.data.materials.new(name)
    made.diffuse_color = (*color[:3], 1.0)
    made.use_nodes = True
    shader = next(n for n in made.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
    return made, Weave(made.node_tree), shader
