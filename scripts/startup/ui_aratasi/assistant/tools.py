# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What the assistant can do to the scene.

Arguments come from a model, so they are checked before use. Everything here
runs on the main thread. ``run_python`` can do anything a script can, including
deleting files, so the caller must ask the person first: see :func:`needs_approval`.
"""

import contextlib
import ctypes
import io
import json
import math
import re
import threading
import traceback

import bpy
from mathutils import Vector

from .. import copies, desk, doctor, guide, lighting, materials, motion, project, quality, sky, stages, state
from . import acting, adapt, aging, alive, animals, attach, auto, baking, closeup, beasts, breaking, bursts, commands, details, dressing, effects, face, feedback, files, filming, footage, forms, furnish, haircuts, human, journal, labels, lamps, land, library, likeness, maths, meshes, mixing, music, nodes, originals, noises, painting, paper, person, physics, picture, plan, plants, pointing, precision, repeating, room, sculpting, skeleton, sounds, speech, skills, surgery, timeline, travel, views, wardrobe, ways, wet, years
from .base import ToolError, alike, brushed, expand, figure, find as _find, meant, one_line, out_of_sight, rounded as _rounded, touch, vector as _vector



def _object(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


_TEXT = {"type": "string"}
_OBJECT = {"type": "string", "description": "the object to work on, as get_scene names it"}
_NUMBER = {"type": "number"}
_INTEGER = {"type": "integer"}
_THREE = {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}
_VECTOR = {**_THREE, "description": "[x, y, z] in metres, Z is up"}
_DEGREES = {**_THREE, "description": "[x, y, z] rotation in degrees"}
_COLOR = {"type": "string", "description": "#RRGGBB"}


def _choice(*values):
    return {"type": "string", "enum": list(values)}


def _list(items):
    return {"type": "array", "items": items}


_NAMES = _list(_TEXT)
_POINTS = _list(_THREE)
_PLACE = {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
_PLACES = _list(_PLACE)
_ELEMENT = _choice('VERT', 'EDGE', 'FACE')
_FREE = {"type": "object"}  # Arguments that depend on the command or node, checked where they are used.


_SHAPES = ('CUBE', 'SPHERE', 'ICOSPHERE', 'CYLINDER', 'CONE', 'TORUS', 'PLANE', 'EMPTY', 'TEXT')

# For steps whose result cannot be worked out from what they are given.
_EXPECT = {
    **_list(_object({
        "name": _TEXT, "what": _choice(*feedback.QUANTITIES), "value": _NUMBER, "other": _TEXT, "tolerance": _NUMBER},
        ["name", "what", "value"])),
    "description": "What you expect to measure afterwards. aratasi compares and tells you every DEVIATION"}

TOOLS = [
    {"name": "get_scene", "description": (
        "List the objects with position, size and materials, plus camera, lights, frames and render settings. "
        "Call this before changing an existing scene. names limits it to some objects; offset goes on in a long list."),
     "parameters": _object({"names": _NAMES, "offset": _INTEGER})},
    {"name": "plan", "description": (
        "Write down the numbers before you make or change something, also when the person gave none: decide them from what the thing "
        "is in the real world, to the millimetre. Each part has a name (use the same name for the object), its size (full width, depth, "
        "height in metres; 0 leaves a side open, as for a figure, where only the height matters), the hole (inside diameter) of a ring or tube, the z of its bottom or the part it rests on, its material, and the small details it needs. values are "
        "measures of the finished whole. aratasi measures every step and the end against this. Call it again to change parts."),
     "parameters": _object({
         "goal": _TEXT, "parts": _list(_object({
             "name": _TEXT, "size": _VECTOR, "hole": _NUMBER, "bottom": _NUMBER, "on": _TEXT, "material": _TEXT, "details": _NAMES,
             "tolerance": _NUMBER}, ["name"])),
         "values": _EXPECT, "remove": _NAMES, "start_over": {"type": "boolean"}})},
    {"name": "add_person", "description": (
        "Make a human figure at anatomical measures to begin from: an adult with face, hands and feet, as one closed skin, and eyes. "
        "Always use it for people instead of building a body from simple shapes. Say how old the person is and, if it matters, where their "
        "family comes from: bones, features and skin folds follow from that, and every face is another one. It comes dressed in a plain T-shirt and trousers, without hair, and "
        "answers with landmarks (eyes, tip of the nose, elbow and so on) as points to work at. Then sculpt what makes the person "
        "particular, dress it as asked, and use add_skin and add_hair. A figure is always an adult and always dressed."),
     "parameters": _object({
         "name": _TEXT, "kind": _choice("MAN", "WOMAN"), "build": _choice("SLIM", "AVERAGE", "MUSCULAR", "HEAVY"), "height": _NUMBER,
         "age": {"type": "integer", "description": "From 18 to 100 years; 30 if left out. Face and body age with it"},
         "origin": _choice(*human.ORIGINS), "face": {"type": "integer", "description": "Any number: each is another face. Left out, it follows from the name"},
         "location": _VECTOR, "eye_color": _COLOR, "skin_color": _COLOR}, ["kind"])},
    {"name": "dress", "description": (
        "Give a figure from add_person its clothes. wear lists what it is to wear from now on, each with a colour if wanted: one thing for the top "
        "and one for below, or a DRESS for both, and SHOES if wanted. Whatever was worn in the same place is taken off. A figure is never left without clothes. Use this for clothes; "
        "never delete them or build a figure without any."),
     "parameters": _object({
         "name": _OBJECT, "wear": _list(_object({"item": _choice(*wardrobe.ITEMS), "color": _COLOR}, ["item"]))}, ["name", "wear"])},
    {"name": "mark", "description": (
        "Point at a place and get exactly that part of the surface: the sure way to say where, instead of guessing numbers. Give points on a picture you took with look "
        "(picture: its number; rulers true on look shows where the shares are), each [from the left, from the top] from 0 to 1: one is a SPOT, several a LINE along "
        "the thing meant, such as a crease or a seam, or an OUTLINE round an area. width is how wide in millimetres. On a figure, place does it without a picture: "
        "NOSE_FOLDS, MOUTH_LINES, FOREHEAD_LINES, FROWN_LINES, UNDER_EYES, CROWS_FEET or NECK_LINES, both sides; leave width out, which takes in all of what is there, "
        "so that none of it stays beside the place. It answers with a close picture with the place in red: check it. "
        "The place becomes a named part (as) for every tool that takes part; name with part shows one that is there already, such as a place the person pointed at."),
     "parameters": _object({
         "name": _OBJECT, "part": _TEXT, "picture": _INTEGER, "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}},
         "shape": _choice(*pointing.SHAPES), "place": _choice(*pointing.places()), "width": _NUMBER, "mirror": {"type": "boolean"}, "as": _TEXT}, [])},
    {"name": "shape_face", "description": (
        "Change the face of a figure from add_person. FROM_PHOTO gives it the proportions of a face in a photograph the person attached: look at it with view REFERENCE and "
        "region [left, top, right, bottom] close around the face, which shows rulers, then give places, each a part and at [from the left, from the top] as shares of the "
        "whole photograph from 0 to 1. LEFT and RIGHT are sides of the picture. Give all that can be seen, 20 to 30; EYE is the middle of the pupil, CHEEK_EDGE and "
        "MOUTH_EDGE where the face ends at the height of the nose and the mouth. expression says how the face looks there. It answers with a picture: correct "
        "the places it calls off, with only those in places, or forget them. Another photograph, from the side, adds what the first cannot tell. CHANGE: change, a list of "
        "part and by in millimetres (NOSE_WIDTH 2, JAW_WIDTH -4); EYE_SIZE and EYE_OPEN in percent, EYE_TILT in degrees; MOUTH_CORNERS up or down. "
        "NOSE_FOLDS, EYE_BAGS and JOWLS (a sagging jaw) are more with a number above 0 and less with one below, up to 6. AS_MADE takes the proportions back."),
     "parameters": _object({
         "name": _OBJECT, "kind": _choice('FROM_PHOTO', 'CHANGE', 'AS_MADE'), "reference": _TEXT,
         "places": _list(_object({"part": _choice(*likeness.PLACES), "at": _PLACE}, ["part", "at"])), "expression": _choice('NEUTRAL', 'SMILE', 'LAUGHING'),
         "forget": _list(_choice(*likeness.PLACES)), "change": _list(_object({"part": _choice(*likeness.CHANGES, *years.FEATURES), "by": _NUMBER}, ["part", "by"]))}, ["name", "kind"])},
    {"name": "set_age", "description": (
        "Make a figure from add_person older or younger, from 18 to 100: its face, body and the lines in its skin change with it, and what was "
        "shaped or sculpted stays. Use it instead of building the figure again. build and origin are only for figures of an earlier version."),
     "parameters": _object({"name": _OBJECT, "age": _INTEGER, "build": _choice("SLIM", "AVERAGE", "MUSCULAR", "HEAVY"), "origin": _choice(*human.ORIGINS), "face": _INTEGER}, ["name", "age"])},
    {"name": "form_body", "description": (
        "Build a body out of forms that melt into one closed skin: animals, creatures, statues, bones, roots, anything grown or moulded. Always begin such things here, not with single balls. like gives a "
        "finished animal with muscles, paws, face, eyes and the lengths, colours and direction of its coat; then change only what differs. forms, each with part (its name): either path, points [x, y, z, radius] that "
        "it runs through smoothly (limb, neck, tail, trunk, muscle), or at and size, an egg. It faces -Y, x = 0 is its middle, z = 0 the ground. mirror makes the same on the other side. wide is how much wider than deep a path is (0.3 a leaf "
        "or ear seen from the side, 3 an ear seen from in front). soft: metres over which it melts into the rest. cut takes away (nostril, mouth, eye socket); on_skin lays a line exactly onto the skin (mouth, wrinkle, vein); apart keeps it a sharp piece of its "
        "own (claw, tooth, horn). fur in metres, 0 for bare skin, then add_hair FUR grows it; give paths in the direction the hair lies, or hair_way. marking STRIPES, SPOTS or PATCHES with marking_color and marking_size. eyes come with lids: at, radius, look, "
        "pupil. Again with the same name, forms take the place of those of the same part, remove takes parts away, colors changes the colour of parts; all else stays."),
     "parameters": _object({
         "name": _TEXT, "like": _choice(*animals.KINDS), "height": {"type": "number", "description": "metres; for a ready-made animal at the shoulder"}, "location": _VECTOR,
         "forms": _list(_object({
             "part": _TEXT, "path": _list(_list(_NUMBER)), "at": _VECTOR, "size": _VECTOR, "turn": _DEGREES, "wide": _NUMBER, "soft": _NUMBER, "mirror": {"type": "boolean"}, "cut": {"type": "boolean"},
             "on_skin": {"type": "boolean"}, "apart": {"type": "boolean"}, "color": _COLOR, "fur": _NUMBER, "hair_way": _VECTOR, "shine": _NUMBER, "marking": _choice(*forms.MARKINGS), "marking_color": _COLOR,
             "marking_size": _NUMBER}, ["part"])),
         "eyes": _list(_object({
             "at": _VECTOR, "radius": _NUMBER, "look": _VECTOR, "color": _COLOR, "pupil": _choice("ROUND", "SLIT", "WIDE"), "iris": {"type": "number", "description": "1 a person's, 2 fills most of the eye"},
             "open": _NUMBER, "slant": _NUMBER}, ["at", "radius"])),
         "remove": _NAMES, "colors": {"type": "object", "description": "part: #RRGGBB", "additionalProperties": {"type": "string"}}, "stands": {"type": "boolean", "description": "flat where it touches the ground"},
         "detail": _NUMBER, "again": {"type": "boolean", "description": "begin anew from the forms, although it was sculpted since"}})},
    {"name": "add_hair", "description": (
        "Grow single strands of hair on a mesh, at real thickness. On a figure from add_person SCALP, EYEBROWS, LASHES, BEARD, STUBBLE and "
        "BODY know their places. On other things use FUR or GRASS, or say where: around (a point) and radius, or above (a height). Again "
        "with the same kind replaces it. length and thickness in metres; count up to 150000; curl, clump, frizz and lie_down from 0 to 1; "
        "direction combs it; parting is for SCALP. style gives SCALP a haircut that sits right at once, in layers, with hairline and ends as cut: then leave "
        "the numbers out; length only makes it longer or shorter, measured from the crown for BOB, SHOULDER and LONG, and fringe is hair over the forehead. For FUR on a body from form_body give only name, kind and count: length, thickness, colour and direction come from its parts, and are better so."),
     "parameters": _object({
         "name": _OBJECT, "kind": _choice("SCALP", "EYEBROWS", "LASHES", "BEARD", "STUBBLE", "BODY", "FUR", "GRASS"), "count": _INTEGER,
         "length": _NUMBER, "thickness": _NUMBER, "color": _COLOR, "curl": _NUMBER, "curls": _NUMBER, "clump": _NUMBER, "frizz": _NUMBER,
         "lie_down": _NUMBER, "direction": _VECTOR, "parting": _choice("NONE", "LEFT", "MIDDLE", "RIGHT"), "around": _VECTOR,
         "radius": _NUMBER, "above": _NUMBER, "style": _choice(*haircuts.STYLES), "fringe": {"type": "boolean"}, "seed": _INTEGER}, ["name", "kind"])},
    {"name": "add_skin", "description": (
        "Give a mesh real skin, or change the skin it has: pores about a millimetre apart, fine lines, patches of redness, oiliness, colour of the "
        "lips, each from 0 to 1, and single marks at a point (at) with their size across in metres. count and spread scatter several around the point. "
        "Real skin is never even: a few marks that differ in size make it believable."),
     "parameters": _object({
         "name": _OBJECT, "color": _COLOR, "pores": _NUMBER, "wrinkles": _NUMBER, "redness": _NUMBER, "oiliness": _NUMBER, "lips": _NUMBER,
         "marks": _list(_object({"kind": _choice(*details.MARKS), "at": _VECTOR, "size": _NUMBER, "count": _INTEGER, "spread": _NUMBER},
                                ["kind", "at"])),
         "clear_marks": {"type": "boolean"}, "seed": _INTEGER}, ["name"])},
    {"name": "add_object", "description": (
        "Add a basic shape. size is the full width, depth and height in metres. hole is the inside diameter that makes a TORUS a ring "
        "and a CYLINDER a tube, pipe or washer. text is used for TEXT."),
     "parameters": _object({
         "shape": _choice(*_SHAPES), "name": _TEXT, "location": _VECTOR, "size": _VECTOR,
         "rotation": _DEGREES, "hole": _NUMBER, "text": _TEXT}, ["shape"])},
    {"name": "create_mesh", "description": (
        "Build a custom mesh. vertices is a list of [x, y, z]; faces is a list of vertex index lists, "
        "counter-clockwise seen from outside. Use it for shapes the basic ones cannot make."),
     "parameters": _object({
         "name": _TEXT, "location": _VECTOR, "smooth": {"type": "boolean"},
         "vertices": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
         "faces": {"type": "array", "items": {"type": "array", "items": {"type": "integer"}}}},
         ["name", "vertices", "faces"])},
    {"name": "update_object", "description": (
        "Move, turn, resize, rename or hide one object. location, rotation and size set new values; move_by, "
        "rotate_by and scale_by change the present ones, which is what a request like 'a bit taller' needs. A "
        "resized object keeps standing where it is: keep says whether its BOTTOM (default), CENTER or TOP stays. collection puts it in "
        "that collection, which is made if there is none. The name of a collection, such as the copies repeat made, with move_by moves all in it; "
        "alone true moves one of them out of its row. The "
        "result gives each value before and after."),
     "parameters": _object({
         "name": _OBJECT, "new_name": _TEXT, "location": _VECTOR, "rotation": _DEGREES, "size": _VECTOR,
         "move_by": {**_THREE, "description": "[x, y, z] metres to move by"},
         "rotate_by": {**_THREE, "description": "[x, y, z] degrees to turn by"},
         "scale_by": {**_THREE, "description": "[x, y, z] factors, 1 keeps that direction as it is"},
         "keep": _choice('BOTTOM', 'CENTER', 'TOP'), "visible": {"type": "boolean"}, "collection": _TEXT, "alone": {"type": "boolean"}}, ["name"])},
    {"name": "measure", "description": (
        "Exact measurements. name: size, corners, centre, area and volume. With other as well: the gap or overlap "
        "between the two along each axis and between their surfaces. points: distances along them, and the angle "
        "if there are three."),
     "parameters": _object({"name": _OBJECT, "other": _TEXT, "points": _POINTS})},
    {"name": "compare", "description": (
        "Compare values you expect with the measured ones, all at once. Each has the name of an object, what (x, y, z of its "
        "location; width, depth, height; bottom, top, left, right, front, back in the scene; points, faces; hole, the inside diameter of a ring or tube; or gap to other, "
        "below 0 if they overlap) and the value in metres. Answers with every DEVIATION."),
     "parameters": _object({"expect": _EXPECT}, ["expect"])},
    {"name": "calculate", "description": (
        "Work out sums exactly, such as '0.45/2 - 0.012' or 'radians(15)*0.3'. values names numbers the formulas "
        "may use. Use it instead of doing arithmetic yourself."),
     "parameters": _object({"formulas": _list(_TEXT), "values": _FREE}, ["formulas"])},
    {"name": "place", "description": (
        "Put an object exactly: for each of x, y and z given, its MIN, CENTER or MAX side (mine) goes to the MIN, "
        "CENTER or MAX side of the object in against (theirs), plus offset. Without against, to the coordinate in "
        "offset. Standing a cup on a table: z mine MIN theirs MAX; x and y CENTER on CENTER."),
     "parameters": _object({
         "name": _OBJECT, "against": _TEXT, "alone": {"type": "boolean"},
         **{axis: _object({"mine": _choice('MIN', 'CENTER', 'MAX'), "theirs": _choice('MIN', 'CENTER', 'MAX'),
                           "offset": _NUMBER}) for axis in "xyz"}}, ["name"])},
    {"name": "create_surface", "description": (
        "Build a mathematically exact surface. Either profile, [radius, height] pairs turned around the Z axis "
        "(cups, vases, legs, wheels, anything round), with segments and optionally angle; or x, y and z as formulas "
        "in u and v with their ranges and steps (spirals, shells, waves, terrain); close_u and close_v join an edge "
        "to the opposite one."),
     "parameters": _object({
         "name": _TEXT, "location": _VECTOR, "smooth": {"type": "boolean"},
         "profile": _list(_list(_NUMBER)), "segments": _INTEGER, "angle": _NUMBER,
         "x": _TEXT, "y": _TEXT, "z": _TEXT, "u": _list(_NUMBER), "v": _list(_NUMBER), "u_steps": _INTEGER,
         "v_steps": _INTEGER, "close_u": {"type": "boolean"}, "close_v": {"type": "boolean"}}, ["name"])},
    {"name": "add_modifier", "description": (
        "Add any modifier: BEVEL (amount in metres, segments), SUBSURF (levels 1-3), MIRROR (axis), ARRAY (count, offset), "
        "SOLIDIFY (amount), and with settings all others: BOOLEAN {object, operation}, ARMATURE {object}, DISPLACE, CLOTH, SOFT_BODY, "
        "OCEAN, REMESH, MULTIRES, SHRINKWRAP {target}, CURVE {object}, LATTICE {object}, SCREW, SKIN, WIREFRAME and so on. get_settings "
        "shows the settings a kind has."),
     "parameters": _object({
         "name": _OBJECT, "kind": _TEXT, "amount": _NUMBER,
         "segments": _INTEGER, "levels": _INTEGER, "count": _INTEGER, "offset": _VECTOR,
         "axis": _choice('X', 'Y', 'Z'), "alone": {"type": "boolean"}, "settings": _FREE}, ["name", "kind"])},
    {"name": "combine", "description": (
        "Work two solid shapes into one at once: CUT takes the shape of other out of name (a hole, slot, window or notch), JOIN melts "
        "them together, COMMON keeps only what both share. other may be a collection, such as the copies repeat made: hundreds of holes at once. "
        "It is removed afterwards unless keep is true. Make other a little longer "
        "than what it goes through. The copies of name get the same shape, unless alone is true."),
     "parameters": _object({"name": _OBJECT, "other": _TEXT, "how": _choice('CUT', 'JOIN', 'COMMON'), "keep": {"type": "boolean"},
                            "alone": {"type": "boolean"}},
                           ["name", "other", "how"])},
    {"name": "repeat", "description": (
        "Put copies of one or more finished objects at exact places, from two to 200000: windows, bricks, bolts, stairs, links, fences, trees. "
        "names is what is copied, all of it together; it becomes the first of them, and count includes it. FACE fills a side of the object on, "
        "such as the FRONT of a tower or ALL four, evenly: counts [columns, rows]; make the module as seen from the front (-Y); into is how many metres it goes into the wall, above how many are left free "
        "under the lowest row, for a ground floor or a base. "
        "LINE: count, and step (metres from each to the next) or to (where the last one belongs). GRID: counts [x, y, z] and step. CIRCLE: count, and "
        "radius, or on for a ring of them around that object; also centre, angle, and rise in metres for a spiral. CURVE: along path (a curve) or points, with count. SCATTER: count places on the surface "
        "of on, apart metres from each other. PLACES: at points. vary_turn in degrees and vary_size 0 to 1 make them differ. as_one shows "
        "all as one light object, which is usual above 400."),
     "parameters": _object({
         "names": {"type": "array", "items": _TEXT}, "how": _choice(*repeating.HOW), "count": _INTEGER, "counts": _list(_INTEGER), "step": _VECTOR,
         "to": _VECTOR, "centre": _VECTOR, "angle": _NUMBER, "rise": _NUMBER, "radius": _NUMBER, "path": _TEXT, "points": _POINTS, "on": _TEXT, "apart": _NUMBER, "side": _choice(*repeating.SIDES), "margin": _NUMBER, "into": _NUMBER, "above": _NUMBER,
         "upright": {"type": "boolean"}, "turn": {"type": "boolean"}, "vary_turn": _NUMBER, "vary_size": _NUMBER, "seed": _INTEGER,
         "as_one": {"type": "boolean"}, "name": _TEXT}, ["names", "how"])},
    {"name": "delete_objects", "description": "Remove objects from the scene. The name of a collection means all in it, of copies only the copies.",
     "parameters": _object({"names": {"type": "array", "items": _TEXT}}, ["names"])},
    {"name": "set_material", "description": (
        "Give objects a material: either a preset, or a colour with roughness (0 glossy to 1 matte) "
        "and metallic (0 or 1). The grain of a preset grows with the object; pattern_size gives it a real width in metres instead, "
        "such as 0.02 for wood, on anything from a ring to a tower."),
     "parameters": _object({
         "names": {"type": "array", "items": _TEXT}, "preset": _choice(*(word if word != 'PINE' else 'GREEN_PAINT' for word in materials.PRESETS)), "pattern_size": _NUMBER,
         "color": _COLOR, "roughness": _NUMBER, "metallic": _NUMBER, "glow": _NUMBER}, ["names"])},
    {"name": "use_textures", "description": (
        "Make a material out of the person's own pictures: attached files, or files of the project (list_files). files takes all pictures of one "
        "texture set, or the name of their folder; which one is the colour, roughness, metal, normal map or height is found out by itself. size is "
        "how wide the picture is in reality in metres, such as 2 for a piece of wall. Nothing has to be unwrapped. turn is in degrees, relief in percent."),
     "parameters": _object({"names": _NAMES, "files": _NAMES, "size": _NUMBER, "turn": _NUMBER, "relief": _NUMBER, "color": _COLOR}, ["names", "files"])},
    {"name": "find_in_library", "description": (
        "Search free libraries for photographed surfaces (kind SURFACE), skies and rooms that give real light and reflections (SKY), and ready things such as furniture, plants, "
        "rocks and tools (MODEL). words are plain: the material, place or thing, its colour, age and state, such as old oak planks. It answers with ids, real sizes and what fits best. Nothing is fetched yet."),
     "parameters": _object({"words": _TEXT, "kind": _choice('SURFACE', 'SKY', 'MODEL'), "count": _INTEGER}, ["words"])},
    {"name": "use_from_library", "description": (
        "Use something found with find_in_library, by its id. A SURFACE is laid on the things in names at its real size (size changes how wide it is in metres, turn its direction in degrees, color dyes it and "
        "keeps its light and dark, relief is in percent). A SKY lights the scene and is its background (turn, strength 1 as it was, seen false for light and reflections only). A MODEL is put with its foot at location "
        "(turn, scale 1 is its real size, name)."),
     "parameters": _object({
         "id": _TEXT, "names": _NAMES, "size": _NUMBER, "turn": _NUMBER, "relief": _NUMBER, "color": _COLOR, "strength": _NUMBER, "seen": {"type": "boolean"},
         "location": _VECTOR, "scale": _NUMBER, "name": _TEXT}, ["id"])},
    {"name": "weather", "description": (
        "Let age and weather leave their traces, over whatever material a thing has. They follow its shape: WORN (rubbed off at the edges; under says what "
        "comes to light), RUST, DIRT (in corners and below), STAINS (ran down), MOSS, SOOT, SCRATCHES, CRACKS, WET, and DUST and SNOW on what looks up. "
        "One call for each kind; they lie on each other in the right order. amount is the share of the surface in percent, of DUST and SNOW the "
        "share of what looks up, of SCRATCHES and CRACKS how many; without it, it is a usual one. size is the width of the patches in metres. "
        "grows_from with seconds lets it spread in a film. remove takes it off."),
     "parameters": _object({
         "names": _NAMES, "kind": _choice(*aging.KINDS), "amount": _NUMBER, "color": _COLOR, "size": _NUMBER, "strength": _NUMBER, "under": _choice(*aging.UNDER),
         "seed": _INTEGER, "grows_from": _NUMBER, "first_frame": _INTEGER, "seconds": _NUMBER, "remove": {"type": "boolean"}}, ["names"])},
    {"name": "add_label", "description": (
        "Put a label, sticker, sign, logo or writing on a surface. It lies on it like paper, also around a bottle, and under later dirt. Give file (a picture) or "
        "text (\\n begins a new line), width in metres, and either at, a point on the surface, or side. turn is in degrees. For text: color, and background "
        "for a label of that colour behind it. A label of the same name is replaced; remove takes it off."),
     "parameters": _object({
         "name": _OBJECT, "file": _TEXT, "text": _TEXT, "width": _NUMBER, "height": _NUMBER, "at": _VECTOR, "side": _choice(*labels._SIDES), "turn": _NUMBER,
         "color": _COLOR, "background": _COLOR, "bold": {"type": "boolean"}, "roughness": _NUMBER, "strength": _NUMBER, "label": _TEXT,
         "remove": {"type": "boolean"}}, ["name"])},
    {"name": "bake_textures", "description": (
        "Make finished pictures of how the surface of a thing looks (colour, roughness, metal, relief, glow), with all its layers, labels and nodes, and let it "
        "wear them: for games and other programs, before it is exported. size is the pixels along a side: 1024, 2048 or 4096. save also writes them as "
        "files into the project folder. detail_from names a fine thing in the same place, whose detail a simple one gets."),
     "parameters": _object({
         "names": _NAMES, "size": _INTEGER, "maps": _list(_choice(*baking.MAPS)), "detail_from": _NAMES, "save": {"type": "boolean"}, "apply": {"type": "boolean"}}, ["names"])},
    {"name": "set_lighting", "description": (
        "Replace the assistant's and presets' lights with a ready setup. SOFT, WINDOW and EVENING are for things indoors. DAY, MORNING, SUNSET, "
        "NIGHT and OVERCAST are a whole sky with sun or moon, for anything outdoors: sun_height in degrees over the horizon, sun_from in degrees "
        "from the front (-Y, 0) to the right (+X, 90), clouds and fog from 0 to 1, drift moves the clouds. The others are the light of a film around "
        "subject, set for the place of the camera: PORTRAIT, DRAMATIC (one hard side), SCARY (from below), SILHOUETTE, NEON, STAGE, CANDLELIGHT, "
        "MOONLIGHT, BRIGHT. brightness is a percentage, 100 normal. Under something that stands alone, without a ground or room, comes a photographer's paper, which "
        "no light of a sky has: backdrop is its colour, or NONE."),
     "parameters": _object({"preset": _choice('SOFT', 'WINDOW', 'EVENING', *sky.PRESETS, *lamps.SETUPS), "subject": _TEXT, "brightness": _NUMBER, "sun_height": _NUMBER, "sun_from": _NUMBER,
                            "clouds": _NUMBER, "fog": _NUMBER, "drift": {"type": "boolean"}, "backdrop": _TEXT}, ["preset"])},
    {"name": "landscape", "description": (
        "Make the ground of an outdoor scene, in metres, going on to the horizon. Things that stand there already keep standing: the ground is flat "
        "under them. flat makes level places to build on and tells their z; paths are roads through points (loop closes one); water is the level "
        "of a lake or sea (an island has one at 0); kind LAKE is a meadow with one lake behind its middle; cover is what lies on it. Again replaces the land. Then grow plants, and set_lighting for the sky."),
     "parameters": _object({
         "kind": _choice(*land.KINDS), "size": _NUMBER, "height": _NUMBER, "cover": _choice(*land.COVERS), "water": _NUMBER,
         "flat": {"type": "array", "items": _object({"at": _VECTOR, "radius": _NUMBER}, ["at"])},
         "paths": {"type": "array", "items": _object({"points": _POINTS, "width": _NUMBER, "loop": {"type": "boolean"}}, ["points"])},
         "detail": _INTEGER, "seed": _INTEGER}, ["kind"])},
    {"name": "grow", "description": (
        "Grow plants or rocks. Without count, on or radius: one, at location. With them: many different ones on the land (or the mesh named in on), "
        "within radius of location, apart metres from each other. They keep off paths, water, cliffs and buildings by themselves. height in metres. "
        "Without count there are as many as is usual there."),
     "parameters": _object({
         "kind": _choice(*plants.KINDS), "name": _TEXT, "height": _NUMBER, "count": _INTEGER, "on": _TEXT, "location": _VECTOR, "radius": _NUMBER,
         "apart": _NUMBER, "season": _choice(*plants.SEASONS), "color": _COLOR, "seed": _INTEGER}, ["kind"])},
    {"name": "furnish", "description": (
        "Make a ready thing for indoors and outdoors, exactly as large as size [width, depth, height] says (without it, as usual), with its foot at "
        "location and its front along -Y; turn it in degrees. Use this for furniture, rooms and houses instead of building them from boxes. "
        "To put a thing against a wall give room (name), wall and if you like along (its middle: x for FRONT and BACK, y for LEFT and RIGHT); it finds a "
        "free place, stands with its back to the wall, and pictures, curtains and screens hang. Seats around a table: around (name) and count. ROOM: open names the sides left away "
        "to look in (FRONT and TOP if not given, [] for none). ROOM and HOUSE have doors and windows: openings, or the usual ones without it. FENCE: points it runs along. "
        "color is for cloth, walls, shades and pots; walls and floor say what they are made of."),
     "parameters": _object({
         "kind": _choice(*furnish.SIZES), "name": _TEXT, "size": _THREE, "location": _VECTOR, "turn": _NUMBER,
         "room": _TEXT, "wall": _choice(*furnish.WALLS), "along": _NUMBER, "up": _NUMBER, "around": _TEXT, "count": _INTEGER,
         "wood": _choice('OAK', 'WALNUT', 'PINE', 'WHITE', 'BLACK'), "color": _COLOR, "shape": _choice('SQUARE', 'ROUND'),
         "walls": _choice('PLASTER', 'BRICK', 'WOOD', 'CONCRETE'), "floor": _choice('BOARDS', 'TILES', 'CONCRETE', 'CARPET'),
         "open": _list(_choice('FRONT', 'RIGHT', 'BACK', 'LEFT', 'TOP')), "openings": {"type": "array", "items": _object({
             "kind": _choice('DOOR', 'WINDOW', 'GAP'), "wall": _choice(*furnish.WALLS), "at": _NUMBER, "width": _NUMBER, "height": _NUMBER,
             "sill": _NUMBER, "floor": _INTEGER}, ["kind", "wall"])},
         "floors": _INTEGER, "roof": _choice('GABLE', 'HIP', 'FLAT'), "lit": {"type": "boolean"}, "empty": {"type": "boolean"},
         "points": _POINTS, "seed": _INTEGER}, ["kind"])},
    {"name": "add_light", "description": "Add one lamp. power in watts (SUN: strength, about 1 to 5). only names the things it lights; everything else stays as it is. angle is how wide a SPOT opens, in degrees.",
     "parameters": _object({
         "kind": _choice('POINT', 'SUN', 'AREA', 'SPOT'), "name": _TEXT, "location": _VECTOR,
         "look_at": _VECTOR, "power": _NUMBER, "color": _COLOR, "size": _NUMBER, "angle": _NUMBER, "only": _NAMES}, ["kind", "location"])},
    {"name": "move_light", "description": (
        "Let light live. For a lamp (name): FIRE or CANDLE flickers, TV, LIGHTNING (times), PULSE, BLINK (every, in seconds), FAULTY (an old tube), POLICE, "
        "FADE (to power in watts, and to a color), COLORS (goes through colors), FOLLOW (a SPOT stays on thing), SWEEP (passes over path). DAY_PASSES needs "
        "no lamp: the sun goes over the sky from_hour to_hour (0 to 24; next morning at 7 is 31), with dusk, stars and moon. strength in percent, 0 takes it away."),
     "parameters": _object({
         "kind": _choice(*lamps.LIVES), "name": _TEXT, "first_frame": _INTEGER, "seconds": _NUMBER, "strength": _NUMBER, "power": _NUMBER, "colors": _list(_COLOR),
         "every": _NUMBER, "times": _INTEGER, "thing": _TEXT, "path": _POINTS, "from_hour": _NUMBER, "to_hour": _NUMBER, "seed": _INTEGER}, ["kind"])},
    {"name": "set_camera", "description": (
        "Place the camera. It takes the person's picture, so it is not for inspecting: look with from does that. Without location it frames the whole scene from the front right. For a camera that moves, for cuts and for a blurred background: film."),
     "parameters": _object({"location": _VECTOR, "look_at": _VECTOR, "lens": _NUMBER})},
    {"name": "film", "description": (
        "One shot of a film, with a camera of its own; call it once for each, and the film cuts from one to the next. It begins where the last one ended, or at "
        "first_frame. subject is who or what is filmed (or at, a point), framing how much of it: EYES, FACE, SHOULDERS, HALF, WHOLE, WIDE, VERY_WIDE. move: "
        "STAY, PAN (turns with it), ORBIT (degrees around it), PUSH_IN and PULL_OUT (to framing_to), FOLLOW (behind it), ALONGSIDE, CRANE (rises by rise metres), "
        "FLY (along path), ZOOM and VERTIGO (to lens_to). angle is from where, in degrees: 0 in front of it, 90 from the right, 180 from behind; up is degrees "
        "above it. blur from 0 to 100 softens what is not in focus; focus names what is sharp, focus_to what becomes sharp in the middle of the shot. "
        "shake is a camera held by hand. It keeps off walls and the ground, and says what is seen. remove takes a shot (at first_frame) or all away."),
     "parameters": _object({
         "move": _choice(*filming.MOVES), "subject": _TEXT, "at": _VECTOR, "framing": _choice(*filming.FRAMINGS), "framing_to": _choice(*filming.FRAMINGS),
         "first_frame": _INTEGER, "seconds": _NUMBER, "angle": _NUMBER, "up": _NUMBER, "degrees": _NUMBER, "rise": _NUMBER, "location": _VECTOR, "path": _POINTS,
         "lens": _NUMBER, "lens_to": _NUMBER, "blur": _NUMBER, "focus": _TEXT, "focus_to": _TEXT, "shake": _NUMBER, "roll": _NUMBER, "place": _choice('LEFT', 'RIGHT'),
         "pace": _choice('SMOOTH', 'STEADY'), "name": _TEXT, "remove": {"type": "boolean"}, "seed": _INTEGER})},
    {"name": "speak", "description": (
        "Let somebody say something in the film, or a narrator. text is exactly what is said; name is the figure or thing that speaks, or a word like Narrator. voice: MAN, "
        "WOMAN, CHILD, DEEP, MONSTER, ROBOT, RADIO, or the name of an installed voice; left out, a figure gets one that fits and keeps it. PERSON is for a line that the person "
        "wants to say in their own voice: the computer stands in until they have recorded it. file is a recording they already have (with text, its words get frames too). It begins at first_frame, or "
        "after what was said last and what the figure does before. speed in percent, pitch in half tones, room for an echo. The mouth of a figure from add_person moves with its words by itself, for recordings "
        "too: never animate lips. The answer gives the frame of every word, so that gestures, looks and cuts can be set to them. One call for each sentence or each turn of a conversation. remove takes it away again."),
     "parameters": _object({
         "text": _TEXT, "name": _TEXT, "voice": _TEXT, "file": _TEXT, "language": {"type": "string", "description": "such as en or de-DE"}, "first_frame": _INTEGER, "speed": _NUMBER, "pitch": _NUMBER,
         "room": _choice('NONE', *noises.ROOMS), "volume": {"type": "number", "description": "percent, 100 is balanced"}, "label": _TEXT, "remove": {"type": "boolean"}})},
    {"name": "add_sound", "description": (
        "Put a sound into the film, at the right frames and in balance with the others. These follow what name does by themselves: STEPS of a person or an animal that walks (ground is found out), "
        "IMPACTS of things that fall or strike something (names for several), ROLLING of a ball or barrel, ENGINE of what drives. All around, in the whole film unless seconds is given: RAIN, WIND, SEA, RIVER, "
        "FIRE, THUNDER (name a lamp with LIGHTNING and it follows the flashes), BIRDS, CRICKETS, TRAFFIC. Once, at first_frame: HIT (one blow; material), SPLASH, EXPLOSION, SHATTER (material), BELL, DOOR, CREAK, KNOCK at a door, CLICK, BEEP, "
        "HEARTBEAT, CLOCK, WHOOSH (with name, when it goes by), MAGIC, SIREN, APPLAUSE. Or file, a sound of the person's own. With name it comes from there: louder when the "
        "camera is near. when sets one of these, or file, to what name does, and it follows if that changes: LANDS, EACH_BLOW, EACH_STEP, STARTS, STOPS, GOES_BY. strength from 0 to 100 is how hard, room gives an echo. remove takes one away, by its label, kind or name."),
     "parameters": _object({
         "kind": _choice(*sounds.KINDS), "file": _TEXT, "name": _TEXT, "names": _NAMES, "when": _choice(*timeline.WHEN), "first_frame": _INTEGER, "seconds": _NUMBER, "strength": _NUMBER,
         "ground": _choice(*noises.GROUNDS), "material": _choice(*sounds.STUFF), "room": _choice('NONE', *noises.ROOMS), "volume": {"type": "number", "description": "percent, 100 is balanced"},
         "label": _TEXT, "seed": _INTEGER, "remove": {"type": "boolean"}})},
    {"name": "add_music", "description": (
        "Compose and play music for the film. It is as long as the film, grows, and its last chord comes in time with the end; it gets quieter while somebody speaks. mood says what it is "
        "like; seed gives another tune, tempo is beats a minute, key a note such as D. The answer gives the frames of the beats, to cut on. Or file, a piece of the person's own. "
        "Do this after the film has its length. first_frame and seconds limit it to a part. There is one piece at a time; remove takes it away."),
     "parameters": _object({
         "mood": _choice(*music.MOODS), "file": _TEXT, "first_frame": _INTEGER, "seconds": _NUMBER, "tempo": _NUMBER, "key": _choice(*music.KEYS), "seed": _INTEGER,
         "volume": {"type": "number", "description": "percent, 100 is balanced"}, "remove": {"type": "boolean"}})},
    {"name": "effect", "description": (
        "What films do with tricks, and nothing here is like the real thing by hand: never build pieces, flames or beams yourself. SHATTER breaks names into real pieces that fall and "
        "lie: when it lands, or when by strikes it (a ball, or a person's hand or foot), or at first_frame; at is the point that is hit, reach lets only what is so near break out, stuff is "
        "what it breaks like. EXPLOSION: fire, smoke, sparks, a flash and a trembling camera, and names fly apart. PUFF of dust or smoke. SMOKE or steam rises from the top of names (chimney, pipe, "
        "cup) or at, all the time: size is how high, reach how wide it comes out, wind carries it. SPARKS, FIREWORK (times), CONFETTI. MAGIC: motes "
        "whirl around names. TRAIL behind what moves. BEAM and BOLT from names or at, to thing or to. ENERGY_BALL, which flies if given thing or to. SHIELD around names, lit where against "
        "hits it. PORTAL, AURA, HOLOGRAM. DISSOLVE lets names, people too, vanish into motes, APPEAR lets them come out of nothing. SHAKE of the camera alone. "
        "Let things move first, then add effects. size is in metres, strength in percent, 60 is usual. What shines gets a glow by itself. remove takes it away, and everything is whole again."),
     "parameters": _object({
         "kind": _choice(*effects.KINDS), "names": _NAMES, "at": _VECTOR, "thing": _TEXT, "to": _VECTOR, "by": _TEXT, "when": _choice(*effects.WHEN), "first_frame": _INTEGER, "seconds": _NUMBER,
         "stuff": _choice(*breaking.STUFF), "pieces": _INTEGER, "reach": _NUMBER, "size": _NUMBER, "strength": _NUMBER, "color": _COLOR, "times": _INTEGER, "against": _NAMES,
         "seed": _INTEGER, "wind": _VECTOR, "remove": {"type": "boolean"}})},
    {"name": "picture_effect", "description": (
        "What is done to the finished picture, in the whole film or from first_frame for seconds: GLOW around bright things, LOOK (look gives the film its colours), VIGNETTE darkens the "
        "corners, GRAIN of film, LENS parts the colours at the edges, BARS of a wide cinema film, FADE_IN at the start and FADE_OUT at the end, DIP through black at a cut (first_frame is the "
        "cut), TITLE writes text over the picture, SUBTITLES write everything that is said, at its time. strength in percent, size of letters in percent of the picture's height. "
        "color is that of the letters or what it fades to. remove takes one away. Shots cannot melt into each other: use DIP."),
     "parameters": _object({
         "kind": _choice(*picture.KINDS), "look": _choice(*picture.LOOKS), "text": _TEXT, "place": _choice(*picture.PLACES), "first_frame": _INTEGER, "seconds": _NUMBER, "strength": _NUMBER,
         "size": _NUMBER, "color": _COLOR, "remove": {"type": "boolean"}})},
    {"name": "real_film", "description": (
        "Real film or a photograph together with what is made here. INTO_FILM puts the scene into file: it finds out how the real camera moved, makes one that moves alike, a ground at z 0 "
        "that takes shadows, and shows the film behind. camera_height is how high the real camera was (1.6 is held in the hand), known two places on the ground and the metres between them; "
        "if the ground is wrong give ground, three or more places on it; if the camera stands still, horizon from the top, 0 to 1. start and seconds choose a part. WHERE tells where places of "
        "the picture are in the scene, on the ground or height above it, or where names are seen. STAND_IN makes names, simple shapes put where a wall or table is in the film, unseen but "
        "hiding what is behind them. CUT_OUT takes somebody filmed before a green or blue cloth and stands them in the scene, height metres tall at location. ON_SCREEN lets file run on the "
        "flat side of names, such as a television. Places are [from the left, from the top], each 0 to 1. remove undoes it."),
     "parameters": _object({
         "kind": _choice(*footage.KINDS), "file": _TEXT, "names": _NAMES, "name": _TEXT, "start": _NUMBER, "seconds": _NUMBER, "first_frame": _INTEGER, "frame": _INTEGER,
         "camera": _choice('MOVES', 'STILL'), "camera_height": _NUMBER, "lens": _NUMBER, "horizon": _NUMBER, "ground": _PLACES, "known": _object({"a": _PLACE, "b": _PLACE, "metres": _NUMBER}, ["a", "b", "metres"]),
         "places": _PLACES, "height": _NUMBER, "location": _VECTOR, "color": _COLOR, "brightness": _NUMBER, "sound": {"type": "boolean"}, "remove": {"type": "boolean"}}, ["kind"])},
    {"name": "timeline", "description": (
        "What happens in the film and at which frame, measured: who begins to move and stops, what lands, every step, act, cut, flash, spoken word, sound and beat. Read it before you "
        "set one thing to another, such as a gesture to a word, a cut to a beat, or a sound to a blow, and to check that they meet. names limits it to some things."),
     "parameters": _object({"names": _NAMES, "first_frame": _INTEGER, "last_frame": _INTEGER})},
    {"name": "animate", "description": (
        "Make one object that is already in the scene move. For a usual movement give motion, and if asked how many "
        "times and seconds: BOUNCE falls and bounces on what is below, HOP jumps on the spot, SPIN turns around, SWING "
        "goes from side to side, FLOAT rises and sinks, SHAKE trembles, GROW appears. It is sized to the object by "
        "itself; height in metres changes that. For any other movement give poses: each has a frame and any of location, "
        "rotation, size, and style says how it goes between them. 24 frames are one second. Distances must fit the "
        "object: a ball 1 m wide has to move about 1 m to be seen moving. If it is made of several objects, name the one "
        "in the middle and give the names of all the others in together: they are tied to it, stay in place and go along."),
     "parameters": _object({
         "name": _OBJECT, "together": _NAMES, "motion": _choice(*motion.READY_MADE), "times": _INTEGER, "seconds": _NUMBER, "height": _NUMBER,
         "style": _choice('STEADY', 'SMOOTH', 'BOUNCY'),
         "poses": {"type": "array", "items": _object({
             "frame": _INTEGER, "location": _VECTOR, "rotation": _DEGREES, "size": _VECTOR}, ["frame"])},
         "first_frame": _INTEGER, "last_frame": _INTEGER}, ["name"])},
    {"name": "act", "description": (
        "Let a figure made with add_person move like a person. It gets a skeleton by itself. motion: WALK or RUN to a place (its feet hold the "
        "ground, it takes stairs and goes around things; path has places on the way, at is where it looks at the end), TURN to at, JUMP, SIT on "
        "an object, STAND, CROUCH, BOW, WAVE, NOD, SHAKE_HEAD, LOOK, POINT or REACH at a place, BREATHE. One call after the other makes a "
        "story: each begins where the last one ended, unless first_frame says otherwise, such as to wave while walking. For any other pose give "
        "poses: each has a frame, joints in degrees from standing (forward is how the joint bends by nature, side is away from the body, twist "
        "to its left) and places for hands, feet or hips. together names the clothes, hat or things it carries. "
        "A four-legged animal from form_body moves like one: WALK, TROT, RUN (gallop), TURN, SIT, LIE, STAND, EAT (from the ground), LOOK, ALIVE (breathes, wags, pricks its ears; "
        "last, over the whole film). For one that is not ready-made also give joints, on its left side inside the body."),
     "parameters": _object({
         "name": _OBJECT, "motion": _choice(*dict.fromkeys(acting.MOTIONS + beasts.MOTIONS)), "to": _VECTOR, "path": _POINTS, "on": _TEXT, "at": _VECTOR,
         "side": _choice('LEFT', 'RIGHT'), "times": _INTEGER, "seconds": _NUMBER, "height": _NUMBER, "first_frame": _INTEGER, "together": _NAMES,
         "poses": _list(_object({
             "frame": _INTEGER, "joints": _list(_object({
                 "joint": _choice(*acting.JOINTS), "forward": _NUMBER, "side": _NUMBER, "twist": _NUMBER}, ["joint"])),
             "places": _list(_object({"part": _choice(*acting.PLACES), "at": _VECTOR}, ["part", "at"]))}, ["frame"])),
         "joints": _list(_object({"joint": _choice(*(word.upper().replace(" ", "_") for word in (*beasts.NEEDED, "ear", "ear tip", "tail"))), "at": _VECTOR}, ["joint", "at"]))}, ["name"])},
    {"name": "small_motion", "description": (
        "The small movements that make a figure from add_person live, laid over whatever else it does. ALIVE: it breathes, blinks, looks about and "
        "shifts its weight, and its hair swings; use it for every figure that is seen for longer than a moment. BLINK (side for a wink), GAZE (its eyes "
        "follow thing or rest on at), EXPRESSION, HAIR (swings with the head; needs hair of 12 mm or more), SWEAT (beads that grow and run down; where), "
        "TEARS, BLUSH. WIND blows through all plants and hair, wind in metres a second: 2 a breeze, 6 moves branches, 20 a storm; name is not needed. "
        "strength in percent, 0 takes it away. It begins at first_frame and lasts seconds; without them, the whole film (EXPRESSION: from when the figure has arrived)."),
     "parameters": _object({
         "kind": _choice(*alive.KINDS), "name": _TEXT, "expression": _choice(*face.EXPRESSIONS), "strength": _NUMBER, "first_frame": _INTEGER, "seconds": _NUMBER,
         "times": _INTEGER, "side": _choice('LEFT', 'RIGHT'), "at": _VECTOR, "thing": _TEXT, "where": _choice(*wet.WHERE), "wind": _VECTOR, "seed": _INTEGER}, ["kind"])},
    {"name": "travel", "description": (
        "Let a vehicle, a bird, a fish, a ball or anything else that has no legs to walk with go along a way: a smooth line through the points of path, beginning where it "
        "stands. It looks where it goes, stays on the ground and tilts with it if it stands on the ground (ground false flies), and leans in "
        "bends by lean degrees (a plane, a bird, a motorbike). wheels are named and turn exactly as far as they roll; together names the other "
        "parts that belong to it. loop closes the way. front is the side that goes ahead, if it is not the one nearest to the way."),
     "parameters": _object({
         "name": _OBJECT, "path": _POINTS, "seconds": _NUMBER, "loop": {"type": "boolean"}, "ground": {"type": "boolean"}, "wheels": _NAMES,
         "together": _NAMES, "front": _choice(*travel.FRONTS), "turn": _choice('AHEAD', 'KEEP'), "lean": _NUMBER, "style": _choice('SMOOTH', 'STEADY'),
         "first_frame": _INTEGER}, ["name", "path"])},
    {"name": "simulate", "description": (
        "Work out what nature does by itself, and measure what came of it. FALL: solid things fall, topple, collide (push throws them, or "
        "only those in pushed, in metres a second; they weigh what their material does, or weight each, or weights single ones, in kg; bounce and friction 0 to 1; exact for hollow things such as a cup). CLOTH: falls over things or "
        "hangs by its pin, in a fabric, in the wind. JELLY: soft things wobble. WATER, SMOKE, FIRE come from the named shape (flows keeps "
        "water running, inside names a vessel or room; for a chimney or a cup take effect SMOKE instead). RAIN, SNOW fall over the scene or at a place, strength in percent. against names "
        "what is hit; without it, everything near. detail 1 is quick, 3 is fine and slow. Model at real size: small things fall quickly."),
     "parameters": _object({
         "kind": _choice(*physics.KINDS), "names": _NAMES, "against": _NAMES, "seconds": _NUMBER, "first_frame": _INTEGER, "push": _VECTOR, "pushed": _NAMES,
         "weight": _NUMBER, "weights": {"type": "array", "items": _object({"name": _OBJECT, "kg": _NUMBER}, ["name", "kg"])}, "bounce": _NUMBER, "friction": _NUMBER, "exact": {"type": "boolean"}, "pin": _choice(*physics.PINS),
         "fabric": _choice(*physics.FABRICS), "wind": _VECTOR, "flows": {"type": "boolean"}, "inside": _TEXT, "hide_source": {"type": "boolean"},
         "at": _VECTOR, "width": _NUMBER, "strength": _NUMBER, "detail": _INTEGER}, ["kind"])},
    {"name": "set_render", "description": "Choose render quality and picture size in pixels.",
     "parameters": _object({
         "quality": _choice('DRAFT', 'GOOD', 'BEST'), "width": _INTEGER, "height": _INTEGER})},
    {"name": "look", "description": (
        "Get a picture to judge the work by. view CAMERA is what will be rendered; FRONT, RIGHT, TOP and the rest "
        "are straight-on views without perspective; REFERENCE is a picture, film, page or 3D model the person attached (reference: its number or name; of a film, frame or moments; of a PDF, page; "
        "region [left, top, right, bottom] in shares from 0 to 1 shows a part of it large, with rulers). style SOLID shows only the "
        "form, RENDERED shows materials, textures and light, WIREFRAME shows the mesh, FINAL works the picture out like the finished one, beside the photo the person attached: slower, for the last judgement. focus frames one object; around (a "
        "point) and width (metres across the picture) zoom in on a detail; from (a point) looks at them from there, as a person who stands there, round corners and under roofs. rulers true draws lines at every tenth with their shares, to read places off for mark. frame looks at another moment; moments (2 to 12) puts "
        "that many from frame to last_frame side by side, to judge a movement by."),
     "parameters": _object({
         "frame": _INTEGER, "last_frame": _INTEGER, "moments": _INTEGER,
         "view": _choice(*views.VIEWS), "style": _choice('SOLID', 'RENDERED', 'WIREFRAME', 'FINAL'), "focus": _TEXT,
         "around": _THREE, "width": _NUMBER, "from": _THREE, "rulers": {"type": "boolean"}, "reference": _TEXT, "page": _INTEGER, "region": {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}})},
    {"name": "compare_picture", "description": (
        "Measure the model against a picture the person attached: how far the outlines agree in percent, and where the model is too "
        "wide or too narrow, in metres. For a picture with a plain or transparent background that shows the thing straight from one side. "
        "names limits it to some objects. Use it again after every correction until it agrees."),
     "parameters": _object({
         "reference": _TEXT, "page": _INTEGER, "view": _choice("FRONT", "BACK", "LEFT", "RIGHT", "TOP", "BOTTOM"), "names": _NAMES}, ["view"])},
    {"name": "compare_model", "description": (
        "Measure the work against a 3D model the person attached, all around: how much of the surface agrees, and where it is too thick, too thin, missing or too much, with places in "
        "the scene and metres. Gives a picture of both beside each other. The reference is laid on the work by itself, turned and scaled; if it lies the wrong way round, give turned, "
        "degrees about the upright axis. names limits it to some objects; reference can also be another thing in the scene. Use it again after every correction."),
     "parameters": _object({
         "names": _NAMES, "reference": _TEXT, "turned": _NUMBER, "view": _choice("FRONT", "BACK", "LEFT", "RIGHT", "TOP", "BOTTOM", "CORNER")})},
    {"name": "follow_model", "description": (
        "Draw the surface of a mesh onto the 3D model the person attached, so that it takes its exact form. First bring the large forms into place, within about a twentieth of the size. "
        "detail first gives the mesh an even skin with points that many metres apart: about a hundredth of the size. strength 0 to 1; around with radius limits it to one place; "
        "farthest is how far a point may go. A figure from add_person follows with its body, before it has a skeleton, hair or clothes."),
     "parameters": _object({
         "name": _OBJECT, "reference": _TEXT, "detail": _NUMBER, "strength": _NUMBER, "around": _THREE, "radius": _NUMBER, "farthest": _NUMBER, "turned": _NUMBER}, ["name"])},
    {"name": "read_reference", "description": "Read a text file or PDF the person attached, or the measures of a 3D model, by its number or name.",
     "parameters": _object({"reference": _TEXT, "from_line": _INTEGER}, ["reference"])},
    {"name": "check_scene", "description": (
        "Without name: what is wrong or slow in the scene. With the name of a mesh: its faults (holes, overlaps, "
        "many-sided faces, doubled points, normals) and how symmetrical it is."),
     "parameters": _object({"name": _OBJECT})},
    {"name": "find_commands", "description": (
        "Search every command of the program, which is everything its buttons, menus and shortcuts do: modelling, "
        "UVs, rigging, constraints, simulation, baking and more. Give one to three words, such as 'bevel edges'."),
     "parameters": _object({"query": _TEXT}, ["query"])},
    {"name": "command_help", "description": (
        "The arguments of one command, with their choices and defaults, and whether it can run right now. Read this "
        "before using a command you are not sure of."),
     "parameters": _object({"command": _TEXT}, ["command"])},
    {"name": "run_command", "description": (
        "Run any command, such as mesh.inset or object.voxel_remesh. arguments is an object; angles are radians. "
        "object makes that object active first and mode switches it (commands starting mesh. need EDIT, and act on "
        "what is selected). Commands that reach files, add-ons or settings outside the scene ask the person first."),
     "parameters": _object({
         "command": _TEXT, "arguments": _FREE, "object": _TEXT, "expect": _EXPECT,
         "mode": _choice('OBJECT', 'EDIT', 'SCULPT', 'POSE', 'VERTEX_PAINT', 'WEIGHT_PAINT', 'TEXTURE_PAINT')},
         ["command"])},
    {"name": "get_settings", "description": (
        "Read any setting: a whole panel of one thing with its values, such as object.modifiers[\"Bevel\"], "
        "scene.cycles, tool_settings.sculpt, data.materials[\"Oak\"] or object.data. Paths start with data, scene, "
        "object (the active one), tool_settings, view_layer or world."),
     "parameters": _object({"path": _TEXT}, ["path"])},
    {"name": "set_settings", "description": (
        "Change any settings, such as scene.cycles.samples or object.modifiers[\"Bevel\"].width. Pointers take "
        "the name of the thing to point at, colours a list or #RRGGBB, angles radians."),
     "parameters": _object({
         "changes": _list(_object({"path": _TEXT, "value": {}}, ["path", "value"]))}, ["changes"])},
    {"name": "read_mesh", "description": (
        "Exact coordinates of a mesh's points, edges or faces, in scene metres. With points instead, the nearest "
        "place on the surface to each, which way it faces, and on which face: use it to aim sculpt strokes."),
     "parameters": _object({
         "name": _OBJECT, "element": _ELEMENT, "selected_only": {"type": "boolean"}, "offset": _INTEGER,
         "limit": _INTEGER, "points": _POINTS}, ["name"])},
    {"name": "select_mesh", "description": (
        "Choose parts of a mesh by description, ready for mesh commands: by the name of a part, facing (within angle degrees), inside a "
        "box (box_min, box_max), near a point within radius, by indices, open boundary, non_manifold, or all. "
        "Conditions combine. grow widens the selection by that many steps."),
     "parameters": _object({
         "name": _OBJECT, "element": _ELEMENT, "action": _choice('SET', 'ADD', 'REMOVE'), "all": {"type": "boolean"}, "part": _TEXT,
         "indices": _list(_INTEGER), "facing": _choice("+X", "-X", "+Y", "-Y", "+Z", "-Z"), "angle": _NUMBER,
         "box_min": _THREE, "box_max": _THREE, "near": _THREE, "radius": _NUMBER, "boundary": {"type": "boolean"},
         "non_manifold": {"type": "boolean"}, "grow": _INTEGER}, ["name"])},
    {"name": "move_vertices", "description": (
        "Reshape part of a mesh by exact amounts. The points are indices, or else those now selected. Move them "
        "(by), stretch or shrink them (scale) or turn them (rotate) about pivot, which is their middle if not given, "
        "push them out along their normals (along_normals, metres; below 0 pulls in), or give each its new position "
        "(to, same order as indices). falloff (metres) carries the surface around them along smoothly."),
     "parameters": _object({
         "name": _OBJECT, "indices": _list(_INTEGER), "by": _THREE, "scale": _THREE,
         "rotate": {**_THREE, "description": "[x, y, z] degrees"}, "along_normals": _NUMBER, "pivot": _THREE,
         "to": _POINTS, "falloff": _NUMBER, "expect": _EXPECT}, ["name"])},
    {"name": "edit_part", "description": (
        "One exact change to one region of a finished shape and to nothing else: the first choice when the person wants something altered. Say where: part, near with radius, box_min and box_max, "
        "facing, piece (true, with near: the loose piece there), indices, selected or all; conditions combine. Then what to do. MOVE (by), RESIZE (size of the region in metres, 0 leaves a side, or "
        "scale), TURN (rotate), PUSH (amount along the surface's own direction, below 0 inwards), STRETCH (longer without distortion: axis, amount or the wanted size, at = where it is drawn "
        "apart, a place in a long even part; side MIN moves the lower end), FLATTEN, SMOOTH (strength, times), EXTRUDE (amount), INSET (amount, depth), ROUND (sharp edges there, amount, "
        "segments), CREASE (strength), HEAL (takes away a crease, wrinkle, scratch, dent or bump in the region and leaves the surface as even as what is round it, and on skin the drawn lines too; strength 1 is all of it; mark the place first), LINE (a new line of edges at axis, at), DELETE, FILL (closes openings), DETACH (new_name). soft (metres) lets the surface around go along, measured along the "
        "surface; mirror does the same on the other side. What would tear or turn the shape over is refused, and it says that all else is where it was."),
     "parameters": _object({
         "name": _OBJECT, "do": _choice(*surgery.WHAT), "part": _TEXT, "near": _THREE, "radius": _NUMBER, "box_min": _THREE, "box_max": _THREE, "facing": _choice("+X", "-X", "+Y", "-Y", "+Z", "-Z"),
         "angle": _NUMBER, "piece": {"type": "boolean"}, "indices": _list(_INTEGER), "selected": {"type": "boolean"}, "all": {"type": "boolean"}, "by": _THREE, "size": _THREE, "scale": _THREE,
         "rotate": {**_THREE, "description": "[x, y, z] degrees"}, "pivot": _THREE, "amount": _NUMBER, "axis": _choice('X', 'Y', 'Z'), "at": _NUMBER, "to": _NUMBER, "side": _choice('MIN', 'MAX'),
         "soft": _NUMBER, "mirror": {"type": "boolean"}, "strength": _NUMBER, "times": _INTEGER, "skin": {"type": "boolean"}, "segments": _INTEGER, "depth": _NUMBER, "sharper_than": _NUMBER, "new_name": _TEXT,
         "all_copies": {"type": "boolean"}, "expect": _EXPECT}, ["name", "do"])},
    {"name": "sculpt", "description": (
        "Sculpt with a real brush. Each stroke is a list of points on the surface, in scene metres; the brush "
        "travels through them. radius is in metres, strength 0 to 1, invert carves instead of building. Grab, Snake "
        "Hook, Pull, Elastic Grab, Thumb and Nudge take hold at the first point and drag to the last. symmetry mirrors the "
        "stroke across the object's own axes. detail first rebuilds the mesh as one even skin with points that many metres apart: about an "
        "eighth of the radius, and needed on anything made of few faces."),
     "parameters": _object({
         "name": _OBJECT, "brush": _choice(*sculpting.BRUSHES), "radius": _NUMBER, "strength": _NUMBER,
         "strokes": _list(_object({"points": _POINTS}, ["points"])), "invert": {"type": "boolean"},
         "symmetry": _list(_choice('X', 'Y', 'Z')), "pressure": _NUMBER, "detail": _NUMBER, "expect": _EXPECT}, ["name", "brush", "radius", "strokes"])},
    {"name": "paint", "description": (
        "Paint colour onto the surface of a mesh, over the material it has. Each stroke is a list of points on the surface in scene "
        "metres; one point makes a dot. width is the full width of the stroke in metres (radius is half of it), softness 0 to 1 is how much of it fades out, strength 0 to 1. symmetry "
        "mirrors across the object's own axes. fill paints all of it, erase takes paint off, replace takes all earlier paint off first. For pictures, stripes, logos, make-up, "
        "dirt and wear in exact places; for patterns all over use edit_nodes."),
     "parameters": _object({
         "name": _OBJECT, "color": {"type": "string", "description": "#RRGGBB"}, "strokes": _list(_object({"points": _POINTS}, ["points"])),
         "width": _NUMBER, "radius": _NUMBER, "strength": _NUMBER, "softness": _NUMBER, "symmetry": _list(_choice('X', 'Y', 'Z')),
         "fill": {"type": "boolean"}, "erase": {"type": "boolean"}, "replace": {"type": "boolean"}}, ["name", "color"])},
    {"name": "draw", "description": (
        "Draw lines in space with grease pencil, for sketches, outlines, writing and hand-drawn animation. Points are in scene metres, width is "
        "the full width of the line. closed joins the ends, fill_color fills closed strokes. With frame, the strokes are what is seen from "
        "that frame on, so one call for each frame makes a drawn film; replace clears that frame first."),
     "parameters": _object({
         "name": _TEXT, "color": {"type": "string", "description": "#RRGGBB"}, "fill_color": {"type": "string", "description": "#RRGGBB"},
         "width": _NUMBER, "radius": _NUMBER, "layer": _TEXT, "frame": _INTEGER, "replace": {"type": "boolean"},
         "strokes": _list(_object({"points": _POINTS, "closed": {"type": "boolean"}}, ["points"]))}, ["color", "strokes"])},
    {"name": "edit_nodes", "description": (
        "Build or adjust the nodes of a material, the world, an object's geometry nodes, or COMPOSITOR, the effects on the finished picture "
        "(glow, blur, colour; what goes into the node Picture is what is saved): add nodes (type like "
        "ShaderNodeTexNoise), set their inputs and settings, link and remove them. A missing material is created. "
        "With nothing to change it lists the nodes."),
     "parameters": _object({
         "target": _choice('MATERIAL', 'WORLD', 'GEOMETRY', 'COMPOSITOR'), "name": _TEXT,
         "add": _list(_object({
             "type": _TEXT, "name": _TEXT, "inputs": _FREE, "settings": _FREE,
             "location": _list(_NUMBER)}, ["type"])),
         "set": _list(_object({"node": _TEXT, "inputs": _FREE, "settings": _FREE}, ["node"])),
         "link": _list(_object({
             "from_node": _TEXT, "from_output": _TEXT, "to_node": _TEXT, "to_input": _TEXT},
             ["from_node", "from_output", "to_node", "to_input"])),
         "remove": _NAMES}, ["target"])},
    {"name": "name_part", "description": (
        "Give the points that are selected now (select_mesh) a name, such as 'handle' or 'left ear', so that you and the "
        "person can point at that part of the object later."),
     "parameters": _object({"name": _OBJECT, "part": _TEXT}, ["name", "part"])},
    {"name": "list_files", "description": (
        "The names of the files and folders in the person's project folder: scenes, 3D models, pictures and finished "
        "pictures. folder shows only what is in that one."),
     "parameters": _object({"folder": _TEXT})},
    {"name": "bring_file", "description": (
        "Put a file of the project folder into the scene: the things of another scene, a 3D model, a drawing, or a picture as "
        "an upright panel. file is its name as list_files gives it."),
     "parameters": _object({"file": _TEXT}, ["file"])},
    {"name": "read_skill", "description": (
        "Read a short guide on doing one kind of work well. Do so before work of that kind if it was not sent to you."),
     "parameters": _object({"skill": _choice(*skills.known(), *ways.keys())}, ["skill"])},
    {"name": "history", "description": (
        "Earlier conversations with the person, kept on this computer. Use it when they speak of work done before: LIST them, "
        "SEARCH their words with text, or READ one with its id."),
     "parameters": _object({"action": _choice("LIST", "SEARCH", "READ"), "id": _TEXT, "text": _TEXT, "offset": _INTEGER}, ["action"])},
    {"name": "remember", "description": (
        "Keep a short note for later conversations: how the person likes things (about PERSON), or a fact about this project that "
        "will matter (about PROJECT). forget removes the notes that have those words. Never a password or a key."),
     "parameters": _object({"note": _TEXT, "about": _choice("PERSON", "PROJECT"), "forget": _TEXT})},
    {"name": "undo", "description": "Take back your own last changes in this request, one step per change.",
     "parameters": _object({"steps": _INTEGER})},
    {"name": "run_python", "description": (
        "Run Python with the bpy module for anything the other tools cannot do (modifiers, nodes, rigs, "
        "batch changes). It is stopped after two minutes. The person may have to approve each script, so explain what it does in `why`. "
        "Printed output is returned."),
     "parameters": _object({"code": _TEXT, "why": _TEXT, "expect": _EXPECT}, ["code", "why"])},
]
for _tool in TOOLS:
    _tool.setdefault("parameters", _object({}))

_BY_NAME = {tool["name"]: tool for tool in TOOLS}

# Tools that change nothing in the model; everything else is preceded by a checkpoint.
READ_ONLY = {"find_in_library", "timeline", "plan", "compare_picture", "compare_model", "read_reference", "get_scene", "check_scene", "look", "find_commands", "command_help", "get_settings", "read_mesh",
             "select_mesh", "measure", "compare", "calculate", "list_files", "read_skill", "history", "remember"}


def needs_approval(name, ask_first, arguments=None):
    """
    Scripts always need a yes, and so does anything that reaches outside the open
    scene. ``ask_first`` extends that to every change.
    """
    arguments = arguments or {}
    if name == "run_python":
        return True
    if name == "run_command" and commands.reaches_outside(arguments.get("command", ""), arguments.get("arguments")):
        return True
    if name == "set_settings" and commands.points_at_files(arguments.get("changes")):
        return True
    if name == "edit_nodes" and nodes.reads_files(arguments):
        return True
    if name == "bring_file" and files.asks(arguments) or name == "use_textures" and dressing.asks(arguments) or name == "add_label" and dressing.asks({"files": [arguments.get("file") or ""]}):
        return True
    if name in {"speak", "add_sound", "add_music"} and sounds.asks(arguments) or name == "real_film" and footage.asks(arguments):
        return True
    if name == "bake_textures" and baking.asks(arguments) or name == "use_from_library" and library.asks(arguments):
        return True
    return ask_first and name not in READ_ONLY


def asks(name, arguments=None):
    """Whether this call needs a yes, as the person has set it, and why it does although auto mode is on."""
    if state.data["assistant_auto"]:
        why = "it goes online to a free library for the first time" if name == "use_from_library" and library.asks(arguments) else auto.stops(name, arguments)
        return bool(why), why
    return needs_approval(name, state.data["assistant_ask_first"], arguments), ""


def approval_text(name, arguments):
    """
    ``(sentence, code)`` for the question to the person. Built from what will
    really happen; ``code`` is shown in full and may be empty.
    """
    if name == "run_python":
        return "Run a script. It says: " + one_line(arguments.get("why", ""))[:300], arguments.get("code", "")
    if name == "use_from_library" and library.asks(arguments):
        return library.question(arguments), ""
    if name == "run_command" and commands.reaches_outside(arguments.get("command", ""), arguments.get("arguments")):
        inner = "".join("\n    {:s}={!r},".format(key, value)
                        for key, value in (arguments.get("arguments") or {}).items())
        code = "bpy.ops.{:s}({:s})".format(arguments["command"], inner + "\n" if inner else "")
        if arguments.get("object"):
            code += "\n# on the object {!r}".format(arguments["object"])
        return "Use a command that reaches outside your scene (files, add-ons, settings or code):", code
    if name == "set_settings" and commands.points_at_files(arguments.get("changes")):
        return "Change these settings, which include where a file is:", "\n".join(
            "{:s} = {!r}".format(change["path"], change.get("value")) for change in arguments["changes"])
    if name == "edit_nodes" and nodes.reads_files(arguments):
        return "Use nodes that read a file from this computer. What is in it can then be seen by the model:", json.dumps(
            {key: arguments[key] for key in ("target", "name", "add", "set", "link", "remove") if key in arguments},
            indent=2, ensure_ascii=False)
    return describe(name, arguments, exact=True), ""


def _is_numbers(schema):
    return schema.get("type") == "array" and schema.get("items", {}).get("type") == "number"


def _coerce(value, schema, key=""):
    """
    Small models often send numbers and lists as text, one thing instead of a list of it, or a name written a little
    differently. Read what can only be meant one way, then validate as usual.
    """
    kind = schema.get("type")
    if isinstance(value, str) and kind in {"array", "object", "number", "integer", "boolean"}:
        try:
            value = json.loads(value)
        except ValueError:
            if kind in {"number", "integer"}:
                return maths.value(value)
            if kind == "boolean":
                return {"true": True, "yes": True, "on": True, "false": False, "no": False, "off": False}.get(value.strip().lower(), value)
            if _is_numbers(schema):
                value = [part for part in value.strip("()[] ").replace(";", ",").replace(",", " , ").split(",") if part.strip()] \
                    if "," in value else value.split()
            elif kind == "array" and schema.get("items", {}).get("type") == "string":
                value = [part.strip() for part in value.strip("[]").split(",") if part.strip()] \
                    if value not in bpy.context.scene.objects else [value]
    if kind == "boolean" and value in (0, 1):
        return bool(value)
    if kind == "string" and "enum" in schema:
        if isinstance(value, list) and len(value) == 1:
            value = value[0]
        return adapt.closest(value, schema["enum"]) or value if isinstance(value, str) else value
    if kind == "string" and isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    if kind == "object" and isinstance(value, dict):
        properties = schema.get("properties", {})
        if not properties:
            return value
        read = {}
        for name, item in value.items():
            if item is None and name not in schema.get("required", ()) and properties.get(name, {}).get("type"):
                continue  # Nothing is what they send for what they leave out.
            known = adapt.closest(name, properties)
            if not known or (known != name and known in value) or known in read:
                known = name
            read[known] = _coerce(item, properties.get(known, {}), known)
        return read
    if kind == "array" and "items" in schema:
        items, three = schema["items"], schema.get("minItems") == 3
        if isinstance(value, dict) and three and {"x", "y", "z"} <= {str(name).lower() for name in value}:
            by_letter = {str(name).lower(): item for name, item in value.items()}
            value = [by_letter[axis] for axis in "xyz"]
        elif three and key == "size" and isinstance(value, (int, float)) and not isinstance(value, bool):
            value = [value] * 3
        elif _is_numbers(items) and isinstance(value, list) and value and all(isinstance(v, (int, float)) for v in value):
            value = [value]  # One point instead of a list of points.
        elif not three and isinstance(value, {"string": str, "object": dict, "array": list}.get(items.get("type"), ())) and \
                not isinstance(value, list):
            value = [value]  # One thing instead of a list of it.
        if isinstance(value, list):
            return [_coerce(item, items, key) for item in value]
    return value


def signature(name):
    """What a tool takes, on one line."""
    def words(schema):
        kind = schema.get("type")
        if "enum" in schema:
            return "|".join(schema["enum"][:12]) + ("|..." if len(schema["enum"]) > 12 else "")
        if kind == "array":
            return "[x, y, z]" if schema.get("minItems") == 3 else "[{:s}, ...]".format(words(schema.get("items", {})))
        if kind == "object" and schema.get("properties"):
            return "{" + ", ".join("{:s}: {:s}".format(key, words(item)) for key, item in schema["properties"].items()) + "}"
        return {"string": "text", "number": "number", "integer": "whole number", "boolean": "true|false", "object": "{...}"}.get(kind, "value")

    schema = _BY_NAME[name]["parameters"]
    must = schema.get("required", ())
    parts = ["{:s}{:s}: {:s}".format(key, "" if key in must else "?", words(item)) for key, item in schema["properties"].items()]
    return "{:s} takes {{{:s}}}{:s}".format(name, ", ".join(parts), "; ? may be left out" if len(must) < len(parts) else "")


def known_name(name):
    """The tool that is meant by a name, or the name as it is."""
    return adapt.tool_name(name, _BY_NAME)


def _validate(value, schema, path):
    kind = schema.get("type")
    checks = {
        "object": dict, "array": list, "string": str, "boolean": bool,
        "number": (int, float), "integer": (int, float),
    }
    if kind and not isinstance(value, checks[kind]):
        raise ToolError("{:s} must be {:s}".format(path, kind))
    if kind in {"number", "integer"}:
        if isinstance(value, bool) or not math.isfinite(value):
            raise ToolError("{:s} must be a finite number".format(path))
        if kind == "integer" and value != int(value):
            raise ToolError("{:s} must be a whole number".format(path))
    if "enum" in schema and value not in schema["enum"]:
        raise ToolError("{:s} must be one of {:s}".format(path, ", ".join(schema["enum"])))
    if kind == "object" and "properties" in schema:
        properties = schema["properties"]
        for key in schema.get("required", ()):
            if key not in value:
                raise ToolError("{:s} is missing".format(key))
        for key, item in value.items():
            _validate(item, properties[key], key)
    elif kind == "array" and "items" in schema:
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", len(value)):
            raise ToolError("{:s} needs {:d} numbers".format(path, schema.get("minItems", 0)))
        for index, item in enumerate(value):
            _validate(item, schema["items"], "{:s}[{:d}]".format(path, index))


_LIST = 7000  # Letters of a list of objects at once.


def _get_scene(args):
    scene = bpy.context.scene
    bpy.context.view_layer.update()  # So that positions include changes made a moment ago.
    lines, letters = [], 0
    chosen = [_find(name) for name in args["names"]] if args.get("names") else [o for o in scene.objects if bursts.TAG not in o]
    alike = {}
    if not args.get("names"):
        # Of many copies of one thing the first is listed, and how many there are.
        shapes = {}
        for obj in chosen:
            if obj.type == 'MESH':
                shapes.setdefault(obj.data.name, []).append(obj)
        alike = {members[0].name: members for members in shapes.values() if len(members) >= 5}
        left_out = {obj.name for members in alike.values() for obj in members[1:]}
        chosen = [obj for obj in chosen if obj.name not in left_out]
    offset = min(max(int(args.get("offset", 0)), 0), len(chosen))
    for number, obj in enumerate(chosen[offset:], offset):
        if letters > _LIST:
            lines.append("... and {:d} more: call get_scene with offset {:d} for them, or with names".format(len(chosen) - number, number))
            break
        lowest, highest = motion._bounds(obj)
        size = highest - lowest if copies.TAG in obj else obj.dimensions
        line = "{:s} [{:s}] at {!s} size {!s}".format(obj.name, obj.type, _rounded(obj.matrix_world.translation), _rounded(size))
        if copies.TAG in obj:
            line += ", shows {:d} copies of {:s} as one".format(
                len(obj.data.vertices), "/".join(one_line(shown[0].name) for shown in copies.sources(obj)[:6]))
        if obj.parent:
            line += ", tied to " + one_line(obj.parent.name)
        if obj.type in {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}:
            # Said outright: working it out from the centre and the size is where small models slip.
            line += ", bottom z {:s}, top z {:s}".format(figure(lowest.z), figure(highest.z))
        if any(abs(a) > 1e-4 for a in obj.rotation_euler):
            line += " rotation {!s}".format([round(math.degrees(a), 3) for a in obj.rotation_euler])
        if obj.type == 'MESH':
            line += ", {:d} points".format(len(obj.data.vertices))
            mats = [s.material.name for s in obj.material_slots if s.material]
            if mats:
                line += ", material " + "/".join(mats)
        if obj.type == 'LIGHT':
            line += ", {:s} power {:.0f}".format(obj.data.type, obj.data.energy)
        if obj.modifiers:
            line += ", modifiers " + "/".join(m.type for m in obj.modifiers)
        named = project.parts_of(obj)
        if named:
            line += ", parts " + "/".join(one_line(part) for part in named[:30])
        if motion.pose_frames(obj):
            line += ", poses " + motion.told(motion.pose_frames(obj))
        if obj.name in alike:
            boxes = [motion._bounds(other) for other in alike[obj.name]]
            line += "; {:d} more with the same shape, {:s} to {:s}, all together from {!s} to {!s}".format(
                len(boxes) - 1, alike[obj.name][1].name, alike[obj.name][-1].name, *(
                    _rounded(f(box[side][i] for box in boxes) for i in range(3)) for side, f in ((0, min), (1, max))))
        lines.append(line)
        letters += len(line) + 1
    lines.append("camera: {:s}".format(scene.camera.name if scene.camera else "none"))
    lines.append("frames {:d} to {:d} at {:d} per second".format(
        scene.frame_start, scene.frame_end, scene.render.fps))
    lines.append("render: {:s} {:d}x{:d} at {:d}%".format(
        scene.render.engine, scene.render.resolution_x, scene.render.resolution_y,
        scene.render.resolution_percentage))
    lines += footage.listing() + effects.listing() + mixing.listing()
    return "\n".join(lines)


def _new_object(name, data, location):
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    bpy.context.scene.collection.objects.link(obj)
    stages.make_active(bpy.context, obj)
    return obj


def _resize(obj, size):
    size = _vector(size, "size")
    bpy.context.view_layer.update()
    current = obj.dimensions
    obj.scale = [s * (t / c) if c > 1e-9 and t > 0 else s for s, t, c in zip(obj.scale, size, current)]


def _sunk(obj):
    """Said when something new stands a little way inside what is below it, which a model cannot see."""
    low, high = motion._bounds(obj)
    near = touch(max(high - low), 1e-4)
    for other in bpy.context.scene.objects:
        if other == obj or other.type != 'MESH' or lighting.FLOOR_TAG in other:
            continue
        under, over = motion._bounds(other)
        depth = over.z - low.z
        within = all(under[i] <= low[i] + near and high[i] <= over[i] + near for i in (0, 1))
        if within and under.z - near <= low.z and near * 10 < depth < (high.z - low.z) * 0.5:
            return ". NOTE: its bottom is {:s} m inside {:s}, whose top is z {:s}. If it should stand on that, set its z to {:s}".format(
                figure(depth), other.name, figure(over.z), figure(obj.location.z + depth))
    if low.z < -near * 10 and high.z > near * 10:
        return ". NOTE: location is the middle of it, so {:s} m of it are under the floor (z 0). To stand on the floor its z has to be {:s}".format(
            figure(-low.z), figure(obj.location.z - low.z))
    return ""


def _ring(name, shape, size, hole):
    """A ring with a round section, or a tube, around z, in its real measures: as wide as ``size`` and open by ``hole``."""
    wide, high = size[0], size[2]
    outer, inner = wide / 2, hole / 2
    if shape == 'TORUS':
        section = [((outer + inner) / 2 + math.cos(a) * (outer - inner) / 2, math.sin(a) * high / 2) for a in (math.tau * i / 24 for i in range(24))]
    else:
        section = [(inner, -high / 2), (outer, -high / 2), (outer, high / 2), (inner, high / 2)]
    around, along = 128, len(section)
    points = [(r * math.cos(a), r * math.sin(a), z) for a in (math.tau * i / around for i in range(around)) for r, z in section]
    faces = [(i * along + j, (i + 1) % around * along + j, (i + 1) % around * along + (j + 1) % along, i * along + (j + 1) % along)
             for i in range(around) for j in range(along)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(points, [], faces)
    mesh.polygons.foreach_set("use_smooth", [shape == 'TORUS' or j % 2 == 1 for _i in range(around) for j in range(along)])
    if shape != 'TORUS':
        mesh.update()
        mesh.set_sharp_from_angle(angle=math.radians(40))
    return mesh


def _add_object(args):
    shape = args["shape"]
    location = _vector(args.get("location", (0, 0, 0)), "location")
    name = args.get("name") or shape.title()
    twin = bpy.context.scene.objects.get(args.get("name") or "")
    if twin is not None and twin.name in desk.now().made and "size" in args and twin.type == 'MESH' and all(
            abs(is_ - asked) <= 0.01 * asked + 1e-6 for is_, asked in zip(sorted(twin.dimensions), sorted(_vector(args["size"], "size")))) and \
            not plan.beside([twin.name])[0]:  # What was not as planned may be made again.
        raise ToolError("nothing was added: you made {0:s} already, in this same size, and it is in the scene at {1!s}. Go on with that one; update_object changes it. "
                        "If a second one is really wanted, give it a name of its own".format(one_line(twin.name), [round(v, 4) for v in twin.location]))
    stages.set_mode('OBJECT')
    if shape == 'EMPTY':
        obj = _new_object(name, None, location)
    elif shape == 'TEXT':
        curve = bpy.data.curves.new(name, 'FONT')
        curve.body = args.get("text", name)
        curve.align_x = 'CENTER'
        obj = _new_object(name, curve, location)
    elif shape == 'CUBE':
        obj = _new_object(name, guide.box_mesh(name, [((0, 0, 0), (1, 1, 1))]), location)
    elif args.get("hole"):
        hole, size = args["hole"], list(_vector(args.get("size", (0, 0, 0)), "size"))
        if shape not in {'TORUS', 'CYLINDER'}:
            raise ToolError("hole is for TORUS, a ring, and CYLINDER, a tube. Into other shapes combine cuts one")
        if not size[0] > hole > 0 or not size[1] > 0 or not size[2] > 0:
            raise ToolError("hole is the inside diameter, {:s}, so size has to be given too, and its width and depth, the outside diameter, have to be "
                            "larger: the hole and two times how thick the ring is".format(figure(hole)))
        obj = _new_object(name, _ring(name, shape, size, hole), location)
    else:
        operator = {
            'SPHERE': lambda: bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, radius=0.5),
            'ICOSPHERE': lambda: bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=0.5),
            'CYLINDER': lambda: bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=0.5, depth=1.0),
            'CONE': lambda: bpy.ops.mesh.primitive_cone_add(vertices=48, radius1=0.5, depth=1.0),
            'TORUS': lambda: bpy.ops.mesh.primitive_torus_add(major_radius=0.375, minor_radius=0.125),
            'PLANE': lambda: bpy.ops.mesh.primitive_plane_add(size=1.0),
        }[shape]
        operator()
        obj = bpy.context.view_layer.objects.active
        obj.name = name
        obj.location = location
        if shape in {'SPHERE', 'ICOSPHERE', 'TORUS'}:
            bpy.ops.object.shade_smooth()
        elif shape in {'CYLINDER', 'CONE'}:  # Round around, with a sharp edge at the ends.
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
    if "size" in args:
        _resize(obj, args["size"])
    if "rotation" in args:
        obj.rotation_euler = [math.radians(a) for a in _vector(args["rotation"], "rotation")]
    where = ""
    if obj.type == 'MESH':
        bpy.context.view_layer.update()
        heights = [(obj.matrix_world @ Vector(corner)).z for corner in obj.bound_box]
        where = ", bottom z {:s}, top z {:s}".format(figure(min(heights)), figure(max(heights)))
        if shape == 'TORUS' and not args.get("hole"):
            where += ", the hole in it {:s} m wide; hole sets that".format(figure(precision.hole(obj) or 0.0))
        where += _sunk(obj)
    if obj.name != name and args.get("name"):
        return ("added {0:s}: there already was a {1:s}, so the new one has another name. If you meant the one that was "
                "there, remove {0:s} with delete_objects and change {1:s}").format(obj.name, name)
    return "added {:s}{:s}".format(obj.name, where)


def _create_mesh(args):
    vertices = args["vertices"]
    faces = args["faces"]
    if not vertices or max(len(vertices), len(faces)) > 1_000_000:
        raise ToolError("a mesh needs 1 to 1000000 vertices and at most 1000000 faces")
    if any(len(v) != 3 for v in vertices):
        raise ToolError("a vertex needs three numbers")
    points, off = precision.near_its_middle([[float(c) for c in v] for v in vertices])
    for face in faces:
        if len(face) < 3 or len(set(face)) != len(face) or any(not 0 <= i < len(points) for i in face):
            raise ToolError("face {!s} is not valid for {:d} vertices".format(face, len(points)))
    mesh = bpy.data.meshes.new(args["name"])
    mesh.from_pydata(points, [], [[int(i) for i in f] for f in faces])
    if any(off):
        mesh["aratasi_middle"] = off
    mesh.validate()
    if args.get("smooth"):
        mesh.shade_smooth()
    mesh.update()
    stages.set_mode('OBJECT')
    obj = _new_object(args["name"], mesh, [a + b for a, b in zip(_vector(args.get("location", (0, 0, 0)), "location"), off)])
    return "added {:s} with {:d} points and {:d} faces".format(obj.name, len(mesh.vertices), len(mesh.polygons))


def _standing(obj):
    """Where an object is, how it is turned and how big it is, as the eye would have it."""
    bpy.context.view_layer.update()
    return {
        "location": _rounded(obj.matrix_world.translation),
        "rotation": [round(math.degrees(a), 3) for a in obj.matrix_world.to_euler()],
        "size": _rounded(obj.dimensions)}


def _held_point(obj, keep):
    """The middle of an object's bottom, or its centre or top: what stays put when it is resized."""
    bpy.context.view_layer.update()
    low, high = precision.bounds(obj)
    point = (low + high) / 2
    if keep != 'CENTER':
        point.z = low.z if keep == 'BOTTOM' else high.z
    return point


