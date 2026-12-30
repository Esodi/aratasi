# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Sounds that belong to what happens: steps at the frames where feet come down, a clang when something lands, a motor that follows the
speed, thunder after the flash, and rain or birds all around. When and how hard follows from the scene, not from a guess.
"""

import json
import math
import os

import bpy
import numpy as np
from mathutils import Vector

from .. import project
from . import acting, aging, breeze, filming, files, mixing, noises, physics, skeleton
from .base import ToolError, find, one_line, out_of_sight

FOLLOWS = ('STEPS', 'IMPACTS', 'ROLLING', 'ENGINE')
KINDS = (*FOLLOWS, *noises.AROUND, *noises.ONCE)
STUFF = tuple(noises.STUFF)
_WORDS = {  # What the name of a material or a thing says about how it sounds.
    'GLASS': ("glass", "window", "bottle", "crystal", "ice", "porcelain", "ceramic", "cup", "vase"),
    'METAL': ("metal", "steel", "iron", "gold", "silver", "copper", "brass", "chrome", "alumin", "tin", "coin", "ring"),
    'WOOD': ("wood", "oak", "pine", "walnut", "birch", "board", "plank", "crate", "bamboo"),
    'STONE': ("stone", "rock", "concrete", "marble", "brick", "tile", "granite", "plaster", "clay"),
    'RUBBER': ("rubber", "ball", "tyre", "tire"),
    'SOFT': ("cloth", "fabric", "cushion", "pillow", "leather", "velvet", "skin", "wool", "sofa", "bed"),
    'PLASTIC': ("plastic", "toy")}
_UNDERFOOT = {
    'SNOW': ("snow",), 'GRASS': ("grass", "meadow", "lawn", "moss", "leaves", "forest"), 'SAND': ("sand", "beach", "dune", "desert"), 'GRAVEL': ("gravel", "pebble", "rubble", "dirt", "earth", "soil"),
    'WATER': ("water", "puddle", "sea", "lake"), 'CARPET': ("carpet", "rug"), 'WOOD': ("wood", "oak", "pine", "walnut", "board", "plank", "deck", "stair", "stage"),
    'METAL': ("metal", "steel", "iron", "grate")}
# How much louder or quieter than an ordinary effect.
_LIFT = {'STEPS': -7, 'ROLLING': -6, 'EXPLOSION': 8, 'CLICK': -8, 'CLOCK': -10, 'HEARTBEAT': -3, 'THUNDER': 12, 'DOOR': 0, 'KNOCK': -1, 'CREAK': -6, 'WHOOSH': -4, 'MAGIC': -4, 'BELL': -2, 'ENGINE': -5,
         'SIREN': -3, 'APPLAUSE': -2, 'BIRDS': 1, 'CRICKETS': -2, 'FIRE': 2, 'RAIN': 2, 'SEA': 3}


def _named(texts, table):
    """The first kind in ``table`` whose words are in one of the texts, the texts in their order."""
    for text in texts:
        low = text.lower()
        for kind, words in table.items():
            if any(word in low for word in words):
                return kind
    return None


def _stuff(obj):
    """What a thing is made of, by its material's name, how that shines, and its own name."""
    names = [slot.material.name for slot in obj.material_slots if slot.material is not None]
    found = _named(names, _WORDS)
    if found:
        return found
    for slot in obj.material_slots:
        shader = next((n for n in slot.material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) if slot.material is not None and slot.material.node_tree is not None else None
        if shader is not None and not shader.inputs["Metallic"].is_linked and shader.inputs["Metallic"].default_value > 0.5:
            return 'METAL'
        if shader is not None and shader.inputs["Transmission Weight"].default_value > 0.5:
            return 'GLASS'
    return _named([obj.name], _WORDS) or 'WOOD'


# -----------------------------------------------------------------------------
# When it happens

def steps_of(rig):
    """When the feet of a figure come down: ``[frame, how hard from 0 to 1, side]``, worked out from its saved movement."""
    if skeleton.BEAST in rig:
        return [tuple(row) for row in json.loads(rig.get("aratasi_steps", "[]"))]
    last = acting.last_frame(rig)
    bag = acting._bag(rig)
    if last is None:
        return []
    first = min(c.keyframe_points[0].co.x for c in bag.fcurves if len(c.keyframe_points))
    frames = np.arange(first, last + 0.25, 0.25)
    if len(frames) < 4:
        return []
    fine, found = mixing.rate() * 4, []
    tall = float(rig["aratasi_height"])
    for side in acting.SIDES:
        table = acting._sample(rig, "step." + side, "location", frames)
        speed = np.linalg.norm(np.diff(table, axis=0), axis=1) * fine / tall
        still, k = speed < 0.12, 1
        while k < len(speed):
            if still[k] and not still[k - 1]:
                before = speed[max(k - int(0.25 * fine), 0):k]
                far = np.linalg.norm(table[k] - table[max(k - int(0.6 * fine), 0)]) / tall
                if before.max() > 0.35 and far > 0.03:
                    found.append((float(frames[k]), float(np.clip((before.max() - 0.6) / 4.5, 0.05, 1)), side))
            k += 1
    found.sort()
    kept = []
    for row in found:  # The same foot does not land twice within a moment.
        if not any(other[2] == row[2] and row[0] - other[0] < 0.12 * mixing.rate() for other in kept):
            kept.append(row)
    return kept


def _underfoot(rig, at):
    """What a figure walks on, or a thing rolls on, at a frame."""
    scene, keep = bpy.context.scene, bpy.context.scene.frame_current
    try:
        scene.frame_set(int(at))
        if rig.type == 'ARMATURE':
            places = [rig.matrix_world @ rig.pose.bones[name].head for name in (("hind toes L bone", "hind toes R bone", "front toes L bone", "front toes R bone") if skeleton.BEAST in rig else
                                                                                    ["foot." + side for side in acting.SIDES])]
        else:
            low, high = physics.motion._bounds(rig)
            places = [Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))]
        with out_of_sight([rig, *rig.children_recursive]) as depsgraph:
            for place in sorted(places, key=lambda p: p.z):
                hit, _at, normal, face, thing, _matrix = scene.ray_cast(depsgraph, place + Vector((0, 0, 0.2)), Vector((0, 0, -1)), distance=1.0)
                if hit:
                    slots = thing.material_slots
                    mesh = thing.data if thing.type == 'MESH' else None
                    slot = mesh.polygons[face].material_index if mesh is not None and face < len(mesh.polygons) else 0
                    material = slots[min(slot, len(slots) - 1)].material if len(slots) else None
                    if 'SNOW' in aging.layers_of(material):
                        return 'SNOW'
                    return _named([material.name if material is not None else "", thing.name], _UNDERFOOT) or 'HARD'
    finally:
        scene.frame_set(keep)
    return 'HARD'


