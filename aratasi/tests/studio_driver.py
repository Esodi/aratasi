"""
Uses the studio the way a person does: with the pointer and the keyboard, finding
controls by the names their code gives them.

A test is a generator that yields how long to wait, in seconds::

    def steps():
        yield from click("home.empty")
        yield from click("bench.box")
        check("a box was added", ...)

    run(steps)
"""

import os
import traceback

import bpy

import common

OUT = common.out_folder()

prefs = bpy.context.preferences
prefs.use_preferences_save = False
prefs.view.use_save_prompt = False


def window():
    return next(w for w in bpy.context.window_manager.windows if w.parent is None)


def io():
    from ui_aratasi.studio.ui import io as found
    return found


def region():
    from ui_aratasi.studio import shell
    return next(r for r in shell.view_area(window()).regions if r.type == 'WINDOW')


def in_view():
    from ui_aratasi.studio import shell
    return bpy.context.temp_override(**shell.override(window()))


def shot(name):
    with bpy.context.temp_override(window=window(), screen=window().screen):
        bpy.ops.screen.screenshot(filepath=os.path.join(OUT, name + ".png"))
    print("SHOT", name)


def event(kind, value, x, y, **options):
    window().event_simulate(type=kind, value=value, x=int(x), y=int(y), **options)


def has(control):
    return io().zone(control) is not None


def names():
    return [zone.id for zone in io().zones]


def center(control):
    """Where a control is, in window coordinates."""
    zone = io().zone(control)
    if zone is None:
        raise KeyError("no control named {:s} on screen, there are: {:s}".format(control, ", ".join(names())))
    x, y, w, h = zone.box
    return region().x + x + w / 2, region().y + y + h / 2


def point(obj):
    """Where an object's centre is on screen, in window coordinates."""
    from bpy_extras import view3d_utils
    from ui_aratasi.studio import work
    low, high = work.world_bounds(obj)
    at = view3d_utils.location_3d_to_region_2d(region(), work.view().region_3d, (low + high) / 2)
    return region().x + at.x, region().y + at.y


def click_at(x, y, **options):
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.08
    event('LEFTMOUSE', 'PRESS', x, y, **options)
    yield 0.06
    event('LEFTMOUSE', 'RELEASE', x, y, **options)
    yield 0.25


def click(control):
    yield from click_at(*center(control))


def drag(start, end, steps=5, *, hold=False, **options):
    event('MOUSEMOVE', 'NOTHING', *start)
    yield 0.08
    event('LEFTMOUSE', 'PRESS', *start, **options)
    yield 0.06
    for index in range(1, steps + 1):
        event('MOUSEMOVE', 'NOTHING', *(a + (b - a) * index / steps for a, b in zip(start, end)), **options)
        yield 0.05
    if not hold:
        event('LEFTMOUSE', 'RELEASE', *end, **options)
        yield 0.3


_KEYS = {
    "@": 'TWO', " ": 'SPACE', ".": 'PERIOD', ",": 'COMMA', "0": 'ZERO', "1": 'ONE', "2": 'TWO', "3": 'THREE', "4": 'FOUR', "5": 'FIVE',
    "6": 'SIX', "7": 'SEVEN', "8": 'EIGHT', "9": 'NINE'}


def key(kind, **options):
    x, y = region().x + region().width * 0.45, region().y + region().height * 0.8
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.05
    event(kind, 'PRESS', x, y, **options)
    yield 0.05
    event(kind, 'RELEASE', x, y, **options)
    yield 0.2


def write(text):
    """Type into the field that has the focus."""
    x, y = region().x + region().width * 0.45, region().y + region().height * 0.8
    for letter in text:
        kind = _KEYS.get(letter, letter.upper())
        event(kind, 'PRESS', x, y, unicode=letter)
        yield 0.02
        event(kind, 'RELEASE', x, y)
        yield 0.02


def close():
    """Close an open sheet."""
    from ui_aratasi.studio import canvas
    io().close()
    canvas.redraw()
    yield 0.15


def until(condition, seconds=10.0):
    waited = 0.0
    while not condition() and waited < seconds:
        waited += 0.1
        yield 0.1


def run(steps):
    """Run ``steps`` once the studio is there, then report and close the program."""
    from ui_aratasi import state
    state.data["interface_chosen"] = True  # The page that asks for it has its own test.
    running = steps()
    rounds = [0]

    def tick():
        # On a busy computer the pause may be over before the program has even seen the click. So it also goes round a few times.
        if rounds[0] > 0:
            rounds[0] -= 1
            return 0.0
        rounds[0] = 3
        try:
            pause = next(running)
            return 0.1 if pause is None else pause
        except StopIteration:
            pass
        except Exception:
            common.failures.append(steps.__name__)
            # Not printed as a traceback twice: run.ps1 looks for the word.
            print("FAIL the steps stopped\n" + traceback.format_exc())
            try:
                shot("failed")
            except Exception:
                pass
        try:
            common.finish()
        except SystemExit as ex:
            import sys
            sys.stdout.flush()
            os._exit(ex.code or 0)
        return None

    bpy.app.timers.register(tick, first_interval=1.6, persistent=True)
