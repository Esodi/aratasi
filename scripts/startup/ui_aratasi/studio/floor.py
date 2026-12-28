# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The floor: the program's own endless grid with its red and green axes, and a soft shadow under
each thing, so it is seen to stand there. Lamps and cameras are drawn in the 2D layer, see handles.
"""

import bpy
import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

from .. import copies, lighting, seldom
from . import shell, work

_shaders = {}


def _outdoors(context):
    return bool(seldom.seldom("outdoors", lambda: lighting.far_off(context.scene)))


def show(overlay, stage):
    """
    The grid, in every stage but the last, where it would be in the way of the picture, and not where there is land to
    stand on. Fog is only seen where light is: elsewhere it would make everything grey.
    """
    context = bpy.context
    shown = stage != 'RENDER' and not lighting.far_off(context.scene)
    for obj in context.view_layer.objects:
        if obj.get(lighting.AROUND) == "FOG" and obj.hide_get() != (stage not in {'LIGHT', 'RENDER'}):
            obj.hide_set(stage not in {'LIGHT', 'RENDER'})
    overlay.show_floor = overlay.show_axis_x = overlay.show_axis_y = overlay.show_ortho_grid = shown
    overlay.show_axis_z = False


def _shadow_shader():
    found = _shaders.get("shadow")
    if found is not None:
        return found
    passed = gpu.types.GPUStageInterfaceInfo("aratasi_shadow")
    passed.smooth('VEC2', "at")
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', "ModelViewProjectionMatrix")
    info.push_constant('VEC4', "form")  # Half width, half depth, roundness, blur.
    info.push_constant('FLOAT', "strength")
    info.vertex_in(0, 'VEC2', "pos")
    info.vertex_out(passed)
    info.fragment_out(0, 'VEC4', "fragColor")
    info.vertex_source("""
void main()
{
  at = pos;
  gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
}
""")
    info.fragment_source("""
void main()
{
  vec2 q = abs(at) - form.xy + vec2(form.z);
  float d = length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - form.z;
  float t = clamp(0.5 - d / (2.0 * form.w), 0.0, 1.0);
  fragColor = vec4(0.02, 0.03, 0.03, strength * t * t * (3.0 - 2.0 * t));
}
""")
    _shaders["shadow"] = found = gpu.shader.create_from_info(info)
    return found


def _quad(shader, size_x, size_y):
    return batch_for_shader(shader, 'TRI_FAN', {
        "pos": ((-size_x, -size_y), (size_x, -size_y), (size_x, size_y), (-size_x, size_y))})


def _footprint(obj):
    """Where an object stands: its box on the floor, turned with it, and how high above it floats."""
    corners = [Vector(c) for c in obj.bound_box]
    matrix = obj.matrix_world
    up = matrix.to_quaternion() @ Vector((0.0, 0.0, 1.0))
    if abs(up.z) > 0.985:
        low = Vector([min(c[i] for c in corners) for i in range(3)])
        high = Vector([max(c[i] for c in corners) for i in range(3)])
        scale = matrix.to_scale()
        center = matrix @ ((low + high) / 2)
        half = Vector((abs((high.x - low.x) * scale.x) / 2, abs((high.y - low.y) * scale.y) / 2))
        turn = matrix.to_euler().z
    else:
        low, high = work.world_bounds(obj)
        center, half, turn = (low + high) / 2, Vector(((high.x - low.x) / 2, (high.y - low.y) / 2)), 0.0
    world_low, world_high = work.world_bounds(obj)
    return center, half, turn, world_low.z, world_high.z


_round_cache = {}


def _is_round(obj):
    """Whether the footprint is nearer an ellipse than a rectangle."""
    if obj.type != 'MESH':
        return False
    key = (obj.data.name, len(obj.data.vertices))
    found = _round_cache.get(key)
    if found is None:
        found = False
        count = len(obj.data.vertices)
        if count > 16:
            low = [min(c[i] for c in obj.bound_box) for i in range(2)]
            high = [max(c[i] for c in obj.bound_box) for i in range(2)]
            half = [max((h - l) / 2, 1e-9) for l, h in zip(low, high)]
            middle = [(h + l) / 2 for l, h in zip(low, high)]
            step = max(count // 400, 1)
            vertices = obj.data.vertices
            # Corners of the rectangle that no point comes near make it round.
            reach = max(abs((vertices[i].co.x - middle[0]) / half[0]) + abs((vertices[i].co.y - middle[1]) / half[1])
                        for i in range(0, count, step))
            found = reach < 1.55
        if len(_round_cache) > 500:
            _round_cache.clear()
        _round_cache[key] = found
    return found


_MOST = 150  # Shadows. Among thousands of things only the largest get one, or the view could not be turned any more.


def draw(context):
    """The shadows of things on the floor."""
    stage = shell.stage(context)
    outdoors = _outdoors(context)
    if context.space_data.overlay.show_floor != (stage != 'RENDER' and not outdoors):
        # Land was made, or taken away again by an undo.
        shell.later(lambda: show(shell.view_area(shell.studio_window()).spaces.active.overlay, shell.stage(bpy.context)))
    if stage == 'RENDER' or outdoors or context.space_data.shading.type == 'RENDERED':
        return
    region_3d = context.region_data
    eye = region_3d.view_matrix.inverted()
    looking = (eye.to_quaternion() @ Vector((0.0, 0.0, 1.0))).z
    if region_3d.view_perspective != 'ORTHO':
        looking = eye.translation.z / max(eye.translation.length, 1e-6)
    visible = min(max(looking * 12.0 + 0.4, 0.0), 1.0)  # From below there is nothing for them to fall on.
    if visible <= 0.0:
        return

    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.depth_mask_set(False)
    try:
        shader = _shadow_shader()
        for obj in work.largest(context, _MOST):
            if copies.TAG in obj:
                continue
            middle, half, turn, low, high = _footprint(obj)
            tall = max(high - low, 1e-6)
            size = max(half.x, half.y)
            if low < -tall * 0.5 or low > size * 4 or size <= 0:
                continue
            float_by = max(low, 0.0) / max(size, 1e-6)
            blur = size * (0.10 + 0.55 * min(float_by, 1.5)) + min(tall, size) * 0.10
            strength = 0.34 / (1.0 + float_by * 2.2) * visible
            if tall < size * 0.02:
                strength *= 0.4
            with gpu.matrix.push_pop():
                gpu.matrix.multiply_matrix(
                    Matrix.Translation((middle.x + size * 0.03, middle.y - size * 0.03, size * -0.001)) @
                    Matrix.Rotation(turn, 4, 'Z'))
                round_by = min(half.x, half.y) if _is_round(obj) else min(half.x, half.y) * 0.12
                shader.uniform_float("form", (half.x, half.y, round_by, blur))
                shader.uniform_float("strength", strength)
                _quad(shader, half.x + blur * 1.1, half.y + blur * 1.1).draw(shader)
    finally:
        gpu.state.depth_mask_set(True)
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')


def forget():
    _shaders.clear()
    _round_cache.clear()
