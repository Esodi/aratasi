"""
Walk through every screen in a real window and save a picture of each.
Needs ``run.ps1 ... -Window``. Read the pictures: a pass only means nothing raised.
"""

import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check

from ui_aratasi import assistant, doctor, guide, hooks, stages, state
from ui_aratasi.assistant import agent, checkpoints, providers

OUT = common.out_folder()
# These are the plain screens, used where the studio cannot be. The studio has tests of its own.
state.data["studio"] = False
prefs = bpy.context.preferences
prefs.use_preferences_save = False
prefs.view.use_save_prompt = False
# Factory settings leave online access off; nothing here needs it.


def window():
    return bpy.context.window_manager.windows[0]


def shot(name, win=None):
    win = win or window()
    with bpy.context.temp_override(window=win, screen=win.screen):
        bpy.ops.screen.screenshot(filepath=os.path.join(OUT, name + ".png"))
    print("SHOT", name)


def in_view(run):
    with bpy.context.temp_override(**stages.view3d_override(window())):
        return run()


def event(kind, value='PRESS', x=None, y=None):
    win = window()
    win.event_simulate(type=kind, value=value, x=win.width // 2 if x is None else x,
                       y=win.height // 2 if y is None else y)


def close_popup():
    event('ESC', 'PRESS')
    yield 0.2
    event('ESC', 'RELEASE')
    yield 0.6


def middle():
    event('MOUSEMOVE', 'NOTHING')
    yield 0.3


def go(stage):
    yield from middle()
    in_view(lambda: bpy.ops.aratasi.stage(stage=stage))
    yield 1.5
    check("stage " + stage, window().workspace.get("aratasi_stage") == stage, window().workspace.name)


def tour():
    yield 3.5
    shot("01_first_run")
    yield from close_popup()
    check("new file opens on Model", window().workspace.get("aratasi_stage") == 'MODEL', window().workspace.name)
    shot("02_new_file")

    # The welcome screen replaces the first run questions once settings have been saved
    # (into the test's own folder).
    state.put("first_run_done", True)
    bpy.ops.wm.save_userpref()
    yield from middle()
    with bpy.context.temp_override(window=window()):
        bpy.ops.wm.splash('INVOKE_DEFAULT')
    yield 1.0
    shot("03_welcome_screen")
    yield from close_popup()

    yield from middle()
    in_view(lambda: bpy.ops.aratasi.setup('INVOKE_DEFAULT'))
    yield 1.0
    shot("30_set_up_again")
    yield from close_popup()

    for index in range(3):
        in_view(lambda: bpy.ops.aratasi.guide_do(index=index))
        yield 0.6
    yield 2.5
    shot("04_model_chair")
    in_view(lambda: bpy.ops.object.mode_set(mode='EDIT'))
    yield 1.0
    shot("23_edit_points")
    in_view(lambda: bpy.ops.object.mode_set(mode='OBJECT'))
    yield 0.5

    in_view(lambda: bpy.ops.wm.call_menu(name="ARATASI_MT_app"))
    yield 1.0
    shot("05_app_menu")
    yield from close_popup()
    in_view(lambda: bpy.ops.wm.call_menu(name="ARATASI_MT_materials"))
    yield 1.0
    shot("06_materials_menu")
    yield from close_popup()

    yield from go('SCULPT')
    shot("07_sculpt_question")
    yield from close_popup()
    shot("08_sculpt_before_detail")
    in_view(lambda: bpy.ops.aratasi.sculpt_detail('EXEC_DEFAULT', action='ADD'))
    yield 1.5
    shot("09_sculpt")

    yield from go('PAINT')
    shot("10_paint_question")
    yield from close_popup()
    in_view(lambda: bpy.ops.aratasi.paint_setup('EXEC_DEFAULT', size='1024'))
    yield 2.0
    shot("11_paint")

    yield from go('ANIMATE')
    state.put("project", 'ANIMATION')
    guide._ticked.clear()
    for index in range(3):
        in_view(lambda: bpy.ops.aratasi.guide_do(index=index))
        yield 0.5
    yield 1.0
    shot("12_animate")

    state.put("project", 'FURNITURE')
    yield from go('LIGHT')
    in_view(lambda: bpy.ops.aratasi.light_preset(preset='WINDOW'))
    yield 4.0
    shot("13_light")

    yield from go('RENDER')
    yield 3.0
    area = stages.view3d_area(window().screen)
    check("render looks through the camera", area.spaces.active.region_3d.view_perspective == 'CAMERA')
    shot("14_render_stage")

    yield from go('MODEL')
    state.put("guide", False)
    # A lamp inside something: the health bar has to say so.
    lamp = bpy.data.objects.new("Lamp", bpy.data.lights.new("Lamp", 'POINT'))
    window().scene.collection.objects.link(lamp)
    chair = window().scene.objects.get("Chair")
    if chair is not None:
        lamp.location = chair.location.x, chair.location.y, 0.45
    yield 4.5
    check("health check sees the lamp", any(i.key.startswith("inside") for i in doctor.issues),
          [i.key for i in doctor.issues])
    shot("15_health_bar")
    bpy.data.objects.remove(lamp)

    state.put("assistant_enabled", True)
    yield 1.0
    shot("16_assistant_off_line")
    session = agent.Session(providers.Ollama("llama3.2:latest", "s", []))
    session.log = [
        ("you", "Make the chair red and give it a soft evening light."),
        ("action", "Looking at the scene"),
        ("action", "Choosing a material for Chair"),
        ("assistant", "I gave the chair a red paint finish and switched to the evening setup."),
        ("you", "Add a row of five of them."),
        ("error", "unknown object"),
    ]
    session.status = "approval"
    session.pending = [providers.Call("1", "run_python", {
        "why": "Copy the chair five times in a row.",
        "code": "import bpy\nchair = bpy.data.objects['Chair']\nfor i in range(1, 6):\n"
                "    copy = chair.copy()\n    copy.location.x += i * 0.6  # Far enough apart not to touch.\n"
                "    bpy.context.collection.objects.link(copy)\n"})]
    session.question = session.pending[0].input
    assistant._session["value"] = session
    state.redraw()
    yield 1.5
    shot("17_assistant")
    session.pending[0].input["code"] += "".join("print({:d})\n".format(i) for i in range(60))
    state.redraw()
    yield 1.5
    shot("25_long_script")

    manager = bpy.context.window_manager
    area = next(a for a in window().screen.areas if a.type == 'PROPERTIES')
    with bpy.context.temp_override(window=window(), area=area):
        bpy.ops.aratasi.assistant_show_code()
    yield 2.0
    text = bpy.data.texts.get(session.script_text)
    check("the whole script opens to be read",
          len(manager.windows) == 2 and session.script_opened == "1" and text is not None and
          text.as_string() == agent.SCRIPT_HEADER + session.question["code"])
    if len(manager.windows) == 2:
        shot("26_whole_script", manager.windows[1])
        with bpy.context.temp_override(window=manager.windows[1]):
            bpy.ops.wm.window_close()
    state.redraw()
    yield 1.5
    shot("27_allowed_after_reading")
    assistant.reset()
    check("the script copy is gone afterwards", not bpy.data.texts)
    state.put("assistant_enabled", False)

    in_view(lambda: bpy.ops.aratasi.focus())
    yield 1.5
    shot("18_focus")
    in_view(lambda: bpy.ops.screen.screen_full_area(use_hide_panels=True))  # What Ctrl Alt Space does.
    yield 1.5
    check("focus view can be left", window().screen.show_statusbar and not window().screen.show_fullscreen)

    in_view(lambda: bpy.ops.aratasi.interface_set(mode='FULL'))
    yield 1.5
    shot("19_every_control")
    in_view(lambda: bpy.ops.aratasi.interface_set(mode='SIMPLE'))
    yield 1.5
    shot("20_back")

    # A file that was saved with another tab showing, as files from elsewhere are.
    path = os.path.join(OUT, "elsewhere.blend")
    for name in os.listdir(OUT):
        if name.startswith("elsewhere (before assistant)"):
            os.remove(os.path.join(OUT, name))
    area = next(a for a in window().screen.areas if a.type == 'PROPERTIES')
    area.spaces.active.context = 'OBJECT'
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    yield 2.0
    area = next(a for a in window().screen.areas if a.type == 'PROPERTIES')
    check("an opened file shows the aratasi column", area.spaces.active.context == 'TOOL', area.spaces.active.context)
    shot("22_opened_file")

    copy = checkpoints.save()
    yield from middle()
    in_view(lambda: bpy.ops.wm.call_menu(name="ARATASI_MT_assistant_checkpoints"))
    yield 1.0
    shot("28_earlier_copies")
    yield from close_popup()
    with bpy.context.temp_override(window=window()):
        bpy.ops.aratasi.assistant_restore('EXEC_DEFAULT', filepath=copy)
    yield 2.0
    check("an earlier copy opens in the window, beside the file it came from",
          os.path.normpath(bpy.data.filepath) == os.path.normpath(os.path.join(OUT, "elsewhere (before assistant).blend")),
          bpy.data.filepath)
    shot("29_restored")

    window().scene.render.resolution_x = 640
    window().scene.render.resolution_y = 360
    yield from middle()
    in_view(lambda: bpy.ops.aratasi.render('EXEC_DEFAULT'))
    yield 1.0
    with bpy.context.temp_override(window=window()):
        bpy.ops.render.view_show('INVOKE_DEFAULT')
    yield 3.0
    windows = bpy.context.window_manager.windows
    check("the picture opens in its own window", len(windows) > 1, len(windows))
    with bpy.context.temp_override(window=windows[-1]):
        bpy.ops.screen.screenshot(filepath=os.path.join(OUT, "21_rendered.png"))
    print("SHOT 21_rendered")

    # A template brings its own screens: they are left as they are.
    bpy.ops.wm.read_homefile(app_template="2D_Animation")
    yield 3.0
    area = next(a for a in window().screen.areas if a.type == 'PROPERTIES')
    with bpy.context.temp_override(window=window(), area=area):
        check("a template keeps its own tool settings", not state.column_fits(bpy.context))
    shot("24_template_2d")


steps = tour()


def finish():
    check("no errors recorded by the interface", not hooks.errors, hooks.errors[:3])
    print("\n{:d} checks passed, {:d} failed".format(len(common.passed), len(common.failures)))
    for name in common.failures:
        print("  failed:", name)
    bpy.ops.wm.quit_blender()


def tick():
    try:
        return next(steps)
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
        common.failures.append("tour")
    finish()
    return None


bpy.app.timers.register(tick, first_interval=1.0, persistent=True)
