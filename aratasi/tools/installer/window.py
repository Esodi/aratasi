# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Run inside an installed aratasi with its window open: "--python window.py -- <picture.png>". The studio must be drawn."""

import os
import shutil
import subprocess
import sys
import traceback

import bpy
import gpu
import numpy

picture = sys.argv[sys.argv.index("--") + 1]


def look():
    try:
        print("graphics:", gpu.platform.backend_type_get(), gpu.platform.renderer_get(), gpu.platform.version_get())
        window = bpy.context.window_manager.windows[0]
        with bpy.context.temp_override(window=window):
            bpy.ops.screen.screenshot(filepath=picture)
        image = bpy.data.images.load(picture)
        width, height = image.size
        pixels = numpy.empty(width * height * 4, dtype=numpy.float32)
        image.pixels.foreach_get(pixels)
        colours = len(numpy.unique((pixels.reshape(-1, 4)[:, :3] * 31).astype(numpy.uint8), axis=0))
        print("window of {:d} by {:d} with {:d} colours".format(width, height, colours))
        assert width > 600 and height > 400 and colours > 20, "the window is empty"
        if shutil.which("xwininfo"):  # The menu entry finds its window by this name.
            names = subprocess.run(["xwininfo", "-root", "-tree"], capture_output=True, text=True, check=True).stdout
            print("\n".join(line.strip() for line in names.splitlines() if "aratasi" in line.lower()))
            assert '"Aratasi")' in names, "the window has another class than the menu entry says"
        print("window drawn", flush=True)
    except Exception:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    bpy.ops.wm.quit_blender()


bpy.app.timers.register(look, first_interval=8.0)
