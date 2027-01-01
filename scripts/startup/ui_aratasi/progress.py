# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""What the assistant is doing, in a word or two, taken from the tools it really used."""

import time
import weakref

_TOOLS = {
    "Modeling": ("add_object", "create_mesh", "create_surface", "update_object", "add_modifier", "select_mesh",
                 "move_vertices", "edit_part", "place", "name_part", "combine", "repeat"),
    "Marking the place": ("mark",),
    "Making a figure": ("add_person",), "Changing the age": ("set_age",), "Dressing the figure": ("dress",), "Forming a body": ("form_body",), "Growing hair": ("add_hair",), "Working on the skin": ("add_skin",),
    "Painting": ("paint",), "Drawing": ("draw",), "Reading": ("read_reference",),
    "Sculpting": ("sculpt", "follow_model"), "Animating": ("animate",), "Directing": ("act",), "Bringing to life": ("small_motion",), "Letting it drive": ("travel",),
    "Working out the physics": ("simulate",), "Shaping the land": ("landscape",), "Growing plants": ("grow",), "Shaping the face": ("shape_face",), "Furnishing": ("furnish",), "Choosing materials": ("set_material", "edit_nodes"),
    "Laying on textures": ("use_textures",), "Looking through the library": ("find_in_library", "use_from_library"), "Letting time pass on it": ("weather",), "Putting on a label": ("add_label",), "Finishing the textures": ("bake_textures",),
    "Lighting": ("set_lighting", "add_light", "move_light"), "Speaking": ("speak",), "Adding sounds": ("add_sound",), "Composing": ("add_music",), "Making effects": ("effect",), "Finishing the picture": ("picture_effect",), "Matching the film": ("real_film",), "Placing the camera": ("set_camera",), "Filming": ("film",),
    "Preparing the picture": ("set_render",), "Looking at it": ("look", "get_scene", "timeline"), "Checking": ("check_scene",),
    "Planning": ("plan",), "Measuring": ("compare_picture", "compare_model", "measure", "compare", "calculate", "read_mesh"),
    "Looking things up": ("find_commands", "command_help", "get_settings", "list_files", "read_skill", "history"),
    "Making a note": ("remember",),
    "Bringing in a file": ("bring_file",),
    "Adjusting": ("set_settings",), "Tidying up": ("delete_objects",), "Taking a step back": ("undo",),
    "Running a script": ("run_python",),
}
_WORDS = {tool: words for words, names in _TOOLS.items() for tool in names}
_COMMANDS = {
    "mesh": "Modeling", "object": "Modeling", "curve": "Modeling", "surface": "Modeling", "transform": "Modeling",
    "sculpt": "Sculpting", "paint": "Painting", "uv": "Unwrapping", "material": "Choosing materials",
    "node": "Choosing materials", "anim": "Animating", "action": "Animating", "graph": "Animating", "nla": "Animating",
    "pose": "Animating", "armature": "Rigging", "render": "Making the picture",
}
_MOVING = {"Animating", "Directing", "Bringing to life", "Letting it drive", "Working out the physics", "Making effects", "Filming"}
_LOOKING = {"Planning", "Marking the place", "Looking at it", "Checking", "Measuring", "Looking things up", "Making a note"}
_SHOWN = 6.0  # Seconds a finished step keeps its word, before it is thinking again.

_FRESH = {"request": None, "began": 0.0, "ended": 0.0, "step": 0, "since": 0.0, "words": "Thinking", "results": None,
          "moved": False, "shown": False}
_each = weakref.WeakKeyDictionary()  # What is remembered of each conversation.
_now = dict(_FRESH)  # Of the one that was followed last.


def words_for(name, arguments):
    if name == "run_command":
        command = str((arguments or {}).get("command", "")) if isinstance(arguments, dict) else ""
        return _COMMANDS.get(command.removeprefix("bpy.ops.").split(".")[0], "Working")
    return _WORDS.get(name, "Working")


