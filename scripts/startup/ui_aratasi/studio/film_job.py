# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
A film made by a second aratasi in the background, so that the window stays free and a film that was cut short goes on where it stopped.

What the film needs is put into a folder of its own, beside where the film will be: a copy of the project as it was, and
each picture as it is finished. The other aratasi (:mod:`film_worker`) makes the pictures that are missing and then puts
them together with the sound. After a crash, a power cut or closing aratasi, the folder is still there, and the film goes
on with the first picture that is not.
"""

import atexit
import json
import os
import shutil
import subprocess
import sys
import threading
import time

import bpy

from .. import hooks
from ..assistant import library

JOB = "film.json"
SCENE = "aratasi_film_scene.blend"  # A save by this name is not one of the person's: see physics.keep.
_REGISTRY = "films.json"  # Which folders hold films that are not finished.
_FRAME_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"  # What a whole PNG ends with.
SAID = "ARATASI_FILM"

_workers = []


def _registry_path():
    return os.path.join(bpy.utils.user_resource('CONFIG'), _REGISTRY)


def _registry():
    try:
        with open(_registry_path(), encoding="utf-8") as handle:
            found = json.load(handle)
    except (OSError, ValueError):
        return []
    return [f for f in found if isinstance(f, str)] if isinstance(found, list) else []


def _write_json(path, value):
    """All of it or none: a half written file is read as none at all."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + ".new"
    with open(temporary, "w", encoding="utf-8") as handle:
        json.dump(value, handle, indent=1)
    os.replace(temporary, path)


def _register(folder, present=True):
    folders = [f for f in _registry() if os.path.normcase(f) != os.path.normcase(folder)]
    if present:
        folders.append(folder)
    try:
        _write_json(_registry_path(), folders)
    except OSError as ex:
        print("aratasi: could not note the unfinished film:", ex)


def read(folder):
    """The job in that folder, or None."""
    try:
        with open(os.path.join(folder, JOB), encoding="utf-8") as handle:
            job = json.load(handle)
    except (OSError, ValueError):
        return None
    return job if isinstance(job, dict) and job.get("aratasi_film") == 1 else None


def frames(job):
    return range(job["start"], job["end"] + 1, max(job.get("step", 1), 1))


def frame_path(folder, frame):
    return os.path.join(folder, "frames", "f_{:06d}.png".format(frame))


def complete(path):
    """Whether that picture was written to its end: the last one before a crash may not have been."""
    try:
        with open(path, "rb") as handle:
            handle.seek(-len(_FRAME_END), os.SEEK_END)
            return handle.read() == _FRAME_END
    except OSError:
        return False


def progress(folder, job=None):
    """``(pictures made, pictures in all)``."""
    job = job or read(folder)
    if job is None:
        return 0, 0
    try:
        with os.scandir(os.path.join(folder, "frames")) as entries:
            made = sum(1 for entry in entries if entry.name.startswith("f_") and entry.name.endswith(".png"))
    except OSError:
        made = 0
    total = len(frames(job))
    return min(made, total), total


def room_needed(width, height, count):
    """Bytes the pictures of a film may take until they are put together."""
    return int(width * height * 1.6 * count) + (500 << 20)


def create(context, output, *, width, height, engine=""):
    """
    A folder with all a film needs. ``engine`` is the renderer to use if not the scene's own.
    Raises OSError or RuntimeError if it cannot be made.
    """
    scene = context.scene
    base = output.removesuffix(".mp4") + " (being made)"
    folder, number = base, 2
    while os.path.exists(folder):
        folder, number = "{:s} {:d}".format(base, number), number + 1
    os.makedirs(os.path.join(folder, "frames"))
    job = {"aratasi_film": 1, "output": output, "scene": scene.name, "start": scene.frame_start, "end": scene.frame_end,
           "step": scene.frame_step, "width": width, "height": height, "engine": engine, "source": bpy.data.filepath,
           "made": time.time(), "credits": library.credits()}  # Who has to be named with it, as the scene is now.
    try:
        free = shutil.disk_usage(folder).free
        wanted = room_needed(width, height, len(frames(job)))
        if free < wanted:
            raise OSError("there is not enough room on the disk: it needs about {:.1f} GB while it is made".format(wanted / 1e9))
        bpy.ops.wm.save_as_mainfile(filepath=os.path.join(folder, SCENE), copy=True, compress=True, relative_remap=True,
                                    check_existing=False)
        _write_json(os.path.join(folder, JOB), job)
    except (OSError, RuntimeError):
        shutil.rmtree(folder, ignore_errors=True)
        raise
    _register(folder)
    return folder


