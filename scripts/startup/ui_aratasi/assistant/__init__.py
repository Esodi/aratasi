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
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, StringProperty

from .. import column, desk, hooks, progress, state
from . import (agent, antigravity, attach, checkpoints, claude_code, codex, files, journal, keystore, library, physics, programs,
               providers, skills, spot, tools, views, style, ways)

_SCRIPT_ROWS = 40  # Of a script shown in the panel before it has to be opened.

MOST_AT_ONCE = 6  # Conversations open side by side.

_session = {"value": None, "local_models": None}  # The conversation that is shown; None is one not begun yet.
_crew = []  # All that were begun, in the order they are shown in.
_draft = desk.Desk()  # Keeps what is attached before the first request of a conversation.
_lists = {}  # Service: its models, once asked for.
_found = []  # The search box's entries: it needs them kept.
_login = {"process": None, "choice": ""}

# The choices that are programs of their own, installed and signed in to by the person.
PROGRAMS = {program.key: program for program in (claude_code.ClaudeCode, codex.Codex, antigravity.Antigravity)}

# Where the assistant's model can run: (key, name, what to know).
CHOICES = (
    ('claude_code', "My Claude account", "Runs Claude Code on this computer, signed in by you"),
    ('codex', "My ChatGPT account", "Runs Codex on this computer, signed in by you"),
    ('antigravity', "My Google account", "Runs Antigravity on this computer, signed in by you. Read the warning"),
    ('anthropic', "Claude with an API key", "Best results. Billed per use"),
    ('openrouter', "OpenRouter", "Many models with one key, some of them free"),
    ('kilo', "Kilo", "Many models with one key, some of them free"),
    ('ollama', "On this computer", "Free and private, much less capable. Needs Ollama"),
)

_SENT = ("What you type, details of your scene, names of files in your project folder and pictures it takes "
         "of the scene ")
_NOTES = {
    'claude_code': _SENT + "go to Anthropic through Claude Code, under your own sign-in and its limits. "
    "Claude Code keeps its own record of the conversation on this computer.",
    'codex': _SENT + "go to OpenAI through Codex, under your own sign-in and its limits.",
    'antigravity': _SENT + "go to Google through Antigravity, under your own sign-in and its limits. Google may "
    "keep them, have people read them and learn from them: see the settings of your account. Antigravity keeps its "
    "own record of the conversation on this computer.",
    'anthropic': _SENT + "go to Anthropic, billed to your account there.",
    'openrouter': _SENT + "go to OpenRouter and on to the company that runs the model you choose.",
    'kilo': _SENT + "go to Kilo and on to the company that runs the model you choose.",
    'ollama': "Stays on this computer. Free, but small models make more mistakes.",
}


def chosen():
    """The key of where the model runs."""
    choice = state.data["assistant_provider"]
    return choice if choice in _NOTES else 'anthropic'


def chosen_model():
    return state.data["assistant_model_" + chosen()]


def local_models_known():
    """The models of Ollama on this computer, or None where it has not been asked: asking takes a moment."""
    return _session["local_models"]


def model_choices():
    """The models to offer for where it runs now, as ``[(id, name, note)]``."""
    choice = chosen()
    if choice == 'ollama':
        if _session["local_models"] is None:
            _session["local_models"] = providers.local_models(timeout=0.5)
        return [(name, name, "") for name in _session["local_models"]]
    if choice in PROGRAMS:
        return list(PROGRAMS[choice].MODELS)
    if choice == 'anthropic':
        return list(providers.ANTHROPIC_MODELS)
    offered = list(providers.SERVICE_MODELS)
    current = chosen_model()
    if current and current not in [key for key, _name, _note in offered]:
        offered.append(next((m for m in _lists.get(choice, ()) if m[0] == current), (current, current, "")))
    return offered


def model_name():
    current = chosen_model()
    name = next((name for key, name, _note in model_choices() if key == current), current)
    return name or "Choose a model"


# The same, in the few words shown while it is in use.
SHORT = {'claude_code': "Claude Code", 'codex': "Codex", 'antigravity': "Antigravity",
         'anthropic': "Claude API key", 'openrouter': "OpenRouter", 'kilo': "Kilo", 'ollama': "This computer"}


def running_on():
    """Which connection is in use and with which model, for the top of the assistant."""
    choice = chosen()
    model = "usual model" if choice in PROGRAMS and not chosen_model() else model_name()
    return "{:s} \u00b7 {:s}".format(SHORT[choice], model)


