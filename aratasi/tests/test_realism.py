"""
What is made looks real by default: the style of a request, who looks at the work, what is measured, and the free library.

    aratasi --background --factory-startup --python test_realism.py -- OUTPUT_FOLDER
"""

import hashlib
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import common
from common import check, section

from ui_aratasi import materials, state
from ui_aratasi.assistant import experts, library, realism, style, tools, verify


def clear():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def found(**how):
    bpy.context.view_layer.update()
    return {key[1] for key in realism.faults([obj.name for obj in bpy.context.scene.objects], **how)}


def styles():
    state.data["assistant_style"] = 'REALISTIC'
    for request, wanted in (("make a wooden chair", 'REALISTIC'), ("a cartoon dog", 'STYLISED'), ("a low-poly tree", 'STYLISED'), ("a rough draft of a house", 'QUICK'),
                            ("a photorealistic apple", 'REALISTIC'), ("an unrealistic apple", 'STYLISED')):
        check("{:s} is {:s}".format(request, wanted.lower()), style.of(request) == wanted, style.of(request))
    style.choose('QUICK')
    check("the choice counts where nothing is said", style.of("make a chair") == 'QUICK' and style.of("a realistic chair") == 'REALISTIC')
    style.choose('NONSENSE')
    check("only what there is can be chosen", style.chosen() == 'QUICK')
    state.data["assistant_style"] = 'REALISTIC'
    check("the model is told", all(word in style.note("make a chair") for word in ("photograph", "Add nothing")))


def who_looks():
    def keys(request, **how):
        return [key for key, _name, _task in experts.for_request(request, **{"made": True, **how})]
    for request in ("make a wooden chair", "make a car", "make a cup of coffee on a table"):
        check("{:s}: a maker and a materials artist look at it, although nobody said realistic".format(request), keys(request) == ["maker", "materials"], keys(request))
    check("a place is looked at by a photographer too", keys("make a kitchen") == ["maker", "materials", "light"], keys("make a kitchen"))
    check("a person by those for people", keys("make a man") == ["anatomist", "skin", "hair"], keys("make a man"))
    for request in ("add a box", "add a big red box", "make three small balls"):
        check("{:s}: nobody has to".format(request), not keys(request), keys(request))
    check("a box of chocolates is more than a box", keys("make a box of chocolates") != [])
    check("nor at a new lamp alone", not keys("make it warmer", built=False), keys("make it warmer", built=False))
    check("nor at a draft", not keys("make a chair", style='QUICK'))
    check("nor for pores on a cartoon", "skin" not in keys("a cartoon man", style='STYLISED'))


def measured():
    clear()
    bpy.ops.mesh.primitive_cube_add(size=0.4)
    check("razor edges are found", found(surfaces=False) == {"edges"}, found(surfaces=False))
    bevel = bpy.context.object.modifiers.new("Round", 'BEVEL')
    bevel.width, bevel.segments = 0.003, 3
    check("round ones are not", not found(surfaces=False), found(surfaces=False))
    for count, wrong in ((12, True), (32, True), (96, False)):
        clear()
        bpy.ops.mesh.primitive_uv_sphere_add(segments=count, ring_count=count // 2, radius=0.2)
        bpy.ops.object.shade_smooth()
        check("a ball of {:d} segments {:s}".format(count, "shows its corners" if wrong else "is round"), ("corners" in found(surfaces=False)) == wrong)
    clear()
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.01, depth=0.008)
    check("a nut may have six sides", "corners" not in found(surfaces=False))
    clear()
    bpy.ops.mesh.primitive_plane_add(size=0.3)
    check("paper needs no round edge", not found(surfaces=False), found(surfaces=False))
    clear()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=0.2)
    bpy.ops.object.shade_smooth()
    ball = bpy.context.object
    materials.assign(ball, materials.create("Flat", (0.5, 0.1, 0.1, 1.0)))
    check("one colour and one shine are found", found() == {"even"}, found())
    materials.assign(ball, materials.preset('GLASS'))
    check("glass may be even", not found(), found())
    bpy.ops.mesh.primitive_monkey_add()
    began = time.monotonic()
    bpy.context.object.modifiers.new("Fine", 'SUBSURF').levels = 5
    found()
    check("half a million faces are measured in good time", time.monotonic() - began < 6, time.monotonic() - began)


def in_the_check():
    """It goes back to the model, but only for what is new and is to look real."""
    def said(request):
        clear()
        bpy.ops.mesh.primitive_cube_add(size=0.3)
        old = bpy.context.object
        old.name = "Old"
        materials.assign(old, materials.create("Old paint", (0.2, 0.2, 0.2, 1.0)))
        bpy.context.view_layer.update()
        one = verify.Check(request)
        one.starts()
        tools.run("add_object", {"shape": "CUBE", "name": "New", "size": [0.3, 0.3, 0.3], "location": [1, 0, 0.15]})
        one.saw("add_object", {"name": "New"}, "", False, changes=True)
        return {key for key in one.faults() if key[0] == "real"}
    check("a new thing is measured, an old one left alone", said("make a stool") == {("real", "edges", "New")}, said("make a stool"))
    check("a box that was asked for stays a box", not said("add a box"), said("add a box"))
    check("a cartoon may have hard edges", not said("make a cartoon stool"), said("make a cartoon stool"))


