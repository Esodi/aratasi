"""
The studio, third part: the workshop, files, the classic layout, the assistant's questions,
and whether the words can be read. Needs ``run.ps1 ... -Window``.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from common import check
from studio_driver import (
    OUT, center, click, close, drag, event, has, in_view, io, key, region, run, shot, until, window, write)


class Call:
    id = "call-1"
    name = "run_script"


class Question:
    """Stands in for a conversation that has reached a question."""
    status = "approval"
    busy = True
    held = False
    steps = 2
    script_opened = ""
    cut_off = False
    pending = [Call()]
    question = {}
    log = [("you", "Make forty boxes"), ("assistant", "I will write a small script for that."), ("action", "Looked at the scene")]
    question_text = "It wants to run a script.", "\n".join("print('line {:d}')".format(i) for i in range(60)) + "\n    last_line()"
    answers = []

    def approve(self, allowed, call_id=None):
        self.answers.append((allowed, call_id))
        self.pending = []
        self.status = "idle"
        self.busy = False

    def stop(self):
        pass

    def may_take_back(self):
        return False

    may_bring_back = may_take_back

    def tick(self):
        return False

    def _remove_script_text(self):
        pass


def in_the_scene():
    from ui_aratasi.studio import shell
    return shell.place() == 'SCENE' and not shell._place["changing"] and window().screen.show_fullscreen


def words_width():
    """How wide the studio's own font draws a word now. Fonts are unloaded when a file is read."""
    import blf
    from ui_aratasi.studio import paint
    font = paint._fonts.get(False, 0)
    blf.size(font, 16)
    return blf.dimensions(font, "Things")[0]


