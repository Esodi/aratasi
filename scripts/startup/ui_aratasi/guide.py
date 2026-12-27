# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Step by step through a first project. Every step can be done by hand, with the
explanation from "Show me how", or with one press of "Do it for me".
"""

import math
import textwrap

import bpy
from bpy.props import IntProperty
from mathutils import Euler, Vector

from . import lighting, materials, motion, quality, seldom, stages, state

PROJECTS = (
    ('FURNITURE', "Furniture", "Make a chair"),
    ('CHARACTER', "Character", "Sculpt a head"),
    ('ROOM', "Room", "Build a room"),
    ('ANIMATION', "Animation", "Bounce a ball"),
)
TITLES = {key: title for key, _label, title in PROJECTS}

# Steps the person ticked by hand, for this session: {(project, index)}.
_ticked = set()


class Step:
    def __init__(self, title, why, how, do, done=None, do_label="Do it for me"):
        self.title = title
        self.why = why
        self.how = how
        self.do = do
        self.done = done
        self.do_label = do_label


# -----------------------------------------------------------------------------
# Building blocks

_CUBE_FACES = ((0, 1, 3, 2), (2, 3, 7, 6), (6, 7, 5, 4), (4, 5, 1, 0), (2, 6, 4, 0), (7, 3, 1, 5))


def box_mesh(name, boxes):
    """One mesh from ``[(centre, size)]`` boxes."""
    vertices = []
    faces = []
    for (cx, cy, cz), (sx, sy, sz) in boxes:
        base = len(vertices)
        for x in (-sx / 2, sx / 2):
            for y in (-sy / 2, sy / 2):
                for z in (-sz / 2, sz / 2):
                    vertices.append((cx + x, cy + y, cz + z))
        faces.extend(tuple(base + i for i in face) for face in _CUBE_FACES)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    # A whole picture on every side, the right way up.
    places = mesh.uv_layers.new(name="UVMap").uv
    for face in mesh.polygons:
        axis = max(range(3), key=lambda i: abs(face.normal[i]))
        across, up = ((1, 2), (0, 2), (0, 1))[axis]
        turned = face.normal[axis] < 0 if axis != 1 else face.normal[axis] > 0
        corners = [mesh.vertices[i].co for i in face.vertices]
        low, high = ([f(c[i] for c in corners) for i in (across, up)] for f in (min, max))
        for loop, corner in zip(face.loop_indices, corners):
            u, v = ((corner[i] - l) / (h - l) if h > l else 0.0 for i, l, h in zip((across, up), low, high))
            places[loop].vector = (1 - u if turned else u, v)
    return mesh


def add_object(context, name, mesh, location=(0.0, 0.0, 0.0)):
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    context.scene.collection.objects.link(obj)
    stages.set_mode('OBJECT')
    stages.make_active(context, obj)
    return obj


def remove_starting_cube(context):
    """Take away the cube a new file starts with, if nobody has touched it."""
    obj = context.scene.objects.get("Cube")
    if (
            obj is not None and obj.type == 'MESH' and len(obj.data.vertices) == 8 and not obj.modifiers and
            tuple(obj.location) == (0.0, 0.0, 0.0) and tuple(obj.dimensions) == (2.0, 2.0, 2.0)
    ):
        stages.set_mode('OBJECT')
        bpy.data.objects.remove(obj)


def _meshes(context):
    return [o for o in context.scene.objects if o.type == 'MESH']


def chair_boxes():
    seat_height = 0.45
    boxes = [((0.0, 0.0, seat_height), (0.45, 0.45, 0.05))]
    for x in (-0.19, 0.19):
        for y in (-0.19, 0.19):
            boxes.append(((x, y, (seat_height - 0.025) / 2), (0.05, 0.05, seat_height - 0.025)))
        boxes.append(((x, 0.19, seat_height + 0.25), (0.05, 0.05, 0.45)))  # Back posts.
    for z in (seat_height + 0.22, seat_height + 0.4):
        boxes.append(((0.0, 0.19, z), (0.33, 0.025, 0.08)))  # Back rails.
    return boxes


def _make_chair(context):
    remove_starting_cube(context)
    add_object(context, "Chair", box_mesh("Chair", chair_boxes()))


def _round_edges(context):
    obj = context.view_layer.objects.active
    if obj is None or obj.type != 'MESH':
        obj = next(iter(_meshes(context)), None)
    if obj is None:
        raise ValueError("Make a shape first")
    if not any(m.type == 'BEVEL' for m in obj.modifiers):
        modifier = obj.modifiers.new("Rounded edges", 'BEVEL')
        modifier.width = min(obj.dimensions) * 0.012 or 0.01
        modifier.segments = 3


def _give_material(context, key='OAK'):
    obj = stages.mesh_to_work_on(context)
    if obj is None:
        raise ValueError("Make a shape first")
    materials.assign(obj, materials.preset(key))


def _light_it(context):
    lighting.apply_preset(context, 'SOFT')
    if not context.scene.objects.get("Floor"):
        _add_floor(context, keep_active=True)


def _add_floor(context, *, keep_active=False):
    active = context.view_layer.objects.active
    center, radius = lighting.scene_bounds(context.scene, context.view_layer)
    low = min(
        ((o.matrix_world @ o.data.vertices[0].co).z for o in _meshes(context) if o.data.vertices), default=0.0)
    for obj in _meshes(context):
        for corner in obj.bound_box:
            low = min(low, (obj.matrix_world @ Vector(corner)).z)
    size = max(radius * 12, 4.0)
    floor = add_object(context, "Floor", box_mesh("Floor", [((0, 0, -0.01), (size, size, 0.02))]),
                       (center.x, center.y, low))
    floor[lighting.FLOOR_TAG] = True
    materials.assign(floor, materials.preset('PAINT'))
    if keep_active and active is not None:
        stages.make_active(context, active)


def _take_picture(context):
    if stages.in_studio():
        from .studio import finish
        finish.take(context)
        return
    quality.apply(context.scene, state.data["quality"])
    camera = context.scene.camera
    if camera is None or lighting.is_starting_camera(camera):
        lighting.add_framing_camera(context)
    mode = 'EXEC_DEFAULT' if bpy.app.background else 'INVOKE_DEFAULT'
    bpy.ops.render.render(mode)


def _build_room(context):
    remove_starting_cube(context)
    wall = 0.1
    add_object(context, "Room", box_mesh("Room", [
        ((0.0, 0.0, -wall / 2), (4.0, 4.0, wall)),
        ((0.0, 2.0 + wall / 2, 1.3), (4.0 + 2 * wall, wall, 2.6)),
        ((-2.0 - wall / 2, 0.0, 1.3), (wall, 4.0, 2.6)),
    ]))
    materials.assign(context.view_layer.objects.active, materials.preset('PAINT'))


def _furnish_room(context):
    top = 0.75
    boxes = [((0.0, 0.0, top), (1.4, 0.7, 0.05))]
    for x in (-0.62, 0.62):
        for y in (-0.28, 0.28):
            boxes.append(((x, y, (top - 0.025) / 2), (0.06, 0.06, top - 0.025)))
    add_object(context, "Table", box_mesh("Table", boxes), (-0.3, 1.2, 0.0))
    materials.assign(context.view_layer.objects.active, materials.preset('WALNUT'))
    add_object(context, "Chair", box_mesh("Chair", chair_boxes()), (-0.3, 0.55, 0.0))
    context.view_layer.objects.active.rotation_euler.z = 3.14159
    materials.assign(context.view_layer.objects.active, materials.preset('OAK'))


def _window_light(context):
    lighting.apply_preset(context, 'WINDOW')


def _room_camera(context):
    camera = lighting.add_framing_camera(context, direction=(0.9, -1.2, 0.55))
    camera.data.lens = 35.0


def _add_head(context):
    remove_starting_cube(context)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=6, radius=1.0, location=(0.0, 0.0, 1.0))
    context.active_object.name = "Head"
    bpy.ops.object.shade_smooth()


def _go_sculpt(context):
    stages.switch(context.window, 'SCULPT')


def _colour_head(context):
    _give_material(context, 'CLAY')


def _make_ball(context):
    remove_starting_cube(context)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.4, location=(0.0, 0.0, 0.4))
    ball = context.active_object
    ball.name = "Ball"
    bpy.ops.object.shade_smooth()
    materials.assign(ball, materials.preset('PLASTIC'))
    _add_floor(context, keep_active=True)


def _ball(context):
    return context.scene.objects.get("Ball") or context.view_layer.objects.active


def _bounce_poses(context):
    ball = _ball(context)
    if ball is None:
        raise ValueError("Add a ball first")
    scene = context.scene
    ball.animation_data_clear()
    for frame, height, travel in ((1, 3.0, -2.0), (24, 0.4, -0.8), (36, 1.6, -0.1), (48, 0.4, 0.6),
                                  (58, 1.0, 1.1), (68, 0.4, 1.6)):
        ball.location = (travel, 0.0, height)
        motion.save_pose(ball, frame)
    scene.frame_start, scene.frame_end = 1, 72
    scene.frame_set(1)
    # The whole bounce has to be seen, not only where the ball starts.
    _look_at(context, Vector((-0.2, 0.0, 1.7)), 2.4)


def _look_at(context, center, radius):
    """Show a region from the front, in the viewport and through a camera that was never moved."""
    camera = context.scene.camera
    if camera is None or lighting.is_starting_camera(camera):
        lighting.add_framing_camera(context, direction=(0.15, -1.0, 0.2), bounds=(center, radius))
    if bpy.app.background:
        return
    for window in context.window_manager.windows:
        area = stages.view3d_area(window.screen)
        if area is None:
            continue
        view = area.spaces.active.region_3d
        if view.view_perspective != 'CAMERA':
            view.view_location = center
            view.view_distance = radius * 3.2
            view.view_rotation = Euler((math.radians(80.0), 0.0, math.radians(8.0))).to_quaternion()


def _make_bouncy(context):
    ball = _ball(context)
    if ball is None or not motion.pose_frames(ball):
        raise ValueError("Save some poses first")
    motion.set_style(ball, 'SMOOTH')
    for curve in motion.fcurves(ball):
        if curve.data_path != "location" or curve.array_index != 2:
            continue
        points = curve.keyframe_points
        for index in range(len(points) - 1):
            falling = points[index + 1].co.y < points[index].co.y
            points[index].interpolation = 'QUAD'
            points[index].easing = 'EASE_IN' if falling else 'EASE_OUT'
        curve.update()


def _play(context):
    if not bpy.app.background and not context.screen.is_animation_playing:
        bpy.ops.screen.animation_play()


# -----------------------------------------------------------------------------
# Tracks

def _has_light(context):
    return any(o.type == 'LIGHT' and "aratasi_light" in o for o in context.scene.objects)


def _rendered(_context):
    return quality.session_renders() > 0


TRACKS = {
    'FURNITURE': (
        Step("Block out the shape", "Start with simple boxes for the seat, the legs and the back.",
             "Press Box and drag its dots until it is a flat seat. Add a thin box for each leg, and two for the back.",
             _make_chair, lambda c: any(len(o.data.vertices) >= 24 for o in _meshes(c))),
        Step("Round the edges",
             "Sharp edges look fake. Rounding them a little lets them catch the light.",
             "Click the chair. On the card beside it, switch Rounded edges on.",
             _round_edges, lambda c: any(m.type == 'BEVEL' for o in _meshes(c) for m in o.modifiers)),
        Step("Give it a material", "A material says what the surface is made of.",
             "Click the chair, press Material on the card beside it and pick one.",
             _give_material, lambda c: any(o.active_material for o in _meshes(c) if o.name != "Cube")),
        Step("Light it", "Without light there is no picture. Soft lamps flatter most things.",
             "Go to Light on the left and choose Soft studio below.",
             _light_it, _has_light),
        Step("Take the picture", "The render works out how the light really falls.",
             "Go to Finish on the left, drag the picture until you like it and press Take it.",
             _take_picture, _rendered),
    ),
    'CHARACTER': (
        Step("Start from a ball", "Sculpting works best on a round shape with many points.",
             "Go to Sculpt in an empty scene and take the ball of clay it offers.",
             _add_head, lambda c: any(len(o.data.vertices) > 2000 for o in _meshes(c))),
        Step("Pull out the big shapes", "Get the silhouette right before any detail.",
             "Choose Pull below and drag the clay into a chin and a brow. The Size slider changes the brush.",
             _go_sculpt, None, "Open Sculpt"),
        Step("Carve eyes, nose and mouth", "Raise lifts the clay. With Ctrl held it digs in instead.",
             "Choose Raise below and draw on the face. Hold Shift to smooth what looks lumpy.",
             _go_sculpt, None, "Open Sculpt"),
        Step("Colour it", "One clay colour shows the form clearly. Paint stage adds more.",
             "Go to Build, click the head and pick a Material on its card. Or go to Paint.",
             _colour_head, lambda c: any(o.active_material for o in _meshes(c) if o.name != "Cube")),
        Step("Light it", "Light from one side shows the shape of a face.",
             "Go to Light on the left and choose a mood below.", _light_it, _has_light),
        Step("Take the picture", "The render works out how the light really falls.",
             "Go to Finish on the left, drag the picture until you like it and press Take it.", _take_picture, _rendered),
    ),
    'ROOM': (
        Step("Floor and walls", "Two walls are enough: the camera looks in from the open side.",
             "Press Plate for the floor. For each wall, press Box and drag its dots until it is tall and thin.",
             _build_room, lambda c: any(o.name.startswith("Room") for o in _meshes(c))),
        Step("Add furniture", "A table and a chair give the room its size.",
             "Build each piece from boxes, as for a chair.",
             _furnish_room, lambda c: any(o.name.startswith("Table") for o in _meshes(c))),
        Step("Daylight from a window", "Light from one side makes a room feel real.",
             "Go to Light on the left and choose By a window below.", _window_light, _has_light),
        Step("Place the camera", "Stand back in a corner and look across the room.",
             "Go to Finish on the left and drag the picture until you see the whole room.",
             _room_camera, lambda c: c.scene.camera is not None and c.scene.camera.data.lens < 45),
        Step("Take the picture", "The render works out how the light really falls.",
             "Go to Finish on the left, drag the picture until you like it and press Take it.", _take_picture, _rendered),
    ),
    'ANIMATION': (
        Step("A ball and a floor", "Animators learn on a bouncing ball: it shows weight.",
             "Press Ball, then lift it with the arrow above it.",
             _make_ball, lambda c: c.scene.objects.get("Ball") is not None),
        Step("Save the poses", "Say where the ball is at a few moments, the computer fills in the rest.",
             "Go to Animate and press Save pose. Then press Next, move the ball and save again, once for each bounce.",
             _bounce_poses, lambda c: (b := c.scene.objects.get("Ball")) is not None and len(motion.pose_frames(b)) > 2),
        Step("Give it weight", "A ball speeds up as it falls and slows as it rises.",
             "In Animate, choose Bouncy below.", _make_bouncy, None),
        Step("Watch it", "Play it back and move the poses until it feels right.",
             "In Animate, press Play or the Space key.", _play, None, "Play"),
        Step("Light it", "A light from above grounds the ball with a shadow.",
             "Go to Light on the left and choose a mood below.", _light_it, _has_light),
    ),
}


def steps():
    return TRACKS.get(state.data["project"], TRACKS['FURNITURE'])


def is_done(context, index):
    step = steps()[index]
    if (state.data["project"], index) in _ticked:
        return True
    return bool(step.done and step.done(context))


def current_step(context):
    def first():
        return next((index for index in range(len(steps())) if not is_done(context, index)), None)
    return seldom.seldom("guide", first, state.data["project"], len(_ticked))


def _frame_new(context, before):
    """Bring what a step has just made into view."""
    if bpy.app.background or stages.in_studio():  # The studio does this in its own way.
        return
    view_layer = context.view_layer
    new = [o for o in view_layer.objects
           if o.name not in before and o.type == 'MESH' and not o.name.startswith("Floor")]
    if not new:
        return
    active = view_layer.objects.active
    for obj in view_layer.objects.selected:
        obj.select_set(False)
    for obj in new:
        obj.select_set(True)
    view_layer.update()
    for window in context.window_manager.windows:
        with context.temp_override(**stages.view3d_override(window)):
            if bpy.ops.view3d.view_selected.poll():
                bpy.ops.view3d.view_selected()
    if active is not None:
        stages.make_active(context, active)


# -----------------------------------------------------------------------------
# Operators

class ARATASI_OT_guide_do(bpy.types.Operator):
    """Do this step for me. Ctrl Z takes it back"""
    bl_idname = "aratasi.guide_do"
    bl_label = "Do it for me"
    bl_options = {'REGISTER', 'UNDO'}

    index: IntProperty()

    def execute(self, context):
        track = steps()
        if not 0 <= self.index < len(track):
            return {'CANCELLED'}
        step = track[self.index]
        before = set(context.view_layer.objects.keys())
        try:
            stages.set_mode('OBJECT')
            step.do(context)
        except (ValueError, RuntimeError) as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        _frame_new(context, before)
        if step.done is None:
            _ticked.add((state.data["project"], self.index))
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_guide_how(bpy.types.Operator):
    """Explain how to do this step by hand"""
    bl_idname = "aratasi.guide_how"
    bl_label = "Show me how"

    index: IntProperty()

    def invoke(self, context, _event):
        return context.window_manager.invoke_popup(self, width=360)

    def draw(self, _context):
        step = steps()[self.index]
        col = self.layout.column(align=True)
        col.label(text=step.title, icon='HELP')
        col.separator()
        for line in textwrap.wrap(step.how, 56):
            col.label(text=line)

    def execute(self, _context):
        return {'FINISHED'}


class ARATASI_OT_guide_tick(bpy.types.Operator):
    """Mark this step as done, or not"""
    bl_idname = "aratasi.guide_tick"
    bl_label = "Done"

    index: IntProperty()

    def execute(self, _context):
        _ticked.symmetric_difference_update({(state.data["project"], self.index)})
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_guide_project(bpy.types.Operator):
    """Choose which project the guide walks through"""
    bl_idname = "aratasi.guide_project"
    bl_label = "Project"

    project: bpy.props.EnumProperty(items=PROJECTS)

    def execute(self, _context):
        state.put("project", self.project)
        state.redraw()
        return {'FINISHED'}


classes = (
    ARATASI_OT_guide_do,
    ARATASI_OT_guide_how,
    ARATASI_OT_guide_tick,
    ARATASI_OT_guide_project,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
