# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Saved poses (keyframes) and the three ways of moving between them."""

from bpy_extras import anim_utils

STYLES = (
    ('STEADY', "Steady", "The same speed all the way"),
    ('SMOOTH', "Smooth", "Start and stop gently"),
    ('BOUNCY', "Bouncy", "Arrive with a bounce"),
)

_INTERPOLATION = {'STEADY': ('LINEAR', 'AUTO'), 'SMOOTH': ('BEZIER', 'AUTO'), 'BOUNCY': ('BOUNCE', 'EASE_OUT')}


def fcurves(obj):
    animation = obj.animation_data
    if animation is None or animation.action is None or animation.action_slot is None:
        return []
    bag = anim_utils.action_get_channelbag_for_slot(animation.action, animation.action_slot)
    return [] if bag is None else list(bag.fcurves)


def pose_frames(obj):
    """The frames at which a pose is saved."""
    return sorted({round(point.co.x) for curve in fcurves(obj) for point in curve.keyframe_points})


def save_pose(obj, frame):
    paths = ["location", "scale"]
    paths.append({
        'QUATERNION': "rotation_quaternion",
        'AXIS_ANGLE': "rotation_axis_angle",
    }.get(obj.rotation_mode, "rotation_euler"))
    for path in paths:
        obj.keyframe_insert(path, frame=frame)


def set_style(obj, style):
    interpolation, easing = _INTERPOLATION[style]
    for curve in fcurves(obj):
        for point in curve.keyframe_points:
            point.interpolation = interpolation
            point.easing = easing
        curve.update()
