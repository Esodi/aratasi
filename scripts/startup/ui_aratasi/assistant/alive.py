# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The small movements that tell a living being from a doll: it blinks, looks about, breathes, shifts its weight, shows what
it feels, sweats, weeps, blushes, and its hair swings. And the wind that moves plants and hair.

What a figure does as a whole is told step by step with ``act``. The small movements lie over that like a second layer.
Before the story goes on they are lifted off, and laid on again afterwards, over all of it.
"""

import json
import math

import bpy
import numpy as np
from mathutils import Quaternion, Vector

from .. import stages
from . import acting, breeze, face, mouth, skeleton, wet
from .base import ToolError, find, one_line, rounded, vector

KINDS = ('ALIVE', 'BLINK', 'GAZE', 'EXPRESSION', 'HAIR', 'SWEAT', 'TEARS', 'BLUSH', 'WIND')
_IDLE, _PLAIN, _MARK, _POSE = "aratasi_idle", "aratasi_plain", "aratasi_plain_mark", "aratasi_plain_pose"  # On the skeleton: the second layer.
_FILM = "aratasi_small_motion"  # On the scene: something small moves, up to this frame.
_SWUNG = "aratasi_swing"  # On hair: from when on it swings.
_OF_FACE = ("eyebrows", "lashes", "stubble")


def _rate():
    render = bpy.context.scene.render
    return render.fps / render.fps_base


def _moves(scene):
    return _FILM in scene or any(o.animation_data is not None and o.animation_data.action is not None for o in scene.objects)


# -----------------------------------------------------------------------------
# The second layer

def _mark(action):
    """A number that changes when somebody changes the saved movement."""
    total = 0.0
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    if len(curve.keyframe_points) and not skeleton.on_face(acting._bone_of(curve)):
                        values = np.empty(len(curve.keyframe_points) * 2, np.float32)
                        curve.keyframe_points.foreach_get("co", values)
                        total += float(np.abs(values.astype(float)).sum())
    return round(total, 2)


def _put_on(rig, action):
    animation = rig.animation_data_create()
    before = animation.action_slot.identifier if animation.action_slot is not None else ""
    animation.action = action
    if action is not None and len(action.slots):
        animation.action_slot = next((slot for slot in action.slots if slot.identifier == before), action.slots[0])


def lift(rig):
    """Take breathing and shifting off a figure, so that its story can go on from where that ended."""
    if rig is None or _PLAIN not in rig:
        return
    plain, now = rig[_PLAIN], rig.animation_data.action if rig.animation_data is not None else None
    if now is not None and isinstance(plain, bpy.types.Action) and _mark(now) == rig.get(_MARK):
        _put_on(rig, plain)
        # What the story does not move goes back to how it was held; else the breathing would stay in it and add up.
        for bone, (channel, value) in json.loads(rig.get(_POSE, "{}")).items():
            if bone in rig.pose.bones:
                setattr(rig.pose.bones[bone], channel, value)
        bpy.context.scene.frame_set(bpy.context.scene.frame_current)
        if not now.users or now.users == int(now.use_fake_user):
            bpy.data.actions.remove(now)
    # Else somebody changed it by hand. Then all of it is the story from now on.
    del rig[_PLAIN]
    rig.pop(_POSE, None)
    if rig.animation_data is not None and rig.animation_data.action is None:
        skeleton.relax(rig)
    bpy.context.view_layer.update()


def _slow(seconds, seed, pace):
    """Something that drifts between -1 and 1 without ever repeating soon."""
    chance = np.random.default_rng(seed)
    parts = [(0.55, pace), (0.3, pace * 1.71), (0.15, pace * 3.13)]
    return sum(share * np.sin(math.tau * p * seconds + float(chance.uniform(0, math.tau))) for share, p in parts)


def _breathe(rig, first, last, strength, seed):
    """Breathing, small shifts of the weight, a head and hands that are never quite still."""
    rate = _rate()
    animation = rig.animation_data
    plain = animation.action if animation is not None else None
    if plain is None:
        rig.pose.bones["chest"].keyframe_insert("rotation_quaternion", frame=first)
        plain = rig.animation_data.action
    frames = np.arange(first, last + 1)
    seconds = (frames - first) / rate
    comes = acting._smooth(seconds / 0.7) * acting._smooth((seconds[-1] - seconds) / 0.7) if last < bpy.context.scene.frame_end else acting._smooth(seconds / 0.7)
    breath = (1 - np.cos(math.tau * (seconds / 3.9 + 0.06 * _slow(seconds, seed + 1, 0.05)))) / 2 * comes * strength
    drift = [_slow(seconds, seed + 2 + i, pace) * comes * strength for i, pace in enumerate((0.09, 0.12, 0.07, 0.15, 0.1, 0.11, 0.13, 0.06))]
    turns = {"chest": (-1.9 * breath, 0.7 * drift[0], 0), "spine": (-0.9 * breath, -0.7 * drift[7], 0.5 * drift[1]), "neck": (1.6 * breath + 0.9 * drift[2], 0.6 * drift[3], 1.2 * drift[4]),
             "head": (1.1 * drift[5], 1.2 * drift[3], 2.0 * drift[4]),
             "upper arm.L": (1.2 * breath + 0.7 * drift[1], 0, 0), "upper arm.R": (1.2 * breath + 0.7 * drift[6], 0, 0),
             "forearm.L": (1.2 * drift[6], 0, 0), "forearm.R": (1.2 * drift[0], 0, 0), "fingers.L": (4 * drift[2], 0, 0), "fingers.R": (4 * drift[5], 0, 0)}
    rows = {}
    for bone, (forward, side, twist) in turns.items():
        base = acting._sample(rig, bone, "rotation_quaternion", frames)
        many = [np.broadcast_to(np.asarray(v, float), len(frames)) for v in (forward, side, twist)]
        rows[bone] = [(Quaternion(b) @ skeleton.turn(rig, bone, float(f), float(s), float(t)))[:] for b, f, s, t in zip(base, *many)]
    # Who stands still shifts the weight from foot to foot; the feet stay where they are.
    hips = acting._sample(rig, "hips", "location", frames)
    feet = [acting._sample(rig, "step." + side, "location", frames) for side in acting.SIDES]
    k = rig["aratasi_height"] / 1.8
    still = np.maximum.reduce([np.linalg.norm(np.gradient(table, axis=0), axis=1) if len(frames) > 1 else np.zeros(1) for table in (hips, *feet)]) < 0.0004 * k
    stands = acting.Figure(rig, first).upright and still.mean() > 0.2
    if stands:
        wide = max(int(0.6 * rate), 1)
        calm = np.convolve(np.pad(still.astype(float), wide, mode="edge"), np.ones(2 * wide + 1) / (2 * wide + 1), mode="valid")
        calm = acting._smooth((calm - 0.55) / 0.45)
        aside = 0.012 * k * drift[7] * calm
        into = np.array(rig.data.bones["hips"].matrix_local.to_3x3())
        hips = hips + np.stack([aside, 0.004 * k * drift[1] * calm, -np.abs(aside) * 0.12 - 0.0012 * k * calm], axis=1) @ into
    moved = {acting._bone_of(curve) for curve in acting._bag(rig).fcurves}
    held = {bone: ("rotation_quaternion", rig.pose.bones[bone].rotation_quaternion[:]) for bone in rows if bone not in moved}
    if stands and "hips" not in moved:
        held["hips"] = ("location", rig.pose.bones["hips"].location[:])
    rig[_POSE] = json.dumps(held)
    layer = plain.copy()
    layer.name = "{:s} alive".format(plain.name)
    rig[_PLAIN] = plain
    _put_on(rig, layer)
    for bone, table in rows.items():
        acting._save(rig, bone, "rotation_quaternion", frames, table)
    if stands:
        acting._save(rig, "hips", "location", frames, hips)
    rig[_MARK] = _mark(layer)
    return stands


def settle(rig):
    """Lay the small movements on again, over the story as it is now."""
    if rig is None:
        return
    scene = bpy.context.scene
    if _IDLE in rig and _PLAIN not in rig:
        idle = json.loads(rig[_IDLE])
        if scene.frame_end > idle["until"]:
            kept = json.loads(rig[face.TAG])
            kept["blinks"] += _blinks(idle["until"] + 1, scene.frame_end, idle["seed"] + scene.frame_end)
            rig[face.TAG] = json.dumps(kept)
            idle["until"] = scene.frame_end
            rig[_IDLE] = json.dumps(idle)
        _breathe(rig, idle["first"], idle["until"], idle["strength"], idle["seed"])
    if face.TAG in rig:
        kept = json.loads(rig[face.TAG])
        if kept["faces"] or kept["blinks"] or kept["looks"]:
            face.rebuild(rig, kept, max(scene.frame_end, scene.frame_start + 1))
    for hair in [o for o in rig.children_recursive if o.type == 'CURVES' and _SWUNG in o]:
        breeze.swing(hair, int(hair[_SWUNG]), max(scene.frame_end, int(hair[_SWUNG]) + 1))
    bpy.context.view_layer.update()


def _watched(names):
    """Eyes that follow one of these things go along with its new way."""
    scene = bpy.context.scene
    for rig in [o for o in scene.objects if o.type == 'ARMATURE' and face.TAG in o]:
        kept = json.loads(rig[face.TAG])
        if any(look[1] == "THING" and look[2] in names for look in kept["looks"]):
            face.rebuild(rig, kept, max(scene.frame_end, scene.frame_start + 1))


def with_layers(tool):
    """For tools that go on with the story of a figure, or move what hair grows on or what somebody looks at."""
    def run(args):
        name = args.get("name")
        obj = bpy.context.scene.objects.get(name) if isinstance(name, str) else None
        rig = skeleton.of(obj)
        lift(rig)
        try:
            with skeleton.lightly(rig):
                said = tool(args)
        finally:
            obj = bpy.context.scene.objects.get(name) if isinstance(name, str) else None
            rig = skeleton.of(obj)
            if rig is not None:
                settle(rig)
            elif obj is not None:
                for hair in [o for o in obj.children_recursive if o.type == 'CURVES' and _SWUNG in o]:
                    breeze.swing(hair, int(hair[_SWUNG]), max(bpy.context.scene.frame_end, int(hair[_SWUNG]) + 1))
            seen = obj if obj is not None else bpy.context.scene.camera  # set_camera has no name, and people look into cameras.
            if seen is not None:
                _watched({seen.name, *(o.name for o in seen.children_recursive)} - ({o.name for o in rig.children_recursive} if rig is not None else set()))
        return said
    return run


# -----------------------------------------------------------------------------
# The tool

def _window(args, seconds=None):
    """From which frame to which, and how the film grows for it."""
    scene, rate = bpy.context.scene, _rate()
    first = int(args.get("first_frame", scene.frame_start))
    if "seconds" in args:
        if not 0 < args["seconds"] <= 900:  # Without an end, the film grows past what memory and patience hold.
            raise ToolError("seconds has to be more than 0 and at most 900")
        last = first + int(round(args["seconds"] * rate))
    elif seconds is not None:
        last = first + int(round(seconds * rate))
    elif _moves(scene) and scene.frame_end > first + rate / 2:
        last = scene.frame_end
    else:
        last = first + int(round(5 * rate))
    return first, max(last, first + 1)


def _film(first, last):
    scene = bpy.context.scene
    others = _moves(scene)
    scene.frame_start = min(scene.frame_start, first)
    scene.frame_end = max(last, scene.frame_end) if others else last
    scene[_FILM] = last  # Drops, a blush and the wind move without being saved at any thing.


def _blinks(first, last, seed):
    """Somebody at rest blinks about every four seconds, but never in step, and now and then twice."""
    chance, rate = np.random.default_rng(int(seed)), _rate()
    at, found = first + rate * float(chance.uniform(0.5, 1.6)), []
    while at < last - 0.25 * rate:
        found.append([int(round(at)), "BOTH", 1.0])
        if chance.random() < 0.14 and at + 0.5 * rate < last - 0.25 * rate:
            found.append([int(round(at + 0.42 * rate)), "BOTH", 0.9])
        at += rate * float(np.clip(chance.gamma(4.0, 0.95), 1.4, 7.5))
    return found


def _close_up(rig, figure, near):
    """Where a camera sees the face well: ready to be used."""
    if rig is None:
        return ""
    bpy.context.view_layer.update()
    turned = rig.matrix_world @ rig.pose.bones["head"].matrix @ rig.data.bones["head"].matrix_local.inverted()
    scale = float(figure.get("aratasi_scale", 1.0))
    middle = turned @ (Vector((0, -0.075, 1.625)) * scale)
    ahead = (turned.to_3x3() @ Vector((0, -1, 0))).normalized()
    place = middle + ahead * near + Vector((0, 0, 0.02))
    return " It is small: it is seen when the face fills the picture, such as set_camera with location {!s}, look_at {!s} and lens 85.".format(rounded(place), rounded(middle))


def _figure(args):
    if not args.get("name"):
        raise ToolError("give name, the figure from add_person")
    thing = find(args["name"])
    stages.set_mode('OBJECT')
    rig = skeleton.of(thing)
    figure = skeleton.body(rig) if rig is not None else thing if skeleton.LANDMARKS in thing else thing.parent if thing.parent is not None and skeleton.LANDMARKS in thing.parent else None
    if figure is None:
        raise ToolError("{:s} has no face or skin that is known: this needs a figure made with add_person. Hair on other things can swing (kind HAIR), and plants "
                        "move in the WIND".format(one_line(thing.name)))
    rig, tied = skeleton.give(figure)
    return figure, rig, [tied] if tied else []


def _hair_of(thing):
    rig = skeleton.of(thing)
    if thing.type == 'CURVES':
        return [thing]
    family = {*thing.children_recursive, *(rig.children_recursive if rig is not None else ())}
    return sorted((o for o in family if o.type == 'CURVES' and wet.DROPS not in o.modifiers and not o.name.lower().endswith(_OF_FACE)), key=lambda o: o.name)


def _let_swing(thing, first, last, *, must):
    said, long_enough = [], []
    for hair in _hair_of(thing):
        if breeze._long(hair)[0] >= breeze._SHORT:
            long_enough.append(hair)
    if not long_enough:
        if must:
            raise ToolError("{:s} has no hair of 12 mm or more that could swing. Let it grow first: add_hair with kind SCALP and length 0.25, for example".format(one_line(thing.name)))
        return ""
    for hair in long_enough:
        lean, long_ = breeze.swing(hair, first, last)
        hair[_SWUNG] = first
        said.append("{:s}, {:.2g} m long, leans up to {:.0f} degrees from how it hangs".format(one_line(hair.name), long_, lean))
    return "; ".join(said)


def _wind(args):
    scene = bpy.context.scene
    if "wind" not in args and args.get("strength") != 0:
        raise ToolError("give wind, [x, y, z] in metres a second: a breeze is 2, wind that moves branches 6, a storm 20")
    wind = vector(args["wind"], "wind") if "wind" in args else Vector((0, 0, 0))
    if wind.length > 60:
        raise ToolError("no wind on earth is stronger than 60 m/s near the ground")
    stages.set_mode('OBJECT')
    only = find(args["name"]) if args.get("name") else None
    things = [row for row in breeze.plants(scene) if only is None or row[0] == only]
    if only is not None and not things and not _hair_of(only):
        raise ToolError("{:s} neither is a plant from grow nor has hair. For cloth and flags call simulate with kind CLOTH and wind".format(one_line(only.name)))
    if only is None:
        scene[breeze.AIR] = list(wind)
    first, last = _window(args)
    if _moves(scene):
        first, last = scene.frame_start, scene.frame_end
    _film(first, last)
    lean, moved = breeze.blow(things, wind)
    hairs = []
    for thing in ([only] if only is not None else scene.objects):
        for hair in _hair_of(thing) if thing.type != 'CURVES' or thing == only else ():
            if hair not in hairs and breeze._long(hair)[0] >= breeze._SHORT:
                hairs.append(hair)
                breeze.swing(hair, first, last, wind)
                hair[_SWUNG] = first
    if not moved and not hairs and wind.length:
        return "a wind of {:.3g} m/s blows, but nothing here gives way to it yet. Hair that is told to swing, and plants, do so when WIND is called again after they are there".format(wind.length)
    if not wind.length:
        return "the air is still again"
    parts = ["{:s} sway{:s}, the most yielding ones by about {:.2g} degrees".format("1 plant" if moved == 1 else "{:d} plants and groups of plants".format(moved), "s" if moved == 1 else "", lean)] if moved else []
    parts += ["the hair {:s} blows".format(", ".join(one_line(h.name) for h in hairs))] if hairs else []
    return "a wind of {:.3g} m/s blows: {:s}. It comes in gusts, at every frame of the film. Cloth and smoke have their own wind in simulate".format(wind.length, " and ".join(parts))


def small_motion(args):
    """The tool ``small_motion``."""
    kind, scene, rate = args["kind"], bpy.context.scene, _rate()
    strength = float(args.get("strength", 60 if kind in {'SWEAT', 'TEARS', 'BLUSH'} else 100)) / 100
    if not 0 <= strength <= 1.5:
        raise ToolError("strength is in percent, from 0 (take it away) to 150")
    for key, low, high in (("seconds", 0.1, 900), ("times", 1, 400)):
        if key in args and not low <= args[key] <= high:
            raise ToolError("{:s} has to be from {:g} to {:g}".format(key, low, high))
    seed = int(args.get("seed", 1))
    if kind == 'WIND':
        return _wind(args)
    if kind == 'HAIR' and skeleton.of(find(args.get("name") or "")) is None and skeleton.LANDMARKS not in find(args["name"]):
        thing = find(args["name"])
        stages.set_mode('OBJECT')
        first, last = _window(args)
        if strength == 0:
            for hair in _hair_of(thing):
                breeze.still(hair)
                hair.pop(_SWUNG, None)
            return "the hair of {:s} is still".format(one_line(thing.name))
        said = _let_swing(thing, first, last, must=True)
        _film(first, last)
        return "{:s}, from frame {:d} to {:d}".format(said, first, last)
    figure, rig, said = _figure(args)
    name = one_line(figure.name)

    if strength == 0:
        return _away(figure, rig, kind, name)
    note = ""
    if kind == 'ALIVE':
        first, last = _window(args)
        _film(first, last)
        lift(rig)
        kept = face.give(rig)
        kept["blinks"] = [b for b in kept["blinks"] if not first <= b[0] <= last] + _blinks(first, last, seed)
        if not any(look[0] <= last for look in kept["looks"]):
            kept["looks"].append([first, "WANDER", None, seed])
        stands = _breathe(rig, first, last, strength, seed)
        rig[_IDLE] = json.dumps({"first": first, "until": last, "strength": strength, "seed": seed})
        face.rebuild(rig, kept, last)
        blinks = [b[0] for b in kept["blinks"] if first <= b[0] <= last]
        hair = _let_swing(figure, first, last, must=False)
        words = "breathes{:s}, blinks {:d} time{:s} (at frames {!s}) and looks about a little".format(
            ", shifts its weight" if stands else "", len(blinks), "" if len(blinks) == 1 else "s", blinks[:12]) + ("; " + hair if hair else "")
        note = " This lies over whatever it does: go on with act, and it stays alive." + _close_up(rig, figure, 0.75)
    elif kind == 'BLINK':
        once = "seconds" not in args and "times" not in args and "first_frame" in args
        first, last = _window(args, 0.5 if once else None)
        _film(first, last)
        kept = face.give(rig)
        side = {"LEFT": "L", "RIGHT": "R"}.get(args.get("side"), "BOTH")
        slow = 1.0 if side == "BOTH" else 1.7
        if once:
            fresh = [[first + max(int(round(0.1 * slow * rate)), 1), side, slow]]
        elif "times" in args:
            many = int(args["times"])
            if many > (last - first) / rate / 0.3 + 1:
                raise ToolError("nobody blinks {:d} times in {:.3g} s; that takes at least {:.3g} s".format(many, (last - first) / rate, 0.3 * many))
            chance = np.random.default_rng(seed)
            fresh = [[int(round(first + (last - first) * (i + 0.5 + float(chance.uniform(-0.2, 0.2))) / many)), side, slow] for i in range(many)]
        else:
            fresh = _blinks(first, last, seed)
        kept["blinks"] = [b for b in kept["blinks"] if not first <= b[0] <= last] + fresh
        face.rebuild(rig, kept, max(last, scene.frame_end))
        still = min(face.uncovered(rig, fresh[0][0])) if fresh else 0.0
        words = "{:s} {:d} time{:s}: closed at frame{:s} {!s}".format("blinks" if side == "BOTH" else "winks with the {:s} eye".format("left" if side == "L" else "right"), len(fresh),
                                                                      "" if len(fresh) == 1 else "s", "" if len(fresh) == 1 else "s", [b[0] for b in fresh[:20]])
        if still > 0.04:
            said.append("WARNING: the lids leave {:.0f} % of the eye open. Its face was changed; the lids cannot close further.".format(still * 100))
        note = _close_up(rig, figure, 0.75)
    elif kind == 'GAZE':
        first, last = _window(args)
        _film(first, last)
        kept = face.give(rig)
        if args.get("thing"):
            what = ["THING", find(args["thing"]).name]
        elif "at" in args:
            what = ["AT", list(vector(args["at"], "at"))]
        else:
            what = ["WANDER", None]
        kept["looks"] = [look for look in kept["looks"] if not first <= look[0] <= (last if "seconds" in args else math.inf)] + [[first, *what, seed]]
        if "seconds" in args and last < scene.frame_end:
            kept["looks"].append([last, "WANDER", None, seed + 1])
        beyond = face.rebuild(rig, kept, max(last, scene.frame_end))
        words = "lets its eyes {:s} from frame {:d} on".format({"THING": "follow " + one_line(str(what[1])), "AT": "rest on {!s}".format(what[1]), "WANDER": "wander a little"}[what[0]], first)
        if beyond > 1:
            said.append("NOTE: that is up to {:.0f} degrees further than eyes turn. Let the head go along: act with motion LOOK (or TURN) and the same place.".format(beyond))
        note = _close_up(rig, figure, 0.75)
    elif kind == 'EXPRESSION':
        if "expression" not in args:
            raise ToolError("give expression, one of " + ", ".join(face.EXPRESSIONS))
        arrives = acting.arrives(figure) if "first_frame" not in args else None
        if arrives is not None and arrives > scene.frame_start and args["expression"] != 'NEUTRAL':
            args = {**args, "first_frame": arrives}
            said.append("It begins when {:s} has done what it does before; give first_frame if that face is seen meanwhile, too.".format(one_line(figure.name)))
        first, last = _window(args, 0.5)
        _film(first, max(last, first + int(rate)))
        if "jaw" in face.EXPRESSIONS[args["expression"]]:
            mouth.give(rig)
        kept = face.give(rig)
        before = [f for f in kept["faces"] if f[0] < first]
        after = [f for f in kept["faces"] if f[0] > (last if "seconds" in args else first)]
        kept["faces"] = before + [[first, args["expression"], strength, 0.4]] + after
        if "seconds" in args:
            was = before[-1] if before else [0, 'NEUTRAL', 1.0, 0.4]
            kept["faces"].append([last, was[1], was[2], 0.6])
        face.rebuild(rig, kept, max(last, scene.frame_end))
        words = "looks {:s} from frame {:d} on".format({'SMILE': "happy: it smiles", 'LAUGHING': "merry: it laughs with an open mouth", 'SHOUTING': "furious: it shouts with a wide open mouth", 'NEUTRAL': "calm", 'STRAINED': "strained, as with effort or pain", 'THINKING': "thoughtful"}.get(
            args["expression"], args["expression"].lower()), first) + (", until frame {:d}".format(last) if "seconds" in args else ", until another expression follows")
        note = _close_up(rig, figure, 0.75)
    elif kind == 'HAIR':
        first, last = _window(args)
        _film(first, last)
        words = "lets its hair swing: " + _let_swing(figure, first, last, must=True)
        note = " It follows whatever the head does, also what comes later with act."
    elif kind in {'SWEAT', 'TEARS'}:
        first, last = _window(args)
        _film(first, last)
        face.give(rig)
        if kind == 'SWEAT':
            where = args.get("where", 'FACE')
            obj, beads, runs, low, high = wet.sweat(figure, first, last, min(strength, 1), where, seed)
            fresh = wet.shine(figure, first, last, min(strength, 1), where)
            words = "sweats: {:d} beads, {:.2g} to {:.2g} mm wide, come out one after the other, {:d} drops run down, and the skin gets shiny. They are in {:s}".format(
                beads, low, high, runs, one_line(obj.name))
        else:
            obj, many = wet.tears(figure, first, last, min(strength, 1), seed)
            fresh = wet.shine(figure, first, last, min(strength, 1), 'EYES', "Tears")
            words = "weeps: {:d} tears well up and run down the cheeks. They are in {:s}".format(many, one_line(obj.name))
        scene.frame_set(last)
        off, seen = wet.measured(figure, obj, last)
        words += "; at frame {:d} {:d} drops are seen, at most {:.2g} mm from the skin".format(last, seen, off * 1000)
        if fresh:
            said.append("NOTE: it had no skin yet and got a usual one; add_skin changes its color.")
        note = _close_up(rig, figure, 0.42)
    else:
        first, last = _window(args, 2.5)
        _film(first, last)
        if wet.blush(figure, first, last, min(strength, 1)):
            said.append("NOTE: it had no skin yet and got a usual one; add_skin changes its color.")
        words = "blushes: cheeks, nose and ears redden from frame {:d} to {:d}".format(first, last)
        note = _close_up(rig, figure, 0.75)
    scene.frame_set(scene.frame_start)
    return "{:s} {:s}.{:s}{:s}".format(name, words, note, "".join("\n" + line for line in said if line))


def _away(figure, rig, kind, name):
    """Take one kind of small movement away again."""
    kept = json.loads(rig[face.TAG]) if face.TAG in rig else None
    if kind == 'ALIVE':
        lift(rig)
        rig.pop(_IDLE, None)
    if kind == 'HAIR':
        for hair in _hair_of(figure):
            breeze.still(hair)
            hair.pop(_SWUNG, None)
    if kind in {'SWEAT', 'TEARS', 'BLUSH'}:
        wet.dry(figure)
        return "{:s} is dry again, and its skin has its usual color".format(name)
    if kept is not None:
        for key in {'ALIVE': ("blinks", "looks"), 'BLINK': ("blinks",), 'GAZE': ("looks",), 'EXPRESSION': ("faces",)}.get(kind, ()):
            kept[key] = []
        face.rebuild(rig, kept, bpy.context.scene.frame_end)
    return "{:s} no longer does that ({:s})".format(name, kind.lower())
