# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
How large something may become on this computer, right now.

Fixed limits are wrong for everybody: too small for a workstation, and too large for a laptop with a browser open. So they follow the
memory that is free. Measured: a point of a shape takes about 350 bytes once it was looked at, and 600 for a moment while it is made.
"""

from .. import hardware

_EACH = 600  # Bytes for one point, at the worst moment.
_SHARE = 0.5  # Of what is free. The rest is for undo, for pictures and for other programs.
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
