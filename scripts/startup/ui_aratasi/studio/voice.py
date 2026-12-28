# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Bringing in sounds, and recording one's own voice for a line of the film. The microphone is on only from the button Record until the
last word, and goes off at once when the panel is closed.
"""

import bpy

from .. import hooks, microphone
from . import parts, ui, work
from .ui import io

source = None  # What to record from instead of the microphone, for tests.
_now = {"take": None, "samples": None, "line": "", "text": "", "note": "", "plays": None}


def _redraw():
    from . import canvas
    canvas.redraw()


def choices(drawn):
    """What the button Sound offers."""
    if io.open != "sound":
        return
    s = drawn.s
    zone = io.zone("bench.sound")
    anchor = zone.box[0] if zone else drawn.p.width / 2
    w = 300 * s
    rows = (("mic", "Record my voice", lambda c: begin()), ("mic", "My voice from a file\u2026", lambda c: _choose(True)),
            ("sound", "Music or a sound from a file\u2026", lambda c: _choose(False)))
    x, top, w = parts._sheet(drawn, min(max(anchor - 90 * s, parts.MARGIN * s), drawn.p.width - w - parts.MARGIN * s), (parts.MARGIN + parts.BENCH + 10) * s, w,
                             (len(rows) * 38 + 104) * s, title="Put into the film")
    for index, (icon, word, does) in enumerate(rows):
        drawn.button("sound.{:d}".format(index), x, top - (index + 1) * 38 * s + 4 * s, w, 34 * s, word, does, icon=icon, align='LEFT', size=13.5)
    drawn.p.paragraph(x + 6 * s, top - len(rows) * 38 * s - 4 * s, "The assistant can make speech, sounds and music. Just say what you want to hear.", w - 12 * s, 12, "quiet")


def _choose(voice):
    parts._open_dialog(lambda: bpy.ops.aratasi.studio_sound('INVOKE_DEFAULT', voice=voice))


# -----------------------------------------------------------------------------
# Recording

def begin(line=""):
    """Open the panel, for a line of the film or for whatever the person wants to say. Nothing is recorded yet."""
    from ..assistant import mixing
    row = mixing.named(line) if line else None
    stop()
    _now.update(take=None, samples=None, line=line if row is not None else "", text=row[1].get("text", "") if row is not None else "", note="" if source is not None else microphone.problem())
    if row is not None:
        bpy.context.scene.frame_set(int(row[1]["first"]))
    io.open, io.open_data = "voice", None
    _redraw()


def stop():
    """The microphone goes off, and what is being played stops."""
    take = _now["take"]
    if take is not None and take.running:
        take.stop()
        _now["samples"] = take.samples()
    if _now["plays"] is not None:
        _now["plays"].stop()
        _now["plays"] = None


def _record():
    stop()
    if bpy.context.screen is not None and bpy.context.screen.is_animation_playing:
        bpy.ops.screen.animation_cancel(restore_frame=False)  # Or it would be recorded too.
    take = microphone.Take(source() if source is not None else None)
    try:
        take.start()
    except OSError as ex:
        _now["note"] = str(ex)
        return
    _now.update(take=take, samples=None, note="")
    if not bpy.app.timers.is_registered(_listen):
        bpy.app.timers.register(_listen, first_interval=0.03)


def _listen():
    take = _now["take"]
    if take is None or not take.running:
        return None
    try:
        if io.open != "voice":  # Closed: nobody is to be heard who does not know it.
            take.stop()
            _now.update(take=None, samples=None)
            return None
        if not take.listen():
            _now["samples"] = take.samples()
            if not take.spoke:
                _now["note"] = "Nothing was heard. Is the right microphone chosen in the Windows sound settings?"
    except Exception:
        hooks.record_error("the microphone")
        take.stop()
        _now.update(take=None, note="The recording stopped by an error")
        return None
    _redraw()
    return 0.03 if take.running else None


def _hear():
    import aud
    if _now["plays"] is not None:
        _now["plays"].stop()
    x = _now["samples"]
    peak = max(float(abs(x).max()), 1e-4)
    _now["plays"] = aud.Device().play(aud.Sound.buffer((x * min(0.7 / peak, 30.0)).reshape(-1, 1).astype("float32"), microphone.RATE))


def _keep():
    from ..assistant import speech
    from ..assistant.base import ToolError
    x, line, text = _now["samples"], _now["line"], _now["text"]
    stop()
    try:
        _title, said, _facts = speech.own_voice(x, text, name=line)
    except ToolError as ex:
        _now["note"] = str(ex)[0].upper() + str(ex)[1:]
        return
    ui.undo_step("Your voice")
    rest = speech.waiting()
    if line and rest:
        begin(rest[0])
        _now["note"] = said + " This is the next line."
    else:
        _now.update(take=None, samples=None, line="", text="")
        io.close()
        work.say(said)
    _redraw()


def panel(drawn):
    if io.open != "voice":
        return
    from ..assistant import mixing
    p, s, scene = drawn.p, drawn.s, drawn.context.scene
    take, line = _now["take"], _now["line"]
    running, done = take is not None and take.running, _now["samples"] is not None and len(_now["samples"]) > 0
    row = mixing.named(line) if line else None
    w = 480 * s
    inner = w - 36 * s
    words = p.paragraph_height("\u201c" + _now["text"] + "\u201d", inner, 19) if line else 74 * s
    note = p.paragraph_height(_now["note"], inner, 12.5) + 8 * s if _now["note"] else 0
    h = words + note + 178 * s
    who = row[1].get("speaker") if row is not None else ""
    x, top, _w = parts._sheet(drawn, parts.middle(drawn) - w / 2, max((p.height - h) / 2, (parts.MARGIN + parts.BENCH + 10) * s), w, h,
                              title="Say it for {:s}".format(who) if who else "Your voice")
    x += 4 * s
    if line:
        top -= p.paragraph(x, top - 4 * s, "\u201c" + _now["text"] + "\u201d", inner, 19) + 14 * s
    else:
        fps = scene.render.fps / scene.render.fps_base
        p.text(x, top - 16 * s, "It begins at {:.1f} s, where the film stands now.".format((scene.frame_current - scene.frame_start) / fps), 13.5, "ink", width=inner)

        def typed(_context, text):
            _now["text"] = " ".join(text.split())
        drawn.field("voice.text", x, top - 66 * s, inner, 36 * s, _now["text"], typed, hint="What you say, if every word should have its frame", size=13.5)
        top -= 82 * s

    # How loud it is, so that one sees that one is heard.
    level = min(take.level / 0.25, 1.0) ** 0.5 if running else 0.0
    level = ui.ease("voice.level", level, 30.0)
    p.rect(x, top - 12 * s, inner, 10 * s, "well", 5 * s)
    if level > 0.02:
        p.rect(x, top - 12 * s, max(inner * level, 10 * s), 10 * s, "point" if running else "accent", 5 * s)
    seconds = take.seconds if running else len(_now["samples"]) / microphone.RATE if done else 0.0
    told = "Listening\u2026 {:.1f} s. It stops by itself when you have finished.".format(seconds) if running else \
        "{:.1f} s recorded.".format(seconds) if done else "The microphone is off until you press Record. Nothing leaves this computer."
    p.text(x, top - 34 * s, told, 12.5, "quiet", width=inner)
    top -= 48 * s
    if _now["note"]:
        top -= p.paragraph(x, top, _now["note"], inner, 12.5, "warn") + 8 * s

    y, high = top - 48 * s, 42 * s
    if running:
        def halt(_context):
            stop()
            _redraw()
        drawn.button("voice.stop", x, y, inner, high, "Stop", halt, icon="stop", kind='MAIN')
    elif done:
        each = (inner - 16 * s) / 3
        drawn.button("voice.hear", x, y, each, high, "Listen", lambda c: _hear(), icon="play", kind='SOFT')
        drawn.button("voice.again", x + each + 8 * s, y, each, high, "Again", lambda c: _record(), icon="mic", kind='SOFT')
        drawn.button("voice.keep", x + 2 * (each + 8 * s), y, each, high, "Keep it", lambda c: _keep(), icon="check", kind='MAIN')
    else:
        drawn.button("voice.record", x, y, inner, high, "Record", lambda c: _record(), icon="mic", kind='MAIN', enabled=source is not None or not microphone.problem())


def forget():
    """Another file is opened."""
    stop()
    _now.update(take=None, samples=None, line="", text="", note="")
