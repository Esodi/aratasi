# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""What the assistant is doing, in a word or two, taken from the tools it really used."""

import time

_TOOLS = {
    "Modeling": ("add_object", "create_mesh", "create_surface", "update_object", "add_modifier", "select_mesh",
                 "move_vertices", "place", "name_part"),
    "Sculpting": ("sculpt",), "Animating": ("animate",), "Choosing materials": ("set_material", "edit_nodes"),
    "Lighting": ("set_lighting", "add_light"), "Placing the camera": ("set_camera",),
    "Preparing the picture": ("set_render",), "Looking at it": ("look", "get_scene"), "Checking": ("check_scene",),
    "Measuring": ("measure", "compare", "calculate", "read_mesh"), "Looking things up": ("find_commands", "command_help", "get_settings",
                                                                                             "list_files", "read_skill"),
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
_LOOKING = {"Looking at it", "Checking", "Measuring", "Looking things up"}
_SHOWN = 6.0  # Seconds a finished step keeps its word, before it is thinking again.

_now = {"request": None, "began": 0.0, "ended": 0.0, "step": 0, "since": 0.0, "words": "Thinking", "results": None,
        "moved": False, "shown": False}


def words_for(name, arguments):
    if name == "run_command":
        command = str((arguments or {}).get("command", "")) if isinstance(arguments, dict) else ""
        return _COMMANDS.get(command.removeprefix("bpy.ops.").split(".")[0], "Working")
    return _WORDS.get(name, "Working")


def follow(session):
    """Keep up with ``session``. Returns ``(state, words, seconds, steps)``, or None before its first request."""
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
                word == "Animating" and not r.is_error for word, r in zip(did, results))
            _now.update(words=next((w for w in reversed(did) if w not in _LOOKING), did[-1]), since=now)
        _now["results"] = results
    if session.status == "approval":
        words = "Waiting for your yes or no"
    elif session.held:
        words = "Waiting until you are done"
    elif session.status == "ready" and session.pending:
        words = words_for(session.pending[0].name, session.pending[0].input)
    else:
        words = _now["words"] if _now["since"] and now - _now["since"] < _SHOWN else "Thinking"
    return "busy", words, now - _now["began"], steps


def moved():
    """Whether the request that was followed last made something move."""
    return _now["moved"]


def first_look():
    """True once, when a request that made something move has ended."""
    if not _now["moved"] or not _now["ended"] or _now["shown"]:
        return False
    _now["shown"] = True
    return True


def duration(seconds):
    seconds = int(seconds)
    return "{:d} s".format(seconds) if seconds < 60 else "{:d} min {:d} s".format(*divmod(seconds, 60))
