# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Small pictures: of an object, of what the view shows, and of a project file."""

import os
import time

import bpy
import gpu
import numpy as np
from bpy.app.handlers import persistent
from gpu_extras.batch import batch_for_shader
from mathutils import Matrix, Vector

from .. import materials
from . import glyphs

_MOST = 200_000  # Triangles. Larger things are drawn with every so many left out.
_LIMIT = 160  # Pictures kept.

_objects = {}  # (session id, size): texture or None
_asked = {}  # The same, with the name of the thing: what is to be made.
_stale = set()
_budget = {"left": 0}
_shader = {}
_previews = {"collection": None, "textures": {}}
busy = {"value": False}  # While the view itself is being drawn into a picture.


def _solid_shader():
    found = _shader.get("solid")
    if found is not None:
        return found
    passed = gpu.types.GPUStageInterfaceInfo("aratasi_thumb")
    passed.smooth('VEC3', "facing")
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', "camera")
    info.push_constant('VEC4', "color")
    info.vertex_in(0, 'VEC3', "pos")
    info.vertex_in(1, 'VEC3', "normal")
    info.vertex_out(passed)
    info.fragment_out(0, 'VEC4', "fragColor")
    info.vertex_source("""
void main()
{
  facing = normal;
  gl_Position = camera * vec4(pos, 1.0);
}
""")
    info.fragment_source("""
void main()
{
  vec3 n = normalize(facing);
  if (n.z < 0.0) {
    n = -n;
  }
  float key = max(dot(n, normalize(vec3(-0.45, 0.75, 0.6))), 0.0);
  float fill = max(dot(n, normalize(vec3(0.8, 0.1, 0.5))), 0.0);
  float light = 0.30 + 0.72 * key + 0.18 * fill;
  fragColor = vec4(color.rgb * light + vec3(0.03) * key, 1.0);
}
""")
    _shader["solid"] = found = gpu.shader.create_from_info(info)
    return found


def _color(obj):
    material = obj.active_material if hasattr(obj, "active_material") else None
    socket = materials.base_color_socket(material) if material is not None else None
    if socket is not None:
        return tuple(socket.default_value[:3])
    if material is not None:
        return tuple(material.diffuse_color[:3])
    return (0.62, 0.61, 0.58)


