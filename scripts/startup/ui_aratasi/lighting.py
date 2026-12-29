# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Ready-made light setups and a camera that frames the scene."""

import math

import bpy
from mathutils import Vector

from . import motion

_TAG = "aratasi_light"  # Custom property on lights we made: their energy at 100%.

PRESETS = (
    ('SOFT', "Soft studio", "Three soft lamps, even and flattering"),
    ('WINDOW', "By a window", "Daylight from one side"),
    ('EVENING', "Evening", "A low warm sun and a blue sky"),
)


FLOOR_TAG = "aratasi_floor"

# Where the camera of a new file stands.
_STARTING_CAMERA = (Vector((7.3589, -6.9258, 4.9583)), (1.10933, 0.814928))


def is_starting_camera(camera):
    """The camera a new file comes with, not moved yet."""
    if camera is None:
        return False
    location, (tilt, turn) = _STARTING_CAMERA
    return ((camera.location - location).length < 0.001 and
            abs(camera.rotation_euler.x - tilt) < 0.001 and abs(camera.rotation_euler.z - turn) < 0.001)


AROUND = "aratasi_around"  # On what surrounds a scene and fills it, such as rain or a sky: it is not what a picture is about.


def _subjects(scene, view_layer):
    """The visible things worth looking at: a wide floor under them does not count."""
    objects = [
        o for o in scene.objects
        if o.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'} and o.visible_get(view_layer=view_layer)
        and FLOOR_TAG not in o and AROUND not in o
    ]

    def flat(obj):
        sides = sorted(obj.dimensions)
        return sides[0] <= sides[2] * 0.03

    solid = [o for o in objects if not flat(o)]
    if solid:
        largest = max(max(o.dimensions) for o in solid)
        objects = [o for o in objects if not flat(o) or max(o.dimensions) <= largest * 2]
    return objects


def scene_bounds(scene, view_layer):
    """Centre and radius of what the scene is about."""
    low = Vector((1e30,) * 3)
    high = Vector((-1e30,) * 3)
    for obj in _subjects(scene, view_layer):
        lowest, highest = motion._bounds(obj)
        low, high = Vector(map(min, low, lowest)), Vector(map(max, high, highest))
    if low.x > high.x:
        land = next((o for o in scene.objects if o.get(AROUND) == "LAND" and o.visible_get(view_layer=view_layer)), None)
        if land is not None:  # Nothing stands on it yet: the picture is of the land.
            low, high = motion._bounds(land)
            return (low + high) / 2, (high - low).xy.length / 5
        return Vector((0.0, 0.0, 0.0)), 1.5
    radius = (high - low).length / 2
    return (low + high) / 2, radius if radius > 1e-6 else 0.1


def surround(scene, obj, what):
    """Count a thing as surroundings, and keep it with the others of its kind out of the way of what the scene is about."""
    obj[AROUND] = what
    name = "Surroundings"
    kept = next((c for c in scene.collection.children if c.name.split(".")[0] == name), None)
    if kept is None:
        kept = bpy.data.collections.new(name)
        scene.collection.children.link(kept)
    for collection in list(obj.users_collection):
        if collection != kept:
            collection.objects.unlink(obj)
    if obj.name not in kept.objects:
        kept.objects.link(obj)


def ours(obj):
    """Whether this is a lamp of one of the presets. In files from before, a lamp that flickers has a word there: it is not."""
    return obj.type == 'LIGHT' and isinstance(obj.get(_TAG), (int, float))


def preset_in_use(scene):
    """Whether one of the ready lights is on. Under a sky of its own, a scene has none of them."""
    return any(ours(o) for o in scene.objects) and not (
        scene.world is not None and "aratasi_sky" in scene.world)


def far_off(scene):
    """How far the land around a scene goes, or 0."""
    return max((max(o.dimensions) for o in scene.objects if o.get(AROUND) in {"LAND", "FAR LAND"}), default=0.0)


