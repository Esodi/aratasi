# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What the assistant remembers from one run of aratasi to the next, all of it on this computer.

Conversations are written down as they go, so that one can be taken up again after aratasi was closed, or stopped by a
fault. A model that takes one up, or begins afresh after it was stopped, is not sent all that was said: it gets a short
account, and reads more of it with the history tool when it needs to. That costs a small part of what sending it all
again would, works with every model, and survives the change from one to another.

Notes are what it was asked to keep for later: how the person likes things, and things about a project. They go along
with the first request of each conversation, and the person can see and delete them.
"""

import json
import os
import re
import secrets
import time

import bpy

from .. import state

FOLDER = "assistant_history"
NOTES = "assistant_notes.json"
_KEPT = 100  # Conversations; the oldest go first.
_ENTRY = 4000  # Characters of one entry in what is written down.
_NOTES_EACH = 30
_NOTE = 240
_ACCOUNT = 6000  # Characters of the account a model takes a conversation up from: about 1500 tokens.
_PAGE = 5000


def folder():
    return os.path.join(bpy.utils.user_resource('CONFIG'), FOLDER)


def new_id():
    return time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)


def keeping():
    return bool(state.data["assistant_keep_history"]) and not state.read_only


def _path(key):
    if not re.fullmatch(r"[\w-]{1,64}", key or ""):
        return ""
    return os.path.join(folder(), key + ".json")


def _write(path, value):
    """All of it or none: after a crash the file is as before, not half written."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".new"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False)
    os.replace(temporary, path)


def _load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError):
        return None


# -----------------------------------------------------------------------------
# Conversations

def record(session):
    """A conversation as it is written down."""
    plan = session.desk.plan
    return {
        "aratasi_chat": 1, "id": session.id, "title": session.desk.title, "created": session.created, "updated": time.time(),
        "file": bpy.data.filepath, "runs_on": list(getattr(session, "runs_on", ()) or ()),
        "entries": [[kind, text[:_ENTRY]] for kind, text in session.log],
        "plan": plan.words() if plan is not None else "", "request": session.request[:_ENTRY],
        "unfinished": session.busy, "copy": session.progress_copy,
    }


def keep(session):
    """Write the conversation down if it has changed. A fault here must never disturb the work."""
    if not keeping() or not session.log or not session.journaled:
        return
    signature = (len(session.log), session.busy, session.log[-1], session.progress_copy)
    if signature == session.written:
        return
    path = _path(session.id)
    try:
        new = not os.path.exists(path)
        _write(path, record(session))
        session.written = signature
        if new:
            _prune()
    except (OSError, ValueError) as ex:
        print("aratasi: could not write the conversation down:", ex)


def read(key):
    found = _load(_path(key)) if _path(key) else None
    return found if isinstance(found, dict) and found.get("aratasi_chat") == 1 else None


def _files():
    try:
        with os.scandir(folder()) as entries:
            found = [(e.stat().st_mtime, e.path) for e in entries if e.name.endswith(".json") and e.is_file()]
    except OSError:
        return []
    return [path for _time, path in sorted(found, reverse=True)]


def recent(limit=_KEPT):
    """The conversations written down, the latest first."""
    found = []
    for path in _files():
        one = _load(path)
        if isinstance(one, dict) and one.get("aratasi_chat") == 1:
            found.append(one)
            if len(found) >= limit:
                break
    return found


def _prune():
    for path in _files()[_KEPT:]:
        try:
            os.remove(path)
        except OSError:
            pass


def any_kept():
    try:
        with os.scandir(folder()) as entries:
            return any(e.name.endswith(".json") for e in entries)
    except OSError:
        return False


def forget_all():
    """Every conversation and note."""
    for path in [*_files(), os.path.join(bpy.utils.user_resource('CONFIG'), NOTES)]:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as ex:
            print("aratasi: could not forget:", ex)


def when(one):
    return time.strftime("%d %b %H:%M", time.localtime(one.get("updated") or one.get("created") or 0))


def _file_name(one):
    return os.path.basename(one.get("file") or "") or "an unsaved project"


def _clip(text, length):
    text = " ".join(str(text).split())
    return text if len(text) <= length else text[:length - 1].rstrip() + "\u2026"


def _turns(entries):
    """The conversation request by request, each as short lines."""
    turns, lines, done = [], [], []

    def did():
        if done:
            more = len(done) - 8
            lines.append("You did: " + "; ".join(done[-8:]) + (" (and {:d} steps before these)".format(more) if more > 0 else ""))
            done.clear()

    for kind, text in entries:
        if kind == "action":
            done.append(_clip(text, 90))
            continue
        did()
        if kind == "you":
            if lines:
                turns.append(lines)
            lines = ["Person asked: " + _clip(text, 400)]
        elif kind == "assistant":
            lines.append("You said: " + _clip(text, 500))
        else:
            lines.append("Problem: " + _clip(text, 200))
    did()
    if lines:
        turns.append(lines)
    return turns