def _draw_object(obj, size):
    graph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(graph)
    try:
        mesh = evaluated.to_mesh()
    except RuntimeError:
        return None
    if mesh is None:
        return None
    try:
        mesh.calc_loop_triangles()
        count = len(mesh.loop_triangles)
        if not count:
            return None
        points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", points)
        points = points.reshape(-1, 3)
        corners = np.empty(count * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get("vertices", corners)
        corners = corners.reshape(-1, 3)
        if count > _MOST:
            corners = corners[::count // _MOST + 1]
        triangles = points[corners]
        normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        lengths = np.linalg.norm(normals, axis=1, keepdims=True)
        normals = np.repeat(normals / np.maximum(lengths, 1e-20), 3, axis=0).astype(np.float32)
        position = triangles.reshape(-1, 3)
    finally:
        evaluated.to_mesh_clear()

    matrix = obj.matrix_world.to_3x3().to_4x4()
    eye = Vector((0.62, -0.95, 0.6)).normalized()
    look = eye.to_track_quat('Z', 'Y').to_matrix().to_4x4().inverted() @ matrix
    transform = np.array(look, dtype=np.float32)
    seen = position @ transform[:3, :3].T
    turned = np.linalg.pinv(transform[:3, :3]).T
    normals = (normals @ turned.T).astype(np.float32)
    low, high = seen.min(axis=0), seen.max(axis=0)
    middle = (low + high) / 2
    reach = max(float((high - low)[:2].max()) / 2, 1e-9) * 1.06
    depth = max(float((high - low)[2]) / 2, 1e-9) * 1.1
    camera = Matrix.Diagonal((1 / reach, 1 / reach, -0.9 / depth, 1.0)) @ Matrix.Translation(
        (-float(middle[0]), -float(middle[1]), -float(middle[2]))) @ look

    shader = _solid_shader()
    large = size * 3
    offscreen = gpu.types.GPUOffScreen(large, large, format='RGBA16F')
    blend, depth_test, depth_mask = gpu.state.blend_get(), gpu.state.depth_test_get(), gpu.state.depth_mask_get()
    try:
        with offscreen.bind():
            frame = gpu.state.active_framebuffer_get()
            frame.clear(color=(0.0, 0.0, 0.0, 0.0), depth=1.0)
            gpu.state.blend_set('NONE')
            gpu.state.depth_test_set('LESS_EQUAL')
            gpu.state.depth_mask_set(True)
            shader.uniform_float("camera", camera)
            shader.uniform_float("color", (*_color(obj), 1.0))
            batch_for_shader(shader, 'TRIS', {"pos": position, "normal": normals}).draw(shader)
            pixels = np.array(frame.read_color(0, 0, large, large, 4, 0, 'FLOAT').to_list(), dtype=np.float32)
    finally:
        offscreen.free()
        gpu.state.blend_set(blend)
        gpu.state.depth_test_set(depth_test)
        gpu.state.depth_mask_set(depth_mask)
    pixels = pixels.reshape(size, 3, size, 3, 4).mean(axis=(1, 3))
    return glyphs.upload(pixels)


def new_frame():
    """Called once per redraw: only a few pictures of files are read in each, so the first look is not held up."""
    _budget["left"] = 2


def of(obj, size):
    """
    A picture of ``obj``, or ``None`` when there is none (yet). It is only asked for here and made after the screen is
    drawn: drawing into a picture in the middle of that would leave the window without everything the studio draws.
    """
    key = (obj.session_uid, size)
    if (key not in _objects or obj.session_uid in _stale) and obj.mode == 'OBJECT':
        _asked[key] = obj.name
        if not bpy.app.timers.is_registered(_make):
            bpy.app.timers.register(_make, first_interval=0.0)
    return _objects.get(key)


def _make():
    """Make a few of the pictures that were asked for."""
    from . import canvas
    if bpy.context.window is None and not bpy.context.window_manager.windows:
        return None
    began = time.monotonic()
    while _asked and time.monotonic() - began < 0.03:
        key, name = next(iter(_asked.items()))
        del _asked[key]
        obj = bpy.data.objects.get(name)
        if obj is None or obj.session_uid != key[0] or obj.mode != 'OBJECT':
            continue
        if len(_objects) > _LIMIT:
            _objects.clear()
        try:
            _objects[key] = _draw_object(obj, key[1])
        except Exception:
            from .. import hooks
            hooks.record_error("studio thumbnail")
            _objects[key] = None
        _stale.discard(obj.session_uid)
    canvas.redraw()
    return 0.02 if _asked else None


@persistent
def _changed(_scene, graph):
    for update in graph.updates:
        if isinstance(update.id, bpy.types.Object):
            if update.is_updated_geometry or update.is_updated_shading:
                _stale.add(update.id.original.session_uid)
        elif isinstance(update.id, bpy.types.Material):
            _stale.update(key[0] for key in _objects)
            from . import work
            work.surfaces_changed()


@persistent
def _new_file(*_args):
    _asked.clear()
    _objects.clear()
    _stale.clear()


def view(context, width, height, *, camera=False):
    """What the view, or the camera, shows right now, as an array of ``height, width, 4`` floats."""
    from . import shell
    area = shell.view_area(shell.studio_window())
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    region_3d = space.region_3d
    scene = context.scene
    if camera and scene.camera is not None:
        looking = scene.camera.matrix_world.normalized().inverted()
        projection = scene.camera.calc_matrix_camera(context.evaluated_depsgraph_get(), x=width, y=height)
    else:
        looking = region_3d.view_matrix.copy()
        projection = region_3d.window_matrix.copy()
        # The same height of view in another shape.
        wide = (region.width / region.height) / (width / height)
        projection[0][0] *= wide
    offscreen = gpu.types.GPUOffScreen(width, height, format='RGBA8')
    shown = space.overlay.show_overlays
    busy["value"] = True
    try:
        space.overlay.show_overlays = False
        offscreen.draw_view3d(scene, context.view_layer, space, region, looking, projection, do_color_management=True)
        with offscreen.bind():
            frame = gpu.state.active_framebuffer_get()
            pixels = np.array(frame.read_color(0, 0, width, height, 4, 0, 'FLOAT').to_list(), dtype=np.float32)
    finally:
        busy["value"] = False
        space.overlay.show_overlays = shown
        offscreen.free()
    pixels = pixels.reshape(height, width, 4)
    pixels[..., 3] = 1.0
    return pixels


def file(path):
    """The picture saved inside a project file, or ``None``."""
    if path in _previews["textures"]:
        return _previews["textures"][path]
    if _budget["left"] <= 0:
        from .ui import io
        io.restless = True
        return None
    _budget["left"] -= 1
    import bpy.utils.previews
    if _previews["collection"] is None:
        _previews["collection"] = bpy.utils.previews.new()
    found = None
    if os.path.isfile(path):
        try:
            preview = _previews["collection"].load(path, path, 'BLEND')
            width, height = preview.image_size
            if width > 8 and height > 8:
                pixels = np.array(preview.image_pixels_float[:], dtype=np.float32).reshape(height, width, 4)
                if pixels[..., 3].max() > 0:
                    pixels[..., :3] *= pixels[..., 3:4]
                    found = glyphs.upload(pixels), width, height
        except (KeyError, RuntimeError, ValueError):
            pass
    _previews["textures"][path] = found
    return found


def picture(path):
    """A picture file as ``(texture, width, height)``, or ``None``."""
    import imbuf
    try:
        image = imbuf.load(path)
    except (OSError, ValueError):
        return None
    width, height = image.size
    if max(width, height) > 2048:
        factor = 2048 / max(width, height)
        width, height = max(int(width * factor), 1), max(int(height * factor), 1)
        image.resize((width, height), method='BILINEAR')
    with image.with_buffer() as buffer:
        pixels = np.asarray(buffer).reshape(height, width, -1)
        pixels = pixels.astype(np.float32) / 255 if pixels.dtype == np.uint8 else pixels.astype(np.float32)
    if pixels.shape[2] == 3:
        pixels = np.concatenate([pixels, np.ones((height, width, 1), dtype=np.float32)], axis=2)
    pixels[..., :3] *= pixels[..., 3:4]
    texture = glyphs.upload(pixels)
    image.free()
    return texture, width, height


def forget():
    import bpy.utils.previews
    if bpy.app.timers.is_registered(_make):
        bpy.app.timers.unregister(_make)
    _asked.clear()
    _objects.clear()
    _stale.clear()
    _shader.clear()
    _previews["textures"].clear()
    if _previews["collection"] is not None:
        bpy.utils.previews.remove(_previews["collection"])
        _previews["collection"] = None


def register():
    bpy.app.handlers.depsgraph_update_post.append(_changed)
    bpy.app.handlers.load_post.append(_new_file)


def unregister():
    bpy.app.handlers.depsgraph_update_post.remove(_changed)
    bpy.app.handlers.load_post.remove(_new_file)
    forget()
