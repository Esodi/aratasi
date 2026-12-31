# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The sound of a film: every sound lies in the scene's own sequence, packed into the file, and is brought into balance with the others.

Speech is the loudest, effects come next, then music, then what is heard all around. Music and surroundings give way while somebody
speaks, and what belongs to a thing is louder when the camera is near it and comes from the side on which it is seen. What comes out in
the end is measured the way broadcasters do it, not guessed.
"""

import contextlib
import json
import math
import os
import wave

import bpy
import numpy as np

from .. import project
from . import breeze, filming, noises, skeleton
from .base import ToolError, one_line

stale = False  # Whether something was changed that the sounds may have to follow.
latest = ""  # The name of the sound that was put in last, for the measuring afterwards.
TAG = "aratasi_sound"  # On a strip: what it is, as JSON.
RATE = noises.RATE
# How loud each kind is (LUFS), and by how many decibels it gives way to speech.
LOUD = {'SPEECH': -19.0, 'EFFECT': -23.0, 'MUSIC': -26.0, 'AROUND': -33.0}
GIVES_WAY = {'MUSIC': 9.0, 'AROUND': 5.0}
WHOLE = -18.0  # How loud the film as a whole should be.
_FIRST_CHANNEL = {'SPEECH': 1, 'EFFECT': 5, 'AROUND': 13, 'MUSIC': 19}


def rate():
    return filming._rate()


def decibels(value):
    return 20 * math.log10(max(float(value), 1e-9))


# -----------------------------------------------------------------------------
# How loud something is

def _heard(x):
    """As the ear weighs it (ITU-R BS.1770): the head makes high pitches louder, very low ones hardly count."""
    size = noises.fast(len(x))
    z = np.exp(-2j * math.pi * np.fft.rfftfreq(size))
    shelf = (1.53512485958697 - 2.69169618940638 * z + 1.19839281085285 * z * z) / (1 - 1.69065929318241 * z + 0.73248077421585 * z * z)
    low = (1 - 2 * z + z * z) / (1 - 1.99004745483398 * z + 0.99007225036621 * z * z)
    return np.stack([np.fft.irfft(np.fft.rfft(x[:, i], size) * shelf * low, size)[:len(x)] for i in range(x.shape[1])], axis=1)


def _blocks(x):
    """The loudness of every 0.4 seconds, one each 0.1 seconds."""
    x = x[:, None] if x.ndim == 1 else x
    wide, hop = int(0.4 * RATE), int(0.1 * RATE)
    if len(x) < wide:
        x = np.pad(x, ((0, wide - len(x)), (0, 0)))
    power = np.concatenate([np.zeros((1, x.shape[1])), np.cumsum(_heard(x) ** 2, axis=0)])
    starts = np.arange(0, len(x) - wide + 1, hop)
    of = (power[starts + wide] - power[starts]) / wide
    return of.sum(axis=1)  # One channel from the middle comes out of both sides, each with half its power: the same as once.


def _lufs(power):
    return -0.691 + 10 * np.log10(np.maximum(power, 1e-12))


def loudness(x):
    """How loud it is as a whole, in LUFS. What is nearly silent does not count."""
    power = _blocks(x)
    loud = power[_lufs(power) > -70]
    if not len(loud):
        return -90.0
    loud = loud[_lufs(loud) > _lufs(loud.mean()) - 10]
    return float(_lufs(loud.mean()))


def loudest(x):
    """The loudest 0.4 seconds, in LUFS."""
    return float(_lufs(_blocks(x).max()))


# -----------------------------------------------------------------------------
# Strips

def _known(strip):
    try:
        return json.loads(strip[TAG])
    except (KeyError, ValueError, TypeError):
        return None


def ours():
    """All sounds made or brought in here, with what is known of them, in the order of the film."""
    editor = bpy.context.scene.sequence_editor
    found = [(strip, _known(strip)) for strip in editor.strips_all if strip.type == 'SOUND'] if editor is not None else []
    return sorted([(strip, how) for strip, how in found if how], key=lambda row: (row[0].frame_final_start, row[0].name))


def others():
    """Sounds that a person put into the film themselves."""
    editor = bpy.context.scene.sequence_editor
    return [strip for strip in editor.strips_all if strip.type == 'SOUND' and TAG not in strip] if editor is not None else []


def named(name):
    return next((row for row in ours() if row[0].name == name), None)


def _write(path, x):
    x = np.clip(np.atleast_2d(x.T).T, -1, 1)
    with wave.open(path, "wb") as out:
        out.setnchannels(x.shape[1])
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes((x * 32767).round().astype("<i2").tobytes())


def read(path):
    """The samples of a sound file, 48,000 a second."""
    import aud
    try:
        sound = aud.Sound.file(path)
        if int(sound.specs[0]) != RATE:
            sound = sound.resample(RATE, 2)
        x = np.array(sound.data(), np.float32)
    except Exception as error:
        if project.kind_of(path) == 'FILM':
            raise ToolError("nothing is heard in the film {:s}".format(one_line(os.path.basename(path)))) from None
        raise ToolError("{:s} could not be read as sound: {!s}".format(one_line(os.path.basename(path)), one_line(str(error)))) from None
    x = x[:, None] if x.ndim == 1 else x
    if not len(x) or not np.abs(x).max() > 1e-5:
        raise ToolError("{:s} is silent".format(one_line(os.path.basename(path))))
    return x[:, 0] if x.shape[1] == 1 else x[:, :2]


def samples_of(strip):
    """What a strip plays, as it was put in."""
    held = strip.sound.packed_file
    if held is None:
        return read(bpy.path.abspath(strip.sound.filepath))
    path = os.path.join(bpy.app.tempdir, "aratasi_held" + os.path.splitext(strip.sound.filepath)[1])
    with open(path, "wb") as out:
        out.write(held.data)
    try:
        return read(path)
    finally:
        with contextlib.suppress(OSError):
            os.remove(path)


def take_off(strip):
    scene, sound, name = bpy.context.scene, strip.sound, strip.name
    for what in ("volume", "pan"):
        breeze._forget(scene, 'sequence_editor.strips_all["{:s}"].{:s}'.format(bpy.utils.escape_identifier(name), what))
    scene.sequence_editor.strips.remove(strip)
    if sound is not None and not sound.users:
        bpy.data.sounds.remove(sound)


def put(name, x, role, first, how):
    """
    Lay samples into the film from frame ``first`` on, which may lie between two frames. A sound of the same name is replaced.
    ``how`` is what to remember; ``who`` in it is the thing it comes from. Nothing is in balance before :func:`balance`.
    """
    global latest
    scene, latest = bpy.context.scene, name
    old = named(name)
    if old is not None:
        take_off(old[0])
    begins = math.floor(first + 1e-6)
    late = int(round((first - begins) / rate() * RATE))
    if late > 0:
        x = np.concatenate([np.zeros((late,) + x.shape[1:]), x])
    x = x * (0.89 / max(float(np.abs(x).max()), 1e-9))
    folder = os.path.join(bpy.app.tempdir, "sounds")
    os.makedirs(folder, exist_ok=True)
    plain = "".join(c if c.isalnum() or c in " -_" else "_" for c in name).strip()[:60] or "Sound"
    path = os.path.join(folder, plain + ".wav")
    if role in {'MUSIC', 'AROUND'} and len(x) > 8 * RATE:  # Minutes of these would make the file very large.
        import aud
        path = os.path.join(folder, plain + ".ogg")
        both = np.ascontiguousarray(np.stack([x, x], axis=1) if x.ndim == 1 else x, dtype=np.float32)
        aud.Sound.buffer(both, RATE).write(path, RATE, 2, aud.FORMAT_FLOAT32, aud.CONTAINER_OGG, aud.CODEC_VORBIS, 224000)
    else:
        _write(path, x)
    editor = scene.sequence_editor_create()
    long_ = math.ceil(len(x) / RATE * rate())
    taken = {s.channel for s in editor.strips_all if s.frame_final_start < begins + long_ and s.frame_final_end > begins}
    channel = next(c for c in range(_FIRST_CHANNEL[role], 128) if c not in taken)
    strip = editor.strips.new_sound(name, path, channel, begins)
    if strip.name != name:
        strip.name = name
    strip.sound.pack()
    strip.sound.name = name
    with contextlib.suppress(OSError):
        os.remove(path)  # It is in the file now.
    strip.sound.filepath = "//" + os.path.basename(path)
    if x.ndim == 1:
        strip.sound.use_mono = True
    how = {"role": role, "volume": 100.0, "lift": 0.0, **how, "loud": round(loudest(x) if role == 'EFFECT' else loudness(x), 2), "first": float(first), "seconds": round((len(x) - late) / RATE, 3)}
    strip[TAG] = json.dumps(how)
    render = scene.render.ffmpeg
    render.audio_channels, render.audio_mixrate = 'STEREO', RATE
    scene.use_audio = True
    scene.sync_mode = 'AUDIO_SYNC'  # Otherwise the picture falls behind what is heard whenever it plays too slowly.
    return strip


def last_of(role):
    """The frame at which the last sound of a kind ends, or None."""
    ends = [how["first"] + how["seconds"] * rate() for _strip, how in ours() if how["role"] == role]
    return max(ends) if ends else None


# -----------------------------------------------------------------------------
# From where it is heard

def _camera_at(frame):
    scene = bpy.context.scene
    cuts = sorted((m.frame, m.name) for m in scene.timeline_markers if m.camera is not None)
    cameras = {m.name: m.camera for m in scene.timeline_markers if m.camera is not None}
    now = [name for at, name in cuts if at <= frame]
    return cameras[now[-1]] if now else (cameras[cuts[0][1]] if cuts else scene.camera)


def _place(thing):
    rig = skeleton.of(thing) if thing.type in {'MESH', 'ARMATURE'} else None
    if rig is not None and "head" in rig.pose.bones:
        return rig.matrix_world @ rig.pose.bones["head"].head
    if thing.type in {'MESH', 'CURVE', 'FONT'}:
        corners = np.array([c[:] for c in thing.bound_box])
        from mathutils import Vector
        return thing.matrix_world @ Vector(((corners.min(axis=0) + corners.max(axis=0)) / 2).tolist())
    return thing.matrix_world.translation.copy()


def _from(asked):
    """
    For each ``(thing, first, last)``: how far the thing is from the camera and how far to the side, at some frames of the
    film, as ``(frames, metres, sides)``, or None without a camera. All in one pass: the film is put back to its frame only
    once afterwards, which on a heavy scene takes longer than the measuring itself.
    """
    if not asked:
        return []
    scene = bpy.context.scene
    cuts = [m for m in scene.timeline_markers if m.camera is not None]
    cameras = [m.camera for m in cuts] + ([scene.camera] if scene.camera is not None else [])
    moments = []
    for _thing, first, last in asked:
        frames = {int(round(f)) for f in np.linspace(first, last, int(np.clip((last - first) / rate() * 3, 2, 24)))}
        for marker in cuts:
            if first < marker.frame <= last:
                frames |= {marker.frame - 1, marker.frame}
        moments.append(sorted(frames))
    found = []
    with filming.only([*(thing for thing, _first, _last in asked), *cameras]):
        for (thing, _first, _last), frames in zip(asked, moments):
            far, side = [], []
            for frame in frames:
                bpy.context.scene.frame_set(frame)
                camera = _camera_at(frame)
                if camera is None:
                    break
                seen = camera.matrix_world.normalized().inverted() @ _place(thing)
                far.append(seen.length)
                side.append(seen.x / max(seen.length, 1e-6))
            found.append((frames, np.array(far), np.array(side)) if len(far) == len(frames) else None)
    return found


def _where(known):
    """Where the things that are heard are, over the time of their sounds: ``{strip name: what _from says}``."""
    names, asked = [], []
    for strip, how in known:
        thing = bpy.data.objects.get(how.get("who", ""))
        if thing is not None and thing.name in bpy.context.scene.objects:
            names.append(strip.name)
            asked.append((thing, strip.frame_final_start, max(strip.frame_final_end - 1, strip.frame_final_start)))
    return dict(zip(names, _from(asked)))


# -----------------------------------------------------------------------------
# Balance

def _speech():
    """From when to when somebody speaks, short pauses filled."""
    spans = sorted((how["first"], how["first"] + how["seconds"] * rate()) for _strip, how in ours() if how["role"] == 'SPEECH')
    joined = []
    for a, b in spans:
        if joined and a - joined[-1][1] < 1.4 * rate():
            joined[-1][1] = max(joined[-1][1], b)
        else:
            joined.append([a, b])
    return joined


def _curve(strip, how, spans, trim, seen):
    """What a strip's volume and side are over time: ``(frames, volumes, sides)``. ``seen`` is where its thing is."""
    begins, ends = strip.frame_final_start, strip.frame_final_end
    frames, gain, side = [begins], None, None
    if seen is not None:
        frames, far, side = seen
        speech = how["role"] == 'SPEECH'
        size = how.get("size", 1.0)
        # In a film everything near the camera is about equally loud; what is said stays clear further away.
        gain = -np.clip((2.2 if speech else 4.5) * np.log2(np.maximum(far, 0.1) / max(3.0, 3 * size)), 0 if speech else -3, 6 if speech else 20)
        side = np.clip(side * (0.45 if speech else 1.1), -0.9, 0.9)
    falls = GIVES_WAY.get(how["role"], 0.0) if spans else 0.0
    down, up = 0.35 * rate(), 0.8 * rate()
    if falls:
        known = [(a, b) for a, b in spans if b > begins and a < ends]
        marks = sorted({*frames, *(f for a, b in known for f in (a - down, a, b, b + up) if begins <= f <= ends)})
        base = np.interp(marks, frames, gain) if gain is not None else np.zeros(len(marks))
        if side is not None:
            side = np.interp(marks, frames, side)
        under = np.zeros(len(marks))
        for a, b in known:
            under = np.maximum(under, np.interp(marks, (a - down, a, b, b + up), (0, 1, 1, 0)))
        frames, gain = marks, base - falls * under
    if gain is None:
        gain = np.zeros(len(frames))
    level = LOUD[how["role"]] + how["lift"] - how["loud"] + trim + (decibels(how["volume"] / 100) if how["volume"] > 0 else -200)
    return np.array(frames, float), 10 ** ((gain + level) / 20), side


