"""Small helpers shared by the tests."""

import os
import sys
import traceback

import bpy

from ui_aratasi import state
from ui_aratasi.assistant import adapt

# Stand-in models have prepared answers and none for a question about their work. test_verify switches it on.
state.data["assistant_check"] = False
# Tests make plain shapes in plain colours. test_realism is about how real things look.
state.data["assistant_style"] = 'STYLISED'
adapt.WAITS[:] = [0.01] * 3  # A busy service is waited for, but not here.

failures = []
passed = []
# ARATASI_PART=1/3 runs the first third of the groups of a test, so that three can go on at the same time.
_part, _parts = (int(v) for v in os.environ.get("ARATASI_PART", "1/1").split("/"))
_groups = [0]

# Show progress as it happens: after a crash, buffered text would be lost.
sys.stdout.reconfigure(line_buffering=True)


def out_folder():
    return sys.argv[sys.argv.index("--") + 1] if "--" in sys.argv else bpy.app.tempdir


def check(name, condition, detail=""):
    if condition:
        passed.append(name)
        print("ok  ", name)
    else:
        failures.append(name)
        print("FAIL {:s} {!s}".format(name, detail))


def section(function):
    """Run one group of checks; a crash in it counts as a failure and the rest still run."""
    _groups[0] += 1
    if _groups[0] % _parts != _part % _parts:
        return
    print("--", function.__name__)
    try:
        function()
    except Exception:
        failures.append(function.__name__)
        print("FAIL {:s} raised\n{:s}".format(function.__name__, traceback.format_exc()))


def new_file():
    """The starting scene again, with a window to work in."""
    bpy.ops.wm.read_factory_settings()


def window():
    return bpy.context.window_manager.windows[0]


def finish():
    from ui_aratasi import hooks

    check("no errors recorded by the interface", not hooks.errors, hooks.errors[:3])
    print("\n{:d} checks passed, {:d} failed".format(len(passed), len(failures)))
    for name in failures:
        print("  failed:", name)
    sys.exit(1 if failures else 0)
