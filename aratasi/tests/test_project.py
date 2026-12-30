# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""The project folder, a name for everything, pointing with @, and the assistant's skills. No window needed."""

import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check
from ui_aratasi import desk, project, stages, state
from ui_aratasi.assistant import files, skills, tools

BASE = os.path.join(common.out_folder(), "project test")


def write(*way, text="x"):
    path = os.path.join(BASE, *way)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
    return path


def names(folder=None):
    project.forget()
    return [entry.name for entry in project.entries(folder or project.root())]


def fresh():
    shutil.rmtree(BASE, ignore_errors=True)
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    problem = project.create(BASE)
    assert not problem, problem


def make(shape, name, **more):
    text, _image, failed = tools.run("add_object", {"shape": shape, "name": name, **more})
    assert not failed, text
    return bpy.data.objects[name]


def the_folder():
    fresh()
    check("a new project has its folders", names() == sorted(project.FOLDERS), names())
    check("and is the one that is open", os.path.normcase(project.root()) == os.path.normcase(os.path.normpath(BASE)))
    write("notes.txt")
    write("Models", "cup 10.obj")
    write("Models", "cup 2.obj")
    write("Scenes", "old.blend1")
    write(".hidden")
    check("files come after folders", names()[-1] == "notes.txt" and names()[0] == "Models", names())
    check("numbers are sorted as numbers", names(os.path.join(BASE, "Models")) == ["cup 2.obj", "cup 10.obj"])
    check("backups and hidden files are left out", "old.blend1" not in names(os.path.join(BASE, "Scenes")) and ".hidden" not in names())
    check("a project is not made over other files", "already" in project.create(BASE))
    check("a file is found by its own name", project.find_file("cup 2.obj") is not None and project.find_file("CUP 2") is not None)
    check("and by its way", project.find_file("Models/cup 10.obj") is not None and project.find_file("models\\cup 10.obj") is not None)
    write("Pictures", "cup 2.obj")
    project.forget()
    check("two of the same name are not guessed at", project.find_file("cup 2.obj") is None)
    outside = write("..", "outside.txt")
    for way in ("../outside.txt", outside, "Models/../../outside.txt", "C:/Windows/win.ini"):
        check("nothing beyond the folder: " + os.path.basename(way) + " " + str(len(way)), project.find_file(way) is None)
    check("inside knows the difference", project.inside(os.path.join(BASE, "Models")) and not project.inside(outside))
    os.remove(outside)


def new_names():
    fresh()
    path = write("Models", "cup.obj")
    new, problem = project.rename_file(path, "mug")
    check("a file keeps its ending", not problem and os.path.basename(new) == "mug.obj" and os.path.isfile(new), problem)
    write("Models", "bowl.obj")
    check("no file is written over", "already" in project.rename_file(new, "bowl.obj")[1] and os.path.isfile(new))
    for bad in ("a/b", "..", "", "con", "what?", "..\\x"):
        check("not a name: {!r}".format(bad), bool(project.rename_file(new, bad)[1]) and os.path.isfile(new))
    image = bpy.data.images.new("Dot", 4, 4)
    picture = os.path.join(BASE, "Pictures", "dot.png")
    image.filepath_raw, image.file_format = picture, 'PNG'
    image.save()
    used = bpy.data.images.load(picture)
    moved, problem = project.rename_file(os.path.join(BASE, "Pictures"), "Photos")
    check("what the scene uses follows a renamed folder", not problem and os.path.normcase(bpy.path.abspath(used.filepath)) ==
          os.path.normcase(os.path.join(moved, "dot.png")), (problem, used.filepath))
    scene = os.path.join(BASE, "Scenes", "open.blend")
    bpy.ops.wm.save_as_mainfile(filepath=scene)
    check("the open scene is not renamed under its feet", "open" in project.rename_file(scene, "x")[1] and os.path.isfile(scene))
    check("nor the folder it is in", bool(project.rename_file(os.path.dirname(scene), "x")[1]))
    first, second = project.new_folder(BASE), project.new_folder(BASE)
    check("new folders get names of their own", first != second and os.path.isdir(second))

    cube = make('CUBE', "Seat")
    cube.modifiers.new("Round", 'BEVEL')
    material = bpy.data.materials.new("Oak")
    cube.data.materials.append(material)
    for target, new in ((project.Target('THING', "", "Seat"), "Bench"), (project.Target('MATERIAL', "", "Oak"), "Pine"),
                        (project.Target('EFFECT', "", "Round", "Bench"), "Soft edge")):
        check("renamed: " + new, not project.rename(target, new))
    check("each has its new name", cube.name == "Bench" and material.name == "Pine" and "Soft edge" in cube.modifiers)


