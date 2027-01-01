"""
What is made looks real by default: the style of a request, who looks at the work, what is measured, and the free library.

    aratasi --background --factory-startup --python test_realism.py -- OUTPUT_FOLDER
"""

import hashlib
import io
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import common
from common import check, section

from ui_aratasi import desk, doctor, hardware, materials, state
from ui_aratasi.assistant import agent, experts, library, realism, style, tools, verify, views


def clear():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def found(**how):
    bpy.context.view_layer.update()
    return {key[1] for key in realism.faults([obj.name for obj in bpy.context.scene.objects], **how)}


def styles():
    state.data["assistant_style"] = 'REALISTIC'
    for request, wanted in (("make a wooden chair", 'REALISTIC'), ("a cartoon dog", 'STYLISED'), ("a low-poly tree", 'STYLISED'), ("a rough draft of a house", 'QUICK'), ("draft: make a chair", 'QUICK'), ("make a draft chair", 'QUICK'), ("a glass of draft beer", 'REALISTIC'),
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
        check("{:s}: a maker and a materials artist look at it, although nobody said realistic".format(request), keys(request) == ["maker", "materials", "judge"], keys(request))
    check("a place is looked at by a photographer too", keys("make a kitchen") == ["maker", "materials", "light", "judge"], keys("make a kitchen"))
    check("a person by those for people", keys("make a man") == ["anatomist", "skin", "hair", "judge"], keys("make a man"))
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
    bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.012, depth=0.006, location=(0, 0, 0.003))
    bpy.ops.object.shade_smooth()
    check("by itself a small thing is looked at from near", {"corners"} <= found(surfaces=False), found(surfaces=False))
    bpy.ops.mesh.primitive_uv_sphere_add(segments=128, ring_count=64, radius=0.45, location=(0, 0, 0.456))
    bpy.ops.object.shade_smooth()
    check("under a chair nobody sees that it is not quite round", not found(surfaces=False), found(surfaces=False))
    check("nor that its colour is even", not any("Glide" in text for text in realism.faults([o.name for o in bpy.context.scene.objects]).values()))
    bpy.ops.object.camera_add(location=(0, -0.12, 0.01), rotation=(1.5708, 0, 0))
    bpy.context.scene.camera = bpy.context.object
    check("but it is seen if the camera is near", "corners" in found(surfaces=False), found(surfaces=False))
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


def not_twice():
    """What the assistant left as it is on purpose is not brought up again, but the person hears of it."""
    clear()
    one = verify.Check("make a stool")
    one.starts()
    given = {"shape": "CUBE", "name": "Stool", "size": [0.3, 0.3, 0.3], "location": [0, 0, 0.15]}
    tools.run("add_object", given)
    one.saw("add_object", given, "", False, changes=True)
    first, _line = one.next("It is done.")
    check("said once", "razor" in first, first[:200])
    given = {"names": ["Stool"], "color": "#803010"}
    tools.run("set_material", given)
    one.saw("set_material", given, "", False, changes=True)
    again, line = one.next("It is done. The edges are meant to be sharp.")
    check("and not again", "razor" not in again, again[:300])
    one.trades, one.reviews = [], verify.REVIEWS
    one._told.update(one.faults())
    message, line = one.next("It is done.")
    check("the person is told", not message and "razor" in line, (message[:100], line))