def privacy_note():
    """What leaves this computer, and who receives it."""
    choice = chosen()
    note = _NOTES[choice]
    if choice in providers.SERVICES:
        current = chosen_model()
        entry = next((m for m in _lists.get(choice, ()) if m[0] == current), None)
        if current.endswith(":free") or (entry and ("Free" in entry[2] or "train" in entry[2])):
            note += " Free models may keep what is sent and learn from it."
    return note


def _status_tick():
    if programs.asking():
        return 0.3
    state.redraw()
    return None


def _program(choice):
    """The class of that program, told where aratasi keeps its folders."""
    if choice == 'antigravity':
        antigravity.home["path"] = os.path.join(bpy.utils.user_resource('CONFIG'), choice, "home")
    return PROGRAMS[choice]


def accepted(choice):
    """Whether its risk, if it has one, has been accepted."""
    return not PROGRAMS[choice].warning or state.data["assistant_accepted_" + choice]


def program_status(choice, *, again=False):
    """What is known about that program, asking when nothing is. ``None`` until it answers."""
    program = _program(choice)
    # Asking some of them already goes online, and uses the sign-in.
    if program.status_goes_online and not (bpy.app.online_access and accepted(choice)):
        return programs.known.get(choice)
    if again or (choice not in programs.known and not programs.asking(choice)):
        programs.refresh_status(program)
        if not bpy.app.background and not bpy.app.timers.is_registered(_status_tick):
            bpy.app.timers.register(_status_tick, first_interval=0.3)
    return programs.known.get(choice)


def program_summary(choice):
    """One line about the sign-in, and whether there is anything left to do about it."""
    title = PROGRAMS[choice].title
    known = program_status(choice)
    if known is None and PROGRAMS[choice].status_goes_online and not programs.asking(choice):
        return "", ""  # Not asked yet: it waits for the warning to be accepted and for going online.
    if known is None or (programs.asking(choice) and not known["signed_in"]):
        return "Looking for {:s}\u2026".format(title), ""
    if not known["installed"]:
        return "{:s} is not installed on this computer.".format(title), "install"
    if known["signed_in"] is False:
        return "Not signed in yet.", "sign_in"
    if known["signed_in"] is None:
        return "{:s} did not say whether you are signed in.".format(title), "sign_in"
    return "Signed in: use counts against {:s}.".format(known["account"]), ""


def _login_tick():
    process = _login["process"]
    if process is None:
        return None
    if process.poll() is None:
        return 2.0
    _login["process"] = None
    program_status(_login["choice"], again=True)
    return None


def _close(provider):
    close = getattr(provider, "close", None)
    if close is not None:
        close()


def session():
    return _session["value"]


def conversations():
    """Every conversation that was begun."""
    shown = _session["value"]
    return _crew + ([shown] if shown is not None and shown not in _crew else [])


def workplace():
    """Where files for the shown conversation are attached."""
    current = _session["value"]
    return getattr(current, "desk", _draft)


def show(conversation):
    """Bring a conversation into view, or a new one with None. The others go on with their work."""
    _session["value"] = conversation
    runs = getattr(conversation, "runs_on", None)
    if runs is not None and runs[0] in _NOTES and runs != (chosen(), chosen_model()):
        # What the column says it runs on, and what the next request goes to, belong to this conversation.
        state.put("assistant_provider", runs[0])
        state.put("assistant_model_" + runs[0], runs[1])
    state.redraw()


def asking():
    """When the assistant asks before it does something: 'EVERY' change, what 'MATTERS', or 'AUTO', as good as never."""
    return 'AUTO' if state.data["assistant_auto"] else 'EVERY' if state.data["assistant_ask_first"] else 'MATTERS'


def set_asking(when):
    state.put("assistant_auto", when == 'AUTO')
    if when != 'AUTO':
        state.put("assistant_ask_first", when == 'EVERY')  # Kept through auto mode, so that switching it off brings it back.
    for conversation in conversations():
        conversation.reconsider()
    if any(conversation.busy for conversation in conversations()):
        _start_timer()
    state.redraw()


def reset():
    """Forget the conversation that is shown."""
    current = _session["value"]
    if current is not None:
        current.stop()
        current._remove_script_text()
        _close(current.provider)
        if current in _crew:
            _crew.remove(current)
    _session["value"] = None


def _start_afresh():
    """Another model was chosen. One that is at work goes on with its own, and the choice is for a new conversation."""
    current = _session["value"]
    if current is not None and current.busy:
        show(None)
    else:
        reset()


def reset_all():
    for current in conversations():
        journal.keep(current)  # As it is now: one that is cut off here can be taken up again.
        current.journaled = False
        _session["value"] = current
        reset()
    _draft.references.clear()
    spot.forget()


