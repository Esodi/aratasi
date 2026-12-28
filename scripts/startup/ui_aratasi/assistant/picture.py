# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What is done to the finished picture: glow around what is bright, the colours of a film, grain, dark corners, fades, bars, and
writing over it, such as a title or subtitles of what is said.

The list of what is wanted is kept with the scene, and the nodes are made from it anew each time. They stand in a group of their
own, in front of the end, so that nodes somebody made there stay as they are.
"""

import json
import math

import bpy

from .. import materials, weave
from . import bursts, mixing
from .base import ToolError, one_line

KEPT = "aratasi_picture"
GROUP = "aratasi picture"
TITLES = "aratasi titles"
KINDS = ('GLOW', 'LOOK', 'VIGNETTE', 'GRAIN', 'LENS', 'BARS', 'FADE_IN', 'FADE_OUT', 'DIP', 'TITLE', 'SUBTITLES')
PLACES = ('MIDDLE', 'TOP', 'BOTTOM')
# Saturation, power (over 1 is darker in the middle), slope and offset of the three colours.
LOOKS = {
    'WARM': (1.06, 1.0, (1.14, 1.0, 0.82), (0, 0, 0)), 'COLD': (0.94, 1.03, (0.84, 0.98, 1.2), (0, 0, 0)),
    'TEAL_ORANGE': (1.12, 1.08, (1.2, 1.0, 0.86), (-0.006, 0.001, 0.007)), 'BLACK_AND_WHITE': (0.0, 1.12, (1.05, 1.05, 1.05), (0, 0, 0)),
    'OLD_FILM': (0.22, 0.95, (1.2, 1.0, 0.72), (0.012, 0.008, 0.004)), 'NIGHT': (0.5, 1.1, (0.42, 0.6, 1.0), (0, 0, 0)),
    'HORROR': (0.42, 1.22, (0.78, 1.0, 0.82), (-0.003, 0, -0.002)), 'DREAM': (1.1, 0.86, (1.1, 1.0, 1.06), (0.01, 0.006, 0.012)),
    'FADED': (0.72, 0.9, (1.0, 1.0, 1.02), (0.022, 0.02, 0.024)), 'VIVID': (1.38, 1.1, (1.06, 1.06, 1.06), (0, 0, 0))}
_ORDER = ('FILM', 'LENS',  # FILM is a real film behind the scene, see footage.py.
          'GLOW', 'LOOK', 'VIGNETTE', 'GRAIN', 'FADE_IN', 'FADE_OUT', 'DIP', 'BARS')
_SAYS = {
    'GLOW': "bright things glow", 'VIGNETTE': "the corners are darker", 'GRAIN': "it has the grain of film", 'LENS': "colours part a little at the edges, as in an old lens",
    'BARS': "it has the bars of a wide cinema film", 'FADE_IN': "it comes out of {color}", 'FADE_OUT': "it goes into {color}", 'DIP': "it goes through {color}"}


def listed():
    """Every effect on the picture, as it was asked for."""
    return json.loads(bpy.context.scene.get(KEPT, "[]"))


def keep(rows):
    scene = bpy.context.scene
    if rows:
        scene[KEPT] = json.dumps(rows)
    elif KEPT in scene:
        del scene[KEPT]


def glow(strength=45):
    """Let bright things glow, if nobody has said anything about it. What shines by itself looks flat without."""
    rows = listed()
    if any(row["kind"] == 'GLOW' for row in rows):
        return False
    keep(rows + [{"kind": 'GLOW', "strength": strength, "by_itself": True}])
    build()
    return True


def unglow():
    """Take away a glow that only came with an effect."""
    rows = listed()
    left = [row for row in rows if not (row["kind"] == 'GLOW' and row.get("by_itself"))]
    if len(left) != len(rows):
        keep(left)
        build()


# -----------------------------------------------------------------------------
# Nodes

def _group():
    tree = bpy.data.node_groups.get(GROUP)
    if tree is None:
        tree = bpy.data.node_groups.new(GROUP, 'CompositorNodeTree')
        tree.interface.new_socket("Image", in_out='INPUT', socket_type='NodeSocketColor')
        tree.interface.new_socket("Writing", in_out='INPUT', socket_type='NodeSocketColor').default_value = 0, 0, 0, 0
        tree.interface.new_socket("Image", in_out='OUTPUT', socket_type='NodeSocketColor')
    tree.nodes.clear()
    return tree


def _put_in(tree):
    """Our group right in front of the end of the picture's nodes."""
    from . import nodes
    fresh = bpy.context.scene.compositing_node_group is None
    outer, _name = nodes._tree('COMPOSITOR', "")
    if fresh:
        outer["aratasi_made"] = True
    ours = next((node for node in outer.nodes if node.type == 'GROUP' and node.node_tree == tree), None)
    if ours is not None:
        _join_writing(outer, ours)
        return
    end = next((n for n in outer.nodes if n.type == 'GROUP_OUTPUT'), None) or outer.nodes.new('NodeGroupOutput')
    ours = outer.nodes.new('CompositorNodeGroup')
    ours.node_tree = tree
    ours.name = ours.label = "Effects"
    ours.location = end.location.x - 200, end.location.y
    end.location.x += 60
    if end.inputs[0].is_linked:
        source = end.inputs[0].links[0].from_socket
    else:
        source = (next((n for n in outer.nodes if n.type == 'R_LAYERS'), None) or outer.nodes.new('CompositorNodeRLayers')).outputs[0]
    outer.links.new(source, ours.inputs[0])
    outer.links.new(ours.outputs[0], end.inputs[0])
    _join_writing(outer, ours)


