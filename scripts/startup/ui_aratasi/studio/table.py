# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The table: a round turntable with marks that tell its size, instead of a grid without end.
Things stand on it with a soft shadow. Lamps and cameras are drawn in the 2D layer, see handles.
"""

import math

import gpu
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

from .. import lighting
from . import look, shell, work

_shaders = {}
_bounds = {"radius": 1.0}


def nice(value):
    """The next one, two or five of something."""
    power = 10 ** math.floor(math.log10(max(value, 1e-6)))
    return next(step * power for step in (1, 2, 5, 10) if step * power >= value * 0.999)


def start_over():
    """Let the table find its size anew, for a new project."""
    _bounds["radius"] = 0.0


def radius():
    return _bounds["radius"]


def _plane_shader():
    found = _shaders.get("plane")
    if found is not None:
        return found
    passed = gpu.types.GPUStageInterfaceInfo("aratasi_table")
    passed.smooth('VEC2', "at")
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', "ModelViewProjectionMatrix")
    info.push_constant('VEC4', "top")
    info.push_constant('VEC4', "mark")
    info.push_constant('VEC4', "form")  # Radius, step between marks, opacity, pixels per unit.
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
float ring(float d, float radius, float width, float soft)
{
  return 1.0 - smoothstep(width, width + soft, abs(d - radius));
}

void main()
{
  float d = length(at);
  float soft = max(fwidth(d), 1e-6) * 1.2;
  float edge = form.x;
  float body = 1.0 - smoothstep(edge - soft, edge + soft, d);
  float glow = (1.0 - smoothstep(edge, edge * 1.22, d)) * 0.16;

  /* A quiet circle at each step, and ticks along the rim. */
  float line = 0.0;
  float nearest = floor(d / form.y + 0.5) * form.y;
  if (nearest > 0.0 && nearest < edge * 0.995) {
    line = ring(d, nearest, soft * 0.3, soft) * 0.22;
  }
  float turn = atan(at.y, at.x) / 6.28318530718 * 72.0;
  float off = abs(fract(turn + 0.5) - 0.5) / 72.0 * 6.28318530718 * d;
  float index = floor(turn + 0.5);
  float longer = mod(index, 6.0) == 0.0 ? 0.93 : 0.965;
  float tick = (1.0 - smoothstep(soft * 0.4, soft * 1.4, off)) * step(edge * longer, d) * step(d, edge * 0.99);
  line = max(line, tick * 0.5);
  line = max(line, ring(d, edge * 0.992, soft * 0.5, soft) * 0.35);

  vec4 surface = mix(top, vec4(mark.rgb, 1.0), line * mark.a);
  float alpha = max(body * top.a, 0.0);
  vec3 shade = vec3(0.0);
  /* Outside the rim only the soft shadow of the table itself. */
  fragColor = vec4(mix(shade, surface.rgb, body), max(alpha, glow * (1.0 - body)) * form.z);
}
""")
    _shaders["plane"] = found = gpu.shader.create_from_info(info)
    return found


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
    """Where an object stands: its box on the table, turned with it, and how high above it floats."""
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


def draw(context):
    """The table and the shadows on it."""
    stage = shell.stage(context)
    shading = context.space_data.shading.type
    region_3d = context.region_data
    if stage == 'RENDER' or shading == 'RENDERED':
        return
    center, content = lighting.scene_bounds(context.scene, context.view_layer)
    reach = max(math.hypot(center.x, center.y) + content, 0.02)
    # The size changes in steps, and only grows shy of the edge, so it does not breathe while working.
    wanted = nice(reach * 1.18)
    current = _bounds["radius"]
    if not current or wanted > current or wanted < current * 0.39:
        _bounds["radius"] = current = wanted

    eye = region_3d.view_matrix.inverted()
    looking = (eye.to_quaternion() @ Vector((0.0, 0.0, 1.0))).z
    if region_3d.view_perspective != 'ORTHO':
        looking = eye.translation.z / max(eye.translation.length, 1e-6)
    visible = min(max(looking * 12.0 + 0.4, 0.0), 1.0)  # From below, the table is not in the way.
    if visible <= 0.0:
        return

    gpu.state.blend_set('ALPHA')
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.depth_mask_set(False)
    try:
        lift = -current * 0.0012
        shader = _plane_shader()
        with gpu.matrix.push_pop():
            gpu.matrix.translate((0.0, 0.0, lift))
            shader.uniform_float("top", look.linear("table", 0.94))
            shader.uniform_float("mark", look.linear("table_mark", 1.0))
            step = current / 5 if round(current / 10 ** math.floor(math.log10(current) + 1e-9)) != 2 else current / 4
            shader.uniform_float("form", (current, step, visible, 0.0))
            _quad(shader, current * 1.25, current * 1.25).draw(shader)

        shader = _shadow_shader()
        for obj in context.view_layer.objects:
            if not work.is_thing(obj) or not obj.visible_get():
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
                    Matrix.Translation((middle.x + size * 0.03, middle.y - size * 0.03, lift * 0.5)) @
                    Matrix.Rotation(turn, 4, 'Z'))
                round_by = min(half.x, half.y) if _is_round(obj) else min(half.x, half.y) * 0.12
                shader.uniform_float("form", (half.x, half.y, round_by, blur))
                shader.uniform_float("strength", strength)
                _quad(shader, half.x + blur * 1.1, half.y + blur * 1.1).draw(shader)
    finally:
        gpu.state.depth_mask_set(True)
        gpu.state.depth_test_set('NONE')
        gpu.state.blend_set('NONE')


def label(ui):
    """How big the table is, written at its edge."""
    context = ui.context
    from . import home
    if home.shown() or shell.stage(context) in {'RENDER'} or context.space_data.shading.type == 'RENDERED':
        return
    from bpy_extras import view3d_utils
    region, region_3d = context.region, context.region_data
    eye = region_3d.view_matrix.inverted()
    forward = eye.to_quaternion() @ Vector((0.0, 0.0, 1.0))
    if forward.z < 0.12:
        return
    toward = Vector((forward.x, forward.y, 0.0))
    if toward.length < 1e-3:
        toward = eye.to_quaternion() @ Vector((0.0, -1.0, 0.0))
    toward = Matrix.Rotation(-0.5, 3, 'Z') @ toward.normalized()
    at = view3d_utils.location_3d_to_region_2d(region, region_3d, toward * radius() * 1.05)
    if at is not None:
        ui.p.text(at.x, at.y - 8 * ui.s, work.show_length(radius() * 2) + " across", 11.5, "quiet", align='CENTER',
                  alpha=0.75)


def forget():
    _shaders.clear()
    _round_cache.clear()
