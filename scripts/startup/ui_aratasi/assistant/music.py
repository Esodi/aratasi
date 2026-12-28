# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Music for a film, composed and played here: chords, a bass, a tune whose first idea comes back, drums. It has exactly the length of the
film: it begins sparsely, grows, and its last chord comes in time to fade away with the last picture. No recording by anybody is used.
"""

import math
import os

import bpy
import numpy as np

from . import mixing, noises
from .base import ToolError, one_line

MAJOR, MINOR, DORIAN, LYDIAN = (0, 2, 4, 5, 7, 9, 11), (0, 2, 3, 5, 7, 8, 10), (0, 2, 3, 5, 7, 9, 10), (0, 2, 4, 6, 7, 9, 11)
# Beats a minute, scale, the lowest note, chords of the first and the second part (steps of the scale), who plays what and by how many
# decibels louder (found by measuring each alone: the tune is to lie 6 to 8 above what goes with it), how much echo.
MOODS = {
    'CALM': (72, MAJOR, 48, (0, 4, 5, 3), (3, 0, 3, 4), dict(pad=("strings", -7), figure=("piano", -4), bass=("soft", -4), tune=("piano", +5)), 0.30),
    'HAPPY': (116, MAJOR, 50, (0, 3, 4, 0), (5, 3, 0, 4), dict(figure=("pluck", -1), bass=("round", -4), tune=("bell", +2), drums=("light", -1), pad=("strings", -7)), 0.16),
    'SAD': (62, MINOR, 45, (0, 5, 2, 6), (3, 0, 5, 4), dict(pad=("strings", -7), figure=("piano", -4), bass=("soft", -4), tune=("strings", +6)), 0.34),
    'EPIC': (92, MINOR, 43, (0, 5, 2, 6), (0, 3, 5, 6), dict(pad=("brass", -7), pulse=("strings", -3), bass=("deep", -7), tune=("brass", +6), drums=("big", -3)), 0.34),
    'ACTION': (138, MINOR, 40, (0, 0, 5, 6), (3, 3, 5, 6), dict(pulse=("synth", -3), bass=("synth", -6), pad=("brass", -4), drums=("hard", -2)), 0.18),
    'TENSE': (104, MINOR, 40, (0, 0, 1, 0), (0, 5, 1, 4), dict(pulse=("strings", +0), bass=("deep", -7), pad=("strings", -3), drums=("ticking", -2)), 0.28),
    'ROMANTIC': (66, MAJOR, 48, (0, 5, 3, 4), (3, 4, 2, 5), dict(pad=("strings", -7), figure=("piano", -4), bass=("soft", -4), tune=("strings", +6)), 0.36),
    'FUNNY': (124, MAJOR, 48, (0, 4, 0, 4), (3, 0, 4, 0), dict(figure=("short", +3), bass=("round", -5), tune=("short", +10), drums=("blocks", +13)), 0.12),
    'DREAMY': (78, LYDIAN, 48, (0, 1, 0, 4), (5, 1, 3, 0), dict(pad=("strings", -7), figure=("bell", -5), bass=("soft", -4), tune=("bell", +4)), 0.45),
    'ELECTRONIC': (120, DORIAN, 45, (0, 5, 3, 4), (3, 5, 0, 6), dict(pad=("strings", -7), pulse=("synth", -6), figure=("synth", -2), bass=("synth", -5), drums=("club", -1)), 0.16),
    'SCARY': (56, MINOR, 38, (0,), (0,), {}, 0.5)}
KEYS = {name: i for i, name in enumerate(("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"))}
_RHYTHMS = (  # In eighths over two bars: where a note begins and how long it is.
    ((0, 3), (3, 1), (4, 2), (6, 2), (8, 6)), ((0, 2), (2, 2), (4, 3), (7, 1), (8, 4), (12, 3)), ((0, 4), (4, 2), (6, 2), (8, 3), (11, 1), (12, 4)),
    ((0, 1), (1, 1), (2, 2), (4, 4), (8, 1), (9, 1), (10, 2), (12, 4)), ((0, 6), (6, 2), (8, 8)))
_LONGEST = 600


def hertz(note):
    return 440.0 * 2 ** ((note - 69) / 12)


class _Band:
    """Whoever plays. A note that was played once is not worked out again."""

    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)
        self.known = {}

    def note(self, player, note, seconds):
        key = player, int(note), round(seconds, 2)
        if key not in self.known:
            self.known[key] = _PLAYERS[player](hertz(note), key[2], np.random.default_rng(int(note) * 7 + 1))
        return self.known[key]

    def drum(self, name):
        if name not in self.known:
            self.known[name] = _DRUMS[name](np.random.default_rng(3))
        return self.known[name]


def _tones(pitch, seconds, tail, parts):
    """A sum of pitches: ``parts`` gives each its multiple, loudness and how soon it dies away (or None)."""
    t = noises.clock(seconds + tail)
    out = np.zeros(len(t))
    for times, gain, last in parts:
        f = pitch * times
        if f < 15000:
            out += gain * np.sin(2 * math.pi * f * t + times) * (np.exp(-6.9 * t / last) if last else 1)
    return out, t


def _piano(pitch, seconds, rng):
    long_ = 7.0 * (220 / pitch) ** 0.55
    x, t = _tones(pitch, seconds, 0.35, [(k * math.sqrt(1 + 0.0004 * k * k), k ** -1.35 * (0.6 if k % 7 == 0 else 1), max(long_ / (1 + 0.45 * k), 0.12)) for k in range(1, 13)])
    noises.lay(x, 0, noises.burst(0.03, 300, 2500, rng), 0.12)
    return x * np.minimum(t / 0.003, 1) * np.where(t > seconds, np.exp(-14 * (t - seconds)), 1)


def _pluck(pitch, seconds, _rng, short=1.0):
    x, t = _tones(pitch, max(seconds, 0.3), 0.3, [(k, 1 / k ** 1.1, short * 1.5 / (1 + 0.35 * k) * (330 / pitch) ** 0.4) for k in range(1, 14)])
    return x * np.minimum(t / 0.0015, 1)


def _bellish(pitch, seconds, _rng):
    x, t = _tones(pitch, max(seconds, 0.6), 1.2, [(1, 1, 2.6), (2.0, 0.3, 1.8), (3.01, 0.32, 1.0), (4.2, 0.1, 0.7), (5.43, 0.12, 0.4)])
    return x * np.minimum(t / 0.002, 1)


def _wave(pitch, parts):
    """One swing of a tone with these overtones, ``{which: how loud}``, to be read out as often as needed: far quicker than adding them up."""
    turn = 2 * math.pi * np.arange(8192) / 8192
    return sum((gain * np.sin(k * turn) for k, gain in parts.items() if k * pitch < 9000), np.zeros(8192))


def _read(table, turns):
    return table[(turns * 8192).astype(np.int64) & 8191]


def _strings(pitch, seconds, rng):
    tail = 0.5
    t = noises.clock(seconds + tail)
    out = np.zeros(len(t))
    table = _wave(pitch, {k: 1 / k / (1 + (k * pitch / 2300) ** 2) ** 0.5 for k in range(1, 12)})
    for _player in range(4):
        sway = 1 + 0.0028 * np.sin(2 * math.pi * rng.uniform(4.6, 5.8) * t + rng.uniform(0, 6)) * np.minimum(t / 0.6, 1)
        out += _read(table, np.cumsum(pitch * (1 + rng.uniform(-0.0035, 0.0035)) * sway) / noises.RATE + rng.uniform(0, 1))
    up = min(0.28, seconds * 0.4)
    return out * np.minimum(t / up, 1) ** 1.3 * np.where(t > seconds, np.maximum(1 - (t - seconds) / tail, 0) ** 1.6, 1)


def _brass(pitch, seconds, rng):
    tail = 0.25
    t = noises.clock(seconds + tail)
    out = np.zeros(len(t))
    # The high ones come in last, which is what makes it brass.
    groups = [(_wave(pitch, {k: 1 / k ** 0.9 / (1 + (k * pitch / 1900) ** 2) ** 0.6 for k in range(a, b)}), 1 - np.exp(-t / (0.03 + 0.014 * (a + b - 1) / 2)))
              for a, b in ((1, 3), (3, 6), (6, 14))]
    for _player in range(3):
        turns = pitch * (1 + rng.uniform(-0.003, 0.003)) * t + rng.uniform(0, 1)
        for table, comes in groups:
            out += _read(table, turns) * comes
    return out * np.where(t > seconds, np.maximum(1 - (t - seconds) / tail, 0) ** 1.4, 1)


def _synth(pitch, seconds, _rng):
    tail = 0.08
    t = noises.clock(seconds + tail)
    out = np.zeros(len(t))
    for k in range(1, 18):
        if k * pitch < 10000:
            out += np.sin(2 * math.pi * k * pitch * t) / k * np.exp(-0.55 * k * t) + 0.5 * np.sin(2 * math.pi * k * pitch * 1.006 * t) / k * np.exp(-0.55 * k * t)
    return out * np.minimum(t / 0.004, 1) * np.where(t > seconds, np.maximum(1 - (t - seconds) / tail, 0), 1)


def _low(parts, up, down):
    def play(pitch, seconds, _rng):
        x, t = _tones(pitch, seconds, 0.15, parts)
        return x * np.minimum(t / up, 1) * np.exp(-down * t) * np.where(t > seconds, np.maximum(1 - (t - seconds) / 0.15, 0), 1)
    return play


_PLAYERS = {'piano': _piano, 'pluck': _pluck, 'short': lambda p, s, r: _pluck(p, min(s, 0.18), r, 0.28), 'bell': _bellish, 'strings': _strings, 'brass': _brass, 'synth': _synth,
            'soft': _low(((1, 1, None), (2, 0.35, None), (3, 0.1, None)), 0.04, 0.35), 'round': _low(((1, 1, None), (2, 0.5, 0.8), (3, 0.3, 0.5), (4, 0.15, 0.3)), 0.004, 1.6),
            'deep': _low(((1, 1, None), (2, 0.6, None), (3, 0.35, None), (4, 0.2, None), (5, 0.12, None)), 0.03, 0.25)}


def _kick(_rng):
    t = noises.clock(0.32)
    return np.sin(2 * math.pi * (46 * t + 95 * (1 - np.exp(-28 * t)) / 28)) * np.exp(-11 * t)


def _taiko(rng):
    t = noises.clock(1.1)
    x = np.sin(2 * math.pi * (52 * t + 40 * (1 - np.exp(-14 * t)) / 14)) * np.exp(-4.2 * t)
    noises.lay(x, 0, noises.burst(0.09, 80, 1600, rng), 0.5)
    return x


def _snare(rng):
    x = noises.ring([185, 330], [0.14, 0.1], [0.7, 0.4], 0.24)
    noises.lay(x, 0, noises.burst(0.2, 900, 8500, rng, 0.0005), 0.6)
    return x


def _clap(rng):
    x = np.zeros(noises.count(0.25))
    for at in (0, 0.011, 0.023):
        noises.lay(x, at, noises.burst(0.02 if at < 0.02 else 0.17, 800, 5500, rng, 0.0005), 0.8)
    return x


_DRUMS = {'kick': _kick, 'taiko': _taiko, 'snare': _snare, 'clap': _clap, 'hat': lambda r: noises.burst(0.05, 6500, 15000, r, 0.0005) * 0.7,
          'open': lambda r: noises.burst(0.26, 6000, 14000, r, 0.0005) * 0.6, 'shaker': lambda r: noises.burst(0.07, 4500, 12000, r, 0.02) * 0.6,
          'block': lambda r: noises.struck('WOOD', 0.12, 0.7, r) * 0.7, 'high block': lambda r: noises.struck('WOOD', 0.08, 0.7, r) * 0.6, 'tick': lambda r: noises.struck('WOOD', 0.05, 0.4, r) * 0.4}
# In sixteenths of a bar: who strikes when, and how loud. The number is from which stage of the build-up on.
_BEATS = {
    'light': ((1, 'shaker', (0, 2, 4, 6, 8, 10, 12, 14), 0.22), (2, 'kick', (0, 8), 0.7), (2, 'clap', (4, 12), 0.38), (3, 'hat', (2, 6, 10, 14), 0.25)),
    'big': ((2, 'taiko', (0, 8), 0.8), (3, 'taiko', (3, 6, 11, 14), 0.5), (3, 'snare', (12, 13, 14, 15), 0.14)),
    'hard': ((1, 'hat', tuple(range(0, 16, 2)), 0.2), (1, 'kick', (0, 6, 8), 0.8), (2, 'snare', (4, 12), 0.6), (3, 'taiko', (0, 10), 0.6)),
    'ticking': ((1, 'tick', tuple(range(0, 16, 2)), 0.5), (2, 'taiko', (0,), 0.5), (3, 'taiko', (6, 14), 0.4)),
    'blocks': ((1, 'block', (0, 8), 0.5), (1, 'high block', (4, 12, 14), 0.4), (3, 'shaker', (2, 6, 10), 0.25)),
    'club': ((1, 'hat', (2, 6, 10, 14), 0.25), (2, 'kick', (0, 4, 8, 12), 0.85), (2, 'clap', (4, 12), 0.45), (3, 'open', (2, 10), 0.2))}


def _dread(length, rng, low):
    """No tune and no beat: something deep that breathes, tones that rub against each other, and now and then a blow."""
    out = np.zeros((noises.count(length), 2))
    t = noises.clock(length)
    for i, note in enumerate((low, low + 1, low + 7, low + 12.3)):
        turn = 2 * math.pi * hertz(note) * t * (1 + 0.0006 * i)
        tone = sum(np.sin(k * turn + i) / k ** 1.5 for k in range(1, 6))
        swell = noises.slow(length, 5.0, rng) ** 1.5
        noises.lay(out, 0, tone * swell, 0.32 / (1 + 0.5 * i), (-0.5, 0.5, -0.2, 0.3)[i])
    at = rng.uniform(1.5, 3)
    while at < length - 2.5:
        what = rng.integers(3)
        if what == 0:
            noises.lay(out, at, _taiko(rng), 0.9)
        elif what == 1:  # High strings, too close together.
            top = low + 48 + rng.integers(0, 5)
            for step in (0, 1.06):
                noises.lay(out, at, _strings(hertz(top + step), 1.6, rng), 0.06, rng.uniform(-0.8, 0.8))
        else:
            swell = _strings(hertz(low + 24 + rng.integers(0, 2)), 1.6, rng)
            noises.lay(out, at, swell[::-1], 0.12, rng.uniform(-0.6, 0.6))
        at += rng.uniform(2.2, 5.5)
    return out


def _plan(length, beats):
    """``(bars, seconds of a bar, when the last chord comes)``: whole bars, and an ending that has time to fade away."""
    bar = 240 / beats
    rest = float(np.clip(0.16 * length, min(1.2, 0.4 * length), 4.0))
    bars = max(round((length - rest) / bar), 1)
    fitted = (length - rest) / bars
    if not 0.86 < fitted / bar < 1.16 and bars > 1:  # Let the last chord ring longer or shorter instead of rushing.
        fitted = float(np.clip(fitted, 0.86 * bar, 1.16 * bar))
    elif bars == 1:
        fitted = min(fitted, bar * 1.16)
    return bars, fitted, bars * fitted


def compose(mood, length, seed=1, key=None, beats=None):
    """The samples of a piece of ``length`` seconds in two channels, and what it is, in numbers."""
    usual, scale, low, first, second, who, echo = MOODS[mood]
    if key is not None:
        low += (KEYS[key] - low + 6) % 12 - 6
    band = _Band(seed)
    rng = band.rng
    out = np.zeros((noises.count(length), 2))
    if mood == 'SCARY':
        out = _dread(length, rng, low)
        x = noises.room(out, 'CAVE', echo, tail=False)
        return noises.fades(x, min(1.5, length / 4), min(2.5, length / 3)), {"bars": 0, "beats": 0, "last": length}
    gains = {part: _EVEN.get(player, 1.0) * 10 ** (more / 20) for part, (player, more) in who.items()}
    who = {part: player for part, (player, _more) in who.items()}
    bars, bar, last = _plan(length, beats or usual)
    eighth = bar / 8

    def pitch(step, octave=0):
        return low + 12 * octave + 12 * (step // 7) + scale[step % 7]

    def play(part, at, note, seconds, gain, pan=0.0):
        noises.lay(out, max(at + rng.normal(0, 0.004), 0), band.note(who[part], note, seconds), gain * rng.uniform(0.92, 1.06) * gains[part], pan)

    def stage(b):
        """How much is going on, from 1 to 3."""
        p = b / bars
        if bars < 5:
            return 2 if bars < 3 or b else 1
        return 1 if p < 0.14 else 2 if p < 0.45 else 1 if bars >= 16 and p < 0.55 else 3
    rhythm, answer = (_RHYTHMS[i] for i in rng.choice(len(_RHYTHMS), 2, replace=False))
    contour = np.cumsum(rng.choice((-2, -1, -1, 0, 1, 1, 2), 16))
    contour -= int(contour.mean())
    for b in range(bars):
        part = second if (b // 4) % 4 == 2 else first
        root, now = part[b % len(part)], stage(b)
        chord, at = (root, root + 2, root + 4), b * bar
        if "pad" in who and (now > 1 or "figure" not in who):
            for i, step in enumerate(chord):
                play("pad", at, pitch(step, 1), bar * 0.98, (0.20 + 0.06 * now) * (0.6 if who["pad"] == "brass" and now < 3 else 1), (-0.4, 0.1, 0.45)[i])
        if "bass" in who and (now > 1 or b % 2 == 0):
            if who["bass"] in {"soft", "deep"}:
                play("bass", at, pitch(root, -1) if low > 44 else pitch(root), bar * 0.96, 0.62)
            else:
                for k in (0, 3, 4, 6) if now > 2 else (0, 4):
                    play("bass", at + k * eighth, pitch(root + (4 if k == 6 else 0), -1 if low > 44 else 0), eighth * 1.6, 0.6)
        if "figure" in who:
            order = (0, 1, 2, 3, 2, 1, 2, 1) if now > 1 else (0, 2, 1, 2)
            for k, i in enumerate(order):
                step = (*chord, root + 7)[i]
                every = bar / len(order)
                play("figure", at + k * every, pitch(step, 1 if who["figure"] != "bell" else 2), every * 1.7, 0.26 + 0.04 * now + (0.06 if k == 0 else 0), -0.35 + 0.1 * i)
        if "pulse" in who:
            for k in range(8 if now < 3 or eighth < 0.16 else 16):
                every = bar / (8 if now < 3 or eighth < 0.16 else 16)
                play("pulse", at + k * every, pitch(chord[(0, 0, 2, 0, 1, 0, 2, 0)[k % 8]], 0 if low > 42 else 1), every * 0.7, (0.24 + 0.08 * now) * (1.25 if k % 4 == 0 else 0.9), 0.25 * (-1) ** k)
        if "tune" in who and now > 1:
            half, phrase = b % 2, (b // 2) % 4
            pattern = answer if phrase == 3 else rhythm
            for n, (start, long_) in enumerate(pattern):
                if start // 8 != half:
                    continue
                step = root + int(contour[(n + (3 if phrase == 1 else 0)) % 16])
                if start % 4 == 0:  # On the beat a note of the chord, in between whatever leads there.
                    step = min((c + 7 * o for c in chord for o in (-1, 0, 1)), key=lambda c: abs(c - step))
                play("tune", at + (start % 8) * eighth, pitch(step, 2), long_ * eighth * 0.95, 0.42 if now > 2 else 0.34, 0.12)
        for from_, drum, strokes, gain in _BEATS.get(who.get("drums"), ()):
            if now >= from_ and not (b == bars - 1 and drum == 'kick'):
                for k in strokes:
                    noises.lay(out, at + k * bar / 16, band.drum(drum), gain * rng.uniform(0.85, 1.0) * gains["drums"], {'hat': 0.3, 'shaker': -0.3, 'open': 0.3, 'block': -0.25, 'high block': 0.3}.get(drum, 0.0))
    rings = max(length - last, 0.3)
    part = "pad" if "pad" in who else "figure"
    for i, step in enumerate((0, 2, 4, 7)):  # Home again.
        play(part, last, pitch(step, 1), rings, 0.55, (-0.4, 0.1, 0.4, 0)[i])
        if "figure" in who and part != "figure":
            play("figure", last + 0.03 * i, pitch(step, 1), rings, 0.5, (-0.3, 0, 0.2, 0.3)[i])
    if "bass" in who:
        play("bass", last, pitch(0, -1) if low > 44 else pitch(0), rings, 0.6)
    if who.get("drums") in {"big", "hard", "ticking"}:
        noises.lay(out, last, band.drum("taiko"), 0.9 * gains["drums"])
    x = noises.room(out, 'HALL', echo, tail=False)
    x = np.tanh(0.9 * x / np.quantile(np.abs(x), 0.9995))
    return noises.fades(x, 0.01, min(1.6, 0.6 * rings + 0.3)), {"bars": bars, "beats": 240 / bar, "last": last}


# So that all players are about as loud as each other when they are asked to play equally loud.
_EVEN = {'piano': 0.55, 'pluck': 0.5, 'short': 0.62, 'bell': 0.6, 'strings': 0.12, 'brass': 0.13, 'synth': 0.33, 'soft': 0.6, 'round': 0.55, 'deep': 0.5}


def again(how):
    """The same piece in another length, from what is remembered of it, or None."""
    if how.get("file"):
        if not os.path.exists(how["file"]):
            return None
        return _cut(mixing.read(how["file"]), how["seconds"])
    if how["seconds"] > _LONGEST:
        return None
    return compose(how["mood"], how["seconds"], how["seed"], how.get("key"), how.get("beats"))[0]


def beats_of(x):
    """
    The beat of any piece: ``[when the first one is, how long each lasts, until when]`` in seconds, or None if there is no clear one.
    The first is where a bar seems to begin.
    """
    x = x.mean(axis=1) if x.ndim == 2 else x
    whole, x = len(x) / noises.RATE, x[:noises.count(90)]
    per, hop, wide = 200, noises.RATE // 200, 1024
    rows = (len(x) - wide) // hop
    if rows < 4 * per:
        return None
    window, was, rises, deep = np.hanning(wide), None, [], []
    for a in range(0, rows, 4000):
        block = np.log1p(200 * np.abs(np.fft.rfft(x[hop * np.arange(a, min(a + 4000, rows))[:, None] + np.arange(wide)] * window)[:, :340]) / wide)
        before = np.vstack([block[:1] if was is None else was, block[:-1]])
        up = np.maximum(block - before, 0)
        rises.append(up.sum(axis=1))
        deep.append(up[:, 1:4].sum(axis=1))
        was = block[-1:]

    def peaks(values):
        values = np.concatenate(values)
        values = np.maximum(values - np.convolve(values, np.ones(per // 2) / (per // 2), "same"), 0)
        return values / (values.std() + 1e-9)
    rise, low = peaks(rises), peaks(deep)  # Drum and bass say where the beat is; between the beats there is often more to hear above.
    if rise.std() < 1e-9:
        return None
    size = noises.fast(2 * len(rise))
    alike = np.fft.irfft(np.abs(np.fft.rfft(rise - rise.mean(), size)) ** 2, size)[:2 * per]
    lags = np.arange(int(per * 60 / 190), int(per * 60 / 55))
    weight = np.exp(-0.5 * (np.log2(60 * per / lags / 115) / 0.9) ** 2)
    lag = lags[int(np.argmax(alike[lags] * weight))]
    soft = np.convolve(rise + 1.5 * low, np.hanning(7) / np.hanning(7).sum(), "same")
    places = np.arange(len(soft))

    def strength(period, starts):
        many = int((len(soft) - 1 - period) / period)
        at = starts[:, None] + period * np.arange(many)[None]
        return np.interp(at, places, soft).mean(axis=1)
    best = max(((float(s.max()), float(period), float(np.argmax(s))) for period in np.arange(lag - 2, lag + 2.01, 0.02) for s in [strength(period, np.arange(int(period) + 1))]))
    if best[0] < 2.2 * soft.mean() or alike[lag] < 0.12 * alike[0]:
        return None
    _s, period, start = best
    accents = np.interp(start + period * np.arange(int((len(soft) - 1 - start) / period)), places, soft)
    bar = int(np.argmax([accents[i::4].mean() for i in range(4)])) if len(accents) >= 8 else 0
    middle = wide / 2 / noises.RATE
    return [round((start + bar * period) / per + middle, 4), round(period / per, 5), round(whole, 3)]


def _cut(x, seconds):
    n = noises.count(seconds)
    return x if len(x) <= n else noises.fades(x[:n], 0.002, min(2.5, seconds / 3))


def add_music(args):
    """The tool ``add_music``."""
    from . import sounds, timeline
    scene, rate = bpy.context.scene, mixing.rate()
    if args.get("remove"):
        gone = [strip for strip, how in mixing.ours() if how["role"] == 'MUSIC']
        if not gone:
            raise ToolError("there is no music in this film yet")
        for strip in gone:
            mixing.take_off(strip)
        return "took the music away. {:s}".format(mixing.told(mixing.balance())).strip()
    if bool(args.get("mood")) == bool(args.get("file")):
        raise ToolError("give either mood, or file, a piece of the person's own")
    first = float(args.get("first_frame", scene.frame_start))
    room, cut = (scene.frame_end + 1 - first) / rate, ""
    seconds = float(args.get("seconds") or room)
    if seconds > room + 0.2 and room >= 2 and (mixing.ours() or timeline._moving()):
        seconds, cut = room, ". The film ends there, so the music does too, with its last chord. If the film gets longer, the music does"
        args = {key: value for key, value in args.items() if key != "seconds" or "first_frame" in args}
    if not 2 <= seconds:
        raise ToolError("music needs at least 2 seconds; the film has {:.2g}".format(seconds))
    if seconds > _LONGEST and args.get("mood"):
        raise ToolError("a piece can be up to {:d} seconds long; add several, with first_frame and seconds".format(_LONGEST))
    how = {"volume": float(args.get("volume", 100)), "whole": "seconds" not in args and "first_frame" not in args}
    if args.get("file"):
        path = sounds._file(args["file"])
        x = _cut(mixing.read(path), seconds)
        name = os.path.splitext(os.path.basename(path))[0]
        how.update(file=path, what="the file " + one_line(os.path.basename(path)))
        text = "{:s} plays from frame {:.4g} for {:.3g} s".format(one_line(name), first, len(x) / noises.RATE)
        how["beat"] = beats_of(x)
        if how["beat"]:
            text += ", {:.0f} beats a minute: a beat every {:.4g} frames, the first bar at frame {:.4g}".format(60 / how["beat"][1], how["beat"][1] * rate, first + how["beat"][0] * rate)
        else:
            text += ", without a clear beat"
        if len(x) / noises.RATE < seconds - 1:
            text += "; it is shorter than the film by {:.3g} s".format(seconds - len(x) / noises.RATE)
            how["whole"] = False
    else:
        key = args.get("key")
        beats = args.get("tempo")
        if beats is not None and not 40 <= beats <= 200:
            raise ToolError("tempo is in beats a minute, from 40 to 200")
        how.update(mood=args["mood"], seed=int(args.get("seed", 1)), key=key, beats=beats, what=args["mood"].lower() + " music")
        x, facts = compose(args["mood"], seconds, how["seed"], key, beats)
        text = "{:s} music from frame {:.4g} to {:.4g} ({:.3g} s)".format(args["mood"].lower(), first, first + seconds * rate, seconds)
        if facts["bars"]:
            how["beat"] = [0.0, round(60 / facts["beats"], 5), round(facts["last"], 4)]
            text += ": {:d} bars at {:.0f} beats a minute, a beat every {:.4g} frames, the last chord at frame {:.4g}".format(
                facts["bars"], facts["beats"], 60 / facts["beats"] * rate, first + facts["last"] * rate)
    for strip, other in mixing.ours():  # Two pieces at once are noise.
        if other["role"] == 'MUSIC' and other["first"] < first + seconds * rate - 1 and other["first"] + other["seconds"] * rate > first + 1:
            text += ". It takes the place of {:s}".format(one_line(strip.name))
            mixing.take_off(strip)
    title = "Music " + (args["mood"].lower() if args.get("mood") else one_line(name)[:40])
    if mixing.named(title):
        title = "{:s} at {:d}".format(title, round(first))
    mixing.put(title, x, 'MUSIC', first, how)
    text += cut
    if mixing._speech():
        text += ". It gives way while somebody speaks"
    return "{:s}. {:s}".format(text, mixing.told(mixing.balance()))
