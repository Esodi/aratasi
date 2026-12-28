"""Nothing the program says names Blender, except what is meant to."""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "tools")]

import bpy

import common
from common import check

import aratasi_words
import words

say = bpy.app.translations

# Compiled into a build under aratasi's name. On a plain Blender they keep Blender's.
COMPILED = {"About Blender", "Open a window with information about Blender", "Quit Blender"}


def on_screen():
    """What the running program reports, as it would be drawn."""
    found = words.from_program()
    left = []
    for context, text in found:
        shown = say.pgettext_tip(text, context)
        if text not in aratasi_words.KEEP and ("Blender" in shown or "blender installation" in shown):
            left.append(text)
    check("something was looked at", len(found) > 80, len(found))
    if "Aratasi" not in bpy.ops.wm.quit_blender.get_rna_type().name:
        left = [text for text in left if text not in COMPILED]
    check("no name or description says Blender", not left, sorted(left)[:10])


def in_the_sources():
    """Menus, messages and reports written into the code. New ones come with upstream releases."""
    listed = set(aratasi_words.messages.MESSAGES) | set(aratasi_words.KEEP)
    missing = sorted(words.from_sources() - listed)
    check("every text in the sources is listed (run aratasi/tools/words.py)", not missing, missing[:10])
    wrong = [text for text in aratasi_words.messages.MESSAGES if "Blender" in aratasi_words.reword(text)]
    check("and none is reworded to Blender again", not wrong, wrong[:10])


def as_drawn():
    for text, context, shown in (
            ("Blender File", "*", ".blend File"),
            ("Save Blender File", "Operator", "Save File"),
            ("Blender", "*", "aratasi"),
            ("Blender Dark", "Operator", "Classic Dark"),
            ("This file was saved by a newer version of Blender (%s).", "*",
             "This file was saved by a newer version (%s)."),
            ("The file was saved by a newer version, open it with Blender %s or later", "*",
             "The file was saved by a newer version, open it with version %s or later"),
            ("Blender will now close.", "WindowManager", "aratasi will now close."),
            ("Donate to Blender", "Operator", "Donate to Blender"),
    ):
        drawn = say.pgettext_iface(text, context)
        check("shows {!r}".format(shown), drawn == shown, drawn)


for function in (on_screen, in_the_sources, as_drawn):
    common.section(function)
common.finish()
