# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Pictures made small, for a program that only passes small ones on. Main thread only."""

import base64
import os

import bpy

# (longest side, quality), from the best down to the smallest still worth looking at.
_TRIES = ((640, 90), (640, 60), (512, 75), (512, 50), (400, 70), (400, 45), (320, 50), (256, 40))


def small_jpeg(png_base64, limit):
    """The picture as a JPEG of at most ``limit`` bytes, in base64, or an empty string."""
    source = os.path.join(bpy.app.tempdir, "assistant_small.png")
    target = os.path.join(bpy.app.tempdir, "assistant_small.jpg")
    try:
        with open(source, "wb") as handle:
            handle.write(base64.b64decode(png_base64))
        for side, quality in _TRIES:
            image = bpy.data.images.load(source, check_existing=False)
            try:
                width, height = image.size
                if not width or not height:
                    return ""
                if max(width, height) > side:
                    factor = side / max(width, height)
                    image.scale(max(1, round(width * factor)), max(1, round(height * factor)))
                image.file_format = 'JPEG'
                image.save(filepath=target, quality=quality)
            finally:
                bpy.data.images.remove(image)
            if os.path.getsize(target) <= limit:
                with open(target, "rb") as handle:
                    return base64.b64encode(handle.read()).decode("ascii")
        return ""
    except (OSError, RuntimeError, ValueError):
        return ""
    finally:
        for path in (source, target):
            if os.path.isfile(path):
                os.remove(path)
