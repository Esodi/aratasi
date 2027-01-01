# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What this computer can do, and settings that suit it.

Cycles renders on the processor until someone finds the setting. aratasi looks
for a supported graphics card at first run and uses it, then picks memory and
viewport limits from the amount of RAM and graphics memory.
"""

import os
import subprocess
import sys
import threading
import time

import bpy

from . import hooks, state

# Best first: the backend with hardware ray tracing wins for the same card.
_GPU_BACKENDS = ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI')

_cache = {}


def cycles_preferences():
    addon = bpy.context.preferences.addons.get("cycles")
    return None if addon is None else addon.preferences


def find_gpu():
    """``(backend, [device names])`` for the best usable graphics card, or ``None``."""
    if "gpu" in _cache:
        return _cache["gpu"]
    prefs = cycles_preferences()
    if prefs is None:
        return None  # Not cached: Cycles may not be loaded yet.

    found = None
    previous = prefs.compute_device_type
    for backend in _GPU_BACKENDS:
        try:
            prefs.compute_device_type = backend
            prefs.refresh_devices()
        except (TypeError, RuntimeError):
            continue  # Backend not part of this build or platform.
        names = [device.name for device in prefs.devices if device.type == backend]
        if names:
            found = (backend, names)
            break
    try:
        prefs.compute_device_type = previous
    except (TypeError, RuntimeError):
        pass
    _cache["gpu"] = found
    return found


def gpu_enabled():
    """True when Cycles is set up to use a graphics card."""
    prefs = cycles_preferences()
    if prefs is None or prefs.compute_device_type == 'NONE':
        return False
    backend = prefs.compute_device_type
    return any(device.use and device.type == backend for device in prefs.devices)


def enable_gpu():
    """Turn on every graphics card of the best backend. Returns False if there is none."""
    found = find_gpu()
    prefs = cycles_preferences()
    if found is None or prefs is None:
        return False
    backend = found[0]
    prefs.compute_device_type = backend
    prefs.refresh_devices()
    for device in prefs.devices:
        # Mixing the processor in usually slows a single card down, leave it off.
        device.use = device.type == backend
    bpy.context.preferences.is_dirty = True
    return True


def use_gpu_in_scene(scene):
    if hasattr(scene, "cycles"):
        scene.cycles.device = 'GPU' if (state.data["use_gpu"] and gpu_enabled()) else 'CPU'
        # Taking out the noise is several times quicker there too, but a very large picture may not fit beside the scene.
        size, share = scene.render.resolution_x * scene.render.resolution_y, scene.render.resolution_percentage / 100
        if hasattr(scene.cycles, "denoising_use_gpu"):
            scene.cycles.denoising_use_gpu = scene.cycles.device == 'GPU' and size * share * share <= 3.7e6


def gpu_label():
    """Short name such as ``RTX 3060`` for the health bar."""
    found = find_gpu()
    if not found:
        return ""
    name = found[1][0]
    for noise in ("NVIDIA ", "GeForce ", "AMD ", "Radeon ", "Intel ", "(R)", "(TM)", " Laptop GPU", " Graphics"):
        name = name.replace(noise, "")
    return name.strip() or found[1][0]


# -----------------------------------------------------------------------------
# Memory

def _windows_memory():
    """What Windows says about its memory."""
    import ctypes

    class Status(ctypes.Structure):
        _fields_ = [
            ("length", ctypes.c_ulong),
            ("memory_load", ctypes.c_ulong),
            ("total_physical", ctypes.c_ulonglong),
            ("available_physical", ctypes.c_ulonglong),
            ("total_page", ctypes.c_ulonglong),
            ("available_page", ctypes.c_ulonglong),
            ("total_virtual", ctypes.c_ulonglong),
            ("available_virtual", ctypes.c_ulonglong),
            ("available_extended", ctypes.c_ulonglong),
        ]

    status = Status()
    status.length = ctypes.sizeof(Status)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    return status


def _windows_ram_bytes():
    return _windows_memory().total_physical


def free_bytes():
    """Memory that nothing uses at this moment. A careful guess where the system does not say."""
    try:
        if sys.platform == "win32":
            status = _windows_memory()
            return int(min(status.available_physical, status.available_page))
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo", encoding="ascii") as handle:
                return next(int(line.split()[1]) * 1024 for line in handle if line.startswith("MemAvailable:"))
    except (AttributeError, ValueError, OSError, StopIteration):
        pass
    return int(ram_gb() * 0.3 * 1024 ** 3)


def bytes_left():
    """What can still be asked for before the system says no, with what it puts aside on the disk. A program that is told no closes by itself."""
    try:
        if sys.platform == "win32":
            return int(_windows_memory().available_page)
        if sys.platform.startswith("linux"):
            with open("/proc/meminfo", encoding="ascii") as handle:
                return sum(int(line.split()[1]) * 1024 for line in handle if line.startswith(("MemAvailable:", "SwapFree:")))
    except (AttributeError, ValueError, OSError):
        pass
    return int(max(ram_gb(), 8) * 0.5 * 1024 ** 3)  # A Mac makes room on the disk by itself.


def ram_gb():
    if "ram" not in _cache:
        try:
            if sys.platform == "win32":
                total = _windows_ram_bytes()
            else:
                total = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        except (AttributeError, ValueError, OSError):
            total = 0
        _cache["ram"] = total / 2**30
    return _cache["ram"]


def _windows_vram_bytes():
    import winreg

    best = 0
    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    for index in range(16):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, "{:s}\\{:04d}".format(base, index)) as key:
                value, _ = winreg.QueryValueEx(key, "HardwareInformation.qwMemorySize")
        except OSError:
            continue
        if isinstance(value, bytes):
            value = int.from_bytes(value, "little")
        best = max(best, value)
    return best


def _nvidia_memory():
    """``(used_bytes, total_bytes)`` from the driver's own tool, or ``None``."""
    flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5, creationflags=flags, check=True,
        ).stdout
        used, total = (int(part) for part in out.splitlines()[0].split(","))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None
    return used * 2**20, total * 2**20


