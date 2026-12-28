# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Real films read as pictures: how long and large one is, and what is seen at any moment, as numbers.

There is no other way to a single picture of a film than to let the program render it, so that is done in a small scene of its own
that is gone afterwards.
"""

import contextlib
import os

import bpy
import numpy as np

from .. import project
from .base import ToolError, one_line


class Facts:
    """What a film is: size in pixels, pictures in a second, how many pictures. A photograph has one."""

    def __init__(self, path, size, rate, count):
        self.path, self.name, self.size, self.rate, self.count = path, one_line(os.path.basename(path)), size, rate, count
        self.photo = project.kind_of(path) == 'PICTURE'

    @property
    def seconds(self):
        return self.count / self.rate

    def told(self):
        if self.photo:
            return "{:s}, a picture of {:d} by {:d}".format(self.name, *self.size)
        return "{:s}, {:.3g} s, {:d} by {:d}, {:.4g} pictures a second".format(self.name, self.seconds, *self.size, self.rate)


@contextlib.contextmanager
def _clip(path):
    """The film as the program knows it. One that was only read for this is forgotten again."""
    known = next((c for c in bpy.data.movieclips if bpy.path.abspath(c.filepath) == path), None)
    clip = known
    if clip is None:
        try:
            clip = bpy.data.movieclips.load(path)
        except RuntimeError as error:
            raise ToolError("{:s} could not be read as a film: {!s}".format(one_line(os.path.basename(path)), one_line(str(error)))) from None
    try:
        yield clip
    finally:
        if known is None:
            bpy.data.movieclips.remove(clip)


def facts(path):
    """What there is to know about a film or picture at ``path``."""
    if not os.path.isfile(path):
        raise ToolError("{:s} is no longer there".format(one_line(os.path.basename(path))))
    if project.kind_of(path) == 'PICTURE':
        image = bpy.data.images.load(path, check_existing=False)
        try:
            found = Facts(path, tuple(image.size), 1.0, 1)
        finally:
            bpy.data.images.remove(image)
    else:
        with _clip(path) as clip:
            found = Facts(path, tuple(clip.size), clip.fps, clip.frame_duration)
            if not 1 < found.rate < 1000:
                found.rate = 24.0
    if min(found.size) < 2 or found.count < 1:
        raise ToolError("{:s} could not be read; it may be damaged, or made in a way that is not known here. MP4 with H.264 works".format(found.name))
    return found


def pictures(path, numbers, wide=256):
    """
    Pictures of a film, ``numbers`` counted from 1, each as ``(rows from the top, columns, 4)`` as they are seen on a screen,
    ``wide`` pixels across.
    """
    fact = facts(path)
    wide = min(wide, fact.size[0])
    high = max(round(wide * fact.size[1] / fact.size[0]), 4)
    wide = max(wide, 4)
    if fact.photo:
        image = bpy.data.images.load(path, check_existing=False)
        try:
            image.scale(wide, high)
            rows = np.empty(wide * high * 4, np.float32)
            image.pixels.foreach_get(rows)
        finally:
            bpy.data.images.remove(image)
        return [rows.reshape(high, wide, 4)[::-1].copy() for _ in numbers]
    out = []
    with _clip(path) as clip:
        kept = clip.frame_start, clip.frame_offset
        scene = bpy.data.scenes.new("aratasi reading")
        tree = bpy.data.node_groups.new("aratasi reading", 'CompositorNodeTree')
        target = os.path.join(bpy.app.tempdir, "assistant_reel.png")
        try:
            clip.frame_start, clip.frame_offset = 1, 0
            tree.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
            node, fit, end = tree.nodes.new('CompositorNodeMovieClip'), tree.nodes.new('CompositorNodeScale'), tree.nodes.new('NodeGroupOutput')
            node.clip = clip
            fit.inputs["Type"].default_value = 'Render Size'
            tree.links.new(node.outputs["Image"], fit.inputs["Image"])
            tree.links.new(fit.outputs[0], end.inputs[0])
            scene.compositing_node_group = tree
            render = scene.render
            render.engine, render.use_compositing, render.use_sequencer, render.film_transparent = 'BLENDER_WORKBENCH', True, False, True
            render.resolution_x, render.resolution_y, render.resolution_percentage = wide, high, 100
            render.image_settings.media_type = 'IMAGE'
            render.image_settings.file_format, render.image_settings.color_mode = 'PNG', 'RGB'
            render.filepath = target
            scene.view_settings.view_transform, scene.view_settings.look = 'Standard', 'None'
            scene.camera = bpy.data.objects.new("aratasi reading", bpy.data.cameras.new("aratasi reading"))
            scene.collection.objects.link(scene.camera)
            for number in numbers:
                scene.frame_set(int(np.clip(number, 1, fact.count)))
                with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):  # Naming the scene instead would take the frame of the one that is open.
                    bpy.ops.render.render(write_still=True)
                image = bpy.data.images.load(target, check_existing=False)
                try:
                    rows = np.empty(image.size[0] * image.size[1] * 4, np.float32)
                    image.pixels.foreach_get(rows)
                    out.append(rows.reshape(image.size[1], image.size[0], 4)[::-1].copy())
                finally:
                    bpy.data.images.remove(image)
        finally:
            camera = scene.camera
            bpy.data.scenes.remove(scene)
            if camera is not None:
                data = camera.data
                bpy.data.objects.remove(camera)
                bpy.data.cameras.remove(data)
            bpy.data.node_groups.remove(tree)
            clip.frame_start, clip.frame_offset = kept
            with contextlib.suppress(OSError):
                os.remove(target)
    return out


def linear(rows):
    """From what is seen on a screen to amounts of light."""
    return np.where(rows <= 0.04045, rows / 12.92, ((rows + 0.055) / 1.055) ** 2.4)


def bright(rows):
    """How bright each point is to the eye, from amounts of light."""
    return rows[..., 0] * 0.2126 + rows[..., 1] * 0.7152 + rows[..., 2] * 0.0722