def discard(folder):
    """Remove the folder of a film. Only one that holds a job of ours: never anything else."""
    if read(folder) is None:
        _register(folder, False)
        return
    shutil.rmtree(folder, ignore_errors=True)
    _register(folder, False)


_listed = {"at": 0.0, "found": []}


def unfinished(*, again=False):
    """``(folder, job, made, total)`` of the films that are not finished and not being made now, the latest first."""
    if not again and time.monotonic() - _listed["at"] < 2.0:
        return _listed["found"]
    busy = {os.path.normcase(w.folder) for w in _workers if w.running()}
    found, gone = [], []
    for folder in _registry():
        job = read(folder)
        if job is None or not os.path.isfile(os.path.join(folder, SCENE)):
            if os.path.isdir(os.path.dirname(folder)):  # Not only a drive that is not plugged in.
                gone.append(folder)
        elif os.path.normcase(folder) not in busy:
            found.append((folder, job, *progress(folder, job)))
    for folder in gone:
        _register(folder, False)
    found.sort(key=lambda item: item[1].get("made", 0), reverse=True)
    _listed.update(at=time.monotonic(), found=found)
    return found


def command(folder):
    """How the other aratasi is started."""
    preferences = bpy.context.preferences
    arguments = [bpy.app.binary_path]
    if bpy.app.factory_startup:
        arguments.append("--factory-startup")
    arguments += ["--background", "--enable-autoexec" if preferences.filepaths.use_scripts_auto_execute else "--disable-autoexec",
                  os.path.join(folder, SCENE), "--python-exit-code", "1", "--python",
                  os.path.join(os.path.dirname(os.path.abspath(__file__)), "film_worker.py"), "--", folder]
    return arguments


class Worker:
    """The other aratasi, while it works on one film."""

    def __init__(self, folder):
        self.folder = folder
        self.said = ""  # The last step it reported: "frames", "joining", "done", or "error".
        self.tail = []  # Its last words, for when it goes wrong.
        self.stopped = False  # Stopped by the person, not by a fault.
        flags = 0
        if sys.platform == "win32":  # No window of its own, and the person's work goes first.
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        # It listens to its input: when that closes, aratasi has gone and it stops too.
        self.process = subprocess.Popen(command(folder), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, creationflags=flags)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        _workers.append(self)
        _listed["at"] = 0.0

    def _read(self):
        for line in self.process.stdout:
            line = line.decode("utf-8", "replace").rstrip()
            if line.startswith(SAID):
                self.said = line.split(None, 2)[1] if len(line.split()) > 1 else ""
            self.tail.append(line)
            del self.tail[:-40]

    def running(self):
        return self.process.poll() is None

    @property
    def code(self):
        return self.process.poll()

    def stop(self):
        """Stop it. The pictures made so far stay."""
        self.stopped = True
        if self.running():
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.process.kill()
        self.close()

    def close(self):
        for pipe in (self.process.stdin, self.process.stdout):
            try:
                pipe.close()
            except (OSError, ValueError):
                pass
        if self in _workers and not self.running():
            _workers.remove(self)
        _listed["at"] = 0.0

    def report(self):
        """What it said when it failed, for the log of faults."""
        return "\n".join(self.tail[-15:])


def stop_all():
    for worker in list(_workers):
        try:
            worker.stop()
        except Exception:
            hooks.record_error("film")


atexit.register(stop_all)
