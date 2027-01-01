# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Does the assistant get better? The same ten plain requests, each in an empty scene, and the picture a person would get of the result.

    aratasi --background --factory-startup --online-mode --python ten_requests.py -- OUTPUT_FOLDER NUMBER [MODEL] [SECONDS] [STYLE]

NUMBER is 1 to 10. Every request is one start of the program, so that none can disturb the next. It works through Claude Code, signed in
by whoever runs it, and uses their limits. For each request it leaves a picture, the scene, what was said and done, and a line of numbers.
None of the requests says "realistic": that is the point.
"""

import json
import os
import sys
import time

import bpy

from ui_aratasi import assistant, hardware, lighting, quality, state
from ui_aratasi.assistant import tools, verify

REQUESTS = (
    ("chair", "make a wooden chair"),
    ("car", "make a car"),
    ("kitchen", "make a kitchen"),
    ("man", "make a man"),
    ("old_woman", "make a portrait of an old woman"),
    ("dog", "make a dog"),
    ("cabin", "make a cabin by a lake"),
    ("coffee", "make a cup of coffee on a table"),
    ("armchair", "make a leather armchair in a living room"),
    ("street", "make a street at night after rain"),
)

arguments = sys.argv[sys.argv.index("--") + 1:]
OUT, NUMBER = arguments[0], int(arguments[1])
MODEL = arguments[2] if len(arguments) > 2 else "opus"
LIMIT = float(arguments[3]) if len(arguments) > 3 else 1500.0
STYLE = arguments[4] if len(arguments) > 4 else ""
name, request = REQUESTS[NUMBER - 1]
name = "{:02d}_{:s}".format(NUMBER, name)
began = time.time()


def say(*words):
    print("{:7.1f}".format(time.time() - began), *words, flush=True)


def listen():
    """Write down what is done and what the checks say."""
    execute, follow = tools.execute, verify.Check.next

    def executed(tool, given):
        start = time.time()
        result = execute(tool, given)
        say("DID {:s} {:s} => ({:.1f} s) {:s}".format(
            tool, json.dumps(given, ensure_ascii=False, default=str)[:900], time.time() - start, result[0].replace("\n", " / ")[:900]))
        return result

    def followed(self, *args, **kwargs):
        result = follow(self, *args, **kwargs)
        say("CHECK", (result[0] or "-").replace("\n", " / ")[:3000])
        return result

    tools.execute, verify.Check.next = executed, followed


def work():
    if state.data["use_gpu"]:  # As the program does when a person opens it.
        say("graphics card:", hardware.gpu_label() if hardware.enable_gpu() else "none")
    state.data.update(assistant_provider="claude_code", assistant_model_claude_code=MODEL, assistant_enabled=True, assistant_ask_first=False, assistant_auto=True)
    if "assistant_library" in state.data:
        state.data["assistant_library"] = True  # As if the person had switched the free library on. Everything else that is asked gets a no.
    if STYLE and "assistant_style" in state.data:
        state.data["assistant_style"] = STYLE
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    problem = assistant.problem_before_sending() or assistant.send(request)
    session = assistant.session()
    if problem or session is None:
        say("PROBLEM", problem)
        return None
    shown = 0
    while session.busy and time.time() - began < LIMIT:
        session.tick()
        for kind, line in session.log[shown:]:
            say("LOG", kind, "|", line[:900].replace("\n", " "))
        shown = len(session.log)
        if session.status == "approval":
            say("ASKS", str(session.question_text)[:2000].replace("\n", " / "))
            session.approve(False)
        time.sleep(0.05)
    late = session.busy
    if late:
        session.stop()
    return {"steps": session.steps, "status": session.status, "late": late}


def picture():
    """What Finish would give: the camera and light the assistant made, or the ones aratasi adds by itself."""
    context = bpy.context
    scene = context.scene
    own = scene.camera is not None
    lit = any(obj.type == 'LIGHT' and not obj.hide_render for obj in scene.objects)
    if not lit and not scene.get("aratasi_light"):
        lighting.apply_preset(context, 'SOFT')
    context.view_layer.update()
    if not own:
        lighting.add_framing_camera(context)
    quality.apply(scene, 'GOOD')
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1280, 720, 100
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = os.path.join(OUT, name + ".png")
    start = time.time()
    bpy.ops.render.render(write_still=True)
    return {"own_camera": own, "own_light": lit, "render_seconds": round(time.time() - start, 1)}


def main():
    os.makedirs(OUT, exist_ok=True)
    listen()
    say("ASK", request)
    facts = work()
    if facts is None:
        sys.exit(1)
    facts.update(request=request, model=MODEL, seconds=round(time.time() - began), objects=len(bpy.context.scene.objects))
    bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, name + ".blend"), copy=True, check_existing=False)
    facts.update(picture())
    with open(os.path.join(OUT, name + ".json"), "w", encoding="utf-8") as handle:
        json.dump(facts, handle, indent=1)
    say("DONE", json.dumps(facts))


main()