def _join_writing(outer, ours):
    """The scene with the writing is only rendered along if its node stands here, and not inside of the group."""
    written = bpy.data.scenes.get(TITLES)
    old = [n for n in outer.nodes if n.type == 'R_LAYERS' and (n.scene is None or n.scene == written) and n.name.startswith("Writing")]
    for node in old[0 if written is None else 1:]:
        outer.nodes.remove(node)
    if written is not None:
        node = old[0] if old else outer.nodes.new('CompositorNodeRLayers')
        node.name = node.label = "Writing"
        node.scene = written
        node.location = ours.location.x - 300, ours.location.y - 300
        outer.links.new(node.outputs["Image"], ours.inputs[1])


def _take_out():
    tree, scene = bpy.data.node_groups.get(GROUP), bpy.context.scene
    outer = scene.compositing_node_group
    if tree is None:
        return
    for node in [n for n in outer.nodes if n.type == 'GROUP' and n.node_tree == tree] if outer is not None else ():
        source = node.inputs[0].links[0].from_socket if node.inputs[0].is_linked else None
        for link in list(node.outputs[0].links):
            if source is not None:
                outer.links.new(source, link.to_socket)
        _join_writing(outer, node)
        outer.nodes.remove(node)
    bpy.data.node_groups.remove(tree)
    if outer is not None and "aratasi_made" in outer and all(node.type in {'R_LAYERS', 'GROUP_OUTPUT'} for node in outer.nodes):
        scene.compositing_node_group = None  # It was only there for this.
        if not outer.users:
            bpy.data.node_groups.remove(outer)


def _share(w, frame, row, *, soft=0.25):
    """How much of an effect there is at a frame: all of it, or only for a part of the film."""
    much = row.get("strength", 50) / 100
    if "first" not in row and "last" not in row:
        return much
    edge = soft * bursts.rate()
    on = much
    if "first" in row:
        on = w.math('MULTIPLY', on, w.ramp(frame, row["first"] - 0.5, row["first"] + edge))
    if "last" in row:
        on = w.math('MULTIPLY', on, w.ramp(frame, row["last"] + 0.5, row["last"] - edge))
    return on


