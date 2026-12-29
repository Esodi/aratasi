# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""What the studio does: the stages, adding things, and small changes to what is selected."""

import math

import bpy
from mathutils import Vector

from .. import doctor, hardware, lighting, materials, motion, seldom, stages
from . import look, shell, ui
from .ui import io

# In the order a project usually goes. The keys are those of the classic screens.
STAGES = (
    ('MODEL', "Build", "Put shapes together"),
    ('SCULPT', "Sculpt", "Push and pull the surface like clay"),
    ('PAINT', "Paint", "Paint colour onto the surface"),
    ('LIGHT', "Light", "Place lamps and set the mood"),
    ('ANIMATE', "Animate", "Make things move"),
    ('RENDER', "Finish", "Take a picture, make a film, print it or send it"),
)

# -----------------------------------------------------------------------------
# Stages

def view():
    area = shell.view_area(shell.studio_window())
    return area.spaces.active if area is not None else None


def go(context, stage):
    """Change to ``stage``: the mode, the look of the view and what is on the bench."""
    workspace = shell.studio_window().workspace
    before = workspace.get(shell.STAGE)
    workspace[shell.STAGE] = stage
    io.close()
    ui.gone("bench")
    ui.gone("strip")
    arrive(context, leaving=before)


def _use_tool(name):
    try:
        bpy.ops.wm.tool_set_by_id(name=name)
    except RuntimeError as ex:
        print("aratasi: tool", name, ex)


def _has_pictures():
    """Whether some material in use shows more than one colour."""
    return any(material.users > material.use_fake_user and materials.has_pictures(material) for material in bpy.data.materials)


def _show_surfaces(context, shading, stage):
    """The quick view with one colour for each material, or their real surfaces where that would hide something."""
    lit = stage in {'LIGHT', 'RENDER'}
    if context.mode == 'PAINT_TEXTURE':  # Paint on a full picture shows at once in the quick view. A clear one over wood would be black there.
        real = stages.paints_over(context.view_layer.objects.active)
    else:
        real = stage != 'SCULPT' and hardware.profile_name() != "LIGHT" and _has_pictures()
    kind = 'MATERIAL' if lit or real else 'SOLID'
    if shading.type != kind:
        shading.type = kind
    shading.color_type = 'TEXTURE' if context.mode == 'PAINT_TEXTURE' else 'MATERIAL'
    if kind == 'MATERIAL':
        shading.use_scene_lights = lit
        shading.use_scene_world = lit
        shading.studiolight_background_alpha = 0.0
        shading.studiolight_background_blur = 0.5


_waiting = {"surfaces": False}


def surfaces_changed():
    """A material was changed, by the person or the assistant: soon look whether the view still shows it."""
    if _waiting["surfaces"] or shell.place() != 'SCENE':
        return
    _waiting["surfaces"] = True

    def check():
        _waiting["surfaces"] = False
        space, stage = view(), shell.stage(bpy.context)
        if space is not None and shell.place() == 'SCENE' and stage not in {'LIGHT', 'RENDER'}:
            _show_surfaces(bpy.context, space.shading, stage)
    shell.later(check, 0.15)