def _ways(things, first, last):
    """Where things are at every frame, without skins and hair."""
    keep = bpy.context.scene.frame_current
    frames = np.arange(first, last + 1)
    try:
        with filming._light_scene():
            table, _turns = physics._watch(things, frames)
    finally:
        bpy.context.scene.frame_set(keep)
    return frames, table


def hits_of(things, first, last):
    """When things strike something: ``[frame, how fast in metres a second, thing]``, from where their way breaks off."""
    frames, table = _ways(things, first, last + 2)  # What lands with the last picture is seen by its standing still afterwards.
    rate, found = mixing.rate(), []
    if len(frames) < 4:
        return found
    speeds = np.diff(table, axis=0) * rate
    for i, thing in enumerate(things):
        jumps = np.linalg.norm(np.diff(speeds[:, i], axis=0) + np.array((0, 0, 9.81 / rate)), axis=1)
        falls = np.linalg.norm(np.diff(speeds[:, i], axis=0), axis=1)
        jumps = np.minimum(jumps, falls)  # Neither falling freely nor resting is a blow.
        fastest = max(float(np.linalg.norm(speeds[:, i], axis=1).max()), 1e-6)
        for k in np.flatnonzero(jumps > max(0.35, 0.04 * fastest)):
            a, b = max(k - 2, 0), min(k + 3, len(jumps))
            came = np.linalg.norm(speeds[max(k - 1, 0), i])
            if jumps[k] == jumps[a:b].max() and came > 0.25 and (not found or found[-1][2] is not thing or frames[k + 1] - found[-1][0] > 1):
                found.append((float(frames[k + 1]), float(jumps[k]), thing))
    return sorted((row for row in found if row[0] <= last), key=lambda row: row[0])