def _set(strip, what, frames, values):
    scene = bpy.context.scene
    path = 'sequence_editor.strips_all["{:s}"].{:s}'.format(bpy.utils.escape_identifier(strip.name), what)
    breeze._forget(scene, path)
    setattr(strip, what, float(values[0]))
    if len(frames) > 1 and np.ptp(values) > 0.02 * max(np.abs(values).max(), 1e-6):
        breeze._write(scene, path, frames, np.asarray(values)[:, None], 0.01 * max(float(np.abs(values).max()), 1e-6))
        return True
    return False


def _by_hand(strip, how):
    """Somebody has drawn the volume of a strip up or down themselves: that stays, relative to the others."""
    if how.get("set") and not how.get("moves") and strip.volume > 0 and abs(strip.volume / how["set"] - 1) > 0.01:
        how["volume"] = round(how["volume"] * strip.volume / how["set"], 2)
        how["set"] = strip.volume


def balance():
    """Bring all sounds into balance with each other and with the camera, and measure what is heard. Returns the facts."""
    known = ours()
    if not known:
        return None
    spans = _speech()
    # A film with nothing but rain in it is not to be as quiet as rain under a conversation.
    trim = float(np.clip(WHOLE - max(LOUD[how["role"]] + how["lift"] for _strip, how in known), -10, 12))
    where = _where(known)
    curves = []
    for strip, how in known:
        _by_hand(strip, how)
        curves.append(_curve(strip, how, spans, trim, where.get(strip.name)))
    # First everything quieter, because a mix that is too loud is cut off and does not say by how much.
    down = 0.1
    for last in (False, True):
        for (strip, how), (frames, volumes, sides) in zip(known, curves):
            how["moves"] = _set(strip, "volume", frames, volumes * down)
            how["set"] = strip.volume
            if sides is not None and strip.sound.use_mono:
                _set(strip, "pan", frames, sides)
            strip[TAG] = json.dumps(how)
        if not last:
            down = min(1.0, down * 10 ** (-1.3 / 20) / max(float(np.abs(heard()).max(initial=0)), 1e-9))
    return measure(spans)


