# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
A human figure to begin from, at anatomical measures: an adult standing with the arms a little away
from the body, facing -Y, as one closed skin with eyes.

The body is described by simple forms (bones, muscles, features of the face) that melt into each
other. The skin is found as their common surface, coarse over the body and fine at the face, hands
and feet. The landmarks tell where everything is, for whoever goes on from there.

Lengths are in metres for a height of 1.75 m, for the figure's left side (+X), and are scaled.
"""

import math

import bpy
import numpy as np
from mathutils import Vector

from . import details
from .base import ToolError, one_line

LANDMARKS = "aratasi_landmarks"


class _Form:
    """A tapered bar from ``a`` to ``b``, or an egg if ``b`` is None. ``soft`` is how far it melts into the rest."""
    __slots__ = ("a", "b", "ra", "rb", "soft", "cut", "turn", "low", "high")

    def __init__(self, a, b, ra, rb, soft, cut, turn):
        self.a = np.array(a, dtype=np.float32)
        self.b = None if b is None else np.array(b, dtype=np.float32)
        self.ra, self.rb, self.soft, self.cut = ra, rb, soft, cut
        self.turn = None if turn is None else turn.astype(np.float32)
        reach = soft + (max(ra, rb) if b is not None else max(ra))
        ends = [self.a] if b is None else [self.a, self.b]
        self.low, self.high = np.min(ends, axis=0) - reach, np.max(ends, axis=0) + reach

    def distance(self, points):
        p = points - self.a
        if self.b is not None:
            line = self.b - self.a
            along = np.clip(p @ line / max(line @ line, 1e-12), 0, 1)
            return np.linalg.norm(p - along[:, None] * line, axis=1) - (self.ra + (self.rb - self.ra) * along)
        if self.turn is not None:
            p = p @ self.turn
        radii = np.array(self.ra, dtype=np.float32)
        near = np.linalg.norm(p / radii, axis=1)
        slope = np.linalg.norm(p / (radii * radii), axis=1)
        return np.where(near < 1e-6, -radii.min(), near * (near - 1) / np.maximum(slope, 1e-9))


def _turned(x=0.0, y=0.0, z=0.0):
    from mathutils import Euler
    return np.array(Euler((math.radians(x), math.radians(y), math.radians(z))).to_matrix())


class Figure:
    def __init__(self, kind, build):
        self.forms = []
        self._corners = None
        self.marks = {}
        self.woman = kind == 'WOMAN'
        self.muscle = {'SLIM': 0.88, 'AVERAGE': 1.0, 'MUSCULAR': 1.17, 'HEAVY': 1.08}[build] * (0.92 if self.woman else 1.0)
        self.fat = {'SLIM': 0.93, 'AVERAGE': 1.0, 'MUSCULAR': 0.98, 'HEAVY': 1.28}[build]
        self._torso()
        self._arms()
        self._legs()
        self._head()

    def egg(self, at, radii, soft=0.02, *, cut=False, turn=None, both=False):
        self._add(at, None, radii, None, soft, cut, turn, both)

    def bar(self, a, b, ra, rb, soft=0.02, *, cut=False, both=False):
        self._add(a, b, ra, rb, soft, cut, None, both)

    def _add(self, a, b, ra, rb, soft, cut, turn, both):
        self.forms.append(_Form(a, b, ra, rb, soft, cut, turn))
        if both:
            other = None
            if turn is not None:
                flip = np.diag([-1.0, 1.0, 1.0])
                other = flip @ turn @ flip
            self.forms.append(_Form((-a[0], *a[1:]), None if b is None else (-b[0], *b[1:]), ra, rb, soft, cut, other))

    def _torso(self):
        m, f, w = self.muscle, self.fat, self.woman
        wide = 0.9 if w else 1.0
        hips = 1.07 if w else 1.0
        self.egg((0, 0.005, 0.95), (0.146 * hips * f ** 0.6, 0.1 * f, 0.125), 0.04)
        self.egg((0.078 * hips, 0.058, 0.905), (0.083 * f ** 0.5, 0.078 * f ** 0.5, 0.088), 0.035, both=True)
        self.egg((0, -0.004, 1.075), ((0.128 if w else 0.142) * f, 0.096 * f ** 1.3, 0.15), 0.06)
        self.egg((0, 0.004, 1.27), (0.153 * wide * f ** 0.6, 0.108 * f ** 0.6, 0.185), 0.06)
        self.egg((0.085, 0.002, 1.02), (0.064 * f, 0.08 * f, 0.14), 0.035, both=True)
        self.egg((0, 0.005, 1.4), (0.135 * wide, 0.075, 0.07), 0.05)
        if w:
            self.egg((0.06, -0.07, 1.295), (0.07 * f ** 0.4, 0.045 * f ** 0.4, 0.062), 0.06, both=True)
        self.egg((0.075 * wide, -0.06, 1.345), (0.086 * wide, 0.034 * m ** 2, 0.06), 0.04, both=True, turn=_turned(y=14))
        for z in (1.20, 1.145, 1.09) if m > 1.05 and f < 1.05 else ():  # The straight muscle of the belly.
            self.egg((0.03, -0.09 * f ** 1.4, z), (0.03, 0.013 * m ** 2, 0.031), 0.034, both=True)
        self.egg((0.088 * wide, 0.05, 1.29), (0.082 * m * wide, 0.05 * m, 0.14), 0.035, both=True)  # Back.
        self.egg((0.085 * wide, 0.082, 1.375), (0.05, 0.022, 0.065), 0.025, both=True, turn=_turned(y=-10))  # Shoulder blade.
        self.bar((0, 0.115 * f ** 0.4, 1.36), (0, 0.108 * f ** 0.6, 1.02), 0.006, 0.006, 0.03, cut=True)  # Furrow of the spine.
        self.bar((0.014, 0.05, 1.56), (0.062 * wide, 0.028, 1.478), 0.018 * m, 0.024 * m, 0.03, both=True)  # From the neck to the shoulder.
        self.bar((0.062 * wide, 0.028, 1.478), (0.16 * wide, 0.012, 1.452), 0.024 * m, 0.031 * m, 0.04, both=True)
        self.bar((0.018, -0.058, 1.446), (0.165 * wide, -0.012, 1.468), 0.006, 0.006, 0.022, both=True)  # Collarbone.
        self.bar((0, 0.022, 1.45), (0, 0.006, 1.575), 0.054 * (0.86 if w else m ** 0.6), 0.049 * (0.86 if w else m ** 0.4) * f ** 0.5, 0.03)
        self.bar((0.011, -0.046, 1.452), (0.047 * wide, 0.016, 1.585), 0.0085, 0.0095, 0.018, both=True)
        if not w:
            self.egg((0, -0.0385, 1.5), (0.0085, 0.0095, 0.014), 0.016)
        self.marks.update({"navel": (0, -0.1 * f ** 1.3, 1.06), "chest": (0, -0.103, 1.32), "neck front": (0, -0.05, 1.5)})
        self.egg((0, -0.108 * f ** 1.35, 1.062), (0.005, 0.01, 0.007), 0.008, cut=True)

    def _arms(self):
        m, wide = self.muscle, 0.9 if self.woman else 1.0
        thin = 0.88 if self.woman else 1.0
        shoulder = np.array((0.178 * wide, 0.008, 1.425))
        elbow = shoulder + 0.295 * np.array((math.sin(math.radians(32)), 0.02, -math.cos(math.radians(32))))
        wrist = elbow + 0.25 * np.array((math.sin(math.radians(27)), -0.12, -math.cos(math.radians(27))))
        self.egg(shoulder + (0.012, 0, -0.012), (0.052 * m, 0.054 * m, 0.062 * m), 0.045, both=True)
        self.bar(shoulder, elbow, 0.045 * thin * m, 0.034 * thin, 0.03, both=True)
        middle = (shoulder + elbow) / 2
        lean = _turned(y=-32)
        self.egg(middle + (0.006, -0.02, -0.01), (0.031 * m, 0.031 * m, 0.082), 0.02, both=True, turn=lean)
        self.egg(middle + (0.002, 0.022, 0.012), (0.033 * m, 0.029 * m, 0.09), 0.02, both=True, turn=lean)
        self.egg(elbow + (0.0, 0.017, 0.0), (0.016, 0.015, 0.019), 0.025, both=True)
        self.bar(elbow, wrist, 0.035 * thin * m ** 0.7, 0.0235 * thin, 0.006, both=True)
        self.egg(elbow + (wrist - elbow) * 0.27 + (0.005, -0.004, 0), (0.037 * thin * m, 0.036 * thin * m, 0.078), 0.02, both=True, turn=_turned(y=-27))
        self.egg(wrist + (0.006, 0.0, 0.004), (0.021 * thin, 0.028 * thin, 0.022), 0.012, both=True, turn=_turned(y=-25))

        # The hand hangs with its palm to the thigh: long along ``down``, wide along ``fore``, thin along ``out``.
        down = np.array((math.sin(math.radians(20)), -0.07, -math.cos(math.radians(20))))
        down /= np.linalg.norm(down)
        fore = np.array((0, -1.0, 0)) - down * -down[1]
        fore /= np.linalg.norm(fore)
        out = np.cross(fore, down)
        out = out if out[0] > 0 else -out
        size = 0.93 if self.woman else 1.0

        def at(along, front, away):
            return wrist + size * (along * down + front * fore + away * out)
        for front, long in ((0.029, 0.088), (0.0095, 0.091), (-0.01, 0.087), (-0.028, 0.079)):
            self.bar(at(0.018, front * 0.72, 0), at(long, front, 0.002), 0.0135 * size, 0.0105 * size, 0.012, both=True)
        self.egg(at(0.045, 0.022, -0.009), (0.013, 0.014, 0.026), 0.012, both=True)
        fingers = {}
        for name, front, start, parts in (
                ("index", 0.0315, 0.09, (0.040, 0.024, 0.019)), ("middle", 0.0102, 0.093, (0.044, 0.028, 0.020)),
                ("ring", -0.0112, 0.089, (0.040, 0.026, 0.020)), ("little", -0.0315, 0.081, (0.032, 0.019, 0.018))):
            here, bend = at(start - 0.006, front, 0.002), 0.0
            thick = (0.0088 if name != "little" else 0.0075) * size
            for part in parts:
                bend += 11
                step = math.cos(math.radians(bend)) * down - math.sin(math.radians(bend)) * out + 0.035 * front / 0.03 * fore
                there = here + step * part * size
                self.bar(here, there, thick, thick * 0.92, 0.0035, both=True)
                self.egg(there, (thick * 1.0,) * 3, 0.003, both=True)
                here, thick = there, thick * 0.92
            fingers[name] = here
        thumb = [at(0.016, 0.02, -0.006), at(0.047, 0.043, -0.014), at(0.077, 0.055, -0.018), at(0.102, 0.06, -0.022)]
        for a, b, ra, rb in zip(thumb, thumb[1:], (0.014, 0.0112, 0.0102), (0.0115, 0.0102, 0.0085)):
            self.bar(a, b, ra * size, rb * size, 0.007, both=True)
        self.marks.update({"shoulder": shoulder, "elbow": elbow, "wrist": wrist, "tip of the middle finger": fingers["middle"],
                           "tip of the thumb": thumb[-1]})

    def _legs(self):
        m, f, w = self.muscle, self.fat, self.woman
        hip, knee, ankle = (0.088, 0.0, 0.9), (0.096, 0.0, 0.49), (0.1, 0.022, 0.085)
        self.bar(hip, knee, 0.087 * f ** 0.6 * (1.03 if w else 1), 0.0475, 0.035, both=True)
        self.egg((0.104, -0.03, 0.72), (0.052 * m, 0.05 * m, 0.16), 0.03, both=True)
        self.egg((0.092, 0.036, 0.7), (0.05 * m, 0.045 * m, 0.15), 0.03, both=True)
        self.egg((0.074, -0.022, 0.565), (0.025 * m, 0.025 * m, 0.05), 0.035, both=True)
        self.egg((0.097, -0.038, 0.492), (0.025, 0.016, 0.029), 0.024, both=True)
        self.bar(knee, ankle, 0.0475, 0.029, 0.006, both=True)
        self.bar((0.1, 0.04, 0.12), (0.101, 0.042, 0.045), 0.02, 0.024, 0.025, both=True)
        self.egg((0.115, 0.04, 0.365), (0.032 * m, 0.036 * m, 0.095), 0.02, both=True)
        self.egg((0.083, 0.043, 0.35), (0.033 * m, 0.038 * m, 0.1), 0.02, both=True)
        self.bar((0.099, 0.05, 0.2), (0.1, 0.053, 0.06), 0.011, 0.01, 0.022, both=True)  # Heel tendon.
        self.egg((0.124, 0.026, 0.078), (0.011, 0.013, 0.016), 0.018, both=True)
        self.egg((0.077, 0.012, 0.088), (0.011, 0.013, 0.016), 0.018, both=True)
        self.egg((0.101, 0.046, 0.033), (0.031, 0.037, 0.035), 0.02, both=True)
        self.bar((0.1, 0.015, 0.07), (0.106, -0.095, 0.03), 0.033, 0.024, 0.025, both=True)
        self.bar((0.113, 0.03, 0.02), (0.125, -0.1, 0.018), 0.022, 0.02, 0.02, both=True)
        self.egg((0.108, -0.112, 0.021), (0.043, 0.032, 0.02), 0.018, both=True)
        for x, y, long, thick in ((0.084, -0.13, 0.044, 0.0135), (0.102, -0.135, 0.038, 0.0095), (0.1165, -0.131, 0.034, 0.009),
                                  (0.130, -0.124, 0.03, 0.0085), (0.1425, -0.113, 0.026, 0.008)):
            self.bar((x, y, 0.017), (x + 0.1 * (x - 0.1), y - long, thick * 0.95), thick, thick * 0.95, 0.005, both=True)
        self.marks.update({"knee": (0.097, -0.055, 0.49), "ankle": ankle, "tip of the big toe": (0.082, -0.187, 0.012)})

    def _head(self):
        w = self.woman
        f = self.fat
        full_ = max(f - 1, -0.1)  # Heavy people have fuller cheeks and chins.
        # Skull.
        self.egg((0, 0.016, 1.659), (0.0755, 0.091, 0.0885), 0.02)
        self.egg((0, -0.034, 1.682), (0.0615, 0.0505, 0.0515), 0.025)
        self.egg((0, -0.03, 1.606), ((0.051 if w else 0.0545), 0.053, 0.062), 0.022)
        # Jaw: the corner below the ear, along to the chin.
        side = 0.0345 if w else 0.0390
        corner = (side, -0.010, 1.560 if w else 1.557)
        self.bar((side + 0.005, 0.0, 1.592), corner, 0.0095, 0.0095, 0.02, both=True)
        self.bar(corner, (0.010 if w else 0.0155, -0.0735, 1.5355), 0.0095, 0.0105, 0.02, both=True)
        self.egg((0, -0.0775, 1.5365), (0.0120 if w else 0.0165, 0.012, 0.0125), 0.02)
        self.egg((0, -0.036, 1.5475), (side - 0.004, 0.038, 0.014 + 0.02 * full_), 0.025)  # Floor of the mouth.
        self.egg((side - 0.004, -0.028, 1.583), (0.0145, 0.028, 0.026), 0.022, both=True)  # Chewing muscle.
        # Cheekbone and cheek.
        self.egg((0.0465 if w else 0.048, -0.0505, 1.6165), (0.0165, 0.0185, 0.0105), 0.02, both=True, turn=_turned(z=32))
        self.egg((0.0325, -0.0625, 1.594), (0.0205 + 0.03 * full_, 0.0185 + 0.02 * full_, 0.0235 + 0.02 * full_), 0.024, both=True)
        self.egg((0, -0.0745, 1.578), (0.0275, 0.0185, 0.0235), 0.018)  # The teeth behind the lips.
        # Brow.
        ridge = 0.004 if w else 0.0052
        ahead = 0.0032 if w else 0.0012
        self.bar((0.0105, -0.0815 + ahead, 1.6645), (0.029, -0.0785 + ahead, 1.6695), ridge * 0.9, ridge, 0.02, both=True)
        self.bar((0.029, -0.0785 + ahead, 1.6695), (0.0480, -0.0600, 1.6650), ridge, ridge * 0.9, 0.02, both=True)

        # Eyes: a hollow, then lids round the ball, then the opening between them.
        eye, ball = np.array((0.032, -0.0685, 1.6415)), 0.0125
        self.egg(eye + (0.0, -0.021, 0.0025), (0.0195, 0.0115, 0.0105), 0.014, cut=True, both=True)
        self.egg(eye, (ball + 0.0018,) * 3, 0.006, both=True)
        fold = [eye + at for at in ((-0.0125, -0.0092, 0.0066), (-0.004, -0.0120, 0.0098), (0.0055, -0.0113, 0.0100), (0.0142, -0.0060, 0.0068))]
        for one, two in zip(fold, fold[1:]):
            self.bar(one, two, 0.0007, 0.0007, 0.0035, cut=True, both=True)  # Fold of the lid.
        tilt = 0.0008 if w else 0.0
        inner, outer = eye + (-0.0138, -0.0088, -0.0016), eye + (0.0132, -0.0066, 0.0012 + tilt)
        one, two = eye + (-0.0060, -0.0145, -0.0004), eye + (0.0066, -0.0145, 0.0002)
        self.bar(inner, one, 0.0019, 0.0047, 0.0012, cut=True, both=True)
        self.bar(one, two, 0.0047, 0.0046, 0.0012, cut=True, both=True)
        self.egg(eye + (0.0004, -0.0145, -0.0004), (0.0062, 0.006, 0.0052), 0.0016, cut=True, both=True)
        self.bar(two, outer, 0.0046, 0.0018, 0.0012, cut=True, both=True)
        self.egg(eye + (-0.0126, -0.0072, -0.0018), (0.0026, 0.0022, 0.0019), 0.001, both=True)  # Inner corner.
        self.eye, self.ball = eye, ball

        # Nose: the bridge, its sides that run into the cheeks, the tip and the wings.
        s = 0.9 if w else 1.0
        up = 0.0015 if w else 0.0
        self.egg((0, -0.0785, 1.619), (0.0125 * s, 0.0145, 0.026), 0.012)
        self.bar((0, -0.0790 + up * 0.5, 1.654), (0, -0.0912 + up, 1.6315), 0.0052 * s, 0.0058 * s, 0.009)
        self.bar((0, -0.0915 + up, 1.6315), (0, -0.1035 + up, 1.6095 + up), 0.0058 * s, 0.0072 * s, 0.007)
        self.egg((0, -0.1055 + up, 1.6068 + up), (0.0082 * s, 0.0082, 0.0074), 0.006)
        self.egg((0.0104 * s, -0.0930, 1.6030), (0.0054 * s, 0.0100, 0.0062), 0.009, both=True)
        self.bar((0.0058 * s, -0.1012, 1.5945), (0.0066 * s, -0.0945, 1.6035), 0.0031, 0.0026, 0.0018, cut=True, both=True)
        self.bar((0, -0.0985, 1.5975), (0, -0.0915, 1.5955), 0.0024, 0.003, 0.004)  # Between the nostrils.
        self.bar((0, -0.0985, 1.5935), (0, -0.0985, 1.5852), 0.0014, 0.0022, 0.004, cut=True)  # Groove above the lip.

        # Lips.
        full = 1.18 if w else 1.0
        self.bar((0.0036, -0.0915, 1.5785), (0.0135, -0.0882, 1.5776), 0.0040 * full, 0.0036 * full, 0.005, both=True)
        self.bar((0.0135, -0.0882, 1.5776), (0.0248, -0.0792, 1.5735), 0.0036 * full, 0.0011, 0.004, both=True)
        self.bar((-0.0065, -0.0900, 1.5667), (0.0065, -0.0900, 1.5667), 0.0051 * full, 0.0051 * full, 0.006)
        self.bar((0.0065, -0.0900, 1.5667), (0.0145, -0.0873, 1.5683), 0.0050 * full, 0.0044 * full, 0.005, both=True)
        self.bar((0.0145, -0.0873, 1.5683), (0.0238, -0.0792, 1.5724), 0.0044 * full, 0.0011, 0.004, both=True)
        line = [(0.0, -0.0950), (0.008, -0.0947), (0.0145, -0.0929), (0.0195, -0.0901), (0.0243, -0.0868)]  # On the skin, where the lips meet.
        ahead = -0.0007 if w else 0.0
        for (x, y), (x2, y2), thick in zip(line, line[1:], (0.0012, 0.0011, 0.0010, 0.0008)):
            self.bar((x, y + ahead, 1.5729), (x2, y2 + ahead * (x2 < 0.02), 1.5730), thick, thick * 0.85, 0.0022, cut=True, both=True)
        self.egg((0, -0.0985, 1.5535), (0.016, 0.0065, 0.0045), 0.008, cut=True)  # Below the lower lip.

        # Ears: a plate, the rim round it, the fold inside, the hollow, and the lobe.
        lean = _turned(x=-12, z=-24)
        middle = np.array((0.0755, 0.014, 1.634))

        def ear(y, z, out=0.0):
            return middle + lean @ np.array((out, y, z))
        self.egg(ear(0.002, 0.0015, 0.0005), (0.0034, 0.0185, 0.0325), 0.004, both=True, turn=lean)
        rim = [(-0.0105, 0.004, 0.0015), (-0.0115, 0.0135, 0.003), (-0.0065, 0.0245, 0.0035), (0.0025, 0.0292, 0.004), (0.0125, 0.0255, 0.0045), (0.0172, 0.014, 0.0045), (0.0158, 0.0, 0.004), (0.0105, -0.0135, 0.003), (0.0035, -0.0225, 0.002)]
        for a, b in zip(rim, rim[1:]):
            self.bar(ear(*a), ear(*b), 0.0023, 0.0023, 0.0022, both=True)
        self.bar(ear(0.0025, 0.0165, 0.002), ear(0.0085, 0.004, 0.0035), 0.0019, 0.0023, 0.003, both=True)
        self.bar(ear(0.0085, 0.004, 0.0035), ear(0.0035, -0.0115, 0.003), 0.0023, 0.0021, 0.003, both=True)
        self.egg(ear(-0.0015, -0.0025, 0.0035), (0.0048, 0.0068, 0.0085), 0.0025, cut=True, both=True, turn=lean)
        self.egg(ear(-0.0085, -0.004, 0.0025), (0.0028, 0.0034, 0.0055), 0.003, both=True, turn=lean)
        self.egg(ear(-0.0025, -0.0245, 0.0005), (0.0032, 0.0068, 0.0075), 0.004, both=True, turn=lean)
        self.marks.update({
            "top of the head": (0, 0.014, 1.748), "hairline": (0, -0.078, 1.705), "middle of the brow": (0.03, -0.086, 1.667),
            "eye": eye, "tip of the nose": (0, -0.114, 1.606), "mouth": (0, -0.1, 1.573), "corner of the mouth": (0.025, -0.086, 1.573),
            "chin": (0, -0.095, 1.535), "underside of the chin": (0, -0.068, 1.519), "ear": (0.083, 0.012, 1.634), "cheek": (0.045, -0.076, 1.6)})

    # The surface.

    def _near(self, low, high):
        """The forms that can matter between two corners, in their order."""
        if self._corners is None:
            self._corners = np.array([form.low for form in self.forms]), np.array([form.high for form in self.forms])
        lows, highs = self._corners
        return [self.forms[i] for i in np.flatnonzero((lows <= high).all(axis=1) & (highs >= low).all(axis=1))]

    @staticmethod
    def _melted(points, forms):
        found = np.full(len(points), 1.0, dtype=points.dtype)
        for form in forms:
            d, soft = form.distance(points), max(form.soft, 1e-5)
            if form.cut:
                mix = np.clip(0.5 - 0.5 * (found + d) / soft, 0, 1)
                found = found - (d + found) * mix + soft * mix * (1 - mix)
            else:
                mix = np.clip(0.5 + 0.5 * (found - d) / soft, 0, 1)
                found = found + (d - found) * mix - soft * mix * (1 - mix)
        return np.maximum(found, -points[:, 2])  # Flat soles.

    def distance(self, points):
        """How far outside the skin each point is, in metres. Right near the skin; far away only that it is far."""
        cells = np.floor(points / 0.06).astype(np.int64)
        keys = (cells[:, 0] + 512) * 1048576 + (cells[:, 1] + 512) * 1024 + cells[:, 2] + 512
        order = np.argsort(keys, kind="stable")
        cuts = np.flatnonzero(np.diff(keys[order])) + 1
        found = np.empty(len(points), dtype=points.dtype)
        for group in np.split(order, cuts):
            here = points[group]
            found[group] = self._melted(here, self._near(here.min(axis=0) - 0.01, here.max(axis=0) + 0.01))
        return found

    def skin(self, voxel):
        """The surface as ``(points, quads)``."""
        import openvdb
        edge = voxel * 3
        grid = openvdb.FloatGrid(edge)
        grid.gridClass = openvdb.GridClass.LEVEL_SET
        solid = [form for form in self.forms if not form.cut]
        low, high = np.min([form.low for form in solid], axis=0), np.max([form.high for form in solid], axis=0)
        side = 16
        first, last = np.floor(low / voxel / side).astype(int) - 1, np.ceil(high / voxel / side).astype(int) + 1
        steps = np.arange(side)
        inner = np.stack(np.meshgrid(steps, steps, steps, indexing="ij"), axis=-1).reshape(-1, 3)
        nearest = np.round(steps / 5).astype(int)
        coarse = inner[(inner % 5 == 0).all(axis=1)]  # The corners of the block and some between.
        for block in np.stack(np.meshgrid(*(np.arange(a, b) for a, b in zip(first, last)), indexing="ij"), axis=-1).reshape(-1, 3):
            corner = block * side
            forms = self._near(corner * voxel - edge, (corner + side) * voxel + edge)
            if not any(not form.cut for form in forms):
                continue
            at = tuple(int(v) for v in corner)
            some = self._melted(((corner + coarse) * voxel).astype(np.float32), forms)
            if some.min() > voxel * 6:
                continue
            if some.max() < -voxel * 6:
                grid.fill(at, tuple(v + side - 1 for v in at), -edge, False)
                continue
            # Exact values are needed only where the skin passes; elsewhere it is enough to know which side it is.
            rough = some.reshape(4, 4, 4)[np.ix_(nearest, nearest, nearest)].ravel()
            passes = np.abs(rough) < voxel * 6.5
            values = np.where(rough > 0, edge, -edge).astype(np.float32)
            values[passes] = np.clip(self._melted(((corner + inner[passes]) * voxel).astype(np.float32), forms), -edge, edge)
            grid.copyFromArray(values.reshape(side, side, side), ijk=at)
        points, quads = grid.convertToQuads(isovalue=0.0)
        return np.asarray(points, dtype=np.float32) * voxel, np.asarray(quads)[:, ::-1]

    def onto(self, points, *, times=2):
        """Move points onto the skin."""
        step = 3e-4
        for _ in range(times):
            d = self.distance(points)
            slope = np.stack([self.distance(points + np.eye(3, dtype=points.dtype)[i] * step) - d for i in range(3)], axis=1) / step
            steep = np.maximum((slope * slope).sum(axis=1), 0.2)
            points = points - np.clip(d / steep, -0.004, 0.004)[:, None] * slope
        return points


def finer(points, quads, chosen):
    """Split the chosen quads in four. Neighbours get the new corners too, so that no gap opens. Gives faces of any size."""
    pairs = np.stack([quads, np.roll(quads, -1, axis=1)], axis=2)
    keys = np.sort(pairs[chosen], axis=2)
    keys = keys[:, :, 0].astype(np.int64) * len(points) + keys[:, :, 1]
    known, where = np.unique(keys, return_inverse=True)
    middles = (points[known // len(points)] + points[known % len(points)]) / 2
    where = where.reshape(keys.shape) + len(points)
    centres = points[quads[chosen]].mean(axis=1)
    centre = np.arange(len(centres)) + len(points) + len(known)
    faces = []
    small = [np.stack([quads[chosen][:, i], where[:, i], centre, where[:, i - 1]], axis=1) for i in range(4)]
    rest = quads[~chosen]
    keys = np.sort(pairs[~chosen], axis=2)
    keys = keys[:, :, 0].astype(np.int64) * len(points) + keys[:, :, 1]
    at = np.minimum(np.searchsorted(known, keys), max(len(known) - 1, 0))
    split = known[at] == keys if len(known) else np.zeros(keys.shape, dtype=bool)
    border = split.any(axis=1)
    faces = [np.concatenate([*small, rest[~border]])]
    odd = []
    for quad, cut, place in zip(rest[border], split[border], at[border]):
        ring = []
        for i in range(4):
            ring.append(int(quad[i]))
            if cut[i]:
                ring.append(int(place[i]) + len(points))
        odd.append(ring)
    return np.concatenate([points, middles, centres]), faces[0], odd


def _eyeball(name, radius, color):
    """A ball with an iris and a pupil towards -Y, under a clear, wet surface."""
    material = bpy.data.materials.new(name + " eye")
    tree = material.node_tree
    shader = next(node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED')
    where, apart, away = (tree.nodes.new(kind) for kind in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeVectorMath"))
    flat, front, ramp = (tree.nodes.new(kind) for kind in ("ShaderNodeCombineXYZ", "ShaderNodeMath", "ShaderNodeValToRGB"))
    away.operation, front.operation = 'LENGTH', 'MULTIPLY_ADD'
    front.inputs[1].default_value, front.inputs[2].default_value = 0.5 / radius, 0.0
    link = tree.links.new
    link(where.outputs["Object"], apart.inputs[0])
    link(apart.outputs["X"], flat.inputs["X"])
    link(apart.outputs["Z"], flat.inputs["Z"])
    link(flat.outputs[0], away.inputs[0])
    link(away.outputs["Value"], front.inputs[0])
    link(front.outputs[0], ramp.inputs["Fac"])
    dark = [v * 0.25 for v in color]
    stops = [(0.0, (0.004, 0.004, 0.004)), (0.105, (0.004, 0.004, 0.004)), (0.118, [v * 1.5 for v in color]), (0.2, color),
             (0.236, dark), (0.262, (0.62, 0.56, 0.54)), (0.5, (0.62, 0.5, 0.47))]
    band = ramp.color_ramp
    while len(band.elements) < len(stops):
        band.elements.new(1.0)
    for element, (place, shade) in zip(band.elements, stops):
        element.position = place
        element.color = (*[min(v, 1.0) for v in shade], 1.0)
    link(ramp.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = 0.25
    shader.inputs["Coat Weight"].default_value = 1.0
    shader.inputs["Coat Roughness"].default_value = 0.02
    return material


def _stands_in(place, height):
    """The name of what already is where a figure is to stand, or \"\". Floors and ceilings are not in its way."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    for x, y in ((0, 0), (0.06, 0), (-0.06, 0), (0, 0.06), (0, -0.06)):
        hit, _at, _n, _i, thing, _m = bpy.context.scene.ray_cast(depsgraph, place + Vector((x, y, 0.95)) * height, Vector((0, 0, -1)), distance=0.85 * height)
        if hit:
            return thing.original.name
    return ""


