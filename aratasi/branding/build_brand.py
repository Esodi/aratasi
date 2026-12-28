#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Aratasi contributors
# SPDX-License-Identifier: GPL-2.0-or-later
"""
Generate every Aratasi brand asset from one set of geometry.

    python aratasi/branding/build_brand.py            # masters + previews
    python aratasi/branding/build_brand.py --install  # also write into release/

Requires Pillow. All artwork is drawn here: no third-party images or fonts.
"""

import argparse
import math
import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

# -----------------------------------------------------------------------------
# Palette

SUMI = "#111619"  # ink, primary background
WASHI = "#F3F1EA"  # paper, primary light
MOEGI = "#B5E550"  # sprout green, lit faces
WAKATAKE = "#2FB58A"  # young bamboo, shaded faces
MATSU = "#17664F"  # pine, text and shade on light backgrounds
BENI = "#FF5A6E"  # selected vertex, used sparingly

THEMES = {
    #            lit        shade     word      dot    shade opacity
    "dark": (MOEGI, WAKATAKE, WASHI, BENI, 1.0),
    "light": ("#6FAE1F", MATSU, SUMI, BENI, 1.0),
    "mono_white": ("#FFFFFF", "#FFFFFF", "#FFFFFF", "#FFFFFF", 0.58),
    "mono_black": (SUMI, SUMI, SUMI, SUMI, 0.62),
}

# -----------------------------------------------------------------------------
# Shapes: each is (polygon points, svg path data, colour, opacity)


def fmt(v):
    return "{:.2f}".format(v).rstrip("0").rstrip(".")


def poly(points, color, opacity=1.0):
    d = "M" + " L".join("{} {}".format(fmt(x), fmt(y)) for x, y in points) + " Z"
    return (list(points), d, color, opacity)


def circle(cx, cy, r, color, opacity=1.0):
    pts = [(cx + r * math.cos(t), cy + r * math.sin(t))
           for t in (i * math.tau / 72 for i in range(72))]
    d = "M{0} {1} A{2} {2} 0 1 1 {3} {1} A{2} {2} 0 1 1 {0} {1} Z".format(
        fmt(cx - r), fmt(cy), fmt(r), fmt(cx + r))
    return (pts, d, color, opacity)


def transform(shapes, scale, dx, dy):
    out = []
    for pts, d, color, opacity in shapes:
        new_pts = [(x * scale + dx, y * scale + dy) for x, y in pts]
        out.append((new_pts, transform_path(d, scale, dx, dy), color, opacity))
    return out


def transform_path(d, scale, dx, dy):
    tokens = d.replace("M", " M ").replace("L", " L ").replace("A", " A ").replace("Z", " Z ").split()
    out, i, cmd = [], 0, ""
    while i < len(tokens):
        t = tokens[i]
        if t in "MLAZ":
            cmd = t
            out.append(t)
            i += 1
        elif cmd in ("M", "L"):
            out += [fmt(float(t) * scale + dx), fmt(float(tokens[i + 1]) * scale + dy)]
            i += 2
        else:  # Arc: rx ry rotation large sweep x y
            rx, ry, rot, large, sweep, x, y = tokens[i:i + 7]
            out += [fmt(float(rx) * scale), fmt(float(ry) * scale), rot, large, sweep,
                    fmt(float(x) * scale + dx), fmt(float(y) * scale + dy)]
            i += 7
    return " ".join(out)


# -----------------------------------------------------------------------------
# The mark: a forked sprout with folded leaves (100 x 100 design grid).
# A fork that grows something new.

# `lit` and `shade` are the outline points on each side of the midrib, base to tip.
LEAF_R = dict(base=(52, 61), tip=(95, 9), lit=[(51, 32), (69, 15)], shade=[(82, 55), (93, 35)])
LEAF_L = dict(base=(48, 67), tip=(6, 33), lit=[(43, 43), (27, 33)], shade=[(24, 67), (11, 54)])