def resume(key):
    """Take up a conversation that was written down. Returns an error sentence, or an empty string."""
    for current in conversations():
        if current.id == key:
            show(current)
            return ""
    one = journal.read(key)
    if one is None:
        return "That conversation is no longer kept."
    if len(_crew) >= MOST_AT_ONCE:
        return "{:d} conversations are open. Close one of them first.".format(MOST_AT_ONCE)
    choice = chosen()
    current = agent.Session(make_provider(), gate=_gate(choice))
    current.id = current.desk.chat = one["id"]
    current.created = one.get("created") or current.created
    current.log = [(str(kind), str(text)) for kind, text in one.get("entries") or ()]
    current.desk.title = one.get("title") or ""
    current.runs_on = (choice, chosen_model())
    current.recap = journal.account(one)
    current.cut_off = bool(one.get("unfinished"))
    current.progress_copy = one.get("copy") or ""
    _crew.append(current)
    show(current)
    return ""


GO_ON = "Go on where you stopped."


def _system_prompt():
    return agent.SYSTEM.format(version="{:d}.{:d}".format(*bpy.app.version[:2]), skills=skills.overview())


def make_provider():
    choice, model = chosen(), chosen_model()
    if choice == 'ollama':
        return providers.Ollama(model, _system_prompt(), tools.TOOLS)
    if choice in PROGRAMS:
        folder = os.path.join(bpy.utils.user_resource('CONFIG'), choice)
        return _program(choice)(model, _system_prompt(), tools.TOOLS, folder=folder)
    if choice in providers.SERVICES:
        return providers.Gateway(choice, keystore.api_key(choice), model, _system_prompt(), tools.TOOLS)
    return providers.Anthropic(keystore.api_key(), model, _system_prompt(), tools.TOOLS)


def problem_before_sending(choice=None):
    """Why a request cannot be sent yet, or an empty string. ``choice`` is where it goes, if not to what is chosen now."""
    choice = choice or chosen()
    if choice == 'ollama':
        return "" if state.data["assistant_model_ollama"] else "Choose a local model below."
    if not bpy.app.online_access:
        return "Online access is off."
    if choice in PROGRAMS:
        if not accepted(choice):
            return "Read the warning about {:s} below, and accept it to use it.".format(PROGRAMS[choice].title)
        # Not yet heard from: the program says so itself if something is missing.
        known = program_status(choice)
        if known is not None and not known["installed"]:
            return "{:s} is not installed on this computer.".format(PROGRAMS[choice].title)
        if known is not None and known["signed_in"] is False:
            return "Sign in to {:s} below.".format(PROGRAMS[choice].title)
        return ""
    if choice in providers.SERVICES:
        if not keystore.api_key(choice):
            return "Add your {:s} key below.".format(providers.SERVICES[choice][0])
        return "" if state.data["assistant_model_" + choice] else "Choose a model below."
    if not keystore.api_key():
        return "Add your API key below."
    return ""


def _gate(choice):
    """Asked before each request of a conversation: only what concerns the model it runs on can stop it."""
    return lambda: problem_before_sending() if choice == chosen() else problem_before_sending(choice)


