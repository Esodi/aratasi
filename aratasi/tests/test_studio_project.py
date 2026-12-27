# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The studio, fifth part: the project list, names, and pointing the assistant at things.
Needs ``run.ps1 ... -Window``.
"""

import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from common import check
from studio_driver import OUT, center, click, click_at, event, has, io, key, names, region, run, shot, until, write

BASE = os.path.join(OUT, "Tea house")


def right_click(control):
    x, y = center(control)
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.1
    event('RIGHTMOUSE', 'PRESS', x, y)
    yield 0.06
    event('RIGHTMOUSE', 'RELEASE', x, y)
    yield 0.35


def over(control):
    event('MOUSEMOVE', 'NOTHING', *center(control))
    yield 0.25


def prompt():
    return io().text if io().focus == "talk.prompt" else bpy.context.window_manager.aratasi_prompt


def steps():
    from ui_aratasi import project, state
    from ui_aratasi import assistant
    from ui_aratasi.assistant import attach
    from ui_aratasi.studio import home, tree

    shutil.rmtree(BASE, ignore_errors=True)
    os.makedirs(BASE)
    check("the first page can open a folder", has("home.folder"))
    bpy.ops.aratasi.project_open('EXEC_DEFAULT', directory=os.path.join(BASE, ""))
    yield from until(lambda: has("project"), 5)
    check("which then is beside a new scene", not home.shown() and has("project") and bool(project.root()), names())
    yield from click("project.leave")
    yield from click("project.close")
    shutil.rmtree(BASE, ignore_errors=True)
    home.show()
    yield 0.6
    yield from click("home.empty")
    yield from until(lambda: not home.shown() and has("bench.box"), 5)
    yield from click("bench.box")
    yield 0.3
    cube = bpy.context.view_layer.objects.active
    cube.name = "Seat"
    cube.data.materials.append(bpy.data.materials.new("Oak"))
    cube.modifiers.new("Soft edges", 'BEVEL')
    leg = bpy.data.objects.new("Leg", cube.data.copy())
    bpy.context.scene.collection.objects.link(leg)
    leg.parent = cube
    leg.location = 1.5, 0, 0

    # The list, without a folder at first.
    yield from click("objects")
    yield 0.5
    check("the list opens beside the scene", has("project") and has("thing.Seat"), names())
    check("the stages stay in view", io().zone("stages").box[0] >= io().zone("project").box[0] + io().zone("project").box[2])
    check("what is inside a thing is folded away", not has("thing.Leg"))
    check("it offers a folder", has("project.open") and has("project.make"))
    shot("project_no_folder")
    yield from click("fold.thing.Seat")
    check("unfolded: things, materials and effects", has("thing.Leg") and has("material.Seat/Oak") and has("effect.Seat/Soft edges"), names())

    # Names.
    yield from click("thing.Leg")
    check("a click chooses", leg.select_get() and not cube.select_get())
    x, y = center("thing.Leg")
    yield 0.6
    for _ in range(2):
        event('LEFTMOUSE', 'PRESS', x, y)
        yield 0.04
        event('LEFTMOUSE', 'RELEASE', x, y)
        yield 0.06
    yield 0.4
    check("twice renames", io().focus == "name.thing.Leg", io().focus)
    yield from write("left leg")
    yield from key('RET')
    check("the new name is taken", leg.name == "left leg", leg.name)
    yield from right_click("material.Seat/Oak")
    check("the right button offers what can be done", io().open == "entry" and has("entry.rename") and has("entry.point"), names())
    yield from click("entry.rename")
    yield 0.3
    yield from write("pine")
    yield from key('RET')
    check("materials have names too", cube.data.materials[0].name == "pine", cube.data.materials[0].name)
    yield from click("project.names")
    yield 0.3
    check("names over the scene", has("name.Seat") and has("name.left leg"), names())
    shot("project_names")
    yield from click("name.Seat")
    check("a click on a name chooses its thing", cube.select_get())
    yield from click("project.names")

    # Points of a shape.
    from ui_aratasi.studio import parts
    parts.shape(bpy.context)
    yield 0.6
    bpy.ops.mesh.select_all(action='SELECT')
    tree.name_points(bpy.context)
    yield 0.5
    check("points get a name", project.parts_of(cube) == ["Part"] and has("name.part.Seat/Part"), (project.parts_of(cube), names()))
    yield from write("whole")
    yield from key('RET')
    check("typed at once", project.parts_of(cube) == ["whole"], project.parts_of(cube))
    parts.done_shaping(bpy.context)
    yield 0.5
    yield from click("part.Seat/whole")
    yield 0.5
    check("a click on a part chooses its points", bpy.context.mode == 'EDIT_MESH')
    parts.done_shaping(bpy.context)
    yield 0.5

    # A folder.
    problem = project.create(BASE)
    check("a project folder is made", not problem, problem)
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(BASE, "Scenes", "house.blend"))
    image = bpy.data.images.new("tiles", 64, 32)
    image.generated_type = 'COLOR_GRID'
    image.filepath_raw, image.file_format = os.path.join(BASE, "Pictures", "tiles.png"), 'PNG'
    image.save()
    bpy.ops.wm.obj_export(filepath=os.path.join(BASE, "Models", "chair.obj"))
    project.forget()
    yield 0.4
    region().tag_redraw()
    yield 0.4
    check("its folders are listed", has("path.Models") and has("path.Pictures"), names())
    for folder in ("Models", "Pictures", "Scenes"):
        yield from click("path." + folder)
    check("and what is in them", has("path.Models/chair.obj") and has("path.Pictures/tiles.png") and has("path.Scenes/house.blend"), names())
    yield from click("path.Pictures/tiles.png")
    yield 0.4
    check("a file says what it is good for", io().open == "entry" and has("entry.bring") and has("entry.model"), names())
    shot("project_folder")
    yield from click("entry.model")
    yield 0.3
    given = attach.all_of(assistant.workplace())
    check("a picture can be given to the assistant", [os.path.basename(path) for path in given] == ["tiles.png"], given)
    attach.remove(given[0], assistant.workplace())
    count = len(bpy.data.objects)
    yield from click("path.Models/chair.obj")
    yield 0.3
    yield from click("entry.bring")
    yield from until(lambda: len(bpy.data.objects) > count, 5)
    check("a model comes into the scene", len(bpy.data.objects) == count + 2, len(bpy.data.objects))
    yield 0.4
    yield from click("project.new")
    yield 0.5
    yield from write("sketches")
    yield from key('RET')
    yield 0.3
    check("a new folder, named at once", os.path.isdir(os.path.join(BASE, "sketches")), os.listdir(BASE))
    from ui_aratasi.studio import finish
    check("pictures are saved in the project", os.path.dirname(finish._suggested()) == os.path.join(project.root(), "Renders"), finish._suggested())

    # Find in the list.
    yield from click("project.find")
    yield from write("chair")
    yield 0.2
    check("names are found", has("found.Models/chair.obj") and not has("path.Pictures"), names())
    yield from key('ESC')

    # Pointing.
    check("the assistant is open", has("talk"))
    yield from over("path.Models/chair.obj")
    yield from click("at.path.Models/chair.obj")
    yield 0.3
    check("the @ puts the name into the box", prompt() == "@Models/chair.obj " and io().focus == "talk.prompt", prompt())
    yield from write("on @se")
    yield 0.3
    check("letters after an @ show names", has("talk.name0"), names())
    shot("project_pointing")
    yield from key('RET')
    check("Enter takes the first and sends nothing", prompt() == "@Models/chair.obj on @Seat " and io().focus == "talk.prompt", prompt())
    check("nothing is shown for a finished name", not has("talk.name0"))
    yield from write("@pi")
    yield 0.3
    first = next(i for i, t in enumerate(__import__("ui_aratasi.studio.talk", fromlist=["talk"])._suggested()) if t.name == "pine")
    yield from click("talk.name{:d}".format(first))
    check("or a click", prompt() == "@Models/chair.obj on @Seat @pine ", prompt())
    sent = []
    real, assistant.send = assistant.send, lambda text: sent.append(text) or ""
    ready, assistant.problem_before_sending = assistant.problem_before_sending, lambda: ""
    region().tag_redraw()
    yield 0.3
    yield from click_at(region().x + region().width * 0.5, region().y + region().height * 0.55)
    yield 0.3
    check("a click beside the box keeps the words and sends nothing", not sent and "@pine" in prompt(), (sent, prompt()))
    yield from click("talk.prompt")
    io().selected_all = False
    yield from key('RET')
    yield 0.3
    check("Enter sends them", sent == ["@Models/chair.obj on @Seat @pine"], sent)
    assistant.send, assistant.problem_before_sending = real, ready

    # Thousands of copies of one thing.
    from ui_aratasi import seldom
    from ui_aratasi.assistant import tools
    tools.run("add_object", {"shape": "CUBE", "name": "Aaa brick", "size": [0.2, 0.1, 0.05], "location": [0, 3, 0.025]})
    tools.run("repeat", {"names": ["Aaa brick"], "how": "GRID", "counts": [60, 1, 50], "step": [0.21, 0, 0.06], "as_one": False})
    seldom.forget()
    region().tag_redraw()
    yield 0.8
    check("they are not all chosen with the first", len(bpy.context.selected_objects) == 1, len(bpy.context.selected_objects))
    yield from click("copies.Aaa brick") if has("copies.Aaa brick") else iter(())
    yield 0.8
    check("copies are one row, which opens", has("copies.Aaa brick") and has("thing.Aaa brick.001") and has("thing.Aaa brick.002"), names())
    shot("project_copies")
    yield from click("copies.Aaa brick")
    yield 0.8
    check("and closes", has("copies.Aaa brick") and not has("thing.Aaa brick.001"), names())
    began = time.perf_counter()
    with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=10)
    each = (time.perf_counter() - began) / 10
    check("the screen stays quick among three thousand things", each < 0.12, each)
    for obj in [o for o in bpy.data.objects if o.name.startswith("Aaa brick")]:
        bpy.data.objects.remove(obj)
    region().tag_redraw()
    yield 0.8

    yield from click("project.leave")
    check("the folder can be closed, and stays", not project.root() and os.path.isdir(BASE))
    yield from click("project.close")
    check("and so can the list", not has("project") and not state.data["project_panel"])
    shutil.rmtree(BASE, ignore_errors=True)


run(steps)