def _move_all(args):
    """update_object with the name of a collection: everything in it moves by the same."""
    names = expand([args["name"]])
    if any(key not in {"name", "move_by"} for key in args) or "move_by" not in args:
        raise ToolError("{:s} is a collection of {:d} objects. Only move_by works on all of them at once".format(one_line(args["name"]), len(names)))
    stages.set_mode('OBJECT')
    step = _vector(args["move_by"], "move_by")
    things = [_find(name) for name in names]
    for thing in things:
        if thing.parent not in things:
            precision.shift(thing, step)
    desk.now().along.update(names)
    return "moved all {:d} in {:s} by {!s}".format(len(names), one_line(args["name"]), _rounded(step))


def _update_object(args):
    if args["name"] not in bpy.context.scene.objects and expand([args["name"]]) != [args["name"]]:
        return _move_all(args)
    obj = _find(args["name"])
    if any(key in args for key in ("location", "move_by", "rotation", "rotate_by", "size", "scale_by")):
        repeating.in_line(obj, args)
    if skeleton.LANDMARKS in obj:
        _in_proportion(obj, args)
    others = repeating.company(obj, args)
    stages.set_mode('OBJECT')
    before = _standing(obj)
    stood = obj.matrix_world.copy()
    if "location" in args:
        if obj.parent:  # Where it is to be seen, not where it is beside what it is tied to.
            precision.shift(obj, Vector(_vector(args["location"], "location")) - obj.matrix_world.translation)
        else:
            obj.location = _vector(args["location"], "location")
    if "rotation" in args:
        obj.rotation_mode = 'XYZ'
        obj.rotation_euler = [math.radians(a) for a in _vector(args["rotation"], "rotation")]
    if "rotate_by" in args:
        obj.rotation_mode = 'XYZ'
        obj.rotation_euler = [a + math.radians(d) for a, d in
                              zip(obj.rotation_euler, _vector(args["rotate_by"], "rotate_by"))]
    if "size" in args or "scale_by" in args:
        keep = args.get("keep", 'BOTTOM')
        held = None if "location" in args else _held_point(obj, keep)
        if "size" in args:
            _resize(obj, args["size"])
        if "scale_by" in args:
            obj.scale = [s * f for s, f in zip(obj.scale, _vector(args["scale_by"], "scale_by"))]
        if held is not None:
            precision.shift(obj, held - _held_point(obj, keep))
    if "move_by" in args:
        bpy.context.view_layer.update()
        precision.shift(obj, _vector(args["move_by"], "move_by"))
    if "visible" in args:
        obj.hide_set(not args["visible"])
        obj.hide_render = not args["visible"]
    if args.get("new_name"):
        old = obj.name
        obj.name = args["new_name"]
        desk.renamed(old, obj.name)
        effects.follow(old, obj.name)
    moved = ""
    if args.get("collection"):
        scene = bpy.context.scene
        ours = [scene.collection, *scene.collection.children_recursive]
        wanted = next((c for c in ours if c.name.lower() == args["collection"].lower()), None)
        if wanted is None:
            wanted = bpy.data.collections.new(args["collection"])
            scene.collection.children.link(wanted)
        for collection in [c for c in obj.users_collection if c in ours and c != wanted]:
            collection.objects.unlink(obj)
        if obj.name not in wanted.objects:
            wanted.objects.link(obj)
        moved = "; now in the collection " + one_line(wanted.name)
        bpy.context.view_layer.update()
    after = _standing(obj)
    moved += repeating.follow(others, stood, obj)
    if skeleton.LANDMARKS in obj and before["location"] != after["location"]:
        moved += _floating(obj)
    changed = "; ".join("{:s} {!s} -> {!s}".format(key, before[key], after[key])
                        for key in before if before[key] != after[key])
    return "updated {:s}: {:s}{:s}".format(obj.name, changed or "position, turn and size are as they were", moved)


