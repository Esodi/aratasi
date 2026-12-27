"""
The studio, third part: the workshop, files, the classic layout, the assistant's questions,
and whether the words can be read. Needs ``run.ps1 ... -Window``.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

from common import check
from studio_driver import OUT, click, close, has, in_view, io, key, run, shot, until, window, write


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
    window().workspace = bpy.data.workspaces["Studio"]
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
    yield from close()

    # What it is doing shows while it works, and that it has finished.
    from ui_aratasi import progress
    from ui_aratasi.assistant import agent, providers

    class Slow:
        sees_images = False
        turns = [("get_scene", {}), ("add_object", {"shape": "BOX", "name": "Slow"}),
                 ("run_command", {"command": "anim.keyframe_insert"}), None]

        def add_user(self, text):
            pass

        def add_results(self, results):
            pass

        def step(self):
            import time
            time.sleep(0.9)
            turn = self.turns.pop(0)
            if turn is None:
                return providers.Reply("All done.")
            return providers.Reply("", [providers.Call("c{:d}".format(len(self.turns)), *turn)], "tools")

    working = assistant._session["value"] = agent.Session(Slow())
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
    check("and the end is said", seen[-1] in {"Finished", "Stopped"}, seen)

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