def _tick():
    running = False
    for current in conversations():
        if not current.busy:
            continue
        try:
            with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
                running = current.tick() or running
        except Exception:
            hooks.record_error("assistant")
            current.stop()
        progress.follow(current)  # Also of those that are not shown.
    state.redraw()
    # Soon again while calls are waiting to run; otherwise only to see whether the model has answered.
    soon = any(c.busy and c.status == "ready" and not c.held for c in conversations())
    return (0.02 if soon else 0.25) if running else None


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
        if len(_crew) >= MOST_AT_ONCE:
            return "{:d} conversations are open. Close one of them first.".format(MOST_AT_ONCE)
        choice = chosen()
        current = _session["value"] = agent.Session(make_provider(), gate=_gate(choice))
        current.desk.references, _draft.references = _draft.references, []
        current.desk.title = textwrap.shorten(text, 40, placeholder="\u2026")
        current.runs_on = (choice, chosen_model())
        _crew.append(current)
    elif current.busy:
        return "Still working on the last request."
    elif current.restart:
        choice = chosen()
        current.gate = _gate(choice)
        current.runs_on = (choice, chosen_model())
        current.start_over(make_provider())
    notes = [style.note(text)]
    fitting = skills.choose(text, _stage(), current.skills)
    way, new_ways = ways.note(text, current.skills, there=any(obj.type not in {'CAMERA', 'LIGHT', 'EMPTY'} for obj in bpy.context.scene.objects))
    current.most_guides = 2 if chosen() == 'ollama' else skills.AT_HAND
    if style.of(text) == 'REALISTIC':
        notes += [words for words in (library.note(text),) if words]
    pointing = files.note(text)
    if pointing:
        notes.append(pointing)
    if views.reference["path"] and not current.desk.references:
        notes.append("(A reference picture is attached: look with view REFERENCE.)")
    choice = chosen()
    if choice == 'ollama' or (choice in providers.SERVICES and not chosen_model().startswith("anthropic/")):
        # Small models tend to begin without looking, and then add what is there already.
        notes.append("(The scene right now, so use these names:\n{:s})".format(tools.run("get_scene", {})[0][:6000]))
    # Last, and marked off: a guide is about how to work, not about what is wanted.
    others = skills.besides(text, _stage(), current.skills)
    if others:
        notes.append("(There are guides for other parts of this too: {:s}. Read each with read_skill before you begin that part.)".format(", ".join(others)))
    if way:
        notes.append(way)
    notes += ["<skill name=\"{:s}\">\n{:s}\n</skill>".format(skill.key, skill.text) for skill in fitting]
    place = spot.note()
    if place:
        notes.append(place)
    if current.ask(text, note="\n".join(notes)):
        spot.forget()
        current.skills.update([skill.key for skill in fitting] + new_ways)
        if fitting:
            current.log.append(("action", "Working by the guide for {:s}".format(
                " and ".join(", ".join(skill.title.lower() for skill in fitting).rsplit(", ", 1)))))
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


class ARATASI_OT_assistant_resume(bpy.types.Operator):
    """Take up an earlier conversation. Your scene is not changed"""
    bl_idname = "aratasi.assistant_resume"
    bl_label = "Take up a conversation"
    bl_options = {'INTERNAL'}

    key: StringProperty(options={'SKIP_SAVE', 'HIDDEN'})

    def execute(self, context):
        problem = resume(self.key)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        if context.window is not None:
            column.request(context.window)
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_go_on(bpy.types.Operator):
    """Ask it to go on with the request that was cut off"""
    bl_idname = "aratasi.assistant_go_on"
    bl_label = "Go on where it stopped"
    bl_options = {'INTERNAL'}

    def execute(self, _context):
        problem = send(GO_ON)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_forget_history(bpy.types.Operator):
    """Delete every conversation and note that is kept on this computer"""
    bl_idname = "aratasi.assistant_forget_history"
    bl_label = "Forget all conversations and notes"

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Forget all of them?",
            message="Every kept conversation and note is deleted from this computer. Your files are not touched.",
            confirm_text="Forget all")

    def execute(self, _context):
        journal.forget_all()
        for current in conversations():
            current.written = None
        return {'FINISHED'}


class ARATASI_OT_assistant_drop_note(bpy.types.Operator):
    """Delete this note"""
    bl_idname = "aratasi.assistant_drop_note"
    bl_label = "Delete a note"
    bl_options = {'INTERNAL'}

    about: StringProperty(options={'SKIP_SAVE', 'HIDDEN'})
    note: StringProperty(options={'SKIP_SAVE', 'HIDDEN'})

    def execute(self, _context):
        journal.drop_note(self.about, self.note)
        return {'FINISHED'}


class ARATASI_MT_assistant_notes(bpy.types.Menu):
    bl_label = "Notes it keeps (press one to delete it)"

    def draw(self, _context):
        layout = self.layout
        layout.operator_context = 'EXEC_DEFAULT'
        kept = journal.notes()
        if not kept:
            layout.label(text="There are no notes")
        for about, note in kept:
            label = ("" if about == 'PERSON' else "This project: ") + textwrap.shorten(note, 90, placeholder="\u2026")
            remove = layout.operator("aratasi.assistant_drop_note", text=label, translate=False, icon='X')
            remove.about, remove.note = about, note


