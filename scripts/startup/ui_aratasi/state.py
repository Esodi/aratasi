# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Settings that belong to aratasi, kept in ``aratasi.json`` beside the preferences."""

import json
import os

import bpy

DEFAULTS = {
    "interface": "SIMPLE",  # 'SIMPLE' is the aratasi screens, 'FULL' shows every control.
    "studio": True,  # One scene that fills the window. Without it, the plain screens with panes are used.
    "studio_look": "DAY",  # DAY, NIGHT, or SYSTEM to follow the computer.
    "interface_chosen": False,  # Whether the person was asked which of the two they want.
    "first_run_done": False,
    "project": "FURNITURE",  # What the person said they want to make first.
    "guide": True,
    "project_folder": "",  # The folder whose files are listed beside the scene.
    "project_panel": False,  # Whether that list is open.
    "show_names": False,  # Whether everything in the scene has its name written over it.
    "use_gpu": True,
    "keys": "CLASSIC",
    "quality": "GOOD",
    "profile": "AUTO",
    "theme_version": 0,
    "assistant_enabled": True,
    "assistant_at_start": True,  # Whether it is open again each time aratasi starts.
    "assistant_provider": "anthropic",
    "assistant_model_anthropic": "claude-opus-5-6",
    "assistant_model_ollama": "",
    "assistant_model_claude_code": "",  # '' leaves it to Claude Code.
    "assistant_model_codex": "",  # Likewise.
    "assistant_model_antigravity": "",
    "assistant_accepted_antigravity": False,  # Its warning, about the account it is used with.
    "assistant_model_openrouter": "anthropic/claude-opus-5.6",
    "assistant_model_kilo": "anthropic/claude-opus-5.6",
    "assistant_ask_first": False,
    "assistant_auto": False,  # Go ahead without a yes, except for what cannot be taken back, see assistant/auto.py.
    "assistant_check": True,  # Test the work and let the assistant put right what is found, before it is finished.
    "assistant_look": True,  # Show models that can see a picture after each turn that changed something.
    "assistant_keep_history": True,  # Conversations and notes are kept on this computer, to be taken up again.
    "assistant_width": 348,  # How wide the assistant's column is, see studio/talk.py.
    "assistant_style": "REALISTIC",  # How real what it makes is to look: REALISTIC, STYLISED or QUICK, see assistant/style.py.
    "assistant_library": False,  # Whether the person said yes to fetching things from free libraries, see assistant/library.py.
    "assistant_experts": True,  # Let detailed work be looked at again as one trade after the other would.
    "assistant_key": "",  # Encrypted on Windows, see assistant/keystore.py.
    "assistant_key_openrouter": "",
    "assistant_key_kilo": "",
    "render_history": [],  # [{"quality", "device", "megapixels", "seconds"}]
}

data = dict(DEFAULTS)
read_only = False  # Set where aratasi works in the background, beside the one the person uses.


def path():
    return os.path.join(bpy.utils.user_resource('CONFIG'), "aratasi.json")


def load():
    data.clear()
    data.update(DEFAULTS)
    try:
        with open(path(), encoding="utf-8") as handle:
            stored = json.load(handle)
    except FileNotFoundError:
        return
    except (OSError, ValueError) as ex:
        print("aratasi: ignoring unreadable settings file:", ex)
        return
    if isinstance(stored, dict):
        for key, value in stored.items():
            if key in DEFAULTS and isinstance(value, type(DEFAULTS[key])):
                data[key] = value


def save():
    # Factory startup (used by tests and troubleshooting) must not touch saved settings.
    if bpy.app.factory_startup or read_only:
        return
    target = path()
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        temporary = target + ".new"
        if os.path.exists(temporary):
            os.remove(temporary)
        # Readable by its owner only: it can hold the API key.
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
        os.replace(temporary, target)
    except OSError as ex:
        print("aratasi: could not save settings:", ex)


def put(key, value):
    if data.get(key) != value:
        data[key] = value
        save()


def is_simple():
    return data["interface"] == "SIMPLE"


# The assistant's column is a settings editor that offers none of these tabs: saved with the file.
_COLUMN_MARK = ("show_properties_render", "show_properties_scene", "show_properties_object")


def is_assistant_column(area):
    """Whether this is the assistant's own column, made by ``column.py``."""
    return area is not None and area.type == 'PROPERTIES' and not any(
        getattr(area.spaces.active, name) for name in _COLUMN_MARK)


def mark_assistant_column(space):
    for name in _COLUMN_MARK:
        setattr(space, name, False)


# The modes our tool rail and settings column are made for. Elsewhere, such as drawing with
# Grease Pencil or editing curves, the built-in tool settings are the ones that do the job.
OUR_MODES = frozenset({'OBJECT', 'EDIT_MESH', 'SCULPT', 'PAINT_TEXTURE', 'POSE'})


def column_fits(context):
    """Whether the right hand column shows our settings here."""
    # An application template, such as 2D Animation, brings its own set of tools.
    return is_simple() and context.mode in OUR_MODES and not context.preferences.app_template


def redraw():
    """Redraw every area, after something shown in several places has changed."""
    manager = bpy.context.window_manager
    if manager is None:
        return
    for window in manager.windows:
        for area in window.screen.areas:
            area.tag_redraw()
        # Top bar and status bar are global areas, not part of ``screen.areas``.
        window.workspace.status_text_set_internal(None)
    # The top bar is only repainted for certain events. Setting this preference to what
    # it already is sends one of them, without marking the preferences as changed.
    preferences = bpy.context.preferences
    dirty = preferences.is_dirty
    preferences.view.show_statusbar_memory = preferences.view.show_statusbar_memory
    preferences.is_dirty = dirty