def arrive(context, leaving=None):
    """Put the view into the state its stage needs. Safe to call at any time."""
    stage = shell.stage(context)
    space = view()
    if space is None:
        return
    obj = context.view_layer.objects.active
    shading, overlay = space.shading, space.overlay
    region = space.region_3d

    if stage == 'SCULPT':
        mesh = stages.mesh_to_work_on(context)
        if mesh is not None:
            stages.make_active(context, mesh)
            stages.set_mode('SCULPT')
    elif stage == 'PAINT':
        mesh = stages.mesh_to_work_on(context)
        if mesh is not None:
            stages.make_active(context, mesh)
            if stages.paint_image(mesh) is not None:
                stages.set_mode('TEXTURE_PAINT')
            else:
                stages.set_mode('OBJECT')
    elif obj is not None:
        if stage == 'ANIMATE' and obj.type == 'ARMATURE':
            stages.set_mode('POSE')
        elif not (stage == 'MODEL' and obj.mode == 'EDIT'):
            stages.set_mode('OBJECT')

    lit = stage in {'LIGHT', 'RENDER'}
    _show_surfaces(context, shading, stage)
    from . import floor
    floor.show(overlay, stage)
    # Lamps and cameras are drawn by the studio, and only where they matter.
    overlay.show_extras = context.mode not in {'OBJECT', 'SCULPT', 'PAINT_TEXTURE'}
    if stage == 'RENDER':
        from . import finish
        finish.prepare(context)
        if context.scene.camera is not None and region.view_perspective != 'CAMERA':
            region.view_perspective = 'CAMERA'
            later_fit_camera()
    elif stage == 'ANIMATE' and context.scene.frame_end == 250 and not any(
            o.animation_data is not None and o.animation_data.action is not None for o in context.scene.objects):
        # Ten seconds, as in a new file, is a long first film.
        context.scene.frame_end = round(context.scene.render.fps * 5)
    elif region.view_perspective == 'CAMERA' and leaving == 'RENDER':
        region.view_perspective = 'PERSP'
        ui_fit(context, everything=True)

    space.lock_camera = stage == 'RENDER'  # Turning the view then moves the camera with it.
    for item in context.view_layer.objects:
        if lighting.FLOOR_TAG in item and item.hide_get() == lit:
            item.hide_set(not lit)  # Elsewhere the grid is the floor.

    mode = context.mode
    if mode == 'OBJECT':
        _use_tool("aratasi.hand")
    elif mode == 'EDIT_MESH':
        _use_tool("builtin.select_box")
    doctor.scan(context)
    # The strip of brushes only comes into being once the new mode has been drawn.
    shell.later(lambda: shell.clean_view(shell.view_area(shell.studio_window())), 0.12)


def camera_frame():
    """The edges of the picture in the view, as ``left, bottom, width, height``, or ``None``."""
    from bpy_extras import view3d_utils
    context = bpy.context
    camera, space = context.scene.camera, view()
    if camera is None or space is None or space.region_3d.view_perspective != 'CAMERA' or camera.type != 'CAMERA':
        return None
    region = next(r for r in shell.view_area(shell.studio_window()).regions if r.type == 'WINDOW')
    matrix = camera.matrix_world.normalized()
    corners = [view3d_utils.location_3d_to_region_2d(region, space.region_3d, matrix @ c)
               for c in camera.data.view_frame(scene=context.scene)]
    if any(c is None for c in corners):
        return None
    left, bottom = min(c.x for c in corners), min(c.y for c in corners)
    return left, bottom, max(c.x for c in corners) - left, max(c.y for c in corners) - bottom


def fit_camera():
    """Show the picture as large as the free part of the view allows."""
    from . import parts
    region_3d = view().region_3d
    region = next(r for r in shell.view_area(shell.studio_window()).regions if r.type == 'WINDOW')
    left, bottom, width, height = parts.free_area(region.width, region.height)

    def factor(zoom):
        return (math.sqrt(2) + zoom / 50) ** 2 / 4
    region_3d.view_camera_offset = (0.0, 0.0)
    region_3d.update()
    frame = camera_frame()
    if frame is None:
        return
    wanted = factor(region_3d.view_camera_zoom) * min(width * 0.96 / frame[2], height * 0.94 / frame[3])
    region_3d.view_camera_zoom = min(max((math.sqrt(4 * wanted) - math.sqrt(2)) * 50, -29.0), 600.0)
    region_3d.update()
    before = camera_frame()
    region_3d.view_camera_offset = (0.1, 0.1)
    region_3d.update()
    after = camera_frame()
    if before is None or after is None:
        return
    goal = (left + width / 2 - before[0] - before[2] / 2, bottom + height / 2 - before[1] - before[3] / 2)
    step = (after[0] - before[0], after[1] - before[1])
    region_3d.view_camera_offset = tuple(
        min(max(0.1 * g / d, -1.0), 1.0) if abs(d) > 1e-3 else 0.0 for g, d in zip(goal, step))


def later_fit_camera():
    shell.later(fit_camera, 0.05)