def add_person(args):
    """The tool ``add_person``."""
    height = args.get("height", 1.75 if args.get("kind", "MAN") == 'MAN' else 1.63)
    if not 1.3 <= height <= 2.3:
        raise ToolError("the height of an adult is between 1.3 and 2.3 metres")
    name = args.get("name") or "Person"
    if bpy.context.scene.objects.get(name) is not None:
        raise ToolError("there already is an object called {!r}".format(name))
    inside = _stands_in(Vector(args.get("location", (0, 0, 0))), height)
    figure = Figure(args.get("kind", "MAN"), args.get("build", "AVERAGE"))
    points, quads = figure.skin(0.003)
    middle = points[quads].mean(axis=1)
    hands = (np.abs(middle[:, 0]) > figure.marks["wrist"][0] - 0.03) & (middle[:, 2] < 1.0)
    points, quads, odd = finer(points, quads, (middle[:, 2] > 1.51) | hands)
    middle, before = points[quads].mean(axis=1), len(points)
    points, quads, more = finer(points, quads, (middle[:, 1] < -0.052) & (np.abs(middle[:, 0]) < 0.062) & (middle[:, 2] > 1.525) & (middle[:, 2] < 1.68))
    points = figure.onto(points, times=1)
    points[before:] = figure.onto(points[before:], times=1)
    points[:, 2] -= points[:, 2].min()
    fit = height / float(points[:, 2].max())  # The top of the head is at the height asked for, to the hair's breadth.
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((points * fit).astype(np.float64), [], quads.tolist() + odd + more)
    mesh.update()
    mesh.shade_smooth()
    body = bpy.data.objects.new(name, mesh)
    body.location = args.get("location", (0, 0, 0))
    collection = bpy.context.scene.collection
    collection.objects.link(body)
    names = [body.name]
    for side, word in ((1, "left"), (-1, "right")):
        called = "{:s} {:s} eye".format(name, word)
        ball = bpy.data.meshes.new(called)
        import bmesh
        form = bmesh.new()
        bmesh.ops.create_uvsphere(form, u_segments=64, v_segments=32, radius=figure.ball * fit)
        form.to_mesh(ball)
        form.free()
        ball.shade_smooth()
        eye = bpy.data.objects.new(called, ball)  # Not as the mesh is called: one of an earlier figure may still have that name.
        eye.parent = body
        eye.location = figure.eye * (side, 1, 1) * fit
        collection.objects.link(eye)
        names.append(eye.name)
    iris = _eyeball(name, figure.ball * fit, details._color(args["eye_color"]) if "eye_color" in args else (0.13, 0.07, 0.03))
    for word in names[1:]:
        bpy.data.objects[word].data.materials.append(iris)
    marks = {word: [round(float(v) * fit, 4) for v in place] for word, place in figure.marks.items()}
    body[LANDMARKS] = marks
    body["aratasi_scale"] = fit
    body["aratasi_kind"] = args.get("kind", "MAN")
    if "skin_color" in args:
        details.add_skin({"name": body.name, "color": args["skin_color"]})
    bpy.context.view_layer.update()
    base = body.matrix_world.translation
    return "made {:s}, an adult {:s} {:g} m tall as one closed skin of {:d} points, with {:s} and {:s}. It is a neutral mannequin " \
        "without hair or clothes, standing with the arms a little away from the body, facing -Y. Landmarks (x, y, z), those off the " \
        "middle for its left side, the right side has -x:\n{:s}".format(
            one_line(body.name), args.get("kind", "MAN").lower(), height, len(mesh.vertices), one_line(names[1]), one_line(names[2]),
            "\n".join("- {:s}: {!s}".format(word, [round(v + b, 4) for v, b in zip(place, base)]) for word, place in marks.items())) + (
                "\nWARNING: {:s} stands where {:s} is. Move the figure to a free place with update_object, before it acts".format(one_line(body.name), one_line(inside)) if inside else "")