def build():
    """Make the nodes for everything that is wanted."""
    scene, rows = bpy.context.scene, listed()
    _titles([row for row in rows if row["kind"] in {'TITLE', 'SUBTITLES'}])
    if not rows:
        _take_out()
        return
    tree = _group()
    _put_in(tree)
    scene.render.use_compositing = True
    w = weave.Weave(tree)
    given = w.node('NodeGroupInput')
    image = given.outputs[0]
    frame = w.node('CompositorNodeSceneTime').outputs["Frame"]
    light = 2.0 ** -scene.view_settings.exposure  # A dark scene is made brighter afterwards.
    for kind in _ORDER:
        for number, row in enumerate(row for row in rows if row["kind"] == kind):
            if kind == 'FILM':
                image = _over_film(w, image, light)
            elif kind == 'GLOW':
                node = w.node('CompositorNodeGlare', (("Image", image), ("Type", 'Bloom'), ("Quality", 'High'), ("Threshold", 1.0 * light), ("Smoothness", 0.5), ("Clamp", True),
                                                      ("Maximum", 12.0 * light), ("Size", 0.55)))
                tree.links.new(w.math('MULTIPLY', _share(w, frame, row), 1.3), node.inputs["Strength"])
                image = node.outputs["Image"]
            elif kind == 'LENS':
                much = _share(w, frame, row)
                node = w.node('CompositorNodeLensdist', (("Image", image), ("Dispersion", w.math('MULTIPLY', much, 0.05)), ("Distortion", w.math('MULTIPLY', much, 0.03)), ("Fit", True)))
                image = node.outputs[0]
            elif kind == 'LOOK':
                saturation, power, slope, offset = LOOKS[row["look"]]
                node = w.node('CompositorNodeColorBalance', (("Image", image), ("Type", 'Offset/Power/Slope (ASC-CDL)')))
                for key, values in (("Slope", slope), ("Offset", tuple(v * light for v in offset)), ("Power", (power,) * 3)):
                    next(s for s in node.inputs if s.name == key and s.type == 'RGBA').default_value = (*values, 1.0)
                    if key == "Offset":
                        next(s for s in node.inputs if s.name == key and s.type == 'RGBA').default_value = (*[max(v, 0.0) for v in values], 1.0)
                toned = w.node('CompositorNodeHueSat', (("Image", node.outputs[0]), ("Saturation", saturation))).outputs[0]
                image = w.mix(_share(w, frame, row), image, toned)
                if row["look"] == 'OLD_FILM':  # The light of an old lamp is not steady.
                    noise = w.node('ShaderNodeTexWhiteNoise', ((1, frame),), noise_dimensions='1D').outputs[0]
                    image = w.scaled(image, w.math('ADD', 0.93, w.math('MULTIPLY', noise, 0.12)))
            elif kind == 'VIGNETTE':
                place = w.node('CompositorNodeImageCoordinates', ((0, image),)).outputs["Normalized"]
                away = w.node('ShaderNodeVectorMath', ((0, w.vector('SUBTRACT', place, (0.5, 0.5, 0.0))),), operation='LENGTH').outputs["Value"]
                dark = w.math('MULTIPLY', w.ramp(away, 0.28, 0.78), _share(w, frame, row))
                image = w.scaled(image, w.math('SUBTRACT', 1.0, w.math('MINIMUM', w.math('MULTIPLY', dark, 1.3), 1.0)))
            elif kind == 'GRAIN':
                place = w.node('CompositorNodeImageCoordinates', ((0, image),)).outputs["Normalized"]
                wide = scene.render.resolution_x / max(scene.render.resolution_y, 1)
                fine = w.vector('ADD', w.vector('MULTIPLY', place, (430.0 * wide, 430.0, 0.0)), w.out('ShaderNodeCombineXYZ', ((0, w.math('MULTIPLY', frame, 17.31)), (1, w.math('MULTIPLY', frame, 9.77)), (2, frame))))
                noise = w.node('ShaderNodeTexNoise', (("Vector", fine), ("Scale", 1.0), ("Detail", 2.0), ("Roughness", 0.8))).outputs[0]
                image = w.scaled(image, w.math('ADD', 1.0, w.math('MULTIPLY', w.math('SUBTRACT', noise, 0.5), w.math('MULTIPLY', _share(w, frame, row), 1.5))))
            elif kind in {'FADE_IN', 'FADE_OUT', 'DIP'}:
                a, b = row["first"], row["last"]
                if kind == 'FADE_IN':
                    hides = w.ramp(frame, b, a)
                elif kind == 'FADE_OUT':
                    hides = w.ramp(frame, a, b)
                else:
                    middle = (a + b) / 2
                    hides = w.math('MULTIPLY', w.ramp(frame, a, middle - 0.5), w.ramp(frame, b, middle + 0.5))
                image = w.mix(hides, image, tuple(c * 6.0 * light if c > 0.5 else c * light for c in row["color"]))
            elif kind == 'BARS':
                place = w.node('ShaderNodeSeparateXYZ', ((0, w.node('CompositorNodeImageCoordinates', ((0, image),)).outputs["Normalized"]),)).outputs[1]
                inside = w.math('LESS_THAN', w.math('ABSOLUTE', w.math('SUBTRACT', place, 0.5)), _open())
                image = w.scaled(image, inside)
    if TITLES in bpy.data.scenes:
        image = w.node('CompositorNodeAlphaOver', (("Background", image), ("Foreground", given.outputs["Writing"]))).outputs[0]
    w.node('NodeGroupOutput', ((0, image),))


