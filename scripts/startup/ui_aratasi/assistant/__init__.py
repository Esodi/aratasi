# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The assistant: off until someone turns it on, and nothing is sent anywhere
before they press Send.
"""

import textwrap

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, StringProperty

from .. import hooks, state
from . import agent, keystore, providers, tools

_session = {"value": None, "local_models": None}


def session():
    return _session["value"]


def reset():
    current = _session["value"]
    if current is not None:
        current.stop()
    _session["value"] = None


def _system_prompt():
    return agent.SYSTEM.format(version="{:d}.{:d}".format(*bpy.app.version[:2]))


def make_provider():
    if state.data["assistant_provider"] == 'ollama':
        return providers.Ollama(state.data["assistant_model_ollama"], _system_prompt(), tools.TOOLS)
    return providers.Anthropic(
        keystore.api_key(), state.data["assistant_model_anthropic"], _system_prompt(), tools.TOOLS)


def problem_before_sending():
    """Why a request cannot be sent yet, or an empty string."""
    if state.data["assistant_provider"] == 'ollama':
        return "" if state.data["assistant_model_ollama"] else "Choose a local model below."
    if not bpy.app.online_access:
        return "Online access is off."
    if not keystore.api_key():
        return "Add your API key below."
    return ""


def _tick():
    current = _session["value"]
    if current is None:
        return None
    try:
        with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
            running = current.tick()
    except Exception:
        hooks.record_error("assistant")
        current.stop()
        running = False
    state.redraw()
    return 0.25 if running else None


def _start_timer():
    if not bpy.app.background and not bpy.app.timers.is_registered(_tick):
        bpy.app.timers.register(_tick, first_interval=0.25)


def send(text):
    """Start a request. Returns an error sentence, or an empty string."""
    problem = problem_before_sending()
    if problem:
        return problem
    current = _session["value"]
    if current is None or current._cancelled:
        current = _session["value"] = agent.Session(make_provider())
    if current.busy:
        return "Still working on the last request."
    current.ask(text)
    _start_timer()
    return ""


# -----------------------------------------------------------------------------
# Operators

class ARATASI_OT_assistant_toggle(bpy.types.Operator):
    """Turn the assistant on or off. Nothing is sent until you press Send"""
    bl_idname = "aratasi.assistant_toggle"
    bl_label = "Assistant"

    def execute(self, _context):
        state.put("assistant_enabled", not state.data["assistant_enabled"])
        if not state.data["assistant_enabled"]:
            reset()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_send(bpy.types.Operator):
    """Send this to the assistant"""
    bl_idname = "aratasi.assistant_send"
    bl_label = "Send"

    def execute(self, context):
        manager = context.window_manager
        problem = send(manager.aratasi_prompt)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        manager.aratasi_prompt = ""
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_ask(bpy.types.Operator):
    """Ask the assistant to do something, in your own words"""
    bl_idname = "aratasi.assistant_ask"
    bl_label = "Ask the assistant"

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(
            self, width=520, title="What would you like to do?", confirm_text="Send")

    def draw(self, context):
        col = self.layout.column()
        col.activate_init = True
        col.prop(context.window_manager, "aratasi_prompt", text="")
        problem = problem_before_sending()
        if problem:
            col.label(text=problem + " See the Assistant panel on the right.", icon='INFO')
        row = col.row()
        row.operator_context = 'INVOKE_DEFAULT'
        row.operator("wm.search_menu", text="Search for an action instead", icon='VIEWZOOM')

    def execute(self, context):
        if not context.window_manager.aratasi_prompt.strip():
            return {'CANCELLED'}
        return bpy.ops.aratasi.assistant_send()


class ARATASI_OT_assistant_answer(bpy.types.Operator):
    bl_idname = "aratasi.assistant_answer"
    bl_label = "Answer"

    allow: BoolProperty()

    @classmethod
    def description(cls, _context, properties):
        return "Let the assistant do this" if properties.allow else "Do not do this"

    def execute(self, _context):
        current = session()
        if current is None:
            return {'CANCELLED'}
        current.approve(self.allow)
        _start_timer()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_stop(bpy.types.Operator):
    """Stop what the assistant is doing"""
    bl_idname = "aratasi.assistant_stop"
    bl_label = "Stop"

    def execute(self, _context):
        current = session()
        if current is not None:
            current.stop()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_new(bpy.types.Operator):
    """Forget this conversation and start a new one"""
    bl_idname = "aratasi.assistant_new"
    bl_label = "New conversation"

    def execute(self, _context):
        reset()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_restore(bpy.types.Operator):
    """Open the copy saved before the assistant's last changes"""
    bl_idname = "aratasi.assistant_restore"
    bl_label = "Go back to before"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Open the file as it was before?",
            message="Unsaved changes are lost. The copy opens as a new file: use Save As to keep it.",
            confirm_text="Open the earlier copy")

    def execute(self, _context):
        current = session()
        path = current.checkpoint if current is not None else ""
        if not path:
            self.report({'WARNING'}, "There is no earlier copy")
            return {'CANCELLED'}
        reset()
        bpy.ops.wm.open_mainfile(filepath=path, load_ui=False)
        return {'FINISHED'}