def louder(strip, times):
    """Somebody makes a sound louder or quieter: it stays that way, relative to the others."""
    how = _known(strip)
    if how is None:
        strip.volume = min(max(strip.volume, 0.02) * times, 8.0)
        return
    before = max(how["volume"], 2.0)
    how["volume"] = round(min(max(before * times, 0.0), 400.0), 1)
    times = how["volume"] / before
    path = 'sequence_editor.strips_all["{:s}"].volume'.format(bpy.utils.escape_identifier(strip.name))
    bag = breeze._bag_of(bpy.context.scene)
    curve = bag.fcurves.find(path) if bag is not None else None
    if curve is not None:
        for point in curve.keyframe_points:
            point.co.y *= times
        curve.update()
    strip.volume *= times
    how["set"] = strip.volume
    strip[TAG] = json.dumps(how)


def after_speech():
    """The frame at which the next one may speak: a breath after the last word, or where the film begins."""
    last = last_of('SPEECH')
    return last + 0.35 * rate() if last is not None else bpy.context.scene.frame_start


def shift(strip, frame, quiet=False):
    """
    Somebody puts a sound at another moment. From then on it no longer follows a movement or the length of the film.
    With ``quiet`` more is to come, so that nothing is brought into balance yet.
    """
    how = _known(strip)
    if how is None:
        strip.frame_start += frame - strip.frame_final_start
        return
    by = round(frame - how["first"])
    strip.frame_start += by
    how["first"] += by
    for key in ("asked", "whole"):
        how.pop(key, None)
    strip[TAG] = json.dumps(how)
    if how["role"] in {'SPEECH', 'EFFECT'}:
        hold()
    if not quiet:
        balance()


