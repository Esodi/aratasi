# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Copies of the open file, saved before the assistant changes it, and the way back.

A copy is never opened where it is kept: restoring puts a new file beside the
person's own, so that saving afterwards cannot write into this folder.
"""

import json
import os
import re
import shutil
import time

import bpy

_KEEP = 10
_KEEP_PROGRESS = 3
_INDEX = "index.json"  # Which file each copy was taken from.
_MARK = " (before assistant)"


def folder():
    return os.path.join(bpy.utils.user_resource('CONFIG'), "checkpoints")


def _read_index():
    try:
        with open(os.path.join(folder(), _INDEX), encoding="utf-8") as handle:
            index = json.load(handle)
    except (OSError, ValueError):
        return {}
    return index if isinstance(index, dict) else {}


def _write_index(index):
    with open(os.path.join(folder(), _INDEX), "w", encoding="utf-8") as handle:
        json.dump(index, handle, indent=1)


def _copies():
    """Paths of the saved copies, newest first."""
    try:
        names = os.listdir(folder())
        paths = [os.path.join(folder(), n) for n in names if n.startswith("before-") and n.endswith(".blend")]
        return sorted(paths, key=os.path.getmtime, reverse=True)
    except OSError:
        return []


def _same_file(a, b):
    return bool(a) and bool(b) and os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def _prune(keep):
    """Remove the oldest copies, never one that is open or about to be."""
    for path in _copies()[_KEEP:]:
        if any(_same_file(path, other) for other in (bpy.data.filepath, *keep)):
            continue
        try:
            os.remove(path)
        except OSError as ex:  # Held by a virus scanner or a sync tool: try again next time.
            print("aratasi: could not remove an old copy:", ex)


def save(keep=()):
    """Save a copy of the file as it is now. Returns its path, or an empty string."""
    stem = time.strftime("before-%Y%m%d-%H%M%S")
    try:
        os.makedirs(folder(), exist_ok=True)
        path = os.path.join(folder(), stem + ".blend")
        number = 1
        while os.path.exists(path):
            path = os.path.join(folder(), "{:s}-{:d}.blend".format(stem, number))
            number += 1
        # Paths to pictures stay as they are, as the copy is reopened from the original's folder.
        bpy.ops.wm.save_as_mainfile(
            filepath=path, copy=True, compress=True, relative_remap=False, check_existing=False)
    except (OSError, RuntimeError) as ex:
        print("aratasi: could not save a copy:", ex)
        return ""
    # The copy exists from here on: trouble with the list or old copies does not undo that.
    try:
        _prune((path, *keep))
        index = _read_index()
        index[os.path.basename(path)] = bpy.data.filepath
        present = {os.path.basename(p) for p in _copies() + _progress()}
        _write_index({name: origin for name, origin in index.items() if name in present})
    except OSError as ex:
        print("aratasi: could not update the list of copies:", ex)
    return path


def save_progress(key):
    """The work as it is during a request, one for each conversation. Returns its path, or an empty string."""
    try:
        os.makedirs(folder(), exist_ok=True)
        path = os.path.join(folder(), "progress-{:s}.blend".format(key))
        bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, compress=True, relative_remap=False, check_existing=False)
    except (OSError, RuntimeError) as ex:
        print("aratasi: could not save a copy:", ex)
        return ""
    try:
        for old in sorted(_progress(), key=os.path.getmtime, reverse=True)[_KEEP_PROGRESS:]:
            if not _same_file(old, bpy.data.filepath):
                os.remove(old)
        index = _read_index()
        index[os.path.basename(path)] = bpy.data.filepath
        present = {os.path.basename(p) for p in _copies() + _progress()}
        _write_index({name: origin for name, origin in index.items() if name in present})
    except OSError as ex:
        print("aratasi: could not update the list of copies:", ex)
    return path


def _progress():
    try:
        return [os.path.join(folder(), n) for n in os.listdir(folder()) if n.startswith("progress-") and n.endswith(".blend")]
    except OSError:
        return []


def recent():
    """``(path, label)`` of the saved copies, newest first."""
    index = _read_index()
    result = []
    for path in _copies()[:_KEEP]:
        origin = index.get(os.path.basename(path), "")
        when = time.strftime("%d %b %H:%M:%S", time.localtime(os.path.getmtime(path)))
        result.append((path, "{:s}, {:s}".format(when, os.path.basename(origin) if origin else "unsaved file")))
    return result


def _free_name(directory, stem):
    path = os.path.join(directory, stem + _MARK + ".blend")
    number = 2
    while os.path.exists(path):
        path = os.path.join(directory, "{:s}{:s} {:d}.blend".format(stem, _MARK, number))
        number += 1
    return path


def _documents():
    home = os.path.expanduser("~")
    documents = os.path.join(home, "Documents")
    return documents if os.path.isdir(documents) else home


def restore(path):
    """
    Open a saved copy as a new file, leaving both the original and the copy as they are.
    Returns where the new file is.
    """
    origin = _read_index().get(os.path.basename(path), "")
    stem = "Recovered work"
    places = [_documents()]
    if origin:
        stem = re.sub(re.escape(_MARK) + r"( \d+)?$", "", os.path.splitext(os.path.basename(origin))[0])
        if os.path.isdir(os.path.dirname(origin)):
            places.insert(0, os.path.dirname(origin))
    for number, directory in enumerate(places):
        target = _free_name(directory, stem)
        try:
            shutil.copyfile(path, target)
            break
        except OSError:
            if number == len(places) - 1:
                raise
    bpy.ops.wm.open_mainfile(filepath=target, load_ui=False)
    return target