def invite(context):
    """
    What the present stage is missing: ``(title, words, button, action)``, or ``None``.
    Shown in the middle of the view instead of a dialog.
    """
    stage = shell.stage(context)
    if stage in {'SCULPT', 'PAINT'}:
        mesh = stages.mesh_to_work_on(context)
        if mesh is None:
            return ("There is nothing here yet",
                    "Start from a ball of clay." if stage == 'SCULPT' else "Start from a ball to paint on.",
                    "Add a ball", lambda c: add_clay(c, stage))
        if stage == 'SCULPT' and context.mode == 'SCULPT' and stages.has_little_detail(mesh) and \
                mesh.name not in _declined:
            return ("{:s} is too simple to sculpt".format(mesh.name),
                    "It has {:,d} points. Clay needs thousands. This spreads new ones evenly over the surface."
                    .format(len(mesh.data.vertices)),
                    "Turn it into clay", _to_clay)
        if stage == 'PAINT' and context.mode != 'PAINT_TEXTURE' and stages.paint_image(mesh) is None:
            return ("{:s} needs a surface to paint on".format(mesh.name),
                    "This wraps a picture around it. Nothing about its shape changes.",
                    "Get it ready", _paint_setup)
    if stage == 'LIGHT' and not any(o.type == 'LIGHT' for o in context.scene.objects) and "light" not in _declined:
        return ("It is dark in here", "Pick a mood below, or start with soft studio lamps.",
                "Soft studio", lambda c: ui.run("aratasi.light_preset", preset='SOFT'))
    return None


def say(text):
    """A short note above the bench, gone after a few seconds."""
    import time
    said.update(text=text, since=time.monotonic())
    ui.gone("toast")
    from . import canvas
    canvas.redraw()


said = {"text": "", "since": 0.0}


def _to_clay(context):
    obj = context.view_layer.objects.active
    if is_smooth(obj) and len(obj.data.vertices) < 2000 and not obj.modifiers and not obj.data.shape_keys:
        # Round what looks round, or its flat sides would show in the clay.
        stages.set_mode('OBJECT')
        soft = obj.modifiers.new("Round", 'SUBSURF')
        soft.levels = 2
        bpy.ops.object.modifier_apply(modifier=soft.name)
        stages.set_mode('SCULPT')
    ui.run("aratasi.sculpt_detail", action='ADD')


_declined = set()  # Invitations the person has waved away, until the program is closed.


def decline(context):
    stage = shell.stage(context)
    mesh = stages.mesh_to_work_on(context)
    _declined.add("light" if stage == 'LIGHT' else (mesh.name if mesh else stage))


def _paint_setup(context):
    size = '1024' if hardware.profile_name() == "LIGHT" else '2048'
    ui.run("aratasi.paint_setup", size=size)
    arrive(context)


# -----------------------------------------------------------------------------
# Adding things

SHAPES = (
    ("box", "Box"), ("ball", "Ball"), ("can", "Cylinder"), ("cone", "Cone"), ("ring", "Ring"),
    ("slab", "Plate"), ("words", "Text"),
)


