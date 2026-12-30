# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Run inside an installed aratasi with its window open: "--python window.py -- <name for the pictures>".

The first page must be drawn. On Linux a real mouse then goes on into the studio (needs xwd, xwininfo and xdotool).
"""

import os
import struct
import subprocess
import sys
import traceback

import bpy
import gpu
import numpy

name = sys.argv[sys.argv.index("--") + 1]
linux = sys.platform.startswith("linux")


def window():
    return bpy.context.window_manager.windows[0]


def screen():
    """What the X server shows. The program's own screenshot stays black with a graphics driver in software, Blender's too."""
    data = subprocess.run(["xwd", "-root", "-silent"], capture_output=True, check=True).stdout
    header = struct.unpack(">25I", data[:100])
    size, width, height, bits, line, entries = header[0], header[4], header[5], header[11], header[12], header[19]
    assert bits == 32 and header[7] == 0, "a kind of picture this cannot read"
    rows = numpy.frombuffer(data, numpy.uint8, line * height, size + entries * 12).reshape(height, line)
    return rows[::-1, :width * 4].reshape(height, width, 4)[:, :, 2::-1]


def look(what):
    path = "{:s}_{:s}.png".format(name, what)
    if linux:
        seen = screen()
        height, width = seen.shape[:2]
        image = bpy.data.images.new(what, width, height)
        pixels = numpy.ones((height, width, 4), numpy.float32)
        pixels[:, :, :3] = seen / 255.0
        image.pixels.foreach_set(pixels.ravel())
        image.filepath_raw, image.file_format = path, 'PNG'
        image.save()
    else:
        with bpy.context.temp_override(window=window()):
            bpy.ops.screen.screenshot(filepath=path)
        image = bpy.data.images.load(path)
        width, height = image.size
        pixels = numpy.empty(width * height * 4, numpy.float32)
        image.pixels.foreach_get(pixels)
    bpy.data.images.remove(image)
    colours = len(numpy.unique((pixels.reshape(-1, 4)[:, :3] * 31).astype(numpy.uint8), axis=0))
    print("{:s}: {:d} by {:d} with {:d} colours".format(what, width, height, colours), flush=True)
    assert width > 600 and height > 400 and colours > 20, "the window is empty"


def press(control):
    from ui_aratasi.studio import shell
    from ui_aratasi.studio.ui import io
    zone = io.zone(control)
    assert zone is not None, "{:s} is not there, only {:s}".format(control, ", ".join(z.id for z in io.zones))
    region = next(r for r in shell.view_area(window()).regions if r.type == 'WINDOW')
    x, y, w, h = zone.box
    x, y = int(region.x + x + w / 2), int(window().height - (region.y + y + h / 2))
    for command in (("mousemove", str(x - 9), str(y)), ("mousemove", str(x), str(y)), ("sleep", "0.3", "mousedown", "1", "sleep", "0.1", "mouseup", "1")):
        subprocess.run(["xdotool", *command], check=True)


def steps():
    print("graphics:", gpu.platform.backend_type_get(), gpu.platform.renderer_get(), gpu.platform.version_get())
    look("first-page")
    if linux:
        names = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True, check=True).stdout
        print("\n".join(line.strip() for line in names.splitlines() if "aratasi" in line.lower()))
        assert '"Aratasi")' in names, "the window has another class than the menu entry says"

        from ui_aratasi import state
        from ui_aratasi.studio import home
        press("choice.SIMPLE.use")
        yield 3.0
        assert state.data["interface_chosen"], "the mouse did not reach the button"
        press("home.empty")
        yield 6.0
        assert not home.shown(), "the first page is still there"
        look("studio")
    print("window drawn", flush=True)


def go_on(running=steps()):
    try:
        return next(running)
    except StopIteration:
        bpy.context.preferences.view.use_save_prompt = False
        bpy.ops.wm.quit_blender()
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)


bpy.app.timers.register(go_on, first_interval=8.0, persistent=True)