def vram_gb():
    """Total memory of the largest graphics card, 0 if unknown."""
    if "vram" not in _cache:
        total = 0
        if sys.platform == "win32":
            total = _windows_vram_bytes()
        if not total:
            found = _nvidia_memory()
            total = found[1] if found else 0
        _cache["vram"] = total / 2**30
    return _cache["vram"]


_usage = {"value": None, "time": 0.0, "busy": False}


def vram_used_gb():
    """
    Graphics memory in use, refreshed in the background every few seconds.
    ``None`` when it cannot be measured (only NVIDIA's tool is queried).
    """
    now = time.monotonic()
    if not _usage["busy"] and now - _usage["time"] > 5.0:
        _usage["busy"] = True
        _usage["time"] = now

        def measure():
            found = _nvidia_memory()
            _usage["value"] = None if found is None else found[0] / 2**30
            _usage["busy"] = False

        threading.Thread(target=measure, daemon=True).start()
    return _usage["value"]


# -----------------------------------------------------------------------------
# Profiles

PROFILES = {
    "LIGHT": {
        "label": "Light",
        "description": "For 4 GB of graphics memory or less, or 8 GB of RAM",
        "undo_steps": 24,
        "undo_memory_limit": 512,
        "gl_texture_limit": 'CLAMP_2048',
        "preview_samples": 32,
        "preview_pixel_size": '2',
        "viewport_subdivision": 1,
        "viewport_texture_limit": '1024',
    },
    "BALANCED": {
        "label": "Balanced",
        "description": "For most computers with a graphics card",
        "undo_steps": 32,
        "undo_memory_limit": 1024,
        "gl_texture_limit": 'CLAMP_4096',
        "preview_samples": 64,
        "preview_pixel_size": 'AUTO',
        "viewport_subdivision": 2,
        "viewport_texture_limit": '2048',
    },
    "STRONG": {
        "label": "Strong",
        "description": "For 12 GB of graphics memory and 32 GB of RAM or more",
        "undo_steps": 64,
        "undo_memory_limit": 4096,
        "gl_texture_limit": 'CLAMP_OFF',
        "preview_samples": 256,
        "preview_pixel_size": 'AUTO',
        "viewport_subdivision": 6,
        "viewport_texture_limit": 'OFF',
    },
}


def detect_profile():
    ram = ram_gb()
    found = find_gpu()
    vram = vram_gb() if found else 0
    if found and not vram:
        # Only Windows and NVIDIA's own tool say how much there is: without this, every Mac and every AMD card on Linux
        # would be taken for a weak one. A Mac shares its memory with the card; elsewhere a middling card is assumed.
        vram = ram * 0.65 if found[0] == 'METAL' else 6
    # Sizes are reported a little under the number on the box.
    if vram < 4.5 or ram < 11:
        return "LIGHT"
    if vram >= 11 and ram >= 30:
        return "STRONG"
    return "BALANCED"


def profile_name():
    chosen = state.data["profile"]
    return chosen if chosen in PROFILES else detect_profile()


def _set_if_possible(struct, attribute, value):
    try:
        setattr(struct, attribute, value)
    except (AttributeError, TypeError, ValueError):
        hooks.errors.append(("profile", "cannot set {:s}".format(attribute)))


def apply_profile_preferences():
    values = PROFILES[profile_name()]
    preferences = bpy.context.preferences
    _set_if_possible(preferences.edit, "undo_steps", values["undo_steps"])
    _set_if_possible(preferences.edit, "undo_memory_limit", values["undo_memory_limit"])
    _set_if_possible(preferences.system, "gl_texture_limit", values["gl_texture_limit"])


def apply_profile_scene(scene):
    """Lighten the viewport. Final render settings are left to the quality choice."""
    name = profile_name()
    values = PROFILES[name]
    _set_if_possible(scene.render, "use_simplify", name != "STRONG")
    _set_if_possible(scene.render, "simplify_subdivision", values["viewport_subdivision"])
    # Never reduce the final render: only the viewport is simplified.
    _set_if_possible(scene.render, "simplify_subdivision_render", 6)
    if hasattr(scene, "cycles"):
        _set_if_possible(scene.cycles, "preview_samples", values["preview_samples"])
        _set_if_possible(scene.cycles, "use_preview_denoising", True)
        _set_if_possible(scene.cycles, "texture_limit", values["viewport_texture_limit"])
        _set_if_possible(scene.cycles, "texture_limit_render", 'OFF')
    _set_if_possible(scene.render, "preview_pixel_size", values["preview_pixel_size"])


def forget():
    """Drop cached answers, for tests."""
    _cache.clear()
