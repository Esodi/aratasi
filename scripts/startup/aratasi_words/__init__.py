# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Says "aratasi" wherever the program's own text says "Blender".

This goes through the translation system, which English passes through like any
other language, so no upstream source file changes and merges stay clean.
``messages.py`` lists the text; ``aratasi/tools/words.py`` writes that list, and
``aratasi/tests/test_words.py`` fails when an upstream merge adds text missing
from it.

Other interface languages keep their own translations, which may still name Blender.
"""

import re

import bpy

from . import messages

# Left as written, and why.
KEEP = {
    # The credit the licence asks for, in About.
    "Aratasi is free software, based on Blender": "credit",
    # Links to Blender's own pages: calling them anything else would mislead.
    "Blender Website": "link to Blender",
    "Donate to Blender": "donation to the Blender Foundation",
    "Blender's official web-site": "link to Blender",
    "Lists committers to Blender's source code": "link to Blender's authors",
    # Authors of bundled add-ons, and names of other products.
    "Blender Foundation": "author",
    "Blender Foundation, AMD": "author",
    "Blender Foundation, Khronos Group": "author",
    "Blender ID authentication": "name of an add-on",
    "Atomic Blender PDB/XYZ": "name of an add-on",
    # Never on screen: what servers, other programs and file readers are given.
    "X-Blender": "network header",
    "Blender/{:d}.{:d}.{:d} ({:s} {:s}; cycle={:s})": "network identity",
    "Blender/unknown ({:s} {:s}; cycle=unknown)": "network identity",
    "^Blender (.*)": "pattern that reads a version",
    "../../../../../../MacOS/Blender": "path to the program",
    "https://github.com/KhronosGroup/glTF-Blender-IO/issues/": "address",
    "Khronos glTF Blender I/O v": "written into glTF files",
    "Blender (stable FBX IO)": "written into FBX files",
    "%%Creator: Blender ": "written into EPS files",
    ", (Blender ": "written into SVG files",
    "# Blender ": "written into OBJ files",
    " Generator: Blender, ": "written into SVG files",
    "comment Created in Blender version ": "written into PLY files",
    "Blender v": "written into USD files",
    "Blender v4.4": "written into USD files",
    "Blender:generated": "name other programs read in USD files",
    "Blender:%s:%s": "name other programs read in pictures",
}

# Where putting one name for the other would be untrue or would read badly.
_WORDING = {
    "Blender": "aratasi",
    "Blender File": ".blend File",
    "Blender File View": "File View",
    "Save Blender File": "Save File",
    "Blender IDs": "Data-Blocks",
    "Filter Blender": "Filter .blend",
    "Filter Blender Backup Files": "Filter .blend Backups",
    "Filter Blender IDs": "Filter Data-Blocks",
    "filter_blender": "Filter .blend",
    "Blender Dark": "Classic Dark",
    "Blender Light": "Classic Light",
    "Blender 27x": "Legacy 2.7x",
    "Blender Original": "Original",
    "Noise algorithm - Blender original: Smooth interpolated noise":
        "Noise algorithm - Original: Smooth interpolated noise",
    "Blender Object Space": "Object Space (Baking)",
    "Blender World Space": "World Space (Baking)",
    "Blender Names": "Original Names",
    "Blender RNA": "Data API",
    "Blender RNA structure definitions": "Data structure definitions",
    "Blender (best for import/export round trip)": "Native (best for import/export round trip)",
    "Blender Render": "Render",
    "Blender Drivers Editor": "Drivers Editor",
    "Blender Info Log": "Info Log",
    "Load Factory Blender Settings": "Load Factory Settings",
    "Load Factory Blender Preferences": "Load Factory Preferences",
    "Blender Extensions": "Extensions",
    "Add-ons previously shipped with Blender are now available from extensions.blender.org.":
        "Add-ons that used to be built in are now available from extensions.blender.org.",
    "Whether this blender installation is a sandboxed Microsoft Store version":
        "Whether this aratasi installation is a sandboxed Microsoft Store version",
}

# In order. Version numbers in this program's files and messages are the engine's,
# so they are never given aratasi's name.
_RULES = tuple((re.compile(pattern), replacement) for pattern, replacement in (
    (r"\bBlender's extension repository\b", "the online extension repository"),
    (r"\bBlender( space)? [Uu]nits\b", "scene units"),
    (r"\bBlender( space)? [Uu]nit\b", "scene unit"),
    (r"\b(newer|older|future|previous) (versions?) of Blender\b", r"\1 \2"),
    (r"\b([Vv]ersion) of Blender\b", r"\1"),
    (r"\b(newer|older) Blender [Vv]ersion\b", r"\1 version"),
    (r"\b(newer|older) Blender( binary)?\b", r"a \1 version"),
    (r"\b([Tt]his) Blender (?=\()", r"\1 version "),
    (r"\bthis Blender is\b", "this copy of aratasi is"),
    (r"\bBlender [Vv]ersions\b", "versions"),
    (r"\bBlender [Vv]ersion\b", "version"),
    (r"\bBlender v?(?=\d|%|\{)", "version "),
    (r"\bBlender library file\b", ".blend library file"),
    (r"\bBlender( blend)? files\b", ".blend files"),
    (r"\bBlender( blend)? file\b", ".blend file"),
    (r"\bBlender\b", "aratasi"),
    (r"\b([Aa]) aratasi\b", r"\1n aratasi"),
))

# The contexts under which this text is looked up.
_CONTEXTS = ("*", "Operator", "WindowManager", "Screen")


def reword(text):
    """What to show instead of ``text``."""
    if text in KEEP:
        return text
    if text in _WORDING:
        return _WORDING[text]
    result = text
    for pattern, replacement in _RULES:
        result = pattern.sub(replacement, result)
    # "Blender version 3" starts a sentence; "aratasi" stays as the name is written.
    if text.startswith("Blender") and not result.startswith("aratasi"):
        result = result[:1].upper() + result[1:]
    return result


def register():
    table = {(context, text): reword(text) for text in messages.MESSAGES for context in _CONTEXTS}
    # "en_US" is what the program looks up when no other language is chosen.
    # "en" is for the English of every other country, when the language follows the computer.
    bpy.app.translations.register(__name__, {"en_US": table, "en_GB": table, "en": table})


def unregister():
    bpy.app.translations.unregister(__name__)