def _over_film(w, image, light):
    """The scene in front of a real film, as large as the picture."""
    from . import footage
    row = footage.known()
    if row["photo"]:
        film = w.node('CompositorNodeImage', image=bpy.data.images.load(row["file"], check_existing=True))
    else:
        film = w.node('CompositorNodeMovieClip', clip=bpy.data.movieclips[row["clip"]])
    fit = w.node('CompositorNodeScale', (("Image", film.outputs["Image"]), ("Type", 'Render Size'), ("Frame Type", 'Stretch')))
    return w.node('CompositorNodeAlphaOver', (("Background", w.scaled(fit.outputs[0], light)), ("Foreground", image))).outputs[0]


# -----------------------------------------------------------------------------
# Writing over the picture

def _field():
    """How wide and high the picture is for the camera that sees the writing: its longer side is 1."""
    render = bpy.context.scene.render
    x, y = render.resolution_x * render.pixel_aspect_x, render.resolution_y * render.pixel_aspect_y
    return (1.0, y / x) if x >= y else (x / y, 1.0)


def _open():
    """How much of the height is seen above the middle: half, or less between bars."""
    render = bpy.context.scene.render
    wide = render.resolution_x * render.pixel_aspect_x / max(render.resolution_y * render.pixel_aspect_y, 1)
    return min(wide / 2.39, 1.0) / 2 if any(row["kind"] == 'BARS' for row in listed()) else 0.5


def chunks(words, text):
    """What is said at once, in parts short enough to read: ``(text, from, to)`` in seconds."""
    if not words:
        return [(text, 0.0, None)]
    found, line = [], []
    for at, to, word in words:
        if line and (len(" ".join(w for _a, _b, w in line + [(at, to, word)])) > 64 or at - line[-1][1] > 0.7 or
                     line[-1][2][-1:] in ".!?" and len(" ".join(w for _a, _b, w in line)) > 14):
            found.append(line)
            line = []
        line.append((at, to, word))
    found.append(line)
    return [(" ".join(w for _a, _b, w in line), line[0][0], line[-1][1]) for line in found]


def _punctuated(words, text):
    """The words as they are written, with their commas and full stops, where both agree."""
    written = text.split()
    return [(row[0], row[1], new) for row, new in zip(words, written)] if len(written) == len(words) else [tuple(row[:3]) for row in words]