class ARATASI_OT_assistant_key(bpy.types.Operator):
    """Save your API key on this computer"""
    bl_idname = "aratasi.assistant_key"
    bl_label = "API key"

    key: StringProperty(name="API key", subtype='PASSWORD', options={'SKIP_SAVE'})

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(self, width=460, confirm_text="Save")

    def draw(self, _context):
        col = self.layout.column()
        col.prop(self, "key", text="")
        col.label(text="Create a key at platform.claude.com. Use is billed to that account.")
        col.label(text="Saved encrypted on this computer. Leave empty to remove it.")

    def execute(self, _context):
        keystore.store(self.key)
        self.key = ""
        reset()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_provider(bpy.types.Operator):
    """Choose where the assistant's model runs"""
    bl_idname = "aratasi.assistant_provider"
    bl_label = "Runs on"

    provider: EnumProperty(items=(
        ('anthropic', "Claude (online)", "Best results. Needs an API key, billed per use"),
        ('ollama', "On this computer", "Free and private, much less capable. Needs Ollama"),
    ))

    def execute(self, _context):
        state.put("assistant_provider", self.provider)
        if self.provider == 'ollama':
            _session["local_models"] = providers.local_models()
            models = _session["local_models"]
            if models and state.data["assistant_model_ollama"] not in models:
                state.put("assistant_model_ollama", models[0])
        reset()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_model(bpy.types.Operator):
    bl_idname = "aratasi.assistant_model"
    bl_label = "Model"

    model: StringProperty()

    def execute(self, _context):
        key = "assistant_model_ollama" if state.data["assistant_provider"] == 'ollama' else "assistant_model_anthropic"
        state.put(key, self.model)
        reset()
        state.redraw()
        return {'FINISHED'}


class ARATASI_MT_assistant_models(bpy.types.Menu):
    bl_label = "Model"

    def draw(self, _context):
        layout = self.layout
        if state.data["assistant_provider"] == 'ollama':
            models = providers.local_models(timeout=0.5)
            if not models:
                layout.label(text="Ollama is not running, or has no models")
            for name in models:
                layout.operator("aratasi.assistant_model", text=name).model = name
        else:
            for key, label, description in providers.ANTHROPIC_MODELS:
                layout.operator("aratasi.assistant_model", text="{:s}: {:s}".format(label, description)).model = key


# -----------------------------------------------------------------------------
# Drawing

def _paragraph(layout, width, text, icon='NONE'):
    col = layout.column(align=True)
    first = True
    for block in text.splitlines():
        for line in textwrap.wrap(block, width) or [""]:
            col.label(text=line, icon=icon if first else ('BLANK1' if icon != 'NONE' else 'NONE'), translate=False)
            first = False


def _draw_settings(context, layout, width):
    box = layout.box()
    online = state.data["assistant_provider"] != 'ollama'
    row = box.row(align=True)
    row.operator("aratasi.assistant_provider", text="Claude (online)", depress=online).provider = 'anthropic'
    row.operator("aratasi.assistant_provider", text="This computer", depress=not online).provider = 'ollama'
    if online:
        model = state.data["assistant_model_anthropic"]
        label = next((m[1] for m in providers.ANTHROPIC_MODELS if m[0] == model), model)
    else:
        label = state.data["assistant_model_ollama"] or "Choose a model"
    box.menu("ARATASI_MT_assistant_models", text=label)
    if online:
        if not bpy.app.online_access:
            box.prop(context.preferences.system, "use_online_access", text="Allow online access")
        have = bool(keystore.api_key())
        box.operator("aratasi.assistant_key", text="API key saved, change" if have else "Add API key",
                     icon='CHECKMARK' if have else 'LOCKED')
        note = "What you type and details of your scene are sent to Anthropic."
    else:
        note = "Stays on this computer. Small models make more mistakes."
    box.prop(context.window_manager, "aratasi_ask_first", text="Ask before every change")
    _paragraph(box, width - 2, note)


def _draw_question(layout, width, call):
    box = layout.box()
    box.label(text="May the assistant do this?", icon='QUESTION')
    _paragraph(box, width - 2, call.input.get("why") or tools.describe(call.name, call.input))
    row = box.row()
    row.scale_y = 1.4
    row.operator("aratasi.assistant_answer", text="Allow", depress=True).allow = True
    row.operator("aratasi.assistant_answer", text="No").allow = False
    if call.name != "run_python":
        return
    box.operator("aratasi.assistant_show_code", icon='TEXT')
    lines = call.input.get("code", "").splitlines()
    col = box.column(align=True)
    col.scale_y = 0.75
    for line in lines[:30]:
        col.label(text=line[:width + 8] or " ", translate=False)
    if len(lines) > 30:
        col.label(text="... {:d} more lines, open the whole script to see them".format(len(lines) - 30))