def follow(session):
    """Keep up with ``session``. Returns ``(state, words, seconds, steps)``, or None before its first request."""
    global _now
    _now = _each.setdefault(session, dict(_FRESH))
    now = time.monotonic()
    log = getattr(session, "log", ())
    request = id(session), sum(kind == "you" for kind, _text in log)
    results = getattr(session, "results", None)
    steps = max(getattr(session, "steps", 0), 1)
    if request != _now["request"]:
        if not session.busy:
            return None
        _now.update(request=request, began=now, ended=0.0, step=steps, since=0.0, words="Thinking", results=results,
                    moved=False, shown=False)
    if not session.busy:
        _now["ended"] = _now["ended"] or now
        failed = bool(log) and log[-1][0] == "error"
        asks = bool(log) and log[-1][0] == "assistant" and log[-1][1].rstrip().endswith("?")
        words = "Stopped" if failed else "Your turn to answer" if asks else "Finished"
        return ("stopped" if failed else "done"), words, _now["ended"] - _now["began"], steps
    _now["ended"] = 0.0
    if steps != _now["step"]:
        _now["step"] = steps
        if results and results is not _now["results"]:
            did = [words_for(r.call.name, r.call.input) for r in results]
            _now["moved"] = _now["moved"] or any(
                word in _MOVING and not r.is_error for word, r in zip(did, results))
            _now.update(words=next((w for w in reversed(did) if w not in _LOOKING), did[-1]), since=now)
        _now["results"] = results
    if session.status == "approval":
        words = "Waiting for your yes or no"
    elif session.held:
        words = "Waiting until you are done"
    elif getattr(getattr(session, "provider", None), "waiting", False) is True:
        words = "The service is busy, waiting to try again"
    elif session.status == "ready" and session.pending:
        words = words_for(session.pending[0].name, session.pending[0].input)
    else:
        words = _now["words"] if _now["since"] and now - _now["since"] < _SHOWN else "Thinking"
    return "busy", words, now - _now["began"], steps


def request():
    """Which request was followed last: something that differs from one to the next."""
    return _now["request"]


def moved():
    """Whether the request that was followed last made something move."""
    return _now["moved"]


def first_look():
    """True once, when a request that made something move has ended."""
    if not _now["moved"] or not _now["ended"] or _now["shown"]:
        return False
    _now["shown"] = True
    return True


_AT_WORK = 3  # Lines of what it did last that stay in view while it works.


def told(log, busy, opened=()):
    """
    A conversation as it is shown, without what repeats itself: ``(kind, text, index in the log)``.

    The same line several times in a row is one line that says how often. What was done on the way to an answer is
    one line, of the kind ``fold``, and follows in full if its index is in ``opened``. The last steps stay in view
    during the work, and so does how it ended. ``earlier`` is an answer that a later one to the same request replaced.
    """
    rows, index = [], 0
    while index < len(log):
        kind, text = log[index][:2]
        if kind not in {"action", "error"}:
            later = kind == "assistant" and next((k for k, _t in log[index + 1:] if k in {"you", "assistant"}), "") == "assistant"
            rows.append(("earlier" if later else kind, text, index))
            index += 1
            continue
        first, lines = index, []
        while index < len(log) and log[index][0] in {"action", "error"}:
            if lines and lines[-1][:2] == list(log[index][:2]):
                lines[-1][3] += 1
            else:
                lines.append([*log[index][:2], index, 1])
            index += 1
        if index == len(log) and busy:
            keep = _AT_WORK
        else:
            ends = index == len(log) or log[index][0] == "you"
            keep = int(ends and (lines[-1][0] == "error" or lines[-1][1].startswith("Checked")))
        lines = [(kind, text if times == 1 else "{:s}, {:d} times".format(text, times), at) for kind, text, at, times in lines]
        split = max(len(lines) - keep, 0)
        if split > 2:
            inside = log[first:lines[split][2] if split < len(lines) else index]
            done = sum(kind == "action" and not text.startswith("Not as expected") for kind, text in inside)
            failed = sum(kind == "error" for kind, _text in inside)
            rows.append(("fold", "What it did: {:d} thing{:s}{:s}".format(
                done, "" if done == 1 else "s", ", {:d} did not work".format(failed) if failed else ""), first))
            if first in opened:
                rows += lines[:split]
        else:
            rows += lines[:split]
        rows += lines[split:]
    return rows


def duration(seconds):
    seconds = int(seconds)
    return "{:d} s".format(seconds) if seconds < 60 else "{:d} min {:d} s".format(*divmod(seconds, 60))
