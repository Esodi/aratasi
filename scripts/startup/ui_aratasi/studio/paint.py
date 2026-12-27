# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Drawing: rounded shapes with soft shadows, words in three sizes, pictures and lines.

A :class:`Painter` collects what to draw and :meth:`Painter.flush` draws it. Within a layer the
order is shapes, lines, pictures, words, so one card needs one layer and few draw calls.
Coordinates are pixels from the lower left corner of the 3D view.
"""

import functools
import os

import blf
import gpu
from gpu_extras.batch import batch_for_shader

from . import look

_FONT_FOLDER = os.path.join(os.path.dirname(__file__), "fonts")
_fonts = {}
_shaders = {}


# -----------------------------------------------------------------------------
# Words

def _font(bold, text):
    # Our font covers Latin letters. Names in other scripts use the program's own font,
    # which falls back to one that has them.
    if any(ord(ch) > 0x24F and not 0x2000 <= ord(ch) <= 0x22FF for ch in text):
        return 0
    found = _fonts.get(bold)
    if found is None:
        path = os.path.join(_FONT_FOLDER, "AratasiSans-{:s}.ttf".format("Bold" if bold else "Regular"))
        found = blf.load(path) if os.path.exists(path) else 0
        _fonts[bold] = found = max(found, 0)
    return found


@functools.lru_cache(maxsize=4096)
def text_width(text, size, bold=False):
    font = _font(bold, text)
    blf.size(font, size)
    return blf.dimensions(font, text)[0]


@functools.lru_cache(maxsize=1024)
def fit(text, size, bold, width):
    """``text``, or its beginning and an ellipsis when it is wider than ``width``."""
    if text_width(text, size, bold) <= width:
        return text
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if text_width(text[:middle].rstrip() + "…", size, bold) <= width:
            low = middle
        else:
            high = middle - 1
    return text[:low].rstrip() + "…" if low else "…"


@functools.lru_cache(maxsize=512)
def wrap(text, size, width, bold=False):
    """Lines of ``text`` no wider than ``width``. Words longer than a line are cut."""
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            candidate = word if not line else line + " " + word
            if text_width(candidate, size, bold) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            while text_width(word, size, bold) > width and len(word) > 1:
                cut = len(word) - 1
                while cut > 1 and text_width(word[:cut], size, bold) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line)
    return tuple(lines)


# -----------------------------------------------------------------------------
# Shaders

def _shape_shader():
    found = _shaders.get("shape")
    if found is not None:
        return found
    passed = gpu.types.GPUStageInterfaceInfo("aratasi_shape")
    passed.smooth('VEC2', "at")
    passed.flat('VEC4', "box")
    passed.flat('VEC4', "fill")
    passed.flat('VEC4', "edge")
    passed.flat('VEC3', "form")
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', "ModelViewProjectionMatrix")
    info.vertex_in(0, 'VEC2', "pos")
    info.vertex_in(1, 'VEC4', "a_box")
    info.vertex_in(2, 'VEC4', "a_fill")
    info.vertex_in(3, 'VEC4', "a_edge")
    info.vertex_in(4, 'VEC3', "a_form")  # Corner radius, blur, edge width.
    info.vertex_out(passed)
    info.fragment_out(0, 'VEC4', "fragColor")
    info.vertex_source("""
void main()
{
  at = pos;
  box = a_box;
  fill = a_fill;
  edge = a_edge;
  form = a_form;
  gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
}
""")
    info.fragment_source("""
void main()
{
  vec2 half_size = box.zw * 0.5;
  vec2 q = abs(at - (box.xy + half_size)) - half_size + vec2(form.x);
  float d = length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - form.x;
  if (form.y > 0.0) {
    float t = clamp(0.5 - d / (2.0 * form.y), 0.0, 1.0);
    fragColor = vec4(fill.rgb, fill.a * t * t * (3.0 - 2.0 * t));
    return;
  }
  float inside = clamp(0.5 - d, 0.0, 1.0);
  vec4 color = fill;
  if (form.z > 0.0) {
    float rim = clamp(d + form.z + 0.5, 0.0, 1.0) * edge.a;
    color = vec4(mix(fill.rgb, edge.rgb, fill.a > 0.0 ? rim : 1.0), max(fill.a, rim));
  }
  fragColor = vec4(color.rgb, color.a * inside);
}
""")
    _shaders["shape"] = found = gpu.shader.create_from_info(info)
    return found


def _picture_shader():
    found = _shaders.get("picture")
    if found is not None:
        return found
    passed = gpu.types.GPUStageInterfaceInfo("aratasi_picture")
    passed.smooth('VEC2', "at")
    passed.smooth('VEC2', "uv")
    info = gpu.types.GPUShaderCreateInfo()
    info.push_constant('MAT4', "ModelViewProjectionMatrix")
    info.push_constant('VEC4', "box")
    info.push_constant('VEC4', "form")  # Corner radius, opacity, whether the pixels are sRGB, unused.
    info.sampler(0, 'FLOAT_2D', "image")
    info.vertex_in(0, 'VEC2', "pos")
    info.vertex_in(1, 'VEC2', "a_uv")
    info.vertex_out(passed)
    info.fragment_out(0, 'VEC4', "fragColor")
    info.vertex_source("""
