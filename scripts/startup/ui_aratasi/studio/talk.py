# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The assistant's column. It has the right side of the window to itself.

Everything here goes through the assistant's own functions and operators, so what it may do and
what has to be asked first is decided in one place.
"""

import functools
import math
import os
import re
import time
import weakref

import bpy

from .. import assistant, progress, project, state
from ..assistant import checkpoints, journal, keystore, library, providers, spot, style
from . import look, paint, parts, shell, ui, work
from .ui import io

_read = {"call": ""}  # The question whose script was scrolled through to its end.
_problem = {"text": ""}
_STILL = "It still asks before it deletes or overwrites files, starts programs, goes online or changes aratasi itself. " \
    "A copy from before each request is kept"
_opened = weakref.WeakKeyDictionary()  # Of each conversation, the lines that were opened to be read in full.
_names = {"typed": None, "since": 0.0, "found": []}  # What the letters after an @ may mean.

_IDEAS = {
    'HOME': ("Make a wooden stool with three legs", "Build a small lighthouse on a rock", "Make a coffee mug with my name on it"),
    'MODEL': ("Make a simple wooden chair", "Round the edges a little more", "Put four of these in a circle"),
    'SCULPT': ("Shape this into a friendly face", "Make the surface look like stone", "Smooth out the lumps"),
    'PAINT': ("Paint it like old copper", "Give it red and white stripes", "Make it look worn at the edges"),
    'LIGHT': ("Light it like a rainy evening", "Make the shadows softer", "Put a warm lamp on the left"),
    'ANIMATE': ("Let it spin once around in three seconds", "Make it hop twice", "Move the camera slowly around it"),
    'RENDER': ("Find a better angle for the picture", "Put it on a wooden table by a window", "Blur the background"),
}


def ask(context, text):
    """Send ``text``. What stands in the way is shown in the column."""
    if not state.data["assistant_enabled"]:
        state.put("assistant_enabled", True)
    if context.screen.is_animation_playing:
        bpy.ops.screen.animation_cancel(restore_frame=False)  # It works on a scene that stands still.
    problem = assistant.send(text.strip())
    _problem["text"] = problem
    if problem:
        context.window_manager.aratasi_prompt = text  # Not lost.
    else:
        context.window_manager.aratasi_prompt = ""
        from . import home
        if home.shown():
            home._empty(context)
            home.hide()
    io.scrolls.pop("talk", None)
    io.scrolls["talk:end"] = True


def open_column():
    if not state.data["assistant_enabled"]:
        parts._toggle_assistant(None)


def point_at(target):
    """Put a name into the box, ready for the words about it."""
    open_column()
    manager = bpy.context.window_manager
    words = manager.aratasi_prompt.rstrip()
    ui.begin_typing("talk.prompt", (words + " " if words else "") + "@" + target.label + " ")
    ui.io.selected_all = False


def _pointing():
    """What is being typed after an @, or None."""
    if io.focus != "talk.prompt" or io.selected_all:
        return None
    match = re.search(r"(?:^|(?<=[\s(,]))@([^@\n]{0,60})$", io.text[:io.caret])
    return match.group(1) if match else None


def _suggested():
    typed = _pointing()
    if typed is None:
        return []
    if _names["typed"] != typed or time.monotonic() - _names["since"] > 2.0:
        _names.update(typed=typed, since=time.monotonic(), found=project.suggestions(typed))
    return _names["found"]


def _take(target):
    """Finish the name that is being typed."""
    typed = _pointing()
    if typed is None:
        return
    before = io.text[:io.caret - len(typed)] + target.label + " "
    io.text, io.caret = before + io.text[io.caret:].lstrip(), len(before)
    bpy.context.window_manager.aratasi_prompt = io.text


def _pick_first():
    found = _suggested()
    if found:
        _take(found[0])
    return bool(found)


def _suggestions(drawn, x, y, w):
    """What the letters after an @ may mean, above the box."""
    found = _suggested()
    if not found:
        return
    p, s = drawn.p, drawn.s
    line = 32 * s
    h = len(found) * line + 34 * s
    p.layer()
    p.sheet(x, y + 6 * s, w, h, 14 * s)
    drawn.block("talk.names", x, y + 6 * s, w, h)
    at = y + h - 16 * s
    p.text(x + 14 * s, at, "Point at (Enter takes the first)", 12, "quiet", bold=True)
    for index, target in enumerate(found):
        at -= line
        hover = drawn.zone("talk.name{:d}".format(index), x + 5 * s, at - 5 * s, w - 10 * s, line - 2 * s,
                           click=lambda c, target=target: _take(target))
        if hover or index == 0:
            p.rect(x + 5 * s, at - 5 * s, w - 10 * s, line - 2 * s, "hover" if hover else "well", 9 * s)
        p.icon(target.icon, x + 13 * s, at + 2 * s, 16 * s)
        kind = paint.text_width(target.words, round(11.5 * s, 1)) + 16 * s
        p.text(x + 38 * s, at + 5 * s, target.label, 13.5, "ink", width=w - 50 * s - kind)
        p.text(x + w - 14 * s, at + 5 * s, target.words, 11.5, "quiet", align='RIGHT')


def _code_lines(code, size, width):
    """A script cut into lines that fit. Spaces are kept and nothing is left out."""
    lines = []
    for line in code.expandtabs(4).split("\n"):
        indent = ""
        while True:
            rest = indent + line
            if paint.text_width(rest, size) <= width or len(rest) <= len(indent) + 1:
                lines.append(rest)
                break
            low, high = len(indent) + 1, min(len(rest), 400)
            while low < high:
                middle = (low + high + 1) // 2
                if paint.text_width(rest[:middle], size) <= width:
                    low = middle
                else:
                    high = middle - 1
            lines.append(rest[:low])
            line, indent = rest[low:], "      "
    return lines


def _grip(drawn, x, bottom, top):
    """The edge of the column, to drag it wider or narrower."""
    p, s = drawn.p, drawn.s

    def drag(_context, start, dx, _dy, _event):
        parts.set_assistant_width(start - dx / s)

    def toggle(_context):
        parts.set_assistant_width(parts.ASSISTANT if parts.assistant_width() > parts.ASSISTANT + 40 else 600)
        state.save()
    hover = drawn.zone("talk.width", x - 8 * s, bottom + 24 * s, 16 * s, top - bottom - 72 * s, drag=drag, release=lambda c: state.save(), click=toggle,
                       field=parts.assistant_width(), tip="Drag to make the assistant wider or narrower")
    middle = (top + bottom) / 2
    p.rect(x - 3 * s, middle - 24 * s, 6 * s, 48 * s, "accent" if hover or drawn.pressed("talk.width") else "line", 3 * s)


def column(drawn):
    if not parts.assistant_shown() or io.open == "picture":
        return
    p, s, context = drawn.p, drawn.s, drawn.context
    w = parts.assistant_width() * s
    x = p.width - w - parts.MARGIN * s / 2
    bottom, top = parts.MARGIN * s / 2, p.height - parts.MARGIN * s / 2
    p.sheet(x, bottom, w, top - bottom, 20 * s)
    drawn.block("talk", x, bottom, w, top - bottom)
    _grip(drawn, x, bottom, top)
    inner, width = x + 18 * s, w - 36 * s
    current = assistant.session()

    p.icon("spark", inner - 2 * s, top - 42 * s, 22 * s)
    p.text(inner + 28 * s, top - 37 * s, "Assistant", 17, "ink", bold=True)
    right = x + w - 14 * s
    # The very corner of the window belongs to the program, see shell.watch().
    drawn.sign("talk.close", right - 66 * s, top - 46 * s, 30 * s, "close", parts._toggle_assistant, tip="Close the assistant")
    drawn.sign("talk.setup", right - 98 * s, top - 46 * s, 30 * s, "gear", lambda c: io.toggle("talk"), on=io.open == "talk",
               tip="Where it runs, which model, when it asks")
    if current is not None:
        drawn.sign("talk.new", right - 130 * s, top - 46 * s, 30 * s, "plus", lambda c: _show(None),
                   tip="Start another conversation. This one goes on with its work, and both work in your scene")
    if journal.any_kept():
        drawn.sign("talk.history", right - (162 if current is not None else 130) * s, top - 46 * s, 30 * s, "book", _history,
                   tip="Earlier conversations, and the notes it keeps")
    _runs_on(drawn, inner - 6 * s, top - 76 * s, width + 12 * s)
    crew = assistant.conversations()
    if crew:
        top -= _tabs(drawn, inner - 6 * s, top - 84 * s, width + 12 * s, crew, current)

    _auto(drawn, inner, bottom + 7 * s, width)
    box = floor = _prompt(drawn, inner - 6 * s, bottom + 36 * s, width + 12 * s, current)
    floor = _attached(drawn, inner - 6 * s, floor, width + 12 * s)
    if current is not None and current.status == "approval" and current.pending:
        floor = _question(drawn, inner - 6 * s, floor + 10 * s, width + 12 * s, top - 158 * s, current)
    elif current is not None and current.busy:
        floor = _working(drawn, inner, floor + 6 * s, width, current)
    elif current is not None and current.cut_off:
        floor += 6 * s
        drawn.button("talk.go_on", inner - 6 * s, floor, width + 12 * s, 30 * s, "Go on where it stopped", _go_on,
                     icon="play", size=13, kind='SOFT', tip="Its last request was cut off. Asks it to finish that")
        floor += 32 * s
    _messages(drawn, x + 6 * s, floor + 8 * s, w - 12 * s, top - 86 * s - floor - 8 * s, inner, width, current)
    _suggestions(drawn, inner - 6 * s, box, width + 12 * s)


def _auto(drawn, x, y, w):
    """Whether it goes ahead by itself: always in sight, as it decides what happens without a yes."""
    when = assistant.asking()
    narrow = w < 290 * drawn.s  # No room for the words beside the switch: they are in the tip then.
    drawn.switch("talk.auto", x, y, w, 24 * drawn.s, "Auto mode", when == 'AUTO',
                 lambda c: assistant.set_asking('AUTO' if when != 'AUTO' else 'EVERY' if state.data["assistant_ask_first"] else 'MATTERS'),
                 note="" if narrow else {'AUTO': "Goes ahead without asking", 'EVERY': "Asks before every change", 'MATTERS': "Asks before scripts and files"}[when],
                 last=True, tip="Goes ahead without a yes for each step. " + _STILL)


def _show(conversation):
    if ui.io.focus == "talk.prompt":
        ui.stop_typing()
    assistant.show(conversation)
    _problem["text"] = ""
    io.scrolls.pop("talk", None)
    io.scrolls["talk:end"] = True


def _forget(_context):
    """Close the shown conversation and bring another one into view."""
    assistant.reset()
    left = assistant.conversations()
    _show(left[-1] if left else None)


def _tabs(drawn, x, top, w, crew, current):
    """A tab for each conversation, with a dot that says how it is getting on. Returns the height used."""
    p, s = drawn.p, drawn.s
    shown = [*crew, *([] if current is not None else [None])]
    gap, high = 5 * s, 26 * s
    across = 2 if len(shown) in {2, 4} else 3  # In rows, so that the names can be read.
    each = min((w - gap * (across - 1)) / across, 170 * s)
    rows = math.ceil(len(shown) / across)
    for index, one in enumerate(shown):
        left, y, on = x + index % across * (each + gap), top - high - index // across * (high + gap), one is current
        title = getattr(getattr(one, "desk", None), "title", "") or "Conversation" if one is not None else "New"
        waits = one is not None and one.status == "approval"
        tip = title + (": it has a question for you" if waits else ": working" if one is not None and one.busy else "")
        hover = drawn.zone("talk.tab{:d}".format(index), left, y, each, high, click=lambda c, one=one: _show(one), tip=tip)
        p.rect(left, y, each, high, "tint" if on else "hover" if hover else "well", 10 * s)
        busy = one is not None and one.busy
        p.rect(left + 9 * s, y + 9.5 * s, 7 * s, 7 * s, "bad" if waits else "accent" if busy else "paper", 3.5 * s,
               edge="bad" if waits else "accent" if busy else "quiet", edge_width=1.3 * s)
        room = each - 24 * s
        if on and one is not None and not one.busy and each > 60 * s:
            room -= 22 * s
        if room > 14 * s:
            p.text(left + 21 * s, y + 9 * s, title, 12, "ink", bold=on, width=room)
        if on and one is not None and not one.busy and each > 60 * s:
            drawn.sign("talk.forget", left + each - 24 * s, y + 2 * s, 22 * s, "close", _forget, tip="Close this conversation. What it made stays")
    return rows * (high + gap) + 1 * s


def _attached(drawn, x, y, w):
    """The files the conversation works from, above the box. Returns the y above them."""
    from ..assistant import attach
    p, s = drawn.p, drawn.s
    if spot.pending:  # The places pointed at, which go with the next request.
        y += 6 * s
        words = ", ".join("{:s} on {:s}".format(part, name) for name, part in spot.pending)
        p.rect(x, y, w, 26 * s, "well", 10 * s)
        p.icon("pin", x + 7 * s, y + 6 * s, 14 * s)
        p.text(x + 27 * s, y + 9 * s, words, 12, "ink", width=w - 54 * s)
        drawn.sign("talk.unmark", x + w - 24 * s, y + 2 * s, 22 * s, "close", lambda c: spot.forget(), tip="Forget what was pointed at")
        y += 26 * s
    paths = attach.all_of(assistant.workplace())
    if not paths:
        return y
    high, gap = 26 * s, 5 * s
    each = (w - gap) / 2
    rows = [paths[i:i + 2] for i in range(0, len(paths), 2)]
    more = max(len(paths) - 6, 0)
    y += 6 * s
    for row in reversed(rows[:3]):
        for index, path in enumerate(row):
            left, name = x + index * (each + gap), os.path.basename(path)
            p.rect(left, y, each, high, "well", 10 * s)
            p.icon(project.icon_for(project.kind_of(path)), left + 7 * s, y + 6 * s, 14 * s)
            last = more and row is rows[2] and index == 1
            p.text(left + 27 * s, y + 9 * s, "and {:d} more".format(more + 1) if last else name, 12, "ink", width=each - 54 * s)
            drawn.sign("talk.file{:d}".format(paths.index(path)), left + each - 24 * s, y + 2 * s, 22 * s, "close",
                       lambda c, path=path: bpy.ops.aratasi.assistant_reference_clear(filepath=path), tip="Take away " + name)
        y += high + gap
    return y


def _runs_on(drawn, x, y, w):
    """What the assistant is using, always in sight. A press opens the choices."""
    p, s = drawn.p, drawn.s
    ready = not assistant.problem_before_sending()
    hover = drawn.zone("talk.runs_on", x, y, w, 24 * s, click=lambda c: io.toggle("talk"),
                       tip="What the assistant runs on. Press to change it")
    p.rect(x, y, w, 24 * s, "hover" if hover else "well", 12 * s)
    p.rect(x + 10 * s, y + 8 * s, 8 * s, 8 * s, "accent" if ready else "paper", 4 * s,
           edge="accent" if ready else "quiet", edge_width=1.5 * s)
    p.text(x + 26 * s, y + 8 * s, assistant.running_on(), 12.5, "ink", width=w - 36 * s)


def _working(drawn, x, y, w, current):
    p, s = drawn.p, drawn.s
    _state, _words, seconds, steps = progress.follow(current)
    p.text(x, y + 10 * s, "Step {:d}, {:s}".format(steps, progress.duration(seconds)), 13, "quiet")
    drawn.button("talk.stop", x + w - 74 * s, y + 1 * s, 76 * s, 28 * s, "Stop", lambda c: bpy.ops.aratasi.assistant_stop(),
                 icon="stop", size=13, kind='SOFT')
    io.restless = not look.reduced_motion() or io.restless
    return y + 32 * s


_RULED = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?\s*$")  # The line under the head of a table.


def _row(line):
    """The cells of one row of a table."""
    line = line.strip().replace("\\|", "\0")
    line = line[1:] if line.startswith("|") else line
    line = line[:-1] if line.endswith("|") else line
    return [cell.strip().replace("\0", "|") for cell in line.split("|")]


def _untabled(lines):
    """Tables as lists, as the column is too narrow for them: one line for a row, and the head above."""
    told, inside = [], False
    for i, line in enumerate(lines):
        if i + 1 < len(lines) and "|" in line and _RULED.match(lines[i + 1]):
            told.append(" \u00b7 ".join(cell for cell in _row(line) if cell))
        elif i and _RULED.match(line) and "|" in lines[i - 1]:
            inside = True
        elif inside and "|" in line:
            told.append("- " + " \u00b7 ".join(cell for cell in _row(line) if cell))
        else:
            inside = False
            told.append(line)
    return told


@functools.lru_cache(maxsize=200)
def _plain(text):
    """What a model writes, without the marks it uses for bold words, headings, lists and tables."""
    lines = []
    for line in _untabled(text.split("\n")):
        if line.strip().startswith("```") or re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", line):
            continue
        line = re.sub(r"^\s*#{1,6}\s+", "", line)
        line = re.sub(r"^(\s*)[*\-+]\s+", r"\1• ", line)
        line = re.sub(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1", r"\2", line)
        line = re.sub(r"(?<![\w*])\*(?=\S)([^*]+?)(?<=\S)\*(?![\w*])", r"\1", line)
        lines.append(re.sub(r"`([^`]+)`", r"\1", line))
    return "\n".join(lines).strip()


def _watch(_context=None):
    """Play what was made to move from its beginning, with the film strip in view."""
    context = bpy.context
    if context.screen.is_animation_playing:
        ui.run("screen.animation_play", undo=False)
        return
    from . import work
    if shell.stage(context) in {'MODEL', 'LIGHT'} and context.mode == 'OBJECT':
        work.go(context, 'ANIMATE')
    work.see_movement(context)
    context.scene.frame_set(context.scene.frame_start)
    ui.run("screen.animation_play", undo=False)


def _status(drawn, x, y, w, now):
    """Under the last message: what it is doing right now, or that it has finished."""
    p, s = drawn.p, drawn.s
    what, words, seconds, steps = now
    middle = y + 13 * s
    if shell.place() == 'SCENE' and time.monotonic() >= work.look_again():
        shell.later(lambda: work.follow_work(bpy.context, progress.request()), 0.02)
    if what == "busy":
        turn = 0.0 if look.reduced_motion() else time.monotonic() * 5
        ring = [(x + 8 * s + math.cos(turn - i * 0.22) * 7 * s, middle + math.sin(turn - i * 0.22) * 7 * s) for i in range(21)]
        p.line(ring, 2.4 * s, "accent")
        dots = 3 if look.reduced_motion() else int(time.monotonic() * 2.5) % 4
        p.text(x + 26 * s, middle - 5 * s, words + "." * dots, 14.5, "accent", bold=True, width=w - 30 * s)
        return
    if progress.moved():
        playing = drawn.context.screen.is_animation_playing
        drawn.button("talk.play", x + w - 78 * s, y - 2 * s, 80 * s, 30 * s, "Stop" if playing else "Play",
                     lambda c: shell.later(_watch), icon="pause" if playing else "play", kind='SOFT', size=13,
                     tip="Watch it move (Space)")
        w -= 86 * s
        if shell.place() == 'SCENE' and progress.first_look():
            shell.later(_watch, 0.1)
    session = assistant.session()
    taken = session is not None and session.may_bring_back()
    text = "Taken back" if taken else "{:s}, {:d} step{:s} in {:s}".format(words, steps, "" if steps == 1 else "s", progress.duration(seconds))
    if taken or session is not None and session.may_take_back():
        title = "Bring back" if taken else "Take back"
        wide = 108 * s if w - 30 * s - paint.text_width(text, 13 * s, True) > 112 * s else 34 * s  # Only its sign where there is no room for words.
        drawn.button("talk.back", x + w - wide + 2 * s, y - 2 * s, wide, 30 * s, title if wide > 40 * s else "",
                     lambda c: shell.later(lambda: (session.bring_back if taken else session.take_back)()), icon="redo" if taken else "undo", kind='SOFT', size=13,
                     tip="Do it all again" if taken else "Take back everything it did for this request")
        w -= wide + 6 * s
    if paint.text_width(text, 13 * s, True) > w - 30 * s:
        text = "{:s} in {:s}".format(words, progress.duration(seconds)) if not taken else text
    p.icon("check" if what == "done" else "alert", x + 1 * s, middle - 7 * s, 14 * s, 'PLAIN' if what == "done" else 'BAD')
    p.text(x + 26 * s, middle - 5 * s, text, 13, "ink", bold=True, width=w - 30 * s)


def _unfold(session, index):
    """Open or close one line of a conversation, which stays where it is."""
    _opened.setdefault(session, set()).symmetric_difference_update({index})
    io.scrolls["talk:end"] = False


def _shortened(text, width, s):
    """The beginning of a long answer that a later one replaced, or an empty text if it is short."""
    lines = paint.wrap(text, round(14 * s, 1), width)
    return "\n".join(lines[:3]).rstrip(" .,:;") + "…" if len(lines) > 5 else ""


def _messages(drawn, x, y, w, h, inner, width, current):
    p, s, context = drawn.p, drawn.s, drawn.context
    if h < 40 * s:
        return
    opened = _opened.get(current, ()) if current is not None else ()
    log = []
    for kind, text, index in progress.told(current.log, current.busy, opened)[-200:] if current is not None else ():
        if kind in {"assistant", "earlier"}:
            text = _plain(text)
            short = _shortened(text, width, s) if kind == "earlier" else ""
            log.append(("assistant", text if not short or index in opened else short, index))
            if short:
                log.append(("more", "Show less" if index in opened else "Show all of it", index))
        else:
            log.append((kind, text, index))
    if not log:
        _start(drawn, inner, y, width, h)
        return
    gap = 12 * s
    heights = []
    for kind, text, _index in log:
        if kind == "you":
            heights.append(p.paragraph_height(text, width - 52 * s, 14) + 20 * s + gap)
        elif kind == "assistant":
            heights.append(p.paragraph_height(text, width, 14) + gap)
        elif kind in {"fold", "more"}:
            heights.append(26 * s)
        elif kind == "action":
            heights.append(p.paragraph_height(text, width - 26 * s, 12.5) + gap * 0.55)
        else:
            heights.append(p.paragraph_height(text, width - 28 * s, 13) + 16 * s + gap)
    now = progress.follow(current)
    content = sum(heights) + (34 if now else 8) * s
    at = drawn.scrolled("talk", x, y, w, h, content, stick=True)
    if content < h:
        at = y + h
    for (kind, text, index), height in zip(log, heights):
        if at - height < y + h and at > y:  # Only what can be seen.
            if kind == "you":
                block = height - gap
                lines = paint.wrap(text, round(14 * s, 1), width - 52 * s)
                wide = max(paint.text_width(line, round(14 * s, 1)) for line in lines) + 26 * s
                p.rect(inner + width - wide, at - block, wide, block, "tint", 14 * s)
                p.paragraph(inner + width - wide + 13 * s, at - 10 * s, text, width - 52 * s, 14, "ink")
            elif kind == "assistant":
                p.paragraph(inner, at, text, width, 14, "ink")
            elif kind in {"fold", "more"}:
                hover = drawn.zone("talk.{:s}{:d}".format(kind, index), inner - 4 * s, at - 22 * s, width, 24 * s,
                                   click=functools.partial(lambda one, line, _context: _unfold(one, line), current, index))
                if kind == "fold":
                    p.icon("down" if index in opened else "right", inner + 1 * s, at - 16 * s, 12 * s, 'PLAIN' if hover else 'QUIET')
                p.text(inner + (24 if kind == "fold" else 0) * s, at - 14 * s, text, 12.5, "accent" if hover or kind == "more" else "quiet",
                       width=width - 28 * s)
            elif kind == "action":
                p.icon("check", inner + 1 * s, at - 15 * s, 13 * s, 'QUIET')
                p.paragraph(inner + 24 * s, at, text, width - 26 * s, 12.5, "quiet")
            else:
                block = height - gap
                p.rect(inner - 6 * s, at - block, width + 12 * s, block, "well", 11 * s)
                p.icon("alert", inner + 2 * s, at - 24 * s, 15 * s, 'BAD')
                p.paragraph(inner + 24 * s, at - 8 * s, text, width - 28 * s, 13, "ink")
        at -= height
    if now and at > y:
        _status(drawn, inner, at - 28 * s, width, now)
    drawn.scrolled_end()


def _start(drawn, x, y, w, h):
    """An empty column says what it is for."""
    p, s, context = drawn.p, drawn.s, drawn.context
    top = y + h - 6 * s
    top -= p.paragraph(x, top, "Say what you want in your own words. It works in the same scene as you, and Undo takes back "
                       "whatever it does.", w, 14, "quiet") + 18 * s
    from . import home
    ideas = _IDEAS['HOME' if home.shown() else shell.stage(context)]
    for index, idea in enumerate(ideas):
        high = p.paragraph_height(idea, w - 28 * s, 13.5) + 20 * s
        if top - high < y:
            break
        hover = drawn.zone("talk.idea{:d}".format(index), x - 4 * s, top - high, w + 8 * s, high,
                           click=lambda c, idea=idea: ui.begin_typing("talk.prompt", idea), tip="Puts it in the box below. Nothing is sent yet")
        p.rect(x - 4 * s, top - high, w + 8 * s, high, "hover" if hover else "well", 12 * s)
        p.paragraph(x + 10 * s, top - 10 * s, idea, w - 28 * s, 13.5, "ink")
        top -= high + 8 * s
    copies = checkpoints.recent()
    if copies and top - 34 * s > y:
        drawn.button("talk.copies", x - 8 * s, y, 190 * s, 30 * s, "Go back to before", _copies, icon="undo", size=12.5, align='LEFT',
                     tip="Copies kept from before the assistant changed something")


def _history(_context):
    shell.later(lambda: bpy.ops.wm.call_menu(name="ARATASI_MT_assistant_history"), 0.02)


def _go_on(_context):
    _problem["text"] = assistant.send(assistant.GO_ON)


def _copies(_context):
    shell.later(lambda: bpy.ops.wm.call_menu(name="ARATASI_MT_assistant_checkpoints"), 0.02)


def _prompt(drawn, x, y, w, current):
    """The box to type in, growing with its words. Returns the y above it."""
    p, s, context = drawn.p, drawn.s, drawn.context
    busy = current is not None and current.busy
    typing = io.focus == "talk.prompt"
    size, line = round(14 * s, 1), 19 * s
    room = w - 96 * s
    text = io.text if typing else context.window_manager.aratasi_prompt
    lines = paint.wrap(text, size, room) if text else ("",)
    visible = min(max(len(lines), 1), 6)
    problem = assistant.problem_before_sending()
    foot = 0
    if problem or _problem["text"]:
        words = problem or _problem["text"]
        high = p.paragraph_height(words, w - 116 * s, 12.5)
        foot = max(high + 14 * s, 40 * s)
        p.rect(x, y, w, foot, "well", 12 * s)
        p.paragraph(x + 12 * s, y + foot / 2 + high / 2, words.replace(" below", ""), w - 116 * s, 12.5, "ink")
        drawn.button("talk.fix", x + w - 90 * s, y + foot / 2 - 14 * s, 82 * s, 28 * s, "Set up", lambda c: io.toggle("talk"), kind='MAIN',
                     size=12.5)
        foot += 8 * s
    h = visible * line + 24 * s
    y += foot

    def commit(context, words):
        if words.strip() and not problem:
            ask(context, words)
        else:
            context.window_manager.aratasi_prompt = words

    def keep():
        context.window_manager.aratasi_prompt = ""
    hover = drawn.zone("talk.prompt", x, y, w, h, click=lambda c: ui.begin_typing("talk.prompt", c.window_manager.aratasi_prompt))
    drawn.fields["talk.prompt"] = ui.Field("talk.prompt", commit, keep, lambda t: setattr(context.window_manager, "aratasi_prompt", t),
                                           aside=lambda t: setattr(bpy.context.window_manager, "aratasi_prompt", t), pick=_pick_first,
                                           list=lambda id: id.startswith("talk.name"))
    p.rect(x, y, w, h, "paper" if typing else ("hover" if hover else "well"), 16 * s, edge="accent" if typing else "line",
           edge_width=(2 if typing else 1) * s)
    base = y + h - 12 * s - size
    left = x + 38 * s
    if not text:
        p.text(left, base + 2 * s, "What would you like?", 14, "quiet", width=room)
    first = max(len(lines) - visible, 0)
    if typing:
        # Which line the caret is on.
        count, row, before = 0, 0, ""
        for row, words in enumerate(lines):
            if io.caret <= count + len(words) or row == len(lines) - 1:
                before = words[:max(io.caret - count, 0)]
                break
            count += len(words)
            while count < len(io.text) and io.text[count] in " \n":
                count += 1
                break
        first = min(max(row - visible + 1, 0), first)
        if io.selected_all and text:
            for index, words in enumerate(lines[first:first + visible]):
                p.rect(left - 2 * s, base - index * line - 4 * s, paint.text_width(words, size) + 4 * s, line, "tint", 3 * s)
        p.rect(left + paint.text_width(before, size), base - (row - first) * line - 3 * s, max(1.6 * s, 1), size + 3 * s, "accent")
    for index, words in enumerate(lines[first:first + visible]):
        p.text(left, base - index * line + 2 * s, words, 14, "ink")
    drawn.sign("talk.picture", x + 5 * s, y + h - 36 * s, 28 * s, "file", _picture,
               tip="Attach files to work from: pictures, notes, models. Several at once if you like")
    ready = bool(text.strip()) and not problem and not busy
    drawn.sign("talk.point", x + w - 68 * s, y + 6 * s, 29 * s, "pin", _point, on=bool(spot.pending),
               tip="Point at it: circle the place you mean on the model, then say what to change there")

    def send(context):
        words = io.text if io.focus == "talk.prompt" else context.window_manager.aratasi_prompt
        ui.stop_typing()
        commit(context, words)
    if ready:
        p.rect(x + w - 35 * s, y + 6 * s, 29 * s, 29 * s, "accent", 15 * s)
    drawn.sign("talk.send", x + w - 35 * s, y + 6 * s, 29 * s, "up", send, style='PAPER' if ready else 'QUIET', enabled=ready, on=ready,
               tip="Send (Enter)")
    return y + h


def _picture(_context):
    shell.later(lambda: bpy.ops.aratasi.assistant_reference('INVOKE_DEFAULT'), 0.02)


def _point(_context):
    shell.later(lambda: bpy.ops.aratasi.point_at('INVOKE_DEFAULT'), 0.02)


def _question(drawn, x, y, w, ceiling, current):
    """What it wants to do that needs a yes. A script can only be allowed once all of it could be read."""
    p, s = drawn.p, drawn.s
    call = current.pending[0]
    sentence, code = current.question_text
    size = round(11.5 * s, 1)
    words = p.paragraph_height(sentence, w - 32 * s, 13.5)
    lines = _code_lines(code, size, w - 48 * s) if code else []
    step = 15 * s
    content = len(lines) * step + 12 * s if lines else 0
    offer = 34 * s if assistant.asking() != 'AUTO' else 0  # Not where auto mode itself has stopped.
    room = max(ceiling - y - words - offer - 132 * s, 60 * s)
    box = min(content, room)
    h = words + offer + 104 * s + (box + (38 * s if code else 0))
    p.rect(x, y, w, h, "paper", 16 * s, edge="accent", edge_width=2 * s)
    drawn.block("question", x, y, w, h)
    top = y + h - 28 * s
    p.text(x + 16 * s, top, "May it do this?", 15, "ink", bold=True)
    p.paragraph(x + 16 * s, top - 10 * s, sentence, w - 32 * s, 13.5, "ink")
    top -= 18 * s + words
    readable = True
    if code:
        bottom = top - box
        p.rect(x + 10 * s, bottom, w - 20 * s, box, "well", 10 * s)
        at = drawn.scrolled("question.code", x + 10 * s, bottom, w - 20 * s, box, content) - 6 * s
        for index, line in enumerate(lines):
            base = at - (index + 1) * step + 4 * s
            if bottom - step < base < top + step:
                p.text(x + 18 * s, base, line, 11.5, "ink")
        drawn.scrolled_end()
        if content <= box + 1 or io.scrolls.get("question.code", 0.0) >= content - box - 1:
            _read["call"] = call.id
        readable = _read["call"] == call.id or current.script_opened == call.id
        drawn.button("question.open", x + 8 * s, bottom - 34 * s, 170 * s, 28 * s, "Read in a window",
                     lambda c: bpy.ops.aratasi.assistant_show_code(), icon="script", size=12.5, align='LEFT')
        if not readable:
            p.text(x + w - 16 * s, bottom - 24 * s, "Scroll to the end", 12, "warn", bold=True, align='RIGHT')

    def answer(allow):
        def click(_context):
            io.scrolls.pop("question.code", None)
            bpy.ops.aratasi.assistant_answer(allow=allow, call_id=call.id)
        return click
    half = (w - 40 * s) / 2
    if offer:
        drawn.button("question.auto", x + 14 * s, y + 10 * s, w - 28 * s, 28 * s, "Do not ask again (auto mode)",
                     lambda c: assistant.set_asking('AUTO'), size=12.5, tip="Goes ahead with this and what comes after it. " + _STILL)
    drawn.button("question.yes", x + 14 * s, y + offer + 13 * s, half, 38 * s, "Allow", answer(True), kind='MAIN', enabled=readable)
    drawn.button("question.no", x + 26 * s + half, y + offer + 13 * s, half, 38 * s, "No", answer(False), kind='SOFT')
    return y + h


# Who can do the work, in the order shown: (heading, ((key, name, what to know), ...)).
_WHO = (
    ("With a plan you already have", (
        ('claude_code', "Claude", "Your Claude plan, through Claude Code"),
        ('codex', "ChatGPT", "Your ChatGPT plan, through Codex"),
        ('antigravity', "Google Gemini", "Your Google account, through Antigravity"))),
    ("With a key, paid as you use it", (
        ('anthropic', "Claude API key", "Best results"),
        ('openrouter', "OpenRouter", "Many models, some of them free"),
        ('kilo', "Kilo", "Many models, some of them free"))),
    ("Free and private", (
        ('ollama', "On this computer", "Much less capable. Needs Ollama"),)))
_KEYS_AT = {'anthropic': "https://platform.claude.com/settings/keys", 'openrouter': "https://openrouter.ai/keys", 'kilo': "https://app.kilo.ai/profile"}
_more = {"open": False}


def _ready(key):
    """How far a way of working is set up: ``(words, whether it is ready)``."""
    if key in assistant.PROGRAMS:
        # Programs are asked only where the person uses aratasi, never where it is being tested.
        known = assistant.programs.known.get(key) if bpy.app.factory_startup else assistant.program_status(key)
        if known is None:
            return "", False
        if not known["installed"]:
            return "Not installed", False
        return ("Ready", True) if known["signed_in"] else ("Sign in", False)
    if key == 'ollama':
        found = assistant.local_models_known()
        return ("", False) if found is None else ("Ready", True) if found else ("Not running", False)
    return ("Ready", True) if keystore.api_key(key) else ("Needs a key", False)


def _who(drawn, x, y, w, h, key, name, words, on):
    """One way of working: its name, what to know, and whether it is ready."""
    p, s = drawn.p, drawn.s
    hover = drawn.zone("talk.where." + key, x, y, w, h, click=lambda c, key=key: _provider(key))
    if on:
        p.rect(x, y, w, h, "well", 12 * s, edge="accent", edge_width=1.5 * s)
    elif hover:
        p.rect(x, y, w, h, "hover", 12 * s)
    dot = 14 * s
    p.rect(x + 11 * s, y + (h - dot) / 2, dot, dot, "paper", dot / 2, edge="accent" if on else "quiet", edge_width=(4.5 if on else 1.5) * s)
    status, ready = _ready(key)
    used = p.text(x + w - 11 * s, y + h / 2 - 4 * s, status, 11.5, "accent" if ready else "quiet", bold=ready, align='RIGHT') if status else 0
    p.text(x + 36 * s, y + h - 19 * s, name, 13.5, "ink", bold=on, width=w - 60 * s - used)
    p.text(x + 36 * s, y + 8 * s, words, 11.5, "quiet", width=w - 60 * s - used)


def _next_step(choice):
    """
    What is still to do before the chosen way can work, as ``[(kind, ...)]``, drawn under its line: nothing where all is set.
    """
    steps = []
    program = assistant.PROGRAMS.get(choice)
    if program is not None and program.warning and not state.data["assistant_accepted_" + choice]:
        steps.append(("words", program.warning))
    if program is not None and program.warning:
        steps.append(("accept",))
    if choice != 'ollama' and not bpy.app.online_access:
        steps.append(("online",))
    if program is not None:
        words, todo = assistant.program_summary(choice)
        if todo:
            steps.append(("words", words))
            steps.append((todo,))
        elif words.startswith("Looking"):
            steps.append(("words", words))
    elif choice != 'ollama':
        steps.append(("key", bool(keystore.api_key(choice))))
    return steps


def _step_height(p, s, step, w):
    if step[0] == "words":
        return p.paragraph_height(step[1], w - 20 * s, 12.5) + 12 * s
    return {"accept": 36, "online": 38, "install": 40, "sign_in": 40, "key": 40}[step[0]] * s


def _draw_step(drawn, choice, step, x, top, w):
    p, s = drawn.p, drawn.s
    high = _step_height(p, s, step, w)
    y, kind = top - high, step[0]
    program = assistant.PROGRAMS.get(choice)
    half = (w - 8 * s) / 2
    if kind == "words":
        p.paragraph(x + 8 * s, top - 6 * s, step[1], w - 20 * s, 12.5, "ink")
    elif kind == "accept":
        key = "assistant_accepted_" + choice
        drawn.switch("talk.accept", x + 8 * s, y, w - 16 * s, high, "I accept this risk", state.data[key], lambda c: state.put(key, not state.data[key]))
    elif kind == "online":
        drawn.switch("talk.online", x + 8 * s, y, w - 16 * s, high, "Allow aratasi to go online", False,
                     lambda c: setattr(c.preferences.system, "use_online_access", True))
    elif kind in {"install", "sign_in"}:
        if kind == "install":
            drawn.button("talk.install", x, y + 3 * s, half, 34 * s, "Get " + program.title, lambda c: bpy.ops.wm.url_open(url=program.install_url),
                         kind='MAIN', size=13)
        else:
            drawn.button("talk.signin", x, y + 3 * s, half, 34 * s, "Sign in", _sign_in, kind='MAIN', size=13,
                         tip="{:s}'s own page opens in your browser. aratasi never sees your password".format(program.title))
        drawn.button("talk.recheck", x + half + 8 * s, y + 3 * s, half, 34 * s, "Check again",
                     lambda c: bpy.ops.aratasi.assistant_check_sign_in(), kind='SOFT', size=13)
    else:
        have = step[1]
        drawn.button("talk.key", x, y + 3 * s, half, 34 * s, "Change key" if have else "Add your key", _key,
                     kind='SOFT' if have else 'MAIN', size=13, tip="It is kept encrypted on this computer")
        drawn.button("talk.get_key", x + half + 8 * s, y + 3 * s, half, 34 * s, "Where to get one",
                     lambda c: bpy.ops.wm.url_open(url=_KEYS_AT[choice]), kind='QUIET', size=13)
    return y


def setup_sheet(drawn):
    """Who does the work, with which model; and, under More settings, how."""
    if io.open != "talk":
        return
    p, s = drawn.p, drawn.s
    choice = assistant.chosen()
    service = choice in providers.SERVICES
    models = assistant.model_choices()[:6]
    note = assistant.privacy_note()
    w = 380 * s
    row, heading, line, setting = 44 * s, 24 * s, 32 * s, 36 * s
    steps = _next_step(choice)
    inner_width = w - 36 * s
    switches = (
        ("talk.check", "Check its own work", "assistant_check",
         "Tests what it made and lets it put right what is wrong. Uses a few more requests"),
        ("talk.look", "Show it pictures of its work", "assistant_look",
         "After every turn that changes something, for models that can see. Uses a little more of your allowance"),
        ("talk.experts", "Look again as specialists", "assistant_experts",
         "Detailed work is looked at once more as an anatomist, a skin artist and so on would. Uses more requests"),
        ("talk.library", "Fetch from free libraries", "assistant_library", library.ABOUT),
        ("talk.start", "Open when aratasi starts", "assistant_at_start", ""))
    asks, looks = 62 * s, 62 * s
    words = p.paragraph_height(note, inner_width, 12)
    more = asks + looks + len(switches) * setting if _more["open"] else 0
    h = (66 * s + sum(heading + len(group) * (row + 2 * s) for _title, group in _WHO) + sum(_step_height(p, s, step, inner_width) for step in steps) +
         heading + max(len(models), 1) * line + (line if service else 0) + words + 16 * s + 40 * s + more)
    right = p.width - (parts.assistant_width() + parts.MARGIN + 4) * s
    shown = min(h, p.height - 16 * s)
    x, top, inner = parts._sheet(drawn, right - w, max(p.height - shown - 40 * s, 8 * s), w, shown, title="Assistant")
    longer = h > shown + 1
    if longer:  # On a small screen the rest comes up with the wheel.
        room = shown - 56 * s
        top = drawn.scrolled("talk.setup", x, top - room, inner + 10 * s, room, h - 56 * s)

    for title, group in _WHO:
        top -= heading
        p.text(x + 4 * s, top + 7 * s, title, 12, "quiet", bold=True)
        for key, name, words_ in group:
            top -= row + 2 * s
            _who(drawn, x, top + 2 * s, inner, row, key, name, words_, key == choice)
            if key == choice:
                for step in steps:
                    top = _draw_step(drawn, choice, step, x, top, inner)

    top -= heading
    p.text(x + 4 * s, top + 7 * s, "Which model", 12, "quiet", bold=True)
    current = assistant.chosen_model()
    for index, (key, label, text) in enumerate(models):
        top -= line
        _option(drawn, "talk.model{:d}".format(index), x, top, inner, line - 2 * s, label, key == current,
                lambda c, key=key: bpy.ops.aratasi.assistant_model(model=key), note=text)
    if not models:
        top -= line
        p.text(x + 10 * s, top + 11 * s, "Ollama is not running here, or has no models yet.", 12.5, "quiet", width=inner - 20 * s)
    if service:
        top -= line
        drawn.row("talk.models", x + 8 * s, top, inner - 16 * s, line - 2 * s, "All models", "Search", _models,
                  arrow=True, tip="Every model there that can use aratasi's tools, with its price")
    top -= 8 * s
    p.paragraph(x + 4 * s, top, note, inner_width, 12, "quiet")
    top -= words + 8 * s

    top -= 40 * s
    drawn.button("talk.more", x, top + 4 * s, inner, 32 * s, "Fewer settings" if _more["open"] else "More settings",
                 lambda c: _more.update(open=not _more["open"]), kind='SOFT', size=13, icon="up" if _more["open"] else "down")
    if _more["open"]:
        top -= asks
        p.text(x + 8 * s, top + 42 * s, "When should it ask you first?", 14, "quiet")
        drawn.choice("talk.asks", x + 8 * s, top + 4 * s, inner - 16 * s, 28 * s, (
            ('EVERY', "Every change", "Nothing in your scene changes without your yes"),
            ('MATTERS', "Files, scripts", "Before scripts, and before anything beyond the scene, such as files and settings"),
            ('AUTO', "Never (auto)", "Goes ahead by itself. " + _STILL)), assistant.asking(), assistant.set_asking, size=12.5)
        top -= looks
        p.text(x + 8 * s, top + 42 * s, "How should things look?", 14, "quiet")
        drawn.choice("talk.style", x + 8 * s, top + 4 * s, inner - 16 * s, 28 * s, style.CHOICES, style.chosen(), style.choose, size=12.5)
        for id, label, key, tip in switches:
            top -= setting
            drawn.switch(id, x + 8 * s, top, inner - 16 * s, setting, label, state.data[key],
                         lambda c, key=key: state.put(key, not state.data[key]), tip=tip)
    if longer:
        drawn.scrolled_end()


def _option(drawn, id, x, y, w, h, label, on, click, *, note="", tip=""):
    """One of several, with a dot that shows which."""
    p, s = drawn.p, drawn.s
    if drawn.zone(id, x, y, w, h, click=click, tip=tip):
        p.rect(x, y, w, h, "hover", 10 * s)
    dot = 14 * s
    p.rect(x + 10 * s, y + (h - dot) / 2, dot, dot, "paper", dot / 2, edge="accent" if on else "quiet",
           edge_width=(4.5 if on else 1.5) * s)
    baseline = y + h / 2 - 5 * s
    used = p.text(x + 36 * s, baseline, label, 13.5, "ink", bold=on, width=w - 46 * s)
    room = w - used - 56 * s
    if note and room > 40 * s:
        p.text(x + w - 8 * s, baseline, note, 11.5, "quiet", align='RIGHT', width=room)


def _key(_context):
    service = assistant.chosen()
    shell.later(lambda: bpy.ops.aratasi.assistant_key('INVOKE_DEFAULT', service=service), 0.02)


def _models(_context):
    shell.later(lambda: bpy.ops.aratasi.assistant_find_model('INVOKE_DEFAULT'), 0.02)


def _sign_in(_context):
    shell.later(lambda: bpy.ops.aratasi.assistant_sign_in(), 0.02)


def _provider(key):
    _problem["text"] = ""
    bpy.ops.aratasi.assistant_provider(provider=key)