def bringing_in():
    fresh()
    make('CUBE', "Box")
    make('SPHERE', "Ball", location=[3, 0, 0])
    scene = os.path.join(BASE, "Scenes", "two things.blend")
    bpy.ops.wm.save_as_mainfile(filepath=scene, copy=True)
    model = os.path.join(BASE, "Models", "box.obj")
    bpy.ops.wm.obj_export(filepath=model)
    image = bpy.data.images.new("Wide", 8, 4)
    image.filepath_raw, image.file_format = os.path.join(BASE, "Pictures", "wide.png"), 'PNG'
    image.save()
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    project.forget()
    check("the things of another scene", sorted(project.bring(scene)) == ["Ball", "Box"])
    check("a model", len(project.bring(model)) == 2)
    panel = bpy.data.objects[project.bring(os.path.join(BASE, "Pictures", "wide.png"))[0]]
    bpy.context.view_layer.update()
    check("a picture stands upright, as wide as it is", abs(panel.dimensions.x - 2) < 1e-4 and abs(panel.dimensions.z - 1) < 1e-4,
          tuple(panel.dimensions))
    broken = write("Models", "broken.glb", text="not a model")
    try:
        project.bring(broken)
        check("a broken file is said", False)
    except RuntimeError:
        check("a broken file is said", True)

    text, _image, failed = tools.run("list_files", {})
    check("the assistant sees names", not failed and "Models/box.obj [3D model" in text, text)
    check("but not where the folder is", BASE not in text and os.path.expanduser("~") not in text)
    text, _image, failed = tools.run("list_files", {"folder": "Pictures"})
    check("of one folder", not failed and "wide.png" in text and "box.obj" not in text, text)
    text, _image, failed = tools.run("bring_file", {"file": "../../secret.obj"})
    check("nothing from elsewhere", failed, text)
    desk.now().pointed.clear()
    check("a file is only brought in after a yes", tools.needs_approval("bring_file", False, {"file": "Models/box.obj"}))
    files.note("put @Models/box.obj on the table")
    check("or when the person pointed at it", not tools.needs_approval("bring_file", False, {"file": "box.obj"}))
    check("which does not allow another", tools.needs_approval("bring_file", False, {"file": "Scenes/two things.blend"}))
    files.note("thanks")
    check("nor the next request", tools.needs_approval("bring_file", False, {"file": "Models/box.obj"}))
    text, _image, failed = tools.run("bring_file", {"file": "Models/box.obj"})
    check("tool bring_file", not failed, text)
    project.open_folder("")
    check("without a folder it says so", tools.run("list_files", {})[2])


def pointing():
    fresh()
    write("Models", "cup.obj")
    write("Models", "Left leg.obj")
    leg = make('CUBE', "Left leg")
    make('CUBE', "Left leg 2")
    make('SPHERE', "Cup")
    material = bpy.data.materials.new("Cup")
    leg.data.materials.append(material)
    project.forget()

    def said(text):
        return [(t.kind, t.name) for t in project.mentions(text)]
    check("a name with a space", said("make @Left leg longer") == [('THING', "Left leg")], said("make @Left leg longer"))
    check("the longest name is meant", said("make @left leg 2 longer") == [('THING', "Left leg 2")])
    check("part of a word is not a name", said("see @Cupboard") == [])
    check("nor is an address", said("write to me@Cup") == [])
    check("with a sign after it", said("(@Cup, @Left leg.)") == [('THING', "Cup"), ('THING', "Left leg")])
    check("a file", said("add @Models/cup.obj and @cup.obj") == [('MODEL', "cup.obj")], said("add @Models/cup.obj and @cup.obj"))
    check("two things of one name can be told apart", said("@Cup (material)") == [('MATERIAL', "Cup")], said("@Cup (material)"))
    labels = [target.label.lower() for target in project.targets()]
    check("no name stands for two", len(labels) == len(set(labels)))
    check("letters find names", [t.name for t in project.suggestions("lef")][:2] == ["Left leg", "Left leg 2"])
    check("a finished name asks no more", project.suggestions("Cup") == [])
    bpy.data.objects.remove(make('CUBE', "Gone"))
    check("something deleted a moment ago is no trouble", "Gone" not in files.note("hello"))
    stages.make_active(bpy.context, leg)
    note = files.note("make @Cup bigger")
    check("the assistant is told who is meant", '@Cup is the object "Cup"' in note, note)
    check("and what is chosen", '"Left leg"' in note, note)


