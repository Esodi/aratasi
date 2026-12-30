# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
How large something may become on this computer, right now.

Fixed limits are wrong for everybody: too small for a workstation, and too large for a laptop with a browser open. So they follow the
memory that is free. Measured: a point of a shape takes about 350 bytes once it was looked at, and 600 for a moment while it is made.
"""

import math

import numpy

from .. import hardware
from .base import ToolError, one_line

_EACH = 600  # Bytes for one point, at the worst moment.
_SHARE = 0.5  # Of what is free. The rest is for undo, for pictures and for other programs.
_REBUILT = 4_000_000  # Points of a skin that is made anew: more say nothing about any form, and each later step takes long.
_LEAST, _MOST = 1_000_000, 24_000_000  # Beyond the most every step takes too long, whatever there is of memory.


def points():
    """How many points one shape may have."""
    return int(min(max(hardware.free_bytes() * _SHARE / _EACH, _LEAST), _MOST))


def side():
    """Pixels along a side of the largest picture that is made for paint."""
    return 8192 if hardware.free_bytes() > 4e9 and not 0 < hardware.vram_gb() < 3.5 else 4096


def told(count):
    """A number of points in words, with the reason."""
    return "{:.3g} million points, which is what the free memory of this computer allows now".format(count / 1e6)


def _area(mesh):
    areas = numpy.empty(len(mesh.polygons), numpy.float32)
    mesh.polygons.foreach_get("area", areas)
    return float(areas.sum())


def finest(obj):
    """The smallest cells something can be rebuilt with here, and cells that suit its size, in its own measure."""
    most = min(points(), _REBUILT)
    extent = max((max(c[i] for c in obj.bound_box) - min(c[i] for c in obj.bound_box) for i in range(3)), default=0.0)
    least = math.sqrt(1.5 * _area(obj.data) / most) if obj.type == 'MESH' else 0.0
    return least, max(extent / 200, least)


def after_modifiers(obj):
    """A rough count of the points that the modifiers of a mesh turn it into. Nothing is worked out for it: that alone may fill the memory."""
    if obj.type != 'MESH':
        return 0
    count = len(obj.data.vertices)
    for modifier in obj.modifiers:
        if modifier.type == 'ARRAY' and modifier.fit_type == 'FIXED_COUNT':
            count *= modifier.count
        elif modifier.type == 'SUBSURF':
            count *= 4 ** max(modifier.levels, modifier.render_levels)
        elif modifier.type == 'MIRROR':
            count *= 2 ** sum(modifier.use_axis)
        elif modifier.type == 'REMESH':
            if modifier.mode == 'VOXEL':
                count = 1.5 * _area(obj.data) / max(modifier.voxel_size, 1e-9) ** 2
            else:
                count = 4 * (2 ** modifier.octree_depth * modifier.scale) ** 2
        elif modifier.type == 'SCREW':
            count *= max(modifier.steps, modifier.render_steps) * max(modifier.iterations, 1)
    return int(count)


def check(obj, times=1):
    """Refuse what the modifiers of an object would make of it if it does not fit, with what would."""
    count, most = after_modifiers(obj) * times, points()
    fine = next((m for m in obj.modifiers if m.type == 'REMESH' and m.mode == 'VOXEL'), None) if obj.type == 'MESH' else None
    if fine is not None and count > min(most, _REBUILT):
        least, good = finest(obj)
        raise ToolError("voxel_size {:.3g} would make about {:.3g} million points of {:s}, more than this computer can work with. The finest here is "
                        "{:.2g}; {:.2g} shows every form of something this size".format(fine.voxel_size, count / 1e6, one_line(obj.name), least * 1.02, good))
    if count > most:
        raise ToolError("that would make about {:.3g} million points of {:s}, and it can be {:s}; use fewer copies or levels. Many copies that "
                        "cost next to nothing are made with repeat".format(count / 1e6, one_line(obj.name), told(most)))
