# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Light as a film has it: ready setups around whoever is filmed, lamps that light only one thing, and light that lives, such as a
fire, a television, lightning, or a spotlight that follows somebody.

How bright a lamp has to be follows from how much light has to arrive at the subject, not from guessing watts.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from .. import lighting, materials, sky, stages
from . import breeze, filming
from .base import ToolError, find, one_line, vector

SETUPS = ('PORTRAIT', 'DRAMATIC', 'SCARY', 'SILHOUETTE', 'NEON', 'STAGE', 'CANDLELIGHT', 'MOONLIGHT', 'BRIGHT')
LIVES = ('FIRE', 'CANDLE', 'TV', 'LIGHTNING', 'PULSE', 'BLINK', 'FAULTY', 'POLICE', 'FADE', 'COLORS', 'FOLLOW', 'SWEEP', 'DAY_PASSES')
# Each lamp: name, kind, light that arrives, color, degrees around the subject and over it, size, distance in sizes of the subject.
_LAMPS = {
    'PORTRAIT': ((("Key", 'AREA', 4.2, "#FFF1E2", 42, 32, 1.0, 2.4), ("Fill", 'AREA', 1.1, "#E6EEFF", -55, 8, 1.8, 2.8), ("Rim", 'AREA', 5.0, "#FFFFFF", 200, 42, 0.5, 2.4)), "#9AA0A8", 0.18),
    'DRAMATIC': ((("Key", 'AREA', 7.0, "#FFE3C2", 62, 26, 0.35, 2.4), ("Rim", 'AREA', 3.0, "#9DB8FF", 215, 30, 0.4, 2.4), ("Trace of fill", 'AREA', 0.3, "#8FA6D8", -50, 10, 1.6, 3.0)), "#0C0E12", 0.2),
    'SCARY': ((("From below", 'SPOT', 4.0, "#CFE6B4", 8, -48, 0.06, 1.3), ("Cold edge", 'AREA', 1.6, "#6FA2FF", 160, 35, 0.4, 2.4)), "#05080A", 0.12),
    'SILHOUETTE': ((("Behind", 'AREA', 9.0, "#FFE9D0", 180, 30, 1.2, 3.0),), "#FFD9AE", 1.0),
    'NEON': ((("Pink", 'AREA', 4.2, "#FF2E93", 78, 12, 0.5, 2.2), ("Blue", 'AREA', 4.2, "#1E6BFF", -78, 12, 0.5, 2.2), ("Violet edge", 'AREA', 2.4, "#9A4DFF", 180, 40, 0.4, 2.4)), "#0A0714", 0.2),
    'STAGE': ((("Spotlight", 'SPOT', 6.0, "#FFF4DF", 12, 52, 0.04, 4.5), ("Blue side", 'AREA', 1.6, "#3C6CFF", 125, 45, 0.7, 3.4), ("Red side", 'AREA', 1.6, "#FF3B3B", -125, 45, 0.7, 3.4)), "#050507", 0.1),
    'CANDLELIGHT': ((("Candle", 'POINT', 2.4, "#FF8A35", 24, -14, 0.03, 0.8), ("Night glow", 'AREA', 0.35, "#5A78C8", -130, 40, 1.6, 3.0)), "#07080C", 0.15),
    'MOONLIGHT': ((("Moon", 'SUN', 3.6, "#A9C4FF", 105, 44, 0.5, 6.0), ("Night sky", 'AREA', 0.9, "#6F8FD8", -30, 45, 3.0, 4.0)), "#16244A", 0.5),
    'BRIGHT': ((("Large front", 'AREA', 4.0, "#FFFFFF", 15, 35, 2.4, 2.8), ("Other side", 'AREA', 2.6, "#FFFFFF", -60, 20, 2.0, 2.8), ("From behind", 'AREA', 3.0, "#FFFFFF", 180, 45, 1.4, 2.8)), "#FFFFFF", 0.55)}


def _power(kind, arrives, far, open_=1.0):
    """The power of a lamp so that so much light (watts a square metre) arrives at a distance."""
    if kind == 'SUN':
        return arrives
    if kind == 'AREA':
        return arrives * math.pi * far * far
    return arrives * 4 * math.pi ** 2 * far * far * open_