def rolls_of(thing, first, last):
    """``(frames, how fast in metres a second, how far it has turned)`` of what rolls. The speed is 0 where it lies, slides without turning, or is in the air."""
    keep, rate = bpy.context.scene.frame_current, mixing.rate()
    frames = np.arange(first, last + 1)
    try:
        with filming._light_scene():
            table, turns = physics._watch([thing], frames)
    finally:
        bpy.context.scene.frame_set(keep)
    if len(frames) < 4:
        return frames, np.zeros(len(frames)), np.zeros(len(frames))
    way = np.diff(table[:, 0], axis=0) * rate
    along = np.linalg.norm(way[:, :2], axis=1)
    turned = 2 * np.arccos(np.clip(np.abs((turns[1:, 0] * turns[:-1, 0]).sum(axis=1)), 0, 1)) * rate
    pulled = np.gradient(way[:, 2]) * rate  # Nothing holds up what gets faster downwards.
    around = max(sorted(thing.dimensions)[1:]) / 2
    rolls = (along > 0.03) & (np.abs(way[:, 2]) < 0.6 * along + 0.02) & (pulled > -5) & (turned * around > 0.25 * along)
    for _ in range(2):  # A moment is not enough, and a small jump is not the end of it.
        rolls = np.convolve(np.pad(rolls.astype(float), 1, mode="edge"), np.ones(3), "valid") >= 2
    speed = np.append(along * rolls, 0.0)
    return frames, speed, np.append(np.cumsum(turned) / rate, turned.sum() / rate)


def _goes_by(thing):
    """The frame at which a thing goes by the camera, which is when it has to turn quickest to follow it. Without one, when it is fastest."""
    scene = bpy.context.scene
    cameras = list(dict.fromkeys([m.camera for m in scene.timeline_markers if m.camera is not None] + ([scene.camera] if scene.camera is not None else [])))
    frames, table = _ways([thing, *cameras], scene.frame_start, scene.frame_end)
    if len(frames) < 3:
        return float(frames[0])
    speed = np.linalg.norm(np.diff(table[:, 0], axis=0), axis=1)
    if speed.max() * mixing.rate() < 0.05:
        raise ToolError("{:s} does not move, so nothing goes by. Give first_frame, or let it move first".format(one_line(thing.name)))
    if cameras:
        eyes = np.array([table[i, 1 + cameras.index(mixing._camera_at(f))] for i, f in enumerate(frames)])
        way = table[:, 0] - eyes
        far = np.maximum(np.linalg.norm(way, axis=1), 1e-3)
        ways = way / far[:, None]
        turns = np.linalg.norm(np.diff(ways, axis=0), axis=1)
        same = np.linalg.norm(np.diff(eyes, axis=0), axis=1) < 0.5  # Not where the film cuts.
        if (turns * same).max() * mixing.rate() > 0.3:
            speed = turns * same
    return float(frames[int(speed.argmax())])


def _flashes(lamp):
    """The frames at which a lamp that lightning was given to flashes up."""
    bag = breeze._bag_of(lamp.data)
    curve = bag.fcurves.find("energy") if bag is not None else None
    if curve is None or len(curve.keyframe_points) < 2:
        return []
    scene = bpy.context.scene
    frames = range(scene.frame_start, scene.frame_end + 1)
    power = np.array([curve.evaluate(f) for f in frames])
    on, found = power > 0.4 * power.max(), []
    for k in np.flatnonzero(on[1:] & ~on[:-1]):
        if not found or k + 1 - found[-1] > 0.9 * mixing.rate():
            found.append(int(k + 1))
    return [frames[k] for k in found]


# -----------------------------------------------------------------------------
# The tool

def _size(thing):
    return float(np.clip(np.prod([max(v, 0.004) for v in thing.dimensions]) ** (1 / 3), 0.005, 8))