def touched():
    """After a step that has nothing to do with sound: nothing that is said may be cut off by it. The rest is done in :func:`settle`."""
    global stale
    if not ours():
        return ""
    stale = True
    return hold()


def settle(always=False):
    """
    Let the sounds follow what was changed since: steps and blows come when they happen, what is heard in the whole film goes on to its end,
    and all is in balance for the cameras as they are now. Says what was changed. Never a reason for anything else to fail.
    """
    global stale
    if not (stale or always) or not ours():
        return []
    stale = False
    from . import mouth, picture, sounds
    try:
        for strip, how in ours():
            _by_hand(strip, how)
            strip[TAG] = json.dumps(how)
        hold()
        said = sounds.follow()
        said += sounds.fit_whole()
        balance()
        with contextlib.suppress(ToolError):
            mouth.follow()
        picture.follow()
        return said
    except Exception:
        from .. import hooks
        hooks.record_error("the balance of the sound")
        return []


@contextlib.contextmanager
def _sounds_alone():
    """
    A copy of the scene that holds its sounds and nothing to be seen. Before a mixdown the program works out the whole scene
    at every frame of the film: minutes for a garden full of plants, several times over, while the window does not answer.
    """
    scene = bpy.context.scene.copy()
    try:
        for child in list(scene.collection.children):
            scene.collection.children.unlink(child)
        for thing in list(scene.collection.objects):
            scene.collection.objects.unlink(thing)
        # These would bring things to be seen back in: a camera that follows somebody brings the somebody.
        scene.camera = None
        scene.timeline_markers.clear()
        if scene.rigidbody_world is not None:
            scene.rigidbody_world.collection = scene.rigidbody_world.constraints = None
        with bpy.context.temp_override(scene=scene, view_layer=scene.view_layers[0]):
            yield
    finally:
        bpy.data.scenes.remove(scene)