class ARATASI_MT_assistant_history(bpy.types.Menu):
    bl_label = "Earlier conversations"

    def draw(self, context):
        layout = self.layout
        open_now = {c.id for c in conversations()}
        shown = getattr(session(), "id", "")
        found = [one for one in journal.recent(16) if one["id"] != shown]
        if not found:
            layout.label(text="There are no earlier conversations")
        layout.operator_context = 'EXEC_DEFAULT'
        for one in found:
            label = "{:s}, {:s}: {:s}".format(
                journal.when(one), os.path.basename(one.get("file") or "") or "unsaved file", one.get("title") or "")
            cut = one.get("unfinished") and one["id"] not in open_now
            layout.operator("aratasi.assistant_resume", text=label + (" (cut off)" if cut else ""), translate=False).key = one["id"]
        copy = getattr(session(), "progress_copy", "")
        layout.separator()
        if copy and os.path.isfile(copy):
            layout.operator_context = 'INVOKE_DEFAULT'
            layout.operator("aratasi.assistant_restore", text="Open the copy made while it worked", icon='LOOP_BACK').filepath = copy
        layout.menu("ARATASI_MT_assistant_notes", text="Notes it keeps", translate=False)
        layout.prop(context.window_manager, "aratasi_keep_history")
        layout.operator_context = 'INVOKE_DEFAULT'
        layout.operator("aratasi.assistant_forget_history", icon='TRASH')
        layout.label(text="Kept on this computer. What it takes up is sent with your request")


class ARATASI_OT_assistant_key(bpy.types.Operator):
    """Save your API key on this computer"""
    bl_idname = "aratasi.assistant_key"
    bl_label = "API key"

    key: StringProperty(name="API key", subtype='PASSWORD', options={'SKIP_SAVE'})
    service: EnumProperty(items=(
        ('anthropic', "Claude", ""), ('openrouter', "OpenRouter", ""), ('kilo', "Kilo", ""),
    ), options={'SKIP_SAVE', 'HIDDEN'})

    def invoke(self, context, _event):
        return context.window_manager.invoke_props_dialog(self, width=460, confirm_text="Save")

    def draw(self, _context):
        col = self.layout.column()
        col.prop(self, "key", text="")
        where = providers.SERVICES[self.service][2] if self.service in providers.SERVICES else "platform.claude.com"
        col.label(text="Create a key at {:s}. Use is billed to that account.".format(where), translate=False)
        col.label(text="Saved encrypted on this computer. Leave empty to remove it.")

    def execute(self, _context):
        keystore.store(self.key, self.service)
        self.key = ""
        reset()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_provider(bpy.types.Operator):
    """Choose where the assistant's model runs"""
    bl_idname = "aratasi.assistant_provider"
    bl_label = "Runs on"

    provider: EnumProperty(items=CHOICES)

    def execute(self, _context):
        changed = state.data["assistant_provider"] != self.provider
        state.put("assistant_provider", self.provider)
        _session["local_models"] = None
        if self.provider in PROGRAMS:
            program_status(self.provider, again=True)
        if self.provider == 'ollama':
            _session["local_models"] = providers.local_models()
            models = _session["local_models"]
            if models and state.data["assistant_model_ollama"] not in models:
                state.put("assistant_model_ollama", models[0])
                changed = True
        if changed:
            _start_afresh()
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_model(bpy.types.Operator):
    bl_idname = "aratasi.assistant_model"
    bl_label = "Model"

    model: StringProperty()

    def execute(self, _context):
        key = "assistant_model_" + chosen()
        if state.data[key] != self.model:
            state.put(key, self.model)
            _start_afresh()
        state.redraw()
        return {'FINISHED'}


class ARATASI_MT_assistant_models(bpy.types.Menu):
    bl_label = "Model"

    def draw(self, _context):
        layout = self.layout
        if chosen() == 'ollama':
            _session["local_models"] = providers.local_models(timeout=0.5)
        models = model_choices()
        if not models:
            layout.label(text="Ollama is not running, or has no models")
        for key, name, note in models:
            text = "{:s}: {:s}".format(name, note) if note else name
            layout.operator("aratasi.assistant_model", text=text, translate=False).model = key
        if chosen() in providers.SERVICES:
            layout.separator()
            layout.operator("aratasi.assistant_find_model", icon='VIEWZOOM')


def _found_models(_self, _context):
    return _found


class ARATASI_OT_assistant_find_model(bpy.types.Operator):
    """Search every model of the service that can use the assistant's tools"""
    bl_idname = "aratasi.assistant_find_model"
    bl_label = "All models…"
    bl_property = "model"

    model: EnumProperty(name="Model", items=_found_models)

    def invoke(self, context, _event):
        service = chosen()
        if service not in providers.SERVICES:
            return {'CANCELLED'}
        if not bpy.app.online_access:
            self.report({'WARNING'}, "Online access is off")
            return {'CANCELLED'}
        if service not in _lists:
            context.window.cursor_set('WAIT')
            try:
                _lists[service] = providers.list_models(service)
            except providers.ProviderError as ex:
                self.report({'WARNING'}, str(ex))
                return {'CANCELLED'}
            finally:
                context.window.cursor_set('DEFAULT')
        _found[:] = [
            (key, "{:s}  ({:s})".format(name, note) if note else name, note)
            for key, name, note in _lists[service]]
        context.window_manager.invoke_search_popup(self)
        return {'RUNNING_MODAL'}

    def execute(self, _context):
        if chosen() not in providers.SERVICES or not self.model:
            return {'CANCELLED'}
        return bpy.ops.aratasi.assistant_model(model=self.model)


