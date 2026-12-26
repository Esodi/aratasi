# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The health bar along the bottom: hardware, memory, time and anything wrong."""

import bpy

from . import doctor, hardware, hooks, quality


def _draw_hardware(layout, context):
    scene = context.scene
    name = hardware.gpu_label()
    on_gpu = hardware.gpu_enabled() and getattr(scene, "cycles", None) is not None and scene.cycles.device == 'GPU'
    if name and on_gpu:
        layout.label(text="{:s} ready".format(name), icon='CHECKMARK')
    elif name:
        layout.label(text="{:s} not in use".format(name), icon='INFO')
    else:
        layout.label(text="Rendering on the processor", icon='INFO')

    total = hardware.vram_gb() if name else 0
    used = hardware.vram_used_gb() if total else None
    if total and used is not None:
        row = layout.row()
        row.ui_units_x = 11
        row.progress(
            factor=min(used / total, 1.0), type='BAR',
            text="Graphics memory {:.1f} of {:.0f} GB".format(used, total))
    else:
        # Graphics memory is unknown here, show what the scene takes in RAM.
        memory = scene.statistics(context.view_layer).rpartition("Memory: ")[2].partition(" |")[0]
        layout.label(text="Memory " + memory)


def _draw_issues(layout):
    if not doctor.issues:
        layout.label(text="Nothing to fix", icon='CHECKMARK')
        return
    issue = doctor.issues[0]
    layout.label(text=issue.text, icon='ERROR')
    if issue.objects:
        layout.operator("aratasi.doctor_show", text="Show me").key = issue.key
    layout.operator("aratasi.doctor_fix", text=issue.fix_label, depress=True).key = issue.key
    if len(doctor.issues) > 1:
        layout.popover("ARATASI_PT_issues", text="{:d} more".format(len(doctor.issues) - 1))


def _status_bar(self, context, _original):
    layout = self.layout

    row = layout.row()
    row.alignment = 'LEFT'
    _draw_hardware(row, context)
    estimate = quality.time_text(quality.estimate(context.scene))
    if estimate:
        row.label(text="One picture: " + estimate)

    layout.separator_spacer()
    layout.template_input_status()
    layout.template_reports_banner()
    layout.template_running_jobs()
    layout.separator_spacer()

    row = layout.row()
    row.alignment = 'RIGHT'
    _draw_issues(row)


class ARATASI_PT_issues(bpy.types.Panel):
    bl_label = "Other things to fix"
    bl_space_type = 'TOPBAR'
    bl_region_type = 'HEADER'
    bl_ui_units_x = 22

    def draw(self, _context):
        col = self.layout.column()
        for issue in doctor.issues[1:]:
            col.label(text=issue.text, icon='ERROR')
            row = col.row()
            if issue.objects:
                row.operator("aratasi.doctor_show", text="Show me").key = issue.key
            row.operator("aratasi.doctor_fix", text=issue.fix_label).key = issue.key


classes = (ARATASI_PT_issues,)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    hooks.override_draw("STATUSBAR_HT_header", _status_bar)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