def mark(theme, vertex=True, stem=4.2):
    lit, shade, _, dot, op = THEMES[theme]
    shapes = []
    for leaf in (LEAF_R, LEAF_L):
        shapes.append(poly([leaf["base"], *leaf["lit"], leaf["tip"]], lit))
        shapes.append(poly([leaf["base"], leaf["tip"], *reversed(leaf["shade"])], shade, op))
    shapes.append(poly([(50 - stem * 0.8, 62), (50, 58), (50, 94), (50 - stem * 1.1, 94)], lit))
    shapes.append(poly([(50, 58), (50 + stem * 0.8, 62), (50 + stem * 1.1, 94), (50, 94)], shade, op))
    if vertex:
        shapes.append(circle(50, 63.5, 6.2, dot))
    return shapes


# -----------------------------------------------------------------------------
# Wordmark: custom geometric lowercase, x-height 100, stroke 18.

W = 18.0


def stroke(segments, color):
    """Outline a centre line made of ('line', x0,y0,x1,y1) / ('arc', cx,cy,r,a0,a1)."""
    shapes = []
    for seg in segments:
        h = W / 2
        if seg[0] == "line":
            _, x0, y0, x1, y1 = seg
            length = math.hypot(x1 - x0, y1 - y0)
            nx, ny = -(y1 - y0) / length * h, (x1 - x0) / length * h
            shapes.append(poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                                (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color))
            continue
        _, cx, cy, r, a0, a1 = seg
        # Split long arcs so SVG arc commands stay unambiguous.
        parts = max(1, math.ceil(abs(a1 - a0) / 150))
        for p in range(parts):
            s = a0 + (a1 - a0) * p / parts
            e = a0 + (a1 - a0) * (p + 1) / parts
            sweep = 1 if e > s else 0
            steps = max(2, int(abs(e - s) / 3))
            angles = [math.radians(s + (e - s) * i / steps) for i in range(steps + 1)]
            outer, inner = r + h, r - h
            pts = [(cx + outer * math.cos(a), cy + outer * math.sin(a)) for a in angles]
            pts += [(cx + inner * math.cos(a), cy + inner * math.sin(a)) for a in reversed(angles)]

            def at(radius, a):
                return "{} {}".format(fmt(cx + radius * math.cos(a)), fmt(cy + radius * math.sin(a)))

            d = "M{} A{} {} 0 0 {} {} L{} A{} {} 0 0 {} {} Z".format(
                at(outer, angles[0]), fmt(outer), fmt(outer), sweep, at(outer, angles[-1]),
                at(inner, angles[-1]), fmt(inner), fmt(inner), 1 - sweep, at(inner, angles[0]))
            shapes.append((pts, d, color, 1.0))
    return shapes


def glyph(ch, theme):
    _, _, word, dot, _ = THEMES[theme]
    if ch == "a":
        return stroke([("arc", 50, 50, 41, 0, 360), ("line", 91, 0, 91, 100)], word), 100
    if ch == "r":
        return stroke([("line", 9, 0, 9, 100), ("arc", 50, 50, 41, 180, 300)], word), 75
    if ch == "t":
        return stroke([("line", 29, -30, 29, 66), ("arc", 54, 66, 25, 180, 90),
                       ("line", 54, 91, 66, 91), ("line", 0, 9, 64, 9)], word), 66
    if ch == "s":
        return stroke([("line", 50, 9, 29.5, 9), ("arc", 29.5, 29.5, 20.5, 270, 90),
                       ("line", 29.5, 50, 35.5, 50), ("arc", 35.5, 70.5, 20.5, 270, 450),
                       ("line", 35.5, 91, 12, 91)], word), 65
    if ch == "i":
        shapes = stroke([("line", 9, 0, 9, 100)], word)
        shapes.append(circle(9, -26, 11.5, dot))  # The selected vertex again.
        return shapes, 18
    raise ValueError(ch)


KERN = [20, 7, 14, 11, 16, 20]  # Gaps between the letters of "aratasi".


def wordmark(theme):
    shapes, x = [], 0.0
    for i, ch in enumerate("aratasi"):
        g, advance = glyph(ch, theme)
        shapes += transform(g, 1.0, x, 0.0)
        x += advance + (KERN[i] if i < len(KERN) else 0)
    return shapes, x + 2.5  # The dot on the "i" is wider than its stem.


