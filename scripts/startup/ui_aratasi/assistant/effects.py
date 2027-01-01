# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The tool ``effect``: what films do with tricks. Things that shatter and explode, sparks, fireworks, magic, energy, and things that
vanish. When and where it happens is found in the scene: when something lands, or where one thing strikes another.
"""

import json
import math

import bpy
import numpy as np
from mathutils import Vector

from .. import desk, materials, motion, stages
from . import blast, breaking, breeze, bursts, energy, filming, physics, picture, skeleton, sounds, timeline
from .base import ToolError, find, one_line, rounded, vector

KINDS = ('SHATTER', 'EXPLOSION', 'PUFF', 'SMOKE', 'SPARKS', 'FIREWORK', 'CONFETTI', 'MAGIC', 'TRAIL', 'BEAM', 'BOLT', 'ENERGY_BALL', 'SHIELD', 'PORTAL', 'AURA',
         'HOLOGRAM', 'DISSOLVE', 'APPEAR', 'SHAKE')
WHEN = ('LANDS', 'STARTS', 'STOPS')
KEPT = "aratasi_effects"
_SHINES = {'EXPLOSION', 'SPARKS', 'FIREWORK', 'MAGIC', 'TRAIL', 'BEAM', 'BOLT', 'ENERGY_BALL', 'SHIELD', 'PORTAL', 'AURA', 'HOLOGRAM', 'DISSOLVE', 'APPEAR'}
_COLORS = {'MAGIC': "#7FC8FF", 'TRAIL': "#7FC8FF", 'BEAM': "#3C8CFF", 'BOLT': "#7F9DFF", 'ENERGY_BALL': "#3F9CFF", 'SHIELD': "#3FA5FF", 'PORTAL': "#FF9A33", 'AURA': "#58A8FF",
           'HOLOGRAM': "#55DDFF", 'DISSOLVE': "#FF9A3C", 'APPEAR': "#7FC8FF", 'SMOKE': "#CFCAC4", 'SPARKS': "#FFB45A", 'FIREWORK': "#FF5A3C"}
_FESTIVE = ("#FF4A3C", "#FFC03C", "#5AFF7A", "#4AA8FF", "#C86AFF", "#FFFFFF")
_CLAY = ("vase", "cup", "mug", "plate", "bowl", "pot", "porcelain", "ceramic", "tile", "egg", "clay", "jar", "amphora")


def _rate():
    return bursts.rate()


def known():
    return json.loads(bpy.context.scene.get(KEPT, "[]"))


def _keep(rows):
    scene = bpy.context.scene
    if rows:
        scene[KEPT] = json.dumps(rows)
    elif KEPT in scene:
        del scene[KEPT]


def _title(kind):
    word, rows = kind.capitalize().replace("_", " "), known()
    number, title = 1, word
    while any(row["title"] == title for row in rows):
        number += 1
        title = "{:s} {:d}".format(word, number)
    return title


def _color(args, kind):
    return tuple(materials.hex_color(args.get("color") or _COLORS.get(kind, "#FFFFFF"))[:3])


def _tones(color):
    """What something that shines in a colour goes through until it is out."""
    light = tuple(0.75 * c + 0.25 * max(color) for c in color)
    return [light, color, tuple(c * 0.35 for c in color)]


# -----------------------------------------------------------------------------
# Taking away

def drop(title):
    """Everything that belongs to an effect, and what it did to other things."""
    scene = bpy.context.scene
    used_before = {action for action in bpy.data.actions if action.users}
    for obj in list(bpy.data.objects):
        if obj.get("aratasi_effect_on") == title:
            energy.give_back(obj)
            del obj["aratasi_effect_on"]
        if obj.get("aratasi_hidden_by") == title:
            del obj["aratasi_hidden_by"]
            for path in ("hide_render", "hide_viewport"):
                breeze._forget(obj, path)
            obj.hide_render = obj.hide_viewport = False
    folders = [c for c in bpy.data.collections if c.get(bursts.TAG) == title]
    for obj in [o for o in bpy.data.objects if o.get(bursts.TAG) == title]:
        data, trees = obj.data, [m.node_group for m in obj.modifiers if m.type == 'NODES']
        used = [slot.material for slot in obj.material_slots if slot.material is not None]
        bpy.data.objects.remove(obj)
        for tree in {t for t in trees if t is not None and not t.users}:
            used += [s.default_value for n in tree.nodes for s in n.inputs if s.type == 'MATERIAL' and s.default_value is not None]
            bpy.data.node_groups.remove(tree)
        if data is not None and not data.users:
            {bpy.types.Mesh: bpy.data.meshes}.get(type(data), bpy.data.lights if isinstance(data, bpy.types.Light) else bpy.data.meshes).remove(data)
        for material in set(used):
            if not material.users and not material.use_fake_user:
                bpy.data.materials.remove(material)
    for folder in folders:
        bpy.data.collections.remove(folder)
    bursts.tidy()
    blast.still(title)
    for action in used_before:  # Of things, lamps and materials that are gone now.
        if not action.users:
            bpy.data.actions.remove(action)
    bpy.context.view_layer.update()
    rows = [row for row in known() if row["title"] != title]
    _keep(rows)
    scene["aratasi_smoke"] = [spot for row in rows for spot in row.get("smoke", ())]
    if not any(row["kind"] in _SHINES for row in rows):
        picture.unglow()


def _hide(obj, title, first):
    """``obj`` is not seen any more from ``first`` on."""
    scene = bpy.context.scene
    obj["aratasi_hidden_by"] = title
    for hidden, frame in ((False, min(scene.frame_start, first) - 1), (True, first)):
        obj.hide_render = obj.hide_viewport = hidden
        obj.keyframe_insert("hide_render", frame=int(frame))
        obj.keyframe_insert("hide_viewport", frame=int(frame))


# -----------------------------------------------------------------------------
# When and where

def _strikes(striker, things, first, last):
    """The moment one thing touches one of the others: ``(frame, place, velocity)``, also between two frames."""
    rig = skeleton.of(striker) if striker.type != 'ARMATURE' else striker
    frames = np.arange(first, last + 1)
    scene, keep = bpy.context.scene, bpy.context.scene.frame_current
    try:
        shapes = [breaking._Shape(obj) for obj in things]
        if rig is None:
            size = motion._bounds(striker)
            radius = float(np.mean(size[1] - size[0])) / 2
            shift = striker.matrix_world.inverted() @ ((size[0] + size[1]) / 2)
            table = np.zeros((len(frames), 1, 3))
            for f, frame in enumerate(frames):
                scene.frame_set(int(frame))
                table[f, 0] = (striker.matrix_world @ shift)[:]
        else:  # Somebody strikes with a hand or a foot, or with the head.
            ends = [rig.pose.bones[name] for name in ("hand.L", "hand.R", "foot.L", "foot.R", "head") if name in rig.pose.bones]
            radius = 0.05 * float(rig.get("aratasi_height", 1.75)) / 1.75
            table = np.zeros((len(frames), len(ends), 3))
            with skeleton.lightly(rig):
                for f, frame in enumerate(frames):
                    scene.frame_set(int(frame))
                    table[f] = [(rig.matrix_world @ bone.tail)[:] for bone in ends]
    finally:
        scene.frame_set(keep)
    best = None
    for f in range(len(frames) - 1):
        for part in range(table.shape[1]):
            a, b = table[f, part], table[f + 1, part]
            for step in range(8):
                spot = Vector(a + (b - a) * step / 8)
                for shape in shapes:
                    near = shape.tree.find_nearest(spot)
                    if near[0] is None:
                        continue
                    if best is None or near[3] - radius < best[0]:
                        best = near[3] - radius, float(frames[f]) + step / 8
                    if near[3] <= radius:
                        return float(frames[f]) + step / 8, np.array(near[0]), (b - a) * _rate()
    raise ToolError("{:s} never touches {:s}: at its nearest, at frame {:.0f}, {:.3g} m are between them. Give it a way that goes through it".format(
        one_line(striker.name), " or ".join(one_line(o.name) for o in things[:4]), best[1] if best else first, best[0] if best else 0))


def _moves(obj):
    return bool(motion.pose_frames(obj)) or obj.rigid_body is not None or any(motion.pose_frames(p) for p in _parents(obj))


def _parents(obj):
    while obj.parent is not None:
        obj = obj.parent
        yield obj


def _moment(args, things, kind):
    """The frame at which it happens, the place where something was struck, how fast that was, and what to say about it."""
    scene = bpy.context.scene
    first, last = scene.frame_start, scene.frame_end
    if args.get("by"):
        striker = find(args["by"])
        frame, place, velocity = _strikes(striker, things, first, last)
        return math.floor(frame), place, velocity, " when {:s} strikes at frame {:.4g} with {:.3g} m/s".format(one_line(striker.name), frame, float(np.linalg.norm(velocity)))
    if "first_frame" in args:
        return args["first_frame"], None, None, ""
    when = args.get("when")
    if when:
        frame = timeline.moments(things[0], when, first, last)[0]
        return math.floor(frame), None, None, " when {:s} {:s}".format(one_line(things[0].name), when.lower())
    if kind == 'SHATTER':
        for thing in things:
            hits = sounds.hits_of([thing], first, last) if _moves(thing) else []
            if hits:
                return math.floor(hits[0][0]), None, None, " when {:s} lands".format(one_line(thing.name))
    return first, None, None, ""


def _middle(obj):
    low, high = motion._whole(obj)
    return (low + high) / 2, max(high - low)


def _place(args, things, kind):
    """The point where it is, and how large what is there is."""
    if "at" in args:
        size = _middle(things[0])[1] if things else 1.0
        return vector(args["at"], "at"), size
    if things:
        boxes = [motion._whole(o) for o in things]
        low = Vector([min(b[0][i] for b in boxes) for i in range(3)])
        high = Vector([max(b[1][i] for b in boxes) for i in range(3)])
        return (low + high) / 2, max(high - low)
    raise ToolError("say where: at, a point, or names")


def _mouth(things):
    """Where smoke comes out: the middle of the highest part, and how wide that is. A chimney may be one piece with its house."""
    points = np.concatenate([physics._points(o) for o in things])
    top = points[:, 2].max()
    rim = points[points[:, 2] > top - 0.03 * max(np.ptp(points, axis=0).max(), 1e-6)]
    low, high = rim.min(axis=0), rim.max(axis=0)
    return Vector(((low[0] + high[0]) / 2, (low[1] + high[1]) / 2, top)), float(min(high[:2] - low[:2]))


def _ground(at, without=()):
    """The height of what is below a place, or None."""
    best = None
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH' or obj in without or bursts.TAG in obj or not obj.visible_get() or not len(obj.data.polygons) or skeleton.LANDMARKS in obj:
            continue
        low, high = motion._bounds(obj)
        if low.x <= at[0] <= high.x and low.y <= at[1] <= high.y and low.z < at[2]:
            into = obj.matrix_world.inverted()
            hit, spot, _normal, _face = obj.ray_cast(into @ Vector(at), (into.to_3x3() @ Vector((0, 0, -1))).normalized())
            if hit:
                height = (obj.matrix_world @ spot).z
                best = height if best is None else max(best, height)
    return best


# -----------------------------------------------------------------------------
# Breaking

def stuff_of(obj):
    """What a thing breaks like."""
    texts = [slot.material.name for slot in obj.material_slots if slot.material is not None] + [obj.name]
    if any(word in text.lower() for text in texts for word in _CLAY):
        return 'CERAMIC'
    if any(word in text.lower().split() for text in texts for word in ("ice", "icicle", "iceberg")):
        return 'ICE'
    found = sounds._named(texts, sounds._WORDS)
    if found in {'GLASS', 'METAL', 'WOOD', 'STONE'}:
        return found
    for slot in obj.material_slots:
        if slot.material is not None and slot.material.node_tree is not None:
            shader = next((n for n in slot.material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
            if shader is not None and not shader.inputs["Transmission Weight"].is_linked and shader.inputs["Transmission Weight"].default_value > 0.5:
                return 'GLASS'
    return 'STONE' if max(obj.dimensions) > 0.8 else 'CERAMIC'


def _way_there(obj, frame):
    """How a thing moves and turns right before a frame: metres a second, and an axis times radians a second."""
    scene = bpy.context.scene
    places, turns = [], []
    for f in (frame - 1, frame):
        scene.frame_set(int(f))
        places.append(obj.matrix_world.translation.copy())
        turns.append(obj.matrix_world.to_quaternion())
    turn = turns[1] @ turns[0].inverted()
    axis, angle = turn.to_axis_angle()
    angle = angle if angle <= math.pi else angle - 2 * math.pi
    return np.array((places[1] - places[0]) * _rate()), np.array(axis * angle * _rate()), np.array(places[1])


def _shatter(title, args, things, first, struck, velocity, *, blast_at=None, blast_size=None, by=None):
    """Break ``things`` at frame ``first``. Returns sentences and warnings, and the last frame of it."""
    scene, chance = bpy.context.scene, np.random.default_rng(int(args.get("seed", 1)))
    for obj in things:
        if skeleton.LANDMARKS in obj or skeleton.of(obj) is not None:
            raise ToolError("{:s} is a person and does not break; DISSOLVE lets somebody vanish".format(one_line(obj.name)))
    keep = scene.frame_current
    seconds = float(args.get("seconds", 4.0))
    if not 0.3 <= seconds <= 30:
        raise ToolError("seconds has to be from 0.3 to 30")
    frames = np.arange(first, first + max(round(seconds * _rate()), 6) + 1)
    ways = {obj: _way_there(obj, first) if _moves(obj) else (np.zeros(3), np.zeros(3), np.array(obj.matrix_world.translation)) for obj in things}
    scene.frame_set(int(first))
    bpy.context.view_layer.update()
    sizes = {obj: max(motion._bounds(obj)[1] - motion._bounds(obj)[0]) for obj in things}
    whole = max(max(motion._bounds(o)[1][i] for o in things) - min(motion._bounds(o)[0][i] for o in things) for i in range(3))
    kinds = {obj: args.get("stuff") or stuff_of(obj) for obj in things}
    share = {obj: sizes[obj] ** 2 for obj in things}
    asked = args.get("pieces")
    if asked is not None and not 1 <= asked <= breaking._MOST:
        raise ToolError("pieces has to be from 1 to {:d}".format(breaking._MOST))
    total = asked or min(int(breaking._HOW[kinds[things[0]]][0] * (1 + 0.35 * (len(things) - 1))), 220)
    pieces, said, warnings, stuffs = [], [], [], []
    given = vector(args["at"], "at") if "at" in args else None
    hit = np.array(blast_at) if blast_at is not None else struck if struck is not None else np.array(given) if given is not None else None
    for obj in things:
        many = max(int(round(total * share[obj] / sum(share.values()))), 1 if asked else 4)
        spot = hit
        if spot is None and np.linalg.norm(ways[obj][0]) > 0.5:  # It breaks where it came down.
            shape = breaking._Shape(obj)
            ahead = shape.points @ (ways[obj][0] / np.linalg.norm(ways[obj][0]))
            spot = shape.points[ahead > ahead.max() - 0.02 * sizes[obj]].mean(axis=0)
        found, held, note = breaking.pieces_of(obj, kinds[obj], many, spot, chance)
        for piece in found:
            piece.hit = spot
        pieces += found
        stuffs += [kinds[obj]] * len(found)
        if note:
            said.append(note)
        if abs(held - 1) > 0.02:
            warnings.append("the pieces of {:s} hold {:.0f} % of it, because its shape is not clean; check_scene tells what is wrong with it".format(one_line(obj.name), 100 * held))
        said.append("{:s} breaks into {:d} pieces like {:s}".format(one_line(obj.name), len(found), kinds[obj].lower()) if len(found) > 1 else "{:s} is thrown in one piece".format(one_line(obj.name)))
    # How fast each piece leaves.
    middles = np.array([p.middle for p in pieces])
    usual = np.mean([p.volume for p in pieces])
    light = np.array([(usual / max(p.volume, 1e-15)) ** (1 / 6) for p in pieces]).clip(0.6, 1.8)
    strength = float(args.get("strength", 60 if blast_at is not None else 45 if struck is not None or given is not None else 25)) / 100
    speeds, spins = np.zeros((len(pieces), 3)), np.zeros((len(pieces), 3))
    fast = 2 * strength * math.sqrt(9.81 * whole)
    for i, piece in enumerate(pieces):
        carried, turning, about = ways[piece.source]
        fell = float(np.linalg.norm(carried))
        speeds[i] = carried + np.cross(turning, piece.middle - about)
        spot = piece.hit if piece.hit is not None else middles.mean(axis=0)
        off = piece.middle - spot
        far = float(np.linalg.norm(off))
        out = off / max(far, 1e-9)
        own = chance.uniform(0.6, 1.4) * light[i]
        if velocity is not None:
            struck_with, reach = float(np.linalg.norm(velocity)), 0.35 * whole
            near = 1 / (1 + (far / reach) ** 2)
            way = np.array(velocity) / max(struck_with, 1e-9)
            aside = float(np.linalg.norm(off - way * (off @ way)))
            # What is right in the way is pushed ahead of what strikes; the rest only gets a share of it.
            pushed = chance.uniform(0.95, 1.2) if aside < 0.55 * by else 0.5 * near * min(own, 1.6)
            speeds[i] += np.array(velocity) * pushed + (out + 0.3 * chance.normal(size=3)) * struck_with * 0.16 * near * min(own, 1.6) * (0.4 + 1.2 * strength)
        elif blast_at is not None:
            near = 1 / (1 + (far / max(0.9 * blast_size, 1e-6)) ** 2)
            speeds[i] += (out + np.array((0, 0, 0.45)) + 0.2 * chance.normal(size=3)) * 1.25 * fast * near * min(own, 1.7)
        elif fell > 0.5 and given is None:  # What it had falling goes to the sides.
            flat = out - carried / fell * (out @ carried) / fell
            speeds[i] = speeds[i] * 0.35 + (flat * chance.uniform(0.4, 1.3) + 0.35 * chance.normal(size=3)) * fell * (0.25 + 0.5 * strength) * own - carried * chance.uniform(0.0, 0.3)
        else:
            near = 1 / (1 + (far / (0.6 * whole)) ** 2) if given is not None else 0.35 + 0.65 * far / max(0.5 * whole, 1e-9)
            speeds[i] += (out + 0.25 * chance.normal(size=3)) * fast * near * own * (1.0 if given is not None else 0.45)
        size = max(piece.volume ** (1 / 3), 1e-4)
        spins[i] = chance.normal(size=3) * min(0.35 * float(np.linalg.norm(speeds[i])) / size, 9.0)
    held = ()
    if "reach" in args:
        spot = hit if hit is not None else middles.mean(axis=0)
        held = [i for i in range(len(pieces)) if np.linalg.norm(middles[i] - spot) > args["reach"]]
        if len(held) == len(pieces):
            raise ToolError("no piece is within {:g} m of {!s}, so nothing would break out; give a larger reach".format(args["reach"], rounded(Vector(spot))))
    named = {**args, "against": args["against"]} if args.get("against") else {}
    # What strikes goes through and has given its push already: it would only be stuck in the pieces.
    still = [o for o in physics._still(things, named) if o.name != args.get("by") and breaking.TAG not in o and bursts.TAG not in o and "aratasi_hidden_by" not in o]
    if not physics._below(things, still) and not held:
        still.append(physics._floor(things))
        said.append("there was nothing below, so there is a ground at z {:.3g} now".format(motion._bounds(still[-1])[1].z))
    table, turned = breaking.let_go(pieces, still, frames, speeds, spins, max(set(stuffs), key=stuffs.count), held)
    scene.frame_set(keep)
    # What came of it is saved as movement of the pieces.
    folder = bpy.data.collections.new("{:s} pieces".format(one_line(things[0].name)))
    folder[bursts.TAG] = title
    bursts.folder().children.link(folder)
    for i, piece in enumerate(pieces):
        obj = bpy.data.objects.new("{:s} piece".format(one_line(piece.source.name)), piece.mesh)
        obj[breaking.TAG], obj[bursts.TAG] = piece.source.name, title
        folder.objects.link(obj)
        obj.location = piece.middle
        obj.rotation_mode = 'QUATERNION'
        if i not in set(held):
            quats = turned[:, i].copy()
            for f in range(1, len(quats)):
                if quats[f] @ quats[f - 1] < 0:
                    quats[f] *= -1
            breeze._write(obj, "location", frames, table[:, i], 2e-4 * whole)
            breeze._write(obj, "rotation_quaternion", frames, quats, 2e-3)
        for hidden, frame in ((True, min(scene.frame_start, first) - 1), (False, first + 1)):
            obj.hide_render = obj.hide_viewport = hidden
            obj.keyframe_insert("hide_render", frame=int(frame))
            obj.keyframe_insert("hide_viewport", frame=int(frame))
    for obj in things:
        _hide(obj, title, first + 1)
    # Told as it was measured.
    free = np.array([i for i in range(len(pieces)) if i not in set(held)])
    bottom = min((motion._bounds(o)[0].z for o in still), default=None)
    fallen = np.zeros(len(free), bool) if bottom is None else table[-1, free, 2] < bottom - 0.5 * whole
    lost = int(fallen.sum())
    if lost < len(free):  # Those that fell past everything only get faster and faster.
        free = free[~fallen]
    steps = np.linalg.norm(np.diff(table[:, free], axis=0), axis=2) * _rate()
    quiet = (steps < 0.03 * max(whole, 0.3)).all(axis=1)
    moving = np.flatnonzero(~quiet)
    rest = int(frames[moving[-1] + 1]) if len(moving) else int(first)
    ends = table[-1, free]
    said.append("the fastest piece flies {:.3g} m/s, at the end they lie over {:.3g} by {:.3g} m{:s}".format(
        float(steps.max()), float(np.ptp(ends[:, 0])), float(np.ptp(ends[:, 1])), ", all still from frame {:d} on".format(rest) if rest < frames[-1] else ""))
    if len(held):
        said.append("{:d} pieces farther than {:g} m stay where they are".format(len(held), args["reach"]))
    if rest >= frames[-1]:
        warnings.append("some pieces still move at frame {:d}; give more seconds".format(int(frames[-1])))
    if lost:
        warnings.append("{:d} of {:d} pieces slide or fly over the edge of what is below and fall on; a larger floor, or less strength, keeps them".format(lost, len(pieces) - len(held)))
    if strength > 0 and len(pieces) > 1:
        _chips(title, pieces, things, first, middles, hit, whole, fast if velocity is None else float(np.linalg.norm(velocity)) * 0.6, stuffs, still, int(args.get("seed", 1)))
    return said, warnings, int(frames[-1])


def _chips(title, pieces, things, first, middles, hit, whole, fast, stuffs, still, seed):
    """The crumbs, which are too many and too small to be worked out one by one, and the dust of what is dusty."""
    at = np.array(hit) if hit is not None else middles.mean(axis=0)
    size = float(np.median([p.volume for p in pieces])) ** (1 / 3)
    floor = _ground(at + np.array((0, 0, 0.02 * whole)), things)
    stuff = max(set(stuffs), key=stuffs.count)
    mesh = pieces[0].mesh
    ink = next((m for m in mesh.materials if m is not None and m.name.startswith("Broken")), next((m for m in mesh.materials if m is not None), None))
    if ink is None:
        ink = breaking._inside_of(stuff, things[0])
    count = {'GLASS': 420, 'ICE': 320, 'WOOD': 200, 'METAL': 60}.get(stuff, 260)
    # Before ``first`` + 1 nothing is seen of them, as of the pieces.
    bursts.burst(title, title + " chips", at, first + 0.5, count=count, life=60.0, material=ink, size=0.09 * size, speed=max(1.3 * fast, 0.8), cone=115, drag=0.6, spread=0.22 * whole,
                 shape='SHARD', floor=floor if floor is not None else (min((motion._bounds(o)[1].z for o in still), default=None)), seed=seed)
    if stuff in {'STONE', 'CERAMIC'} and whole > 0.5:
        color = bpy.data.materials.get(ink.name).diffuse_color[:3]
        blast.fireball(title, title + " dust", Vector(at), 0.75 * whole, first, hot=False, color=tuple(0.4 + 0.45 * c for c in color), seed=seed, dense=0.35, rises=0.5)


# -----------------------------------------------------------------------------
# The others

def _explosion(title, args, things, first, at, size):
    said, warnings, last = [], [], first
    radius = float(args.get("size", 0)) or max(1.4 * size, 0.05) if things else float(args.get("size", 2.0))
    if not 0.001 <= radius <= 5000:
        raise ToolError("size is how far the fire reaches, from 0.001 to 5000 metres")
    seed = int(args.get("seed", 1))
    if things:
        said, warnings, last = _shatter(title, args, things, first, None, None, blast_at=at, blast_size=radius)
    floor = _ground(at + Vector((0, 0, 0.01 * radius)), things)
    _ball, gone = blast.fireball(title, title + " fire", at, radius, first, seed=seed, bright=energy.shine())
    blast.flash(title, title + " flash", at, radius, first, strength=energy.shine())
    quick = 5.2 * math.sqrt(9.81 * radius) ** 0.9
    ink = bursts.glowing(title + " sparks", [(1.0, 0.8, 0.45), (1.0, 0.4, 0.06), (0.8, 0.08, 0.01)], 12 * energy.shine())
    bursts.burst(title, title + " sparks", at, first, count=650, life=0.95 * math.sqrt(max(radius, 0.02)) + 0.35, material=ink, size=0.0026 * radius, speed=quick, cone=110, drag=1.1, streak=1 / 22,
                 floor=floor, spread=0.1 * radius, seed=seed)
    shaken = blast.shake(title, first, min(0.7 + 0.25 * math.sqrt(radius), 3.0), 0.9 * float(args.get("strength", 60)) / 60, at=at, size=radius)
    said.append("the fire reaches {:.3g} m far, is smoke after {:.2g} s, and that is gone at frame {:.0f}".format(radius, 9 * blast.pace(radius), gone))
    desk.now().along.update(camera.name for camera, _much in shaken)
    if shaken:
        said.append("the camera{:s} tremble{:s}".format("s" if len(shaken) > 1 else "", "" if len(shaken) > 1 else "s"))
    camera = bpy.context.scene.camera
    if camera is not None and (camera.matrix_world.translation - at).length < 1.3 * radius:
        warnings.append("the camera is inside the explosion, {:.3g} m from its middle; put it at least {:.3g} m away".format((camera.matrix_world.translation - at).length, 3 * radius))
    return said, warnings, max(last, first + 9 * blast.pace(radius) * _rate())


def _anchor(obj):
    """What an effect around a thing is tied to so that it goes along."""
    rig = skeleton.mover(obj)
    return rig if rig is not None else obj


def _tie(made, obj):
    root = _anchor(obj)
    rig = root if root.type == 'ARMATURE' else None
    bpy.context.view_layer.update()
    place = made.matrix_world.copy()
    made.parent = root
    if rig is not None and skeleton.core(rig) in rig.pose.bones:
        made.parent_type, made.parent_bone = 'BONE', skeleton.core(rig)
    bpy.context.view_layer.update()
    made.matrix_world = place


def _shapes_of(obj):
    """All shapes of a thing or person that are seen, with clothes and hair."""
    root = skeleton.mover(obj)
    family = [obj, *obj.children_recursive] if root is None else [o for o in root.children_recursive]
    return [o for o in dict.fromkeys(family) if o.type in {'MESH', 'CURVES', 'CURVE', 'FONT', 'SURFACE', 'META'} and bursts.TAG not in o and not o.hide_render and hasattr(o.data, "materials")]


def _to(args, things):
    """Where a beam or a flight ends."""
    if args.get("thing"):
        return find(args["thing"])
    if "to" in args:
        return vector(args["to"], "to")
    if len(things) > 1:
        return things[1]
    raise ToolError("say where it goes: thing, the name of what it reaches, or to, a point")


def _point(what):
    return _middle(what)[0] if isinstance(what, bpy.types.Object) else Vector(what)


def _make(kind, title, args, things, first, struck, velocity):
    """Do one effect. Returns sentences, warnings and its last frame."""
    scene, rate = bpy.context.scene, _rate()
    strength = float(args.get("strength", 60)) / 60
    power = strength * energy.shine()
    seed, said, warnings = int(args.get("seed", 1)), [], []
    if kind == 'SHATTER':
        if not things:
            raise ToolError("say in names what breaks")
        thick = 0.3
        if args.get("by"):
            low, high = motion._bounds(find(args["by"]))
            thick = 0.25 if skeleton.of(find(args["by"])) is not None else float(np.mean(high - low))
        return _shatter(title, args, things, first, struck, velocity, by=thick)
    if kind == 'SHAKE':
        seconds = float(args.get("seconds", 1.0))
        done = blast.shake(title, first, seconds, 0.7 * strength)
        desk.now().along.update(camera.name for camera, _much in done)
        if not done:
            raise ToolError("there is no camera that could tremble; make one with film or set_camera first")
        return ["{:s} trembles by {:.2g} degrees and calms down within {:.2g} s".format(one_line(c.name), d, seconds) for c, d in done], [], first + seconds * rate
    keep = scene.frame_current
    scene.frame_set(int(first))
    bpy.context.view_layer.update()
    at, size = _place(args, things, kind)
    if struck is not None and "at" not in args:
        at = Vector(struck)
    color = _color(args, kind)
    seconds = float(args["seconds"]) if "seconds" in args else None
    if seconds is not None and not 0.04 <= seconds <= 600:
        raise ToolError("seconds has to be from 0.04 to 600")
    if kind == 'EXPLOSION':
        scene.frame_set(keep)
        return _explosion(title, args, things, first, at, size)
    if kind == 'PUFF':
        radius = float(args.get("size", 0.6 * size if things else 0.5))
        tone = color if "color" in args else (0.55, 0.52, 0.49)
        _obj, gone = blast.fireball(title, title, at, radius, first, hot=False, color=tone, seed=seed, dense=strength, lasts=seconds)
        return ["a cloud spreads to {:.3g} m and is gone at frame {:.0f}".format(radius, gone)], [], gone
    if kind == 'SMOKE':
        wide = float(args.get("reach", 0.3))
        if things:
            at, opening = _mouth(things)
            at, wide = vector(args["at"], "at") if "at" in args else at, float(args.get("reach", max(0.62 * opening, 0.02)))
        high = float(args.get("size", (14 if wide > 0.12 else 5) * wide))
        if not 1.2 * wide <= high <= 400 * wide:
            raise ToolError("size is how high the smoke rises and reach how wide it is where it comes out; {:.3g} m high does not go with {:.3g} m wide".format(high, wide))
        wind = Vector(vector(args["wind"], "wind")) if "wind" in args else Vector((0, 0, 0))
        obj, speed, far = blast.plume(title, title, at, wide, high, color=color, wind=wind, dense=strength, seed=seed, first=first if "first_frame" in args or args.get("when") else None)
        if things and _moves(things[0]):
            _tie(obj, things[0])
        camera = scene.camera
        if camera is not None and high < 0.03 * (camera.matrix_world.translation - at).length:
            warnings.append("from the camera, {:.3g} m away, it is tiny; give a larger size".format((camera.matrix_world.translation - at).length))
        return ["it comes out {:.3g} m wide at {!s} and rises {:.3g} m high with {:.2g} m/s{:s}, all the time".format(
            wide, rounded(at), high, speed, ", carried {:.3g} m away by the wind".format(far) if far > 0.01 else "")], warnings, max(scene.frame_end, first)
    if kind == 'SPARKS':
        lasts = seconds or 1.5
        reach = float(args.get("size", 1.0))
        ink = bursts.glowing(title, [(1.0, 0.85, 0.55), color, tuple(c * 0.4 for c in color)], 12 * power)
        axis = _point(_to(args, things[:1])) - at if "to" in args or args.get("thing") else Vector((0, 0, 1))
        speed = math.sqrt(2 * 9.81 * reach) * 1.2
        many = int(np.clip(260 * strength * lasts / 0.8, 60, 5000))
        bursts.burst(title, title, at, first, count=many, life=0.8 * math.sqrt(reach), material=ink, size=0.0035 * reach ** 0.5, speed=speed, axis=axis, cone=38 if "to" in args or args.get("thing") else 70,
                     drag=0.5, lasts=lasts, streak=1 / 34, floor=_ground(at, things), seed=seed)
        lamp = blast.flash(title, title + " light", at, 0.35 * reach, first, color=color, strength=0.35 * power, curve=[(t, (0.55 + 0.45 * abs(math.sin(37.7 * t * (1 + 0.3 * math.sin(5 * t))))) if 0 < t < lasts else 0) for t in np.arange(0, lasts + 0.09, 1 / rate)])
        for one in (bpy.data.objects[lamp.name],) if things else ():
            _tie(one, things[0])
        return ["sparks fly up to {:.3g} m far for {:.2g} s".format(reach, lasts)], [], first + (lasts + 0.8) * rate
    if kind == 'FIREWORK':
        times, radius = int(args.get("times", 1)), float(args.get("size", 12.0))
        if not 1 <= times <= 40:
            raise ToolError("times has to be from 1 to 40")
        chance, last = np.random.default_rng(seed), first
        spread = seconds or 0.9 * times
        for i in range(times):
            begins = first + (0 if times == 1 else chance.uniform(0, spread)) * rate
            spot = at + Vector((chance.uniform(-1.6, 1.6) * radius, chance.uniform(-0.6, 0.6) * radius, chance.uniform(-0.5, 0.5) * radius)) * (times > 1)
            own = color if "color" in args else tuple(materials.hex_color(_FESTIVE[(i + seed) % len(_FESTIVE)])[:3])
            climb = 1.1
            opens = begins + climb * rate
            tail = bursts.glowing("{:s} rocket {:d}".format(title, i + 1), [(1.0, 0.85, 0.6), (1.0, 0.5, 0.15), (0.3, 0.05, 0.0)], 6 * power)
            down = _ground(spot)
            start = Vector((spot.x, spot.y, down if down is not None else min(0.0, spot.z - 3 * radius)))
            count = max(int(climb * rate), 2)
            way = [start.lerp(spot, 1 - (1 - k / (count - 1)) ** 2) for k in range(count)]
            bursts.burst(title, "{:s} rocket {:d}".format(title, i + 1), start, begins, count=260, life=0.4, material=tail, size=0.004 * radius, speed=0.06 * radius, lasts=climb, places=way, gravity=1.5, seed=seed + i)
            ink = bursts.glowing("{:s} stars {:d}".format(title, i + 1), _tones(own), 13 * power, twinkle=True)
            bursts.burst(title, "{:s} stars {:d}".format(title, i + 1), spot, opens, count=520, life=2.1, material=ink, size=0.0055 * radius, speed=1.9 * radius, drag=1.75, gravity=2.6, streak=1 / 20, spread=0.02 * radius, seed=seed + 7 * i)
            blast.flash(title, "{:s} light {:d}".format(title, i + 1), spot, 0.8 * radius, opens, color=own, strength=0.8 * power, curve=[(0, 0), (0.05, 1), (0.3, 0.7), (1.2, 0.2), (1.9, 0)])
            last = max(last, opens + 2.1 * rate)
        return ["{:d} rocket{:s} open{:s} {:.3g} m wide around {!s}".format(times, "" if times == 1 else "s", "s" if times == 1 else "", 2 * radius, rounded(at))], [], last
    if kind == 'CONFETTI':
        lasts, reach = seconds or 4.0, float(args.get("size", 3.0))
        tones = [materials.hex_color(args["color"])[:3]] if "color" in args else [materials.hex_color(c)[:3] for c in _FESTIVE]
        from .. import weave
        for i, tone in enumerate(tones):
            ink, _w, shader = weave.material("{:s} {:d}".format(title, i + 1), tuple(tone))
            shader.inputs["Base Color"].default_value, shader.inputs["Roughness"].default_value = (*tone, 1), 0.4
            bursts.burst(title, "{:s} {:d}".format(title, i + 1), at + Vector((0, 0, 0.8 * reach)), first, count=int(540 * strength / len(tones)), life=4.5, material=ink, size=0.011, speed=0.8 * reach, drag=4.0,
                         gravity=6.0, lasts=min(lasts, 4.0), spread=0.7 * reach, shape='SHARD', floor=_ground(at + Vector((0, 0, 0.8 * reach))), seed=seed + i)
        return ["paper rains down within {:.3g} m of {!s}".format(0.7 * reach, rounded(at))], [], first + (lasts + 3) * rate
    if kind == 'MAGIC':
        lasts = seconds or (scene.frame_end - first) / rate
        ink = bursts.glowing(title, _tones(color), 5 * power, twinkle=True)
        if things:
            low, high = motion._whole(_anchor(things[0]) if skeleton.mover(things[0]) is None else things[0])
            wide, tall = max((high - low).xy.length / 2, 0.2 * (high.z - low.z)), high.z - low.z
        else:
            wide = tall = float(args.get("size", 1.0))
            low = high = at
        middle = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))
        made = bursts.burst(title, title, (0, 0, 0), first, count=int(np.clip(340 * strength * (lasts / 2.4 + 0.6), 60, 12000)), life=2.4, material=ink, size=0.0095 * max(tall, wide) ** 0.75, mode='SWIRL', reach=1.1 * wide, tall=1.12 * tall, turns=1.3, lasts=lasts, gravity=0.0, seed=seed)
        made.location = middle
        if things:
            _tie(made, things[0])
        return ["motes of light rise in a whirl {:.3g} m wide and {:.3g} m high{:s}".format(2.2 * wide, 1.12 * tall, " around {:s} and go along with it".format(one_line(things[0].name)) if things else "")], [], first + lasts * rate
    if kind == 'TRAIL':
        if not things:
            raise ToolError("say in names what leaves the trail")
        lasts = seconds or (scene.frame_end - first) / rate
        root = _anchor(things[0])
        frames = np.arange(first, math.ceil(first + lasts * rate) + 1)
        shift = things[0].matrix_world.inverted() @ at if root == things[0] else None
        places = []
        with filming._light_scene():
            for frame in frames:
                scene.frame_set(int(frame))
                places.append((root.matrix_world @ (root.pose.bones[skeleton.core(root)].head if root.type == 'ARMATURE' else shift))[:])
        scene.frame_set(keep)
        far = float(np.linalg.norm(np.diff(np.array(places), axis=0), axis=1).sum())
        if far < 0.05 * size:
            raise ToolError("{:s} does not move in that time, so it leaves no trail; let it move first".format(one_line(things[0].name)))
        ink = bursts.glowing(title, _tones(color), 4 * power, twinkle=True)
        many = int(np.clip(620 * strength * max(lasts, 0.5), 200, 9000))
        bursts.burst(title, title, (0, 0, 0), first, count=many, life=0.9, material=ink, size=0.02 * size, speed=0.35 * size, gravity=0.25 * size, lasts=lasts, places=places, spread=0.3 * size, mode='DRIFT', reach=0.5 * size, seed=seed)
        return ["{:s} leaves a trail over {:.3g} m of its way. It is made for the way it goes now: do this again if that changes".format(one_line(things[0].name), far)], [], frames[-1] + 0.9 * rate
    if kind in {'BEAM', 'BOLT'}:
        start = things[0] if things and "at" not in args else at
        goal = _to(args, things)
        a, b = _point(start), _point(goal)
        far = (b - a).length
        if far < 1e-6:
            raise ToolError("it would begin and end at the same place")
        lasts = seconds or (1.0 if kind == 'BEAM' else 0.5)
        wide = float(args.get("size", 0.018 * far ** 0.7 if kind == 'BEAM' else 0.0035 * far ** 0.8))
        if kind == 'BEAM':
            energy.beam(title, title, start, goal, first, lasts, wide=wide, color=color, strength=power, seed=seed)
            curve = [(0, 0), (0.08, 1), (max(lasts - 0.15, 0.1), 1), (lasts, 0)]
        else:
            energy.bolt(title, title, start, goal, first, lasts, wide=wide, color=color, strength=power, seed=seed)
            curve = [(t, 1 - 0.55 * ((t * 14) % 1) if t < lasts else 0) for t in np.arange(0, lasts + 0.09, 1 / rate)]
        arrives = b
        if isinstance(goal, bpy.types.Object) and goal.type == 'MESH' and len(goal.data.polygons):
            met = breaking._Shape(goal).tree.ray_cast(a, (b - a).normalized(), far)[0]
            arrives = met if met is not None else b
        lamp = blast.flash(title, title + " light", arrives.lerp(a, 0.03), 0.09 * far, first, color=color, strength=0.7 * power, curve=curve)
        if isinstance(goal, bpy.types.Object):
            _tie(lamp, goal)
        said.append("it goes {:.3g} m from {:s} to {:s}{:s}".format(far, one_line(start.name) if isinstance(start, bpy.types.Object) else str(rounded(a)), one_line(goal.name) if isinstance(goal, bpy.types.Object) else str(rounded(b)),
                                                                     ", and follows if they move" if isinstance(start, bpy.types.Object) or isinstance(goal, bpy.types.Object) else ""))
        hidden = _between(a, b, [o for o in (start, goal) if isinstance(o, bpy.types.Object)])
        if hidden is not None:
            warnings.append("{:s} is in its way".format(one_line(hidden.name)))
        return said, warnings, first + lasts * rate
    if kind == 'ENERGY_BALL':
        radius = float(args.get("size", 0.3)) / 2
        lasts = seconds or 3.0
        obj = energy.ball(title, title, at, radius, first, lasts, color=color, strength=power, seed=seed)
        if "to" in args or args.get("thing"):
            goal, frames = _point(_to(args, things[:0])), np.arange(first, math.ceil(first + lasts * rate) + 1)
            t = np.clip((frames - first) / rate / lasts, 0, 1)
            t = np.where(t < 0.3, t * t / 0.3 / 1.7, (t - 0.15) / 0.85)  # It gathers speed at first.
            way = np.array(at)[None] + (np.array(goal) - np.array(at))[None] * t[:, None]
            breeze._write(obj, "location", frames, way, 1e-3 * radius)
            ink = bursts.glowing(title + " tail", _tones(color), 6 * power)
            bursts.burst(title, title + " tail", at, first, count=int(500 * lasts), life=0.5, material=ink, size=0.07 * radius, speed=1.2 * radius, gravity=0.0, lasts=lasts, places=way, spread=0.6 * radius, seed=seed)
            said.append("it flies to {!s} and is there at frame {:d}, with {:.3g} m/s".format(rounded(goal), int(frames[-1]), float(np.linalg.norm(way[-1] - way[-2])) * rate))
        else:
            said.append("it is called {:s} and can be moved with animate or travel".format(one_line(obj.name)))
        return ["a ball of light {:.3g} m wide at {!s} for {:.2g} s".format(2 * radius, rounded(at), lasts)] + said, [], first + lasts * rate
    if kind == 'SHIELD':
        radius = float(args.get("size", 0)) or (0.62 * size * (1.25 if things else 1) if things else 1.5)
        lasts = seconds or (scene.frame_end - first) / rate
        hits = []
        if args.get("against"):
            for name in args["against"]:
                other = find(name)
                frames = np.arange(first, scene.frame_end + 1)
                with filming.only([other]):
                    way = physics._watch([other], frames)[0][:, 0]
                near = np.linalg.norm(way - np.array(at), axis=1) - 0.5 * float(np.mean(motion._bounds(other)[1] - motion._bounds(other)[0]))
                inside = np.flatnonzero((near[1:] <= radius) & (near[:-1] > radius))
                hits += [(int(frames[k + 1]), tuple(way[k + 1] - np.array(at))) for k in inside[:6]]
            scene.frame_set(int(first))
            said.append("it lights up where it is hit, at frame {:s}".format(", ".join(str(f) for f, _p in hits)) if hits else "nothing of that touches it")
        obj = energy.shield(title, title, at, radius, first, lasts, color=color, strength=power, hits=hits, seed=seed)
        if things:
            _tie(obj, things[0])
        blast._only(obj, first, first + lasts * rate)
        return ["a shield {:.3g} m wide around {:s}".format(2 * radius, one_line(things[0].name) if things else str(rounded(at)))] + said, [], first + lasts * rate
    if kind == 'PORTAL':
        radius, lasts = float(args.get("size", 2.2)) / 2, seconds or 4.0
        camera = scene.camera
        looks = _point(_to(args, things[:1])) - at if "to" in args or args.get("thing") else (camera.matrix_world.translation - at) if camera is not None else Vector((0, -1, 0))
        looks.z = 0
        looks = looks.normalized() if looks.length > 1e-6 else Vector((0, -1, 0))
        obj, _lamp = energy.portal(title, title, at, looks, radius, first, lasts, color=color, strength=power, seed=seed)
        ink = bursts.glowing(title + " sparks", _tones(color), 9 * power)
        turn = np.random.default_rng(seed)
        around = turn.uniform(0, 2 * math.pi, 420)
        side = looks.cross(Vector((0, 0, 1))).normalized()
        rim = np.array(at)[None] + radius * 0.9 * (np.cos(around)[:, None] * np.array(side)[None] + np.sin(around)[:, None] * np.array((0, 0, 1.0))[None])
        bursts.burst(title, title + " sparks", (0, 0, 0), first, count=420, life=0.7, material=ink, size=0.006 * radius, speed=1.1 * radius, gravity=3.0 * radius, streak=1 / 30, seed=seed,
                     sources=(rim, turn.uniform(0.35, max(lasts - 0.5, 0.4), 420)))
        ground = _ground(at, ())
        if ground is not None and at.z - radius < ground - 0.02 * radius:
            said.append("its lowest {:.2g} m are in the ground".format(ground - at.z + radius))
        return ["a portal {:.3g} m wide opens at {!s}, looks to {!s}, and is closed at frame {:.0f}".format(2 * radius, rounded(at), rounded(looks), first + lasts * rate)] + said, [], first + lasts * rate
    # What happens to a thing itself.
    if not things:
        raise ToolError("say in names whom or what it happens to")
    lasts = seconds or (2.5 if kind in {'DISSOLVE', 'APPEAR'} else (scene.frame_end - first) / rate)
    shapes = [shape for thing in things for shape in _shapes_of(thing)]
    if not shapes:
        raise ToolError("{:s} has no surface that could do that".format(one_line(things[0].name)))
    if kind == 'AURA':
        solid = [o for o in shapes if o.type == 'MESH']
        energy.aura(title, title, solid, first, lasts, size=size, color=color, strength=power, seed=seed)
        lamp = blast.flash(title, title + " light", at, 0.4 * size, first, color=color, strength=0.15 * power, curve=energy._steady(lasts))
        _tie(lamp, things[0])
        return ["light burns around {:s} and goes along".format(", ".join(one_line(o.name) for o in things[:4]))], [], first + lasts * rate
    taken = next((o for o in shapes if o.get("aratasi_effect_on")), None)
    if taken is not None:
        raise ToolError("{:s} has the effect {:s} already; take that away first with remove, or use another thing".format(one_line(taken.name), taken["aratasi_effect_on"]))
    if kind == 'HOLOGRAM':
        for shape in shapes:
            energy.hologram(title, shape, first, lasts, color=color, strength=power)
        return ["{:s} is seen as a hologram".format(", ".join(one_line(o.name) for o in things[:4]))], [], first + lasts * rate
    appears = kind == 'APPEAR'
    boxes = [motion._bounds(shape) for shape in shapes]
    low, tall = min(b[0].z for b in boxes), max(b[1].z for b in boxes) - min(b[0].z for b in boxes)
    for shape in shapes:
        energy.dissolve(title, shape, first, lasts, color=color, strength=power, appears=appears, seed=seed, span=(low, tall, size))
    chance = np.random.default_rng(seed)
    spots = []
    for thing in things:
        skin = breaking._Shape(thing)
        spots.append(skin.on(int(np.clip(900 * strength / len(things), 60, 4000)), chance))
    spots = np.concatenate(spots)
    births = (0.72 * (spots[:, 2] - low) / max(tall, 1e-9) + 0.18 + chance.normal(0, 0.04, len(spots))) / 1.12 * lasts
    ink = bursts.glowing(title, _tones(color), 7 * power, twinkle=True)
    bursts.burst(title, title, (0, 0, 0), first, count=len(spots), life=1.3, material=ink, size=0.0048 * size, speed=0.16 * size, gravity=-0.35 * size, drag=0.6, mode='DRIFT', reach=0.28 * size, seed=seed,
                 sources=(spots, np.maximum(births, 0.0)))
    if any(_moves(thing) for thing in things):
        said.append("The motes are made for where it is at frame {:d}; it looks best if it stands still meanwhile".format(int(first)))
    scene.frame_set(keep)
    return ["{:s} {:s}, from its lowest point up, until frame {:.0f}".format(", ".join(one_line(o.name) for o in things[:4]), "appears out of nothing" if appears else "vanishes", first + lasts * rate)] + said, [], first + (lasts + 1.3) * rate


def _between(a, b, without):
    """Something that is in the way from one place to another."""
    way = b - a
    for obj in bpy.context.scene.objects:
        if obj.type != 'MESH' or not obj.visible_get() or bursts.TAG in obj or obj in without or any(o in without for o in obj.children_recursive) or any(p in without for p in _parents(obj)) or \
                not len(obj.data.polygons) or len(obj.data.vertices) > 200_000:
            continue
        into = obj.matrix_world.inverted()
        start = into @ a
        goal = into @ b
        hit, spot, _normal, _face = obj.ray_cast(start, (goal - start).normalized(), distance=(goal - start).length)
        if hit:
            share = ((obj.matrix_world @ spot) - a).length / way.length
            if 0.03 < share < 0.97:
                return obj
    return None


# -----------------------------------------------------------------------------
# The tool

def follow(old, new):
    """A thing has another name now."""
    rows = known()
    if any(old in row["names"] for row in rows):
        for row in rows:
            row["names"] = [new if name == old else name for name in row["names"]]
            if row.get("goal") == old:
                row["goal"] = new
        _keep(rows)


def tidy():
    """Take away the effects of things that are gone. Returns what to say about it."""
    objects = bpy.context.scene.objects
    gone = [row for row in known() if row["names"] and not any(name in objects for name in row["names"])]
    for row in gone:
        drop(row["title"])
    return " With it went " + ", ".join(row["title"] for row in gone) + "." if gone else ""


def listing():
    """One line for each effect, for whoever looks at the scene."""
    return ["effect " + told(row) for row in known()] + ["on the picture: " + picture.told(row) for row in picture.listed()]


def faults():
    """What does not fit any more: ``{title: what is wrong}``."""
    scene, found, keep = bpy.context.scene, {}, bpy.context.scene.frame_current
    rows = known()
    try:
        for row in rows:
            missing = [name for name in row["names"] if name not in scene.objects]
            if missing:
                found[row["title"]] = "{:s} is about {:s}, which is not in the scene any more. Take it away with remove.".format(row["title"], ", ".join(map(one_line, missing)))
            elif row["first"] > scene.frame_end or row["last"] < scene.frame_start:
                found[row["title"]] = "{:s} happens at frame {:.0f}, but the film only goes from {:d} to {:d}.".format(row["title"], row["first"], scene.frame_start, scene.frame_end)
            elif row.get("spot"):
                scene.frame_set(int(row["first"]))
                obj = scene.objects[row["names"][0]]
                off = (obj.matrix_world.translation - Vector(row["spot"])).length
                if off > 0.02 * max(max(obj.dimensions), 1e-6):
                    found[row["title"]] = ("{:s} was made for where {:s} was at frame {:.0f}, which is now {:.3g} m elsewhere, so it does not fit any more. Call effect again with "
                                           "the same kind and names.".format(row["title"], one_line(obj.name), row["first"], off))
    finally:
        if scene.frame_current != keep:
            scene.frame_set(keep)
    return found


def told(row):
    return "{:s}{:s}, frames {:.0f} to {:.0f}".format(row["title"], " of " + ", ".join(one_line(n) for n in row["names"][:4]) if row["names"] else "", row["first"], row["last"])


def effect(args):
    """The tool ``effect``."""
    scene, rows = bpy.context.scene, known()
    stages.set_mode('OBJECT')
    kind = args.get("kind")
    names = [find(name).name for name in args.get("names") or ()] if not args.get("remove") else list(args.get("names") or ())
    if args.get("remove"):
        gone = [row for row in rows if (not kind or row["kind"] == kind) and (not names or row["title"] in names or set(names) & set(row["names"])) and
                ("first_frame" not in args or abs(row["first"] - args["first_frame"]) < 1.5)]
        if not gone:
            raise ToolError("there is no such effect. There {:s}".format("are " + "; ".join(told(row) for row in rows) if rows else "is none in this scene"))
        for row in gone:
            drop(row["title"])
        return "took away {:s}; everything is as it was before".format("; ".join(told(row) for row in gone))
    if not kind:
        raise ToolError("say which kind: {:s}".format(", ".join(KINDS)))
    things = [scene.objects[name] for name in names]
    things = [skeleton.body(o) or o if o.type == 'ARMATURE' else o for o in things]
    if kind in {'SHATTER', 'EXPLOSION'} and things:
        things = physics._meshes([o.name for o in things], "break")
    for low, high, key in ((0, 100, "strength"), (1e-4, 1e5, "size"), (1e-4, 1e5, "reach")):
        if key in args and not low <= args[key] <= high:
            raise ToolError("{:s} has to be from {:g} to {:g}".format(key, low, high))
    # The same once more takes the place of what was there. So does breaking something that is broken already.
    again = [row for row in rows if row["kind"] == kind and row["names"] == names and (names and kind in {'SHATTER', 'SMOKE', 'DISSOLVE', 'APPEAR', 'HOLOGRAM', 'AURA', 'SHIELD'} or
                                                                                    abs(row["first"] - args.get("first_frame", scene.frame_start)) < 1.5 and row.get("at") == args.get("at"))]
    again += [row for row in rows if row not in again and {kind, row["kind"]} <= {'SHATTER', 'EXPLOSION'} and set(names) & set(row["names"])]
    for row in again:
        drop(row["title"])
    if again:
        things = [scene.objects[o.name] for o in things]
    title = _title(kind)
    keep = scene.frame_current
    smoke = len(scene.get("aratasi_smoke", []))
    try:
        first, struck, velocity, moment = _moment(args, things, kind)
        said, warnings, last = _make(kind, title, args, things, first, struck, velocity)
    except Exception:
        drop(title)  # Half an effect is worse than none.
        scene.frame_set(keep)
        raise
    scene.frame_set(keep)
    row = {"title": title, "kind": kind, "names": names, "first": float(first), "last": float(last), "smoke": [list(spot) for spot in list(scene.get("aratasi_smoke", []))[smoke:]]}
    if "at" in args:
        row["at"] = args["at"]
    if names and kind in {'SHATTER', 'EXPLOSION', 'TRAIL', 'DISSOLVE', 'APPEAR'}:
        scene.frame_set(int(first))
        row["spot"] = list(things[0].matrix_world.translation)
        scene.frame_set(keep)
    _keep(known() + [row])
    if kind in _SHINES:
        picture.glow()
    longer = ""
    if last > scene.frame_end:
        scene.frame_end = math.ceil(last)
        longer = " The film now goes to frame {:d}.".format(scene.frame_end)
    bpy.context.view_layer.update()
    text = "{:s}{:s} from frame {:.0f}{:s}: {:s}.{:s}".format("instead of the one before, " if again else "", title, first + (1 if kind == 'SHATTER' else 0), moment, "; ".join(said), longer)
    heard = {'EXPLOSION': "add_sound kind EXPLOSION, first_frame {:.0f}".format(first), 'SHATTER': "add_sound kind SHATTER, first_frame {:.0f}, material {:s}".format(
        first, {'CERAMIC': "GLASS", 'ICE': "GLASS"}.get(args.get("stuff") or (stuff_of(things[0]) if things else 'GLASS'), args.get("stuff") or (stuff_of(things[0]) if things else 'GLASS'))),
        'MAGIC': "add_sound kind MAGIC, first_frame {:.0f}".format(first)}.get(kind)
    if heard:
        text += " For its sound: {:s}.".format(heard)
    if warnings:
        text += "\nWARNING: " + ". ".join(warnings) + "."
    return text