def _in_proportion(figure, args):
    """Refuse to squash a person. With only its height given, the rest follows."""
    if "size" in args:
        size, now = _vector(args["size"], "size"), figure.dimensions
        given = [t / c for t, c in zip(size, now) if t > 0 and c > 1e-9]
        if len(given) == 1:
            args["scale_by"] = [given[0] * f for f in args.get("scale_by", (1, 1, 1))]
            del args["size"]
    sides = [abs(v) for v in figure.scale]
    if "size" in args:
        sides = [s * (t / c if t > 0 and c > 1e-9 else 1) for s, t, c in zip(sides, _vector(args["size"], "size"), figure.dimensions)]
    if "scale_by" in args:
        sides = [abs(s * f) for s, f in zip(sides, _vector(args["scale_by"], "scale_by"))]
    if ("size" in args or "scale_by" in args) and skeleton.LANDMARKS in figure and "aratasi_kind" in figure:
        tall = figure[skeleton.LANDMARKS]["top of the head"][2] * max(sides)
        if 0.5 < tall < 1.3:
            raise ToolError("{:s} is an adult, and {:.3g} m is the height of a child: a figure is not made to look younger by making it small. "
                            "Keep it 1.3 m or more, and change the face, skin and hair instead".format(one_line(figure.name), tall))
    if ("size" in args or "scale_by" in args) and max(sides) - min(sides) > 0.02 * max(sides):
        raise ToolError("{:s} is a figure and keeps its proportions: how wide and deep it is follows from its height. Give scale_by the same number "
                        "three times, or size with only the height, [0, 0, 1.8]. For another build, make it with add_person and build".format(
                            one_line(figure.name)))