def _titles(rows):
    """The scene that holds the writing, made anew from what is wanted."""
    main, old = bpy.context.scene, bpy.data.scenes.get(TITLES)
    if old is not None:
        data = [o.data for o in old.objects]
        actions = {o.animation_data.action for o in old.objects if o.animation_data is not None} - {None}
        for obj in list(old.objects):
            bpy.data.objects.remove(obj)
        for one in {d for d in data if d is not None and not d.users}:
            (bpy.data.curves if isinstance(one, bpy.types.Curve) else bpy.data.cameras).remove(one)
        for action in actions:
            if not action.users:
                bpy.data.actions.remove(action)
    if not rows:
        if old is not None:
            bpy.data.scenes.remove(old)
        return
    scene = old or bpy.data.scenes.new(TITLES)
    render = scene.render
    render.engine, render.film_transparent = 'BLENDER_EEVEE', True
    scene.eevee.taa_render_samples = 16
    render.fps, render.fps_base = main.render.fps, main.render.fps_base
    scene.frame_start, scene.frame_end = main.frame_start, main.frame_end
    camera = bpy.data.objects.new("Titles camera", bpy.data.cameras.new("Titles camera"))
    camera.data.type, camera.data.ortho_scale = 'ORTHO', 1.0
    camera.location = 0, 0, 5
    scene.collection.objects.link(camera)
    scene.camera = camera
    for row in rows:
        if row["kind"] == 'TITLE':
            _write(scene, row["text"], row["place"], row["size"], row["color"], row["first"], row["last"], 0.4 * bursts.rate())
            continue
        for _strip, how in mixing.ours():
            if how["role"] != 'SPEECH' or not how.get("text"):
                continue
            words = _punctuated(how.get("words") or [], how["text"])
            for text, at, to in chunks(words, how["text"]):
                begins = how["first"] + at * bursts.rate()
                ends = how["first"] + (to if to is not None else how["seconds"]) * bursts.rate()
                _write(scene, text, 'BOTTOM', row["size"], row["color"], begins, max(ends + 0.35 * bursts.rate(), begins + 1.0 * bursts.rate()), 2)


def _ink(name, color):
    known = bpy.data.materials.get(name)
    if known is not None:
        return known
    material, w, shader = weave.material(name, color)
    tree = material.node_tree
    tree.nodes.remove(shader)
    info = w.node('ShaderNodeObjectInfo')
    light = w.node('ShaderNodeEmission', (("Color", info.outputs["Color"]), ("Strength", 1.0))).outputs[0]
    both = w.node('ShaderNodeMixShader', ((0, info.outputs["Alpha"]), (1, w.node('ShaderNodeBsdfTransparent').outputs[0]), (2, light))).outputs[0]
    tree.links.new(both, next(n for n in tree.nodes if n.type == 'OUTPUT_MATERIAL').inputs["Surface"])
    material.surface_render_method = 'BLENDED'
    return material


