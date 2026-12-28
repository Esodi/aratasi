# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
People who speak. The voices are the ones installed in Windows; the text never leaves the computer. When each word is said is known
exactly, so that movements, lips and cuts can follow it.
"""

import json
import math
import os
import subprocess
import sys
import wave

import bpy
import numpy as np

from . import acting, mixing, noises, programs, skeleton
from .base import ToolError, meant, one_line

VOICE = "aratasi_voice"  # On a figure: the voice it has, so that it always speaks with the same one.
# Who speaks: man or woman, how much higher the voice is as a whole (as from a smaller body), how fast, what is done to it.
CHARACTERS = {
    'MAN': ('Male', 1.0, 1.0, ""), 'WOMAN': ('Female', 1.0, 1.0, ""), 'CHILD': ('Female', 1.19, 1.0, ""), 'DEEP': ('Male', 0.88, 0.95, ""),
    'MONSTER': ('Male', 0.68, 0.85, "rough"), 'ROBOT': ('Male', 1.0, 0.95, "robot"), 'RADIO': ('Male', 1.0, 1.05, "radio")}
_LONGEST = 5000
_voices = []


def _ask(order):
    """Run the program that speaks. The text goes to it in a file, never as part of a command."""
    if sys.platform != "win32":
        raise ToolError("speech is made by the voices of Windows, which this computer does not have. Record it, or bring a sound file in with add_sound and file")
    folder = os.path.join(bpy.app.tempdir, "speech")
    os.makedirs(folder, exist_ok=True)
    question, answer = os.path.join(folder, "order.json"), os.path.join(folder, "answer.json")
    order = {**order, "out": os.path.join(folder, "voice.wav")}
    for path in (answer, order["out"]):
        if os.path.exists(path):
            os.remove(path)
    with open(question, "w", encoding="utf-8") as handle:
        json.dump(order, handle)
    shell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    try:
        subprocess.run([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", os.path.join(os.path.dirname(__file__), "speak.ps1"),
                        "-Order", question, "-Answer", answer], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
                       creationflags=programs.NO_WINDOW, check=False)
        with open(answer, encoding="utf-8-sig") as handle:
            found = json.load(handle)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ToolError("the voices of Windows did not answer") from None
    if "error" in found:
        raise ToolError("the voices of Windows could not say this: " + one_line(found["error"])[:200])
    return found, order["out"]


def voices():
    """The installed voices: ``(name, language, 'Male' or 'Female')``."""
    if not _voices:
        found, _path = _ask({})
        rows = found["voices"] if isinstance(found["voices"], list) else [found["voices"]]
        _voices.extend((row["name"], row["language"], row["gender"]) for row in rows)
        if not _voices:
            raise ToolError("no voices are installed. The person can add some in the Windows settings under Time and language, Speech")
    return list(_voices)


_LIKE = {  # What a name or a word for somebody says about their voice.
    'ROBOT': ("robot", "android", "computer", "machine"), 'MONSTER': ("monster", "dragon", "giant", "troll", "demon", "ogre"),
    'CHILD': ("child", "kid", "boy", "girl", "baby", "elf", "fairy"), 'RADIO': ("radio", "pilot", "loudspeaker"),
    'WOMAN': ("woman", "mother", "queen", "lady", "sister", "witch", "princess", "aunt"),
    'MAN': ("man", "father", "king", "brother", "wizard", "prince", "uncle", "knight", "soldier")}


def _alike(text):
    words = "".join(c if c.isalpha() else " " for c in text.lower()).split()
    return next((who for who, marks in _LIKE.items() if any(word in marks for word in words)), "")


def _choose(args, thing, speaker):
    """``(name of the voice, higher or lower by, speed, effect)``."""
    known = voices()
    wanted = str(args.get("voice") or "").strip()
    language = str(args.get("language") or "").strip().lower()
    if language:
        some = [row for row in known if row[1].lower() == language or row[1].lower().split("-")[0] == language.split("-")[0]]
        if not some:
            raise ToolError("no voice for {!r} is installed, only for {:s}. The person can add one in the Windows settings under Time and language, Speech, Add voices".format(
                language, ", ".join(sorted({row[1] for row in known}))))
        known = some
    spoke = {how["speaker"]: how["voice"] for _strip, how in mixing.ours() if how["role"] == 'SPEECH'}
    before = json.loads(thing[VOICE]) if thing is not None and VOICE in thing else spoke.get(speaker)
    if not wanted and before and any(row[0] == before[0] for row in known):
        return before
    exact = next((row for row in known if wanted and wanted.lower() in {row[0].lower(), row[0].lower().removeprefix("microsoft ")}), None)
    if exact is None and wanted and wanted.upper() not in CHARACTERS:
        raise ToolError("there is no voice {!r}. There are {:s}, and the voices {:s}".format(wanted, ", ".join(CHARACTERS), ", ".join(row[0] for row in known)))
    who = wanted.upper() if exact is None and wanted else ""
    if exact is None and not who:
        who = str(thing.get("aratasi_kind", "")) if thing is not None else ""
        who = who if who in CHARACTERS else _alike(speaker) or ('WOMAN' if thing is None else 'MAN')
    if exact is not None:
        return [exact[0], 1.0, 1.0, ""]
    gender, higher, fast, effect = CHARACTERS[who]
    fitting = [row[0] for row in known if row[2] == gender] or [row[0] for row in known]
    # Two people in one film are not to sound the same.
    taken = [json.loads(obj[VOICE]) for obj in bpy.context.scene.objects if VOICE in obj and obj != thing]
    taken += [voice for other, voice in spoke.items() if other != speaker]
    if not effect:
        for shift in (1.0, 0.93, 1.07, 0.87, 1.13):
            for name in fitting:
                if not any(t[0] == name and abs(t[1] - higher * shift) < 0.03 for t in taken):
                    return [name, round(higher * shift, 3), fast, effect]
    return [fitting[0], higher, fast, effect]


def _samples(path, higher):
    """The spoken file at 48,000 a second, as from a body that is larger or smaller."""
    with wave.open(path) as handle:
        own, channels, wide = handle.getframerate(), handle.getnchannels(), handle.getsampwidth()
        raw = handle.readframes(handle.getnframes())
    if wide != 2:
        raise ToolError("the voice gave a kind of sound that cannot be read")
    x = np.frombuffer(raw, "<i2").astype(float).reshape(-1, channels).mean(axis=1) / 32768
    size = noises.fast(len(x) + 2000)
    more = int(round(size * noises.RATE / (own * higher)))
    y = np.fft.irfft(np.fft.rfft(x, size), more) * more / size
    return y[:int(len(x) * more / size)], own * higher


def _treated(x, effect):
    if effect == "robot":
        t = np.arange(len(x)) / noises.RATE
        x = 0.55 * x * np.sign(np.sin(2 * np.pi * 72 * t)) + 0.6 * x
        for late in (0.0065, 0.0131):
            k = noises.count(late)
            x[k:] = x[k:] + 0.55 * x[:-k]
    elif effect == "rough":
        t = np.arange(len(x)) / noises.RATE
        x = np.tanh(3 * x / max(np.abs(x).max(), 1e-6)) * (0.75 + 0.25 * np.sin(2 * np.pi * 31 * t))
        x = x + 0.5 * noises.band(x, 40, 220)
    elif effect == "radio":
        x = np.tanh(4 * noises.band(x, 420, 3000, 4) / max(np.abs(x).max(), 1e-6))
        hiss = noises.band(np.random.default_rng(5).standard_normal(len(x)), 500, 4000)
        x = x + 0.02 * hiss
    return x


def _who(name):
    """The name of the figure that is meant, or whatever somebody is called who is not in the scene."""
    name = one_line(name or "")
    thing = bpy.context.scene.objects.get(meant(name)) if name else None
    if thing is not None and thing.type == 'ARMATURE':
        thing = skeleton.body(thing)
    return thing.name if thing is not None else name


def _bare(text):
    """Only the words, to compare with others."""
    return " {:s} ".format(" ".join("".join(c if c.isalnum() else " " for c in text.lower()).split()))


def _by_frame(words, first):
    marks = words if len(words) <= 24 else [words[i] for i in sorted({int(i) for i in np.linspace(0, len(words) - 1, 24)})]
    return "{:s} by frame: {:s}.".format("Words" if len(marks) == len(words) else "Some words", ", ".join(
        "{:s} {:d}".format(one_line(word), round(first + at * mixing.rate())) for at, _to, word in marks))


def said(text, voice, speed=1.0):
    """``(samples, words)``: the words as ``[from, to, word]`` in seconds. It begins with the first sound, without a pause."""
    name, higher, fast, effect = voice
    rate = float(np.clip(fast * speed / higher, 0.5, 6.0))
    found, path = _ask({"text": text, "voice": name, "rate": rate})
    x, _own = _samples(path, higher)
    os.remove(path)
    wide = noises.RATE // 100
    loud = np.sqrt((x[:len(x) // wide * wide].reshape(-1, wide) ** 2).mean(axis=1))
    heard = np.flatnonzero(loud > max(0.02 * loud.max(), 1e-4)) if len(loud) else []
    if not len(heard):
        raise ToolError("nothing is heard of this text. It may be in a script that the voice {:s} cannot read".format(name))
    begins, ends = max(heard[0] - 1, 0) * wide, min((heard[-1] + 12) * wide, len(x))
    x = noises.fades(_treated(x[begins:ends], effect), 0.004, 0.06)
    rows = found.get("words") or []
    rows = [rows] if rows and not isinstance(rows[0], list) else rows
    coded, words = text.encode("utf-16-le"), []  # Windows counts letters the way it stores them.
    for i, (at, first, last) in enumerate(rows):
        word = coded[2 * int(first):2 * int(last) + 2].decode("utf-16-le", "replace").strip()
        start = max(float(at) / higher - begins / noises.RATE, 0.0)
        until = float(rows[i + 1][0]) / higher - begins / noises.RATE if i + 1 < len(rows) else len(x) / noises.RATE
        if words and words[-1][2] == word and rows[i - 1][1] == first:  # A number is read as several words.
            words[-1][1] = round(until, 3)
            continue
        words.append([round(start, 3), round(max(until, start + 0.02), 3), word])
    for word in words:  # A word ends where it falls silent, not where the next begins.
        a, b = int(word[0] * 100), max(int(word[1] * 100), int(word[0] * 100) + 1)
        part = np.sqrt((x[a * wide:b * wide][:max((b - a), 1) * wide] ** 2)) if b * wide <= len(x) else np.abs(x[a * wide:])
        on = np.flatnonzero(part > 0.03 * np.abs(x).max())
        if len(on):
            word[1] = round(min(word[1], word[0] + on[-1] / noises.RATE + 0.03), 3)
    return x, words


# -----------------------------------------------------------------------------
# A person's own voice

def _trimmed(x):
    """Without what comes before the first and after the last word, and without the rumble below any voice."""
    x = x.mean(axis=1) if x.ndim == 2 else x
    size = noises.fast(len(x) + 4800)
    f = np.fft.rfftfreq(size, 1 / noises.RATE)
    x = np.fft.irfft(np.fft.rfft(x, size) * (1 - 1 / (1 + (f / 75) ** 6)), size)[:len(x)]
    wide = noises.RATE // 100
    if len(x) < 20 * wide:
        raise ToolError("this is too short to hold any words")
    loud = np.sqrt((x[:len(x) // wide * wide].reshape(-1, wide) ** 2).mean(axis=1))
    calm = np.convolve(loud, np.ones(5) / 5, "same")  # One click is no word.
    room = float(np.quantile(calm, 0.1))
    if calm.max() < 0.002 or calm.max() < 2.5 * room and room < 0.01:
        raise ToolError("nothing is heard in it. Is the right microphone chosen in the Windows sound settings, and may programs use it?")
    heard = np.flatnonzero(calm > min(max(3 * room, 0.04 * calm.max()), 0.3 * calm.max()))
    return noises.fades(x[max(heard[0] - 6, 0) * wide:min(heard[-1] + 16, len(loud)) * wide], 0.01, 0.08)


def _sounding(x, per):
    """What a voice sounds like from moment to moment, whoever speaks: ``per`` rows a second of how strong each range of pitches is."""
    wide, hop = 1200, noises.RATE // per
    rows = max((len(x) - wide) // hop + 1, 1)
    x = np.pad(x, (0, max(wide + (rows - 1) * hop - len(x), 0)))
    power = np.abs(np.fft.rfft(x[np.arange(wide)[None] + hop * np.arange(rows)[:, None]] * np.hanning(wide), 2048)) ** 2
    edges = np.geomspace(150, 7000, 23)
    f = np.fft.rfftfreq(2048, 1 / noises.RATE)
    bands = np.stack([power[:, (f >= a) & (f < b)].sum(axis=1) for a, b in zip(edges[:-2], edges[2:])], axis=1)
    logs = np.log(bands + 1e-4 * bands.max() + 1e-12)
    whole = logs.mean(axis=1)
    shape = logs - whole[:, None]
    whole = (whole - whole.mean()) / (whole.std() + 1e-6)
    return np.concatenate([(shape - shape.mean(axis=0)) / (shape.std() + 1e-6), 2.0 * whole[:, None]], axis=1)


def _fitted(one, other):
    """For each row of ``one`` the row of ``other`` that is the same moment of the same sentence."""
    n, m = len(one), len(other)
    cost = np.sqrt(np.maximum((one ** 2).sum(axis=1)[:, None] + (other ** 2).sum(axis=1)[None] - 2 * one @ other.T, 0)).astype(np.float32)
    best = np.full((n + 1, m + 1), np.inf, np.float32)
    best[0, 0] = 0
    for d in range(2, n + m + 1):  # Along the diagonals, whose places do not depend on each other.
        i = np.arange(max(1, d - m), min(n, d - 1) + 1)
        j = d - i
        best[i, j] = np.minimum(np.minimum(best[i - 1, j] + 1.15 * cost[i - 1, j - 1], best[i, j - 1] + 1.15 * cost[i - 1, j - 1]), best[i - 1, j - 1] + 1.4 * cost[i - 1, j - 1])
    i, j, found = n, m, np.zeros(n)
    while i > 0 and j > 0:
        found[i - 1] = j - 1
        step = int(np.argmin((best[i - 1, j - 1], best[i - 1, j], best[i, j - 1])))
        i, j = i - (step != 2), j - (step != 1)
    return found


def words_of(x, text):
    """
    When each word of ``text`` is said in a recording. The computer says the same sentence, and the two are laid over each other;
    without a voice for that the words are spread over what is heard, by their length.
    """
    if not text:
        return []
    known = []
    try:
        like = next((row[0] for row in voices()), None)
        if like and len(text) <= _LONGEST:
            spoken, known = said(text, [like, 1.0, 1.0, ""])
    except ToolError:
        known = []
    if known:
        per = int(np.clip(3000 * noises.RATE / max(len(x), len(spoken)), 10, 100))
        there = _fitted(_sounding(spoken, per), _sounding(x, per)) / per
        when = np.arange(len(there)) / per
        rows = [[float(np.interp(a, when, there)), float(np.interp(b, when, there)), word] for a, b, word in known]
    else:
        plain, wide = text.split(), noises.RATE // 100
        loud = np.sqrt((x[:len(x) // wide * wide].reshape(-1, wide) ** 2).mean(axis=1))
        voiced = np.cumsum(loud > 0.08 * loud.max()).astype(float)
        share = np.concatenate([[0], np.cumsum([len(word) + 1.5 for word in plain])])
        at = np.interp(share / share[-1] * voiced[-1], voiced, np.arange(len(voiced)) / 100)
        rows = [[float(a), float(b), word.strip(".,;:!?\"\u201c\u201d")] for a, b, word in zip(at, at[1:], plain)]
    return [[round(a, 3), round(max(b, a + 0.03), 3), word] for a, b, word in rows]


def own_voice(x, text="", speaker="", first=None, name=""):
    """
    Put a person's own recording into the film as speech. ``name`` is a spoken line that it takes the place of: then it
    begins where that did, and what is said later makes room if it takes longer. Returns what to say.
    """
    scene, rate = bpy.context.scene, mixing.rate()
    old = mixing.named(name) if name else None
    if old is not None:
        before = old[1]
        text, speaker, first = text or before.get("text", ""), speaker or before.get("speaker", ""), before["first"]
    first = float(scene.frame_current if first is None else first)
    x = _trimmed(x)
    words = words_of(x, text)
    thing = bpy.context.scene.objects.get(speaker) if speaker else None
    title = name if old is not None else one_line("{:s}: {:s}".format(speaker or "My voice", text) if text else speaker or "My voice")[:50].strip()
    number, plain = 2, title
    while old is None and mixing.named(title):
        title = "{:s} {:d}".format(plain[:46], number)
        number += 1
    fresh = not mixing.ours()
    how = {"who": thing.name if thing is not None else "", "speaker": speaker, "what": "says {!r}, in a person's own voice".format(one_line(text)[:80]) if text else "a person's own voice",
           "text": text, "voice": ["own", 1.0, 1.0, ""], "words": words, "volume": old[1]["volume"] if old is not None else 100.0}
    ends, moved = first + len(x) / noises.RATE * rate, 0
    if old is not None:
        later = sorted(((how_["first"], strip.name) for strip, how_ in mixing.ours() if how_["role"] == 'SPEECH' and strip.name != name and how_["first"] >= first), key=lambda row: row[0])
        if later and later[0][0] < ends + 0.1 * rate and later[0][0] >= first + before["seconds"] * rate - 1:
            moved = math.ceil(ends + 0.25 * rate - later[0][0])
            for at, other in later:
                mixing.shift(mixing.named(other)[0], at + moved, quiet=True)
    mixing.put(title, x, 'SPEECH', first, how)
    longer = mixing.make_room(ends + 0.4 * rate, fresh) + _lips()
    facts = mixing.balance()
    return title, "Your voice is in the film from {:.1f} to {:.1f} s (frame {:.0f} to {:.0f}).{:s}{:s}".format(
        (first - scene.frame_start) / rate, (ends - scene.frame_start) / rate, first, ends, " What is said after it comes {:.1f} s later now.".format(moved / rate) if moved else "", longer), facts


def _lips():
    """Let the mouths of those who speak go along. That it cannot, on a changed face, is no reason not to be heard."""
    from . import mouth
    try:
        words = mouth.told(mouth.follow())
    except ToolError as error:
        words = "NOTE: its mouth stays closed: {!s}.".format(error)
    return " " + words if words else ""


def waiting():
    """The spoken lines in which the computer only stands in for a person, in the order of the film."""
    return [strip.name for strip, how in mixing.ours() if how.get("stand_in")]


def speak(args):
    """The tool ``speak``."""
    if args.get("remove"):
        gone = [strip for strip, how in mixing.ours() if how["role"] == 'SPEECH' and (not args.get("name") or how.get("speaker", "").lower() == args["name"].lower() or strip.name == args["name"]) and
                ("first_frame" not in args or abs(how["first"] - args["first_frame"]) < 1)]
        if not gone:
            raise ToolError("nobody says anything there")
        count = len(gone)
        for strip in gone:
            mixing.take_off(strip)
        _lips()
        return "took {:d} spoken part{:s} away. {:s}".format(count, "" if count == 1 else "s", mixing.told(mixing.balance())).strip()
    text = " ".join(str(args.get("text") or "").split())
    own = str(args.get("voice") or "").strip().upper() == 'PERSON'
    if args.get("file"):
        from . import sounds
        title, answer, facts = own_voice(mixing.read(sounds._file(args["file"])), text, _who(args.get("name")), args.get("first_frame", mixing.after_speech()))
        words = mixing.named(title)[1]["words"]
        return "{:s}{:s} {:s}".format(answer, " " + _by_frame(words, mixing.named(title)[1]["first"]) if words else " Give text, what is said in it, to know the frame of every word.", mixing.told(facts))
    if not text:
        raise ToolError("give text, what is said")
    if len(text) > _LONGEST:
        raise ToolError("that is {:d} letters; say at most {:d} at a time".format(len(text), _LONGEST))
    speed = float(args.get("speed", 100)) / 100
    if not 0.5 <= speed <= 2.5:
        raise ToolError("speed is in percent, from 50 to 250")
    speaker = _who(args.get("name"))
    thing = bpy.context.scene.objects.get(speaker) if speaker else None
    voice = _choose({**args, "voice": ""} if own else args, thing, speaker)
    if "pitch" in args:
        voice = [voice[0], round(voice[1] * 2 ** (float(np.clip(args["pitch"], -12, 12)) / 12), 3), *voice[2:]]
    x, words = said(text, voice, speed)
    twice, answer_to = [], ""
    if thing is not None:  # Said from nowhere before, because the figure was called something else then.
        spoken = _bare(text)
        twice = [strip for strip, how in mixing.ours() if how["role"] == 'SPEECH' and not how.get("who") and _bare(how.get("text", "")) in spoken]
        if twice:
            args = {"first_frame": min(mixing.named(strip.name)[1]["first"] for strip in twice), **args}
            answer_to = " It takes the place of the same words, which a voice from nowhere said before."
            for strip in twice:
                mixing.take_off(strip)
    if args.get("room") and args["room"] != 'NONE':
        x = noises.room(x, args["room"]).mean(axis=1)
    rate, first, waits = mixing.rate(), float(args.get("first_frame", mixing.after_speech())), ""
    if thing is not None and "first_frame" not in args:
        arrives = acting.arrives(thing)
        if arrives is not None and arrives > first:
            first, waits = float(arrives), " It waits until {:s} has done what it does before; give first_frame if it talks meanwhile.".format(one_line(thing.name))
    title = one_line(args.get("label") or "{:s}: {:s}".format(speaker or "Voice", text))[:50].strip()
    known = mixing.named(title)
    if known is not None and abs(known[1]["first"] - first) >= 1:  # The same words again, at another moment.
        number = 2
        while mixing.named("{:s} {:d}".format(title[:46], number)):
            number += 1
        title = "{:s} {:d}".format(title[:46], number)
    if thing is not None:
        thing[VOICE] = json.dumps(voice)
    fresh = not mixing.ours()
    how = {"who": thing.name if thing is not None else "", "speaker": speaker, "what": "says {!r}".format(one_line(text)[:80]), "text": text, "voice": voice, "words": words, "volume": float(args.get("volume", 100))}
    if own:
        how["stand_in"] = True
    mixing.put(title, x, 'SPEECH', first, how)
    last = first + words[-1][1] * rate if words else first + len(x) / noises.RATE * rate
    longer = mixing.make_room(first + len(x) / noises.RATE * rate + 0.4 * rate, fresh)
    over = [strip.name for strip, other in mixing.ours() if other["role"] == 'SPEECH' and strip.name != title and other["first"] < last and other["first"] + other["seconds"] * rate > first]
    answer = "{:s} says it from frame {:.4g} to {:.4g} ({:.2f} s), voice {:s}{:s}. {:s}".format(
        speaker or "A voice", first, last, (last - first) / rate, voice[0].removeprefix("Microsoft "),
        ", made {:s}".format("higher" if voice[1] > 1 else "deeper") if abs(voice[1] - 1) > 0.01 else "", _by_frame(words, first))
    if own:
        answer += " The computer only stands in: tell the person to press the microphone on this line in the film strip of Animate and to say it themselves. The words then get new frames."
    if speaker and thing is None:
        answer += " There is no object called {:s}, so it is a voice from nowhere, such as a narrator.".format(speaker)
    if not speaker:
        seen = [one_line(o.name) for o in bpy.context.scene.objects if "aratasi_kind" in o and not o.hide_render]
        if seen:
            answer += " NOTE: no mouth moves with it, because nobody was named. If {:s} says it, call speak again with name {:s} and the same text, which takes the place of this.".format(
                seen[0] if len(seen) == 1 else "one of " + ", ".join(seen[:5]), "\"{:s}\"".format(seen[0]) if len(seen) == 1 else "of who it is")
    answer += waits + answer_to + _lips()
    if over:
        answer += " WARNING: at the same time as {:s}; give a later first_frame if they should not talk at once.".format(", ".join(map(one_line, over[:3])))
    return answer + longer + " " + mixing.told(mixing.balance())