def _file(text):
    path = files._attached(text) or files._entry(text).path
    if project.kind_of(path) not in {'SOUND', 'FILM'}:
        raise ToolError("{:s} is no sound. WAV, MP3, OGG and FLAC can be used, and films for what is heard in them".format(one_line(os.path.basename(path))))
    return path


def _follows(kind, things, args, much, seed):
    """``(samples, first frame, what, words, marks)`` of a sound whose moments come out of the scene."""
    scene, rate, rng = bpy.context.scene, mixing.rate(), np.random.default_rng(seed)
    first, last = int(args.get("first_frame", scene.frame_start)), scene.frame_end
    if "seconds" in args:
        last = min(last, first + round(args["seconds"] * rate))
    if kind == 'STEPS':
        rig = skeleton.mover(things[0])
        if rig is None:
            raise ToolError("STEPS need a person or an animal that walks: name, after it was given a way with act")
        steps = [row for row in steps_of(rig) if first <= row[0] <= last]
        if not steps:
            raise ToolError("{:s} takes no steps between frame {:d} and {:d}. Let it walk first, with act".format(one_line(things[0].name), first, last))
        ground = args.get("ground") or _underfoot(rig, steps[len(steps) // 2][0])
        out = np.zeros(noises.count((steps[-1][0] - steps[0][0]) / rate + 0.6))
        for at, hard, _side in steps:
            noises.lay(out, (at - steps[0][0]) / rate, noises.footfall(ground, hard, rng), (0.45 + 0.55 * hard) * rng.uniform(0.85, 1.1))
        words = "{:d} steps on {:s}, at frames {:s}".format(len(steps), {'HARD': "hard ground"}.get(ground, ground.lower()), _list([row[0] for row in steps]))
        return out, steps[0][0], "steps on " + ground.lower(), words, [round(row[0], 2) for row in steps]
    if kind == 'ENGINE':
        frames, table = _ways(things[:1], first, last)
        speed = np.linalg.norm(np.diff(table[:, 0], axis=0), axis=1) * rate
        if len(speed) < 3:
            raise ToolError("the film is too short for that")
        wide = max(int(0.15 * rate), 1)
        speed = np.convolve(np.pad(speed, wide, mode="edge"), np.ones(2 * wide + 1) / (2 * wide + 1), mode="valid")
        times = (frames[:len(speed)] - frames[0]) / rate
        top = max(float(speed.max()), 4.0)
        words = "a motor from frame {:d} to {:d}, from {:.3g} up to {:.3g} m/s{:s}".format(int(frames[0]), int(frames[-1]), speed.min(), speed.max(), "" if speed.max() > 0.2 else ", idling, because it does not move")
        return noises.engine((times, speed), top, seed), float(frames[0]), "motor", words, [round(float(v), 1) for v in speed[::max(len(speed) // 40, 1)]] + [len(speed)]
    if kind == 'ROLLING':
        frames, speed, turned = rolls_of(things[0], first, last)
        on = np.flatnonzero(speed)
        if not len(on):
            raise ToolError("{:s} does not roll between frame {:d} and {:d}: it lies, slides or flies. Let it roll first, with simulate or travel".format(one_line(things[0].name), first, last))
        a, b = max(on[0] - 1, 0), min(on[-1] + 2, len(frames))
        stuff = args.get("material") or _stuff(things[0])
        ground = args.get("ground") or _underfoot(things[0], frames[on[len(on) // 2]])
        pauses = np.flatnonzero(np.diff(on) > 1)
        spans = [(int(frames[part[0]]), int(frames[part[-1]])) for part in np.split(on, pauses + 1)]
        words = "{:s} rolling on {:s}, at frames {:s}, at up to {:.3g} m/s".format(stuff.lower(), {'HARD': "hard ground"}.get(ground, ground.lower()), ", ".join("{:d} to {:d}".format(*s) for s in spans[:6]), speed.max())
        x = noises.rolling((frames[a:b] - frames[a]) / rate, speed[a:b], turned[a:b], _size(things[0]), stuff, ground, seed)
        return x, float(frames[a]), "rolling on " + ground.lower(), words, [float(v) for span in spans for v in span] + [round(float(speed.max()), 1)]
    hits, note = hits_of(things, first, last), ""
    if not hits and ("first_frame" in args or "seconds" in args):  # They do strike something, only not then.
        hits = hits_of(things, scene.frame_start, scene.frame_end)
        note = "; not where you looked for them: leave out first_frame and seconds"
    if not hits:
        raise ToolError("{:s} not strike anything between frame {:d} and {:d}".format(one_line(things[0].name) + " does" if len(things) == 1 else "these things do", first, last))
    hits = sorted(sorted(hits, key=lambda row: -row[1])[:400], key=lambda row: row[0])
    out = np.zeros(noises.count((hits[-1][0] - hits[0][0]) / rate + 3.0))
    strongest, made = max(row[1] for row in hits), set()
    for at, fast_, thing in hits:
        stuff = args.get("material") or _stuff(thing)
        made.add(stuff.lower())
        noises.lay(out, (at - hits[0][0]) / rate, noises.struck(stuff, _size(thing), float(np.clip(fast_ / 7, 0.05, 1)), rng), (fast_ / strongest) ** 1.3)
    words = "{:d} blow{:s} of {:s}, at frames {:s}; the hardest at {:.3g} m/s".format(len(hits), "" if len(hits) == 1 else "s", " and ".join(sorted(made)), _list([row[0] for row in hits]), strongest) + note
    return out[:_ends(out)], hits[0][0], "blows of " + " and ".join(sorted(made)), words, [round(row[0], 2) for row in hits]


def _list(frames):
    frames = [round(f) for f in frames]
    return ", ".join(map(str, frames[:14])) + (" and {:d} more, the last at {:d}".format(len(frames) - 14, frames[-1]) if len(frames) > 14 else "")


def _ends(x):
    on = np.flatnonzero(np.abs(x) > 1e-4 * np.abs(x).max())
    return on[-1] + 1 if len(on) else len(x)


def _around(how):
    """The samples of something that is heard all through a part of the film, from what is remembered of it."""
    if how.get("thunder"):
        return noises._thunder(how["seconds"], how["much"], np.random.default_rng(how["seed"]), how["thunder"])
    x = noises.around(how["kind"], how["seconds"], how["much"], how["seed"])
    return x.mean(axis=1) if how.get("who") else x


def fit_whole():
    """What is meant to be heard in the whole film goes on as long as the film does, also after that has got longer."""
    from . import music
    scene, rate = bpy.context.scene, mixing.rate()
    wanted = (scene.frame_end - scene.frame_start + 1) / rate
    changed = []
    for strip, how in mixing.ours():
        if not how.get("whole") or abs(how["seconds"] - wanted) < 0.3 and abs(how["first"] - scene.frame_start) < 1:
            continue
        how["seconds"], strip_name = wanted, strip.name
        x = music.again(how) if how["role"] == 'MUSIC' else _around(how)
        if how["role"] == 'MUSIC' and how.get("mood") in music.MOODS and how.get("beat"):
            _bars, bar, end = music._plan(wanted, how.get("beats") or music.MOODS[how["mood"]][0])
            how["beat"] = [0.0, round(bar / 4, 5), round(end, 4)]
        if x is not None:
            keep = {key: value for key, value in how.items() if key not in {"set", "moves", "loud", "first"}}
            keep["whole"] = len(x) / noises.RATE > wanted - 0.3  # A song that is shorter than the film cannot fill it.
            mixing.put(strip.name, x, how["role"], scene.frame_start, keep)
            changed.append("{:s} now lasts {:.3g} s, {:s}".format(one_line(strip_name), len(x) / noises.RATE, "as long as the film" if keep["whole"] else "all there is of it"))
    return changed


def follow():
    """Make the sounds again whose moments come out of a movement, if that is not what it was."""
    said = []
    for strip, how in mixing.ours():
        if "asked" not in how:
            continue
        name, things = strip.name, [bpy.context.scene.objects.get(n) for n in how["things"]]
        if None in things:
            continue  # Said when the work is checked.
        try:
            if how["kind"] in FOLLOWS:
                x, first, what, words, marks = _follows(how["kind"], things, how["asked"], how["much"], how["seed"])
            else:
                if how["kind"] == 'FILE' and not os.path.exists(how["file"]):
                    continue
                x = mixing.read(how["file"]) if how["kind"] == 'FILE' else noises.once(how["kind"], how["much"], how["seed"], how["asked"].get("seconds"), how.get("stuff"), how.get("size"))
                x, first, words, marks = _tied(x, things[0], how["asked"]["when"])
                what = how["what"]
        except ToolError as error:
            mixing.take_off(strip)
            said.append("{:s} was taken away: {!s}".format(one_line(name), error))
            continue
        if len(marks) == len(how["marks"]) and np.abs(np.array(marks) - np.array(how["marks"])).max(initial=0) < 0.6:
            continue
        keep = {key: value for key, value in how.items() if key not in {"set", "moves", "loud", "first", "seconds"}}
        keep.update(what=what, marks=marks)
        mixing.put(name, _echo(x, how["asked"], True), how["role"], first, keep)
        said.append("{:s} follows the new movement: {:s}".format(one_line(name), words))
    return said


def _tied(x, thing, when):
    """
    A sound set to what a thing does: ``(samples, first frame, words, marks)``. Not where the file begins comes at that frame, but the
    blow in it, whatever silence or swelling is before that.
    """
    from . import timeline
    scene, rate = bpy.context.scene, mixing.rate()
    marks = timeline.moments(thing, when)
    x = x.mean(axis=1) if x.ndim == 2 else x
    wide = noises.RATE // 200
    loud = np.sqrt((x[:len(x) // wide * wide].reshape(-1, wide) ** 2).mean(axis=1))
    hit = int(np.flatnonzero(loud > (0.05 if when == 'STARTS' else 0.6) * loud.max())[0]) * wide if when != 'GOES_BY' else int(np.convolve(loud, np.ones(20), "same").argmax()) * wide
    out = np.zeros(noises.count((marks[-1] - marks[0]) / rate) + len(x))
    for at in marks:
        noises.lay(out, (at - marks[0]) / rate, x, 1.0)
    first = marks[0] - hit / noises.RATE * rate
    if first < scene.frame_start:
        out = out[int((scene.frame_start - first) / rate * noises.RATE):]
        first = float(scene.frame_start)
    words = "heard when {:s} {:s}, at frame{:s} {:s}".format(one_line(thing.name), {
        'LANDS': "lands", 'EACH_BLOW': "strikes something", 'EACH_STEP': "steps", 'STARTS': "begins to move", 'STOPS': "stops", 'GOES_BY': "goes by"}[when],
        "" if len(marks) == 1 else "s", _list(marks))
    return out, first, words, [round(float(at), 2) for at in marks]


def _echo(x, args, one):
    if args.get("room") and args["room"] != 'NONE':
        x = noises.room(x, args["room"])
        x = x.mean(axis=1) if one else x
    return x


def add_sound(args):
    """The tool ``add_sound``."""
    scene, rate = bpy.context.scene, mixing.rate()
    kind = args.get("kind")
    if args.get("remove"):
        gone = [strip for strip, how in mixing.ours() if how["role"] in {'EFFECT', 'AROUND'} and (not kind or how.get("kind") == kind) and
                (not args.get("name") or args["name"] in {how.get("who"), strip.name}) and ("first_frame" not in args or abs(how["first"] - args["first_frame"]) < 2) and
                (not args.get("label") or strip.name == one_line(args["label"])[:50])]
        if len(gone) > 1 and not any(args.get(key) for key in ("kind", "name", "label")) and "first_frame" not in args:
            raise ToolError("say which one, with label, kind, name or first_frame. There are: " + "; ".join(mixing.listing()))
        if not gone:
            raise ToolError("there is no such sound. There are: " + ("; ".join(mixing.listing()) or "none"))
        names = [one_line(strip.name) for strip in gone]
        for strip in gone:
            mixing.take_off(strip)
        return "took {:s} away. {:s}".format(", ".join(names), mixing.told(mixing.balance())).strip()
    if bool(kind) == bool(args.get("file")):
        raise ToolError("give either kind, or file, a sound of the person's own")
    things = [find(name) for name in ([args["name"]] if args.get("name") else []) + list(args.get("names") or [])]
    much, seed = float(np.clip(args.get("strength", 50), 0, 100)) / 100, int(args.get("seed", 1))
    seconds = args.get("seconds")
    if seconds is not None and not 0.05 <= seconds <= 900:
        raise ToolError("seconds is from 0.05 to 900")
    first = float(args.get("first_frame", scene.frame_start))
    how = {"kind": kind or "FILE", "volume": float(args.get("volume", 100)), "lift": _LIFT.get(kind, 0), "who": things[0].name if things else "", "much": much, "seed": seed}
    if things:
        how["size"] = _size(things[0])
    role, words, title, end = 'EFFECT', "", (kind or "").capitalize(), True
    when, aside = args.get("when"), ""
    if when and (kind in FOLLOWS or kind in noises.AROUND):
        when, aside = None, " {:s} needs no when{:s}.".format(kind, ": it finds its own moments" if kind in FOLLOWS else "")
    if when and (not things or kind in FOLLOWS or kind in noises.AROUND):
        raise ToolError("when needs name, the thing that does it, and a sound that is heard once, or file. STEPS, IMPACTS, ROLLING and ENGINE find their frames without it")
    if kind in FOLLOWS:
        if not things:
            raise ToolError("{:s} needs name, the thing it comes from".format(kind))
        x, first, how["what"], words, how["marks"] = _follows(kind, things, args, much, seed)
        how["things"], how["asked"] = [thing.name for thing in things], {key: args[key] for key in ("first_frame", "seconds", "ground", "material", "room") if key in args}
    elif args.get("file"):
        path = _file(args["file"])
        x = mixing.read(path)
        if seconds:
            x = noises.fades(x[:noises.count(seconds)], 0.002, 0.15)
        role = 'EFFECT' if len(x) < 12 * noises.RATE or when else 'AROUND'
        how["file"] = path
        title, how["what"] = os.path.splitext(os.path.basename(path))[0], "the file " + one_line(os.path.basename(path))
        x = x.mean(axis=1) if things and x.ndim == 2 else x
    elif kind in noises.AROUND:
        lamp = things[0] if things and things[0].type == 'LIGHT' else None
        flashes = _flashes(lamp) if kind == 'THUNDER' and lamp is not None else []
        if kind == 'THUNDER' and lamp is not None and not flashes:
            raise ToolError("{:s} does not flash yet; give it LIGHTNING with move_light first".format(one_line(lamp.name)))
        role = 'AROUND' if kind != 'THUNDER' else 'EFFECT'
        if kind == 'THUNDER' and not flashes and seconds is None and "first_frame" in args:
            x, how["lift"] = noises.clap(much, np.random.default_rng(seed)), 6
        else:
            how["whole"] = seconds is None and "first_frame" not in args and not flashes
            how["seconds"] = float(seconds or max((scene.frame_end + 1 - first) / rate, 1.0))
            if flashes:  # It comes after the light: about 340 metres in a second.
                late = 0.4 + 2.2 * (1 - much)
                how["thunder"], how["who"], first = [(f - scene.frame_start) / rate + late for f in flashes], "", scene.frame_start
                how["seconds"] = how["thunder"][-1] + 7
                words = "thunder {:.2g} s after each of {:d} flashes, at frames {:s}".format(late, len(flashes), _list([f + late * rate for f in flashes]))
            how["loops"] = True
            x = _around(how)
        how["what"], end = kind.lower(), kind == 'THUNDER' and not how.get("loops")
    else:
        if kind in {'SHATTER', 'HIT'}:
            how["stuff"] = args.get("material") or (_stuff(things[0]) if things else 'GLASS' if kind == 'SHATTER' else 'WOOD')
        x = noises.once(kind, much, seed, seconds, how.get("stuff"), how.get("size"))
        if things:
            x = x.mean(axis=1) if x.ndim == 2 else x
            if kind == 'WHOOSH' and "first_frame" not in args and not when:
                at = _goes_by(things[0])
                first = max(at - 0.45 * len(x) / noises.RATE * rate, scene.frame_start)
                words = "whoosh, loudest at frame {:.0f}, when it goes by".format(at)
        how["what"] = kind.lower()
    if when:
        x, first, words, how["marks"] = _tied(x, things[0], when)
        how["things"], how["asked"] = [things[0].name], {key: args[key] for key in ("when", "seconds", "room") if key in args}
    x = _echo(x, args, bool(things))
    title = one_line(args.get("label") or (title + (" of " + things[0].name if things else "")))[:50]
    known = mixing.named(title)
    if known is not None and known[1].get("kind") == how["kind"] and kind not in FOLLOWS and abs(known[1]["first"] - first) >= 1 and "label" not in args:
        number = 2  # The same kind of thing happens again, at another moment.
        while mixing.named("{:s} {:d}".format(title, number)):
            number += 1
        title = "{:s} {:d}".format(title, number)
    fresh = not mixing.ours()
    mixing.put(title, x, role, first, how)
    longer = mixing.make_room(first + len(x) / noises.RATE * rate, fresh) if end else ""
    last = min(first + len(x) / noises.RATE * rate, scene.frame_end + 1)
    if not words:
        words = "{:s} from frame {:.4g} to {:.4g} ({:.3g} s){:s}".format(how["what"], first, last, (last - first) / rate, ", in the whole film" if how.get("whole") else "")
    if things and scene.camera is not None and not how.get("thunder"):
        words += ". It is louder when the camera is near {:s}, and comes from its side".format(one_line(things[0].name))
    return "sound {:s}: {:s}.{:s}{:s} {:s}".format(title, words, aside, longer, mixing.told(mixing.balance()))


def bring(path):
    """A person puts a sound of their own into the film, from the present moment on. A piece of music gives way when somebody speaks."""
    from . import alive, music
    scene = bpy.context.scene
    path = bpy.path.abspath(path)
    if not os.path.isfile(path) or project.kind_of(path) != 'SOUND':
        raise ToolError("Choose a sound: WAV, MP3, OGG or FLAC")
    x = mixing.read(path)
    long_ = len(x) / noises.RATE
    role = 'EFFECT' if long_ < 12 else 'MUSIC'
    first, fresh = scene.frame_current, not mixing.ours()
    empty = fresh and not alive._moves(scene) and not filming.shots() and not mixing.others()
    if role == 'MUSIC':
        first = scene.frame_start if first >= scene.frame_end else first
        if not empty:
            x = music._cut(x, (scene.frame_end + 1 - first) / mixing.rate())
    title = one_line(os.path.splitext(os.path.basename(path))[0])[:46]
    number, name = 2, title
    while mixing.named(name):
        name = "{:s} {:d}".format(title, number)
        number += 1
    how = {"kind": "FILE", "what": "the file " + one_line(os.path.basename(path)), "volume": 100.0, "lift": 0}
    if role == 'MUSIC':
        how.update(file=path, beat=music.beats_of(x), whole=first == scene.frame_start and not empty and len(x) < long_ * noises.RATE)
    mixing.put(name, x, role, first, how)
    if role == 'EFFECT' or empty:
        mixing.make_room(first + len(x) / noises.RATE * mixing.rate(), empty)
    mixing.balance()


def asks(args):
    """Whether a file needs a yes: not if the person attached it or pointed at it."""
    from . import dressing
    return dressing.asks({"files": [args.get("file") or ""]})


def remembered(strip):
    return json.loads(strip[mixing.TAG]) if mixing.TAG in strip else {}


def frames_of(strip):
    """The frames at which something is heard for the first time after a silence, measured in the sound itself. For checks."""
    x = mixing.samples_of(strip)
    x = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    wide = noises.RATE // 200
    loud = x[:len(x) // wide * wide].reshape(-1, wide).max(axis=1)
    rises = np.flatnonzero((loud[1:] > 0.12 * loud.max()) & (loud[1:] > 3.0 * np.maximum(loud[:-1], 1e-6))) + 1
    if len(loud) and loud[0] > 0.12 * loud.max():
        rises = np.concatenate([[0], rises])
    kept = []
    for k in rises:
        if not kept or k - kept[-1] > 30:
            kept.append(int(k))
    return [math.floor(remembered(strip)["first"] + 1e-6) + k * wide / noises.RATE * mixing.rate() for k in kept]
