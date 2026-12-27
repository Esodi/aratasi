# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What looks at every thing in the scene and is needed for every picture on the screen. With a few things it is worked
out each time. With thousands that would be all the program does, so there it is kept for a moment.
"""

import time

import bpy

MANY = 150  # Things. Up to here nothing is kept.
_kept = {}


def seldom(key, make, *mark):
    """
    What ``make`` gives, or what it gave a moment ago if there are many things. Another ``mark``, or other things in
    the scene, and it is made again at once. Keep names and numbers in it, not the things: those go away with an undo.
    """
    objects = bpy.context.scene.objects
    if len(objects) <= MANY:
        return make()
    mark = (bpy.context.scene.name, hash(tuple(objects.keys())), *mark)
    now = time.monotonic()
    old = _kept.get(key)
    if old is None or old[0] != mark or now >= old[1]:
        made = make()
        took = time.monotonic() - now
        _kept[key] = old = (mark, now + took + max(0.5, took * 30), made)
    return old[2]


def forget():
    """After a click, so that what it did is seen at once."""
    _kept.clear()