def _unit(context):
    """A size for new things that suits what is already there."""
    subjects = lighting._subjects(context.scene, context.view_layer)
    sizes = [max(o.dimensions) for o in subjects]
    if not sizes:
        return 1.0
    size = max(sorted(sizes)[len(sizes) // 2], 0.001)
    # One, two or five of something, so that sizes read well.
    power = 10 ** math.floor(math.log10(size))
    return min((power, 2 * power, 5 * power, 10 * power), key=lambda v: abs(v - size))


def _in_the_way(eye, target, low, high):
    """Whether a box is between the eye and a place."""
    near, far = 0.0, 1.0
    for a, b, least, most in zip(eye, target, low, high):
        if abs(b - a) < 1e-9:
            if not least <= a <= most:
                return False
            continue
        one, two = sorted(((least - a) / (b - a), (most - a) / (b - a)))
        near, far = max(near, one), min(far, two)
    return near < far and near < 0.999


def _both_seen(eye, x, y, radius, boxes):
    """Whether something new here hides nothing and is not hidden, from where the person looks."""
    spot = Vector((x, y, radius * 0.2))  # Low: a flat thing is the first to be hidden.
    aside = (spot - eye).cross(Vector((0.0, 0.0, 1.0)))
    aside = aside.normalized() * radius * 0.8 if aside.length > 1e-6 else Vector((radius * 0.8, 0.0, 0.0))
    own = Vector((x - radius, y - radius, 0.0)), Vector((x + radius, y + radius, radius * 2))
    return not any(_in_the_way(eye, spot + aside * side, low, high) for low, high in boxes for side in (-1, 0, 1)) and \
        not any(_in_the_way(eye, (low + high) / 2, *own) for low, high in boxes)


def free_place(context, radius):
    """A spot on the floor beside what is there, and in sight."""
    taken, boxes = [], []
    for obj in lighting._subjects(context.scene, context.view_layer):
        low, high = world_bounds(obj)
        taken.append((low.x, high.x, low.y, high.y))
        boxes.append((low, high))
    if not taken:
        return Vector((0.0, 0.0))

    def is_free(x, y):
        return all(x + radius < a or x - radius > b or y + radius < c or y - radius > d for a, b, c, d in taken)
    space = view()
    eye = space.region_3d.view_matrix.inverted().translation if space is not None else None
    nearest = None  # The first free one, with its ring. One in sight may be a little farther, not at the other end.
    if is_free(0.0, 0.0):
        if eye is None or _both_seen(eye, 0.0, 0.0, radius, boxes):
            return Vector((0.0, 0.0))
        nearest = 0, Vector((0.0, 0.0))
    for ring in range(1, 12):
        if nearest is not None and ring > nearest[0] + 3:
            break
        for turn in range(12):
            angle = math.tau * turn / 12 - math.pi / 5
            x, y = math.cos(angle) * ring * radius * 1.3, math.sin(angle) * ring * radius * 1.3
            if is_free(x, y):
                if eye is None or _both_seen(eye, x, y, radius, boxes):
                    return Vector((x, y))
                nearest = nearest or (ring, Vector((x, y)))
    if nearest is not None:
        return nearest[1]
    return Vector((max(b for _a, b, _c, _d in taken) + radius * 1.2, 0.0))


def add_shape(context, kind):
    """Add a shape standing on the floor, beside what is there."""
    stages.set_mode('OBJECT')
    size = _unit(context)
    spot = free_place(context, size * 0.62)
    place = {"location": (spot.x, spot.y, size / 2)}
    if kind == "box":
        bpy.ops.mesh.primitive_cube_add(size=size, **place)
    elif kind == "ball":
        bpy.ops.mesh.primitive_uv_sphere_add(radius=size / 2, segments=48, ring_count=24, **place)
    elif kind == "can":
        bpy.ops.mesh.primitive_cylinder_add(radius=size / 2, depth=size, vertices=48, **place)
    elif kind == "cone":
        bpy.ops.mesh.primitive_cone_add(radius1=size / 2, depth=size, vertices=48, **place)
    elif kind == "ring":
        minor = size * 0.14
        bpy.ops.mesh.primitive_torus_add(
            major_radius=size / 2 - minor, minor_radius=minor, major_segments=64, minor_segments=20,
            location=(spot.x, spot.y, minor))
    elif kind == "slab":
        bpy.ops.mesh.primitive_cube_add(size=size, location=(spot.x, spot.y, size * 0.025))
        obj = context.view_layer.objects.active
        obj.scale.z = 0.05
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    elif kind == "words":
        bpy.ops.object.text_add(location=(spot.x, spot.y, 0.0), rotation=(math.pi / 2, 0.0, 0.0))
        data = context.view_layer.objects.active.data
        data.body = "Hello"
        data.align_x = 'CENTER'
        data.size = size * 0.5
        data.extrude = size * 0.04
    obj = context.view_layer.objects.active
    obj.name = dict(SHAPES)[kind]
    if kind in {"ball", "can", "cone", "ring"}:
        _smooth(obj, True)
    ui.undo_step("Add " + obj.name)
    if len(lighting._subjects(context.scene, context.view_layer)) == 1:
        fit(context, everything=True)
    else:
        make_visible(context, obj)
    return obj


def add_clay(context, stage='SCULPT'):
    stages.set_mode('OBJECT')
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=6, radius=0.5, location=(0.0, 0.0, 0.5))
    obj = context.view_layer.objects.active
    obj.name = "Clay"
    _smooth(obj, True)
    materials.assign(obj, materials.preset('CLAY'))
    ui.undo_step("Add clay")
    go(context, stage)
    fit(context, everything=True)


def add_lamp(context, kind):
    stages.set_mode('OBJECT')
    center, radius = lighting.scene_bounds(context.scene, context.view_layer)
    data = bpy.data.lights.new("Lamp", kind)
    obj = bpy.data.objects.new({'POINT': "Bulb", 'SPOT': "Spot", 'AREA': "Soft lamp", 'SUN': "Sun"}[kind], data)
    context.scene.collection.objects.link(obj)
    obj.location = center + Vector((1.2, -1.0, 1.6)).normalized() * radius * 2.4
    lighting._point_at(obj, center)
    data.energy = 3.0 if kind == 'SUN' else 60.0 * radius * radius
    if kind == 'AREA':
        data.size = radius
    stages.make_active(context, obj)
    ui.undo_step("Add " + obj.name)


# -----------------------------------------------------------------------------
# Changing what is selected

def world_bounds(obj):
    return motion._bounds(obj)


def largest(context, most):
    """The things that are seen, or the ``most`` largest of them where there are more."""
    def names():
        found = [(max(obj.dimensions), obj.name) for obj in context.view_layer.objects if is_thing(obj) and obj.visible_get()]
        if len(found) > most:
            found.sort(reverse=True)
        return [name for _size, name in found[:most]]
    objects = context.view_layer.objects
    return [obj for obj in map(objects.get, seldom.seldom(("largest", most), names)) if obj is not None and obj.visible_get()]


def centre(context):
    """The middle of what the scene is about, for what is drawn all the time."""
    return Vector(seldom.seldom("centre", lambda: lighting.scene_bounds(context.scene, context.view_layer)[0][:]))


def is_thing(obj):
    return obj is not None and lighting.FLOOR_TAG not in obj and obj.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}