def _arrives(lamp, place):
    """How much light of a lamp arrives at a place, without what is in the way."""
    data, off = lamp.data, place - lamp.matrix_world.translation
    shade = sum(data.color) / 3
    if data.type == 'SUN':
        return data.energy * shade
    far = max(off.length, 1e-4)
    if data.type == 'AREA':
        ahead = (lamp.matrix_world.to_3x3() @ Vector((0, 0, -1))).normalized()
        return data.energy * shade * max(ahead.dot(off / far), 0) / (math.pi * far * far)
    if data.type == 'SPOT':
        ahead = (lamp.matrix_world.to_3x3() @ Vector((0, 0, -1))).normalized()
        if ahead.angle(off, math.pi) > data.spot_size / 2:
            return 0.0
    return data.energy * shade / (4 * math.pi ** 2 * far * far)


def only(lamp, names):
    """A lamp lights nothing but these things (and what belongs to them)."""
    chosen = []
    for name in names:
        obj = find(name)
        chosen += [o for o in (obj, *obj.children_recursive) if o.type not in {'LIGHT', 'CAMERA', 'EMPTY', 'ARMATURE'} and o not in chosen]
        if obj.parent is not None and obj.parent.type == 'ARMATURE':  # A figure is lit with its eyes and hair.
            chosen += [o for o in obj.parent.children_recursive if o.type not in {'LIGHT', 'CAMERA', 'EMPTY', 'ARMATURE'} and o not in chosen]
    if not chosen:
        raise ToolError("there is nothing in only that a lamp could light")
    group = bpy.data.collections.new("{:s} lights only".format(lamp.name))
    for obj in chosen:
        group.objects.link(obj)
    lamp.light_linking.receiver_collection = group
    return chosen


def setup(args):
    """A ready setup of lamps around a subject. Called by ``set_lighting``."""
    kind, scene = args["preset"], bpy.context.scene
    stages.set_mode('OBJECT')
    name = args.get("subject")
    if name is None:
        center, radius = lighting.scene_bounds(scene, bpy.context.view_layer)
        size, middle, front = max(2 * radius, 0.02), center, Vector((0, -1))
    else:
        framing = 'WHOLE' if kind in {'STAGE', 'SILHOUETTE', 'MOONLIGHT'} else 'SHOULDERS'
        subject = filming._Subject(name, None, np.array([scene.frame_current]), framing)
        middle = Vector(subject.middle[0])
        size = 0.62 * subject.tall if subject.person and framing == 'SHOULDERS' else subject.tall if subject.person else max(subject.tall, subject.wide)
        front = Vector(subject.facing[0])
    camera = scene.camera
    seen_from = "its front"
    if camera is not None:
        off = (camera.matrix_world.translation - middle).xy
        if off.length > 0.2 * size:  # A photographer sets light for the place of the camera.
            front, seen_from = off.normalized(), "the camera"
    lighting._remove_our_lights(scene)
    sky.clear(scene)
    lamps, world_color, strength = _LAMPS[kind]
    world, background = lighting._ensure_world(scene)
    shade = materials.hex_color(world_color)[:3]
    background.inputs["Color"].default_value, background.inputs["Strength"].default_value = (*shade, 1.0), strength
    world.color = shade
    if kind == 'SILHOUETTE':  # The background is bright, but it does not light who stands before it.
        tree = world.node_tree
        seen, much = tree.nodes.new("ShaderNodeLightPath"), tree.nodes.new("ShaderNodeMath")
        seen.name, much.name, much.operation = lighting.BACKDROP, lighting.BACKDROP + " strength", 'MULTIPLY_ADD'
        much.inputs[1].default_value, much.inputs[2].default_value = strength - 0.02, 0.02
        tree.links.new(seen.outputs["Is Camera Ray"], much.inputs[0])
        tree.links.new(much.outputs[0], background.inputs["Strength"])
    made = []
    bright = float(args.get("brightness", 100)) / 100
    for word, sort, arrives, color, around, over, wide, far in lamps:
        flat = filming._turned(np.array(front[:]), around)
        slope = math.radians(over)
        reach = far * size
        place = middle + Vector((flat[0] * math.cos(slope), flat[1] * math.cos(slope), math.sin(slope))) * reach
        floor = middle.z - 0.5 * size if name is None else float(subject.feet[0, 2])
        if place.z < floor + 0.05 * size and sort != 'SUN':
            place.z = floor + 0.05 * size
            reach = (place - middle).length
        tone = materials.hex_color(color)[:3]
        lamp = lighting._add_light(scene, word, sort, _power(sort, arrives, reach) / (sum(tone) / 3) * bright, tone, place, middle, wide * size if sort != 'SUN' else math.radians(wide))
        if sort in {'POINT', 'SPOT'}:
            lamp.data.shadow_soft_size = wide * size
        if sort == 'SPOT':
            lamp.data.spot_size = min(2 * math.atan((1.25 if kind == 'STAGE' else 1.5) * size / reach) * 1.0, math.radians(150))
            lamp.data.spot_blend = 0.35
        made.append((lamp, sort, arrives))
    if kind == 'CANDLELIGHT':
        _live(made[0][0], 'CANDLE', scene.frame_start, scene.frame_end, 1.0, args)
    bpy.context.view_layer.update()
    strong = {lamp.name: _arrives(lamp, middle) for lamp, _s, _a in made}
    most = max(strong.values())
    return "lit {:s} for {:s}, seen from {:s}: {:s}. {:s} gives the most light; {:s}".format(
        one_line(name) if name else "the scene", kind.lower(), seen_from, ", ".join("{:s} ({:s}, {:.3g} W)".format(l.name, s.lower(), l.data.energy) for l, s, _a in made),
        next(n for n, v in strong.items() if v == most), "the others: " + ", ".join("{:s} 1/{:.1f} of it".format(n, most / max(v, 1e-9)) for n, v in strong.items() if v < most) if len(made) > 1 else "there is no other")


