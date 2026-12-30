# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Animals to begin from, as forms for ``form_body``: grown, standing square, facing -Y, at their usual size in metres.

Where the joints are and how thick the limbs are follows the measures of the kind. The front "knee" is a wrist, the joint that points back is the heel.
Paths run the way the hair lies: from the nose back to the tail, and down the legs.
"""

from .base import ToolError

KINDS = ("DOG", "WOLF", "CAT", "TIGER", "LION", "HORSE")


def _path(part, *points, **more):
    return {"part": part, "path": [list(p) for p in points], **more}


def _egg(part, at, size, **more):
    return {"part": part, "at": list(at), "size": list(size), **more}


def _paw(part, x, y, wide, long, high, bare, both):
    """A paw that stands on its toes: a pad, four toes that arch up and come down, and the claws between their hair."""
    forms = [_egg(part, (x, y + long * 0.1, high * 0.52), (wide * 0.84, long * 0.68, high * 1.02), soft=high * 0.4, **both)]
    for across, ahead, thick in ((-0.37, 0.08, 0.93), (-0.127, 0.24, 1.0), (0.127, 0.24, 1.0), (0.37, 0.08, 0.93)):
        r = wide * 0.142 * thick
        outer = abs(across) > 0.3
        forms.append(_path(part, (x + across * wide * (0.42 if outer else 0.68), y - long * (ahead - (0.3 if outer else 0.42)), high * (0.66 if outer else 0.76), r * 0.95), (x + across * wide * 0.94, y - long * (ahead - 0.08), high * 0.70, r * 1.1),
                           (x + across * wide * 1.02, y - long * (ahead + 0.10), high * 0.44, r * 1.02), (x + across * wide * 1.02, y - long * (ahead + 0.12), r * 0.92, r * 0.9), soft=r * 0.2, **both))
        forms.append(_path("claws", (x + across * wide * 1.01, y - long * (ahead + 0.15), high * 0.40, r * 0.27), (x + across * wide * 1.01, y - long * (ahead + 0.225), high * 0.31, r * 0.21),
                           (x + across * wide * 1.0, y - long * (ahead + 0.27), high * 0.14, r * 0.06), apart=True, **{**both, **bare}))
    return forms


def _dog(wolf=False):
    m = {"mirror": True}
    coat, light, dark = ("#8C7F6E", "#D8CDBB", "#3A332C") if wolf else ("#B4844C", "#DDBE8E", "#8A5E30")
    bare = {"fur": 0.0, "color": "#17130F", "shine": 0.75}
    long = 1.7 if wolf else 1.0
    f = [
        # Trunk: deep in front, drawn up at the belly.
        _path("trunk", (0, -0.235, 0.425, 0.105), (0, -0.13, 0.432, 0.137), (0, 0.0, 0.449, 0.127), (0, 0.12, 0.474, 0.098), (0, 0.235, 0.478, 0.088), wide=0.74, soft=0.05, fur=0.026 * long, color=coat),
        _egg("chest", (0, -0.275, 0.395), (0.125, 0.11, 0.17), soft=0.05, fur=0.032 * long, color=light),
        _path("belly", (0, -0.2, 0.33, 0.045), (0, -0.02, 0.348, 0.045), (0, 0.13, 0.402, 0.035), wide=1.3, soft=0.04, fur=0.03 * long, color=light),
        _path("back", (0, -0.2, 0.548, 0.02), (0, -0.04, 0.553, 0.02), (0, 0.13, 0.553, 0.022), (0, 0.26, 0.535, 0.026), soft=0.05, fur=0.03 * long, color=dark if wolf else coat),
        _egg("rump", (0, 0.245, 0.478), (0.165, 0.16, 0.165), soft=0.05, fur=0.028 * long),
        # Fore leg.
        _path("shoulder", (0.042, -0.135, 0.535, 0.032), (0.068, -0.195, 0.47, 0.046), (0.083, -0.238, 0.405, 0.046), soft=0.04, fur=0.022 * long, **m),
        _path("shoulder", (0.074, -0.15, 0.435, 0.046), (0.086, -0.15, 0.36, 0.043), (0.083, -0.145, 0.312, 0.028), soft=0.035, **m),
        _path("front leg", (0.083, -0.23, 0.40, 0.043), (0.086, -0.18, 0.325, 0.037), (0.08, -0.158, 0.27, 0.0305), (0.075, -0.163, 0.2, 0.0245), (0.0725, -0.167, 0.135, 0.0215), soft=0.03, fur=0.012 * long, color=light if wolf else coat, **m),
        _egg("front leg", (0.0725, -0.168, 0.135), (0.0415, 0.043, 0.062), soft=0.03, **m),
        _path("front leg", (0.0725, -0.167, 0.13, 0.0205), (0.0725, -0.178, 0.08, 0.0185), (0.0725, -0.195, 0.042, 0.021), soft=0.014, **m),
        *_paw("front paw", 0.0725, -0.213, 0.072, 0.092, 0.05, bare, {**m, "fur": 0.008 * long, "color": light if wolf else coat}),
        # Hind leg.
        _path("thigh", (0.05, 0.225, 0.5, 0.058), (0.073, 0.195, 0.42, 0.074), (0.089, 0.155, 0.34, 0.052), (0.09, 0.138, 0.3, 0.04), wide=0.78, soft=0.04, fur=0.02 * long, color=coat, **m),
        _path("thigh", (0.06, 0.29, 0.455, 0.04), (0.075, 0.27, 0.37, 0.042), (0.082, 0.235, 0.29, 0.034), wide=0.85, soft=0.04, fur=0.03 * long, color="#B3A591" if wolf else coat, **m),
        _path("hind leg", (0.09, 0.14, 0.31, 0.04), (0.086, 0.19, 0.258, 0.036), (0.08, 0.255, 0.21, 0.0245), (0.077, 0.302, 0.17, 0.0185), soft=0.025, fur=0.014 * long, color=light if wolf else coat, **m),
        _path("hind leg", (0.08, 0.275, 0.27, 0.014), (0.077, 0.318, 0.185, 0.011), soft=0.022, **m),
        _path("hind leg", (0.083, 0.24, 0.272, 0.013), (0.0795, 0.275, 0.225, 0.0115), (0.077, 0.302, 0.188, 0.0105), soft=0.018, **m),  # The skin between shin and tendon.
        _egg("hind leg", (0.0765, 0.317, 0.172), (0.036, 0.044, 0.05), soft=0.016, **m),
        _path("hind leg", (0.0765, 0.312, 0.165, 0.0195), (0.076, 0.3, 0.105, 0.0172), (0.0755, 0.285, 0.045, 0.0205), soft=0.014, **m),
        *_paw("hind paw", 0.0755, 0.262, 0.066, 0.088, 0.046, bare, {**m, "fur": 0.008 * long, "color": light if wolf else coat}),
        # Neck and tail.
        _path("neck", (0, -0.385, 0.66, 0.057), (0, -0.33, 0.595, 0.069), (0, -0.255, 0.52, 0.091), (0, -0.19, 0.46, 0.11), wide=0.84, soft=0.04, fur=0.034 * long, color=coat),
        *([  # The ruff, which makes the neck of a wolf look short and strong.
            _path("ruff", (0, -0.372, 0.672, 0.066), (0, -0.325, 0.605, 0.09), (0, -0.255, 0.53, 0.112), (0, -0.18, 0.48, 0.12), wide=0.88, soft=0.045, fur=0.07, color=coat),
            _path("ruff", (0.045, -0.40, 0.645, 0.034), (0.055, -0.35, 0.57, 0.046), (0.05, -0.31, 0.48, 0.05), soft=0.05, fur=0.06, color="#B9AC98", **m),
            _path("ruff", (0, -0.418, 0.6, 0.042), (0, -0.372, 0.51, 0.058), (0, -0.325, 0.41, 0.062), wide=1.1, soft=0.045, fur=0.06, color=light),
        ] if wolf else []),
        _path("throat", (0, -0.415, 0.615, 0.03), (0, -0.345, 0.52, 0.04), (0, -0.295, 0.43, 0.05), wide=1.1, soft=0.04, fur=0.034 * long, color=light),
        _path("tail", (0, 0.29, 0.525, 0.032), (0, 0.375, 0.49, 0.027), (0, 0.455, 0.42, 0.022), (0, 0.515, 0.345, 0.015), (0, 0.55, 0.29, 0.007), soft=0.03, fur=0.05 * (1.6 if wolf else 1), color=coat),
        # Head: skull, cheeks, the step at the eyes, muzzle, jaw.
        _egg("head", (0, -0.415, 0.69), (0.118, 0.135, 0.105), soft=0.02, fur=0.009 * long, color=coat),
        _path("head", (0, -0.47, 0.712, 0.024), (0, -0.43, 0.718, 0.028), (0, -0.37, 0.71, 0.026), wide=1.5, soft=0.03),
        _path("cheek", (0.042, -0.468, 0.665, 0.018), (0.052, -0.425, 0.66, 0.026), (0.045, -0.385, 0.645, 0.026), soft=0.025, fur=0.012 * long, color=light if wolf else coat, **m),
        _path("brow", (0.018, -0.483, 0.718, 0.0085), (0.038, -0.468, 0.722, 0.009), (0.052, -0.445, 0.712, 0.008), soft=0.014, fur=0.007, **m),
        _path("muzzle", (0, -0.592, 0.666, 0.0235), (0, -0.55, 0.670, 0.0295), (0, -0.505, 0.678, 0.034), (0, -0.46, 0.682, 0.04), wide=1.12, soft=0.022, fur=0.005, color="#A08F7C" if wolf else coat),
        _path("lips", (0.013, -0.593, 0.654, 0.0145), (0.024, -0.555, 0.646, 0.019), (0.032, -0.51, 0.643, 0.0185), (0.038, -0.475, 0.645, 0.014), soft=0.014, fur=0.005, color=light, **m),
        _path("jaw", (0, -0.576, 0.632, 0.0115), (0, -0.53, 0.628, 0.0165), (0, -0.47, 0.628, 0.024), (0, -0.42, 0.632, 0.032), wide=1.35, soft=0.012, fur=0.007, color=light),
        _egg("nose", (0, -0.6065, 0.6765), (0.037, 0.026, 0.028), soft=0.006, **bare),
        _egg("nose", (0.0105, -0.6085, 0.6725), (0.0165, 0.02, 0.019), soft=0.004, **bare, **m),
        _path("nostrils", (0.0085, -0.6205, 0.6735, 0.0036), (0.0135, -0.6165, 0.6725, 0.0034), (0.018, -0.607, 0.669, 0.0016), cut=True, soft=0.002, color="#050404", fur=0.0, **m),
        _path("nostrils", (0, -0.622, 0.678, 0.0008), (0, -0.62, 0.664, 0.0010), (0, -0.609, 0.65, 0.0012), cut=True, on_skin=True, soft=0.002, color="#0A0807", fur=0.0),
        _path("mouth", (0, -0.608, 0.6455, 0.0016), (0.016, -0.594, 0.6405, 0.0020), (0.0305, -0.55, 0.6325, 0.0022), (0.0385, -0.505, 0.6335, 0.0022), (0.0475, -0.464, 0.6405, 0.0016), cut=True, on_skin=True, soft=0.004, color="#120C0A", fur=0.0, **m),
        # Ears.
        *([
            _path("ears", (0.062, -0.402, 0.806, 0.0018), (0.0595, -0.403, 0.79, 0.0056), (0.054, -0.401, 0.766, 0.0098), (0.046, -0.398, 0.738, 0.0135), wide=2.6, soft=0.012, fur=0.012, color=coat, **m),
            _path("inside of the ears", (0.0605, -0.4075, 0.794, 0.0016), (0.057, -0.412, 0.774, 0.0048), (0.052, -0.415, 0.752, 0.0066), wide=2.5, cut=True, soft=0.006, fur=0.012, color=light, **m),
        ] if wolf else [
            _path("ears", (0.040, -0.405, 0.725, 0.016), (0.058, -0.411, 0.724, 0.021), (0.071, -0.419, 0.70, 0.029), (0.0725, -0.429, 0.662, 0.032), (0.0705, -0.439, 0.625, 0.022), (0.069, -0.445, 0.606, 0.011), wide=0.26, soft=0.012, fur=0.01, color=dark, **m),
        ]),
    ]
    return {"forms": f, "tall": 0.575, "eyes": [{"at": [0.0335, -0.4745, 0.6965], "radius": 0.0118, "look": [0.42, -1, 0.05], "slant": 14 if wolf else 8, "open": 1.12, "iris": 1.75,
                                                "shade": [0.32, 0.16, 0.03] if wolf else [0.075, 0.03, 0.01]}]}


def _whiskers(at, long, thick, color):
    """Twelve on each side, in three rows, each a little curved."""
    forms = []
    for row in range(3):
        for i in range(4):
            x, y, z = at[0] * (0.75 + 0.14 * i), at[1] + long * 0.035 * i, at[2] + long * (0.05 * row - 0.05)
            reach, up = long * (0.72 + 0.12 * i), 0.10 * row - 0.02 * i
            forms.append(_path("whiskers", (x, y, z, thick), (x + reach * 0.5, y - reach * (0.12 - 0.09 * i), z + reach * up, thick * 0.8), (x + reach, y - reach * (0.02 - 0.16 * i), z + reach * (up * 1.4 - 0.16), thick * 0.25),
                               apart=True, color=color, shine=0.5, mirror=True))
    return forms


def _cat():
    m = {"mirror": True}
    coat, light = "#8C7A62", "#D9CBB4"
    bare = {"fur": 0.0, "color": "#2A211C", "shine": 0.6}
    tabby = {"marking": "STRIPES", "marking_color": "#33291F", "marking_size": 0.03}
    f = [
        _path("trunk", (0, -0.115, 0.185, 0.046), (0, -0.06, 0.186, 0.056), (0, 0.01, 0.187, 0.057), (0, 0.075, 0.192, 0.053), (0, 0.13, 0.195, 0.048), wide=0.86, soft=0.025, fur=0.022, color=coat, **tabby),
        _egg("chest", (0, -0.135, 0.178), (0.07, 0.06, 0.085), soft=0.025, fur=0.026, color=light),
        _path("belly", (0, -0.07, 0.143, 0.024), (0, 0.02, 0.141, 0.027), (0, 0.09, 0.152, 0.023), wide=1.35, soft=0.02, fur=0.024, color=light),
        _path("back", (0, -0.1, 0.236, 0.01), (0, 0.0, 0.237, 0.01), (0, 0.1, 0.241, 0.011), soft=0.022, fur=0.022, color="#5E5040", **tabby),
        _egg("rump", (0, 0.135, 0.196), (0.085, 0.085, 0.085), soft=0.025, fur=0.022, color=coat, **tabby),
        _path("shoulder", (0.022, -0.075, 0.235, 0.014), (0.034, -0.105, 0.2, 0.021), (0.04, -0.125, 0.168, 0.02), soft=0.018, fur=0.018, color=coat, **tabby, **m),
        _path("shoulder", (0.036, -0.08, 0.185, 0.021), (0.041, -0.08, 0.15, 0.019), (0.038, -0.078, 0.128, 0.0125), soft=0.016, **m),
        _path("front leg", (0.039, -0.122, 0.165, 0.019), (0.041, -0.095, 0.135, 0.0165), (0.038, -0.083, 0.11, 0.014), (0.035, -0.085, 0.075, 0.0118), (0.0335, -0.087, 0.045, 0.0105), soft=0.014, fur=0.01, color=coat, **tabby, **m),
        _path("front leg", (0.0335, -0.087, 0.045, 0.0104), (0.0335, -0.091, 0.026, 0.01), (0.0335, -0.097, 0.016, 0.0105), soft=0.007, **m),
        *_paw("front paw", 0.0335, -0.103, 0.033, 0.037, 0.021, bare, {**m, "fur": 0.006, "color": light}),
        _path("thigh", (0.026, 0.115, 0.205, 0.028), (0.037, 0.098, 0.17, 0.036), (0.045, 0.08, 0.138, 0.026), (0.045, 0.073, 0.12, 0.019), wide=0.8, soft=0.02, fur=0.018, color=coat, **tabby, **m),
        _path("thigh", (0.03, 0.15, 0.185, 0.02), (0.037, 0.14, 0.15, 0.021), (0.041, 0.122, 0.118, 0.017), wide=0.85, soft=0.02, **m),
        _path("hind leg", (0.045, 0.073, 0.122, 0.019), (0.043, 0.098, 0.1, 0.0165), (0.04, 0.13, 0.08, 0.0115), (0.0385, 0.155, 0.063, 0.0092), soft=0.012, fur=0.01, color=coat, **tabby, **m),
        _path("hind leg", (0.04, 0.14, 0.105, 0.007), (0.0385, 0.16, 0.068, 0.0055), soft=0.011, **m),
        _egg("hind leg", (0.038, 0.159, 0.064), (0.017, 0.021, 0.024), soft=0.008, **m),
        _path("hind leg", (0.038, 0.157, 0.061, 0.0096), (0.0378, 0.148, 0.036, 0.009), (0.0375, 0.138, 0.016, 0.0105), soft=0.007, **m),
        *_paw("hind paw", 0.0375, 0.128, 0.031, 0.038, 0.02, bare, {**m, "fur": 0.006, "color": light}),
        _path("neck", (0, -0.158, 0.256, 0.03), (0, -0.14, 0.236, 0.036), (0, -0.115, 0.212, 0.046), (0, -0.09, 0.19, 0.052), wide=0.92, soft=0.02, fur=0.022, color=coat, **tabby),
        _path("throat", (0, -0.176, 0.243, 0.018), (0, -0.157, 0.208, 0.025), (0, -0.142, 0.176, 0.027), soft=0.018, fur=0.024, color=light),
        _path("tail", (0, 0.165, 0.222, 0.0145), (0, 0.215, 0.213, 0.0118), (0, 0.27, 0.178, 0.0108), (0, 0.325, 0.148, 0.0102), (0, 0.385, 0.153, 0.0092), (0, 0.425, 0.18, 0.006), soft=0.014, fur=0.022, color=coat, **tabby),
        # Head: round, with a short muzzle, full cheeks and pads that carry the whiskers.
        _egg("head", (0, -0.183, 0.272), (0.076, 0.08, 0.068), soft=0.012, fur=0.009, color=coat, marking="STRIPES", marking_color="#33291F", marking_size=0.016),
        _egg("cheek", (0.0235, -0.193, 0.262), (0.033, 0.04, 0.038), soft=0.014, fur=0.013, color=coat, **m),
        _path("bridge of the nose", (0, -0.2385, 0.2705, 0.0052), (0, -0.224, 0.281, 0.0075), (0, -0.206, 0.292, 0.0105), wide=1.3, soft=0.01, fur=0.004, color=coat),
        _path("muzzle", (0, -0.231, 0.2615, 0.0105), (0, -0.22, 0.2625, 0.0145), (0, -0.204, 0.266, 0.019), wide=1.15, soft=0.01, fur=0.005, color=light),
        _egg("pads", (0.0088, -0.2305, 0.2575), (0.0205, 0.021, 0.0175), soft=0.005, fur=0.005, color=light, **m),
        _egg("chin", (0, -0.2215, 0.2465), (0.02, 0.021, 0.014), soft=0.006, fur=0.006, color=light),
        _egg("nose", (0, -0.2412, 0.2690), (0.0112, 0.0085, 0.0082), soft=0.0025, fur=0.0, color="#8E5148", shine=0.5),
        _path("nostrils", (0.0022, -0.2462, 0.268, 0.0010), (0.0044, -0.2438, 0.2676, 0.0009), cut=True, on_skin=True, soft=0.0008, color="#1C0E0C", fur=0.0, **m),
        _path("mouth", (0, -0.2445, 0.2645, 0.0005), (0, -0.2405, 0.2555, 0.0006), cut=True, on_skin=True, soft=0.0015, color="#2A1715", fur=0.0),
        _path("mouth", (0, -0.2405, 0.2555, 0.0007), (0.007, -0.2385, 0.2508, 0.0008), (0.015, -0.2305, 0.2508, 0.0008), (0.0205, -0.2205, 0.254, 0.0005), cut=True, on_skin=True, soft=0.0015, color="#2A1715", fur=0.0, **m),
        _path("brow", (0.0085, -0.2135, 0.2915, 0.004), (0.019, -0.2095, 0.2935, 0.0045), (0.029, -0.201, 0.289, 0.004), soft=0.008, fur=0.006, color=coat, **m),
        _path("ears", (0.036, -0.188, 0.343, 0.0008), (0.0335, -0.188, 0.330, 0.0030), (0.0285, -0.186, 0.313, 0.0052), (0.0245, -0.184, 0.297, 0.0064), wide=3.3, soft=0.008, fur=0.006, color=coat, **m),
        _path("inside of the ears", (0.0345, -0.1912, 0.331, 0.0010), (0.0315, -0.1935, 0.317, 0.0029), (0.0285, -0.194, 0.304, 0.0035), wide=3.0, cut=True, soft=0.003, fur=0.005, color="#B98E80", **m),
        *_whiskers((0.0155, -0.2365, 0.258), 0.062, 0.00016, "#EDE8E0"),
    ]
    return {"forms": f, "tall": 0.245, "eyes": [{"at": [0.0178, -0.2085, 0.2765], "radius": 0.0084, "look": [0.40, -1, 0.08], "slant": 18, "open": 1.28, "iris": 2.3, "pupil": "SLIT", "shade": [0.30, 0.33, 0.06]}]}


def _changed(told, by, change):
    """The same animal ``by`` times as large, with some forms as ``change`` says."""
    from . import forms
    told = {**told, "forms": [forms._sized(form, by) for form in told["forms"]], "tall": told["tall"] * by,
            "eyes": [{**eye, "at": [v * by for v in eye["at"]], "radius": eye["radius"] * by} for eye in told["eyes"]]}
    for form in told["forms"]:
        if "marking_size" in form:
            form["marking_size"] *= by
        for key, value in change.get(form["part"], change.get("", {})).items():
            form[key] = value(form[key]) if callable(value) else value
    told["forms"] = [{key: value for key, value in form.items() if value is not None} for form in told["forms"]]
    return told


def _big_cat(kind):
    """Heavier than a cat for its height, the head smaller with a long, strong muzzle, and round ears."""
    tiger = kind == "TIGER"
    by = 4.1
    coat, light = ("#C06A22", "#EFE6D6") if tiger else ("#B8894E", "#DCC59C")
    none = {"marking": None, "marking_color": None, "marking_size": None}
    stripes = {"marking": "STRIPES", "marking_color": "#1A120D", "marking_size": 0.16} if tiger else none
    fur = {"fur": 0.03}
    side = {"color": coat, **fur, **stripes}
    drop = {"head", "cheek", "bridge of the nose", "muzzle", "pads", "chin", "nose", "nostrils", "mouth", "brow", "ears", "inside of the ears", "whiskers", "tail"}
    told = _changed(_cat(), by, {
        "": side, "chest": {"color": light, "fur": 0.045}, "belly": {"color": light, "fur": 0.05}, "throat": {"color": light, "fur": 0.05}, "front paw": {"color": light if tiger else coat, "fur": 0.015},
        "hind paw": {"color": light if tiger else coat, "fur": 0.015}, "claws": {}, "front leg": {**side, "fur": 0.018}, "hind leg": {**side, "fur": 0.018}, "tail": {**side, "fur": 0.025},
        **{part: {} for part in drop - {"tail"}}})
    m = {"mirror": True}
    f = [form for form in told["forms"] if form["part"] not in drop]
    for form in f:  # Bones and muscles that carry forty times the weight.
        if "path" in form and form["part"] in {"front leg", "hind leg"}:
            form["path"] = [[p[0], p[1], p[2], p[3] * 1.2] for p in form["path"]]
    lines = {"marking": "STRIPES", "marking_color": "#1A120D", "marking_size": 0.075} if tiger else {}
    f += [
        _path("neck", (0, -0.72, 1.06, 0.135), (0, -0.62, 1.0, 0.17), (0, -0.5, 0.92, 0.205), (0, -0.38, 0.82, 0.225), wide=0.86, soft=0.08, **{**side, "fur": 0.04 if tiger else 0.2, "color": coat if tiger else "#5A3A1E"}),
        _path("tail", (0, 0.68, 0.9, 0.055), (0, 0.88, 0.8, 0.044), (0, 1.05, 0.58, 0.038), (0, 1.2, 0.4, 0.034), (0, 1.42, 0.36, 0.031), (0, 1.62, 0.46, 0.022), soft=0.05, **{**side, "fur": 0.025}),
        *([] if tiger else [_egg("tuft of the tail", (0, 1.65, 0.48), (0.06, 0.13, 0.09), soft=0.03, fur=0.09, color="#2B1B10")]),
        _egg("head", (0, -0.765, 1.10), (0.265, 0.27, 0.245), soft=0.04, fur=0.016, color=coat, **lines),
        _path("head", (0, -0.875, 1.165, 0.055), (0, -0.79, 1.195, 0.06), (0, -0.69, 1.18, 0.06), wide=1.5, soft=0.05, **lines),
        _path("cheek", (0.092, -0.84, 1.055, 0.05), (0.115, -0.775, 1.045, 0.07), (0.098, -0.7, 1.04, 0.07), soft=0.06, fur=0.05 if tiger else 0.1, color=light if tiger else "#8A5F30", **lines, **m),
        _path("bridge of the nose", (0, -0.995, 1.118, 0.034), (0, -0.94, 1.14, 0.041), (0, -0.865, 1.162, 0.05), wide=1.35, soft=0.035, fur=0.007, color=coat),
        _path("muzzle", (0, -0.965, 1.065, 0.058), (0, -0.915, 1.068, 0.07), (0, -0.85, 1.08, 0.082), wide=1.2, soft=0.045, fur=0.01, color=coat),
        _egg("pads", (0.045, -0.972, 1.052), (0.102, 0.11, 0.09), soft=0.025, fur=0.01, color=light, **m),
        _path("jaw", (0, -0.95, 0.995, 0.034), (0, -0.89, 0.985, 0.05), (0, -0.81, 0.985, 0.068), wide=1.35, soft=0.022, fur=0.02, color=light),
        _egg("nose", (0, -1.024, 1.108), (0.07, 0.04, 0.043), soft=0.01, fur=0.0, color="#9A5C4E" if tiger else "#3A2620", shine=0.45),
        _path("nostrils", (0.012, -1.047, 1.10, 0.0055), (0.026, -1.039, 1.10, 0.006), (0.036, -1.024, 1.095, 0.003), cut=True, on_skin=True, soft=0.004, color="#160B09", fur=0.0, **m),
        _path("mouth", (0, -1.04, 1.085, 0.0025), (0, -1.025, 1.035, 0.003), cut=True, on_skin=True, soft=0.006, color="#1C100D", fur=0.0),
        _path("mouth", (0, -1.025, 1.035, 0.0032), (0.038, -1.015, 1.012, 0.004), (0.08, -0.965, 1.008, 0.004), (0.098, -0.9, 1.02, 0.003), cut=True, on_skin=True, soft=0.007, color="#1C100D", fur=0.0, **m),
        _path("brow", (0.035, -0.895, 1.172, 0.016), (0.07, -0.885, 1.178, 0.017), (0.105, -0.85, 1.163, 0.016), soft=0.04, fur=0.012, color=coat, **m),
        *([_egg("spot above the eye", (0.066, -0.892, 1.182), (0.05, 0.04, 0.034), soft=0.03, fur=0.015, color=light, **m)] if tiger else []),
        _path("ears", (0.128, -0.735, 1.268, 0.013), (0.122, -0.738, 1.245, 0.019), (0.11, -0.74, 1.205, 0.022), (0.095, -0.74, 1.17, 0.024), wide=2.4, soft=0.03, fur=0.018, color="#1A120D" if tiger else coat, **m),
        _path("inside of the ears", (0.125, -0.755, 1.248, 0.010), (0.115, -0.762, 1.215, 0.015), wide=2.2, cut=True, soft=0.012, fur=0.03, color=light, **m),
        *_whiskers((0.082, -0.99, 1.05), 0.2, 0.0005, "#F2EEE6"),
    ]
    if not tiger:  # The mane, from the cheeks over neck and chest.
        f += [_path("mane", (0, -0.72, 1.235, 0.045), (0, -0.6, 1.2, 0.07), (0, -0.42, 1.07, 0.08), wide=1.5, soft=0.06, fur=0.22, color="#6B4522"),
              _path("mane", (0.1, -0.7, 1.12, 0.07), (0.13, -0.6, 1.0, 0.09), (0.12, -0.52, 0.84, 0.1), soft=0.07, fur=0.24, color="#4A2E18", hair_way=[0.8, 0.6, -0.55], **m),
              _path("mane", (0, -0.76, 0.99, 0.07), (0, -0.67, 0.86, 0.1), (0, -0.6, 0.72, 0.1), soft=0.07, fur=0.24, color="#4A2E18")]
    f = [{key: value for key, value in form.items() if value is not None} for form in f]
    told.update(forms=f, eyes=[{"at": [0.067, -0.878, 1.128], "radius": 0.022, "look": [0.34, -1, 0.05], "slant": 20, "open": 1.2, "iris": 2.0, "pupil": "ROUND", "shade": [0.5, 0.30, 0.05]}])
    return told


def _horse():
    m = {"mirror": True}
    coat, dark = "#5A2E17", "#120C09"
    hair, hoof = {"fur": 0.35, "color": dark}, {"fur": 0.0, "color": "#2B231D", "shine": 0.35}
    f = [
        _path("trunk", (0, -0.52, 1.17, 0.27), (0, -0.28, 1.2, 0.345), (0, 0.05, 1.2, 0.345), (0, 0.35, 1.24, 0.3), (0, 0.6, 1.27, 0.26), wide=0.78, soft=0.14, fur=0.012, color=coat),
        _egg("chest", (0, -0.62, 1.13), (0.38, 0.26, 0.42), soft=0.12),
        _path("belly", (0, -0.4, 0.935, 0.12), (0, 0.0, 0.905, 0.13), (0, 0.35, 0.99, 0.1), wide=1.6, soft=0.12),
        _path("back", (0, -0.42, 1.52, 0.05), (0, -0.3, 1.555, 0.05), (0, -0.05, 1.49, 0.05), (0, 0.25, 1.5, 0.06), (0, 0.5, 1.545, 0.07), soft=0.12),
        _egg("rump", (0, 0.61, 1.31), (0.52, 0.52, 0.5), soft=0.12),
        _path("shoulder", (0.11, -0.32, 1.5, 0.075), (0.185, -0.48, 1.3, 0.125), (0.215, -0.6, 1.1, 0.11), soft=0.1, **m),
        _path("shoulder", (0.185, -0.36, 1.2, 0.115), (0.205, -0.4, 1.02, 0.1), (0.19, -0.42, 0.92, 0.07), soft=0.08, **m),
        _path("front leg", (0.21, -0.58, 1.1, 0.11), (0.21, -0.48, 0.96, 0.1), (0.19, -0.435, 0.84, 0.076), (0.175, -0.43, 0.7, 0.056), (0.17, -0.43, 0.56, 0.047), soft=0.07, color=coat, **m),
        _egg("front leg", (0.17, -0.437, 0.52), (0.1, 0.105, 0.135), soft=0.03, color=dark, **m),
        _path("front leg", (0.17, -0.427, 0.5, 0.042), (0.168, -0.427, 0.38, 0.0335), (0.167, -0.43, 0.25, 0.0345), soft=0.025, color=dark, **m),
        _path("front leg", (0.17, -0.392, 0.49, 0.018), (0.168, -0.39, 0.37, 0.0165), (0.167, -0.393, 0.24, 0.02), soft=0.012, color=dark, **m),
        _egg("front leg", (0.167, -0.428, 0.21), (0.083, 0.1, 0.095), soft=0.03, fur=0.02, color=dark, **m),
        _path("front leg", (0.167, -0.437, 0.2, 0.037), (0.167, -0.47, 0.115, 0.038), soft=0.02, color=dark, **m),
        _path("front hoof", (0.167, -0.47, 0.105, 0.05), (0.167, -0.487, 0.05, 0.058), (0.167, -0.502, -0.01, 0.066), soft=0.008, **hoof, **m),
        _path("thigh", (0.13, 0.56, 1.36, 0.18), (0.18, 0.51, 1.15, 0.19), (0.215, 0.41, 0.98, 0.125), (0.22, 0.37, 0.9, 0.095), wide=0.8, soft=0.1, **m),
        _path("thigh", (0.13, 0.78, 1.28, 0.12), (0.165, 0.765, 1.08, 0.125), (0.19, 0.69, 0.9, 0.095), wide=0.85, soft=0.1, **m),
        _path("hind leg", (0.22, 0.40, 0.93, 0.105), (0.205, 0.52, 0.79, 0.094), (0.188, 0.655, 0.64, 0.062), soft=0.06, color=coat, **m),
        _path("hind leg", (0.195, 0.66, 0.88, 0.05), (0.19, 0.70, 0.74, 0.04), (0.182, 0.748, 0.62, 0.028), soft=0.07, color=coat, **m),
        _path("hind leg", (0.18, 0.755, 0.62, 0.036), (0.18, 0.72, 0.55, 0.055), (0.18, 0.705, 0.48, 0.05), soft=0.035, color=dark, **m),
        _path("hind leg", (0.18, 0.71, 0.5, 0.046), (0.178, 0.692, 0.38, 0.037), (0.177, 0.68, 0.24, 0.037), soft=0.025, color=dark, **m),
        _path("hind leg", (0.179, 0.752, 0.52, 0.02), (0.178, 0.733, 0.38, 0.0175), (0.177, 0.718, 0.24, 0.02), soft=0.012, color=dark, **m),
        _egg("hind leg", (0.177, 0.68, 0.21), (0.087, 0.105, 0.098), soft=0.03, fur=0.02, color=dark, **m),
        _path("hind leg", (0.177, 0.673, 0.2, 0.039), (0.177, 0.64, 0.115, 0.039), soft=0.02, color=dark, **m),
        _path("hind hoof", (0.177, 0.64, 0.105, 0.05), (0.177, 0.623, 0.05, 0.058), (0.177, 0.608, -0.01, 0.065), soft=0.008, **hoof, **m),
        # Neck: deep and narrow.
        _path("neck", (0, -1.05, 1.92, 0.1), (0, -0.94, 1.8, 0.14), (0, -0.78, 1.6, 0.19), (0, -0.6, 1.38, 0.24), wide=0.56, soft=0.08, fur=0.012, color=coat),
        _path("mane", (0, -1.09, 2.045, 0.022), (0, -0.98, 2.0, 0.026), (0, -0.82, 1.855, 0.028), (0, -0.62, 1.68, 0.03), (0, -0.45, 1.58, 0.025), soft=0.05, hair_way=[1.0, 0.25, -0.35], **hair),
        _path("throat", (0, -1.05, 1.79, 0.05), (0, -0.94, 1.6, 0.065), (0, -0.8, 1.33, 0.09), soft=0.07),
        _path("tail", (0, 0.855, 1.475, 0.034), (0, 0.925, 1.4, 0.03), (0, 0.955, 1.25, 0.025), (0, 0.955, 1.08, 0.012), soft=0.04, fur=0.65, color=dark, hair_way=[0, 0.35, -1.0]),
        # Head: long, with a straight profile, a wide jaw and a soft muzzle.
        _path("head", (0, -1.455, 1.625, 0.056), (0, -1.36, 1.71, 0.062), (0, -1.25, 1.83, 0.082), (0, -1.16, 1.93, 0.094), (0, -1.08, 1.985, 0.075), wide=0.86, soft=0.05, fur=0.007, color=coat),
        _path("jaw", (0, -1.38, 1.6, 0.04), (0, -1.27, 1.665, 0.062), (0, -1.15, 1.765, 0.1), wide=0.68, soft=0.05, fur=0.008, color=coat),
        _egg("cheek", (0.05, -1.135, 1.81), (0.075, 0.23, 0.25), soft=0.045, fur=0.008, color=coat, turn=[-40, 0, 0], **m),
        _path("cheek", (0.052, -1.33, 1.755, 0.012), (0.068, -1.24, 1.83, 0.014), (0.076, -1.16, 1.89, 0.013), soft=0.03, **m),
        _egg("brow", (0.078, -1.19, 1.915), (0.045, 0.085, 0.04), soft=0.025, turn=[40, 0, 0], **m),
        _egg("nostril wing", (0.034, -1.468, 1.632), (0.052, 0.072, 0.082), soft=0.022, fur=0.004, color="#231510", turn=[-20, 0, 0], **m),
        _egg("lips", (0, -1.482, 1.583), (0.092, 0.082, 0.07), soft=0.025, fur=0.004, color="#231510"),
        _egg("chin", (0, -1.42, 1.55), (0.072, 0.085, 0.056), soft=0.02, fur=0.006, color="#231510"),
        _path("nostrils", (0.046, -1.5, 1.665, 0.007), (0.052, -1.512, 1.642, 0.0125), (0.042, -1.522, 1.62, 0.009), cut=True, on_skin=True, soft=0.008, color="#0A0605", fur=0.0, **m),
        _path("mouth", (0, -1.52, 1.553, 0.003), (0.034, -1.49, 1.556, 0.004), (0.046, -1.43, 1.58, 0.004), (0.045, -1.365, 1.625, 0.003), cut=True, on_skin=True, soft=0.008, color="#0E0807", fur=0.0, **m),
        _path("ears", (0.05, -1.09, 2.195, 0.007), (0.06, -1.09, 2.15, 0.021), (0.056, -1.083, 2.09, 0.028), (0.046, -1.07, 2.03, 0.023), wide=1.2, soft=0.03, fur=0.009, color=coat, **m),
        _path("inside of the ears", (0.057, -1.112, 2.17, 0.009), (0.065, -1.125, 2.13, 0.02), (0.062, -1.122, 2.085, 0.018), wide=1.0, cut=True, soft=0.012, fur=0.012, color="#1E130E", **m),
    ]
    return {"forms": f, "tall": 1.6, "stands": True, "eyes": [{"at": [0.0745, -1.205, 1.872], "radius": 0.0215, "look": [0.95, -0.5, 0.1], "slant": -18, "open": 1.05, "iris": 2.3, "pupil": "WIDE", "shade": [0.06, 0.028, 0.012]}]}


def like(kind):
    """The forms of an animal: ``forms``, ``eyes``, and ``tall``, its height at the shoulder."""
    made = {"DOG": _dog, "WOLF": lambda: _dog(wolf=True), "CAT": _cat, "TIGER": lambda: _big_cat("TIGER"), "LION": lambda: _big_cat("LION"), "HORSE": _horse}.get(kind)
    if made is None:
        raise ToolError("ready-made are {:s}. For any other, give forms: begin from the nearest of them and change what differs".format(", ".join(KINDS)))
    return made()


# -----------------------------------------------------------------------------
# Where their joints are, on the left side, for beasts.py

PAIRS = {"hip", "knee", "heel", "hind ball", "hind toe", "blade", "shoulder", "elbow", "wrist", "front ball", "front toe", "ear", "ear tip"}
_DOG = {
    "loin": (0, 0.16, 0.515), "back": (0, -0.03, 0.525), "neck": (0, -0.21, 0.50), "nape": (0, -0.30, 0.60), "poll": (0, -0.375, 0.685), "nose": (0, -0.612, 0.672),
    "ear": (0.045, -0.405, 0.725), "ear tip": (0.069, -0.445, 0.606),
    "blade": (0.05, -0.14, 0.53), "shoulder": (0.083, -0.235, 0.40), "elbow": (0.084, -0.155, 0.318), "wrist": (0.0725, -0.168, 0.135), "front ball": (0.0725, -0.207, 0.022),
    "front toe": (0.0725, -0.252, 0.014), "hip": (0.055, 0.235, 0.465), "knee": (0.09, 0.137, 0.305), "heel": (0.0765, 0.316, 0.172), "hind ball": (0.0755, 0.270, 0.022),
    "hind toe": (0.0755, 0.222, 0.013)}
_CAT = {
    "loin": (0, 0.085, 0.218), "back": (0, -0.015, 0.222), "neck": (0, -0.10, 0.212), "nape": (0, -0.13, 0.236), "poll": (0, -0.158, 0.268), "nose": (0, -0.243, 0.268),
    "ear": (0.0255, -0.185, 0.30), "ear tip": (0.036, -0.188, 0.343),
    "blade": (0.024, -0.078, 0.228), "shoulder": (0.04, -0.124, 0.167), "elbow": (0.0405, -0.083, 0.132), "wrist": (0.0335, -0.087, 0.047), "front ball": (0.0335, -0.101, 0.011),
    "front toe": (0.0335, -0.12, 0.007), "hip": (0.028, 0.125, 0.19), "knee": (0.045, 0.073, 0.121), "heel": (0.038, 0.159, 0.063), "hind ball": (0.0375, 0.130, 0.011),
    "hind toe": (0.0375, 0.1105, 0.007)}
_BIG_CAT = {
    **{key: tuple(v * 4.1 for v in at) for key, at in _CAT.items()}, "neck": (0, -0.42, 0.90), "nape": (0, -0.55, 1.0), "poll": (0, -0.68, 1.09), "nose": (0, -1.04, 1.10),
    "ear": (0.10, -0.74, 1.175), "ear tip": (0.128, -0.735, 1.268)}
_HORSE = {
    "loin": (0, 0.40, 1.42), "back": (0, 0.02, 1.44), "neck": (0, -0.52, 1.38), "nape": (0, -0.78, 1.64), "poll": (0, -1.07, 1.98), "nose": (0, -1.50, 1.62),
    "ear": (0.046, -1.07, 2.03), "ear tip": (0.05, -1.09, 2.195),
    "blade": (0.10, -0.34, 1.46), "shoulder": (0.215, -0.60, 1.09), "elbow": (0.20, -0.42, 0.93), "wrist": (0.17, -0.432, 0.52), "front ball": (0.167, -0.43, 0.21),
    "front toe": (0.167, -0.555, 0.01), "hip": (0.15, 0.60, 1.27), "knee": (0.22, 0.38, 0.93), "heel": (0.18, 0.735, 0.56), "hind ball": (0.177, 0.68, 0.21),
    "hind toe": (0.177, 0.575, 0.01)}


def joints(kind):
    """Where an animal bends, at its usual size: one place for each joint, and for the tail the line of its bones."""
    at = dict({"DOG": _DOG, "WOLF": {**_DOG, "ear": (0.046, -0.398, 0.738), "ear tip": (0.062, -0.402, 0.806)}, "CAT": _CAT, "TIGER": _BIG_CAT, "LION": _BIG_CAT, "HORSE": _HORSE}[kind])
    tail = next(form["path"] for form in like(kind)["forms"] if form["part"] == "tail")
    return {**at, "tail": [tuple(p[:3]) for p in tail]}
