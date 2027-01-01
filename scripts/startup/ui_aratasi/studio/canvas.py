# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Where the studio meets the program: drawing over the 3D view, the pointer and the keyboard.

One gizmo covers the view and takes the pointer wherever a control is. Gizmos are asked before
tools and shortcuts, and unlike an operator that runs all the time they do not hold up
autosaving. Typing uses an operator that ends with the field.
"""

import time

import bpy

from .. import hooks, seldom
from . import paint, shell, thumbs, ui
from .ui import io

_DRAG = 4  # Pixels the pointer has to move before a press becomes a drag.

_handles = []
_keys = []
parts = []  # Functions drawing one part of the screen each, back to front. Filled by the package.
scene_parts = []  # The same, drawn in the 3D scene.


def scale(region):
    """Everything is a little smaller in a small window, so that nothing has to be left out."""
    room = min(region.width / 1500.0, region.height / 860.0) / bpy.context.preferences.system.ui_scale
    return bpy.context.preferences.system.ui_scale * min(max(room, 0.72), 1.0)


def region_of(window):
    for area in window.screen.areas:
        if area.type == 'VIEW_3D':
            return area, next((r for r in area.regions if r.type == 'WINDOW'), None)
    return None, None


def redraw():
    manager = bpy.context.window_manager
    for window in manager.windows if manager else ():
        _area, region = region_of(window)
        if region is not None:
            region.tag_redraw()


_brush = {"mode": ""}


def _draw_scene():
    context = bpy.context
    if not shell.shown(context) or thumbs.busy["value"]:
        return
    for part in scene_parts:
        try:
            part(context)
        except Exception:
            hooks.record_error("studio scene: " + part.__name__)


def _draw():
    context = bpy.context
    if not shell.shown(context) or thumbs.busy["value"]:
        return
    region = context.region
    from . import parts as pieces  # ``parts`` is the list of what is drawn here.
    pieces.fit_assistant(region.width / scale(region))
    painter = paint.Painter(region.width, region.height, scale(region))
    drawn = ui.Ui(painter, context)
    io.restless = False
    for part in parts:
        painter.layer()  # So that nothing of one part shows through the next.
        try:
            part(drawn)
        except Exception:
            hooks.record_error("studio: " + part.__name__)
            drawn._view = None
            painter.clip(None)
            painter.fade = 1.0
    drawn.tooltip()
    io.zones = drawn.zones
    if context.mode != _brush["mode"]:
        # The pointer is still on the button that led here: the brush must not show over it.
        _brush["mode"] = context.mode
        _show_brush(context, io.zone_at(*io.pointer) is None)
    io.fields = drawn.fields
    painter.flush()
    if io.restless and not bpy.app.timers.is_registered(_keep_moving):
        bpy.app.timers.register(_keep_moving, first_interval=1 / 60)


def _keep_moving():
    redraw()
    return None


# -----------------------------------------------------------------------------
# Pointer

def _hover(context, x, y):
    io.pointer = (x, y)
    zone = io.zone_at(x, y)
    found = zone.id if zone else None
    if found != io.hover:
        io.hover = found
        io.hover_since = time.monotonic()
        _show_brush(context, found is None)
        context.region.tag_redraw()
    return zone


def _show_brush(context, visible):
    """The brush circle would be drawn over the controls."""
    if context.mode not in {'SCULPT', 'PAINT_TEXTURE'}:
        return

    def change():
        # Nothing in the file may be changed while the pointer is being tested.
        settings = bpy.context.scene.tool_settings
        for paint_settings in (settings.sculpt, settings.image_paint):
            if paint_settings is not None and paint_settings.show_brush != visible:
                paint_settings.show_brush = visible
        return None
    bpy.app.timers.register(change, first_interval=0.0)


class ARATASI_GT_studio(bpy.types.Gizmo):
    bl_idname = "ARATASI_GT_studio"

    def draw(self, _context):
        pass  # Drawn by _draw(), in one go with everything else.

    def test_select(self, context, location):
        if not shell.shown(context):
            return -1
        return 0 if _hover(context, *location) is not None else -1

    def invoke(self, context, event):
        zone = _hover(context, event.mouse_region_x, event.mouse_region_y)
        if zone is None:
            return {'FINISHED'}
        self.zone = zone
        self.start = zone.field() if callable(zone.field) else zone.field
        self.origin = event.mouse_region_x, event.mouse_region_y
        io.pressed = zone.id
        io.dragging = False
        # A click anywhere else closes an open sheet, except on what opened it.
        context.region.tag_redraw()
        return {'RUNNING_MODAL'}

    def modal(self, context, event, _tweak):
        dx = event.mouse_region_x - self.origin[0]
        dy = event.mouse_region_y - self.origin[1]
        if not io.dragging and self.zone.drag is not None and max(abs(dx), abs(dy)) >= _DRAG:
            io.dragging = True
        if io.dragging:
            try:
                self.zone.drag(context, self.start, dx, dy, event)
            except Exception:
                hooks.record_error("studio drag: " + self.zone.id)
                io.pressed, io.dragging = None, False
                return {'FINISHED'}
        elif self.zone.drag is None:
            _hover(context, event.mouse_region_x, event.mouse_region_y)
        context.region.tag_redraw()
        return {'RUNNING_MODAL'}

    def exit(self, context, cancel):
        zone, dragged = self.zone, io.dragging
        io.pressed, io.dragging = None, False
        try:
            if dragged:
                if cancel:
                    self.zone.drag(context, self.start, 0, 0, _Still())
                elif zone.release is not None:
                    zone.release(context)
            elif not cancel and zone.click is not None and io.hover == zone.id:
                zone.click(context)
        except Exception:
            hooks.record_error("studio click: " + zone.id)
        seldom.forget()
        redraw()


class _Still:
    """Stands in for the event when a drag is taken back."""
    shift = ctrl = alt = False


class ARATASI_GGT_studio(bpy.types.GizmoGroup):
    bl_idname = "ARATASI_GGT_studio"
    bl_label = "Studio"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'WINDOW'
    bl_options = {'PERSISTENT', 'SHOW_MODAL_ALL'}

    @classmethod
    def poll(cls, context):
        return shell.shown(context)

    def setup(self, _context):
        gizmo = self.gizmos.new(ARATASI_GT_studio.bl_idname)
        gizmo.use_draw_modal = True
        self.studio = gizmo


def _over_control(context, event):
    if not shell.shown(context) or context.region is None or context.region.type != 'WINDOW':
        return None
    return io.zone_at(event.mouse_region_x, event.mouse_region_y)


class ARATASI_OT_studio_scroll(bpy.types.Operator):
    bl_idname = "aratasi.studio_scroll"
    bl_label = "Scroll"
    bl_options = {'INTERNAL'}

    steps: bpy.props.IntProperty()

    def invoke(self, context, event):
        x, y = event.mouse_region_x, event.mouse_region_y
        steps = self.steps
        if event.type == 'TRACKPADPAN':  # Two fingers on a touchpad: the page goes along with them.
            steps = (event.mouse_y - event.mouse_prev_y) / (48 * scale(context.region))
        if _over_control(context, event) is None:
            return {'PASS_THROUGH'}
        zone = next((z for z in reversed(io.zones) if z.scroll is not None and z.contains(x, y)), None)
        if zone is not None:
            zone.scroll(steps)
            context.region.tag_redraw()
        return {'FINISHED'}


class ARATASI_OT_studio_shield(bpy.types.Operator):
    """Keeps other mouse buttons on a card from reaching the scene behind it"""
    bl_idname = "aratasi.studio_shield"
    bl_label = "Shield"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        zone = _over_control(context, event)
        if zone is None:
            return {'PASS_THROUGH'}
        if event.type == 'RIGHTMOUSE' and zone.menu is not None:
            zone.menu(context, event.mouse_region_x, event.mouse_region_y)
            redraw()
        return {'FINISHED'}


class ARATASI_OT_studio_stay(bpy.types.Operator):
    """Keeps keys and corners that rearrange the window from taking the studio apart"""
    bl_idname = "aratasi.studio_stay"
    bl_label = "Stay"
    bl_options = {'INTERNAL'}

    instead: bpy.props.StringProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, _event):
        from . import finish, parts, shell
        if not shell.holds(context):
            return {'PASS_THROUGH'}
        if shell.place() == 'SCENE' and not finish.busy():
            does = {"picture": parts.take_picture, "film": finish.take_film, "last": finish.show_last}.get(self.instead)
            if does is not None:
                does(context)
                redraw()
        return {'FINISHED'}


# -----------------------------------------------------------------------------
# Keyboard

class ARATASI_OT_studio_type(bpy.types.Operator):
    bl_idname = "aratasi.studio_type"
    bl_label = "Type"
    bl_options = {'INTERNAL'}

    _running = False

    def invoke(self, context, _event):
        if ARATASI_OT_studio_type._running:
            return {'CANCELLED'}  # The one that runs follows the focus.
        ARATASI_OT_studio_type._running = True
        context.window_manager.modal_handler_add(self)
        redraw()
        return {'RUNNING_MODAL'}

    def _end(self, context, *, commit):
        ARATASI_OT_studio_type._running = False
        self._leave(context, commit=commit)
        return {'FINISHED'}

    def _leave(self, context, *, commit):
        """
        Out of the field, for a click on something else. The operator itself ends later, in ``modal``: at its end the
        program forgets which button the pointer is over until it moves, and the click would reach nothing.
        """
        field = io.fields.get(io.focus)
        text = io.text
        ui.stop_typing()
        if field is not None:
            try:
                if commit:
                    field.commit(context, text)
                elif field.cancel is not None:
                    field.cancel()
            except Exception:
                hooks.record_error("studio field: " + field.id)
        redraw()

    def cancel(self, _context):
        ui.stop_typing()
        ARATASI_OT_studio_type._running = False

    def _put(self, text):
        if io.selected_all:
            io.text, io.caret, io.selected_all = "", 0, False
        io.text = io.text[:io.caret] + text + io.text[io.caret:]
        io.caret += len(text)

    def modal(self, context, event):
        kind = event.type
        if not shell.shown_anywhere():
            return self._end(context, commit=False)
        if io.focus is None:  # Left. A move finds the button under the pointer again, and FINISHED would keep it from that.
            if kind in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE'}:
                self._end(context, commit=False)
                return {'CANCELLED', 'PASS_THROUGH'}
            return {'PASS_THROUGH'}
        if kind in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'TIMER', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE', 'MIDDLEMOUSE',
                    'TRACKPADPAN', 'TRACKPADZOOM', 'MOUSEROTATE', 'MOUSESMARTZOOM', 'WINDOW_DEACTIVATE', 'NONE'} or kind.startswith('TIMER'):
            return {'PASS_THROUGH'}
        if kind in {'LEFTMOUSE', 'RIGHTMOUSE'}:
            _area, region = region_of(context.window)
            if region is not None and event.value == 'PRESS':
                zone = io.zone_at(event.mouse_x - region.x, event.mouse_y - region.y)
                if zone is not None and zone.id == io.focus:
                    io.selected_all = False
                    io.caret = len(io.text)
                    redraw()
                    return {'RUNNING_MODAL'}
                field = io.fields.get(io.focus)
                if field is not None and (field.list(zone.id if zone else "") if callable(field.list) else field.list):
                    if zone is not None and zone.id != "away":
                        return {'PASS_THROUGH'}  # The button does its own thing, and ends the typing.
                    self._leave(context, commit=False)
                    return {'PASS_THROUGH'}
                if field is not None and field.aside is not None:
                    field.aside(io.text)
                    ui.stop_typing()
                    redraw()
                    return {'PASS_THROUGH'}
                self._leave(context, commit=True)
                return {'PASS_THROUGH'}
            return {'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}

        # Ctrl and Alt together is AltGr, which types characters.
        command = (event.ctrl or event.oskey) and not event.alt
        before = io.text
        if kind == 'ESC':
            return self._end(context, commit=False)
        if kind in {'RET', 'NUMPAD_ENTER', 'TAB'}:
            field = io.fields.get(io.focus)
            if field is not None and field.pick is not None and field.pick():
                redraw()
                return {'RUNNING_MODAL'}
            if field is not None and field.keep and kind != 'TAB':
                text = io.text
                io.text, io.caret, io.selected_all = "", 0, False
                field.commit(context, text)
                redraw()
                return {'RUNNING_MODAL'}
            return self._end(context, commit=True)
        if command:
            if kind == 'V':
                self._put(" ".join(context.window_manager.clipboard.split()))
            elif kind == 'A':
                io.selected_all = True
            elif kind in {'C', 'X'}:
                context.window_manager.clipboard = io.text
                if kind == 'X':
                    io.text, io.caret = "", 0
            elif kind == 'BACK_SPACE':
                start = io.text[:io.caret].rstrip().rfind(" ") + 1
                io.text, io.caret = io.text[:start] + io.text[io.caret:], start
        elif kind in {'BACK_SPACE', 'DEL'}:
            if io.selected_all:
                io.text, io.caret = "", 0
            elif kind == 'BACK_SPACE' and io.caret:
                io.text = io.text[:io.caret - 1] + io.text[io.caret:]
                io.caret -= 1
            elif kind == 'DEL':
                io.text = io.text[:io.caret] + io.text[io.caret + 1:]
            io.selected_all = False
        elif kind in {'LEFT_ARROW', 'RIGHT_ARROW', 'HOME', 'END'}:
            io.caret = {'LEFT_ARROW': max(io.caret - 1, 0), 'RIGHT_ARROW': min(io.caret + 1, len(io.text)),
                        'HOME': 0, 'END': len(io.text)}[kind]
            io.selected_all = False
        elif event.unicode and event.unicode.isprintable():
            self._put(event.unicode)
        if io.text != before:
            field = io.fields.get(io.focus)
            if field is not None and field.live is not None:
                field.live(io.text)
        redraw()
        return {'RUNNING_MODAL'}


classes = (
    ARATASI_GT_studio,
    ARATASI_GGT_studio,
    ARATASI_OT_studio_scroll,
    ARATASI_OT_studio_shield,
    ARATASI_OT_studio_stay,
    ARATASI_OT_studio_type,
)

# Where the shield and the wheel have to come first. The mode's own shortcuts are asked before
# those of the 3D view, so they need to be in each.
_KEYMAPS = ("3D View", "Object Mode", "Mesh", "Sculpt", "Image Paint", "Pose")


def add_key(keymap, operator, kind, value, space='EMPTY', properties=None, **modifiers):
    """A shortcut that works whichever keyboard layout is chosen."""
    config = bpy.context.window_manager.keyconfigs.addon
    if config is None:
        return None
    found = config.keymaps.new(name=keymap, space_type=space)
    item = found.keymap_items.new(operator, kind, value, head=True, **modifiers)
    for name, setting in (properties or {}).items():
        setattr(item.properties, name, setting)
    _keys.append((found, item))
    return item


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_PIXEL'))
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(_draw_scene, (), 'WINDOW', 'POST_VIEW'))
    for keymap in _KEYMAPS:
        space = 'VIEW_3D' if keymap == "3D View" else 'EMPTY'
        add_key(keymap, "aratasi.studio_scroll", 'WHEELUPMOUSE', 'PRESS', space, {"steps": -1})
        add_key(keymap, "aratasi.studio_scroll", 'WHEELDOWNMOUSE', 'PRESS', space, {"steps": 1})
        add_key(keymap, "aratasi.studio_scroll", 'TRACKPADPAN', 'ANY', space, {"steps": 0})
        add_key(keymap, "aratasi.studio_shield", 'TRACKPADZOOM', 'ANY', space)
        add_key(keymap, "aratasi.studio_shield", 'RIGHTMOUSE', 'PRESS', space)
        add_key(keymap, "aratasi.studio_shield", 'MIDDLEMOUSE', 'PRESS', space)
    # What would bring the program's own layout, bars or windows back.
    for number in range(1, 13):
        add_key("Window", "aratasi.studio_stay", "F{:d}".format(number), 'PRESS', shift=True)
    for kind, modifiers in (('SPACE', {"ctrl": True}), ('SPACE', {"ctrl": True, "alt": True}), ('PAGE_UP', {"ctrl": True}),
                            ('PAGE_DOWN', {"ctrl": True}), ('Q', {"ctrl": True, "alt": True})):
        add_key("Screen", "aratasi.studio_stay", kind, 'PRESS', **modifiers)
    for kind, instead, modifiers in (('F12', "picture", {}), ('F12', "film", {"ctrl": True}), ('F11', "last", {})):
        add_key("Screen", "aratasi.studio_stay", kind, 'PRESS', properties={"instead": instead}, **modifiers)
    add_key("Screen Editing", "aratasi.studio_stay", 'ACTIONZONE_FULLSCREEN', 'ANY')
    for kind in ('N', 'T'):
        add_key("3D View Generic", "aratasi.studio_stay", kind, 'PRESS', 'VIEW_3D')


def unregister():
    for keymap, item in _keys:
        try:
            keymap.keymap_items.remove(item)
        except (ReferenceError, RuntimeError):
            pass
    _keys.clear()
    for handle in _handles:
        bpy.types.SpaceView3D.draw_handler_remove(handle, 'WINDOW')
    _handles.clear()
    if bpy.app.timers.is_registered(_keep_moving):
        bpy.app.timers.unregister(_keep_moving)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    paint.forget()
    from . import glyphs
    glyphs.forget()
