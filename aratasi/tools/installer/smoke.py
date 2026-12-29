# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run inside an installed aratasi: it must be aratasi, keep settings of its own and render."""

import sys

import bpy

settings = bpy.utils.resource_path('USER')
print("settings folder:", settings)
assert "aratasi" in settings.lower(), settings
assert "ui_aratasi" in sys.modules, "the aratasi screens did not load"
assert "aratasi_words" in sys.modules, "the word replacements did not load"
assert "Aratasi" in bpy.ops.wm.quit_blender.get_rna_type().name

scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.samples = 4
scene.render.resolution_x = scene.render.resolution_y = 64
bpy.ops.render.render()
print("test render finished")
