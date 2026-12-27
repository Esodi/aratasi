# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The colours of the studio, by day and by night, and how fast things move."""

import sys

from .. import state

DAY = {
    "backdrop": "#E3E4E2",
    "backdrop_edge": "#CBCECC",
    "table": "#F1F0EC",
    "table_mark": "#8F9894",
    "paper": "#F8F6F0",
    "well": "#ECE9E0",
    "hover": "#E5E1D6",
    "line": "#DAD6CA",
    "ink": "#111619",
    "quiet": "#55605B",
    "accent": "#17664F",
    "accent_hover": "#1E7A5F",
    "on_accent": "#F8F6F0",
    "point": "#FF5A6E",
    "bad": "#B3261E",
    "warn": "#8A5200",
    "tint": "#DDEBDD",
    # Icons: lit, middle and shaded faces.
    "lit": "#7CC7A4",
    "mid": "#2F9173",
    "shade": "#17664F",
    "lit_on": "#F8F6F0",
    "mid_on": "#C3E2CF",
    "shade_on": "#8CC4A8",
}

NIGHT = {
    "backdrop": "#2B3033",
    "backdrop_edge": "#1B1F21",
    "table": "#33393C",
    "table_mark": "#8A9691",
    "paper": "#191F22",
    "well": "#232B2F",
    "hover": "#2D373C",
    "line": "#2F3A3F",
    "ink": "#F3F1EA",
    "quiet": "#A9B4B0",
    "accent": "#B5E550",
    "accent_hover": "#C6F06A",
    "on_accent": "#111619",
    "point": "#FF5A6E",
    "bad": "#FF8A80",
    "warn": "#F2B84B",
    "tint": "#2A3A26",
    "lit": "#D6F59A",
    "mid": "#7CC96B",
    "shade": "#2FB58A",
    "lit_on": "#3A5A12",
    "mid_on": "#23400C",
    "shade_on": "#111619",
}

_colors = {}


def is_night():
    choice = state.data.get("studio_look", 'DAY')
    if choice == 'SYSTEM':
        return _system_is_dark()
    return choice == 'NIGHT'


def palette():
    return NIGHT if is_night() else DAY


def _system_is_dark():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def srgb(text):
    text = text.lstrip("#")
    return tuple(int(text[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _linear(value):
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def color(name, alpha=1.0):
    """A colour by its role (or ``"#RRGGBB"``) as RGBA, in the values that a text or a hex code uses."""
    value = palette().get(name, name) if isinstance(name, str) else name
    if not isinstance(value, str):
        return (*value[:3], alpha)
    found = _colors.get(value)
    if found is None:
        found = _colors[value] = srgb(value)
    return (*found, alpha)


def linear(name, alpha=1.0):
    """The same colour in linear light, which is what the screen's drawing surface takes."""
    return (*(_linear(c) for c in color(name)[:3]), alpha)


def contrast(first, second):
    """The contrast ratio of two colours, 1 to 21, as accessibility guidelines measure it."""
    def light(name):
        r, g, b = linear(name)[:3]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    a, b = sorted((light(first), light(second)), reverse=True)
    return (a + 0.05) / (b + 0.05)


_motion = {"reduced": None}


def reduced_motion():
    """Whether the person has asked their computer for less animation."""
    if _motion["reduced"] is None:
        reduced = False
        if sys.platform == "win32":
            import ctypes
            enabled = ctypes.c_int(1)
            # SPI_GETCLIENTAREAANIMATION
            if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
                reduced = not enabled.value
        _motion["reduced"] = reduced
    return _motion["reduced"]