# -----------------------------------------------------------------------------
# Lockups, returned as (shapes, width, height) with origin at the top-left.


def lockup_horizontal(theme):
    scale = 1.7
    m = transform(mark(theme), scale, -7 * scale, 100 - 94 * scale)
    words, width = wordmark(theme)
    text_x = 87 * scale + 42
    shapes = m + transform(words, 1.0, text_x, 0)
    top = 100 - 84 * scale
    return transform(shapes, 1.0, 0, -top), text_x + width, 100 - top


def lockup_stacked(theme):
    words, width = wordmark(theme)
    scale = 3.2
    m = transform(mark(theme), scale, width / 2 - 50.5 * scale, -10 * scale)
    height_mark = 84 * scale
    shapes = m + transform(words, 1.0, 0, height_mark + 95)
    return shapes, width, height_mark + 95 + 100


# -----------------------------------------------------------------------------
# Writers


def svg(shapes, width, height, background=None):
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="{0}" height="{1}" viewBox="0 0 {0} {1}">'.format(
        fmt(width), fmt(height))]
    if background:
        out.append('<path fill="{}" d="M0 0 L{} 0 L{} {} L0 {} Z"/>'.format(
            background, fmt(width), fmt(width), fmt(height), fmt(height)))
    for _, d, color, opacity in shapes:
        extra = "" if opacity >= 1 else ' fill-opacity="{}"'.format(opacity)
        out.append('<path fill="{}"{} d="{}"/>'.format(color, extra, d))
    out.append("</svg>")
    return "\n".join(out) + "\n"


def rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def paint(image, shapes, ss):
    """Composite shapes onto an RGBA image that is `ss` times the design size."""
    for pts, _, color, opacity in shapes:
        xs = [x * ss for x, _ in pts]
        ys = [y * ss for _, y in pts]
        x0, y0 = int(min(xs)) - 2, int(min(ys)) - 2
        layer = Image.new("RGBA", (int(max(xs)) - x0 + 3, int(max(ys)) - y0 + 3), rgb(color) + (0,))
        ImageDraw.Draw(layer).polygon([(x - x0, y - y0) for x, y in zip(xs, ys)],
                                      fill=rgb(color) + (round(255 * opacity),))
        image.alpha_composite(layer, (max(x0, 0), max(y0, 0)), (max(-x0, 0), max(-y0, 0)))


def raster(shapes, width, height, out_width, ss=4):
    scale = out_width / width
    size = (out_width, max(1, round(height * scale)))
    image = Image.new("RGBA", (size[0] * ss, size[1] * ss), (0, 0, 0, 0))
    paint(image, transform(shapes, scale, 0, 0), ss)
    return image.resize(size, Image.LANCZOS)


# -----------------------------------------------------------------------------
# App and file icons


def app_icon_shapes(size):
    """Hand-tuned per size: small icons drop the vertex and thicken the stem."""
    small = size <= 24
    fill = 0.90 if size <= 32 else 0.72
    scale = 256 * fill / 87
    m = mark("dark", vertex=not small, stem=7.0 if small else 4.2)
    return transform(m, scale, 128 - 50.5 * scale, 128 - 52 * scale)


def app_icon(size):
    ss = 4
    big = Image.new("RGBA", (256 * ss, 256 * ss), (0, 0, 0, 0))
    radius = 58 if size > 24 else 46
    ImageDraw.Draw(big).rounded_rectangle(
        [4 * ss, 4 * ss, 252 * ss, 252 * ss], radius=radius * ss,
        fill=rgb(SUMI) + (255,), outline=(52, 74, 68, 255), width=3 * ss)
    paint(big, app_icon_shapes(size), ss)
    return big.resize((size, size), Image.LANCZOS)


def app_icon_svg():
    body = svg(app_icon_shapes(256), 256, 256).split("\n", 1)
    tile = ('<rect x="5.5" y="5.5" width="245" height="245" rx="56.5" fill="{}" '
            'stroke="#344A44" stroke-width="3"/>'.format(SUMI))
    return body[0] + "\n" + tile + "\n" + body[1]