def _floating(figure):
    """A word on a figure whose feet are off the ground, which happens when its middle is meant by its location."""
    feet = figure.matrix_world.translation
    with out_of_sight([figure, *figure.children_recursive]):
        hit, place, *_rest = bpy.context.scene.ray_cast(bpy.context.view_layer.depsgraph, feet + Vector((0, 0, 0.05)), (0, 0, -1))
    ground = place.z if hit else 0.0
    if feet.z - ground < 0.02:
        return ""
    return ". NOTE: its feet are {:.3g} m above the ground. The location of a figure is between its feet: to stand there its z has to be {:.4g}".format(
        feet.z - ground, ground)


def _add_modifier(args):
    obj = _find(args["name"])
    kinds = [item.identifier for item in bpy.types.Modifier.bl_rna.properties["type"].enum_items]
    kind = adapt.closest(args["kind"], kinds)
    if not kind:
        near = adapt.like(args["kind"], kinds)
        raise ToolError("there is no modifier {!r}; {:s}".format(args["kind"], "did you mean {:s}?".format(" or ".join(near)) if near else
                                                                 "there are " + ", ".join(k for k in kinds if "GREASE" not in k)))
    try:
        modifier = obj.modifiers.new(kind.replace("_", " ").title(), kind)
    except (RuntimeError, TypeError):
        modifier = None
    if modifier is None:
        raise ToolError("{:s} cannot take that modifier".format(obj.name))
    note = ""
    if kind == 'BEVEL':
        modifier.width = max(args.get("amount", 0.01), 0.0)
        modifier.segments = min(max(int(args.get("segments", 3)), 1), 64)
    elif kind == 'SUBSURF':
        wanted = levels = min(max(int(args.get("levels", 2)), 1), 6)
        modifier.levels = modifier.render_levels = levels
        most = room.points()
        while levels > 1 and room.after_modifiers(obj) > most:
            levels -= 1  # As smooth as this computer can bear.
            modifier.levels = modifier.render_levels = levels
        if levels < wanted:
            note = " with {:d} levels: {:d} would be more than {:s}".format(levels, wanted, room.told(most))
    elif kind == 'MIRROR':
        axis = "XYZ".index(args.get("axis", 'X'))
        modifier.use_axis = [i == axis for i in range(3)]
    elif kind == 'ARRAY':
        modifier.count = min(max(int(args.get("count", 2)), 1), 100_000)
        if "offset" in args:
            modifier.use_relative_offset = False
            modifier.use_constant_offset = True
            modifier.constant_offset_displace = _vector(args["offset"], "offset")
    elif kind == 'SOLIDIFY':
        modifier.thickness = args.get("amount", 0.02)
    elif kind == 'REMESH' and obj.type == 'MESH' and len(obj.data.polygons):
        modifier.voxel_size = room.finest(obj)[1]  # Not the usual 0.1, in which a cup is gone and of which a house is full.
        note = ", voxel_size {:.2g} unless settings say another".format(modifier.voxel_size)
    changes = [{"path": "data.objects[{:s}].modifiers[{:s}].{:s}".format(*(commands.quoted(n) for n in (obj.name, modifier.name)), key),
                "value": value} for key, value in (args.get("settings") or {}).items()]
    try:
        if changes and commands.points_at_files(changes):
            raise ToolError("a file on this computer is set with set_settings after this, which asks the person first")
        said = commands.set_settings(changes) if changes else ""
    except ToolError:
        obj.modifiers.remove(modifier)
        raise
    with_it = alike(obj, args)
    try:
        room.check(obj, len(with_it) + 1)
    except ToolError:
        obj.modifiers.remove(modifier)
        raise
    for copy in with_it:
        same = copy.modifiers.new(modifier.name, kind)
        for key in modifier.bl_rna.properties.keys():
            if not modifier.bl_rna.properties[key].is_readonly and key not in {"name", "is_active"}:
                try:
                    setattr(same, key, getattr(modifier, key))
                except (AttributeError, TypeError, ValueError):
                    pass  # Some take no value while another setting is off.
        desk.now().along.add(copy.name)
    return "added {:s} to {:s}{:s}{:s}".format(kind.lower(), obj.name, " and its {:d} copies".format(len(with_it)) if with_it else "", note) + (
        ": " + said if said else "")