def _write(scene, text, place, size, color, first, last, soft):
    wide, high = _field()
    light = 2.0 ** -bpy.context.scene.view_settings.exposure
    for number, (tone, shift, back) in enumerate((((0.0, 0.0, 0.0), 0.028, -0.1), (tuple(c * (3.2 if min(color) > 0.7 else 1.4) * light for c in color), 0.0, 0.0))):
        data = bpy.data.curves.new("Title", 'FONT')
        data.body, data.size = text, size / 100 * high
        data.align_x, data.align_y = 'CENTER', {'MIDDLE': 'CENTER', 'TOP': 'TOP', 'BOTTOM': 'BOTTOM'}[place]
        data.offset = shift * data.size  # A dark edge around it, so that it can be read on anything.
        data.text_boxes[0].width = 0.86 * wide
        data.text_boxes[0].x = -0.43 * wide
        data.materials.append(_ink("Title ink", (1, 1, 1)))
        obj = bpy.data.objects.new("Title", data)
        edge = min(0.43 * high, _open() * high - 0.05 * high)  # Inside of the bars, if there are any.
        obj.location = 0, {'MIDDLE': 0.0, 'TOP': edge, 'BOTTOM': -edge}[place], back
        scene.collection.objects.link(obj)
        soft_ = min(max(soft, 1), max((last - first) / 3, 1))
        for frame, alpha in ((first - 1, 0.0), (first - 1 + soft_, 1.0), (last - soft_, 1.0), (last, 0.0)):
            obj.color = (*tone, alpha)
            obj.keyframe_insert("color", index=3, frame=frame)
        for hidden, frame in ((True, min(scene.frame_start, first) - 2), (False, first - 1), (True, last + 1)):
            obj.hide_render = hidden
            obj.keyframe_insert("hide_render", frame=math.floor(frame))


def may_be_seen():
    """Whether a quick look can show what is done to the picture without anything being written to a file."""
    outer = bpy.context.scene.compositing_node_group
    return bool(listed()) and outer is not None and not any(node.bl_idname == 'CompositorNodeOutputFile' for tree in {outer, *(n.node_tree for n in outer.nodes if n.type == 'GROUP' and n.node_tree)} for node in tree.nodes)


def follow():
    """The words have changed, so the subtitles do."""
    if any(row["kind"] == 'SUBTITLES' for row in listed()):
        build()


# -----------------------------------------------------------------------------
# The tool

def _name_of(color):
    return {(0.0, 0.0, 0.0): "black", (1.0, 1.0, 1.0): "white"}.get(tuple(round(c, 3) for c in color), "that colour")