def file_icon(size):
    """Icon for .blend documents (the file format is unchanged)."""
    ss = 4
    big = Image.new("RGBA", (256 * ss, 256 * ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)

    def px(points):
        return [(x * ss, y * ss) for x, y in points]

    page = [(40, 10), (164, 10), (216, 62), (216, 246), (40, 246)]
    draw.polygon(px(page), fill=rgb(WASHI) + (255,))
    draw.line(px(page + [page[0]]), fill=(150, 158, 150, 255), width=4 * ss, joint="curve")
    draw.polygon(px([(164, 10), (216, 62), (164, 62)]), fill=(196, 201, 190, 255))
    scale = (150 if size > 32 else 166) / 87
    m = mark("light", vertex=size > 24, stem=7.0 if size <= 24 else 4.2)
    paint(big, transform(m, scale, 128 - 50.5 * scale, 154 - 52 * scale), ss)
    return big.resize((size, size), Image.LANCZOS)


def save_ico(path, render):
    sizes = [256, 128, 64, 48, 40, 32, 24, 20, 16]
    images = [render(s) for s in sizes]
    images[0].save(path, format="ICO", sizes=[(s, s) for s in sizes], append_images=images[1:])


# -----------------------------------------------------------------------------
# Splash art: a low-poly landscape with a faceted sprout, rendered from scratch.


def mix(a, b, t):
    t = min(max(t, 0.0), 1.0)
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))