class ARATASI_OT_assistant_sign_in(bpy.types.Operator):
    """Sign in on the program's own page in your browser. aratasi never sees your password"""
    bl_idname = "aratasi.assistant_sign_in"
    bl_label = "Sign in"

    def execute(self, _context):
        choice = chosen()
        if choice not in PROGRAMS:
            return {'CANCELLED'}
        if not bpy.app.online_access:
            self.report({'WARNING'}, "Online access is off")
            return {'CANCELLED'}
        current = _login["process"]
        if current is not None and current.poll() is None:
            self.report({'INFO'}, "The sign-in is already open")
            return {'CANCELLED'}
        try:
            _login["process"], _login["choice"] = _program(choice).sign_in(), choice
        except providers.ProviderError as ex:
            self.report({'WARNING'}, str(ex))
            return {'CANCELLED'}
        if not bpy.app.timers.is_registered(_login_tick):
            bpy.app.timers.register(_login_tick, first_interval=2.0)
        return {'FINISHED'}


class ARATASI_OT_assistant_check_sign_in(bpy.types.Operator):
    """Ask the program again whether you are signed in"""
    bl_idname = "aratasi.assistant_check_sign_in"
    bl_label = "Check again"

    def execute(self, _context):
        if chosen() in PROGRAMS:
            program_status(chosen(), again=True)
        state.redraw()
        return {'FINISHED'}


# -----------------------------------------------------------------------------
# Drawing

def _paragraph(layout, width, text, icon='NONE'):
    col = layout.column(align=True)
    first = True
    for block in text.splitlines():
        for line in textwrap.wrap(block, width) or [""]:
            col.label(text=line, icon=icon if first else ('BLANK1' if icon != 'NONE' else 'NONE'), translate=False)
            first = False


# The ways of working, by how they are paid.
_GROUPS = (("With a plan you already have", ('claude_code', 'codex', 'antigravity')),
           ("With a key, paid as you use it", ('anthropic', 'openrouter', 'kilo')),
           ("Free and private", ('ollama',)))


def _draw_settings(context, layout, width):
    box = layout.box()
    choice = chosen()
    names = {key: name for key, name, _description in CHOICES}
    for heading, keys in _GROUPS:
        column = box.column(align=True)
        column.label(text=heading)
        for key in keys:
            column.operator("aratasi.assistant_provider", text=names[key], depress=key == choice).provider = key
    box.label(text="Which model")
    box.menu("ARATASI_MT_assistant_models", text=model_name())
    if choice != 'ollama' and not bpy.app.online_access:
        box.prop(context.preferences.system, "use_online_access", text="Allow online access")
    if choice in PROGRAMS:
        if PROGRAMS[choice].warning:
            _paragraph(box, width - 2, PROGRAMS[choice].warning, 'ERROR')
            box.prop(context.window_manager, "aratasi_accept", text="I accept this risk")
        line, todo = program_summary(choice)
        if line:
            _paragraph(box, width - 2, line, 'CHECKMARK' if line.startswith("Signed in") else 'INFO')
        if todo == "install":
            program = PROGRAMS[choice]
            box.operator("wm.url_open", text="Get " + program.title, icon='URL').url = program.install_url
        elif todo == "sign_in":
            box.operator("aratasi.assistant_sign_in", icon='LOCKED')
        if todo:
            box.operator("aratasi.assistant_check_sign_in")
    elif choice != 'ollama':
        have = bool(keystore.api_key(choice))
        box.operator("aratasi.assistant_key", text="API key saved, change" if have else "Add API key",
                     icon='CHECKMARK' if have else 'LOCKED').service = choice
    _paragraph(box, width - 2, privacy_note())
    box.prop(context.window_manager, "aratasi_more", text="More settings", icon='DOWNARROW_HLT' if context.window_manager.aratasi_more else 'RIGHTARROW')
    if not context.window_manager.aratasi_more:
        return
    box.prop(context.window_manager, "aratasi_auto", text="Auto mode: go ahead without asking")
    row = box.row()
    row.enabled = asking() != 'AUTO'
    row.prop(context.window_manager, "aratasi_ask_first", text="Ask before every change")
    box.label(text="How things should look")
    box.row(align=True).prop(context.window_manager, "aratasi_style", expand=True)
    box.prop(context.window_manager, "aratasi_check", text="Check its own work")
    box.prop(context.window_manager, "aratasi_library", text="Fetch from the free libraries")
    box.prop(context.window_manager, "aratasi_at_start", text="Open when aratasi starts")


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
    if asking() != 'AUTO':
        box.prop(context.window_manager, "aratasi_auto", text="Go ahead from now on (auto mode)", toggle=True)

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
    layout.label(text=running_on(), icon='ERROR' if problem_before_sending() else 'CHECKMARK', translate=False)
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
    row = col.row(align=True)
    row.operator("aratasi.point_at", icon='BRUSH_DATA', text="Point at It" if not spot.pending else
                 ", ".join("{:s} on {:s}".format(part, name) for name, part in spot.pending))
    if problem:
        _paragraph(layout, width - 2, problem, 'INFO')

    if current is None or not current.busy:
        if current is not None and current.cut_off:
            layout.operator("aratasi.assistant_go_on", icon='PLAY')
        row = layout.row()
        if current is not None:
            row.operator("aratasi.assistant_new", icon='FILE_NEW')
        if checkpoints.recent():
            row.menu("ARATASI_MT_assistant_checkpoints", icon='LOOP_BACK')
        if journal.any_kept():
            row.menu("ARATASI_MT_assistant_history", icon='TIME')

    # Settings take room: once everything is set up, show them only on request.
    manager = context.window_manager
    if not problem:
        layout.prop(manager, "aratasi_assistant_settings", icon='PREFERENCES', toggle=True)
        if not manager.aratasi_assistant_settings:
            return
    _draw_settings(context, layout, width)