# -----------------------------------------------------------------------------
# Light that lives

def _noise(seconds, seed, pace):
    """Something between about -1 and 1 that never repeats soon."""
    chance = np.random.default_rng(seed)
    return sum(s * np.sin(math.tau * f * pace * seconds + float(chance.uniform(0, math.tau))) for s, f in ((0.5, 1.0), (0.3, 2.17), (0.2, 4.63)))


def _live(lamp, kind, first, last, strength, args):
    """Work out power, color and place of a lamp for every frame, and save them. Returns what it does, in words."""
    scene, data = bpy.context.scene, lamp.data
    lamp["aratasi_light"] = kind
    rate = filming._rate()
    frames = np.arange(first, last + 1)
    now = (frames - first) / rate
    seed = int(args.get("seed", 1))
    chance = np.random.default_rng(seed)
    base = float(data.get("aratasi_base", data.energy))
    data["aratasi_base"] = base
    share, color, shift, words = np.ones(len(frames)), None, None, ""
    asked = [np.array(materials.hex_color(c)[:3]) for c in args.get("colors") or ()]
    pace = float(args.get("every", 0))
    if kind in {'FIRE', 'CANDLE'}:
        fire = kind == 'FIRE'
        share = 1 + strength * ((0.26 if fire else 0.1) * _noise(now, seed, 2.6 if fire else 1.4) + (0.16 if fire else 0.05) * _noise(now, seed + 1, 6.5))
        dips = np.zeros(len(frames))
        for at in np.arange(0, now[-1] + 1, 1.7 if fire else 3.5):  # Now and then it ducks, as in a draught.
            dips += np.exp(-((now - at - float(chance.uniform(0, 1.5))) / 0.09) ** 2) * float(chance.uniform(0.1, 0.4))
        share = np.clip(share - strength * dips, 0.15, None)
        warm = np.array((1.0, 0.42, 0.13)) if fire else np.array((1.0, 0.5, 0.2))
        hot = np.array((1.0, 0.62, 0.3))
        mix = np.clip((share - 0.7) / 0.7, 0, 1)[:, None]
        color = asked[0][None] * np.ones((len(frames), 1)) if asked else warm * (1 - mix) + hot * mix
        wide = 0.35 * float(getattr(data, "shadow_soft_size", 0.05) if data.type != 'AREA' else data.size * 0.2)
        shift = np.stack([_noise(now, seed + 2 + i, 1.8) for i in range(3)], axis=1) * wide * strength
        words = "flickers like a {:s}".format("fire" if fire else "candle")
    elif kind == 'TV':
        cuts, at = [], 0.0
        while at < now[-1] + 0.1:
            cuts.append(at)
            at += float(np.clip(chance.gamma(2.2, 0.7), 0.35, 4))
        which = np.searchsorted(cuts, now + 1e-6) - 1
        levels = chance.uniform(0.35, 1.25, len(cuts))
        tones = np.array([(0.55, 0.72, 1.0), (0.75, 0.86, 1.0), (1.0, 0.86, 0.7), (0.45, 0.6, 1.0), (0.7, 1.0, 0.85)])[chance.integers(0, 5, len(cuts))]
        share = levels[which] * (1 + 0.08 * strength * _noise(now, seed, 3.0))
        color = tones[which]
        words = "changes like a television, {:d} pictures".format(len(cuts))
    elif kind == 'LIGHTNING':
        times = int(args.get("times", max(1, round(now[-1] / 2.5))))
        share, at = np.zeros(len(frames)), []
        for n in range(times):
            begin = int(len(frames) * (n + 0.25 + 0.5 * float(chance.random())) / times)
            at.append(int(frames[min(begin, len(frames) - 1)]))
            step = begin
            for beat in range(int(chance.integers(2, 5))):
                if step < len(frames):
                    share[step] = float(chance.uniform(0.45, 1.0)) if beat else 1.0
                if step + 1 < len(frames):
                    share[step + 1] = max(share[step + 1], 0.35 * share[min(step, len(frames) - 1)])
                step += int(chance.integers(2, 5))
        words = "flashes {:d} time{:s}, at frame{:s} {!s}".format(times, "" if times == 1 else "s", "" if times == 1 else "s", at)
    elif kind == 'PULSE':
        pace = pace or 2.0
        share = 1 - strength * 0.5 * (1 - np.cos(math.tau * now / pace)) * 0.9
        words = "swells and sinks every {:.3g} s".format(pace)
    elif kind == 'BLINK':
        pace = pace or 1.0
        share = np.where((now / pace) % 1 < 0.5, 1.0, 0.0)
        words = "goes on and off every {:.3g} s".format(pace)
    elif kind == 'FAULTY':
        share, at = np.ones(len(frames)), 0.0
        while at < now[-1]:
            at += float(chance.uniform(0.6, 3.0))
            for _ in range(int(chance.integers(2, 7))):
                off = (now >= at) & (now < at + float(chance.uniform(0.04, 0.12)))
                share[off] = float(chance.uniform(0.0, 0.25))
                at += float(chance.uniform(0.08, 0.2))
        words = "stutters like an old tube"
    elif kind == 'POLICE':
        pace = pace or 0.8
        red = ((now / pace) % 1) < 0.5
        color = np.where(red[:, None], asked[0] if asked else (1.0, 0.03, 0.03), asked[1] if len(asked) > 1 else (0.05, 0.15, 1.0))
        within = ((now / pace * 2) % 1)
        share = np.where(within < 0.75, 1.0, 0.05)
        words = "flashes red and blue in turn"
    elif kind == 'FADE':
        p = filming._ease(now / max(now[-1], 1e-6), 'SMOOTH')
        to = float(args.get("power", 0.0))
        share = (base * (1 - p) + to * p) / max(base, 1e-9)
        if asked:
            color = np.array(data.color[:]) * (1 - p[:, None]) + asked[0] * p[:, None]
        words = "goes from {:.3g} to {:.3g} W{:s}".format(base, to, ", and changes its color" if asked else "")
    elif kind == 'COLORS':
        if len(asked) < 2:
            raise ToolError("COLORS needs colors, two or more such as #FF2E93")
        pace = pace or max(now[-1], 0.1) / len(asked)
        p = now / pace
        a, b = np.floor(p).astype(int) % len(asked), (np.floor(p).astype(int) + 1) % len(asked)
        q = filming._ease(np.clip((p % 1 - 0.55) / 0.45, 0, 1), 'SMOOTH')[:, None]
        color = np.array(asked)[a] * (1 - q) + np.array(asked)[b] * q
        words = "goes through {:d} colors".format(len(asked))
    if kind not in {'FOLLOW', 'SWEEP'}:
        filming._save(data, "energy", frames, base * share, max(base * 0.004, 1e-6))
        data.energy = float(base * share[0])
        if color is not None:
            filming._save(data, "color", frames, color, 0.004)
            data.color = color[0]
        if shift is not None:
            home = np.array(lamp.get("aratasi_home", lamp.location[:]))
            lamp["aratasi_home"] = [float(v) for v in home]
            filming._save(lamp, "location", frames, home + shift, 1e-4)
    if kind == 'BLINK' or kind == 'POLICE' or kind == 'FAULTY' or kind == 'LIGHTNING':
        bag = breeze._bag_of(data)
        for curve in bag.fcurves if bag is not None else ():  # Light that goes off does not fade.
            for point in curve.keyframe_points:
                point.interpolation = 'CONSTANT'
        beats = float((np.diff((share > 0.5).astype(int)) > 0).sum()) / max(now[-1], 0.1)
        if beats > 3 or pace and pace < 1 / 3:
            words += " (WARNING: more than three flashes a second can harm people with epilepsy; make it slower)"
    scene.frame_set(scene.frame_current)
    return words