def selected(context):
    obj = context.view_layer.objects.active
    if obj is None or not obj.select_get() or not obj.visible_get():
        return None
    return obj


def set_dimension(obj, axis, value):
    """Resize along one side, keeping what stands on the floor standing on it."""
    standing = abs(world_bounds(obj)[0].z) < 1e-4 * max(max(obj.dimensions), 1.0)
    if obj.dimensions[axis] <= 1e-9:
        return
    scale = obj.scale.copy()
    scale[axis] *= max(value, 1e-5) / obj.dimensions[axis]
    obj.scale = scale
    bpy.context.view_layer.update()
    if standing:
        obj.location.z -= world_bounds(obj)[0].z
        bpy.context.view_layer.update()


def drop(context):
    """Put the selection down on the floor, or on the land where there is some."""
    outdoors = lighting.far_off(context.scene)
    for obj in context.selected_objects:
        if obj.parent is None:
            low, high = world_bounds(obj)
            obj.location.z += (motion.ground(obj, (low.x + high.x) / 2, (low.y + high.y) / 2) if outdoors else 0.0) - low.z
    ui.undo_step("Put on the floor")


def _smooth(obj, on):
    if obj.type != 'MESH':
        return
    if on and hasattr(bpy.ops.object, "shade_auto_smooth") and obj.select_get():
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
            return
        except (AttributeError, RuntimeError):
            pass
    for polygon in obj.data.polygons:
        polygon.use_smooth = on
    obj.data.update()


def is_smooth(obj):
    return obj.type == 'MESH' and bool(obj.data.polygons) and obj.data.polygons[0].use_smooth


def toggle_smooth(context):
    obj = selected(context)
    on = not is_smooth(obj)
    for item in context.selected_objects:
        _smooth(item, on)
    ui.undo_step("Smooth look" if on else "Flat look")


def modifier(obj, kind):
    return next((m for m in obj.modifiers if m.type == kind), None)


