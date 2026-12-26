# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Small dots of colour, so colours and materials are picked by sight, not only by name."""

import bpy.utils.previews

_previews = None
_SIZE = 32


def swatch(hex_code):
    """The icon number of a dot of this colour (``"#RRGGBB"``, as it looks on screen)."""
    global _previews
    if _previews is None:
        _previews = bpy.utils.previews.new()
    if hex_code not in _previews:
        color = [int(hex_code[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
        centre = (_SIZE - 1) / 2
        radius = _SIZE * 0.42
        pixels = []
        for y in range(_SIZE):
            for x in range(_SIZE):
                distance = ((x - centre) ** 2 + (y - centre) ** 2) ** 0.5
                # A light rim keeps dark colours visible on the dark interface.
                rim = min(max(distance - (radius - 2.0), 0.0), 1.0) * 0.35
                alpha = min(max(radius - distance + 0.5, 0.0), 1.0)
                # Colour is stored already scaled by how opaque the pixel is.
                pixels.extend((channel + (1.0 - channel) * rim) * alpha for channel in color)
                pixels.append(alpha)
        preview = _previews.new(hex_code)
        preview.icon_size = (_SIZE, _SIZE)
        preview.icon_pixels_float = pixels
    return _previews[hex_code].icon_id


def register():
    pass


def unregister():
    global _previews
    if _previews is not None:
        bpy.utils.previews.remove(_previews)
        _previews = None