void main()
{
  at = pos;
  uv = a_uv;
  gl_Position = ModelViewProjectionMatrix * vec4(pos, 0.0, 1.0);
}
""")
    # Pixels are premultiplied by their opacity.
    info.fragment_source("""
void main()
{
  vec2 half_size = box.zw * 0.5;
  vec2 q = abs(at - (box.xy + half_size)) - half_size + vec2(form.x);
  float d = length(max(q, vec2(0.0))) + min(max(q.x, q.y), 0.0) - form.x;
  float inside = form.x > 0.0 ? clamp(0.5 - d, 0.0, 1.0) : 1.0;
  vec4 color = texture(image, uv);
  if (form.z > 0.5 && color.a > 0.0) {
    vec3 c = clamp(color.rgb / color.a, 0.0, 1.0);
    c = mix(c / 12.92, pow((c + vec3(0.055)) / 1.055, vec3(2.4)), step(vec3(0.04045), c));
    color.rgb = c * color.a;
  }
  fragColor = color * inside * form.y;
}
""")
    _shaders["picture"] = found = gpu.shader.create_from_info(info)
    return found


# -----------------------------------------------------------------------------
# Painter

class _Layer:
    __slots__ = ("shapes", "lines", "pictures", "words", "clip")

    def __init__(self, clip=None):
        self.shapes = []
        self.lines = []
        self.pictures = []
        self.words = []
        self.clip = clip


class Painter:
    def __init__(self, width, height, scale):
        self.width = width
        self.height = height
        self.scale = scale
        self.fade = 1.0  # Everything drawn while this is set gets this much opacity.
        self._clip = None
        self._layers = [_Layer()]

    def layer(self):
        """Start a new layer: what follows is drawn over everything before."""
        self._layers.append(_Layer(self._clip))

    def clip(self, box=None):
        """Show the following only inside ``(x, y, width, height)``, or everywhere again."""
        self._clip = box
        self.layer()

    def _paint(self, color, alpha):
        return look.linear(color, alpha * self.fade)

    def rect(self, x, y, w, h, color="paper", radius=0.0, *, alpha=1.0, edge=None, edge_width=1.0):
        radius = min(radius, w / 2, h / 2)
        fill = self._paint(color, alpha) if color is not None else (0.0, 0.0, 0.0, 0.0)
        rim = self._paint(edge, alpha) if edge is not None else (0.0, 0.0, 0.0, 0.0)
        self._layers[-1].shapes.append(
            (x, y, w, h, fill, rim, radius, 0.0, edge_width if edge is not None else 0.0))

    def shadow(self, x, y, w, h, radius, blur, alpha=0.18, drop=0.0):
        fill = (0.02, 0.03, 0.03, alpha * self.fade)
        self._layers[-1].shapes.append((x, y - drop, w, h, fill, (0, 0, 0, 0), min(radius, w / 2, h / 2), blur, 0.0))

    def sheet(self, x, y, w, h, radius=None, *, color="paper", lift=1.0):
        """A card: paper with one soft shadow."""
        s = self.scale
        radius = 16 * s if radius is None else radius
        self.shadow(x, y, w, h, radius, 22 * s * lift, 0.16, 6 * s * lift)
        self.shadow(x, y, w, h, radius, 3 * s, 0.10, 1 * s)
        self.rect(x, y, w, h, color, radius)

    def line(self, points, width=1.0, color="line", *, alpha=1.0, closed=False):
        if len(points) > 1:
            # Unlike ours, this built-in shader takes colours as a hex code writes them.
            self._layers[-1].lines.append((tuple(points), width, look.color(color, alpha * self.fade), closed))

    def text(self, x, y, text, size=14, color="ink", *, bold=False, align='LEFT', width=None, alpha=1.0):
        """One line of words with its baseline at ``y``. Returns how wide it is."""
        pixels = round(size * self.scale, 1)
        if width is not None:
            text = fit(text, pixels, bold, width)
        length = text_width(text, pixels, bold)
        if align == 'RIGHT':
            x -= length
        elif align == 'CENTER':
            x -= length / 2
        self._layers[-1].words.append((x, y, text, pixels, look.color(color, alpha * self.fade), bold))
        return length

    def paragraph(self, x, top, text, width, size=14, color="ink", *, bold=False, leading=1.4, lines=None, alpha=1.0):
        """Wrapped words from ``top`` down. Returns the height they take."""
        pixels = round(size * self.scale, 1)
        found = wrap(text, pixels, width, bold)
        if lines is not None and len(found) > lines:
            found = found[:lines - 1] + (fit(" ".join(found[lines - 1:]), pixels, bold, width),)
        step = pixels * leading
        for index, line in enumerate(found):
            self.text(x, top - pixels * 0.95 - index * step, line, size, color, bold=bold, alpha=alpha)
        return len(found) * step

    def paragraph_height(self, text, width, size=14, *, bold=False, leading=1.4):
        pixels = round(size * self.scale, 1)
        return len(wrap(text, pixels, width, bold)) * pixels * leading

    def picture(self, texture, x, y, w, h, *, radius=0.0, alpha=1.0, crop=(0.0, 0.0, 1.0, 1.0), encoded=False):
        if texture is not None:
            self._layers[-1].pictures.append(
                (texture, round(x), round(y), w, h, radius, alpha * self.fade, crop, encoded))

    def icon(self, name, x, y, size, style='PLAIN', *, alpha=1.0):
        """One of our own icons, sharp at any size."""
        from . import glyphs
        pixels = max(int(round(size)), 1)
        self.picture(glyphs.texture(name, pixels, style), x, y, pixels, pixels, alpha=alpha)

    # -- Drawing --------------------------------------------------------------

    def flush(self):
        gpu.state.depth_test_set('NONE')
        for layer in self._layers:
            gpu.state.blend_set('ALPHA')  # Drawing words leaves it off.
            if layer.clip is not None:
                x, y, w, h = layer.clip
                gpu.state.scissor_test_set(True)
                gpu.state.scissor_set(int(x), int(y), max(int(w), 1), max(int(h), 1))
            if layer.shapes:
                self._draw_shapes(layer.shapes)
            for line in layer.lines:
                self._draw_line(*line)
            if layer.pictures:
                gpu.state.blend_set('ALPHA_PREMULT')
                for picture in layer.pictures:
                    self._draw_picture(*picture)
                gpu.state.blend_set('ALPHA')
            for x, y, text, size, color, bold in layer.words:
                font = _font(bold, text)
                blf.size(font, size)
                blf.color(font, *color)
                blf.position(font, round(x), round(y), 0)
                blf.draw(font, text)
            if layer.clip is not None:
                gpu.state.scissor_test_set(False)
        gpu.state.blend_set('NONE')

    @staticmethod
    def _draw_shapes(shapes):
        position, box, fill, edge, form, indices = [], [], [], [], [], []
        for x, y, w, h, inner, rim, radius, blur, edge_width in shapes:
            if w <= 0 or h <= 0:
                continue
            margin = blur + 1.5
            first = len(position)
            position += ((x - margin, y - margin), (x + w + margin, y - margin),
                         (x + w + margin, y + h + margin), (x - margin, y + h + margin))
            box += ((x, y, w, h),) * 4
            fill += (inner,) * 4
            edge += (rim,) * 4
            form += ((radius, blur, edge_width),) * 4
            indices += ((first, first + 1, first + 2), (first, first + 2, first + 3))
        if not position:
            return
        shader = _shape_shader()
        batch_for_shader(
            shader, 'TRIS',
            {"pos": position, "a_box": box, "a_fill": fill, "a_edge": edge, "a_form": form},
            indices=indices).draw(shader)

    @staticmethod
    def _draw_line(points, width, color, closed):
        shader = gpu.shader.from_builtin('POLYLINE_UNIFORM_COLOR')
        shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
        shader.uniform_float("lineWidth", width)
        shader.uniform_float("color", color)
        batch_for_shader(
            shader, 'LINE_LOOP' if closed else 'LINE_STRIP',
            {"pos": [(p[0], p[1], 0.0) for p in points]}).draw(shader)

    @staticmethod
    def _draw_picture(texture, x, y, w, h, radius, alpha, crop, encoded):
        shader = _picture_shader()
        shader.uniform_float("box", (x, y, w, h))
        shader.uniform_float("form", (min(radius, w / 2, h / 2), alpha, 1.0 if encoded else 0.0, 0.0))
        shader.uniform_sampler("image", texture)
        u0, v0, u1, v1 = crop
        batch_for_shader(
            shader, 'TRI_FAN',
            {"pos": ((x, y), (x + w, y), (x + w, y + h), (x, y + h)),
             "a_uv": ((u0, v0), (u1, v0), (u1, v1), (u0, v1))}).draw(shader)


def check_fonts():
    """The program unloads every font when it reads a file. Load ours again when that has happened."""
    for font in _fonts.values():
        if font:
            blf.size(font, 16)
            if blf.dimensions(font, "M")[0] <= 0:
                forget_words()
                return


def forget_words():
    _fonts.clear()
    text_width.cache_clear()
    fit.cache_clear()
    wrap.cache_clear()


def forget():
    """Drop everything that belongs to the graphics card."""
    _shaders.clear()
    forget_words()
