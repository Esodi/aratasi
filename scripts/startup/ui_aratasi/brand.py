# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Version, colours, typeface and logo."""

import os
import re

import bpy
import bpy.utils.previews

from .materials import hex_color

# Of aratasi itself; bpy.app.version is that of the core it is built on. Changed by aratasi/tools/version.py, in all places at once.
VERSION = "1.1.2"
STUDIO = "With AI Studio"  # What the layout is called in which one scene fills the window. The other one is "Classic".
COMPANY = "Xplosion Studio"  # Who makes aratasi. What it is built on keeps its own authors: see About.

SUMI = "#111619"  # Ink: the darkest surfaces and text on green.
PANEL = "#161D21"
RAISED = "#222C31"
LINE = "#2C383E"
VIEW = "#1D262A"
GRID = "#2D383E"
WASHI = "#F3F1EA"  # Paper: text.
MUTED = "#A9B4B0"
MOEGI = "#B5E550"  # Sprout green: selection and the main action.
ACTIVE = "#D6F59A"
AMBER = "#F2B84B"  # Something needs attention.
BENI = "#FF5A6E"  # Errors.

# Raise when the colours change, so existing installations get them once.
THEME_VERSION = 3

_ASSETS = os.path.join(os.path.dirname(__file__), "assets")
FONT = os.path.join(_ASSETS, "AtkinsonHyperlegibleNext.ttf")
# Only in a copy whose scripts are newer than its program: which state of the source they are.
_CODE = os.path.join(os.path.dirname(__file__), "build_code.txt")

_previews = None

# Blender's default accent and selection colours, by their sRGB value.
_REPLACE = {
    "4772B3": MOEGI,  # Selected buttons and fields.
    "71A8FF": MOEGI,  # Text cursors.
    "ED5700": MOEGI,  # Selected objects.
    "FF8500": MOEGI,  # Selected points, edges and faces.
    "FF8C00": MOEGI,
    "FFA028": ACTIVE,  # The active object.
    "FFAF23": ACTIVE,
}


BAR = "#2C6B4F"


def build_codes():
    """
    Which state of the source this copy is, for the scripts and for the program. Two copies of one version need not be the same.
    Empty where it is not known.
    """
    program = bpy.app.build_hash.decode("ascii", "replace")[:8] if os.path.basename(bpy.app.binary_path).lower().startswith("aratasi") else ""
    if not re.fullmatch(r"[0-9a-f]{8}", program):
        program = ""  # Another program that runs these scripts, or a build that does not know.
    try:
        with open(_CODE, encoding="ascii") as handle:
            scripts = handle.read(40).strip()
    except (OSError, ValueError):
        scripts = ""
    return (scripts if re.fullmatch(r"[0-9a-f]{8}\+?", scripts) else program), program


def full_version():
    """The version with the build, as it is told in About and in reports."""
    scripts, program = build_codes()
    text = VERSION + (", build {:s}".format(scripts) if scripts else "")
    return text + (" (program {:s})".format(program) if program and program != scripts else "")


def _rgb(text):
    text = text.lstrip("#")
    return [int(text[i:i + 2], 16) / 255 for i in (0, 2, 4)]


def _tinted(rgb):
    """Shift neutral greys towards the brand: cool in the darks, warm paper in the lights."""
    value = sum(rgb) / 3
    if value < 0.5:
        return [value * 0.88, value * 1.03, value * 1.12]
    return [min(value * 1.01, 1.0), value * 1.005, value * 0.975]


def _recolor(struct, depth=0):
    for prop in struct.bl_rna.properties:
        name = prop.identifier
        if name == "rna_type":
            continue
        if prop.type == 'POINTER':
            child = getattr(struct, name)
            if child is not None and depth < 4:
                _recolor(child, depth + 1)
            continue
        if prop.type != 'FLOAT' or prop.subtype not in {'COLOR', 'COLOR_GAMMA'} or prop.is_readonly:
            continue
        value = list(getattr(struct, name))
        if len(value) < 3:
            continue
        rgb = value[:3]
        key = "".join("{:02X}".format(int(c * 255 + 0.5)) for c in rgb)
        if key in _REPLACE:
            value[:3] = _rgb(_REPLACE[key])
        elif max(rgb) - min(rgb) < 0.012 and 0.02 < max(rgb) < 0.98:
            value[:3] = _tinted(rgb)
        else:
            continue
        setattr(struct, name, value)


def _put(struct, path, color):
    """Set one theme colour if this version still has it, keeping its transparency."""
    *parents, name = path.split(".")
    for part in parents:
        struct = getattr(struct, part, None)
        if struct is None:
            return
    value = getattr(struct, name, None)
    if value is None:
        return
    new = _rgb(color)
    if len(value) == 4:
        new.append(value[3])
    setattr(struct, name, new)


def apply_theme():
    preferences = bpy.context.preferences
    theme = preferences.themes[0]
    _recolor(theme)

    interface = theme.user_interface
    # Green buttons need dark text and icons. Not the backgrounds of pop-ups and
    # tooltips: their titles are drawn with this colour on a dark panel.
    for name in dir(interface):
        widget = getattr(interface, name)
        # A ticked box's label is beside the box, on the panel, not on the green.
        if name in {"wcol_menu_back", "wcol_tooltip", "wcol_progress", "wcol_option"}:
            continue
        if not name.startswith("wcol_") or not hasattr(widget, "inner_sel") or not hasattr(widget, "text_sel"):
            continue
        if "".join("{:02X}".format(int(c * 255 + 0.5)) for c in widget.inner_sel[:3]) == MOEGI[1:]:
            widget.text_sel = _rgb(SUMI)

    for path, color in (
            ("user_interface.wcol_option.text_sel", WASHI),
            ("user_interface.wcol_option.item", SUMI),  # The tick itself.
            ("view_3d.space.gradients.high_gradient", VIEW),
            ("view_3d.space.gradients.gradient", VIEW),
            ("view_3d.grid", GRID),
            ("topbar.space.header", SUMI),
            ("topbar.space.back", SUMI),
            ("statusbar.space.header", SUMI),
            ("statusbar.space.back", SUMI),
            ("properties.space.back", PANEL),
            ("properties.space.header", PANEL),
            ("outliner.space.back", PANEL),
            ("outliner.space.header", PANEL),
            ("view_3d.space.header", PANEL),
            # Light text runs across the filled and the empty part of progress bars.
            ("user_interface.wcol_progress.item", BAR),
    ):
        _put(theme, path, color)
    preferences.is_dirty = True


def theme_is_upstream_default():
    color = bpy.context.preferences.themes[0].user_interface.wcol_regular.inner_sel
    return "".join("{:02X}".format(int(c * 255 + 0.5)) for c in color[:3]) == "4772B3"


def apply_font():
    view = bpy.context.preferences.view
    if not view.font_path_ui and os.path.exists(FONT):
        view.font_path_ui = FONT


def logo_icon():
    """Icon identifier of the logo, for ``layout.operator(..., icon_value=)``."""
    if _previews is None or "mark" not in _previews:
        return 0
    return _previews["mark"].icon_id


def color(name):
    """Linear RGBA of one of the brand colours above."""
    return hex_color(globals()[name])


def register():
    global _previews
    _previews = bpy.utils.previews.new()
    path = os.path.join(_ASSETS, "mark.png")
    if os.path.exists(path):
        _previews.load("mark", path, 'IMAGE')


def unregister():
    global _previews
    if _previews is not None:
        bpy.utils.previews.remove(_previews)
        _previews = None