def heard():
    """The sound of the film as it would be saved: samples in two channels, from the first frame on."""
    path = os.path.join(bpy.app.tempdir, "aratasi_mix.wav")
    with _sounds_alone():
        bpy.ops.sound.mixdown(filepath=path, check_existing=False, relative_path=False, container='WAV', codec='PCM', format='F32', accuracy=1024)
    try:
        import aud
        x = np.array(aud.Sound.file(path).data(), np.float32)
    finally:
        with contextlib.suppress(OSError):
            os.remove(path)
    return x if x.ndim == 2 and x.shape[1] == 2 else np.stack([x.ravel(), x.ravel()], axis=1)


def _part(x, spans):
    start = bpy.context.scene.frame_start
    pieces = [x[max(int((a - start) / rate() * RATE), 0):max(int((b - start) / rate() * RATE), 0)] for a, b in spans]
    return np.concatenate(pieces) if pieces else x[:0]


def measure(spans=None):
    """What is heard in the whole film: loudness, the highest peak, how far speech stands above the rest, and where nothing is heard."""
    spans = _speech() if spans is None else spans
    x = heard()
    facts = {"loudness": loudness(x), "peak": decibels(np.abs(x).max()) if len(x) else -90.0, "above": None, "silent": 0.0}
    power = _lufs(_blocks(x)) if len(x) else np.array([-90.0])
    facts["silent"] = float((power < -60).mean())
    speaking = [strip for strip, how in ours() if how["role"] == 'SPEECH' and not strip.mute]
    if speaking and len(ours()) + len(others()) > len(speaking):
        try:
            for strip in speaking:
                strip.mute = True
            rest = _part(heard(), spans)
        finally:
            for strip in speaking:
                strip.mute = False
        both = _part(x[:], spans)
        if len(both) == len(rest) and len(rest) > RATE // 4:
            alone = both - rest
            facts["above"] = loudness(alone) - max(loudness(rest), -70)
    return facts


