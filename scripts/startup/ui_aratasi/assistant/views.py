# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Pictures for the assistant to judge its work by: the camera, the sides of the
model, its wireframe, and the reference picture the person chose.

Nothing in the scene or the view is left changed.
"""

import base64
import os

import bpy
from mathutils import Vector

from .. import quality, stages
from .base import ToolError, find, vector

_DIRECTIONS = {
    "FRONT": (0, -1, 0), "BACK": (0, 1, 0), "LEFT": (-1, 0, 0), "RIGHT": (1, 0, 0), "TOP": (0, 0, 1),
    "BOTTOM": (0, 0, -1), "CORNER": (0.7, -1, 0.6),
}
VIEWS = ("CAMERA", *_DIRECTIONS, "REFERENCE")
_WIDTH, _HEIGHT = 960, 720

# Chosen by the person with a file browser; the assistant can look but not choose.
reference = {"path": ""}


def _encoded(path):
    with open(path, "rb") as handle:
        return base64.b64encode(handle.read()).decode("ascii")


def _reference():
    path = reference["path"]
    if not path or not os.path.isfile(path):
        raise ToolError("the person has not added a reference picture")
    image = bpy.data.images.load(path, check_existing=False)
    try:
        width, height = image.size
        if not width or not height:
            raise ToolError("the reference picture could not be read")
        if max(width, height) > 1024:
            factor = 1024 / max(width, height)
            image.scale(max(1, int(width * factor)), max(1, int(height * factor)))
        target = os.path.join(bpy.app.tempdir, "assistant_reference.png")
        image.filepath_raw = target
        image.file_format = 'PNG'
        image.save()
    finally:
        bpy.data.images.remove(image)
    return "the person's reference picture", _encoded(target)


def _bounds(focus):
    """Centre and size of what is to be seen."""
    context = bpy.context
    context.view_layer.update()
    objects = [focus] if focus else [
        o for o in context.view_layer.objects
        if o.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'} and o.visible_get()]
    corners = [o.matrix_world @ Vector(c) for o in objects for c in o.bound_box]
    if not corners:
        return Vector(), 2.0
    low = Vector(min(c[i] for c in corners) for i in range(3))
    high = Vector(max(c[i] for c in corners) for i in range(3))
    return (low + high) / 2, max((high - low).length, 0.01)


def _wireframe(path, direction, centre, size):
    """The viewport itself, turned to the side asked for and drawn as lines."""
    if bpy.app.background:
        raise ToolError("a wireframe picture needs the aratasi window")
    window = bpy.context.window or bpy.context.window_manager.windows[0]
    area = stages.view3d_area(window.screen)
    region = next(r for r in area.regions if r.type == 'WINDOW')
    space = area.spaces.active
    view = space.region_3d
    old_view = (view.view_perspective, view.view_location.copy(), view.view_rotation.copy(), view.view_distance)
    old_shading = space.shading.type
    with bpy.context.temp_override(window=window, area=area, region=region):
        try:
            view.view_perspective = 'ORTHO'
            view.view_rotation = direction.to_track_quat('Z', 'Y')
            view.view_location = centre
            view.view_distance = size * 1.4
            space.shading.type = 'WIREFRAME'
            view.update()
            bpy.ops.render.opengl(write_still=True, view_context=True)
        finally:
            space.shading.type = old_shading
            view.view_perspective, view.view_location, view.view_rotation, view.view_distance = old_view


def look(args):
    """A picture, as ``(words, base64 PNG)``."""
    view = args.get("view", "CAMERA")
    if view == "REFERENCE":
        return _reference()
    style = args.get("style") or ("RENDERED" if view == "CAMERA" else "SOLID")
    focus = find(args["focus"]) if args.get("focus") else None
    # A close look: around a point, or so many metres across.
    around = vector(args["around"], "around") if "around" in args else None
    width = args.get("width")
    if width is not None and width <= 0:
        raise ToolError("width must be more than zero")
    close = around is not None or width is not None
    context = bpy.context
    scene = context.scene
    render = scene.render
    output = render.image_settings
    path = os.path.join(bpy.app.tempdir, "assistant_look.png")

    saved = {name: getattr(render, name) for name in (
        "engine", "resolution_x", "resolution_y", "resolution_percentage", "filepath", "use_compositing",
        "use_sequencer")}
    saved_media, saved_format = output.media_type, output.file_format
    saved_camera = scene.camera
    temporary = None
    try:
        quality.previewing = True
        # Compositing is off so that a File Output node cannot write anywhere.
        render.use_compositing = render.use_sequencer = False
        output.media_type = 'IMAGE'
        output.file_format = 'PNG'
        render.filepath = path
        direction = Vector(_DIRECTIONS.get(view, (0.7, -1, 0.6))).normalized()
        centre, size = _bounds(focus)
        span = size * 1.15  # Metres across the picture.
        if around is not None:
            centre = around
        if width is not None:
            span = width
        elif around is not None:
            span = size * 0.25
        if view == "CAMERA" and scene.camera is not None and focus is None and not close:
            render.resolution_percentage = max(1, min(100, round(100 * _WIDTH / max(render.resolution_x, 1))))
        else:
            reach = max(_bounds(None)[1], size) * 4  # Outside everything, however close the look.
            render.resolution_x, render.resolution_y, render.resolution_percentage = _WIDTH, _HEIGHT, 100
            data = bpy.data.cameras.new("Assistant view")
            temporary = bpy.data.objects.new("Assistant view", data)
            scene.collection.objects.link(temporary)
            data.type = 'ORTHO'
            data.ortho_scale = span
            data.clip_start = min(0.1, reach / 1000)
            data.clip_end = reach * 4 + 100
            temporary.location = centre + direction * reach
            temporary.rotation_euler = direction.to_track_quat('Z', 'Y').to_euler()
            scene.camera = temporary
        if style == "WIREFRAME":
            render.resolution_x, render.resolution_y, render.resolution_percentage = _WIDTH, _HEIGHT, 100
            _wireframe(path, direction, centre, span / 1.15)
        else:
            render.engine = 'BLENDER_EEVEE' if style == "RENDERED" else 'BLENDER_WORKBENCH'
            bpy.ops.render.render(write_still=True)
    finally:
        quality.previewing = False
        scene.camera = saved_camera
        for name, value in saved.items():
            setattr(render, name, value)
        output.media_type = saved_media
        output.file_format = saved_format
        if temporary is not None:
            data = temporary.data
            bpy.data.objects.remove(temporary)
            bpy.data.cameras.remove(data)
    words = "picture through the camera" if view == "CAMERA" else "picture from the {:s}".format(view.lower())
    return words + (", as a wireframe" if style == "WIREFRAME" else ""), _encoded(path)
