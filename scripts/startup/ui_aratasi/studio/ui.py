# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The studio's controls.

The interface is described anew for every redraw: a part of the screen asks a :class:`Ui` for a
button or a row and says what it does. The :class:`Ui` draws it and remembers a :class:`Zone`,
the place that reacts to the pointer. What has to outlive a redraw (what is pressed, how far a
list is scrolled, the words being typed) is kept in :data:`io`.
"""

import time

import bpy

from . import look, paint


class Zone:
    """A place that reacts to the pointer."""
    __slots__ = ("id", "box", "click", "drag", "release", "scroll", "tip", "field", "menu")

    def __init__(self, id, box, click=None, drag=None, release=None, scroll=None, tip="", field=None, menu=None):
        self.id = id
        self.box = box
        self.click = click  # click(context)
        self.drag = drag  # drag(context, start, dx, dy, event); ``start`` is what ``field`` or the first call kept
        self.release = release  # release(context) after a drag
        self.scroll = scroll  # scroll(steps), a part of a step from a touchpad
        self.tip = tip
        self.field = field
        self.menu = menu  # menu(context, x, y) for the right button

    def contains(self, x, y):
        left, bottom, w, h = self.box
        return left <= x < left + w and bottom <= y < bottom + h


class Io:
    """What lasts from one redraw to the next."""

    def __init__(self):
        self.zones = []
        self.hover = None
        self.hover_since = 0.0
        self.pressed = None
        self.dragging = False
        self.pointer = (-1, -1)
        self.focus = None  # The text field being typed in.
        self.text = ""
        self.caret = 0
        self.selected_all = False
        self.fields = {}  # Field id: Field, those on screen now.
        self.scrolls = {}
        self.open = None  # The one sheet that is open: "menu", "objects", "materials"...
        self.open_data = None
        self.open_card = False  # Whether the card of an object shows its longer list.
        self.readout = ""  # What a handle is doing, in words.
        self.moving = {}  # Animated values: id: [value, target, time]
        self.restless = False  # Whether something is still moving.

    def zone_at(self, x, y):
        for zone in reversed(self.zones):
            if zone.contains(x, y):
                return zone
        return None

    def zone(self, id):
        return next((z for z in reversed(self.zones) if z.id == id), None)

    def toggle(self, name, data=None):
        same = self.open == name and (data is None or data == self.open_data)
        self.open, self.open_data = (None, None) if same else (name, data)

    def close(self):
        self.open = self.open_data = None


io = Io()


class Field:
    """A place to type in."""
    __slots__ = ("id", "commit", "cancel", "live", "keep", "list", "aside", "pick")

    def __init__(self, id, commit, cancel=None, live=None, keep=False, list=False, aside=None, pick=None):
        self.id = id
        self.commit = commit  # commit(context, text)
        self.cancel = cancel
        self.live = live  # live(text) at every key
        self.keep = keep  # Stay in the field after Enter, as in a chat.
        # Has buttons for what was typed: a click on one is not the same as Enter. Or list(id), which says whether
        # the control of that name is one of them.
        self.list = list
        self.aside = aside  # aside(text) instead of commit when something else is clicked.
        self.pick = pick  # pick() at Enter, which says whether there was something to pick.


def ease(id, target, speed=14.0):
    """A value that glides to ``target``. The screen is redrawn until it arrives."""
    now = time.monotonic()
    entry = io.moving.get(id)
    if entry is None or look.reduced_motion():
        io.moving[id] = [target, target, now]
        return target
    step = min(now - entry[2], 0.05)
    entry[2] = now
    entry[1] = target
    entry[0] += (target - entry[0]) * min(step * speed, 1.0)
    if abs(target - entry[0]) < 0.004 * max(abs(target), 1.0):
        entry[0] = target
    else:
        io.restless = True
    return entry[0]


def appear(id):
    """0 to 1 from the first redraw that asks for ``id``. :func:`gone` makes it start over."""
    if id not in io.moving and not look.reduced_motion():
        io.moving[id] = [0.0, 1.0, time.monotonic()]
        io.restless = True
        return 0.0
    return ease(id, 1.0, 16.0)


def gone(id):
    io.moving.pop(id, None)


def run(operator, *, invoke=False, undo=True, **properties):
    """Run an operator by name, with its own undo step, the way a button would."""
    group, name = operator.split(".")
    function = getattr(getattr(bpy.ops, group), name)
    if function.poll():
        return function('INVOKE_DEFAULT' if invoke else 'EXEC_DEFAULT', undo, **properties)
    return {'CANCELLED'}


class ARATASI_OT_studio_step(bpy.types.Operator):
    """Remember what was just done, so that it can be taken back"""
    bl_idname = "aratasi.studio_step"
    bl_label = "Change"
    # Registered, so that it is among the things the person did: the assistant looks there
    # before it undoes its own work, and must not take the person's with it.
    bl_options = {'REGISTER', 'INTERNAL'}

    message: bpy.props.StringProperty()

    def execute(self, _context):
        bpy.ops.ed.undo_push(message=self.message)
        return {'FINISHED'}


def undo_step(name):
    bpy.ops.aratasi.studio_step('EXEC_DEFAULT', True, message=name)


class Ui:
    """Draws controls with a :class:`paint.Painter` and notes where they are."""

    def __init__(self, painter, context):
        self.p = painter
        self.s = painter.scale
        self.context = context
        self.zones = []
        self.fields = {}
        self._bar = None
        self._view = None  # While a scrolled list is drawn: what of it can be seen.

    # -- Places ---------------------------------------------------------------

    def zone(self, id, x, y, w, h, **reactions):
        if self._view is not None:
            left, bottom, width, height = self._view
            right, top = min(x + w, left + width), min(y + h, bottom + height)
            x, y = max(x, left), max(y, bottom)
            w, h = right - x, top - y
            if w <= 0 or h <= 0:
                return False
        self.zones.append(Zone(id, (x, y, w, h), **reactions))
        return io.hover == id

    def pressed(self, id):
        return io.pressed == id

    def block(self, id, x, y, w, h):
        """Paper: clicks here do not reach the scene behind."""
        self.zones.append(Zone(id, (x, y, w, h)))

    # -- Buttons --------------------------------------------------------------

    def button(self, id, x, y, w, h, text="", click=None, *, icon=None, kind='QUIET', size=14, on=False, tip="",
               enabled=True, radius=None, align='CENTER'):
        """
        ``kind`` is MAIN for the one thing to do here, SOFT for a filled button beside it, or
        QUIET, which has no shape until the pointer is over it.
        """
        p, s = self.p, self.s
        hover = self.zone(id, x, y, w, h, click=click if enabled else None, tip=tip) and enabled
        down = self.pressed(id) and hover
        radius = min(h / 2, 12 * s) if radius is None else radius
        color, style = "ink", 'INK'
        if kind == 'MAIN' or on:
            p.rect(x, y, w, h, "accent_hover" if hover else "accent", radius, alpha=1.0 if enabled else 0.4)
            color, style = "on_accent", 'PAPER'
        elif kind == 'SOFT':
            p.rect(x, y, w, h, "hover" if hover else "well", radius)
        elif hover:
            p.rect(x, y, w, h, "hover", radius)
        dim = 1.0 if enabled else (0.75 if kind == 'MAIN' else 0.45)
        shift = -1 * s if down else 0
        glyph = min(h * 0.56, 22 * s)
        length = p.scale * 0
        if text:
            length = paint.text_width(text, round(size * s, 1), kind == 'MAIN' or on)
        gap = 8 * s if icon and text else 0
        total = (glyph if icon else 0) + gap + length
        left = x + (w - total) / 2 if align == 'CENTER' else x + 12 * s
        if icon:
            from . import glyphs
            if style == 'INK' and not glyphs.is_sign(icon):
                style = 'PLAIN'
            p.icon(icon, left, y + (h - glyph) / 2 + shift, glyph, style, alpha=dim)
            left += glyph + gap
        if text:
            p.text(left, y + h / 2 - size * s * 0.34 + shift, text, size, color, bold=kind == 'MAIN' or on,
                   width=x + w - left - 4 * s, alpha=dim)
        return hover

    def sign(self, id, x, y, size, icon, click, *, tip="", on=False, style='QUIET', enabled=True):
        """A small round button with only a picture on it, for things everybody knows."""
        hover = self.zone(id, x, y, size, size, click=click if enabled else None, tip=tip) and enabled
        if on:
            self.p.rect(x, y, size, size, "accent", size / 2)
        elif hover:
            self.p.rect(x, y, size, size, "hover", size / 2)
        inner = size * 0.54
        self.p.icon(icon, x + (size - inner) / 2, y + (size - inner) / 2, inner,
                    'PAPER' if on else ('INK' if hover and style == 'QUIET' else style), alpha=1.0 if enabled else 0.35)
        return hover

    def size_for(self, text, size, width, bold=False):
        """A little smaller where there is little room, before words are cut."""
        wide = paint.text_width(text, round(size * self.s, 1), bold)
        return size if wide <= width else max(int(size * width / wide * 10) / 10, size * 0.78)

    def tile(self, id, x, y, w, h, text, click, *, icon=None, texture=None, on=False, tip="", note="", enabled=True):
        """A picture with a word below it."""
        p, s = self.p, self.s
        hover = self.zone(id, x, y, w, h, click=click if enabled else None, tip=tip) and enabled
        lift = ease(id + ":lift", 1.0 if hover and not on else 0.0) * 2 * s
        if on:
            p.rect(x, y, w, h, "accent", 14 * s)
        elif hover:
            p.rect(x, y, w, h, "hover", 14 * s)
        words = 34 * s if note else 21 * s
        room = min(w - 14 * s, h - words - 9 * s)
        px, py = x + (w - room) / 2, y + words + (h - words - room) / 2 + lift
        dim = 1.0 if enabled else 0.4
        if texture is not None:
            p.picture(texture, px, py, room, room, alpha=dim)
        elif icon is not None:
            p.icon(icon, px, py, room, 'ON' if on else 'PLAIN', alpha=dim)
        color = "on_accent" if on else "ink"
        p.text(x + w / 2, y + words - 13 * s, text, self.size_for(text, 12.5, w - 4 * s, on), color, bold=on, align='CENTER',
               width=w - 3 * s, alpha=dim)
        if note:
            p.text(x + w / 2, y + 8 * s, note, 11, "on_accent" if on else "quiet", align='CENTER', width=w - 6 * s,
                   alpha=dim)
        return hover

    # -- A line of a card -----------------------------------------------------

    def heading(self, x, y, w, text):
        self.p.text(x, y, text, 12, "quiet", bold=True, width=w)

    def rule(self, x, y, w):
        self.p.rect(x, y, w, max(round(self.s), 1), "line")

    def row(self, id, x, y, w, h, label, value, click=None, *, tip="", icon=None, texture=None, last=False, arrow=False):
        """Name on the left, value on the right, a hairline below."""
        p, s = self.p, self.s
        hover = self.zone(id, x, y, w, h, click=click, tip=tip) if click else False
        if hover:
            p.rect(x - 8 * s, y, w + 16 * s, h, "hover", 9 * s)
        elif not last:
            self.rule(x, y, w)
        base = y + h / 2 - 5 * s
        named = p.text(x, base, label, 14, "quiet")
        right = x + w
        if arrow:
            p.icon("right", right - 14 * s, y + h / 2 - 6 * s, 12 * s, 'QUIET')
            right -= 19 * s
        used = p.text(right, base, value, 14, "ink", bold=True, align='RIGHT', width=max(w - named - 40 * s, 40 * s))
        if texture is not None:
            p.picture(texture, right - used - 27 * s, y + h / 2 - 10 * s, 20 * s, 20 * s)
        elif icon is not None:
            p.icon(icon, right - used - 25 * s, y + h / 2 - 9 * s, 18 * s, 'QUIET')
        return hover

    def number(self, id, x, y, w, h, label, value, change, *, show=None, read=None, step=0.01, low=None, high=None,
               undo="Change", tip="", last=False, fill=None):
        """
        A number. Drag anywhere on its line to change it, or click to type it. ``change(value)``
        applies it, ``show(value)`` and ``read(text)`` turn it into words and back.
        """
        p, s = self.p, self.s
        show = show or (lambda v: "{:g}".format(round(v, 3)))
        read = read or float

        def limited(number):
            if low is not None:
                number = max(number, low)
            return number if high is None else min(number, high)

        def drag(_context, start, dx, _dy, event):
            pace = 0.1 if event.shift else 1.0
            change(limited(start + dx / s * step * pace))

        def commit(_context, text):
            try:
                number = read(text)
            except (ValueError, TypeError, ZeroDivisionError):
                return
            change(limited(number))
            undo_step(undo)

        typing = io.focus == id
        hover = self.zone(
            id, x - 8 * s, y, w + 16 * s, h, click=lambda c: begin_typing(id, show(value)), drag=drag,
            release=lambda c: undo_step(undo), field=value, tip=tip or "Drag to change it, click to type")
        self.fields[id] = Field(id, commit)
        if typing:
            p.rect(x - 8 * s, y + 2 * s, w + 16 * s, h - 4 * s, "paper", 9 * s, edge="accent", edge_width=2 * s)
        elif hover or self.pressed(id):
            p.rect(x - 8 * s, y, w + 16 * s, h, "hover", 9 * s)
        elif not last:
            self.rule(x, y, w)
        if fill is not None and not typing:  # How far along its range the value is.
            p.rect(x, y, w, 2 * s, "line", 1 * s)
            p.rect(x, y, max(w * min(max(fill, 0.0), 1.0), 2 * s), 2 * s, "accent", 1 * s)
        base = y + h / 2 - 5 * s
        named = p.text(x, base, label, 14, "quiet")
        if typing:
            self.typed(x + named + 12 * s, base, w - named - 12 * s, 14, align='RIGHT')
        else:
            p.text(x + w, base, show(value), 14, "ink", bold=True, align='RIGHT')
        return hover

    def switch(self, id, x, y, w, h, label, on, click, *, tip="", last=False, note=""):
        p, s = self.p, self.s
        hover = self.zone(id, x - 8 * s, y, w + 16 * s, h, click=click, tip=tip)
        if hover:
            p.rect(x - 8 * s, y, w + 16 * s, h, "hover", 9 * s)
        elif not last:
            self.rule(x, y, w)
        p.text(x, y + h / 2 - 5 * s, label, 14, "quiet" if not note else "ink")
        if note:
            p.text(x + w - 46 * s, y + h / 2 - 5 * s, note, 12, "quiet", align='RIGHT')
        width, height = 36 * s, 20 * s
        left, bottom = x + w - width, y + (h - height) / 2
        slide = ease(id + ":slide", 1.0 if on else 0.0, 20.0)
        p.rect(left, bottom, width, height, "accent" if on else "line", height / 2)
        p.rect(left + 3 * s + slide * (width - height), bottom + 3 * s, height - 6 * s, height - 6 * s,
               "on_accent" if on else "quiet", height)
        return hover

    def choice(self, id, x, y, w, h, options, current, choose, *, size=13):
        """A few options side by side: ``(key, label, tip)``."""
        p, s = self.p, self.s
        p.rect(x, y, w, h, "well", h / 2)
        each = w / len(options)
        for index, (key, label, tip) in enumerate(options):
            left = x + each * index
            on = key == current
            hover = self.zone("{:s}.{!s}".format(id, key), left, y, each, h, tip=tip,
                              click=lambda c, k=key: choose(k))
            if on:
                p.rect(left + 2 * s, y + 2 * s, each - 4 * s, h - 4 * s, "accent", h / 2)
            elif hover:
                p.rect(left + 2 * s, y + 2 * s, each - 4 * s, h - 4 * s, "hover", h / 2)
            p.text(left + each / 2, y + h / 2 - size * s * 0.34, label, size, "on_accent" if on else "ink", bold=on,
                   align='CENTER', width=each - 10 * s)

    # -- Typing ---------------------------------------------------------------

    def typed(self, x, base, w, size, *, align='LEFT', bold=False):
        """The words being typed, with the caret, kept in view."""
        p, s = self.p, self.s
        pixels = round(size * s, 1)
        text = io.text
        before = paint.text_width(text[:io.caret], pixels, bold)
        length = paint.text_width(text, pixels, bold)
        if align == 'RIGHT' and length <= w:
            left = x + w - length
        else:
            left = x - max(before - w + 4 * s, 0)
        if io.selected_all and text:
            p.rect(left - 2 * s, base - 5 * s, length + 4 * s, pixels + 6 * s, "tint", 3 * s)
        p.text(left, base, text, size, "ink", bold=bold)
        p.rect(left + before, base - 4 * s, max(1.6 * s, 1), pixels + 4 * s, "accent")

    def field(self, id, x, y, w, h, value, commit, *, hint="", icon=None, live=None, keep=False, cancel=None, size=14,
              radius=None, list=False):
        """A box to type one line in."""
        p, s = self.p, self.s
        typing = io.focus == id
        hover = self.zone(id, x, y, w, h, click=lambda c: begin_typing(id, value))
        self.fields[id] = Field(id, commit, cancel, live, keep, list)
        radius = h / 2 if radius is None else radius
        p.rect(x, y, w, h, "paper" if typing else ("hover" if hover else "well"), radius,
               edge="accent" if typing else None, edge_width=2 * s)
        left = x + 14 * s
        if icon:
            p.icon(icon, left, y + h / 2 - 8 * s, 16 * s, 'QUIET')
            left += 24 * s
        base = y + h / 2 - size * s * 0.34
        room = x + w - left - 12 * s
        if typing:
            if not io.text and hint:
                p.text(left, base, hint, size, "quiet", width=room, alpha=0.8)
            self.typed(left, base, room, size)
        elif value:
            p.text(left, base, value, size, "ink", width=room)
        elif hint:
            p.text(left, base, hint, size, "quiet", width=room)
        return hover

    # -- Lists longer than their place ----------------------------------------

    def scrolled(self, id, x, y, w, h, content, *, stick=False):
        """
        Begin a list of ``content`` height inside a place of ``h``. Returns the y of its top.
        ``stick`` keeps the newest line in view until the person scrolls up. End it with
        :meth:`scrolled_end`.
        """
        furthest = max(content - h, 0.0)
        offset = io.scrolls.get(id, furthest if stick else 0.0)
        if stick and io.scrolls.get(id + ":end", True):
            offset = furthest
        offset = min(max(offset, 0.0), furthest)
        io.scrolls[id] = offset
        if stick and offset >= furthest:
            io.scrolls[id + ":end"] = True  # The end came into view because the list got shorter.

        def scroll(steps):
            moved = min(max(io.scrolls.get(id, 0.0) + steps * 48 * self.s, 0.0), furthest)
            io.scrolls[id] = moved
            io.scrolls[id + ":end"] = moved >= furthest - 1
        self.zones.append(Zone(id, (x, y, w, h), scroll=scroll))
        self.p.clip((x, y, w, h))
        self._view = (x, y, w, h)
        self._bar = None
        if furthest > 0:
            bar = max(h * h / content, 32 * self.s)
            held = io.pressed == id + ":bar" or io.hover == id + ":bar"
            wide = (7 if held else 4) * self.s
            self.p.rect(x + w - wide - 1 * self.s, y + h - bar - (h - bar) * offset / furthest, wide, bar,
                        "quiet" if held else "edge", wide / 2, alpha=0.8 if held else 0.55)

            def drag(_context, start, _dx, dy, _event):
                scroll((start - dy * furthest / max(h - bar, 1.0) - io.scrolls.get(id, 0.0)) / (48 * self.s))
            self._bar = Zone(id + ":bar", (x + w - 14 * self.s, y, 14 * self.s, h), drag=drag, field=lambda: io.scrolls.get(id, 0.0))
        return y + h + offset

    def scrolled_end(self):
        self._view = None
        if self._bar is not None:
            self.zones.append(self._bar)  # Over what is in the list.
            self._bar = None
        self.p.clip(None)

    # -- Help -----------------------------------------------------------------

    def tooltip(self):
        """What the thing under the pointer does, after a moment."""
        zone = io.zone(io.hover) if io.hover else None
        if zone is None or not zone.tip or io.pressed or io.focus:
            return
        waited = time.monotonic() - io.hover_since
        if waited < 0.55:
            io.restless = True
            return
        p, s = self.p, self.s
        width = min(paint.text_width(zone.tip, round(12.5 * s, 1)), 260 * s)
        height = p.paragraph_height(zone.tip, width + 1, 12.5)
        x, y, w, h = zone.box
        left = min(max(x + w / 2 - width / 2 - 10 * s, 8 * s), p.width - width - 28 * s)
        bottom = y + h + 8 * s
        if bottom + height + 12 * s > p.height:
            bottom = y - height - 20 * s
        if zone.id.startswith("stage."):  # Beside the list, or it would hide the next name.
            left, bottom = x + w + 10 * s, y + h / 2 - height / 2 - 6 * s
        p.layer()
        p.shadow(left, bottom, width + 20 * s, height + 12 * s, 8 * s, 10 * s, 0.25, 3 * s)
        p.rect(left, bottom, width + 20 * s, height + 12 * s, "ink", 8 * s)
        p.paragraph(left + 10 * s, bottom + height + 6 * s, zone.tip, width + 1, 12.5, "paper")


def begin_typing(id, text=""):
    io.focus = id
    io.text = str(text)
    io.caret = len(io.text)
    io.selected_all = bool(io.text)
    bpy.ops.aratasi.studio_type('INVOKE_DEFAULT')


def stop_typing():
    io.focus = None
    io.text = ""
    io.caret = 0
    io.selected_all = False