def _delete_objects(args):
    objects = [_find(name) for name in dict.fromkeys(args["names"])]
    for obj in objects:
        shown = [other for other in copies.shown_by(obj) if other not in objects]
        if shown:
            raise ToolError("the {:d} copies in {:s} are drawn from {:s}, so they would be gone with it. Name {:s} too if that is meant".format(
                sum(other[copies.TAG] for other in shown), one_line(shown[0].name), one_line(obj.name), one_line(shown[0].name)))
    stages.set_mode('OBJECT')
    scene = bpy.context.scene
    ours = {scene.collection, *scene.collection.children_recursive}
    asked, places = len(objects), {}
    for obj in list(objects):  # The eyes, the hair and the clothes a person came in go with them. What was made for them, and what they hold, stays.
        figure = skeleton.body(obj) if obj.type == 'ARMATURE' else obj
        if figure is None or skeleton.LANDMARKS not in figure and forms.KEPT not in figure:
            continue
        rig = skeleton.mover(figure)
        family = {figure, *figure.children_recursive, *((rig, *rig.children_recursive) if rig is not None else ())}
        objects += [o for o in family if o not in objects and (o in {figure, rig} or o.type == 'CURVES' or wardrobe.TAG in o or
                                                              o.name.startswith(figure.name + " ") or re.search(r"\b(left|right) eye\b", o.name))]
    bpy.context.view_layer.update()
    for obj in objects:
        places.update({child: child.matrix_world.copy() for child in obj.children if child not in objects})
    for obj in objects:
        if len(obj.users_scene) > 1:
            # Another scene shows it too: take it out of this one only.
            for collection in [c for c in obj.users_collection if c in ours]:
                collection.objects.unlink(obj)
        else:
            bpy.data.objects.remove(obj)
    for child, place in places.items():  # What was tied to it does not jump.
        if child.parent is None:
            child.matrix_world = place
    text = "removed {:d}".format(asked) + (" and the {:d} things that belong to a person".format(len(objects) - asked) if len(objects) > asked else "")
    return text + (".{:s}".format(effects.tidy()) if effects.known() else "")