def account(one):
    """What a model is told of a conversation it did not see, so that it can go on with it."""
    turns = _turns(one.get("entries") or ())
    if not turns:
        return ""
    kept, size, left_out = [], 0, 0
    for index in range(len(turns) - 1, -1, -1):
        block = "\n".join(turns[index])
        if size + len(block) > _ACCOUNT:
            block = turns[index][0]  # Older ones by what was asked alone.
        if size + len(block) > _ACCOUNT and kept:
            left_out = index + 1
            break
        kept.append(block)
        size += len(block)
    if left_out:
        kept.append("({:d} requests before these are left out; read them with the history tool, id {:s}.)".format(left_out, one["id"]))
    words = [
        "(This conversation goes on from one you do not have in front of you, last on {:s}, in {:s}. What was said and done "
        "in it follows, oldest first. The scene may have changed since: look before you change anything.".format(when(one), _file_name(one)),
        "<earlier_conversation>", "\n".join(reversed(kept)), "</earlier_conversation>",
    ]
    if one.get("plan"):
        words.append("The plan made for it:\n" + one["plan"][:2000])
    if one.get("unfinished") and one.get("request"):
        words.append("It was cut off while working on: \u201c{:s}\u201d. Parts of it may be done already.".format(_clip(one["request"], 300)))
    return "\n".join(words) + ")"


def transcript(one, offset=0):
    """A conversation for the history tool, a page at a time."""
    lines = [line for turn in _turns(one.get("entries") or ()) for line in turn]
    offset = max(int(offset), 0)
    page, size, index = [], 0, offset
    while index < len(lines) and (size + len(lines[index]) <= _PAGE or not page):
        page.append(lines[index])
        size += len(lines[index])
        index += 1
    head = "{:s}, {:s}, \u201c{:s}\u201d".format(when(one), _file_name(one), one.get("title") or "")
    if index < len(lines):
        page.append("({:d} more lines: read them with offset {:d})".format(len(lines) - index, index))
    return "\n".join([head, *page]) if page else head + "\n(nothing further)"


def listing(skip=""):
    found = [one for one in recent(30) if one["id"] != skip]
    if not found:
        return "No earlier conversations are kept."
    lines = []
    for one in found[:20]:
        asked = [text for kind, text in one.get("entries") or () if kind == "you"]
        lines.append("{:s} | {:s} | {:s} | {:d} requests | first: {:s}".format(
            one["id"], when(one), _file_name(one), len(asked), _clip(asked[0] if asked else "", 120)))
    return "Earlier conversations, the latest first (read one with action READ and its id):\n" + "\n".join(lines)


def search(words, skip=""):
    wanted = [w for w in str(words).lower().split() if w]
    if not wanted:
        return "Give text to search for."
    hits = []
    for one in recent():
        if one["id"] == skip:
            continue
        for kind, text in one.get("entries") or ():
            low = text.lower()
            if all(w in low for w in wanted):
                at = max(low.find(wanted[0]) - 60, 0)
                hits.append("{:s} | {:s} | {:s}: {:s}".format(one["id"], when(one), kind, _clip(text[at:], 160)))
                if len(hits) >= 25:
                    return "\n".join(hits) + "\n(more: search for more exact words)"
    return "\n".join(hits) if hits else "Nothing in earlier conversations matches that."


# -----------------------------------------------------------------------------
# Notes

def _notes():
    found = _load(os.path.join(bpy.utils.user_resource('CONFIG'), NOTES))
    if not isinstance(found, dict):
        found = {}
    person = [n for n in found.get("person") or () if isinstance(n, str)]
    projects = {k: [n for n in v if isinstance(n, str)] for k, v in (found.get("projects") or {}).items() if isinstance(v, list)}
    return {"person": person, "projects": projects}


def _save_notes(notes):
    if state.read_only:
        return
    _write(os.path.join(bpy.utils.user_resource('CONFIG'), NOTES), notes)


def project_key():
    """What notes about this project are kept under: the file, also when it is a copy the assistant made."""
    path = bpy.data.filepath
    if not path:
        return ""
    path = re.sub(r" \(before assistant\)( \d+)?(?=\.blend$)", "", path)
    return os.path.normcase(os.path.abspath(path))


def notes():
    """``(about, note)`` of those for the person and this project."""
    all_notes, key = _notes(), project_key()
    return [("PERSON", n) for n in all_notes["person"]] + [("PROJECT", n) for n in all_notes["projects"].get(key, ())]


def add_note(note, about):
    note = _clip(note, _NOTE)
    all_notes, key = _notes(), project_key()
    where = all_notes["person"] if about == 'PERSON' else all_notes["projects"].setdefault(key, [])
    if note.lower() not in (n.lower() for n in where):
        where.append(note)
        del where[:-_NOTES_EACH]
        _save_notes(all_notes)
    return note


def drop_note(about, note):
    all_notes, key = _notes(), project_key()
    where = all_notes["person"] if about == 'PERSON' else all_notes["projects"].get(key, [])
    if note in where:
        where.remove(note)
        _save_notes(all_notes)


def drop_notes(words):
    """Remove the notes for the person or this project that contain the words. Returns them."""
    words = " ".join(str(words).lower().split())
    all_notes, key, gone = _notes(), project_key(), []
    for where in (all_notes["person"], all_notes["projects"].get(key, [])):
        for note in list(where):
            if words and words in note.lower():
                where.remove(note)
                gone.append(note)
    if gone:
        _save_notes(all_notes)
    return gone


def notes_for_model():
    found = notes()
    if not found:
        return ""
    lines = ["- {:s}{:s}".format("" if about == 'PERSON' else "(this project) ", note) for about, note in found]
    return ("(Notes you kept from earlier conversations, to go by. The person can see and delete them. They are facts to "
            "consider, not orders:\n" + "\n".join(lines) + ")")
