# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What happens in the film, and at which frame: who begins to move and stops, what lands, every step, cut, spoken line and beat.
All of it is measured, so that sounds, gestures and cuts can be set to each other instead of being guessed.
"""

import json

import bpy
import numpy as np

from . import acting, breeze, bursts, effects, face, filming, footage, mixing, physics, picture, skeleton, sounds
from .base import ToolError, find, one_line

_MOST = 60  # Things that are looked at, the largest first.
WHEN = ('LANDS', 'EACH_BLOW', 'EACH_STEP', 'STARTS', 'STOPS', 'GOES_BY')


def _moving():
    """What moves as a whole: not what is only carried along by something else that does."""
    found = []
    for obj in bpy.context.scene.objects:
        if obj.type in {'CAMERA', 'LIGHT'} or bursts.TAG in obj or (not obj.visible_get() or obj.hide_render) and "aratasi_hidden_by" not in obj:
            continue
        rig = obj if obj.type == 'ARMATURE' else None
        if rig is None and (obj.parent is not None or skeleton.mover(obj) is not None):
            continue
        if rig is not None or obj.animation_data is not None and obj.animation_data.action is not None or obj.rigid_body is not None or obj.constraints:
            found.append(obj)
    return sorted(found, key=lambda o: -max(o.dimensions))[:_MOST]


def rests(things, first, last):
    """When things begin to move and when they stop: ``{thing: [[from, to], ...]}``, short halts left out."""
    rate = mixing.rate()
    frames, table = sounds._ways(things, first, last)
    found = {}
    for i, thing in enumerate(things):
        if len(frames) < 2:
            continue
        speed = np.linalg.norm(np.diff(table[:, i], axis=0), axis=1) * rate
        on = speed > max(0.02 * speed.max(), 0.01)
        edges = np.flatnonzero(np.diff(np.concatenate([[0], on.astype(int), [0]])))
        spans = []
        for a, b in zip(edges[::2], edges[1::2]):
            a, b = float(frames[a]), float(frames[min(b, len(frames) - 1)])
            if spans and a - spans[-1][1] < 0.2 * rate:
                spans[-1][1] = b
            elif b - a >= 2:
                spans.append([a, b])
        found[thing] = spans
    return found


def moments(thing, when, first=None, last=None):
    """The frames at which ``when`` is true of a thing. Raises if it never is."""
    scene = bpy.context.scene
    first, last = scene.frame_start if first is None else first, scene.frame_end if last is None else last
    name = one_line(thing.name)
    if when == 'EACH_STEP':
        rig = skeleton.mover(thing) or (thing if thing.type == 'ARMATURE' else None)
        found = [row[0] for row in sounds.steps_of(rig) if first <= row[0] <= last] if rig is not None else []
        missing = "takes no steps"
    elif when in {'LANDS', 'EACH_BLOW'}:
        found = [row[0] for row in sounds.hits_of([thing], first, last)]
        found, missing = found[:1] if when == 'LANDS' else found, "does not strike anything"
    elif when == 'GOES_BY':
        found, missing = [sounds._goes_by(thing)], ""
    else:
        spans = rests([skeleton.mover(thing) or thing], first, last).get(skeleton.mover(thing) or thing, [])
        found, missing = [spans[0][0]] if spans and when == 'STARTS' else [spans[-1][1]] if spans else [], "does not move"
    if not found:
        raise ToolError("{:s} {:s} between frame {:d} and {:d}".format(name, missing, int(first), int(last)))
    return found


def _acts(rig, first, last):
    """What a figure was told to do, with its frames."""
    said = []
    for row in json.loads(rig.get("aratasi_acts", "[]")) if "aratasi_acts" in rig else []:
        if row[1] >= first and row[0] <= last and row[1] <= (acting.last_frame(rig) or 0) + 1:
            said.append((row[0], "{:s}: {:s}, until {:.0f}".format(one_line((skeleton.body(rig) or rig).name), row[2].lower().replace("_", " "), row[1])))
    return said


def over():
    """The last frame at which anything happens in a film with people, or None if that cannot be said: water and wind never end."""
    scene, rate = bpy.context.scene, mixing.rate()
    figures = [o for o in skeleton.people() + [o for o in scene.objects if skeleton.BEAST in o] if not o.hide_render]
    if not figures or any(physics.TAG in o for o in scene.objects):
        return None
    lasts = [scene.frame_start]
    for figure in figures:
        rig = skeleton.mover(figure)
        if rig is not None:
            kept = json.loads(rig[face.TAG]) if face.TAG in rig else {}
            lasts += [row[0] + rate for key in ("faces", "blinks", "looks") for row in kept.get(key, ())]
            lasts.append(acting.last_frame(rig) or 0)  # Its skeleton stands still: the bones move.
    keep = scene.frame_current
    lasts += [spans[-1][1] for spans in rests(_moving(), scene.frame_start, scene.frame_end).values() if spans]
    if scene.frame_current != keep:
        scene.frame_set(keep)
    lasts += [how["first"] + how["seconds"] * rate for _strip, how in mixing.ours() if how["role"] == 'SPEECH']
    lasts += [row["last"] for row in effects.known()]
    return max(lasts)


def _list(frames, most=24):
    return ", ".join("{:.4g}".format(round(f, 1)) for f in frames[:most]) + (" and {:d} more".format(len(frames) - most) if len(frames) > most else "")


def timeline(args):
    """The tool ``timeline``."""
    scene, rate = bpy.context.scene, mixing.rate()
    first, last = int(args.get("first_frame", scene.frame_start)), int(args.get("last_frame", scene.frame_end))
    if last <= first:
        raise ToolError("last_frame has to be after first_frame")
    things = [find(name) for name in args.get("names") or []] or _moving()
    things = list(dict.fromkeys(skeleton.mover(thing) or thing for thing in things))
    rows = []
    if things:
        spans = rests(things, first, last)
        rigs = [thing for thing in things if thing.type == 'ARMATURE']
        for thing in things:
            body = skeleton.body(thing) if thing.type == 'ARMATURE' else None
            name = one_line((body or thing).name)
            for a, b in spans.get(thing, [])[:12]:
                rows.append((a, "{:s} begins to move{:s}".format(name, ", until {:.0f}".format(b) if b < last else ", to the end")))
        for rig in rigs:
            steps = [row[0] for row in sounds.steps_of(rig) if first <= row[0] <= last]
            if steps:
                rows.append((steps[0], "{:s} steps at {:s}".format(one_line((skeleton.body(rig) or rig).name), _list(steps))))
            rows += _acts(rig, first, last)
        loose = [thing for thing in things if thing not in rigs]
        blows = {}
        for at, fast, thing in sounds.hits_of(loose, first, last) if loose else []:
            blows.setdefault(thing.name, []).append((at, fast))
        for name, hits in blows.items():
            rows.append((hits[0][0], "{:s} strikes something at {:s} (hardest {:.3g} m/s)".format(one_line(name), _list([h[0] for h in hits]), max(h[1] for h in hits))))
    for begins, ends, camera in filming.shots():
        if ends >= first and begins <= last:
            rows.append((begins, "cut to {:s}, until {:d}".format(one_line(camera.name), int(ends))))
    for lamp in scene.objects:
        if lamp.type == 'LIGHT':
            flashes = [f for f in sounds._flashes(lamp) if first <= f <= last] if breeze._bag_of(lamp.data) is not None and lamp.get("aratasi_light", "") == 'LIGHTNING' else []
            if flashes:
                rows.append((flashes[0], "{:s} flashes at {:s}".format(one_line(lamp.name), _list(flashes))))
    real = footage.known()
    if real is not None:
        rows.append((scene.frame_start, "the real film {:s} runs behind the scene".format(real["name"])))
    for row in effects.known():
        if row["last"] >= first and row["first"] <= last:
            rows.append((row["first"], "effect {:s}{:s}, until {:.0f}".format(row["title"], " of " + ", ".join(map(one_line, row["names"][:4])) if row["names"] else "", row["last"])))
    for row in picture.listed():
        if "first" in row and row["first"] <= last and row.get("last", last) >= first:
            rows.append((row["first"], "on the picture: " + picture.told(row)))
    for strip, how in mixing.ours():
        a, b = how["first"], how["first"] + how["seconds"] * rate
        if b < first or a > last:
            continue
        if how["role"] == 'SPEECH':
            words = [(a + at * rate, word) for at, _to, word in how.get("words", [])]
            rows.append((a, "{:s} speaks until {:.0f}{:s}".format(one_line(how.get("speaker") or "a voice"), b, ": " + ", ".join(
                "{:s} {:.0f}".format(one_line(word), at) for at, word in words[:40]) if words else "")))
        elif how.get("beat"):
            beats = np.arange(a + how["beat"][0] * rate, min(a + how["beat"][2] * rate, last), how["beat"][1] * rate)
            rows.append((a, "{:s} until {:.0f}: a beat every {:.4g} frames, the first beats of the bars at {:s}{:s}".format(
                one_line(strip.name), b, how["beat"][1] * rate, _list(list(beats[::4])), ", the last chord at {:.0f}".format(a + how["beat"][2] * rate) if not how.get("file") else "")))
        elif how.get("marks") and how.get("kind") not in {'ENGINE', 'ROLLING'}:
            rows.append((a, "sound {:s} at {:s}".format(one_line(strip.name), _list(how["marks"]))))
        else:
            rows.append((a, "sound {:s} until {:.0f}".format(one_line(strip.name), b)))
    if not rows:
        return "nothing happens between frame {:d} and {:d}: nothing moves, and no shots or sounds are there yet".format(first, last)
    rows.sort(key=lambda row: row[0])
    return "What happens from frame {:d} to {:d}, at {:.4g} frames a second:\n{:s}".format(
        first, last, rate, "\n".join("- {:.4g}: {:s}".format(round(at, 1), text) for at, text in rows[:120]))