def parts():
    fresh()
    cube = make('CUBE', "Mug")
    text, _image, failed = tools.run("name_part", {"name": "Mug", "part": "top"})
    check("points have to be chosen first", failed, text)
    tools.run("select_mesh", {"name": "Mug", "facing": "+Z"})
    text, _image, failed = tools.run("name_part", {"name": "Mug", "part": "top"})
    check("points get a name", not failed and "4 points" in text, text)
    check("one name for one part", tools.run("name_part", {"name": "Mug", "part": "top"})[2])
    tools.run("select_mesh", {"name": "Mug", "all": True})
    text, _image, failed = tools.run("select_mesh", {"name": "Mug", "part": "top"})
    check("and are found by it", not failed and "1 faces" in text, text)
    check("an unknown part is said", "top" in tools.run("select_mesh", {"name": "Mug", "part": "lid"})[0])
    stages.set_mode('OBJECT')
    check("they keep it", len(project.points_of(cube, "top")) == 4)
    check("the scene lists parts", "parts top" in tools.run("get_scene", {})[0])
    check("a part can be pointed at", [t.kind for t in project.mentions("cut @Mug/top off")] == ['PART'])
    project.choose_part(bpy.context, cube, "top")
    import bmesh
    chosen = [v for v in bmesh.from_edit_mesh(cube.data).verts if v.select]
    check("and chosen again", len(chosen) == 4 and all(v.co.z > 0 for v in chosen))
    stages.set_mode('OBJECT')


def the_skills():
    known = skills.known()
    check("there are skills", {"modeling", "sculpting", "animating", "materials", "lighting", "printing"} <= set(known), list(known))
    for key, skill in known.items():
        check("skill {:s} is complete and short".format(key), skill.use and skill.words and 300 < len(skill.text) < 3000, len(skill.text))

    def fits(text, stage='MODEL', given=("x",)):
        return [skill.key for skill in skills.choose(text, stage, given)]
    for text, stage, wanted in (
            ("make a simple wooden chair", 'MODEL', "indoors"), ("make a mug with a round handle", 'MODEL', "modeling"), ("make the ball bounce twice", 'MODEL', "animating"),
            ("shape this into a friendly face", 'SCULPT', "sculpting"), ("paint it like old copper", 'PAINT', "materials"),
            ("make this drum rusty and dirty", 'MODEL', "textures"), ("use my textures for it", 'PAINT', "textures"),
            ("bake it for a game", 'MODEL', "textures"), ("make it of gold", 'MODEL', "materials"),
            ("light it like a rainy evening", 'LIGHT', "lighting"), ("I want to 3d print this", 'MODEL', "printing"),
            ("move it to the door", 'ANIMATE', "animating")):
        check("{!r} gets {:s}".format(text, wanted), fits(text, stage)[:1] == [wanted], fits(text, stage))
    check("a logo on a bottle brings the guide for labels along", "textures" in fits("put our logo on the bottle"), fits("put our logo on the bottle"))
    check("the general guide for building comes with a chair", "modeling" in fits("make a simple wooden chair"), fits("make a simple wooden chair"))
    long = "Make a short film of a woman in a small room who walks to a chair, sits down, smiles and says: Good evening."
    check("a request of many trades gets a guide for each", set(fits(long)) == {"animating", "indoors", "directing"}, fits(long))
    check("and is told of the others", set(skills.besides(long, 'MODEL')) >= {"people", "closeups", "sound"}, skills.besides(long, 'MODEL'))
    check("a small one is told of none", not skills.besides("make this drum rusty and dirty", 'MODEL'), skills.besides("make this drum rusty and dirty", 'MODEL'))
    check("moving a thing is no film", "animating" not in fits("move the chair a little to the left"), fits("move the chair a little to the left"))
    check("a car is not in care", fits("take care of it") == [], fits("take care of it"))
    check("a plain yes gets nothing new", fits("yes") == [])
    check("the first request gets its stage's", fits("hello", 'SCULPT', ()) == ["sculpting"])
    check("a guide is sent once", "modeling" not in fits("build a table", given=("modeling",)))
    text, _image, failed = tools.run("read_skill", {"skill": "lighting"})
    check("tool read_skill", not failed and "Key:" in text, text[:80])
    every = " ".join(skill.text for skill in known.values())
    for tool in ("add_object", "place", "create_surface", "add_modifier", "check_scene", "set_material", "edit_nodes", "set_lighting", "use_textures", "weather", "add_label", "bake_textures"):
        check("the skills use tools that exist: " + tool, tool in every and tool in tools._BY_NAME)


for function in (the_folder, new_names, bringing_in, pointing, parts, the_skills):
    common.section(function)
state.data["project_folder"] = ""
shutil.rmtree(BASE, ignore_errors=True)
common.finish()