def picture_effect(args):
    """The tool ``picture_effect``."""
    scene, rows, kind = bpy.context.scene, listed(), args.get("kind")
    first, rate = args.get("first_frame"), bursts.rate()
    if args.get("remove"):
        gone = [row for row in rows if row["kind"] != 'FILM' and (not kind or row["kind"] == kind) and (first is None or abs(row.get("first", first) - first) < 1)]
        if not gone:
            raise ToolError("there is no such effect on the picture. There {:s}".format("are " + ", ".join(told(row) for row in rows) if rows else "is none at all"))
        keep([row for row in rows if row not in gone])
        build()
        return "took {:s} away from the picture".format(", ".join(row["kind"].lower().replace("_", " ") for row in gone))
    if not kind:
        raise ToolError("say which kind: {:s}".format(", ".join(KINDS)))
    strength = float(args.get("strength", 50))
    if not 0 < strength <= 100:
        raise ToolError("strength is in percent, from 1 to 100; remove takes an effect away")
    row = {"kind": kind, "strength": strength}
    color = tuple(materials.hex_color(args["color"])[:3]) if "color" in args else None
    said = ""
    if kind in {'FADE_IN', 'FADE_OUT', 'DIP'}:
        long_ = float(args.get("seconds", 0.8 if kind == 'DIP' else 1.0)) * rate
        if kind == 'FADE_IN':
            begins = scene.frame_start if first is None else first
        elif kind == 'FADE_OUT':
            begins = scene.frame_end - long_ if first is None else first
        else:
            if first is None:
                raise ToolError("give first_frame, the frame of the cut that it goes through")
            begins = first - long_ / 2
        row.update(first=float(begins), last=float(begins + long_), color=color or (0.0, 0.0, 0.0))
        if begins + long_ < scene.frame_start or begins > scene.frame_end:
            raise ToolError("the film goes from frame {:d} to {:d}, so nothing would be seen of that".format(scene.frame_start, scene.frame_end))
    elif kind == 'LOOK':
        if "look" not in args:
            raise ToolError("say which look: {:s}".format(", ".join(LOOKS)))
        row["look"] = args["look"]
        row["strength"] = float(args.get("strength", 80))
    elif kind == 'TITLE':
        text = str(args.get("text") or "").strip()
        if not text:
            raise ToolError("give text, what is written")
        begins = scene.frame_start if first is None else first
        row.update(text=text[:400], place=args.get("place", 'MIDDLE'), color=color or (1.0, 1.0, 1.0), first=float(begins), last=float(begins + float(args.get("seconds", 3.0)) * rate))
        row["size"] = float(args.get("size", 9.0 if row["place"] == 'MIDDLE' else 5.5))
    elif kind == 'SUBTITLES':
        if not any(how["role"] == 'SPEECH' and how.get("text") for _strip, how in mixing.ours()):
            raise ToolError("nobody says anything in this film yet. Use speak first; for other writing take TITLE")
        row.update(color=color or (1.0, 1.0, 1.0), size=float(args.get("size", 5.0)))
    if "size" in row and not 1 <= row["size"] <= 40:
        raise ToolError("size is the height of the letters in percent of the picture, from 1 to 40")
    if kind not in {'FADE_IN', 'FADE_OUT', 'DIP', 'TITLE', 'SUBTITLES'} and (first is not None or "seconds" in args):
        row["first"] = float(scene.frame_start if first is None else first)
        if "seconds" in args:
            row["last"] = row["first"] + float(args["seconds"]) * rate
    # One of each kind at a time, but as many dips, titles and looks for parts of the film as somebody likes.
    def same(other):
        return other["kind"] == kind and (kind not in {'DIP', 'TITLE'} and ("first" not in other or "first" not in row or kind in {'FADE_IN', 'FADE_OUT'}) or
                                          abs(other.get("first", -1e9) - row.get("first", 1e9)) < 1 and (kind != 'TITLE' or other["place"] == row["place"]))
    replaced = [other for other in rows if same(other)]
    rows = [other for other in rows if not same(other)] + [row]
    keep(rows)
    build()
    if kind == 'TITLE':
        seen = [o for o in bpy.data.scenes[TITLES].objects if o.type == 'FONT' and o.data.body == row["text"]]
        wide, high = _field()
        tall = max(o.dimensions.y for o in seen) if seen else 0
        if tall > 0.8 * high:
            said = " WARNING: it is {:.0f} % as high as the picture; make it shorter or give a smaller size.".format(100 * tall / high)
    elif kind == 'SUBTITLES':
        count = sum(o.type == 'FONT' for o in bpy.data.scenes[TITLES].objects) // 2
        said = " There are {:d} of them, each at the frames of its words. They follow when a line is changed.".format(count)
    return "{:s}{:s}.{:s} On the picture now: {:s}. It is seen in the rendered picture and in look with style RENDERED and view CAMERA.".format(
        "instead of the one before, " if replaced else "", told(row), said, "; ".join(told(one) for one in rows))


def told(row):
    """One effect in words."""
    kind = row["kind"]
    span = " from frame {:.0f}{:s}".format(row["first"], " to {:.0f}".format(row["last"]) if "last" in row else " on") if "first" in row else ""
    if kind == 'LOOK':
        return "the colours are {:s} ({:.0f} %){:s}".format(row["look"].lower().replace("_", " "), row["strength"], span)
    if kind == 'TITLE':
        return "{!r} stands {:s}{:s}".format(one_line(row["text"])[:60], {'MIDDLE': "in the middle", 'TOP': "at the top", 'BOTTOM': "at the bottom"}[row["place"]], span)
    if kind == 'SUBTITLES':
        return "subtitles show what is said"
    if kind == 'FILM':
        return "the scene stands in a real film"
    text = _SAYS[kind].format(color=_name_of(row.get("color", (0, 0, 0))))
    return "{:s}{:s}{:s}".format(text, " ({:.0f} %)".format(row["strength"]) if kind in {'GLOW', 'VIGNETTE', 'GRAIN', 'LENS'} else "", span)