def _set_material(args):
    objects = [_find(name) for name in args["names"]]
    for obj in objects:
        # Checked for all of them first, so a refusal leaves every one as it was.
        if obj.data is None or not hasattr(obj.data, "materials"):
            raise ToolError("{:s} cannot have a material".format(obj.name))
    note = ""
    if "preset" in args:
        material = materials.preset('PINE' if args["preset"] == 'GREEN_PAINT' else args["preset"])  # Its name in the menus is Painted green.
        if "pattern_size" in args:
            if not args["pattern_size"] > 0:
                raise ToolError("pattern_size is how wide one grain or patch is, in metres")
            size = float("{:.3g}".format(args["pattern_size"]))
            name = "{:s} {:g} m".format(material.name.split(".")[0], size)
            known = next((m for m in bpy.data.materials if m.get("aratasi_pattern") == name), None)
            if known is None:
                known = material.copy()
                known.name = name
                if materials._TAG in known:
                    del known[materials._TAG]
                if materials.in_metres(known, size):
                    known["aratasi_pattern"] = name
                    note = ", its pattern {:g} m wide on everything".format(size)
                else:
                    bpy.data.materials.remove(known)
                    known, note = material, ". This one has no pattern, so pattern_size does nothing"
            material = known
    elif "color" in args:
        color = materials.hex_color(args["color"])
        material = materials.create(
            "Colour " + args["color"], color, args.get("roughness", 0.5), args.get("metallic", 0.0))
        glow = args.get("glow", 0.0)
        if glow > 0:
            node = next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')
            node.inputs["Emission Color"].default_value = color
            node.inputs["Emission Strength"].default_value = glow
    else:
        raise ToolError("give a preset or a color")
    kept = aging.keep(objects)
    for obj in objects:
        materials.assign(obj, material)
    again = aging.again(kept)
    return "material {:s} on {:d} objects{:s}{:s}".format(material.name, len(objects), note, ". " + again if again else "")


def _set_lighting(args):
    scene = bpy.context.scene
    settings, instead = scene.aratasi, ""
    paper.clear(scene)
    if args["preset"] in lamps.SETUPS:
        said = lamps.setup(args)
        return ". ".join(filter(None, (said, paper.lay(scene, args["preset"], args.get("backdrop")))))
    if args["preset"] == 'EVENING' and land.of(scene) is not None and not any(furnish.ROOM in o for o in scene.objects):
        instead = ". EVENING is a lamp-lit room and has no sky, so in this landscape it is SUNSET"
        args = {**args, "preset": 'SUNSET'}
    if args["preset"] in sky.PRESETS:
        said = sky.make(bpy.context, args["preset"], height=args.get("sun_height"), turn=args.get("sun_from"), clouds=args.get("clouds"),
                        fog=args.get("fog", 0.0), drift=0.0004 if args.get("drift") else 0.0)
    else:
        lighting.apply_preset(bpy.context, args["preset"])
        settings.light_preset = args["preset"]
        said = "lights set"
        if any(key in args for key in ("sun_height", "sun_from", "clouds", "fog")):
            said += ". NOTE: sun, clouds and fog belong to a sky: DAY, MORNING, SUNSET, NIGHT or OVERCAST"
    if "brightness" in args:
        settings.brightness = args["brightness"]
    return ". ".join(filter(None, (said + instead, paper.lay(scene, args["preset"], args.get("backdrop")))))


def _add_light(args):
    kind = args["kind"]
    if "angle" in args and kind != 'SPOT':
        raise ToolError("only a SPOT has an angle it opens to")
    for thing in args.get("only") or ():
        _find(thing)  # Before there is a lamp that would be left over.
    name = args.get("name") or kind.title() + " light"
    data = bpy.data.lights.new(name, kind)
    data.energy = args.get("power", {'SUN': 3.0, 'AREA': 100.0, 'POINT': 100.0, 'SPOT': 200.0}[kind])
    if "color" in args:
        data.color = materials.hex_color(args["color"])[:3]
    if "size" in args:
        if kind == 'AREA':
            data.size = args["size"]
        elif kind != 'SUN':
            data.shadow_soft_size = args["size"]
    stages.set_mode('OBJECT')
    obj = _new_object(name, data, _vector(args["location"], "location"))
    target = _vector(args.get("look_at", (0, 0, 0)), "look_at")
    obj.rotation_euler = (target - obj.location).to_track_quat('-Z', 'Y').to_euler()
    if "angle" in args:
        data.spot_size = math.radians(min(max(args["angle"], 1), 180))
    if args.get("only"):
        lit = lamps.only(obj, args["only"])
        return "added {:s}, which lights only {:s}".format(obj.name, ", ".join(one_line(o.name) for o in lit[:12]))
    return "added {:s}".format(obj.name)


def _set_camera(args):
    context = bpy.context
    cut = filming.shots()
    if cut:
        raise ToolError("this film has {:d} shot{:s} with cameras of their own: {:s}. Call film with the first_frame and seconds of a shot to replace it, or film with remove to take them away, "
                        "then set_camera".format(len(cut), "" if len(cut) == 1 else "s", ", ".join("{:s} (frame {:d} to {:d})".format(one_line(c.name), a, b) for a, b, c in cut[:12])))
    footage.refuse("another place for it")
    camera = lighting.add_framing_camera(context)
    if "location" in args:
        camera.location = _vector(args["location"], "location")
        center, _radius = lighting.scene_bounds(context.scene, context.view_layer)
        target = _vector(args["look_at"], "look_at") if "look_at" in args else center
        camera.rotation_euler = (target - camera.location).to_track_quat('-Z', 'Y').to_euler()
        lighting.see_all(context.scene, context.view_layer)
    if "lens" in args:
        camera.data.lens = min(max(args["lens"], 8.0), 300.0)
    context.view_layer.update()
    return "camera at {!s}{:s}".format(_rounded(camera.location), filming.told_faces())


def _animate(args):
    obj = _find(args["name"])
    if not args.get("poses") and "motion" not in args:
        raise ToolError("give motion, such as BOUNCE or SPIN, or poses")
    others = [other for other in (_find(name) for name in args.get("together", ())) if other != obj]
    if any(obj == child or obj in child.children_recursive for child in others):
        raise ToolError("{:s} is tied to one of those already; name that one instead".format(obj.name))
    stages.set_mode('OBJECT')
    if others:
        motion.tie(obj, others)
    said = _moved_by(obj, args)
    behind = motion.left_behind(obj)
    if behind:
        said += " NOTE: {:s} touch it and stay behind. If they belong to it, call animate again the same way, with together: {:s}".format(
            ", ".join(one_line(o.name) for o in behind[:20]), json.dumps([o.name for o in behind[:20]], ensure_ascii=False))
    return said