def steps():
    from ui_aratasi import assistant, state
    from ui_aratasi.studio import home, look, parts, shell, talk

    for name, palette in (("day", look.DAY), ("night", look.NIGHT)):
        state.data["studio_look"] = name.upper()
        for ink, paper in (("ink", "paper"), ("ink", "well"), ("ink", "hover"), ("ink", "tint"), ("quiet", "paper"), ("quiet", "well"),
                           ("on_accent", "accent"), ("on_accent", "accent_hover"), ("bad", "paper"), ("warn", "paper"), ("paper", "ink"),
                           ("ink", "backdrop"), ("quiet", "backdrop"), ("quiet", "hover")):
            ratio = look.contrast(ink, paper)
            check("{:s}: {:s} on {:s} can be read".format(name, ink, paper), ratio >= 4.5, round(ratio, 2))
        check("{:s}: marks stand out".format(name), look.contrast("accent", "paper") >= 3)
    state.data["studio_look"] = 'DAY'

    yield from click("home.FURNITURE")
    yield 0.6
    check("a project starts with its guide", has("guide.do"))
    yield from click("guide.do")
    yield 0.8
    check("the guide makes the chair", bpy.data.objects.get("Chair") is not None)
    shot("place_guide")
    yield from click("guide.do")
    yield 0.4
    yield from click("guide.close")
    check("the guide can be put away", not has("guide.do"))

    # Every editor of the workshop, and back.
    for kind, word, _icon, _tip in parts._EDITORS:
        yield from click("menu")
        yield 0.15
        yield from click("menu.workshop")
        yield 0.15
        yield from click("workshop." + kind)
        yield from until(lambda: shell.place() == 'WORKSHOP')
        yield 0.3
        area = window().screen.areas[0]
        check("{:s} fills the window".format(word), area.ui_type == kind, area.ui_type)
        shot("editor_" + word.replace(" ", "_").lower())
        if kind == "ShaderNodeTree":
            check("there is a material to work on", bpy.context.view_layer.objects.active.active_material is not None)
        bpy.ops.aratasi.studio_back()
        yield from until(in_the_scene)
        yield 0.15
        check("back from {:s}".format(word), shell.place() == 'SCENE' and window().screen.show_fullscreen and has("bench"),
              (shell.place(), window().screen.show_fullscreen))

    # Every setting.
    shell.open_settings()
    yield 0.7
    kinds = sorted(a.type for a in window().screen.areas)
    check("the full settings open beside the view", kinds == ['PROPERTIES', 'VIEW_3D'], kinds)
    check("with a way back", has("back"))
    shot("place_settings")
    yield from click("back")
    yield from until(in_the_scene)
    yield 0.2
    check("back to the scene", window().screen.show_fullscreen and shell.place() == 'SCENE')

    # The classic layout.
    parts.classic(None)
    yield 0.8
    check("the classic layout has many panes", len(window().screen.areas) > 2 and not window().screen.show_fullscreen)
    check("it is the usual first one", window().workspace.name == "Layout", window().workspace.name)
    shot("place_classic")
    window().workspace = bpy.data.workspaces["With AI Studio"]
    yield from until(in_the_scene, 6)
    yield 0.2
    check("choosing the studio's tab leads back", state.is_simple() and in_the_scene())
    parts.classic(None)
    yield 0.6
    bpy.ops.aratasi.interface_set(mode='SIMPLE')
    yield from until(in_the_scene, 6)
    yield 0.2
    check("and leads back to the studio", window().screen.show_fullscreen and shell.enabled())

    # Files.
    path = os.path.join(OUT, "studio_test.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    yield 0.3
    bpy.ops.wm.open_mainfile(filepath=path)
    yield 1.2
    check("a saved project opens in the scene", window().screen.show_fullscreen and not home.shown() and has("bench.box"))
    check("its words can be seen", words_width() > 20, words_width())
    check("with what was in it", bpy.data.objects.get("Chair") is not None)
    check("and its name", os.path.basename(bpy.data.filepath) == "studio_test.blend")
    bpy.ops.wm.read_homefile(use_factory_startup=True, app_template="")
    yield 1.2
    check("the words are there in a new project too", words_width() > 20, words_width())
    check("a new project starts at home", home.shown() and window().screen.show_fullscreen)
    shot("place_home")
    yield from click("home.empty")
    yield 0.5

    # Leaving the full window by accident.
    with in_view():
        bpy.ops.screen.screen_full_area(use_hide_panels=True)
    yield from until(lambda: window().screen.show_fullscreen, 5)
    check("the window finds its way back", window().screen.show_fullscreen)
    yield 0.4

    # Home, with work that is not saved: nothing may be replaced without a question.
    recent = os.path.join(bpy.utils.user_resource('CONFIG', create=True), "recent-files.txt")
    other = os.path.join(OUT, "other.blend")
    bpy.ops.wm.save_as_mainfile(filepath=other, copy=True)
    with open(recent, "w", encoding="utf-8") as handle:
        handle.write(other + "\n")
    bpy.context.preferences.view.use_save_prompt = True
    bpy.ops.mesh.primitive_cube_add()
    bpy.context.object.name = "Unsaved"
    bpy.ops.ed.undo_push(message="Unsaved")
    yield 0.3
    for control in ("home.file0", "home.empty"):
        home.show()
        yield 0.5
        check("home has a way back to the scene", has("home.back"))
        yield from click(control)
        yield 1.0
        shot("place_ask_" + control.replace(".", "_"))
        check("asks before it replaces unsaved work: " + control, "Unsaved" in bpy.data.objects and home.shown())
        yield from key('ESC')
        yield 0.4
        check("and leaves it after No", "Unsaved" in bpy.data.objects)
    yield from click("home.back")
    yield 0.3
    check("back in the scene", not home.shown() and "Unsaved" in bpy.data.objects)
    bpy.context.preferences.view.use_save_prompt = False
    home.show()
    yield 0.4
    yield from click("home.empty")
    yield from until(lambda: "Unsaved" not in bpy.data.objects, 6)
    yield from until(lambda: in_the_scene() and not home.shown() and has("bench.box"), 6)
    check("Empty scene is a new, empty one", not home.shown() and not bpy.data.filepath and
          not [o for o in bpy.data.objects if o.type == 'MESH'], [o.name for o in bpy.data.objects])

    # Words that are typed are kept while the assistant is not set up.
    yield from click("talk.prompt")
    yield from write("a red ball")
    yield 0.1
    yield from key('RET')
    check("an unsent request is not lost", bpy.context.window_manager.aratasi_prompt == "a red ball",
          bpy.context.window_manager.aratasi_prompt)
    yield from click("talk.fix")
    yield 0.3
    check("set up is one click away", has("talk.where.ollama"))
    shot("place_setup")
    from ui_aratasi import state as kept
    from ui_aratasi.studio.ui import io as pointer
    before = kept.data["assistant_library"]
    pointer.scrolls["talk.setup"] = 1e5
    yield 0.3
    check("the rest of the settings are one press away", has("talk.more") and not has("talk.library"))
    yield from click("talk.more")
    pointer.scrolls["talk.setup"] = 1e5
    yield 0.4
    check("its last switches are within reach", has("talk.library") and has("talk.start"))
    shot("place_setup_end")
    yield from click("talk.library")
    yield 0.2
    check("the free libraries can be switched", kept.data["assistant_library"] != before)
    kept.put("assistant_library", before)
    yield from close()

    # What it is doing shows while it works, and that it has finished.
    from ui_aratasi import progress
    from ui_aratasi.assistant import agent, providers

    class Slow:
        sees_images = False
        turns = [("get_scene", {}), ("add_object", {"shape": "CUBE", "name": "Slow", "location": [0, 0, 1]}),
                 ("animate", {"name": "Slow", "poses": [{"frame": 1, "location": [0, 0, 1]}, {"frame": 24, "location": [0, 0, 3]}]}),
                 None]

        def add_user(self, text):
            pass

        def add_results(self, results):
            pass

        def step(self):
            import time
            time.sleep(0.9)
            turn = self.turns.pop(0)
            if turn is None:
                return providers.Reply("**All** done:\n* `Slow` goes *up*")
            return providers.Reply("", [providers.Call("c{:d}".format(len(self.turns)), *turn)], "tools")

    working = assistant._session["value"] = agent.Session(Slow())
    asks = state.data["assistant_ask_first"]
    state.data["assistant_ask_first"] = False
    working.ask("Make it move")
    assistant._start_timer()
    seen = []
    for index in range(80):
        yield 0.1
        now = progress.follow(working)
        if not seen or seen[-1] != now[1]:
            seen.append(now[1])
            shot("place_progress{:d}".format(len(seen)))
        if now[0] != "busy":
            break
    check("words follow the work", seen[:1] == ["Thinking"] and "Modeling" in seen and "Animating" in seen, seen)
    check("and the end is said", seen[-1] == "Finished", seen)
    state.data["assistant_ask_first"] = asks
    yield from until(lambda: window().screen.is_animation_playing, 4)
    check("what it animated is played at once", window().screen.is_animation_playing)
    yield 0.3
    from ui_aratasi.studio import parts, work
    spots = []
    for height in (1.0, 3.0):
        from bpy_extras import view3d_utils
        spots.append(view3d_utils.location_3d_to_region_2d(region(), work.view().region_3d, (0.0, 0.0, height)))
    left, bottom, width, height = parts.free_area(region().width, region().height)
    check("all of the movement is in view", all(
        at is not None and left < at.x < left + width and bottom < at.y < bottom + height for at in spots), spots)
    yield 0.4
    shot("place_played")
    yield from click("talk.play")
    yield 0.4
    check("and can be stopped where it is said", not window().screen.is_animation_playing)
    check("marks for bold and lists are not shown", talk._plain(working.log[-1][1]) == "All done:\n• Slow goes up",
          talk._plain(working.log[-1][1]))
    table = "Shots:\n| Shot | Frames | What |\n|---|:--:|---|\n| 1 | 1\u201345 | **The** ball |\n| 2 | 46\u201383 | a \\| b |\n\nDone"
    check("a table becomes a list", talk._plain(table) == "Shots:\nShot \u00b7 Frames \u00b7 What\n\u2022 1 \u00b7 1\u201345 \u00b7 The ball\n"
          "\u2022 2 \u00b7 46\u201383 \u00b7 a | b\n\nDone", talk._plain(table))
    check("a bar in a sentence is no table, and a line across is left out", talk._plain("a | b\n---\nc") == "a | b\nc", talk._plain("a | b\n---\nc"))
    check("sums and names stay as they are", talk._plain("2 * 3 * 4, my_long_name") == "2 * 3 * 4, my_long_name")

    # A long conversation can be scrolled: with a wheel, two fingers, and by its bar.
    working.log += [("assistant", "Line {:d} of a long story".format(index)) for index in range(60)]
    from ui_aratasi.studio import canvas
    canvas.redraw()
    yield 0.3

    def offset():
        return io().scrolls["talk"]
    x, y, w, h = io().zone("talk:bar").box
    middle = region().x + x - w * 0.5, region().y + y + h / 2
    end = offset()
    event('MOUSEMOVE', 'NOTHING', *middle)
    yield 0.1
    event('WHEELUPMOUSE', 'PRESS', *middle)
    yield 0.3
    check("a wheel scrolls it", 0 < offset() < end, (offset(), end))
    for focused in (False, True):
        if focused:
            yield from click("talk.prompt")
            event('MOUSEMOVE', 'NOTHING', *middle)
            yield 0.1
        before = offset()
        event('TRACKPADPAN', 'NOTHING', middle[0], middle[1] - 90)
        yield 0.3
        check("two fingers scroll it" + (" while typing" if focused else ""), offset() < before - 40, (offset(), before))
        event('MOUSEMOVE', 'NOTHING', *middle)
        yield 0.1
    yield from key('ESC')
    yield 0.2
    before = offset()
    bar = center("talk:bar")
    yield from drag(bar, (bar[0], bar[1] + 60))
    yield 0.2
    check("its bar can be pulled", offset() < before - 40, (offset(), before))

    # A script has to be read to its end before it can be allowed.
    question = Question()
    assistant._session["value"] = question
    io().scrolls.pop("question.code", None)
    from ui_aratasi.studio import canvas
    canvas.redraw()
    yield 0.3
    shot("place_question")
    check("the question is on screen", has("question.yes") and has("question.no"))
    check("a script cannot be allowed unread", io().zone("question.yes").click is None)
    io().zone("question.code").scroll(1000)
    canvas.redraw()
    yield 0.2
    canvas.redraw()
    yield 0.2
    check("after reading it can", io().zone("question.yes").click is not None)
    shown = talk._code_lines(question.question_text[1], 11.5, 200)
    check("nothing of the script is left out",
          "".join(line.strip() for line in shown).replace(" ", "") == question.question_text[1].replace("\n", "").replace(" ", ""))
    yield from click("question.no")
    check("the answer arrives", question.answers == [(False, "call-1")], question.answers)
    assistant._session["value"] = None


run(steps)
