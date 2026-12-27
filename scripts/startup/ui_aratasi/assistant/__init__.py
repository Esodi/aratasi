# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The assistant: open beside the work, and nothing is sent anywhere before the
person presses Send.
"""

import os
import textwrap

import blf
import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, StringProperty

from .. import column, hooks, state
from . import agent, checkpoints, files, keystore, providers, skills, tools, views

_SCRIPT_ROWS = 40  # Of a script shown in the panel before it has to be opened.

_session = {"value": None, "local_models": None}


def session():
    return _session["value"]


def reset():
    current = _session["value"]
    if current is not None:
        current.stop()
        current._remove_script_text()
    _session["value"] = None


def _system_prompt():
    return agent.SYSTEM.format(version="{:d}.{:d}".format(*bpy.app.version[:2]), skills=skills.overview())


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


def _stage():
    """The stage of the work that is open, whichever interface shows it."""
    try:
        from ..studio import shell
        return shell.stage(bpy.context)
    except (AttributeError, RuntimeError):
        return ""


def send(text):
    """Start a request. Returns an error sentence, or an empty string."""
    problem = problem_before_sending()
    if problem:
        return problem
    current = _session["value"]
    if current is None:
        current = _session["value"] = agent.Session(make_provider(), gate=problem_before_sending)
    elif current.busy:
        return "Still working on the last request."
    elif current.restart:
        current.start_over(make_provider())
    notes = []
    fitting = skills.choose(text, _stage(), current.skills)
    pointing = files.note(text)
    if pointing:
        notes.append(pointing)
    if views.reference["path"]:
        notes.append("(A reference picture is attached: look with view REFERENCE.)")
    if state.data["assistant_provider"] == 'ollama':
        # Small models tend to begin without looking, and then add what is there already.
        notes.append("(The scene right now, so use these names:\n{:s})".format(tools.run("get_scene", {})[0][:6000]))
    # Last, and marked off: a guide is about how to work, not about what is wanted.
    notes += ["<skill name=\"{:s}\">\n{:s}\n</skill>".format(skill.key, skill.text) for skill in fitting]
    if current.ask(text, note="\n".join(notes)):
        current.skills.update(skill.key for skill in fitting)
        if fitting:
            current.log.append(("action", "Working by the guide for {:s}".format(
                " and ".join(skill.title.lower() for skill in fitting))))
    _start_timer()
    return ""


# -----------------------------------------------------------------------------
# Operators

class ARATASI_OT_assistant_toggle(bpy.types.Operator):
    """Turn the assistant on or off. Nothing is sent until you press Send"""
    bl_idname = "aratasi.assistant_toggle"
    bl_label = "Assistant"

    def execute(self, context):
        state.put("assistant_enabled", not state.data["assistant_enabled"])
        if not state.data["assistant_enabled"]:
            reset()
        column.request(context.window)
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
    bl_options = {'INTERNAL'}

    allow: BoolProperty()
    call_id: StringProperty(options={'SKIP_SAVE'})  # The question that was on screen.

    @classmethod
    def description(cls, _context, properties):
        return "Let the assistant do this" if properties.allow else "Do not do this"

    def execute(self, _context):
        current = session()
        if current is None:
            return {'CANCELLED'}
        current.approve(self.allow, self.call_id)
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
    """Open a copy saved before the assistant changed your file"""
    bl_idname = "aratasi.assistant_restore"
    bl_label = "Go back to before"
    bl_options = {'INTERNAL'}

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE', 'HIDDEN'})

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Go back to this earlier copy?",
            message="It opens as a new file beside yours. Your saved file is not changed, "
            "and what is on screen now is kept in the list.",
            confirm_text="Open the earlier copy")

    def execute(self, _context):
        path = self.filepath
        current = session()
        if current is not None and current.busy:
            self.report({'WARNING'}, "Stop the assistant first")
            return {'CANCELLED'}
        if not os.path.isfile(path):
            self.report({'WARNING'}, "That copy is no longer there")
            return {'CANCELLED'}
        if bpy.data.is_dirty and not checkpoints.save(keep=(path,)):
            self.report({'ERROR'}, "Could not keep a copy of what is on screen, so nothing was opened")
            return {'CANCELLED'}
        reset()
        try:
            target = checkpoints.restore(path)
        except (OSError, RuntimeError) as ex:
            self.report({'ERROR'}, "Could not open the earlier copy: {!s}".format(ex))
            return {'CANCELLED'}
        self.report({'INFO'}, "Now working in " + target)
        return {'FINISHED'}


class ARATASI_MT_assistant_checkpoints(bpy.types.Menu):
    bl_label = "Go back to before"

    def draw(self, _context):
        layout = self.layout
        layout.operator_context = 'INVOKE_DEFAULT'
        copies = checkpoints.recent()
        if not copies:
            layout.label(text="There are no earlier copies")
        for path, label in copies:
            layout.operator("aratasi.assistant_restore", text=label, translate=False).filepath = path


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
        changed = state.data["assistant_provider"] != self.provider
        state.put("assistant_provider", self.provider)
        if self.provider == 'ollama':
            _session["local_models"] = providers.local_models()
            models = _session["local_models"]
            if models and state.data["assistant_model_ollama"] not in models:
                state.put("assistant_model_ollama", models[0])
                changed = True
        if changed:
            reset()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_model(bpy.types.Operator):
    bl_idname = "aratasi.assistant_model"
    bl_label = "Model"

    model: StringProperty()

    def execute(self, _context):
        key = "assistant_model_ollama" if state.data["assistant_provider"] == 'ollama' else "assistant_model_anthropic"
        if state.data[key] != self.model:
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
    box.prop(context.window_manager, "aratasi_at_start", text="Open when aratasi starts")
    _paragraph(box, width - 2, note)


def _fitting(line, max_width):
    """How much of ``line`` can be drawn in ``max_width`` pixels, at least one character."""
    low, high = 1, max(min(len(line), 400), 1)
    if blf.dimensions(0, line[:high])[0] <= max_width:
        return high
    while low < high:
        middle = (low + high + 1) // 2
        if blf.dimensions(0, line[:middle])[0] <= max_width:
            low = middle
        else:
            high = middle - 1
    return low


def code_rows(code, max_width, limit=_SCRIPT_ROWS):
    """
    A script cut into rows narrow enough to be read, and whether all of it is there.
    Nothing is ever cut off the side of a row.
    """
    preferences = bpy.context.preferences
    # The scale reads 0 where there is no window.
    blf.size(0, preferences.ui_styles[0].widget.points * (preferences.system.ui_scale or 1.0))
    rows = []
    for line in code.expandtabs(4).split("\n"):
        indent = ""
        while True:
            if len(rows) >= limit:
                return rows, False
            cut = _fitting(indent + line, max_width) - len(indent)
            cut = max(cut, 1)
            rows.append(indent + line[:cut])
            line = line[cut:]
            if not line:
                break
            indent = "      "  # Marks the rest of a long line.
    return rows, True


def _draw_question(layout, width, context, current):
    call = current.pending[0]
    sentence, code = current.question_text
    script = bool(code)
    box = layout.box()
    box.label(text="May the assistant do this?", icon='QUESTION')
    _paragraph(box, width - 2, sentence)
    if script:
        rows, complete = code_rows(code, context.region.width - 48 * context.preferences.system.ui_scale)
    else:
        rows, complete = [], True
    readable = complete or current.script_opened == call.id

    row = box.row()
    row.scale_y = 1.4
    allow = row.row()
    allow.enabled = readable
    answer = allow.operator("aratasi.assistant_answer", text="Allow", depress=True)
    answer.allow, answer.call_id = True, call.id
    answer = row.operator("aratasi.assistant_answer", text="No")
    answer.allow, answer.call_id = False, call.id

    if not script:
        return
    if not readable:
        _paragraph(box, width - 2, "The script is longer than this. Read the whole script to allow it.", 'ERROR')
    box.operator("aratasi.assistant_show_code", icon='TEXT')
    col = box.column(align=True)
    col.scale_y = 0.75
    for line in rows:
        col.label(text=line or " ", translate=False)


def draw_panel(layout, context):
    """The assistant, in its own column."""
    layout = layout.column()
    head = layout.row()
    head.label(text="Assistant")
    head.operator("aratasi.assistant_toggle", text="", icon='X', emboss=False)
    width = max(int(context.region.width / context.preferences.system.ui_scale / 7.0) - 6, 18)
    current = session()

    # A question comes first, so its buttons are on screen even on a small one.
    if current is not None and current.status == "approval" and current.pending:
        _draw_question(layout, width, context, current)
    elif current is not None and current.busy:
        row = layout.row()
        row.label(text="Waiting until you finish…" if current.held else "Working… step {:d}".format(current.steps),
                  icon='SORTTIME', translate=False)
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
    picture = views.reference["path"]
    row = col.row(align=True)
    if picture:
        row.operator("aratasi.assistant_reference", text=os.path.basename(picture), icon='IMAGE_DATA')
        row.operator("aratasi.assistant_reference_clear", text="", icon='X')
    else:
        row.operator("aratasi.assistant_reference", icon='IMAGE_DATA')
    if problem:
        _paragraph(layout, width - 2, problem, 'INFO')

    if current is None or not current.busy:
        row = layout.row()
        if current is not None:
            row.operator("aratasi.assistant_new", icon='FILE_NEW')
        if checkpoints.recent():
            row.menu("ARATASI_MT_assistant_checkpoints", icon='LOOP_BACK')

    # Settings take room: once everything is set up, show them only on request.
    manager = context.window_manager
    if not problem:
        layout.prop(manager, "aratasi_assistant_settings", icon='PREFERENCES', toggle=True)
        if not manager.aratasi_assistant_settings:
            return
    _draw_settings(context, layout, width)


class ARATASI_OT_assistant_reference(bpy.types.Operator):
    """Choose a picture for the assistant to model from and compare with"""
    bl_idname = "aratasi.assistant_reference"
    bl_label = "Add reference picture"
    bl_options = {'INTERNAL'}

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    filter_image: BoolProperty(default=True, options={'HIDDEN'})
    filter_folder: BoolProperty(default=True, options={'HIDDEN'})

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, _context):
        if not os.path.isfile(self.filepath):
            self.report({'WARNING'}, "Choose a picture file")
            return {'CANCELLED'}
        views.reference["path"] = self.filepath
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_reference_clear(bpy.types.Operator):
    """Take the reference picture away"""
    bl_idname = "aratasi.assistant_reference_clear"
    bl_label = "Remove reference picture"
    bl_options = {'INTERNAL'}

    def execute(self, _context):
        views.reference["path"] = ""
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_show_code(bpy.types.Operator):
    """Open the whole script in its own window, to read before allowing it"""
    bl_idname = "aratasi.assistant_show_code"
    bl_label = "Read the whole script"

    def execute(self, context):
        current = session()
        if current is None or current.status != "approval" or current.question is None:
            return {'CANCELLED'}
        current._remove_script_text()
        # Always a new one: never written over a text of the person's own.
        text = bpy.data.texts.new("Assistant script")
        text.write(agent.SCRIPT_HEADER + current.question_text[1])
        text.use_module = False  # Never run when the file is opened.
        current.script_text = text.name
        manager = context.window_manager
        before = list(manager.windows)
        area = max(context.screen.areas, key=lambda a: a.width * a.height)
        region = next(r for r in area.regions if r.type == 'WINDOW')
        # A separate window, so the screen being worked on stays as it is.
        with context.temp_override(area=area, region=region):
            bpy.ops.screen.area_dupli('INVOKE_DEFAULT')
        opened = [w for w in manager.windows if w not in before]
        if not opened:
            self.report({'WARNING'}, "Could not open a window to show the script")
            return {'CANCELLED'}
        area = opened[0].screen.areas[0]
        area.type = 'TEXT_EDITOR'
        text.cursor_set(0)  # Writing left it at the end.
        space = area.spaces.active
        space.text = text
        space.top = 0
        space.show_word_wrap = True
        # A page to read: the header has a button that would run it without the question.
        space.show_region_header = False
        space.show_region_footer = False
        current.script_opened = current.pending[0].id
        state.redraw()
        return {'FINISHED'}


def _get_ask_first(_self):
    return state.data["assistant_ask_first"]


def _set_ask_first(_self, value):
    state.put("assistant_ask_first", value)


def _get_at_start(_self):
    return state.data["assistant_at_start"]


def _set_at_start(_self, value):
    state.put("assistant_at_start", value)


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
    ARATASI_OT_assistant_reference,
    ARATASI_OT_assistant_reference_clear,
    ARATASI_MT_assistant_models,
    ARATASI_MT_assistant_checkpoints,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.aratasi_prompt = StringProperty(name="Request", options={'SKIP_SAVE'})
    bpy.types.WindowManager.aratasi_assistant_settings = BoolProperty(
        name="Assistant settings", options={'SKIP_SAVE'})
    bpy.types.WindowManager.aratasi_ask_first = BoolProperty(
        name="Ask before every change", get=_get_ask_first, set=_set_ask_first)
    bpy.types.WindowManager.aratasi_at_start = BoolProperty(
        name="Open when aratasi starts", get=_get_at_start, set=_set_at_start)
    bpy.app.handlers.load_pre.append(_file_opened)


def unregister():
    reset()
    bpy.app.handlers.load_pre.remove(_file_opened)
    del bpy.types.WindowManager.aratasi_prompt
    del bpy.types.WindowManager.aratasi_ask_first
    del bpy.types.WindowManager.aratasi_at_start
    del bpy.types.WindowManager.aratasi_assistant_settings
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