def finding():
    check("the index is there", len(library.things()) > 2000, len(library.things()))
    for words, kind, wanted in (("oak wood", 'SURFACE', "oak"), ("couch", 'MODEL', "sofa"), ("old rusty metal", 'SURFACE', "rust"), ("sunset at the beach", 'SKY', "sunset"), ("brown leather", 'SURFACE', "leather")):
        began = time.monotonic()
        rows = library.search(words, kind, 5)
        check("{:s} finds {:s}, quickly".format(words, wanted), rows and wanted in rows[0][1].id.lower() and time.monotonic() - began < 0.5, [(x.id, f) for f, x in rows])
    rows = library.search("a blue unicorn", None, 1)
    check("what it does not have does not fit", not rows or rows[0][0] < 0.7, rows and rows[0][0])
    check("a request brings along what may help", "leather" in library.note("make a leather armchair in a living room"))
    check("and nothing if nothing fits", not library.note("why is it so"), library.note("why is it so"))


def fetching():
    """Without the internet: a stand-in answers instead of the library."""
    state.data["assistant_library"] = False
    asked = {"id": "oak_veneer_01", "names": ["Board"]}
    check("the first time needs a yes", tools.needs_approval("use_from_library", False, asked) and tools.asks("use_from_library", asked)[0])
    check("the question says where from and what is told", all(word in tools.approval_text("use_from_library", asked)[0] for word in ("Poly Haven", "nothing about your scene")))
    state.data["assistant_auto"] = True
    check("also in auto mode", tools.asks("use_from_library", asked)[0])
    state.data["assistant_auto"] = False
    clear()
    bpy.ops.mesh.primitive_cube_add(size=1)
    board = bpy.context.object
    board.name, board.dimensions = "Board", (1.6, 0.2, 0.03)
    bpy.context.view_layer.update()
    text = tools.run("use_from_library", asked)[0]
    check("offline it says so and changes nothing", "has to be fetched" in text and not board.data.materials, text)

    pictures = {}
    for short, color in (("diff", (0.5, 0.35, 0.2)), ("nor_gl", (0.5, 0.5, 1.0)), ("rough", (0.5, 0.5, 0.5))):
        image = bpy.data.images.new(short, 64, 64)
        # Lines that run from side to side.
        image.pixels[:] = [v for y in range(64) for _x in range(64) for v in (*(c * (1.0 if y // 4 % 2 or short != "diff" else 0.6) for c in color), 1.0)]
        path = os.path.join(common.out_folder(), "stand_in_" + short + ".png")
        image.filepath_raw, image.file_format = path, 'PNG'
        image.save()
        bpy.data.images.remove(image)
        with open(path, "rb") as handle:
            pictures[short] = handle.read()
    names = {"Diffuse": "diff", "nor_gl": "nor_gl", "Rough": "rough"}

    def listing(host="dl.polyhaven.org", spoil=False):
        return {name: {res: {"png": {"url": "https://{:s}/{:s}.png".format(host, short), "size": len(pictures[short]), "md5": "0" * 32 if spoil else hashlib.md5(pictures[short]).hexdigest()}}
                       for res in ("1k", "2k")} for name, short in names.items()}
    ask, kept, files_of = library._ask, library._kept, library._files_of
    folder = os.path.join(common.out_folder(), "library {:d}".format(os.getpid()))
    answers = {"listing": listing()}

    def answer(url, most):
        if url.startswith(library._API):
            return json.dumps(answers["listing"]).encode()
        ask_host = url.split("/")[2]
        if ask_host not in library._FROM:
            return ask(url, most)
        return pictures[url.rsplit("/", 1)[1][:-4]]
    library._ask, library._kept = answer, lambda thing: os.path.join(folder, thing.key)
    library._files_of = lambda thing, res: library._fetch(thing, res) and ("1k", library.here(thing)["1k" if "1k" in library.here(thing) else "2k"], "")
    try:
        for how, words in (({"spoil": True}, "did not arrive whole"), ({"host": "example.com"}, "not its own")):
            library._files.clear()
            answers["listing"] = listing(**how)
            text = tools.run("use_from_library", asked)[0]
            check("a file that is not what the library says is refused ({:s})".format(words), words in text and not library.here(library.things()["oak_veneer_01"]), text)
        library._files.clear()
        answers["listing"] = listing()
        text = tools.run("use_from_library", asked)[0]
        check("a surface is laid on at its real width", "Oak Veneer 01 on Board" in text and "1.83" in text, text)
        check("it passes for real", not realism.evenness(board.active_material), realism.evenness(board.active_material))
        check("it is there for the next time", library.here(library.things()["oak_veneer_01"]) and not library.asks(asked))
        tools.run("use_from_library", {**asked, "color": "#204080"})
        check("it can be dyed", board.active_material.diffuse_color[2] > board.active_material.diffuse_color[0], tuple(board.active_material.diffuse_color))
    finally:
        library._ask, library._kept, library._files_of = ask, kept, files_of
        library._files.clear()
        state.data["assistant_library"] = False


for function in (styles, who_looks, measured, in_the_check, finding, fetching):
    section(function)
common.finish()