class ARATASI_OT_assistant_reference(bpy.types.Operator):
    """Choose pictures, notes or models for the assistant to work from. Hold Ctrl or Shift to choose several"""
    bl_idname = "aratasi.assistant_reference"
    bl_label = "Attach"
    bl_options = {'INTERNAL'}

    filepath: StringProperty(subtype='FILE_PATH', options={'SKIP_SAVE'})
    directory: StringProperty(subtype='DIR_PATH', options={'SKIP_SAVE'})
    files: CollectionProperty(type=bpy.types.OperatorFileListElement, options={'SKIP_SAVE'})
    filter_glob: StringProperty(default=attach.PATTERNS, options={'HIDDEN'})

    def invoke(self, context, _event):
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, _context):
        paths = [os.path.join(self.directory, file.name) for file in self.files if file.name] or [self.filepath]
        refused = attach.add(paths, workplace())
        if refused:
            self.report({'WARNING'}, "{:s} {:s}".format(os.path.basename(refused[0][0]) or "This", refused[0][1]))
        if len(refused) == len(paths):
            return {'CANCELLED'}
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_assistant_reference_clear(bpy.types.Operator):
    """Take an attached file away, or all of them. The file itself stays where it is"""
    bl_idname = "aratasi.assistant_reference_clear"
    bl_label = "Take away"
    bl_options = {'INTERNAL'}

    filepath: StringProperty(options={'SKIP_SAVE'})

    def execute(self, _context):
        for path in [self.filepath] if self.filepath else attach.all_of(workplace()):
            attach.remove(path, workplace())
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


def _get_auto(_self):
    return state.data["assistant_auto"]


def _set_auto(_self, value):
    set_asking('AUTO' if value else 'EVERY' if state.data["assistant_ask_first"] else 'MATTERS')


def _get_check(_self):
    return state.data["assistant_check"]


def _set_check(_self, value):
    state.put("assistant_check", value)


def _get_library(_self):
    return state.data["assistant_library"]


def _set_library(_self, value):
    state.put("assistant_library", value)


def _get_style(_self):
    return [key for key, _name, _tip in style.CHOICES].index(style.chosen())


def _set_style(_self, value):
    style.choose(style.CHOICES[value][0])


def _get_at_start(_self):
    return state.data["assistant_at_start"]


def _set_at_start(_self, value):
    state.put("assistant_at_start", value)


def _get_keep_history(_self):
    return state.data["assistant_keep_history"]


def _set_keep_history(_self, value):
    state.put("assistant_keep_history", value)


def _get_accept(_self):
    program = PROGRAMS.get(chosen())
    return bool(program and program.warning) and accepted(program.key)