def _moved_by(obj, args):
    if "motion" in args:
        return _ready_made(obj, args)
    if obj.rotation_mode in {'QUATERNION', 'AXIS_ANGLE'} and any("rotation" in p for p in args["poses"]):
        if any(c.data_path.startswith(("rotation_quaternion", "rotation_axis")) for c in motion.fcurves(obj)):
            raise ToolError("{:s} already has turning animated in another way; leave rotation out".format(obj.name))
        obj.rotation_mode = 'XYZ'
    context = bpy.context
    for pose in args["poses"]:
        if "location" in pose:
            obj.location = _vector(pose["location"], "location")
        if "rotation" in pose:
            obj.rotation_euler = [math.radians(a) for a in _vector(pose["rotation"], "rotation")]
        if "size" in pose:
            _resize(obj, pose["size"])
        motion.save_pose(obj, int(pose["frame"]))
    if "style" in args:
        motion.set_style(obj, args["style"])
    scene = context.scene
    frames = motion.pose_frames(obj)
    scene.frame_start = int(args.get("first_frame", min(scene.frame_start, frames[0] if frames else 1)))
    if frames:
        end = max(frames)
        if any(o != obj and o.animation_data and o.animation_data.action for o in scene.objects):
            end = max(end, scene.frame_end)  # Never cut another object's movement short.
        scene.frame_end = int(args.get("last_frame", end))
    problem = motion.what_shows(obj)
    scene.frame_set(scene.frame_start)
    return "{:s} has poses at frames {!s}. {:s}".format(obj.name, frames, problem).strip()


def _ready_made(obj, args):
    if args["motion"] in {'SPIN', 'SWING'} and obj.rotation_mode in {'QUATERNION', 'AXIS_ANGLE'} and any(
            c.data_path.startswith(("rotation_quaternion", "rotation_axis")) for c in motion.fcurves(obj)):
        raise ToolError("{:s} already has turning animated in another way".format(obj.name))
    for key, low, high in (("times", 1, 100), ("seconds", 0.1, 600), ("height", 1e-6, 1e6)):
        if key in args and not low <= args[key] <= high:
            raise ToolError("{:s} has to be from {:g} to {:g}".format(key, low, high))
    scene = bpy.context.scene
    first = int(args.get("first_frame", 1))
    last, words = motion.ready_made(
        obj, args["motion"], times=args.get("times"), seconds=args.get("seconds"), height=args.get("height"), start=first)
    others = any(o != obj and o.animation_data and o.animation_data.action for o in scene.objects)
    scene.frame_start = min(scene.frame_start, first) if others else first
    scene.frame_end = int(args.get("last_frame", max(last, scene.frame_end) if others else last))
    scene.frame_set(scene.frame_start)
    return "{:s} {:s}, from frame {:d} to {:d}. This is complete and visible.".format(obj.name, words, first, last)


def _set_render(args):
    scene = bpy.context.scene
    if "quality" in args:
        quality.apply(scene, args["quality"])
    for key, attribute in (("width", "resolution_x"), ("height", "resolution_y")):
        if key in args:
            setattr(scene.render, attribute, min(max(int(args[key]), 16), 8192))
    return "render {:d}x{:d}".format(scene.render.resolution_x, scene.render.resolution_y)


def _check_scene(args):
    if args.get("name"):
        return meshes.analyse(meshes.find_mesh(args["name"]))
    doctor.scan(bpy.context)
    lines = [issue.text for issue in doctor.issues]
    lines += ["{:s} was given another shape since time passed on it, so its rust, dirt or moss no longer fits its edges; call weather for it again".format(one_line(obj.name))
              for obj in bpy.context.scene.objects if obj.type == 'MESH' and aging.bounds_changed(obj)][:6]
    return "\n".join(lines) or "nothing to fix"


SCRIPT_SECONDS = 120  # The window stands still while a script runs, so none runs for longer.


class _TookTooLong(BaseException):
    """Raised inside a script from outside. No Exception, so that a script that carries on after faults does not carry on after this."""


@contextlib.contextmanager
def _at_most(seconds):
    """Break off what runs in here after so many seconds, as soon as it comes back to Python."""
    raise_in, here = ctypes.pythonapi.PyThreadState_SetAsyncExc, ctypes.c_ulong(threading.get_ident())
    over, lock = threading.Event(), threading.Lock()

    def watch():
        wait = seconds
        while not over.wait(wait):
            with lock:
                if not over.is_set():
                    raise_in(here, ctypes.py_object(_TookTooLong))
            wait = 5.0  # Once more, for a script that catches everything.

    threading.Thread(target=watch, name="aratasi script", daemon=True).start()
    try:
        yield
    finally:
        with lock:
            over.set()
            raise_in(here, None)  # One that is on its way must not arrive outside.


def _run_python(args):
    output = io.StringIO()
    namespace = {"bpy": bpy, "__name__": "assistant_script"}
    brushed[0] = brushed[0] or re.search(r"\b(sculpt|paint)\.", args["code"]) is not None
    with contextlib.redirect_stdout(output):
        try:
            with _at_most(SCRIPT_SECONDS):
                exec(compile(args["code"], "<assistant script>", "exec"), namespace)
        except _TookTooLong:
            raise ToolError(
                "the script was stopped after {:d} seconds, because the person's window stands still while it runs. What it did until then is still there: look at the scene or call undo. "
                "Do it another way: in several shorter scripts, with numpy in place of loops over points, with fewer points or frames; for cloth and falling things use simulate{:s}".format(SCRIPT_SECONDS, ". It printed: " + output.getvalue()[-600:] if output.getvalue() else "")) from None
        except BaseException:  # A script must not take the program down, not even with sys.exit.
            lines = traceback.format_exc().splitlines()
            raise ToolError("\n".join(lines[-6:])) from None
    return output.getvalue()[-6000:] or "script ran, it printed nothing"


def _with_skeleton(tool):
    """Whatever moves the skin of a figure moves its skeleton: without it, it would bend out of shape."""
    def run(args):
        name = args.get("name")
        obj = bpy.context.scene.objects.get(meant(name)) if isinstance(name, str) else None
        rig = skeleton.mover(obj) if obj is not None and (skeleton.LANDMARKS in obj or forms.KEPT in obj) else None
        if rig is None:
            return tool(args)
        bpy.context.view_layer.update()
        stood, own = obj.matrix_world.copy(), obj.matrix_basis.copy()
        said = tool(args)
        bpy.context.view_layer.update()
        went = obj.matrix_world @ stood.inverted()
        obj.matrix_basis = own
        rig.matrix_world = went @ rig.matrix_world
        bpy.context.view_layer.update()
        return said
    return run


# A note that looks like it holds a password or a key is not kept.
_SECRET = re.compile(r"(?i)password|passwd|passcode|api[ _-]?key|secret[ _-]?key|access[ _-]?token|"
                     r"\bsk-[\w-]{8,}|\bgh[pousr]_\w{20,}|\bAIza[\w-]{30,}|\b[A-Za-z0-9+/]{32,}")


def _history(args):
    if not journal.keeping():
        raise ToolError("the person has switched off keeping conversations")
    action, here = args["action"], getattr(desk.now(), "chat", "")
    if action == "SEARCH":
        return journal.search(args.get("text", ""), skip=here)
    if action == "READ":
        one = journal.read(str(args.get("id", "")))
        if one is None:
            raise ToolError("no kept conversation has that id: see action LIST")
        return journal.transcript(one, args.get("offset", 0))
    return journal.listing(skip=here)


def _remember(args):
    if not journal.keeping():
        raise ToolError("the person has switched off keeping things between conversations")
    if args.get("forget"):
        gone = journal.drop_notes(args["forget"])
        return "forgotten: " + "; ".join(gone) if gone else "no note has those words"
    note, about = str(args.get("note", "")).strip(), args.get("about", "PERSON")
    if not note:
        raise ToolError("give note, or forget")
    if _SECRET.search(note):
        raise ToolError("that looks like a password or a key, which is never kept")
    if about == "PROJECT" and not journal.project_key():
        raise ToolError("this project has no file yet: ask the person to save it, or note it about PERSON")
    return "noted: " + journal.add_note(note, about)


_RUN = {
    "compare": feedback.compare_tool, "plan": plan.make, "add_person": person.add_person, "set_age": years.set_age, "dress": wardrobe.dress, "mark": pointing.mark, "form_body": forms.form_body, "shape_face": likeness.shape_face, "add_hair": details.add_hair, "add_skin": details.add_skin,
    "get_scene": _get_scene, "add_object": _add_object, "create_mesh": _create_mesh,
    "update_object": alive.with_layers(_with_skeleton(_update_object)), "add_modifier": _add_modifier, "delete_objects": _delete_objects,
    "set_material": _set_material, "use_textures": dressing.use_textures, "find_in_library": library.find_in_library, "use_from_library": library.use_from_library, "weather": aging.weather, "add_label": labels.add_label, "bake_textures": baking.bake_textures, "set_lighting": _set_lighting, "add_light": _add_light,
    "set_camera": alive.with_layers(_set_camera), "animate": alive.with_layers(_animate), "act": alive.with_layers(acting.act), "travel": alive.with_layers(travel.travel),
    "small_motion": alive.small_motion, "film": filming.film, "timeline": timeline.timeline, "speak": speech.speak, "add_sound": sounds.add_sound, "add_music": music.add_music, "effect": alive.with_layers(effects.effect), "picture_effect": picture.picture_effect, "real_film": footage.real_film, "move_light": lamps.move_light, "simulate": physics.simulate, "set_render": _set_render, "look": views.look, "compare_picture": views.compare_picture, "read_reference": attach.read,
    "check_scene": _check_scene, "run_python": _run_python, "landscape": land.landscape, "grow": plants.grow, "furnish": furnish.furnish,
    "find_commands": lambda args: commands.find_commands(args["query"]),
    "command_help": lambda args: commands.command_help(args["command"]),
    "run_command": lambda args: commands.run_command(
        args["command"], args.get("arguments") or {}, args.get("object", ""), args.get("mode", "")),
    "get_settings": lambda args: commands.get_settings(args["path"]),
    "set_settings": lambda args: commands.set_settings(args["changes"]),
    "read_mesh": meshes.read_mesh, "select_mesh": meshes.select_mesh, "move_vertices": meshes.move_vertices, "edit_part": surgery.edit_part,
    "combine": meshes.combine, "repeat": repeating.repeat, "sculpt": sculpting.sculpt, "edit_nodes": nodes.edit_nodes, "paint": painting.paint, "draw": painting.draw,
    "measure": precision.measure, "calculate": precision.calculate, "place": alive.with_layers(_with_skeleton(precision.place)),
    "create_surface": precision.create_surface,
    "compare_model": originals.compare_model, "follow_model": originals.follow_model,
    "name_part": files.name_part, "list_files": files.list_files, "bring_file": files.bring_file,
    "read_skill": lambda args: skills.read(args["skill"]) or ways.read(args["skill"]),
    "history": lambda args: _history(args),
    "remember": lambda args: _remember(args),
    # The conversation counts its own steps and takes them back: see agent.Session.
    "undo": lambda _args: "nothing to take back",
}
# These can fail after part of their work is done.
_MAY_STOP_HALF_WAY = {"effect", "picture_effect", "real_film", "speak", "add_sound", "add_music", "use_textures", "use_from_library", "weather", "bake_textures", "act", "small_motion", "film", "move_light", "travel", "simulate", "bring_file", "run_python", "run_command", "set_settings", "edit_nodes", "sculpt", "follow_model"}


def _which(arguments, given):
    """
    The object a step is for. Weak models give ``name`` a new name, for the edge or the stripe they are about to make,
    and the object under another key that the tool does not have.
    """
    objects, name = bpy.context.scene.objects, meant(arguments["name"])
    if name in objects:
        return name
    others = {meant(value) for key, value in given.items() if key not in arguments and isinstance(value, str)} if isinstance(given, dict) else ()
    others = [value for value in others if value in objects]
    if len(others) == 1:
        return others[0]
    names = [obj.name for obj in objects[:12]]
    raise ToolError("there is no object called {!r}. name is not a new name here, but the object to work on{:s}".format(
        name, ": one of " + ", ".join(map(one_line, names)) + (" and others" if len(objects) > 12 else "") if names else "; the scene is empty"))


# What a script is often written for although a tool does it: (what to look for in it, what to use).
_WITHOUT_SCRIPT = (
    (r"BOOLEAN", "combine cuts, joins or intersects two shapes at once"),
    (r"collections\.new|\.objects\.link|move_to_collection", "update_object with collection puts an object in a collection and makes it if needed"),
    (r"modifiers\.new|modifier_add", "add_modifier adds any modifier, with settings"),
    (r"materials\.new|use_nodes|node_tree", "set_material and edit_nodes make and change materials"),
    (r"keyframe_insert|fcurves", "animate sets poses at frames"),
    (r"from_pydata|bmesh\.new", "create_mesh and create_surface make shapes from points, profiles and formulas"),
    (r"\.(location|scale|rotation_euler|dimensions)\s*[+\-]?=", "update_object moves, turns and resizes, and place puts things against each other"),
    (r"bpy\.ops\.(?!wm\.|preferences\.|script\.|extensions\.)", "run_command runs any command"),
)


def without_script(code):
    """Tools that do what a script is for, as a sentence, or an empty string."""
    found = [words for pattern, words in _WITHOUT_SCRIPT if re.search(pattern, code)]
    return "; ".join(found[:3])


# What is given in percent.
_PERCENT = {"small_motion": ("strength",), "move_light": ("strength",), "simulate": ("strength",), "add_sound": ("strength", "volume"), "add_music": ("volume",),
            "speak": ("volume", "speed"), "film": ("blur", "shake"), "effect": ("strength",), "picture_effect": ("strength",), "real_film": ("brightness",)}


def prepare(name, arguments):
    """
    The arguments a call would really run with, and the names of those it ignores.
    Raises :class:`ToolError` if the call cannot run. Changes nothing.
    """
    tool = _BY_NAME.get(name)
    if tool is None:
        near = adapt.like(name, _BY_NAME)
        raise ToolError("there is no tool called {!r}{:s}".format(name, "; did you mean {:s}?".format(" or ".join(near)) if near else ""))
    if arguments == adapt.GARBLED:
        raise ToolError("{:s}\n{:s}".format(adapt.GARBLED, signature(name)))
    try:
        properties = tool["parameters"].get("properties", {})
        if arguments is None:
            arguments = {}
        for _ in range(2):
            # The arguments inside another wrapping.
            if isinstance(arguments, list) and len(arguments) == 1 and isinstance(arguments[0], dict):
                arguments = arguments[0]
            if isinstance(arguments, dict) and len(arguments) == 1:
                key, inside = next(iter(arguments.items()))
                if key in {"arguments", "parameters", "args", "input", "kwargs"} and key not in properties and isinstance(inside, (dict, str)):
                    arguments = json.loads(inside) if isinstance(inside, str) else inside
        given = arguments
        arguments = _coerce(adapt.in_our_words(name, arguments), tool["parameters"])
        ignored = []
        if isinstance(arguments, dict):
            known = tool["parameters"].get("properties", {})
            ignored = sorted(key for key in arguments if key not in known)
            arguments = {key: value for key, value in arguments.items() if key in known}
        _validate(arguments, tool["parameters"], "arguments")
        for key in _PERCENT.get(name, ()):
            if 0 < arguments.get(key, 0) <= 1:  # 0.7 is 70 percent. Nobody asks for less than one.
                arguments[key] = arguments[key] * 100
    except ToolError as ex:
        raise ToolError("{!s}\n{:s}".format(ex, signature(name))) from None
    except Exception as ex:
        raise ToolError("the arguments could not be read: {!s}\n{:s}".format(ex, signature(name))) from None
    if name not in _MAKES_NEW and not (name == "edit_nodes" and arguments["target"] != 'GEOMETRY'):
        everything = name == "update_object" and expand([arguments.get("name")]) != [meant(arguments.get("name"))]  # A collection.
        if tool["parameters"]["properties"].get("name") is _OBJECT and "name" in arguments and not everything:
            arguments["name"] = _which(arguments, given)
        for key in ("name", "object", "other", "names", "together", "on", "path", "against", "wheels", "inside", "thing", "subject", "focus", "focus_to"):
            value = arguments.get(key) if key not in {"on", "path"} or name == "repeat" or name == "act" and key == "on" else None
            if name == "film" and key == "name" or name == "look" and key == "focus":
                continue  # The name of a new shot, and a place to look at.
            if isinstance(value, list):
                arguments[key] = expand(value, copies_only=name == "delete_objects") if key == "names" and name in _TAKES_MANY else [
                    meant(item) for item in value]
            elif value:
                arguments[key] = meant(value)
    if name == "animate":
        figure = bpy.context.scene.objects.get(arguments["name"])
        rig = skeleton.mover(figure) if figure is not None and (skeleton.LANDMARKS in figure or forms.KEPT in figure) else None
        if rig is not None:  # As a whole it is moved by its skeleton.
            arguments["name"] = rig.name
    if name == "delete_objects":
        for item in arguments["names"]:
            _find(item)  # Nobody is asked about removing what is not there.
    if name == "run_command":
        arguments["command"] = commands.plain_name(arguments["command"])
    if name == "run_python":
        # One kind of line end, so that what is shown is what runs.
        arguments["code"] = arguments["code"].replace("\r\n", "\n").replace("\r", "\n")
    return arguments, ignored