def move_light(args):
    """The tool ``move_light``."""
    from . import alive
    kind, scene = args["kind"], bpy.context.scene
    stages.set_mode('OBJECT')
    first, last = alive._window(args)
    strength = float(args.get("strength", 100)) / 100
    if not 0 <= strength <= 2:
        raise ToolError("strength is in percent, from 0 to 200")
    if kind == 'DAY_PASSES':
        said = sky.pass_day(bpy.context, first, last, float(args.get("from_hour", 6)), float(args.get("to_hour", 20)))
        alive._film(first, last)
        return said
    lamps = [o.name for o in scene.objects if o.type == 'LIGHT']
    if not args.get("name"):
        raise ToolError("give name, the lamp. There {:s}".format("are " + ", ".join(lamps) if lamps else "is none yet: add_light first"))
    lamp = scene.objects.get(args["name"])
    if lamp is None or lamp.type != 'LIGHT':
        raise ToolError("{:s} is not a lamp. {:s}".format(one_line(args["name"]), "The lamps are: " + ", ".join(map(one_line, lamps)) if lamps else "There is none yet: add_light first"))
    if strength == 0:
        for path in ("energy", "color"):
            breeze._forget(lamp.data, path)
        if "aratasi_base" in lamp.data:
            lamp.data.energy = lamp.data["aratasi_base"]
        if "aratasi_home" in lamp:
            breeze._forget(lamp, "location")
            lamp.location = lamp["aratasi_home"][:]
        breeze._forget(lamp, "rotation_euler")
        return "{:s} shines evenly again".format(one_line(lamp.name))
    note = ""
    if kind in {'FOLLOW', 'SWEEP'}:
        if lamp.data.type not in {'SPOT', 'AREA', 'SUN'}:
            raise ToolError("a {:s} lamp shines to all sides; only a SPOT, AREA or SUN can be aimed".format(lamp.data.type.lower()))
        frames = np.arange(first, last + 1)
        if kind == 'FOLLOW':
            if not args.get("thing"):
                raise ToolError("FOLLOW needs thing, whom or what the light follows")
            with filming._light_scene():
                aims = filming._even(filming._Subject(args["thing"], None, frames, 'WHOLE').middle, 0.3)
        else:
            path = [vector(p, "path") for p in args.get("path") or ()]
            if len(path) < 2:
                raise ToolError("SWEEP needs path, two or more points [x, y, z] the light passes over")
            aims = filming._along(path, filming._ease(np.arange(len(frames)) / max(len(frames) - 1, 1), 'SMOOTH'))[0]
        turns, before = [], None
        home = lamp.matrix_world.translation
        for aim in aims:
            faces = (Vector(aim) - home).to_track_quat('-Z', 'Y')
            before = faces.to_euler('XYZ', before) if before is not None else faces.to_euler('XYZ')
            turns.append(before[:])
        lamp.rotation_mode = 'XYZ'
        filming._save(lamp, "rotation_euler", frames, turns, 0.0005)
        lamp.rotation_euler = turns[0]
        words = "follows {:s}".format(one_line(args["thing"])) if kind == 'FOLLOW' else "passes over {:d} points".format(len(aims) and len(args["path"]))
    else:
        words = _live(lamp, kind, first, last, strength, args)
    alive._film(first, last)
    scene.frame_set(scene.frame_current)
    return "{:s} {:s}, from frame {:d} to {:d}.{:s}".format(one_line(lamp.name), words, first, last, note)
