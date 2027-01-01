# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What one conversation with the assistant keeps to itself.

Several assistants can work in the same scene. Their tools run one after the other on the
main thread, each :func:`at` its own desk: with its own plan, measurements, references and
place of work (the thing it has in hand, the mode, what it has chosen). What one of them is
working on is :attr:`Desk.mine` until its request is over, and the others leave it alone.
"""

import contextlib
import weakref

import bpy

_all = weakref.WeakSet()
changes = [0]  # Steps of all assistants that changed something, to see whether another one came between.


class Desk:
    def __init__(self, title=""):
        self.title = title
        self.busy = False  # While a request is running.
        self.last = []  # What deviated in the step that ran last, one short sentence each, for the person.
        self.deviations = {}  # (thing, quantity) -> (expected, measured): not put right so far.
        self.strays = {}  # Things that jumped when they were tied to another, and where they were beside it.
        self.pointed = set()  # The files named with an @ in the present request.
        self.references = []  # Files the person attached, for the whole conversation.
        self.given = set()  # Those of them whose picture went to the model already.
        self.unseen = set()  # What changed since the assistant last saw a picture of it.
        self.plan = None
        self.mine = set()  # Names of what this request made or changed.
        self.made = set()  # Names of what it made.
        self.along = set()  # Names of what the present step rightly takes along, though it does not name them.
        self.others = set()  # Names of what other assistants made or changed meanwhile.
        self._place = None
        _all.add(self)

    def begin(self):
        """A new request. The plan stays: the next wish is often about the same work."""
        self.busy = True
        self.clear()

    def clear(self):
        for kept in (self.last, self.deviations, self.strays, self.mine, self.made, self.others, self.unseen):
            kept.clear()

    def end(self):
        self.busy = False
        self.mine.clear()

    def _leave(self):
        active = bpy.context.view_layer.objects.active
        self._place = (
            active.name if active is not None else "", active.mode if active is not None else 'OBJECT',
            [obj.name for obj in bpy.context.view_layer.objects.selected if obj is not None])

    def _return(self):
        if self._place is None:
            return
        from . import stages
        name, mode, chosen = self._place
        layer = bpy.context.view_layer
        obj = layer.objects.get(name)
        active = layer.objects.active
        if obj is None or (active == obj and obj.mode == mode):
            return
        stages.set_mode('OBJECT')
        for other in layer.objects:
            if other is not None:
                other.select_set(other.name in chosen)
        layer.objects.active = obj
        if obj.mode != mode:
            stages.set_mode(mode)


_shared = Desk()
_current = [_shared]


def now():
    """The desk of whoever is at work, or a common one for calls from outside a conversation."""
    return _current[-1]


@contextlib.contextmanager
def at(desk):
    """Work at ``desk``. Its place of work is taken up again only if another assistant works in the scene too."""
    shared = any(other.busy and other is not desk for other in _all)
    if shared and desk is not _current[-1]:  # Who sits there already has the thing in hand; the place kept is from before that.
        desk._return()
    _current.append(desk)
    try:
        yield desk
    finally:
        _current.pop()
        desk._leave()


def renamed(old, new):
    """A thing has another name now, whoever gave it: what is kept about it by name goes on being about it."""
    if old == new:
        return
    for desk in _all:
        for kept in (desk.mine, desk.made, desk.others, desk.unseen):
            if old in kept:
                kept.discard(old)
                kept.add(new)
        if desk.plan is not None:
            desk.plan.renamed(old, new)
    # What copies were made of is written on their collection or on the light object that shows them.
    for holder in (*bpy.context.scene.collection.children_recursive, *bpy.context.scene.objects):
        for key in ("aratasi_first", "aratasi_filled"):
            names = str(holder.get(key) or "").split("\n")
            if old in names:
                holder[key] = "\n".join(new if name == old else name for name in names)


def touched(names):
    """The one at work made or changed these. The others are not to take that for their own doing."""
    names = {name for name in names if holder(name) is None}
    now().mine |= names
    now().unseen |= names
    now().others -= names
    for desk in _all:
        if desk.busy and desk is not now():
            desk.others |= names


def holder(name):
    """The other desk that is working on ``name`` right now, or None."""
    return next((desk for desk in _all if desk.busy and desk is not now() and name in desk.mine), None)