def effect(context, kind):
    """Turn one of the friendly effects on or off: softer, mirrored, hollow, repeated, rounded."""
    obj = selected(context)
    found = modifier(obj, kind)
    if found is not None:
        obj.modifiers.remove(found)
        ui.undo_step("Remove effect")
        return
    size = max(max(obj.dimensions), 1e-4)
    names = {'SUBSURF': "Softer", 'MIRROR': "Mirrored", 'SOLIDIFY': "Hollow", 'ARRAY': "Repeated",
             'BEVEL': "Rounded edges"}
    found = obj.modifiers.new(names[kind], kind)
    if found is None:
        return
    if kind == 'SUBSURF':
        found.levels = found.render_levels = 2
    elif kind == 'SOLIDIFY':
        found.thickness = size * 0.04
        found.offset = -1.0
    elif kind == 'ARRAY':
        found.count = 3
        found.relative_offset_displace = (1.2, 0.0, 0.0)
    elif kind == 'BEVEL':
        found.width = max(min(d for d in obj.dimensions if d > 0) * 0.05, 1e-4)
        found.segments = 4
        found.harden_normals = False
        # Before anything that repeats or mirrors, so each copy has them.
        obj.modifiers.move(len(obj.modifiers) - 1, 0)
    ui.undo_step(names[kind])


def copy_selection(context):
    before = set(context.scene.objects)
    bpy.ops.object.duplicate()
    size = max((max(o.dimensions) for o in context.selected_objects), default=0.0)
    for obj in context.selected_objects:
        if obj not in before and obj.parent not in set(context.selected_objects):
            obj.location.x += size * 1.15
    ui.undo_step("Copy")


def delete_selection(context):
    bpy.ops.object.delete(use_global=False, confirm=False)
    ui.undo_step("Delete")


def set_material(context, key):
    ui.run("aratasi.material_set", preset=key)
    io.close()


# -----------------------------------------------------------------------------
# Looking around

def make_visible(context, obj):
    """Step back when something new is not in sight."""
    from bpy_extras import view3d_utils
    context.view_layer.update()
    window = shell.studio_window()
    region = next(r for r in shell.view_area(window).regions if r.type == 'WINDOW')
    low, high = world_bounds(obj)
    from . import parts
    left, bottom, width, height = parts.free_area(region.width, region.height)
    for corner in ((x, y, z) for x in (low.x, high.x) for y in (low.y, high.y) for z in (low.z, high.z)):
        at = view3d_utils.location_3d_to_region_2d(region, view().region_3d, corner)
        if at is None or not (left <= at.x <= left + width and bottom <= at.y <= bottom + height):
            fit(context, everything=True)
            return


def fit(context, *, everything=False, smooth=True):
    """Bring the selection, or everything, into the middle of the free part of the view."""
    space = view()
    if space is None:
        return
    region_3d = space.region_3d
    if region_3d.view_perspective == 'CAMERA':
        region_3d.view_perspective = 'PERSP'
        smooth = False
    context.view_layer.update()
    chosen = [o for o in context.selected_objects if o.visible_get() and o.type not in {'LIGHT', 'CAMERA'}] \
        if not everything else []
    if chosen:
        bounds = [world_bounds(o) for o in chosen]
        low = Vector([min(b[0][i] for b in bounds) for i in range(3)])
        high = Vector([max(b[1][i] for b in bounds) for i in range(3)])
        center, radius = (low + high) / 2, max((high - low).length / 2, 0.001)
    else:
        center, radius = lighting.scene_bounds(context.scene, context.view_layer)
        if not lighting._subjects(context.scene, context.view_layer) and not lighting.far_off(context.scene):
            center, radius = Vector(), 1.0
        # A little of the floor around the work.
        radius *= 1.25
    _look(center, radius, region_3d.view_rotation.copy(), smooth)


_seen = {"request": None, "about": None, "next": 0.0}


def look_again():
    """When :func:`follow_work` is due."""
    return _seen["next"]