_TAKES_MANY = {"effect", "real_film", "timeline", "use_textures", "weather", "bake_textures", "simulate", "delete_objects", "set_material", "get_scene", "repeat"}
_MAKES_NEW = {"landscape", "grow", "furnish", "draw", "plan", "add_person", "form_body", "add_object", "create_mesh", "create_surface", "add_light"}
_MAY_TIE = {"run_python", "run_command", "set_settings"}


def astray_text(names):
    """What to do about things that jumped when they were tied to another."""
    parent = desk.now().strays[names[0]][0]
    names = [name for name in names if desk.now().strays[name][0] == parent]
    return ("tying {:s} to {:s} moved or resized them, because setting a parent does that. To put them back where they were and tie "
            "them properly, call animate with name {:s} and together {:s}.").format(
                ", ".join(one_line(name) for name in names), one_line(parent), one_line(parent), json.dumps(names, ensure_ascii=False))


def _instead(wanted, before):
    """
    When a planned part is made again in the same request because the first one was not as planned, the new one takes its
    place. Otherwise the wrong one stays, with the name that everything after it is about. Returns what to say.
    """
    objects, here = bpy.context.scene.objects, desk.now()
    old = objects.get(wanted) if wanted else None
    new = next((obj for obj in objects if obj.name not in before), None)
    if old is None or new is None or old == new or wanted not in here.made or old.children or here.plan is None or wanted not in here.plan.parts or \
            not plan.beside([wanted])[0]:
        return ""
    stages.set_mode('OBJECT')
    bpy.data.objects.remove(old)
    new.name = wanted
    bpy.context.view_layer.update()
    return "added {0:s} in the place of the first {0:s}, which was not as planned and is removed".format(one_line(wanted))


# Tools that work on the shape or the surface of a thing, which many copies shown as one do not have.
# After these, what was changed is shown close up, before and after.
_SEEN_CLOSE = {"edit_part", "sculpt", "move_vertices", "shape_face"}
_ON_A_SHAPE = {"use_textures", "weather", "add_label", "bake_textures", "add_modifier", "set_material", "check_scene", "read_mesh", "select_mesh", "move_vertices", "edit_part", "sculpt", "paint", "add_skin", "add_hair", "shape_face", "name_part", "dress", "mark", "set_age"}


def execute(name, arguments):
    """``(text, image or None, is_error, may_have_changed_something_before_failing)``."""
    desk.now().last.clear()
    _dressed()
    try:
        arguments, ignored = prepare(name, arguments)
    except ToolError as ex:
        return str(ex), None, True, False
    if name not in READ_ONLY:
        for thing in {str(arguments.get("name", "")), str(arguments.get("object", "")), *map(str, arguments.get("names") or ())}:
            holder = desk.holder(thing)
            if holder is not None and name not in _MAKES_NEW:
                return ("{:s} is being worked on by the other assistant{:s} right now. Do another part of your work, or leave this to "
                        "that one".format(one_line(thing), " (" + one_line(holder.title) + ")" if holder.title else "")), None, True, False
    if name in _ON_A_SHAPE:
        for thing in (arguments.get("names") or [arguments.get("name")]):
            obj = bpy.context.scene.objects.get(meant(thing)) if isinstance(thing, str) else None
            if obj is not None and copies.TAG in obj:
                shown = [one_line(source[0].name) for source in copies.sources(obj)]
                return ("{:s} has no shape of its own: its points are only the places of its {:d} copies. Do this to {:s} instead, and all copies "
                        "have it too".format(one_line(obj.name), obj[copies.TAG], " or ".join(shown) or "what it shows")), None, True, False
    try:
        watch = feedback.Watch(name, arguments) if name not in READ_ONLY else None
    except Exception:
        traceback.print_exc()
        watch = None

    def failed(message, partial):
        if ignored:  # Most likely that was what is missing now.
            message += "\n{:s} has no {:s}. {:s}".format(name, ", ".join(ignored), signature(name))
        # What went wrong comes last, where it is looked for.
        try:
            told = watch.report(failed=True) if watch else ""
        except Exception:
            traceback.print_exc()
            told = ""
        return adapt.cap(told, adapt.cap(message)).lstrip("\n"), None, True, partial

    try:
        shapes = closeup.watch([arguments.get("name"), *(arguments.get("names") or ())]) if name in _SEEN_CLOSE else {}
    except Exception:
        traceback.print_exc()
        shapes = {}

    try:
        # Sizes and positions of just-changed objects are stale until this.
        bpy.context.view_layer.update()
        before = motion.placed() if name in _MAY_TIE else None
        result = _RUN[name](arguments)
    except ToolError as ex:
        # Most tools check everything before they touch anything.
        return failed(str(ex), name in _MAY_STOP_HALF_WAY)
    except Exception as ex:
        traceback.print_exc()
        _dressed()  # A script may have stopped half way.
        return failed("{:s}: {!s}".format(type(ex).__name__, ex), True)
    text, image = result if isinstance(result, tuple) else (result, None)
    if name not in READ_ONLY:
        try:
            length = bpy.context.scene.frame_end
            footage.follow()
            if bpy.context.scene.frame_end < length:
                text = text.rstrip(". ") + ". The real film ends at frame {:d}, so the film stays as long as that".format(bpy.context.scene.frame_end)
        except Exception:
            traceback.print_exc()
        if name != "set_lighting" and paper.of(bpy.context.scene) is not None:
            try:
                paper.keep(bpy.context.scene)
            except Exception:
                traceback.print_exc()
    if name not in READ_ONLY and name not in {"speak", "add_sound", "add_music"}:
        text += mixing.touched()
    measured = ""
    try:
        if name in feedback.MAKES:
            said = _instead(arguments.get("name"), watch.before)
            if said:
                text, watch.instead = said, arguments["name"]
        jumped = motion.astray(before) if before is not None else []
        if jumped:
            text += "\nWARNING: " + astray_text(jumped)
        measured = watch.report() if watch is not None else ""
    except Exception as ex:
        # The step itself is done. That it could not be measured must not end the whole request.
        traceback.print_exc()
        measured = "WARNING: this step is done, but it could not be measured ({:s}). Look at the result with get_scene".format(type(ex).__name__)
    if ignored:
        text += " (this tool has no {:s}, ignored)".format(", ".join(ignored))
    put_back = _dressed()
    if put_back:
        text += "\n" + put_back
    if shapes and image is None:
        try:
            shown = closeup.changed(shapes)
        except Exception:
            traceback.print_exc()
            shown = None
        if shown is not None:
            text += "\n" + shown[0]
            image = shown[1]
    return adapt.cap(text, measured), image, False, False


def _dressed():
    """Figures have their clothes on. Returns what had to be done for it, in words."""
    try:
        return wardrobe.keep_dressed()
    except Exception:
        traceback.print_exc()
        return ""


def run(name, arguments):
    """``(text, image or None, is_error)`` for one call."""
    return execute(name, arguments)[:3]


_EFFECT_WORDS = {'SHATTER': "Breaking", 'EXPLOSION': "Blowing up", 'DISSOLVE': "Letting vanish", 'APPEAR': "Letting appear", 'FIREWORK': "Lighting fireworks", 'SHAKE': "Shaking the camera",
                 'AURA': "Letting light burn around", 'HOLOGRAM': "Turning into a hologram:"}


_SPOKEN = {"frame current": "the moment that is shown", "frame start": "the first frame", "frame end": "the last frame", "engine": "the renderer", "energy": "brightness", "active material": "material",
           "ptcache.bake_all": "Working out the movement", "ptcache.free_bake_all": "Taking back the movement that was worked out", "ptcache.bake": "Working out the movement",
           "fluid.bake_all": "Working out the flow of", "fluid.free_all": "Taking back the flow of", "object.convert": "Turning into a plain shape:",
           "object.modifier_apply": "Making a change permanent on", "object.modifier_remove": "Taking a change off", "object.transform_apply": "Fixing the size and turn of"}


def _spoken_path(path):
    """``(thing, what of it)`` for the path of a setting, in words. The thing is empty for settings of the whole scene."""
    found = re.match(r"""(?:bpy\.)?data\.\w+\[(["'])(.*?)\1\]""", path)
    rest = path[found.end():] if found else re.sub(r"^(bpy\.)?(context\.)?(scene|data)\.?", "", path)
    last = re.sub(r"\[[^\]]*\]", "", rest).strip(".").split(".")[-1].replace("_", " ")
    return found.group(2) if found else "", _SPOKEN.get(last, last)


def _spoken_paths(paths):
    """The settings of several things: ``Ball (mass), Block (friction, bounce)``."""
    groups = {}
    for path in paths:
        thing, what = _spoken_path(path)
        if what not in groups.setdefault(thing, []):
            groups[thing].append(what)
    parts = [thing + (" ({:s})".format(", ".join(w for w in whats if w)) if any(whats) else "") if thing else ", ".join(w for w in whats if w) for thing, whats in groups.items()]
    return ", ".join(p for p in parts[:4] if p) + (" and {:d} more".format(len(parts) - 4) if len(parts) > 4 else "")


def _spoken_command(command):
    """What a command is called in the menus."""
    if command in _SPOKEN:
        return _SPOKEN[command]
    group, _dot, word = command.partition(".")
    try:
        title = getattr(getattr(bpy.ops, group), word).get_rna_type().name
    except (AttributeError, KeyError, RuntimeError, TypeError, ValueError):
        title = ""
    return "Using \u201c{:s}\u201d on".format(title or word.replace("_", " ") or "a command")


def describe(name, arguments, exact=False):
    """
    One line saying what a call does: in plain words for the transcript, and ``exact`` for the approval question.
    Built only from arguments the tool uses, never from the model's own account of it.
    """
    tool = _BY_NAME.get(name)
    if tool is None or not isinstance(arguments, dict):
        return "Using a tool that cannot run"
    args = {key: value for key, value in arguments.items() if key in tool["parameters"].get("properties", {})}
    if name == "edit_nodes":
        return nodes.describe(args)
    if name == "run_command":
        target = one_line(args.get("object", ""))
        if not exact:
            words = _spoken_command(one_line(args.get("command", "")))
            return words + " " + target if target else re.sub(r"( on| of|:)$", "", words)
        return "Using {:s}{:s}".format(one_line(args.get("command", "a command")), " on " + target if target else "")
    if name == "set_settings":
        changes = args.get("changes") if isinstance(args.get("changes"), list) else []
        paths = [one_line(c.get("path", "")) for c in changes if isinstance(c, dict)]
        return ("Changing settings: " + ", ".join(paths) if exact else "Changing " + (_spoken_paths(paths) or "settings"))[:300]
    words = {
        "get_scene": "Looking at the scene", "add_object": "Adding " + one_line(args.get("shape", "")).lower(),
        "create_mesh": "Building a shape", "update_object": "Changing", "add_modifier": "Refining",
        "delete_objects": "Removing", "set_material": "Choosing a material for", "use_textures": "Using your pictures on", "find_in_library": "Searching the library for " + one_line(args.get("words", "")), "use_from_library": library.describe(args),
        "weather": "Taking the traces of time off" if args.get("remove") or args.get("amount") == 0 else "Letting time pass on", "add_label": "Taking a label off" if args.get("remove") else "Putting a label on",
        "bake_textures": "Making and saving finished textures of" if args.get("save") else "Making finished textures of", "set_lighting": "Lighting the scene",
        "add_light": "Adding a lamp", "set_camera": "Placing the camera", "film": "Filming", "timeline": "Looking at what happens when", "speak": "Taking speech out of" if args.get("remove") else "Speaking", "add_sound": "Taking out a sound" if args.get("remove") else "Adding a sound",
        "add_music": "Taking the music out" if args.get("remove") else "Composing music",
        "real_film": {'INTO_FILM': "Taking the scene out of the film" if args.get("remove") else "Putting the scene into the film", 'WHERE': "Measuring in the film", 'STAND_IN': "Letting shapes stand for things in the film:",
                      'CUT_OUT': "Cutting out who is in the film", 'ON_SCREEN': "Showing the film on"}.get(args.get("kind"), "Working with real film"),
        "effect": "Taking an effect away" if args.get("remove") else _EFFECT_WORDS.get(args.get("kind"), "Making an effect"),
        "picture_effect": "Taking something off the picture" if args.get("remove") else "Working on the picture", "move_light": "Letting light live:", "animate": "Animating", "act": "Directing", "small_motion": "Bringing to life", "travel": "Letting travel", "simulate": "Working out the physics of",
        "set_render": "Setting up the render", "look": "Taking a look", "compare_picture": "Measuring against the picture", "compare_model": "Measuring against the 3D model", "follow_model": "Drawing onto the 3D model:", "read_reference": "Reading an attached file", "check_scene": "Checking the scene",
        "run_python": "Running a script", "find_commands": "Looking up commands for " + one_line(args.get("query", "")),
        "command_help": "Looking up a command: " + one_line(args.get("command", "")),
        "get_settings": "Reading " + (one_line(args.get("path", "")) if exact else _spoken_paths([one_line(args.get("path", ""))]) or "settings"), "read_mesh": "Reading the shape of",
        "select_mesh": "Selecting parts of", "move_vertices": "Reshaping", "edit_part": {'STRETCH': "Stretching", 'ROUND': "Rounding edges of", 'SMOOTH': "Smoothing part of", 'DELETE': "Taking part of", 'DETACH': "Taking a piece off", 'FILL': "Closing an opening of", 'TURN': "Turning part of"}.get(args.get("do"), "Changing one part of"), "plan": "Planning the measures", "form_body": "Forming the body of", "add_person": "Making a figure", "set_age": "Changing the age of", "dress": "Dressing", "mark": "Marking a place on", "shape_face": "Shaping the face of", "add_hair": "Growing hair on", "add_skin": "Working on the skin of", "measure": "Measuring", "compare": "Comparing with what was expected",
        "calculate": "Working out numbers", "place": "Placing", "create_surface": "Building a surface",
        "sculpt": "Sculpting with {:s} on".format(one_line(args.get("brush", "a brush"))), "undo": "Undoing",
        "repeat": "Repeating", "paint": "Painting on", "draw": "Drawing in", "combine": {
            "CUT": "Cutting {:s} out of", "JOIN": "Melting {:s} into"}.get(args.get("how"), "Keeping what {:s} shares with").format(
                one_line(args.get("other", "a shape"))),
        "name_part": "Naming a part of", "list_files": "Looking at the project's files",
        "landscape": "Shaping the land", "grow": "Growing " + (one_line(args.get("kind", "")).lower().replace("_", " ") or "plants"),
        "furnish": "Making " + (one_line(args.get("kind", "")).lower().replace("_", " ") or "furniture"),
        "bring_file": "Bringing in the file " + one_line(args.get("file", "")),
        "read_skill": "Reading the {:s} guide".format(one_line(args.get("skill", "")).removeprefix(ways.PREFIX).replace("_", " ")),
        "history": "Looking at earlier conversations",
        "remember": "Forgetting a note" if args.get("forget") else "Remembering: " + one_line(args.get("note", "")),
    }.get(name) or name.replace("_", " ").capitalize()  # Never a reason to stop: this is only what the person reads.
    if name in {"delete_objects", "set_material", "repeat", "simulate", "use_textures", "use_from_library", "weather", "bake_textures", "effect", "real_film"}:
        names = args.get("names", [])
        names = [one_line(n) for n in (names if isinstance(names, list) else [names])]
        target = ", ".join(names) if exact or len(names) < 5 else "{:s} and {:d} more".format(", ".join(names[:3]), len(names) - 3)
    else:
        target = one_line(args.get("name", ""))
    if name in {"find_in_library", "use_from_library"} and not args.get("names"):
        target = ""  # What it is called afterwards says less than what it is.
    text = (words + " " + target).strip()
    if name in {"animate", "act"} and args.get("motion"):
        text += " ({:s})".format(one_line(args["motion"]).lower())
    if name in {"animate", "act"} and isinstance(args.get("together"), list) and args["together"]:
        text += " with " + ", ".join(one_line(n) for n in args["together"][:20])
    if name == "film":
        text = "Taking shots out of the film" if args.get("remove") else "Filming {:s} ({:s})".format(one_line(args.get("subject") or "the scene"), one_line(args.get("move", "stay")).lower().replace("_", " "))
    if name == "speak" and not args.get("remove"):
        text = "{:s}: \u201c{:s}\u201d".format("Letting " + target + " speak" if target else "Speaking", one_line(args.get("text", ""))[:120])
    if name in {"add_sound", "add_music"} and (args.get("kind") or args.get("mood") or args.get("file")):
        text = "{:s} ({:s}{:s})".format(words, one_line(args.get("kind") or args.get("mood") or "").lower() or "the file " + one_line(args["file"]), " of " + target if target else "")
    if name == "effect" and args.get("kind") and (args.get("remove") or args["kind"] not in _EFFECT_WORDS):
        text += " ({:s})".format(one_line(args["kind"]).lower().replace("_", " "))
    if name == "picture_effect" and args.get("kind"):
        text += " ({:s}{:s})".format(one_line(args["kind"]).lower().replace("_", " "), ": " + one_line(args.get("look") or args.get("text") or "")[:60].lower() if args.get("look") else
                                     ": " + one_line(args["text"])[:60] if args.get("text") else "")
    if name == "real_film" and args.get("file"):
        text += " ({:s})".format(one_line(args["file"])[:60])
    if name == "weather" and args.get("kind"):
        text += " ({:s})".format(one_line(args["kind"]).lower())
    if name == "use_textures" and isinstance(args.get("files"), list):
        text += ": " + ", ".join(one_line(f) for f in args["files"][:8])
    if name == "add_label":
        text += ": " + one_line(args.get("label") or args.get("text") or args.get("file") or "")[:60]
    if name in {"small_motion", "move_light"}:
        text += " ({:s})".format(one_line(args.get("expression") or args.get("kind", "")).lower().replace("_", " "))
    if name == "update_object":
        changes = [key.replace("_", " ") for key in args if key != "name"]
        if changes:
            text += " ({:s})".format(", ".join(changes))
    return text