def _nearest(obj, eye, view_layer):
    """How far it is to the surface of something the camera is within, such as a room, or None where that is not to be found out quickly."""
    low, high = motion._bounds(obj)
    if obj.type != 'MESH' or not all(l < e < h for l, e, h in zip(low, eye, high)) or len(obj.data.polygons) > 200_000:
        return None
    if abs(obj.matrix_world.determinant()) < 1e-30:
        return None
    try:
        found, place, _normal, _index = obj.evaluated_get(view_layer.depsgraph).closest_point_on_mesh(obj.matrix_world.inverted() @ eye)
    except RuntimeError:  # It has no faces.
        return None
    return (obj.matrix_world @ place - eye).length if found else None


def see_all(scene, view_layer):
    """
    Make the scene camera show what is near and what is far. A new one shows only what is between 0.1 and 1000 metres
    away: nothing of a ring held up to it, and nothing of a town.
    """
    camera = scene.camera
    if camera is None or camera.type != 'CAMERA':
        return
    view_layer.update()
    eye = camera.matrix_world.translation
    near, far = 1e30, 0.0
    for obj in scene.objects:
        if obj.type not in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META', 'CURVES', 'GREASEPENCIL'} or not obj.visible_get(view_layer=view_layer):
            continue
        low, high = motion._bounds(obj)
        near = min(near, _nearest(obj, eye, view_layer) or Vector([max(l - e, 0.0, e - h) for l, e, h in zip(low, eye, high)]).length)
        far = max(far, Vector([max(abs(l - e), abs(h - e)) for l, e, h in zip(low, eye, high)]).length)
    if not far:
        return
    # As far off as it can be, but before the first thing: over a great depth, a near start makes surfaces flicker.
    start = min(max(near * 0.3, far * 1e-5), 0.1 if far < 1000 else near * 0.3 + far * 1e-5)
    data = camera.data
    if data.clip_start > start or far * 1.2 > data.clip_end or data.clip_end > 1e5 * data.clip_start and far > 1000:
        data.clip_start, data.clip_end = start, max(far * 1.5, min(1000.0, start * 1e6))


def _point_at(obj, target):
    obj.rotation_mode = 'XYZ'
    obj.rotation_euler = (target - obj.location).to_track_quat('-Z', 'Y').to_euler()


def add_framing_camera(context, direction=(1.0, -1.35, 0.75), bounds=None):
    """
    Point the scene camera (made if needed) so that everything is in the picture.
    ``bounds`` is a ``(centre, radius)`` to frame instead of what is there now.
    """
    scene = context.scene
    center, radius = bounds or scene_bounds(scene, context.view_layer)
    camera = scene.camera
    if camera is None:
        data = bpy.data.cameras.new("Camera")
        data.lens = 50.0
        camera = bpy.data.objects.new("Camera", data)
        scene.collection.objects.link(camera)
        scene.camera = camera
    data = camera.data
    # The narrower of the two angles has to fit the sphere around the scene.
    ratio = scene.render.resolution_x / max(scene.render.resolution_y, 1)
    horizontal = data.angle
    vertical = 2 * math.atan(math.tan(horizontal / 2) / max(ratio, 1e-3))
    angle = min(horizontal, vertical)
    distance = radius / math.sin(angle / 2) * 1.05
    camera.location = center + Vector(direction).normalized() * distance
    _point_at(camera, center)
    see_all(scene, context.view_layer)
    return camera


BACKDROP = "Backdrop only seen"  # Nodes of a world that is bright without giving light.


def _ensure_world(scene):
    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("World")
        scene.world = world
    if world.node_tree is None:
        world.use_nodes = True
    tree = world.node_tree
    background = next((n for n in tree.nodes if n.type == 'BACKGROUND'), None)
    if background is None:
        background = tree.nodes.new("ShaderNodeBackground")
        output = next((n for n in tree.nodes if n.type == 'OUTPUT_WORLD'), None)
        if output is None:
            output = tree.nodes.new("ShaderNodeOutputWorld")
        tree.links.new(background.outputs[0], output.inputs["Surface"])
    for node in [n for n in tree.nodes if n.name.startswith(BACKDROP)]:
        tree.nodes.remove(node)
    return world, background