def splash(width=1000, height=500, ss=3):
    rng = random.Random(1962)
    w, h = width * ss, height * ss
    sky_top, sky_low = (13, 17, 20), (24, 58, 52)
    horizon = h * 0.50

    image = Image.new("RGB", (w, h), sky_top)
    draw = ImageDraw.Draw(image)
    for y in range(h):
        draw.line([(0, y), (w, y)], fill=mix(sky_top, sky_low, (y / horizon) ** 2.2))
    image = image.convert("RGBA")

    def glow(cx, cy, rx, ry, color, alpha):
        layer = Image.new("RGBA", image.size, color + (0,))
        ImageDraw.Draw(layer).ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=color + (alpha,))
        image.alpha_composite(layer.filter(ImageFilter.GaussianBlur(rx * 0.45)))

    glow(w * 0.70, horizon * 0.80, w * 0.20, h * 0.30, rgb(WAKATAKE), 105)

    # Terrain: a jittered grid of triangles, projected and flat shaded.
    cols, rows = 46, 30
    verts = []
    for j in range(rows + 1):
        z = 7.0 * (1.085 ** j)
        row = []
        for i in range(cols + 1):
            x = (i / cols - 0.5) * 120 + rng.uniform(-0.8, 0.8)
            ridge = min(abs(x - 9.0) / 26.0, 1.0)  # A valley under the sprout.
            y = ridge * (2.4 * math.sin(x * 0.19 + z * 0.07) + 2.0 * math.sin(z * 0.16 - x * 0.09) + 2.6)
            y *= 1.0 + max(z - 24.0, 0.0) / 26.0  # Taller ridges in the distance.
            y += rng.uniform(-0.55, 0.55)
            row.append((x, y, z + rng.uniform(-0.3, 0.3)))
        verts.append(row)

    focal, cam_y = w * 0.72, 7.0

    def project(p):
        x, y, z = p
        return (w / 2 + focal * x / z, horizon + focal * (cam_y - y) / z * 0.62)

    light = (-0.55, 0.72, -0.42)
    length = math.sqrt(sum(c * c for c in light))
    light = tuple(c / length for c in light)
    ground_dark, ground_lit, haze = (12, 24, 24), (52, 122, 92), (23, 55, 50)

    faces = []
    for j in range(rows):
        for i in range(cols):
            a, b = verts[j][i], verts[j][i + 1]
            c, d = verts[j + 1][i + 1], verts[j + 1][i]
            faces += [(a, b, c), (a, c, d)]
    faces.sort(key=lambda f: -sum(p[2] for p in f))
    draw = ImageDraw.Draw(image)
    for a, b, c in faces:
        u = [b[k] - a[k] for k in range(3)]
        v = [c[k] - a[k] for k in range(3)]
        n = [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]]
        if n[1] < 0:
            n = [-k for k in n]
        size = math.sqrt(sum(k * k for k in n)) or 1.0
        lambert = max(sum(n[k] / size * light[k] for k in range(3)), 0.0)
        depth = sum(p[2] for p in (a, b, c)) / 3
        color = mix(ground_dark, ground_lit, lambert ** 1.6 + rng.uniform(-0.04, 0.04))
        color = mix(color, haze, (depth - 14) / 55)
        pts = [project(a), project(b), project(c)]
        draw.polygon(pts, fill=color + (255,), outline=color + (255,))

    # The sprout: the mark's leaves, subdivided into crystalline facets.
    scale = 4.25 * ss
    ox, oy = w * 0.70 - 50 * scale, h * 0.94 - 94 * scale

    def at(p):
        return (p[0] * scale + ox, p[1] * scale + oy)

    glow(at((50, 94))[0], at((50, 94))[1], 46 * scale, 6 * scale, (6, 12, 12), 215)
    glow(at((66, 34))[0], at((66, 34))[1], 30 * scale, 26 * scale, rgb(MOEGI), 46)
    draw = ImageDraw.Draw(image)

    def middle(p, q):
        return ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)

    def facets(a, b, c, depth):
        if depth == 0:
            return [(a, b, c)]
        ab, bc, ca = middle(a, b), middle(b, c), middle(c, a)
        return (facets(a, ab, ca, depth - 1) + facets(ab, b, bc, depth - 1)
                + facets(ca, bc, c, depth - 1) + facets(ab, bc, ca, depth - 1))

    def half(leaf, side):
        """Facet one side of a leaf as a fan of subdivided triangles from its base."""
        ring = [*leaf[side], leaf["tip"]]
        return [t for p, q in zip(ring, ring[1:]) for t in facets(leaf["base"], p, q, 1)]

    def face(leaf, side, near, far):
        a, b = leaf["base"], leaf["tip"]
        for tri in half(leaf, side):
            cx = sum(p[0] for p in tri) / 3
            cy = sum(p[1] for p in tri) / 3
            along = math.hypot(cx - a[0], cy - a[1]) / math.hypot(b[0] - a[0], b[1] - a[1])
            color = mix(near, far, along + rng.uniform(-0.22, 0.22))
            draw.polygon([at(p) for p in tri], fill=color + (255,), outline=color + (255,))

    for leaf in (LEAF_R, LEAF_L):
        face(leaf, "lit", (126, 196, 74), (214, 244, 128))
        face(leaf, "shade", (20, 104, 84), (66, 196, 150))
    for tri, color in (([(46.6, 62), (50, 58), (50, 94), (45.4, 94)], (143, 201, 76)),
                       ([(50, 58), (53.4, 62), (54.6, 94), (50, 94)], (31, 128, 99))):
        draw.polygon([at(p) for p in tri], fill=color + (255,))

    # Edit-mode wireframe on one face, with a single selected vertex.
    wire = Image.new("RGBA", image.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(wire)
    mesh = half(LEAF_R, "shade")
    for tri in mesh:
        pen.line([at(p) for p in tri + (tri[0],)], fill=rgb(WASHI) + (120,), width=ss)
    for p in {(round(p[0], 3), round(p[1], 3)) for tri in mesh for p in tri}:
        x, y = at(p)
        pen.ellipse([x - 2.6 * ss, y - 2.6 * ss, x + 2.6 * ss, y + 2.6 * ss], fill=rgb(WASHI) + (235,))
    image.alpha_composite(wire)
    vx, vy = at((50, 63.5))
    glow(vx, vy, 26 * ss, 26 * ss, rgb(BENI), 190)
    ImageDraw.Draw(image).ellipse([vx - 13 * ss, vy - 13 * ss, vx + 13 * ss, vy + 13 * ss],
                                  fill=rgb(BENI) + (255,))

    # Lockup, top left. Blender draws the version string at the top right.
    shapes, lw, lh = lockup_horizontal("dark")
    logo_scale = 300 / lw
    paint(image, transform(shapes, logo_scale, 40, 40), ss)

    return image.resize((width, height), Image.LANCZOS)


# -----------------------------------------------------------------------------


def icon_canvas(shapes, src_w, src_h, width, height, margin):
    """Centre shapes on a canvas of the size Blender's own SVG icon uses."""
    scale = min((width - 2 * margin) / src_w, (height - 2 * margin) / src_h)
    placed = transform(shapes, scale, (width - src_w * scale) / 2, (height - src_h * scale) / 2)
    return svg(placed, width, height)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", action="store_true", help="write assets into release/")
    args = parser.parse_args()

    svg_dir, png_dir = HERE / "svg", HERE / "png"
    svg_dir.mkdir(exist_ok=True)
    png_dir.mkdir(exist_ok=True)

    mark_only = transform(mark("mono_white"), 1.0, -7, -10)
    for theme in THEMES:
        m = transform(mark(theme), 1.0, -7, -10)
        (svg_dir / "mark_{}.svg".format(theme)).write_text(svg(m, 87, 84), encoding="utf-8")
        for name, build in (("lockup", lockup_horizontal), ("stacked", lockup_stacked)):
            shapes, width, height = build(theme)
            (svg_dir / "{}_{}.svg".format(name, theme)).write_text(svg(shapes, width, height), encoding="utf-8")
    (svg_dir / "app_icon.svg").write_text(app_icon_svg(), encoding="utf-8")

    for theme, name in (("dark", "lockup_on_dark"), ("light", "lockup_on_light")):
        shapes, width, height = lockup_horizontal(theme)
        art = raster(shapes, width, height, 900)
        sheet = Image.new("RGBA", (art.width + 120, art.height + 120),
                          rgb(SUMI if theme == "dark" else WASHI) + (255,))
        sheet.alpha_composite(art, (60, 60))
        sheet.save(png_dir / "{}.png".format(name))
    splash_image = splash()
    splash_image.save(png_dir / "splash.png")
    app_icon(256).save(png_dir / "app_icon_256.png")
    file_icon(256).save(png_dir / "file_icon_256.png")
    save_ico(png_dir / "aratasi.ico", app_icon)
    # The macOS icon, each size drawn for itself.
    app_icon(1024).save(png_dir / "aratasi.icns", append_images=[app_icon(s) for s in (16, 32, 64, 128, 256, 512)])

    if not args.install:
        return

    # The logo button in the top bar (square, so it is not stretched).
    interface = ROOT / "scripts" / "startup" / "ui_aratasi" / "assets"
    interface.mkdir(parents=True, exist_ok=True)
    raster(transform(mark("dark"), 1.0, -7, -8.5), 87, 87, 64).save(interface / "mark.png")

    datafiles = ROOT / "release" / "datafiles"
    splash_image.save(datafiles / "splash.png")
    # Same file names, canvas sizes and icon identifiers as upstream, so add-ons
    # using icon='BLENDER' keep working and upstream merges stay simple.
    (datafiles / "icons_svg" / "blender.svg").write_text(
        icon_canvas(mark_only, 87, 84, 1800, 1500, 40), encoding="utf-8")
    shapes, width, height = lockup_horizontal("mono_white")
    (datafiles / "icons_svg" / "blender_logo_large.svg").write_text(
        icon_canvas(shapes, width, height, 5236, 1600, 120), encoding="utf-8")
    save_ico(ROOT / "release" / "windows" / "icons" / "winblender.ico", app_icon)
    save_ico(ROOT / "release" / "windows" / "icons" / "winblenderfile.ico", file_icon)
    freedesktop = ROOT / "release" / "freedesktop" / "icons"
    (freedesktop / "scalable" / "apps" / "blender.svg").write_text(app_icon_svg(), encoding="utf-8")
    (freedesktop / "symbolic" / "apps" / "blender-symbolic.svg").write_text(
        icon_canvas(mark_only, 87, 84, 16, 16, 0.5), encoding="utf-8")


if __name__ == "__main__":
    main()
