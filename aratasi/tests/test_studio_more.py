"""
The studio, fourth part: the right button, names, the guide's own steps, a film and stopping it.
Runs in a small window, so that a crowded screen is tested too:
``run.ps1 ... -Window -Width 1100 -Height 700``.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from common import check
from studio_driver import OUT, click, close, event, has, io, key, names, point, region, run, shot, until, window, write


def right_click(x, y):
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.08
    event('RIGHTMOUSE', 'PRESS', x, y)
    yield 0.06
    event('RIGHTMOUSE', 'RELEASE', x, y)
    yield 0.25


def outside():
    """Controls that reach out of the window."""
    wide, high = region().width, region().height
    skip = {"away", "picture.away"}
    return [(z.id, [round(v) for v in z.box]) for z in io().zones if z.id not in skip and (
        z.box[0] < -1 or z.box[1] < -1 or z.box[0] + z.box[2] > wide + 1 or z.box[1] + z.box[3] > high + 1)]


def crossing():
    """Pairs of the fixed parts that cover each other."""
    boxes = [(z.id, z.box) for z in io().zones if z.id in {
        "stages", "bench", "strip", "header", "objects", "project", "view", "talk", "film", "guide", "take", "assistant.open", "invite"}]
    found = []
    for index, (one, a) in enumerate(boxes):
        for two, b in boxes[index + 1:]:
            if one == two or {one, two} == {"strip", "film"}:  # A panel and its own scrolling list share a name.
                continue
            if a[0] < b[0] + b[2] - 1 and b[0] < a[0] + a[2] - 1 and a[1] < b[1] + b[3] - 1 and b[1] < a[1] + a[3] - 1:
                found.append((one, two))
    return found


def fits(where):
    check(where + ": everything is inside the window", not outside(), outside())
    check(where + ": nothing covers something else", not crossing(), crossing())


def steps():
    from ui_aratasi.studio import finish, shell, work

    fits("home")
    shot("small_home")
    yield from click("home.CHARACTER")
    yield 0.6
    yield from click("guide.do")
    yield 0.8
    check("the guide makes a head", bpy.data.objects.get("Head") is not None)
    check("it stands on the floor", work.world_bounds(bpy.data.objects["Head"])[0].z > -1e-3)
    fits("guide")
    yield from click("guide.how")
    yield 0.2
    shot("small_how")
    yield from click("guide.do")
    yield 0.8
    check("its next step opens Sculpt in the studio", shell.stage() == 'SCULPT' and bpy.context.mode == 'SCULPT' and
          shell.is_studio(window().workspace), (shell.stage(), bpy.context.mode, window().workspace.name))
    fits("sculpt")
    shot("small_sculpt")
    x, y = region().x + region().width * 0.4, region().y + region().height * 0.8
    yield from right_click(x, y)
    check("the right button has the brush", has("here.size") and has("here.strength"))
    yield from close()
    yield from click("guide.close")

    for stage in ("PAINT", "LIGHT", "ANIMATE", "MODEL"):
        yield from click("stage." + stage)
        yield 0.6
        fits(stage.lower())
        shot("small_" + stage.lower())

    head = bpy.data.objects["Head"]
    yield from right_click(*point(head))
    check("the right button offers what can be done", has("here.copy") and has("here.sculpt"), names())
    from ui_aratasi.studio import paint
    check("a short name is not cut", paint.fit("Head", 17, True, 196) == "Head")
    shot("small_right")
    yield from click("here.hide")
    check("a thing can be hidden", head.hide_get())
    yield from right_click(*point(head))
    check("beside things it offers other actions", has("here.show") and not has("here.copy"), names())
    yield from click("here.show")
    check("and shown again", not head.hide_get())
    yield from right_click(*point(head))
    yield from click("here.shape")
    yield 0.5
    check("reshape from there", bpy.context.mode == 'EDIT_MESH')
    fits("reshape")
    yield from right_click(x, y)
    yield from click("here.all")
    check("choosing every point from there", all(v.select for v in head.data.vertices) or
          head.data.total_vert_sel == len(head.data.vertices))
    yield from right_click(x, y)
    yield from click("here.done")
    yield 0.5

    # Names.
    yield from click("card.name")
    yield from write("bust")
    yield from key('RET')
    check("a click on the name renames it", head.name == "bust", head.name)

    # A film, beside its project.
    path = os.path.join(OUT, "more.blend")
    for old in (name for name in os.listdir(OUT) if name.startswith("more") and name.endswith(".mp4")):
        os.remove(os.path.join(OUT, old))
    bpy.ops.wm.save_as_mainfile(filepath=path)
    yield from click("stage.RENDER")
    yield 1.0
    fits("finish")
    shot("small_finish")
    scene = bpy.context.scene
    scene.frame_end = 4
    before = scene.render.filepath, scene.render.engine, scene.render.image_settings.file_format
    yield from click("quality.DRAFT")
    yield from click("bench.film")
    yield from until(lambda: not finish.busy(), 60)
    yield 0.5
    film = finish._job["path"]
    check("a film is made beside the project", os.path.dirname(film) == OUT.rstrip("\\/") or
          os.path.samefile(os.path.dirname(film), OUT), film)
    check("it is a film", os.path.isfile(film) and os.path.getsize(film) > 1000)
    check("the settings of the project are as before",
          (scene.render.filepath, scene.render.engine, scene.render.image_settings.file_format) == before,
          (scene.render.filepath, scene.render.engine, scene.render.image_settings.file_format))
    shot("small_film")
    yield from click("picture.close")

    # A film is made from a copy, apart from the window. The tall shape in Draft has an odd height, which a film cannot.
    from ui_aratasi.studio import film_job
    scene.frame_end = 48
    yield from click("shape.TALL")
    yield 0.5
    shape = scene.render.resolution_x, scene.render.resolution_y
    yield from click("bench.film")
    yield from until(lambda: finish.busy() and has("picture.hide"), 20)  # The sheet is drawn a moment after the press.
    for _ in range(3):  # A click is lost if the pointer is moved by hand meanwhile.
        if io().open is None:
            break
        yield from click("picture.hide")
        yield 0.3
    check("the sheet can be put away", io().open is None and finish.busy(), (io().open, finish.busy(), has("picture.hide")))
    yield from click("stage.MODEL")
    yield 0.3
    check("the work goes on meanwhile", shell.stage() == 'MODEL' and finish.busy(), shell.stage())
    yield from click("stage.RENDER")
    yield 0.5
    yield from until(lambda: finish._job["made"][0] >= 2 or not finish.busy(), 120)
    yield from click("picture.small")
    yield 0.5
    yield from click("picture.stop")
    yield 0.5
    stopped = finish._job["stopped"]
    made, total = film_job.progress(stopped) if stopped else (0, 0)
    check("stopped part way, with its pictures kept", not finish.busy() and 2 <= made < total == 48, (made, total, finish._job["note"]))
    shot("small_stopped_film")
    yield from click("picture.close")
    check("it is offered again", has("bench.resume"))
    fits("unfinished film")
    yield from click("bench.resume")
    yield 0.5
    yield from click("picture.continue")
    yield from until(lambda: not finish.busy(), 180)
    yield 0.5
    tall = finish._job["path"]
    check("continued, a tall film in Draft is made", os.path.isfile(tall) and os.path.getsize(tall) > 1000 and tall != film,
          (tall, finish._job["note"]))
    check("its folder is cleared away", not os.path.exists(stopped) and not film_job.unfinished(again=True))
    check("the shape is as before", (scene.render.resolution_x, scene.render.resolution_y) == shape,
          (scene.render.resolution_x, scene.render.resolution_y))
    check("the film has all pictures", bpy.data.movieclips.load(tall, check_existing=False).frame_duration == 48)
    if finish.io.open == "picture":
        yield from until(lambda: has("picture.close"), 10)  # Drawn a moment after the film is there.
        yield from click("picture.close")

    # Stopping a picture. Esc is read from a real keyboard only, so a test cannot press it: check what follows.
    display = bpy.context.preferences.view.render_display_type
    finish._job.update(kind='PICTURE', display=display, ended="")
    io().open = "picture"
    finish._cancelled()
    finish._finish()
    yield 0.3
    check("after Esc it says that it stopped", not finish.busy() and "Stopped" in work.said["text"], work.said)
    check("and the sheet is gone", io().open is None)
    fits("after stopping")

    # Earlier conversations and notes, from the column of the assistant.
    from ui_aratasi import assistant
    from ui_aratasi.assistant import agent, journal, providers
    journal.forget_all()
    old = agent.Session(providers.Anthropic("test-key", "claude-opus-5-6", "", []))
    old.log.append(("you", "build a bench by the lake"))
    old.desk.title, old.status = "build a bench by the lake", "thinking"  # As one cut off at its work.
    journal.keep(old)
    journal.add_note("Likes warm evening light", 'PERSON')
    if not has("talk.close"):
        yield from click("assistant.open")
        yield 0.6
    yield 0.3
    check("earlier conversations are offered", has("talk.history"), names())
    fits("with earlier conversations")
    yield from click("talk.history")
    yield 0.6
    shot("small_history")
    yield from key('ESC')
    yield 0.4
    bpy.ops.aratasi.assistant_resume(key=old.id)
    yield 0.6
    check("one is taken up", assistant.session() is not None and assistant.session().id == old.id)
    check("a cut off one offers to go on", has("talk.go_on"), names())
    fits("conversation taken up")
    shot("small_resumed")
    assistant.reset_all()
    journal.forget_all()

run(steps)