def told(facts):
    """The facts in words, with what should be put right."""
    if facts is None:
        return ""
    text = "The whole film now: {:.1f} LUFS, peak {:.1f} dB".format(facts["loudness"], facts["peak"])
    if facts["above"] is not None:
        text += "; speech stands {:.0f} dB above the rest".format(facts["above"])
        if facts["above"] < 7:
            text += ". WARNING: that is hard to understand; give the others less volume"
    if facts["silent"] > 0.25:
        text += "; nothing is heard in {:.0f} % of it".format(100 * facts["silent"])
    return text + "."


def listing():
    """One line for each sound of the film."""
    lines = []
    for strip, how in ours():
        a, b = how["first"], how["first"] + how["seconds"] * rate()
        lines.append("sound {:s} [{:s}]: frames {:.4g} to {:.4g}{:s}{:s}{:s}".format(
            one_line(strip.name), how["role"].lower(), a, b, ", " + how["what"] if how.get("what") else "", ", from " + one_line(how["who"]) if how.get("who") else "",
            ", volume {:.0f} %".format(how["volume"]) if abs(how["volume"] - 100) > 0.5 else "") + (", the computer stands in until the person has recorded it" if how.get("stand_in") else ""))
    for strip in others():
        lines.append("sound {:s}: frames {:d} to {:d}, put in by the person".format(one_line(strip.name), int(strip.frame_final_start), int(strip.frame_final_end)))
    return lines


def make_room(last, fresh=False):
    """The film goes on until ``last``. If it is ``fresh``, and nothing moves in it, this is all there is, and it ends there."""
    from . import alive
    scene, last = bpy.context.scene, math.ceil(last)
    if last > scene.frame_end or fresh and not alive._moves(scene) and not filming.shots() and not others():
        scene.frame_end = max(last, scene.frame_start + 1)
        return " The film now goes to frame {:d}.".format(scene.frame_end)
    return ""


def hold():
    """No later step cuts off what is said, or what is heard at a moment."""
    ends = [how["first"] + how["seconds"] * rate() for _strip, how in ours() if how["role"] in {'SPEECH', 'EFFECT'} and not how.get("loops")]
    return make_room(max(ends)) if ends else ""