def draw_panel(layout, context):
    """The assistant, at the top of the right hand column."""
    layout = layout.column()
    head = layout.row()
    head.label(text="Assistant")
    head.operator("aratasi.assistant_toggle", text="", icon='X', emboss=False)
    width = max(int(context.region.width / context.preferences.system.ui_scale / 7.0) - 6, 18)
    current = session()

    # A question comes first, so its buttons are on screen even on a small one.
    if current is not None and current.status == "approval" and current.pending:
        _draw_question(layout, width, current.pending[0])
    elif current is not None and current.busy:
        row = layout.row()
        row.label(text="Working…", icon='SORTTIME')
        row.operator("aratasi.assistant_stop", icon='CANCEL')

    if current is not None:
        for kind, text in current.log[-14:]:
            if kind == "you":
                _paragraph(layout.box(), width - 2, text, 'USER')
            elif kind == "assistant":
                _paragraph(layout, width, text[-1500:])
            elif kind == "action":
                row = layout.column()
                row.active = False
                _paragraph(row, width - 2, text, 'DOT')
            else:
                _paragraph(layout, width - 2, text, 'ERROR')

    col = layout.column(align=True)
    col.enabled = current is None or not current.busy
    col.prop(context.window_manager, "aratasi_prompt", text="", placeholder="What would you like to do?")
    problem = problem_before_sending()
    row = col.row()
    row.scale_y = 1.4
    row.enabled = not problem
    row.operator("aratasi.assistant_send", depress=True)
    if problem:
        _paragraph(layout, width - 2, problem, 'INFO')

    if current is not None and not current.busy:
        row = layout.row()
        row.operator("aratasi.assistant_new", icon='FILE_NEW')
        if current.checkpoint:
            row.operator("aratasi.assistant_restore", icon='LOOP_BACK')

    # Settings take room: once a conversation is going, show them only on request.
    manager = context.window_manager
    if current is not None and not problem:
        layout.prop(manager, "aratasi_assistant_settings", icon='PREFERENCES', toggle=True)
        if not manager.aratasi_assistant_settings:
            return
    _draw_settings(context, layout, width)


class ARATASI_OT_assistant_show_code(bpy.types.Operator):
    """Open the whole script in its own window, to read before allowing it"""
    bl_idname = "aratasi.assistant_show_code"
    bl_label = "Read the whole script"

    def execute(self, context):
        current = session()
        if current is None or not current.pending:
            return {'CANCELLED'}
        text = bpy.data.texts.get("Assistant script") or bpy.data.texts.new("Assistant script")
        text.clear()
        text.write(current.pending[0].input.get("code", ""))
        manager = context.window_manager
        before = list(manager.windows)
        area = max(context.screen.areas, key=lambda a: a.width * a.height)
        region = next(r for r in area.regions if r.type == 'WINDOW')
        # A separate window, so the screen being worked on stays as it is.
        with context.temp_override(area=area, region=region):
            bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
        opened = [w for w in manager.windows if w not in before]
        if not opened:
            self.report({'WARNING'}, "Could not open a window, the script is in the text block \"Assistant script\"")
            return {'CANCELLED'}
        area = opened[0].screen.areas[0]
        area.type = 'TEXT_EDITOR'
        area.spaces.active.text = text
        area.spaces.active.show_word_wrap = True
        return {'FINISHED'}


def _get_ask_first(_self):
    return state.data["assistant_ask_first"]


def _set_ask_first(_self, value):
    state.put("assistant_ask_first", value)


@persistent
def _file_opened(*_args):
    reset()


classes = (
    ARATASI_OT_assistant_toggle,
    ARATASI_OT_assistant_send,
    ARATASI_OT_assistant_ask,
    ARATASI_OT_assistant_answer,
    ARATASI_OT_assistant_stop,
    ARATASI_OT_assistant_new,
    ARATASI_OT_assistant_restore,
    ARATASI_OT_assistant_key,
    ARATASI_OT_assistant_provider,
    ARATASI_OT_assistant_model,
    ARATASI_OT_assistant_show_code,
    ARATASI_MT_assistant_models,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.aratasi_prompt = StringProperty(name="Request", options={'SKIP_SAVE'})
    bpy.types.WindowManager.aratasi_assistant_settings = BoolProperty(
        name="Assistant settings", options={'SKIP_SAVE'})
    bpy.types.WindowManager.aratasi_ask_first = BoolProperty(
        name="Ask before every change", get=_get_ask_first, set=_set_ask_first)
    bpy.app.handlers.load_pre.append(_file_opened)


def unregister():
    reset()
    bpy.app.handlers.load_pre.remove(_file_opened)
    del bpy.types.WindowManager.aratasi_prompt
    del bpy.types.WindowManager.aratasi_ask_first
    del bpy.types.WindowManager.aratasi_assistant_settings
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