def _set_accept(_self, value):
    program = PROGRAMS.get(chosen())
    if program and program.warning:
        state.put("assistant_accepted_" + program.key, value)


@persistent
def _file_opened(*_args):
    reset_all()


classes = (
    ARATASI_OT_assistant_toggle,
    ARATASI_OT_assistant_send,
    ARATASI_OT_assistant_ask,
    ARATASI_OT_assistant_answer,
    ARATASI_OT_assistant_stop,
    ARATASI_OT_assistant_new,
    ARATASI_OT_assistant_restore,
    ARATASI_OT_assistant_resume,
    ARATASI_OT_assistant_go_on,
    ARATASI_OT_assistant_forget_history,
    ARATASI_OT_assistant_drop_note,
    ARATASI_OT_assistant_key,
    ARATASI_OT_assistant_provider,
    ARATASI_OT_assistant_model,
    ARATASI_OT_assistant_find_model,
    ARATASI_OT_assistant_sign_in,
    ARATASI_OT_assistant_check_sign_in,
    ARATASI_OT_assistant_show_code,
    ARATASI_OT_assistant_reference,
    ARATASI_OT_assistant_reference_clear,
    ARATASI_MT_assistant_models,
    ARATASI_MT_assistant_checkpoints,
    ARATASI_MT_assistant_notes,
    ARATASI_MT_assistant_history,
)


def register():
    for cls in classes + spot.classes:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.aratasi_prompt = StringProperty(name="Request", options={'SKIP_SAVE'})
    bpy.types.WindowManager.aratasi_assistant_settings = BoolProperty(
        name="Assistant settings", options={'SKIP_SAVE'})
    bpy.types.WindowManager.aratasi_ask_first = BoolProperty(
        name="Ask before every change", get=_get_ask_first, set=_set_ask_first)
    bpy.types.WindowManager.aratasi_auto = BoolProperty(
        name="Auto mode", get=_get_auto, set=_set_auto,
        description="The assistant goes ahead without a yes for each step. It still asks before it deletes or overwrites "
        "files, starts programs, goes online or changes aratasi itself")
    bpy.types.WindowManager.aratasi_check = BoolProperty(
        name="Check its own work", get=_get_check, set=_set_check,
        description="Tests what it made and lets it put right what is wrong. Uses a few more requests")
    bpy.types.WindowManager.aratasi_library = BoolProperty(name="Fetch from free libraries", get=_get_library, set=_set_library, description=library.ABOUT)
    bpy.types.WindowManager.aratasi_style = EnumProperty(name="How things should look", items=style.CHOICES, get=_get_style, set=_set_style)
    bpy.types.WindowManager.aratasi_at_start = BoolProperty(
        name="Open when aratasi starts", get=_get_at_start, set=_set_at_start)
    bpy.types.WindowManager.aratasi_accept = BoolProperty(name="I accept this risk", get=_get_accept, set=_set_accept)
    bpy.types.WindowManager.aratasi_more = BoolProperty(name="More settings", description="Asking, looks, checking and the free libraries", options={'SKIP_SAVE'})
    bpy.types.WindowManager.aratasi_keep_history = BoolProperty(
        name="Keep conversations and notes", get=_get_keep_history, set=_set_keep_history,
        description="On this computer, so that a conversation can be taken up again after aratasi is closed or stops")
    bpy.app.handlers.load_pre.append(_file_opened)
    bpy.app.handlers.save_pre.append(physics.keep)
    bpy.app.handlers.undo_post.append(agent.count_undone)
    bpy.app.handlers.redo_post.append(agent.count_undone)


def unregister():
    reset_all()
    bpy.app.handlers.load_pre.remove(_file_opened)
    bpy.app.handlers.save_pre.remove(physics.keep)
    bpy.app.handlers.undo_post.remove(agent.count_undone)
    bpy.app.handlers.redo_post.remove(agent.count_undone)
    del bpy.types.WindowManager.aratasi_prompt
    del bpy.types.WindowManager.aratasi_ask_first
    del bpy.types.WindowManager.aratasi_auto
    del bpy.types.WindowManager.aratasi_library
    del bpy.types.WindowManager.aratasi_style
    del bpy.types.WindowManager.aratasi_at_start
    del bpy.types.WindowManager.aratasi_accept
    del bpy.types.WindowManager.aratasi_more
    del bpy.types.WindowManager.aratasi_keep_history
    del bpy.types.WindowManager.aratasi_check
    del bpy.types.WindowManager.aratasi_assistant_settings
    for cls in reversed(classes + spot.classes):
        bpy.utils.unregister_class(cls)
