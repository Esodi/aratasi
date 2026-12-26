# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Three render qualities, and time estimates measured on this computer."""

import statistics
import time

import bpy
from bpy.app.handlers import persistent

from . import hardware, state

LEVELS = (
    ('DRAFT', "Draft", "Half size and a little noisy, for checking"),
    ('GOOD', "Good", "Full size, clean enough for most pictures"),
    ('BEST', "Best", "Full size, for the final picture"),
)

_SETTINGS = {
    # samples, percentage of the size, noise threshold
    'DRAFT': (32, 50, 0.1),
    'GOOD': (256, 100, 0.02),
    'BEST': (1024, 100, 0.008),
}

_running = {"start": None, "quality": "", "device": "", "megapixels": 0.0}
_session = {"renders": 0}


def session_renders():
    """Frames finished since the program started."""
    return _session["renders"]


def apply(scene, level):
    samples, percentage, threshold = _SETTINGS[level]
    render = scene.render
    render.engine = 'CYCLES'
    cycles = scene.cycles
    cycles.samples = samples
    cycles.use_adaptive_sampling = True
    cycles.adaptive_threshold = threshold
    cycles.use_denoising = True
    render.resolution_percentage = percentage
    # Keeping scene data between frames speeds up animation but costs memory.
    render.use_persistent_data = hardware.profile_name() != "LIGHT"
    hardware.use_gpu_in_scene(scene)


def megapixels(scene):
    render = scene.render
    scale = render.resolution_percentage / 100
    return render.resolution_x * render.resolution_y * scale * scale / 1e6


def device_key(scene):
    if scene.render.engine != 'CYCLES':
        return scene.render.engine
    return 'CYCLES:' + scene.cycles.device


def _history_key(scene):
    if scene.render.engine != 'CYCLES':
        return scene.render.engine
    for level, (samples, _percentage, _threshold) in _SETTINGS.items():
        if scene.cycles.samples == samples:
            return level
    return str(scene.cycles.samples)


def estimate(scene, level=None):
    """
    Seconds the next render should take, or ``None`` before anything comparable
    has been rendered here. Never guessed from the hardware alone.
    """
    if level is None:
        key = _history_key(scene)
        size = megapixels(scene)
    else:
        key = level
        percentage = _SETTINGS[level][1] / 100
        size = scene.render.resolution_x * scene.render.resolution_y * percentage ** 2 / 1e6
    device = device_key(scene) if level is None else 'CYCLES:' + scene.cycles.device
    rates = [
        entry["seconds"] / entry["megapixels"]
        for entry in state.data["render_history"]
        if entry.get("quality") == key and entry.get("device") == device and entry.get("megapixels", 0) > 0
    ]
    if not rates:
        return None
    return statistics.median(rates[-5:]) * size


def time_text(seconds):
    if seconds is None:
        return ""
    if seconds < 1.5:
        return "about 1 s"
    if seconds < 90:
        return "about {:.0f} s".format(seconds)
    if seconds < 5400:
        return "about {:.0f} min".format(seconds / 60)
    return "about {:.1f} h".format(seconds / 3600)


previewing = False  # Set while the assistant takes its small look.


def is_rendering():
    return bpy.app.is_job_running('RENDER')


@persistent
def _render_pre(scene, *_args):
    if previewing:
        _running["start"] = None
        return
    _running["start"] = time.monotonic()
    _running["quality"] = _history_key(scene)
    _running["device"] = device_key(scene)
    _running["megapixels"] = megapixels(scene)


@persistent
def _render_post(_scene, *_args):
    start = _running["start"]
    _running["start"] = None
    if start is None:
        return
    _session["renders"] += 1
    entry = {
        "quality": _running["quality"],
        "device": _running["device"],
        "megapixels": _running["megapixels"],
        "seconds": time.monotonic() - start,
    }
    history = state.data["render_history"] + [entry]
    state.put("render_history", history[-40:])


@persistent
def _render_cancel(*_args):
    _running["start"] = None


def register():
    bpy.app.handlers.render_pre.append(_render_pre)
    bpy.app.handlers.render_post.append(_render_post)
    bpy.app.handlers.render_cancel.append(_render_cancel)


def unregister():
    bpy.app.handlers.render_pre.remove(_render_pre)
    bpy.app.handlers.render_post.remove(_render_post)
    bpy.app.handlers.render_cancel.remove(_render_cancel)