def in_course():
    """What was planned and is not there is said while there is time for it."""
    clear()
    session = agent.Session(type("Nobody", (), {"sees_images": False})())
    with desk.at(session.desk):
        tools.run("plan", {"goal": "A car", "parts": [{"name": "Body", "size": [1.8, 4.4, 1.2], "bottom": 0.2, "material": "red paint"}, {"name": "Wheel", "size": [0.2, 0.6, 0.6], "bottom": 0}]})

    def told(steps):
        session.status, session._changed_this_request, session.steps = "ready", True, steps
        session.results = [type("Result", (), {"is_error": False, "text": "done"})()]
        session._keep_course()
        return session.results[0].text
    tools.run("add_object", {"shape": "CUBE", "name": "Body", "size": [1.8, 4.4, 1.2], "location": [0, 0, 0.8]})
    check("nothing is said at every step", told(7) == "done", told(7))
    check("a planned part that is missing is named", "Wheel" in told(20) and "whole in rough" in told(20), told(20))
    tools.run("add_object", {"shape": "CUBE", "name": "Wheel", "size": [0.2, 0.6, 0.6], "location": [0.8, 1.3, 0.3]})
    check("then the one without its surface", "Body" in told(40) and "surface" in told(40) and "Wheel" not in told(40), told(40))
    tools.run("set_material", {"names": ["Body"], "color": "#A01818"})
    check("then nothing", told(60) == "done", told(60))
    check("in time it is told to finish", "steps are left" in told(agent.MAX_STEPS * 85 // 100), told(agent.MAX_STEPS * 85 // 100))


def finished_picture():
    """A small picture worked out like the finished one, beside the photo if there is one."""
    clear()
    bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=0.2)
    bpy.context.view_layer.update()
    scene = bpy.context.scene
    for lamp in [obj for obj in scene.objects if obj.type == 'LIGHT']:
        bpy.data.objects.remove(lamp)
    if scene.world and scene.world.node_tree:
        next(n for n in scene.world.node_tree.nodes if n.type == 'BACKGROUND').inputs["Strength"].default_value = 0.0

    def state_of():
        return (scene.render.use_simplify, scene.render.simplify_subdivision_render, scene.cycles.texture_limit_render, scene.cycles.denoising_use_gpu, scene.render.engine, scene.cycles.samples, scene.cycles.time_limit, scene.world, *(len(kind) for kind in (bpy.data.objects, bpy.data.images, bpy.data.materials, bpy.data.worlds, bpy.data.meshes)))
    before = state_of()
    text, image, failed, _partial = tools.execute("look", {"view": "CORNER", "style": "FINAL"})
    check("the finished picture can be looked at", not failed and image and "studio" in text, text)
    check("and nothing stays behind", state_of() == before, (before, state_of()))
    many = [bpy.data.images.new("many", 8, 8) for _ in range(9)]
    scene.render.use_simplify, scene.render.simplify_subdivision_render, before = False, 1, state_of()
    seen, taken = [], views._taken
    views._taken = lambda *a: seen.append((scene.render.use_simplify, scene.cycles.texture_limit_render, scene.render.simplify_subdivision_render)) or taken(*a)
    try:
        text, image, failed, _partial = tools.execute("look", {"view": "CORNER", "style": "FINAL"})
    finally:
        views._taken = taken
    check("many photographs are loaded no larger than one can see, and shapes stay as fine as they are", not failed and seen == [(True, '2048', 6)], seen)
    left, hardware.bytes_left = hardware.bytes_left, lambda: 10 ** 9
    try:
        text, image, failed, _partial = tools.execute("look", {"view": "CORNER", "style": "FINAL"})
        check("with too little memory left it is not begun, and says what to do", failed and "RENDERED" in text and "close other programs" in text, text)
        check("and the person is told", any(i.key == "memory" for i in [doctor._check_memory(scene, [])] if i), "")
    finally:
        hardware.bytes_left = left
    check("this computer can say what is left", 10 ** 8 < hardware.bytes_left() < 10 ** 13, hardware.bytes_left())
    check("which is as it was afterwards", scene.render.simplify_subdivision_render == 1 and not scene.render.use_simplify and state_of()[2:4] == before[2:4], (before, state_of()))
    scene.render.simplify_subdivision_render = 6
    for one in many:
        bpy.data.images.remove(one)
    path = os.path.join(common.out_folder(), "photo.png")
    photo = bpy.data.images.new("photo", 64, 48)
    photo.filepath_raw, photo.file_format = path, 'PNG'
    photo.save()
    bpy.data.images.remove(photo)
    desk.now().references[:] = [path]
    text, image, failed, _partial = tools.execute("look", {"view": "FRONT", "style": "FINAL"})
    check("a photo of the person stands beside it", not failed and "LEFT" in text, text)
    desk.now().references.clear()


def finding():
    check("the index is there", len(library.things()) > 2000, len(library.things()))
    for words, kind, wanted in (("oak wood", 'SURFACE', "oak"), ("couch", 'MODEL', "sofa"), ("old rusty metal", 'SURFACE', "rust"), ("sunset at the beach", 'SKY', "sunset"), ("brown leather", 'SURFACE', "leather")):
        began = time.monotonic()
        rows = library.search(words, kind, 5)
        check("{:s} finds {:s}, quickly".format(words, wanted), rows and any(word.startswith(wanted) for word in rows[0][1].strong | rows[0][1].named) and time.monotonic() - began < 0.5, [(x.id, f) for f, x in rows])
    rows = library.search("a blue unicorn", None, 1)
    check("what it does not have does not fit", not rows or rows[0][0] < 0.7, rows and rows[0][0])
    check("a request brings along what may help", "leather" in library.note("make a leather armchair in a living room"))
    said = library.note("make a cozy living room with a leather sofa, a wooden coffee table and a floor lamp")
    ready = said.lower().replace("_", " ").partition("ready things: ")[2]
    check("each thing that is spoken of is looked for", all(word in ready for word in ("leather", "sofa", "coffee table", "lamp")), ready)
    check("and nothing if nothing fits", not library.note("why is it so"), library.note("why is it so"))


def told():
    """What the person reads while the library is used."""
    for name, given, wanted in (("find_in_library", {"words": "oak table"}, "Searching the library for oak table"),
                                ("use_from_library", {"id": "red_brick", "names": ["Wall", "Chimney"]}, "Taking Red Brick from the library for Wall, Chimney"),
                                ("use_from_library", {"id": "studio_small_09"}, "Taking Studio Small 09 from the library")):
        check("told: " + wanted, tools.describe(name, given) == wanted, tools.describe(name, given))


def coming_along():
    """What is packed into the installers: 66 surfaces and 14 skies."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "library_pack.json"), encoding="utf-8") as handle:
        pinned = json.load(handle)
    known = library.things()
    strange = [key for key in pinned if key not in known or known[key].kind == 'MODEL']
    check("everything that is packed is in the index", len(pinned) >= 75 and not strange, strange)
    odd = [name for key, files in pinned.items() for name, (url, size, md5) in files.items()
           if not name.startswith(key + "_") or not url.startswith("https://dl.polyhaven.org/") or not 0 < size < 20_000_000 or len(md5) != 32]
    check("with an address, a size and a checksum", not odd, odd[:5])
    bare = [key for key, files in pinned.items() if known[key].kind == 'SURFACE' and not {"diff", "rough"} <= {short for name in files for short in ("diff", "nor_gl", "rough") if "_" + short + "_" in name}]
    check("each surface has a colour and a roughness", not bare, bare)
    there = [key for key in pinned if library.here(known[key])]
    if not there:
        print("     the pack is not in this copy")
        return
    check("all of it is there", len(there) == len(pinned), sorted(set(pinned) - set(there)))
    state.data["assistant_library"] = False
    check("it needs no yes", not library.asks({"id": "red_brick"}))
    found = [thing.id for _fits, thing in library.search("red brick wall", 'SURFACE', 3)]
    check("and is found first", any(key in there for key in found), found)
    clear()
    bpy.ops.mesh.primitive_cube_add(size=1)
    bpy.context.object.name = "Wall"
    text, _image, failed = tools.run("use_from_library", {"id": "red_brick", "names": ["Wall"]})
    check("a wall of bricks without the internet", not failed and "fetched" not in text, text)
    text, _image, failed = tools.run("use_from_library", {"id": "studio_small_09"})
    check("and the light of a studio", not failed and "fetched" not in text, text)


def fetching():
    """Without the internet: a stand-in answers instead of the library."""
    built_in, library._built_in = library._built_in, lambda thing: os.path.join(common.out_folder(), "nothing", thing.key)
    try:
        _fetching()
    finally:
        library._built_in = built_in


def _fetching():
    state.data["assistant_library"] = False
    asked = {"id": "oak_veneer_01", "names": ["Board"]}
    check("the first time needs a yes", tools.needs_approval("use_from_library", False, asked) and tools.asks("use_from_library", asked)[0])
    check("the question says where from and what is told", all(word in tools.approval_text("use_from_library", asked)[0] for word in ("Poly Haven", "ambientCG", "Amazon Berkeley Objects", "nothing about your scene")))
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
        plain, answers["listing"] = answers["listing"], {("col_1" if name == "Diffuse" else name): entry for name, entry in listing().items()}
        _res, wanted = library._wanted(library.things()["fabric_pattern_07"], "1k")
        check("cloth in several colours has one of them", "fabric_pattern_07_diff_1k.png" in wanted, list(wanted))
        library._files.clear()
        answers["listing"] = plain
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


def with_a_credit():
    """Things whose maker wants to be named: a stand-in for a file of Amazon Berkeley Objects."""
    whole = [thing for thing in library.things().values() if thing.source == 'amazon']
    check("thousands of real things are in the index", len(whole) > 5000, len(whole))
    odd = [thing.key for thing in whole if len(thing.file) != 2 or not 1000 < thing.file[0] < library._MOST or not re.fullmatch(r"[0-9a-f]{32}(-\d+)?", thing.file[1]) or len(thing.size) != 3]
    check("each with its size, its bytes and its checksum", not odd, odd[:5])
    brands = [thing.name for thing in whole if re.search(r"(?i)amazon ?(brand|basics)|\brivet\b|stone & beam", thing.name)]
    check("their names say what they are", not brands, brands[:5])
    for words, wanted in (("a navy velvet sofa", {"sofa", "couch"}), ("persian area rug", {"rug"}), ("wooden dining chair", {"chair"}), ("brass floor lamp", {"lamp"})):
        names = [thing.strong | thing.tags for _fits, thing in library.search(words, 'MODEL', 5)]
        check("found: " + words, len(names) == 5 and sum(bool(wanted & name) for name in names) >= 4, names)
    data = bytes(range(256)) * 70_000  # 17.9 MB, three parts.
    check("a checksum in parts", library._sum(data, "x-3").endswith("-3") and library._sum(data, "x-3") != library._sum(data[:-1] + b"x", "x-3") and library._sum(b"abc", "") == "900150983cd24fb0d6963f7d28e17f72")

    clear()
    bpy.ops.mesh.primitive_cube_add(size=1)
    pot = bpy.context.object
    pot.dimensions = 0.3, 0.2, 0.4
    bpy.context.view_layer.update()
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    image = bpy.data.images.new("fine", 1600, 1600)
    image.generated_type = 'UV_GRID'
    path = os.path.join(common.out_folder(), "stand_in.png")
    image.filepath_raw, image.file_format = path, 'PNG'
    image.save()
    material = bpy.data.materials.new("pot")
    material.use_nodes = True
    node = material.node_tree.nodes.new('ShaderNodeTexImage')
    node.image = image
    material.node_tree.links.new(node.outputs["Color"], next(n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED').inputs["Base Color"])
    pot.data.materials.append(material)
    path = os.path.join(common.out_folder(), "stand_in.glb")
    bpy.ops.export_scene.gltf(filepath=path, export_format='GLB')
    with open(path, "rb") as handle:
        data = handle.read()
    clear()
    for picture in list(bpy.data.images):
        bpy.data.images.remove(picture)
    thing = library.things()["B07QD6ZDDH"]
    ask, kept, file = library._ask, library._kept, thing.file
    folder = os.path.join(common.out_folder(), "library of things {:d}".format(os.getpid()))
    asked_for = []
    library._ask, library._kept = lambda url, most: asked_for.append(url) or data, lambda thing: os.path.join(folder, thing.key)
    files_of = library._files_of
    library._files_of = lambda thing, res: library._fetch(thing, res) and ("4k", library.here(thing)["4k"], "")
    try:
        text, _image, failed = tools.run("use_from_library", {"id": thing.key})
        check("a file with another checksum is refused", failed and "did not arrive whole" in text and not library.here(thing), text)
        thing.file = [len(data), hashlib.md5(data).hexdigest()]
        text, _image, failed = tools.run("use_from_library", {"id": thing.key, "location": [1, 2, 0], "name": "Pot"})
        made = bpy.data.objects.get("Pot")
        check("a thing is brought in at its real size", not failed and made is not None and abs(made.dimensions[2] - 0.4) < 0.01, text)
        check("from the address of the library", asked_for[-1] == library._AMAZON + "H/B07QD6ZDDH.glb", asked_for)
        check("its maker is named", "Amazon.com" in text and "CC BY 4.0" in text and library.credits() == [library.CREDITS['amazon']], library.credits())
        sizes = [max(picture.size) for picture in bpy.data.images if picture.size[0] > 1]
        check("its pictures are as fine as it needs", 1024 in sizes and 1600 not in sizes, sizes)
        made.hide_render = True
        check("what is not seen needs no name", not library.credits())
    finally:
        library._ask, library._kept, library._files_of, thing.file = ask, kept, files_of, file


def only_from_them():
    """Nothing comes from another address, also not by a detour, and nothing comes unencrypted."""
    import urllib.request
    from ui_aratasi.assistant import library

    class Reply(io.BytesIO):
        url = ""
    opened, real = [], urllib.request.urlopen

    def stand_in(request, timeout=None):
        opened.append(request.full_url)
        reply = Reply(b"data")
        reply.url = Reply.url or request.full_url
        return reply
    urllib.request.urlopen = stand_in
    try:
        check("their own address is asked", library._ask("https://ambientcg.com/a", 10) == b"data" and len(opened) == 1, opened)
        for title, first, then in (("another address", "https://example.com/a", ""), ("an address that only looks like theirs", "https://ambientcg.com.example.com/a", ""),
                                   ("an unencrypted one", "http://ambientcg.com/a", ""), ("a file of this computer", "file:///C:/a", ""), ("a detour to another", "https://ambientcg.com/a", "https://example.com/a"),
                                   ("a detour without encryption", "https://ambientcg.com/a", "http://ambientcg.com/a")):
            Reply.url, count = then, len(opened)
            try:
                refused = library._ask(first, 10) is None
            except library.ToolError:
                refused = True
            check("refused: " + title, refused and (len(opened) == count or then), opened[count:])
        Reply.url = ""
        try:
            check("no more than was said", library._ask("https://ambientcg.com/a", 3) is None)
        except library.ToolError as ex:
            check("no more than was said", "larger" in str(ex), str(ex))
    finally:
        urllib.request.urlopen = real


for function in (styles, who_looks, measured, in_the_check, not_twice, in_course, finished_picture, finding, told, coming_along, fetching, only_from_them, with_a_credit):
    section(function)
common.finish()