def _remove_our_lights(scene):
    for obj in [o for o in scene.objects if ours(o)]:
        data = obj.data
        bpy.data.objects.remove(obj)
        if not data.users:
            bpy.data.lights.remove(data)


def _add_light(scene, name, kind, energy, color, position, target, size=None):
    data = bpy.data.lights.new(name, kind)
    data.energy = energy
    data.color = color
    obj = bpy.data.objects.new(name, data)
    scene.collection.objects.link(obj)
    obj.location = position
    _point_at(obj, target)
    obj[_TAG] = energy
    if size is not None:
        if kind == 'AREA':
            data.size = size
            obj[_TAG + "_size"] = size
        elif kind == 'SUN':
            data.angle = size
            obj[_TAG + "_size"] = size
    return obj


def apply_preset(context, preset, *, replace_existing=True):
    """Put one of :data:`PRESETS` in the scene and apply brightness and softness."""
    scene = context.scene
    center, radius = scene_bounds(scene, context.view_layer)
    radius = max(radius, 0.5)
    if replace_existing:
        _remove_our_lights(scene)
    from . import sky
    sky.clear(scene)
    world, background = _ensure_world(scene)

    def at(x, y, z):
        return center + Vector((x, y, z)).normalized() * radius * 3.0

    # Area light power falls off with distance squared.
    power = 45.0 * radius * radius

    if preset == 'WINDOW':
        _add_light(scene, "Window", 'AREA', power * 3.2, (1.0, 0.96, 0.9), at(-1.6, -0.3, 0.7), center, radius * 1.8)
        _add_light(scene, "Room bounce", 'AREA', power * 0.5, (0.8, 0.86, 1.0), at(1.2, -1.0, 0.4), center,
                   radius * 3.0)
        world_color, strength = (0.55, 0.62, 0.72), 0.35
    elif preset == 'EVENING':
        _add_light(scene, "Evening sun", 'SUN', 3.0, (1.0, 0.55, 0.25), at(1.4, -0.8, 0.35), center,
                   math.radians(1.5))
        _add_light(scene, "Sky fill", 'AREA', power * 0.35, (0.45, 0.55, 1.0), at(-1.0, -0.4, 1.0), center,
                   radius * 3.0)
        world_color, strength = (0.12, 0.17, 0.35), 0.5
    else:
        _add_light(scene, "Key light", 'AREA', power * 2.2, (1.0, 0.97, 0.93), at(0.9, -1.0, 1.0), center, radius * 1.5)
        _add_light(scene, "Fill light", 'AREA', power * 0.8, (0.9, 0.93, 1.0), at(-1.3, -0.7, 0.4), center,
                   radius * 2.5)
        _add_light(scene, "Rim light", 'AREA', power * 1.4, (1.0, 1.0, 1.0), at(-0.2, 1.2, 0.9), center, radius)
        world_color, strength = (0.45, 0.45, 0.45), 0.3

    background.inputs["Color"].default_value = (*world_color, 1.0)
    background.inputs["Strength"].default_value = strength
    world.color = world_color

    settings = getattr(scene, "aratasi", None)
    if settings is not None:
        adjust(scene, settings.brightness, settings.softness)


def adjust(scene, brightness, softness):
    """
    ``brightness`` and ``softness`` are percentages; 100 and 50 are the preset as designed.
    """
    for obj in scene.objects:
        if not ours(obj):
            continue
        obj.data.energy = obj[_TAG] * brightness / 100.0
        base = obj.get(_TAG + "_size")
        if base is None:
            continue
        factor = 0.2 + softness / 100.0 * 1.6
        if obj.data.type == 'AREA':
            obj.data.size = base * factor
        elif obj.data.type == 'SUN':
            obj.data.angle = min(base * factor * factor * 4, math.radians(30))
