# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Sounds worked out from nothing: what is struck rings at the pitches its size and material give it, wind and water are noise that
is shaped over time. No recordings are needed, and every sound can have exactly the length and the moments that a film needs.

Everything here is plain numbers: rows of samples, 48,000 a second, one column or two (left and right). Nothing here knows the scene.
"""

import math

import numpy as np

RATE = 48000


# -----------------------------------------------------------------------------
# Tools

def count(seconds):
    return max(int(round(seconds * RATE)), 1)


def clock(seconds):
    return np.arange(count(seconds)) / RATE


def fast(size):
    """The next length that is quick to transform."""
    best = 1 << max(size - 1, 1).bit_length()
    for odd in (3, 5, 9, 15):
        k = max(math.ceil(math.log2(size / odd)), 0)
        best = min(best, odd << k)
    return best


def band(x, low, high, steep=2):
    """What lies between two pitches, with soft edges. ``low`` 0 or ``high`` None leaves that side open."""
    size = fast(len(x))
    f = np.fft.rfftfreq(size, 1 / RATE)
    keep = np.ones_like(f)
    if low:
        keep *= 1 / np.sqrt(1 + (low / np.maximum(f, 1e-3)) ** (2 * steep))
    if high:
        keep *= 1 / np.sqrt(1 + (f / high) ** (2 * steep))
    if x.ndim == 2:
        return np.stack([band(x[:, i], low, high, steep) for i in range(x.shape[1])], axis=1)
    return np.fft.irfft(np.fft.rfft(x, size) * keep, size)[:len(x)]


def shaped(x, gains, wide=2048):
    """
    Noise whose color changes over time. ``gains(times, pitches)`` gives how much of each pitch there is at each moment, as a table.
    """
    hop = wide // 4
    padded = np.concatenate([np.zeros(wide), x, np.zeros(2 * wide)])
    pieces = np.lib.stride_tricks.sliding_window_view(padded, wide)[::hop]
    window = np.hanning(wide + 1)[:-1]
    f = np.fft.rfftfreq(wide, 1 / RATE)
    out = np.zeros(len(padded))
    for start in range(0, len(pieces), 512):  # In parts, so that ten minutes fit into the memory.
        some = pieces[start:start + 512]
        times = ((np.arange(start, start + len(some)) * hop + wide / 2) - wide) / RATE
        done = np.fft.irfft(np.fft.rfft(some * window, axis=1) * gains(np.maximum(times, 0), f), wide, axis=1) * window
        for i, piece in enumerate(done):
            at = (start + i) * hop
            out[at:at + wide] += piece
    return out[wide:wide + len(x)] / 1.5


def hump(f, middle, width):
    """One soft hump around a pitch, ``width`` in octaves. Both may change from moment to moment."""
    middle, width = np.asarray(middle, float), np.asarray(width, float)
    far = np.log2(np.maximum(f, 1.0)[None, :] / np.atleast_1d(middle)[:, None])
    return np.exp(-0.5 * (far / np.atleast_1d(width)[:, None]) ** 2)


def slow(seconds, every, rng, low=0.0, high=1.0):
    """A value that wanders between two others, with a new aim about every so many seconds."""
    points = max(int(seconds / every) + 3, 4)
    aims = rng.uniform(low, high, points)
    t = np.linspace(0, points - 1.001, count(seconds))
    i = t.astype(int)
    p = t - i
    p = p * p * (3 - 2 * p)
    return aims[i] * (1 - p) + aims[i + 1] * p


def lay(out, at, sound, gain=1.0, pan=0.0):
    """Add ``sound`` from ``at`` seconds on. ``pan`` from -1, left, to 1, right."""
    start = int(round(at * RATE))
    skip = max(-start, 0)
    start = max(start, 0)
    part = sound[skip:skip + max(len(out) - start, 0)]
    if not len(part):
        return
    if out.ndim == 1:
        out[start:start + len(part)] += part * gain
    elif part.ndim == 2:
        out[start:start + len(part)] += part * gain
    else:
        angle = (pan + 1) * math.pi / 4
        out[start:start + len(part), 0] += part * gain * math.cos(angle) * math.sqrt(2)
        out[start:start + len(part), 1] += part * gain * math.sin(angle) * math.sqrt(2)


def ring(pitches, lasts, gains, seconds, rng=None):
    """Pitches that die away, each for itself: what anything stiff does when it is struck. ``lasts`` is how long until a thousandth is left."""
    t = clock(seconds)
    out = np.zeros(len(t))
    for pitch, last, gain in zip(pitches, lasts, gains):
        if 20 < pitch < 0.45 * RATE:
            turn = rng.uniform(0, 0.3) if rng is not None else 0.0
            out += gain * np.sin(2 * math.pi * pitch * t + turn) * np.exp(-6.9 * t / last)
    return out


def burst(seconds, low, high, rng, soft=0.001, steep=2):
    """A puff of noise that begins at once and dies away."""
    t = clock(seconds)
    x = band(rng.standard_normal(len(t)), low, high, steep)
    return x * np.exp(-6.9 * t / seconds) * np.minimum(t / max(soft, 1e-4), 1)


def fades(x, begins=0.01, ends=0.05):
    a, b = min(count(begins), len(x) // 2), min(count(ends), len(x) // 2)
    x = x.copy()
    up, down = np.sin(np.linspace(0, math.pi / 2, a)) ** 2, np.cos(np.linspace(0, math.pi / 2, b)) ** 2
    x[:a] *= up if x.ndim == 1 else up[:, None]
    x[len(x) - b:] *= down if x.ndim == 1 else down[:, None]
    return x


def folded(x, answer):
    """``x`` as it sounds in a room whose answer to one clap is ``answer``. In blocks, so that long pieces fit into the memory."""
    size = fast(max(4 * len(answer), 1 << 16))
    step = size - len(answer) + 1
    of = np.fft.rfft(answer, size)
    out = np.zeros(len(x) + len(answer) - 1)
    for start in range(0, len(x), step):
        part = np.fft.irfft(np.fft.rfft(x[start:start + step], size) * of, size)
        end = min(start + size, len(out))
        out[start:end] += part[:end - start]
    return out


ROOMS = {'ROOM': (0.45, 0.16, 6500), 'HALL': (1.9, 0.26, 5200), 'CAVE': (3.6, 0.42, 3200), 'BATHROOM': (0.9, 0.34, 9000)}


def room(x, kind='HALL', wet=None, tail=True):
    """The sound with its echo from the walls, in two channels."""
    seconds, share, dull = ROOMS[kind]
    share = share if wet is None else wet
    rng = np.random.default_rng(11)
    t = clock(seconds)
    left_right = x if x.ndim == 2 else np.stack([x, x], axis=1)
    out = np.zeros((len(x) + (len(t) if tail else 0), 2))
    out[:len(x)] = left_right * (1 - share * 0.4)
    for side in range(2):
        answer = rng.standard_normal(len(t)) * np.exp(-6.9 * t / seconds)
        # High pitches die away first.
        answer = band(answer, 120, dull) * (1 - t / seconds) + band(answer, 120, dull / 3) * (t / seconds)
        answer[:count(0.012 if seconds < 1 else 0.028)] = 0
        answer /= np.sqrt((answer ** 2).sum())
        said = folded(left_right[:, side], answer)
        out[:, side] += share * said[:len(out)] if len(said) >= len(out) else share * np.pad(said, (0, len(out) - len(said)))
    return out


# -----------------------------------------------------------------------------
# What is struck

# Pitches as multiples of the lowest, how long each rings in seconds, how loud, the lowest pitch of a thing 1 m long, share of the knock itself.
STUFF = {
    'METAL': ((1, 1.51, 2.76, 3.9, 5.40, 7.1, 8.93, 11.6), 1.5, 0.30, 260, 0.35),
    'WOOD': ((1, 1.62, 2.57, 3.7, 4.95, 6.8), 0.13, 0.50, 130, 0.7),
    'GLASS': ((1, 2.32, 4.25, 6.63, 9.38), 0.55, 0.45, 330, 0.3),
    'STONE': ((1, 1.7, 2.6, 3.9, 5.7), 0.07, 0.55, 260, 1.1),
    'PLASTIC': ((1, 1.8, 2.9, 4.4), 0.08, 0.45, 150, 0.8),
    'RUBBER': ((1, 1.6), 0.16, 0.30, 70, 0.35),
    'SOFT': ((1,), 0.10, 0.2, 55, 0.6),
}


def struck(stuff, size, hard, rng):
    """One hit of a thing ``size`` metres long, ``hard`` from 0, a touch, to 1. Harder hits are louder and brighter."""
    pitches, last, falls, lowest, knock = STUFF[stuff]
    first = float(np.clip(lowest / max(size, 0.005) ** 0.85, 45, 5200))
    own = [first * p * rng.uniform(0.985, 1.015) for p in pitches]
    last = last * float(np.clip(size / 0.3, 0.35, 2.2)) ** 0.5
    lasts = [last / (1 + 0.55 * i) for i in range(len(own))]
    gains = [rng.uniform(0.7, 1.0) * (falls + 0.45 * hard) ** i for i in range(len(own))]
    seconds = max(last * 1.05, 0.12)
    out = ring(own, lasts, gains, seconds, rng)
    top = {'SOFT': 500, 'RUBBER': 900, 'WOOD': 3800, 'PLASTIC': 5000, 'STONE': 6500}.get(stuff, 9000) * (0.35 + 0.65 * hard)
    hit = burst(0.05 if stuff not in {'SOFT', 'RUBBER'} else 0.12, 60, top, rng, 0.0006 if stuff not in {'SOFT', 'RUBBER'} else 0.004)
    hit *= knock * np.abs(out).max() / max(np.abs(hit).max(), 1e-9)
    out[:len(hit)] += hit[:len(out)]
    if size > 0.25:  # Weight is felt low down.
        thump = ring([max(150 / (1 + size), 42)], [0.16], [0.7 * min(size, 1.5)], 0.2)
        lay(out, 0, thump, np.abs(out).max())
    return fades(out / np.abs(out).max(), 0.0003, 0.02)


GROUNDS = ('HARD', 'WOOD', 'GRASS', 'GRAVEL', 'SAND', 'SNOW', 'WATER', 'CARPET', 'METAL')


def footfall(ground, weight, rng):
    """One step: the heel, and a little later the ball of the foot. ``weight`` from 0, on tiptoe, to 1, running."""
    out = np.zeros(count(0.5))
    apart = 0.12 - 0.05 * weight + rng.uniform(-0.012, 0.012)
    if ground in {'HARD', 'WOOD', 'METAL', 'CARPET'}:
        for at, much in ((0.0, 1.0), (apart, 0.45)):
            thump = ring([rng.uniform(78, 96), rng.uniform(150, 190)], [0.09, 0.06], [1.0, 0.5], 0.14)
            lay(out, at, thump, 0.8 * much)
            if ground != 'CARPET':
                lay(out, at, burst(0.035, 900, 5200, rng, 0.0008), 0.55 * much)
            else:
                lay(out, at, burst(0.07, 120, 700, rng, 0.006), 0.6 * much)
            if ground == 'WOOD':
                lay(out, at, ring([rng.uniform(170, 200), rng.uniform(310, 360), rng.uniform(520, 600)], [0.16, 0.12, 0.08], [0.9, 0.6, 0.35], 0.2), 0.8 * much)
            if ground == 'METAL':
                lay(out, at, ring([rng.uniform(410, 440), rng.uniform(980, 1050), rng.uniform(1900, 2100)], [0.4, 0.3, 0.2], [0.5, 0.4, 0.25], 0.42), 0.8 * much)
    elif ground == 'WATER':
        lay(out, 0.0, burst(0.32, 500, 5500, rng, 0.012), 0.9)
        for _drop in range(9):
            lay(out, rng.uniform(0.03, 0.3), drop(rng), rng.uniform(0.1, 0.4))
    else:
        many, low, high, long_, soft = {'GRASS': (45, 1800, 7000, 0.2, 0.5), 'GRAVEL': (85, 900, 6500, 0.22, 0.25), 'SAND': (70, 500, 3800, 0.24, 0.7),
                                        'SNOW': (150, 450, 3300, 0.27, 0.35)}[ground]
        for at, much in ((0.0, 1.0), (apart + 0.03, 0.75)):
            for _grain in range(many):
                when = abs(rng.normal(0, long_ / 3)) + rng.uniform(0, 0.03)
                lay(out, at + when, grain(rng, low, high), much * rng.uniform(0.1, 1.0) ** 2 * math.exp(-when / long_))
            lay(out, at, burst(long_, low * 0.6, high * 0.8, rng, 0.02), soft * much)
        lay(out, 0.0, ring([85], [0.08], [1.0], 0.1), 0.6 if ground != 'GRASS' else 0.35)
    return fades(out / np.abs(out).max(), 0.0005, 0.05)


def grain(rng, low, high):
    """One tiny click of a leaf, a pebble or a crystal."""
    pitch = math.exp(rng.uniform(math.log(low), math.log(high)))
    return ring([pitch, pitch * 1.7], [0.012 * 1500 / pitch + 0.004] * 2, [1.0, 0.5], 0.02, rng)


def drop(rng, low=500, high=2600):
    """One drop falling into water: the bubble it leaves rises in pitch."""
    seconds, pitch = rng.uniform(0.03, 0.09), math.exp(rng.uniform(math.log(low), math.log(high)))
    t = clock(seconds)
    return np.sin(2 * math.pi * pitch * (t + 2.2 * t * t)) * np.exp(-6 * t / seconds) * np.minimum(t / 0.002, 1)


# -----------------------------------------------------------------------------
# What goes on and on. Each gets the seconds, how strong (0 to 1) and its own chance, and gives two channels.

def _wide(make):
    """The same kind of noise twice, for left and right, with something in common."""
    both, left, right = make(), make(), make()
    return np.stack([0.55 * both + 0.8 * left, 0.55 * both + 0.8 * right], axis=1)


def _rain(seconds, much, rng):
    n = count(seconds)
    gusts = 0.8 + 0.2 * slow(seconds, 4, rng)
    out = _wide(lambda: band(rng.standard_normal(n), 700 - 300 * much, 11000, 1)) * (0.10 + 0.25 * much) * gusts[:, None]
    kinds = [ring([p, p * 1.9], [0.012 + 14 / p] * 2, [1, 0.4], 0.03, rng) for p in np.exp(rng.uniform(math.log(900), math.log(6500), 40))]
    for at in rng.uniform(0, seconds, int(seconds * (25 + 160 * much))):
        lay(out, at, kinds[rng.integers(len(kinds))], rng.uniform(0.05, 1) ** 3 * 1.1, rng.uniform(-1, 1))
    return out


def _wind(seconds, much, rng):
    n = count(seconds)
    gust = slow(seconds, 2.6 - 1.2 * much, rng) * 0.75 + slow(seconds, 0.6, rng) * 0.25
    step = max(n // 4000, 1)

    def one():
        middle = 210 + (330 + 420 * much) * (0.8 * gust + 0.2 * slow(seconds, 1.7, rng))
        when, tones = np.arange(0, n, step) / RATE, middle[::step]
        low = shaped(rng.standard_normal(n), lambda t, f: hump(f, np.interp(t, when, tones), 0.55) + 0.35 * hump(f, 130, 0.9))
        whistle = shaped(rng.standard_normal(n), lambda t, f: hump(f, np.interp(t, when, tones) * 2.4, 0.09))
        return low + whistle * (0.2 + 0.9 * much) * gust ** 2
    return _wide(one) * (0.25 + 0.75 * gust ** 1.4)[:, None]


def _sea(seconds, much, rng):
    n, t = count(seconds), clock(seconds)
    out = _wide(lambda: band(rng.standard_normal(n), 60, 700, 1)) * 0.10
    at = -rng.uniform(1, 4)
    while at < seconds:
        long_, strong, side = rng.uniform(6.5, 9.5), rng.uniform(0.6, 1.0), rng.uniform(-0.6, 0.6)
        p = np.clip((t - at) / long_, 0, 1)
        # It rises, breaks, and runs back over the sand with a hiss.
        rises = np.where(p < 0.38, (p / 0.38) ** 2.2, np.exp(-4.2 * (p - 0.38))) * ((p > 0) & (p < 1)) * np.minimum((1 - p) * 8, 1)
        a, b = int(np.clip(at, 0, seconds) * RATE), int(np.clip(at + long_, 0, seconds) * RATE)
        if b - a > 4096:
            along = p[a:b]
            when = np.arange(b - a) / RATE
            middle = np.interp(along, (0, 0.38, 0.5, 1), (260, 900, 1500, 3600))
            wave = shaped(rng.standard_normal(b - a), lambda s, f: hump(f, np.interp(s, when[::64], middle[::64]), 1.25))
            lay(out, a / RATE, wave * rises[a:b], strong * (0.5 + 0.6 * much), side)
        at += long_ * rng.uniform(0.62, 0.95)
    return out


def _river(seconds, much, rng):
    n = count(seconds)
    out = _wide(lambda: band(rng.standard_normal(n), 300, 2600 + 2500 * much, 1)) * (0.05 + 0.2 * much) * (0.85 + 0.15 * slow(seconds, 1.5, rng))[:, None]
    kinds = [drop(rng, 330, 1900) for _ in range(60)]
    for at in rng.uniform(0, seconds, int(seconds * (45 + 60 * much))):
        lay(out, at, kinds[rng.integers(len(kinds))], rng.uniform(0.1, 1) ** 2 * 0.5, rng.uniform(-0.8, 0.8))
    return out


def _fire(seconds, much, rng):
    n = count(seconds)
    flicker = 0.55 + 0.45 * slow(seconds, 0.22, rng)
    out = _wide(lambda: band(rng.standard_normal(n), 45, 260 + 250 * much, 1)) * (0.2 + 0.5 * much) * flicker[:, None]
    out += _wide(lambda: band(rng.standard_normal(n), 2500, 9000, 1)) * 0.03 * flicker[:, None]
    for at in rng.uniform(0, seconds, int(seconds * (7 + 12 * much))):  # Crackling, now and then in a row.
        loud, side = rng.uniform(0.05, 1) ** 2.2, rng.uniform(-0.6, 0.6)
        for k in range(1 + rng.poisson(0.7)):
            lay(out, at + k * rng.uniform(0.012, 0.05), burst(rng.uniform(0.004, 0.02), rng.uniform(700, 1600), rng.uniform(3500, 9000), rng, 0.0003), 1.5 * loud, side)
    return out


def _thunder(seconds, much, rng, times=None):
    out = np.zeros((count(seconds), 2))
    if times is None:
        times, at = [], rng.uniform(0.2, 1.0) if seconds < 12 else rng.uniform(1, 4)
        while at < max(seconds - 2.5, 0.5):
            times.append(at)
            at += rng.uniform(9, 18)
    for at in times:
        lay(out, at, clap(much, rng))
    return out


def clap(much, rng):
    """One thunder: a crack if it is near, then rolling that gets duller."""
    long_ = 5.5 + 2.5 * rng.uniform()
    n = count(long_)
    out = np.zeros((n, 2))
    if much > 0.35:
        for at in np.sort(rng.uniform(0, 0.16, 6)):
            lay(out, at, burst(0.12, 200, 7000, rng, 0.0008), 1.1 * much, rng.uniform(-0.5, 0.5))
    for _roll in range(16):
        at = abs(rng.normal(0, 1.3))
        dull = 420 * math.exp(-at * 0.45) + 70
        part = burst(rng.uniform(0.9, 2.4), 24, dull * (0.7 + 0.8 * much), rng, 0.05)
        lay(out, at, part / max(np.abs(part).max(), 1e-9), rng.uniform(0.35, 1.0) * math.exp(-0.42 * at), rng.uniform(-0.7, 0.7))
    return fades(out, 0.001, 1.2)


def _birds(seconds, much, rng):
    out = _wide(lambda: band(rng.standard_normal(count(seconds)), 250, 3500, 1)) * 0.004
    singers = [(rng.uniform(2600, 5200), rng.integers(4), rng.uniform(-0.9, 0.9), rng.uniform(0.25, 1.0)) for _ in range(3 + int(6 * much))]
    for pitch, song, side, near in singers:
        shapes = rng.uniform(-0.28, 0.28, (4, 2))
        at = rng.uniform(0, 4)
        while at < seconds:
            for k in range(rng.integers(2, 8)):
                long_ = (0.05, 0.09, 0.14, 0.22)[song] * rng.uniform(0.85, 1.15)
                t = clock(long_)
                p = t / long_
                a, b = shapes[k % 4]
                if song == 3:  # A trill.
                    way = 1 + 0.10 * np.sin(2 * math.pi * 32 * t) + a * p
                else:
                    way = 1 + a * p + b * np.sin(math.pi * p)
                note = np.sin(2 * math.pi * np.cumsum(pitch * way) / RATE) * np.sin(math.pi * p) ** 0.7
                lay(out, at, note, 0.32 * near, side)
                at += long_ + rng.uniform(0.03, 0.11)
            at += rng.uniform(1.2, 6.5) / (0.5 + much)
    return room(out, 'HALL', 0.22, tail=False)


def _crickets(seconds, much, rng):
    out = np.zeros((count(seconds), 2))
    for _one in range(3 + int(7 * much)):
        pitch, side, near = rng.uniform(3900, 4900), rng.uniform(-1, 1), rng.uniform(0.15, 1) ** 1.5
        every, at = rng.uniform(0.42, 0.85), rng.uniform(0, 1)
        t = clock(0.10)
        chirp = np.sin(2 * math.pi * pitch * t) * np.maximum(np.sin(2 * math.pi * 30 * t - 0.3), 0) ** 0.8 * np.sin(math.pi * t / 0.10)
        while at < seconds:
            if rng.uniform() > 0.06:
                lay(out, at, chirp, near * rng.uniform(0.85, 1), side)
            else:
                at += rng.uniform(0.5, 3)
            at += every * rng.uniform(0.98, 1.02)
    return out + _wide(lambda: band(rng.standard_normal(len(out)), 200, 1500, 1)) * 0.012


def _traffic(seconds, much, rng):
    n, t = count(seconds), clock(seconds)
    out = _wide(lambda: band(rng.standard_normal(n), 35, 380, 2)) * 0.25
    for _car in range(max(int(seconds * (0.12 + 0.35 * much)), 1)):
        at, fast_, side = rng.uniform(-2, seconds), rng.uniform(0.8, 2.2), rng.choice((-1, 1))
        near = 1 / (1 + ((t - at) / fast_) ** 2)
        a, b = int(np.clip(at - 5 * fast_, 0, seconds) * RATE), int(np.clip(at + 5 * fast_, 0, seconds) * RATE)
        if b - a < 4096:
            continue
        car = band(rng.standard_normal(b - a), 110, 800 + 700 * rng.uniform(), 2) * near[a:b] ** 1.3
        way = np.clip(side * (t[a:b] - at) / (2 * fast_), -1, 1)
        angle = (way + 1) * math.pi / 4
        out[a:b, 0] += 0.75 * car * np.cos(angle)
        out[a:b, 1] += 0.75 * car * np.sin(angle)
    return out


AROUND = {'RAIN': _rain, 'WIND': _wind, 'SEA': _sea, 'RIVER': _river, 'FIRE': _fire, 'THUNDER': _thunder, 'BIRDS': _birds, 'CRICKETS': _crickets, 'TRAFFIC': _traffic}


def around(kind, seconds, much, seed):
    rng = np.random.default_rng(seed)
    if kind in {'THUNDER'}:
        return AROUND[kind](seconds, much, rng)
    return fades(AROUND[kind](seconds, much, rng), min(0.6, seconds / 4), min(0.9, seconds / 4))


# -----------------------------------------------------------------------------
# What happens once

def _splash(rng, much):
    out = np.zeros((count(1.5), 2))
    lay(out, 0, burst(0.25, 80, 900, rng, 0.004), 1.2 * much)
    for side in (-0.5, 0.5):
        lay(out, 0.02, burst(0.9, 900, 8000, rng, 0.05, 1), 0.55, side)
    for _ in range(int(25 + 50 * much)):
        lay(out, 0.08 + abs(rng.normal(0, 0.4)), drop(rng, 400, 2600), rng.uniform(0.05, 0.5), rng.uniform(-0.8, 0.8))
    return out


def _explosion(rng, much):
    out = np.zeros((count(4.5), 2))
    t = clock(1.6)
    boom = np.sin(2 * math.pi * (38 * t + 70 * (1 - np.exp(-7 * t)) / 7)) * np.exp(-3.4 * t)
    lay(out, 0, boom, 1.5)
    for side in (-0.6, 0.6):
        blast = shaped(rng.standard_normal(count(3.6)), lambda s, f: 1 / (1 + (f[None, :] / (150 + 6500 * np.exp(-3.4 * s))[:, None]) ** 2))
        lay(out, 0, blast * np.exp(-1.7 * clock(3.6)) * np.minimum(clock(3.6) / 0.002, 1), 1.3, side)
    for _ in range(int(40 + 70 * much)):  # What comes down again.
        lay(out, 0.5 + abs(rng.normal(0, 1.0)), struck('STONE', rng.uniform(0.03, 0.2), rng.uniform(0.2, 0.7), rng), 0.16 * rng.uniform(0.1, 1), rng.uniform(-1, 1))
    return np.tanh(1.4 * out)


def _shatter(rng, much, stuff='GLASS', size=0.5):
    """A thing breaks: the crack itself, and then all its pieces that come down, the many small ones later and higher."""
    out = np.zeros((count(2.4 + 0.8 * much), 2))
    lay(out, 0, struck(stuff, size, 1.0, rng), 0.8)
    crack = burst(0.09, 300, {'WOOD': 5200, 'STONE': 4200, 'SOFT': 900}.get(stuff, 13000), rng, 0.0005)
    lay(out, 0, crack, 0.9)
    if stuff in {'WOOD', 'PLASTIC'}:  # It splinters: some more cracks right after the first.
        for _ in range(4 + int(6 * much)):
            lay(out, abs(rng.normal(0, 0.09)), burst(0.03, 500, 6500, rng, 0.0004), 0.55 * rng.uniform(0.3, 1), rng.uniform(-0.4, 0.4))
    if size > 0.6 and stuff in {'STONE', 'WOOD'}:
        lay(out, 0, ring([58, 91, 133], [0.4, 0.3, 0.2], [1, 0.7, 0.4], 0.7), 0.7)
    for _ in range(int({'GLASS': 60, 'METAL': 18, 'WOOD': 22}.get(stuff, 36) * (0.6 + 1.3 * much))):
        later = rng.gamma(2.0, 0.17) + 0.02
        piece = size * rng.uniform(0.03, 0.28) * math.exp(-0.5 * later)
        lay(out, later, struck(stuff, max(piece, 0.012), rng.uniform(0.15, 0.7), rng), 0.42 * math.exp(-1.5 * later) * rng.uniform(0.15, 1), rng.uniform(-0.8, 0.8))
    return fades(np.tanh(1.2 * out), 0.0003, 0.4)


def _bell(rng, _much, pitch=520.0):
    parts = (0.5, 1, 1.183, 1.506, 2, 2.514, 2.662, 3.011, 4.166, 5.433)
    lasts = (6, 4.4, 3.4, 3.0, 2.4, 1.6, 1.4, 1.2, 0.8, 0.5)
    return ring([pitch * p for p in parts], lasts, (0.45, 0.8, 0.6, 0.45, 0.8, 0.3, 0.3, 0.25, 0.2, 0.12), 6.2, rng)


def _door(rng, much):
    out = np.zeros(count(0.9))
    lay(out, 0.0, struck('METAL', 0.05, 0.3, rng), 0.12)
    lay(out, 0.05, ring([68, 121, 205, 340], [0.26, 0.2, 0.14, 0.1], [1, 0.8, 0.5, 0.3], 0.4), 0.9)
    lay(out, 0.05, burst(0.09, 80, 1400, rng), 0.6 + 0.4 * much)
    lay(out, 0.085, struck('METAL', 0.06, 0.6, rng), 0.2)
    return out


def _creak(rng, _much):
    """Dry hinges: a row of tiny jerks whose pace and tone wander."""
    seconds = 1.7
    out, at = np.zeros(count(seconds)), 0.0
    pace = slow(seconds, 0.35, rng, 70, 230)
    tone = slow(seconds, 0.5, rng, 480, 980)
    while at < seconds - 0.03:
        i = int(at * RATE)
        lay(out, at, ring([tone[i], tone[i] * 2.1, tone[i] * 3.4], [0.02, 0.014, 0.01], [1, 0.6, 0.4], 0.024, rng), rng.uniform(0.6, 1))
        at += 1 / pace[i]
    return fades(out, 0.15, 0.3)


def _hit(rng, much, stuff='WOOD', size=0.3):
    """One single blow."""
    return struck(stuff, size, 0.15 + 0.85 * much, rng)


def _knock(rng, _much):
    """Somebody knocks at a door, three times."""
    out = np.zeros(count(1.1))
    for at, much in ((0, 1.0), (0.24, 0.85), (0.47, 0.95)):
        lay(out, at, ring([rng.uniform(150, 165), rng.uniform(290, 320), rng.uniform(560, 620)], [0.13, 0.1, 0.06], [1, 0.7, 0.4], 0.2), much)
        lay(out, at, burst(0.02, 300, 3000, rng), 0.5 * much)
    return out


def _click(rng, _much):
    out = np.zeros(count(0.12))
    lay(out, 0, struck('PLASTIC', 0.03, 0.8, rng), 1)
    lay(out, 0.045, struck('PLASTIC', 0.04, 0.5, rng), 0.5)
    return out


def _beep(_rng, _much):
    t = clock(0.22)
    return fades(np.sin(2 * math.pi * 1000 * t) + 0.15 * np.sin(2 * math.pi * 2000 * t), 0.005, 0.02)


def _heartbeat(rng, _much):
    out = np.zeros(count(0.62))
    lay(out, 0, ring([52, 78], [0.2, 0.12], [1, 0.4], 0.24), 1)
    lay(out, 0.27, ring([66, 96], [0.15, 0.1], [1, 0.4], 0.2), 0.7)
    lay(out, 0, burst(0.06, 40, 220, rng, 0.006), 0.6)
    return out


def _tick(rng, _much):
    out = np.zeros(count(1.0))
    lay(out, 0, struck('WOOD', 0.045, 0.7, rng), 1)
    lay(out, 0.5, struck('WOOD', 0.055, 0.6, rng), 0.8)
    return out


def _whoosh(rng, much, seconds=0.7):
    n = count(seconds)
    loud = np.sin(math.pi * np.linspace(0, 1, n) ** 0.8) ** 2
    return shaped(rng.standard_normal(n), lambda s, f: hump(f, 350 + (900 + 1600 * much) * np.sin(math.pi * np.clip(s / seconds, 0, 1)) ** 1.5, 0.7), 1024) * loud


def _magic(rng, much):
    out = np.zeros((count(3.2), 2))
    steps = (0, 2, 4, 7, 9, 12, 14, 16, 19, 21, 24, 26, 28)
    for k, step in enumerate(steps):
        pitch = 1046.5 * 2 ** (step / 12)
        lay(out, 0.055 * k + rng.uniform(0, 0.02), ring([pitch, pitch * 2.756, pitch * 5.4], [1.4, 0.7, 0.3], [1, 0.35, 0.15], 1.5, rng), 0.3, rng.uniform(-0.8, 0.8))
    for _ in range(int(30 + 50 * much)):
        pitch = 2093 * 2 ** (rng.choice(steps) / 12)
        lay(out, rng.uniform(0, 1.8), ring([pitch], [0.25], [1], 0.3), 0.07 * rng.uniform(0.2, 1), rng.uniform(-1, 1))
    return room(out, 'HALL', 0.35, tail=False)


def _siren(_rng, _much, seconds=4.0):
    t = clock(seconds)
    pitch = 700 + 420 * (0.5 - 0.5 * np.cos(2 * math.pi * t / 2.0))
    turn = 2 * math.pi * np.cumsum(pitch) / RATE
    return fades(sum(np.sin(k * turn) / k ** 1.3 for k in range(1, 7)), 0.05, 0.2)


def _applause(rng, much, seconds=5.0):
    out = np.zeros((count(seconds), 2))
    claps = [burst(rng.uniform(0.012, 0.03), rng.uniform(500, 1100), rng.uniform(2200, 5000), rng, 0.0004) for _ in range(40)]
    for _person in range(int(15 + 60 * much)):
        every, at, side, near = rng.uniform(0.19, 0.31), rng.uniform(0, 0.8), rng.uniform(-1, 1), rng.uniform(0.2, 1)
        until = seconds - rng.uniform(0, 1.6)
        while at < until:
            lay(out, at, claps[rng.integers(len(claps))], near * rng.uniform(0.7, 1), side)
            at += every * rng.uniform(0.9, 1.1)
    return fades(room(out, 'HALL', 0.2, tail=False), 0.3, 1.2)


ONCE = {'HIT': _hit, 'SPLASH': _splash, 'EXPLOSION': _explosion, 'SHATTER': _shatter, 'BELL': _bell, 'DOOR': _door, 'CREAK': _creak, 'KNOCK': _knock, 'CLICK': _click, 'BEEP': _beep, 'HEARTBEAT': _heartbeat,
        'CLOCK': _tick, 'WHOOSH': _whoosh, 'MAGIC': _magic, 'SIREN': _siren, 'APPLAUSE': _applause}
LASTS = {'HEARTBEAT', 'CLOCK'}  # These go on, over and over, for as long as is asked for.
STRETCHES = {'SIREN', 'APPLAUSE', 'WHOOSH'}


def once(kind, much, seed, seconds=None, stuff=None, size=None):
    rng = np.random.default_rng(seed)
    if kind == 'SHATTER':
        return _shatter(rng, much, stuff or 'GLASS', float(np.clip(size or 0.5, 0.05, 6)))
    if kind == 'HIT':
        return _hit(rng, much, stuff or 'WOOD', float(np.clip(size or 0.3, 0.01, 6)))
    if kind in STRETCHES and seconds:
        return ONCE[kind](rng, much, seconds)
    one = ONCE[kind](rng, much)
    if kind not in LASTS or not seconds:
        return one
    every = {'HEARTBEAT': 0.86 - 0.34 * much, 'CLOCK': 1.0}[kind]
    out = np.zeros(count(seconds))
    for k in range(int(seconds / every) + 1):
        lay(out, k * every, one, rng.uniform(0.9, 1))
    return fades(out, 0.001, 0.05)


def engine(speeds, top, seed=1):
    """A motor whose speed (metres a second, one value for each of evenly spaced moments: ``(times, speeds)``) is known. It changes gear."""
    times, values = speeds
    rng = np.random.default_rng(seed)
    seconds = float(times[-1])
    t = clock(seconds)
    v = np.interp(t, times, values)
    share = np.clip(v / max(top, 0.1), 0, 1)
    gears = min(max(int(top / 9) + 1, 1), 5)
    gear = np.minimum((share * gears).astype(int), gears - 1)
    turns = 14 + 32 * np.where(share > 0.01, 0.25 + 0.75 * (share * gears - gear * 0.72) / (1 + (gears - 1) * 0.28), 0)
    wide = count(0.12)
    turns = np.convolve(np.pad(turns, wide, mode="edge"), np.hanning(wide) / np.hanning(wide).sum(), mode="same")[wide:-wide]  # Nothing heavy changes its pace at once.
    turns = turns * (1 + 0.012 * slow(seconds, 0.09, rng, -1, 1))
    turn = 2 * math.pi * np.cumsum(turns) / RATE
    out = np.zeros(len(t))
    for k, gain in enumerate((0.5, 1.0, 0.45, 0.85, 0.3, 0.5, 0.2, 0.3, 0.14, 0.2, 0.1, 0.12), 1):
        out += gain * np.sin(k * turn + rng.uniform(0, 6.28)) * (0.55 + 0.45 * share if k > 4 else 1)
    out = np.tanh(0.7 * out) * (0.55 + 0.45 * share)
    out += band(rng.standard_normal(len(t)), 120, 900, 1) * 0.5 * share + band(rng.standard_normal(len(t)), 700, 3800, 1) * 0.16 * share ** 1.5
    return fades(out, 0.08, 0.2)


# What a surface adds to the rumble of what rolls on it: its own pitches, how bright it is, and how loud.
_ROLLED_ON = {'WOOD': ((92, 168, 247, 391), 1500, 1.0), 'HARD': ((61, 118), 2600, 0.7), 'METAL': ((140, 310, 522, 905), 4200, 1.1), 'GRAVEL': ((70,), 5200, 1.0),
              'GRASS': ((48,), 420, 0.35), 'SAND': ((45,), 700, 0.35), 'SNOW': ((45,), 600, 0.3), 'CARPET': ((52,), 320, 0.3), 'WATER': ((60,), 900, 0.4)}


def rolling(times, speeds, turned, size, stuff, ground, seed=1):
    """Something round that rolls, with its speed and how far it has turned at evenly spaced moments. Faster is louder and brighter; it is never quite round."""
    rng = np.random.default_rng(seed)
    t = clock(max(float(times[-1]), 0.1))
    v = np.interp(t, times, speeds)
    wide = count(0.03)
    v = np.convolve(np.pad(v, wide, mode="edge"), np.hanning(wide) / np.hanning(wide).sum(), mode="same")[wide:-wide]
    share = np.clip(v / max(float(v.max()), 1.5), 0, 1)
    pitches, bright, loud = _ROLLED_ON[ground]
    noise = rng.standard_normal(len(t))
    out = 1.4 * band(noise, 35, 210, 1)
    for i, pitch in enumerate(pitches):  # The board under it hums along.
        out += band(noise, pitch * 0.93, pitch * 1.07, 2) * 3.2 / (1 + 0.5 * i)
    hard = {'SOFT': 0.1, 'RUBBER': 0.25, 'WOOD': 0.7, 'PLASTIC': 0.8}.get(stuff, 1.0)
    out += 0.55 * hard * share * band(noise, 300, bright, 1)
    if stuff in {'METAL', 'GLASS', 'STONE'}:
        ring_at = float(np.clip(900 / max(size, 0.01) ** 0.5, 900, 6000))
        out += 0.10 * share * band(rng.standard_normal(len(t)), ring_at * 0.9, ring_at * 1.15, 2)
    angle = np.interp(t, times, turned)
    out *= 1 + 0.22 * np.sin(angle + rng.uniform(0, 6.28)) + 0.13 * np.sin(2 * angle + rng.uniform(0, 6.28))
    ticks = np.zeros(len(t))  # Grains and joints it goes over: the more, the faster it is.
    chance = share * (60 if ground == 'GRAVEL' else 14) / RATE
    for at in np.flatnonzero(rng.random(len(t)) < chance):
        lay(ticks, at / RATE, burst(0.012, 200, bright, rng), rng.uniform(0.2, 1.0))
    out += ticks * np.abs(out).max() * 0.25 * hard
    out *= share ** 0.9 * loud
    return fades(out / max(float(np.abs(out).max()), 1e-9) * min(loud, 1.0), 0.02, 0.05)