def follow_work(context, request):
    """
    While the assistant works on ``request``: step back when it builds a house around the one who looks, and come nearer
    when it makes a ring. Only when what the scene is about has changed, so it never pulls against the person's own hand.
    """
    import time
    from bpy_extras import view3d_utils
    from . import parts
    now = time.monotonic()
    if _seen["request"] == request and now < _seen["next"]:
        return
    _seen["next"] = now + 0.7
    space = view()
    if space is None or space.region_3d.view_perspective == 'CAMERA':
        return
    scene, layer = context.scene, context.view_layer
    if not lighting._subjects(scene, layer) and not lighting.far_off(scene):
        return
    center, radius = lighting.scene_bounds(scene, layer)
    _seen["next"] = now + max(0.7, (time.monotonic() - now) * 50)
    before = _seen["about"]
    if _seen["request"] != request:
        _seen.update(request=request, about=(center, radius))
        return
    if (center - before[0]).length < 0.4 * before[1] and 0.6 < radius / before[1] < 1.4:
        return
    _seen["about"] = center, radius
    region = next(r for r in shell.view_area(shell.studio_window()).regions if r.type == 'WINDOW')
    left, bottom, width, height = parts.free_area(region.width, region.height)
    spots = [view3d_utils.location_3d_to_region_2d(region, space.region_3d, center + radius * 0.6 * Vector(way))
             for way in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    if all(at is not None and left <= at.x <= left + width and bottom <= at.y <= bottom + height for at in spots) and \
            max((a - b).length for a in spots for b in spots) > 0.15 * min(width, height):
        return
    _look(center, radius * 1.25, space.region_3d.view_rotation.copy())


def _look(center, radius, turn, smooth=True):
    from . import parts
    space = view()
    area = shell.view_area(shell.studio_window())
    region = next(r for r in area.regions if r.type == 'WINDOW')
    left, bottom, width, height = parts.free_area(region.width, region.height)
    # The width of the sensor belongs to the longer side of the view.
    longer = max(region.width, region.height)
    half_angle = math.atan(36.0 / space.lens)  # The view shows twice the sensor.
    share = min(width, height) / longer
    distance = radius / max(math.tan(half_angle) * share, 0.05) * 1.18
    # Look past the middle, so that the middle of the free part shows the work.
    per_pixel = 2 * distance * math.tan(half_angle) / longer
    aside = (left + width / 2 - region.width / 2) * per_pixel
    above = (bottom + height / 2 - region.height / 2) * per_pixel
    _glide(center - turn @ Vector((aside, above, 0.0)), turn, distance, smooth)


def see_movement(context):
    """Turn no further than needed to have everything that moves in view, wherever it goes."""
    from bpy_extras import view3d_utils
    from . import parts
    space = view()
    if space.region_3d.view_perspective == 'CAMERA':
        return
    scene, now = context.scene, context.scene.frame_current
    moving = [o for o in context.view_layer.objects if is_thing(o) and o.visible_get() and motion.pose_frames(o)][:20]
    corners = []
    for frame in sorted({f for o in moving for f in motion.pose_frames(o)})[:40]:
        scene.frame_set(frame)
        for obj in moving:
            corners += world_bounds(obj)
    scene.frame_set(now)
    if not corners:
        return
    low = Vector([min(c[i] for c in corners) for i in range(3)])
    high = Vector([max(c[i] for c in corners) for i in range(3)])
    region = next(r for r in shell.view_area(shell.studio_window()).regions if r.type == 'WINDOW')
    left, bottom, width, height = parts.free_area(region.width, region.height)
    for index in range(8):
        corner = Vector([(low, high)[index >> axis & 1][axis] for axis in range(3)])
        at = view3d_utils.location_3d_to_region_2d(region, space.region_3d, corner)
        if at is None or not (left <= at.x <= left + width and bottom <= at.y <= bottom + height):
            _look((low + high) / 2, max((high - low).length / 2, 0.001) * 1.1, space.region_3d.view_rotation.copy(), False)
            return


_gliding = {"goal": None}


def _glide(place, turn, distance, smooth=True):
    """Move the view there in a quarter of a second, so that it is clear where it went."""
    import time
    region_3d = view().region_3d
    if not smooth or look.reduced_motion():
        _gliding["goal"] = None
        region_3d.view_location, region_3d.view_rotation, region_3d.view_distance = place, turn, distance
        return
    start = region_3d.view_location.copy(), region_3d.view_rotation.copy(), region_3d.view_distance, time.monotonic()
    goal = _gliding["goal"] = (place, turn, distance)

    def step():
        if _gliding["goal"] is not goal or view() is None:
            return None  # Something newer, or the scene is no longer in front.
        t = min((time.monotonic() - start[3]) / 0.28, 1.0)
        t = 1.0 - (1.0 - t) ** 3
        region_3d = view().region_3d
        region_3d.view_location = start[0].lerp(place, t)
        region_3d.view_rotation = start[1].slerp(turn, t)
        region_3d.view_distance = start[2] * (distance / max(start[2], 1e-9)) ** t
        return 1 / 60 if t < 1.0 else None
    bpy.app.timers.register(step, first_interval=0.0)


def settle(context):
    """The first view on a project."""
    from mathutils import Euler
    context.view_layer.update()
    center, radius = lighting.scene_bounds(context.scene, context.view_layer)
    if not lighting._subjects(context.scene, context.view_layer):
        center, radius = Vector(), 1.3
    view().region_3d.view_perspective = 'PERSP'
    _look(center, radius, Euler((math.radians(66), 0.0, math.radians(32))).to_quaternion(), smooth=False)


def ui_fit(context, everything=False):
    shell.later(lambda: fit(bpy.context, everything=everything), 0.03)


def look_from(context, side):
    """Turn the view to a side: FRONT, SIDE, TOP, or CORNER for the usual three-quarter view."""
    from mathutils import Euler
    region_3d = view().region_3d
    if side == 'CAMERA':
        if context.scene.camera is None:
            lighting.add_framing_camera(context)
        if region_3d.view_perspective == 'CAMERA':
            region_3d.view_perspective = 'PERSP'
        else:
            region_3d.view_perspective = 'CAMERA'
            later_fit_camera()
        return
    angles = {
        'FRONT': (math.pi / 2, 0.0, 0.0), 'SIDE': (math.pi / 2, 0.0, math.pi / 2), 'TOP': (0.0, 0.0, 0.0),
        'CORNER': (math.radians(66), 0.0, math.radians(32))}[side]
    region_3d.view_perspective = 'PERSP'
    center, radius = lighting.scene_bounds(context.scene, context.view_layer)
    chosen = selected(context)
    if chosen is not None and is_thing(chosen):
        low, high = world_bounds(chosen)
        center, radius = (low + high) / 2, max((high - low).length / 2, 0.001)
    _look(center, radius * 1.15, Euler(angles).to_quaternion())


# -----------------------------------------------------------------------------
# Lengths, the way people say them

def show_length(value):
    """Metres as words: 45 cm, 1.2 m, 8 mm."""
    unit = bpy.context.scene.unit_settings
    if unit.system == 'IMPERIAL':
        inches = value / 0.0254
        return "{:g} ft".format(round(inches / 12, 2)) if abs(inches) >= 36 else "{:g} in".format(round(inches, 2))
    size = abs(value)
    if size >= 1.0 or size == 0.0:
        return "{:g} m".format(round(value, 2))
    if size >= 0.01:
        return "{:g} cm".format(round(value * 100, 1))
    return "{:g} mm".format(round(value * 1000, 2))


def length_reader(value):
    """Reads a length back. A bare number means the unit that is showing."""
    shown = show_length(value).split(" ")[-1]
    system = 'IMPERIAL' if bpy.context.scene.unit_settings.system == 'IMPERIAL' else 'METRIC'

    def read(text):
        text = text.strip().replace(",", ".")
        try:
            float(text)
            text += " " + shown
        except ValueError:
            pass
        return bpy.utils.units.to_value(system, 'LENGTH', text)
    return read


# -----------------------------------------------------------------------------
# Time

def seconds(scene, frame):
    return (frame - scene.frame_start) / (scene.render.fps / scene.render.fps_base)


def poses(context):
    obj = selected(context) or context.view_layer.objects.active
    return obj, (motion.pose_frames(obj) if obj is not None else [])


def move_pose(obj, start, target):
    """Move the pose saved at one frame to another."""
    if start == target:
        return
    for curve in motion.fcurves(obj):
        for point in curve.keyframe_points:
            if round(point.co.x) == start:
                offset = target - point.co.x
                point.co.x = target
                point.handle_left.x += offset
                point.handle_right.x += offset
        curve.update()


def delete_pose(obj, frame):
    for curve in motion.fcurves(obj):
        for point in [p for p in curve.keyframe_points if round(p.co.x) == frame][::-1]:
            curve.keyframe_points.remove(point)
        curve.update()
    ui.undo_step("Remove pose")
