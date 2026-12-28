# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Sounds in the film strip of the studio: seen, moved, made louder, taken away, and steps back.
Needs ``run.ps1 ... -Window``.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np

from common import check
from studio_driver import center, click, click_at, close, drag, event, has, io, run, shot, until


def steps():
    from ui_aratasi.assistant import mixing, tools
    from ui_aratasi.studio import film

    yield from click("home.empty")
    yield 0.4
    scene = bpy.context.scene
    for name, arguments in (("add_object", {"shape": "SPHERE", "name": "Ball", "size": [1, 1, 1], "location": [0, 0, 0.5]}),
                            ("animate", {"name": "Ball", "motion": "BOUNCE", "seconds": 4}), ("add_sound", {"kind": "IMPACTS", "name": "Ball", "material": "RUBBER"}),
                            ("add_sound", {"kind": "BIRDS"}), ("add_music", {"mood": "HAPPY"})):
        text, _image, failed = tools.run(name, arguments)
        check("{:s} works in the window".format(name), not failed and "DEVIATION" not in text, text)
        bpy.ops.ed.undo_push(message=name)
        yield 0.3
    voice = 0.5 * np.sin(2 * math.pi * 300 * np.arange(72000) / 48000)
    mixing.put("Eva: Hello there", voice, 'SPEECH', 30, {"what": "says 'Hello there'", "text": "Hello there, what a lovely day", "speaker": "Eva"})
    mixing.balance()
    bpy.ops.ed.undo_push(message="speech")
    yield from click("stage.ANIMATE")
    yield 1.0
    check("the sounds lie in rows under the film", len(film.sounds(scene)) == 4 and has("sound.Eva: Hello there") and has("sound.Music happy"), [z.id for z in io().zones if z.id.startswith("sound")])
    check("there is a button for a sound of one's own", has("bench.sound"))
    shot("sound_strip")

    # The wheel makes it louder and quieter.
    x, y = center("sound.Eva: Hello there")
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.3
    check("a sign to take it away comes with the pointer", has("sound.bin.Eva: Hello there"))
    shot("sound_hover")
    for _turn in range(3):
        event('WHEELDOWNMOUSE', 'PRESS', x, y)
        yield 0.15
    volume = mixing.named("Eva: Hello there")[1]["volume"]
    check("the wheel makes it quieter", 60 < volume < 85, volume)

    # To another moment.
    zone = io().zone("film")
    yield from drag((x, y), (x + zone.box[2] * 0.2, y), 8)
    yield 1.5
    strip, how = mixing.named("Eva: Hello there")
    check("it can be drawn to another moment", 38 < how["first"] < 70 and strip.frame_final_start == how["first"], how["first"])
    check("and keeps its volume", abs(how["volume"] - volume) < 1.5, how["volume"])
    bpy.ops.ed.undo()
    yield 0.6
    check("a step back puts it where it was", mixing.named("Eva: Hello there")[1]["first"] == 30, mixing.named("Eva: Hello there")[1]["first"])

    # One's own voice, from a pretended microphone.
    from ui_aratasi.studio import voice

    class Pretend:
        on = 0

        def __init__(self):
            rng = np.random.default_rng(1)
            x = rng.standard_normal(48000 * 12) * 0.001
            for i in range(5):
                a = int(48000 * (0.8 + 0.5 * i))
                x[a:a + 14400] += 0.4 * np.sin(2 * math.pi * 190 * np.arange(14400) / 48000) * np.hanning(14400)
            self.x, self.at = x.astype(np.float32), 0

        def start(self):
            Pretend.on += 1

        def read(self):
            self.at += 4800
            return self.x[self.at - 4800:self.at]

        def stop(self):
            Pretend.on -= 1
            return self.x[:0]
    voice.source = Pretend
    how = mixing.named("Eva: Hello there")[1]
    how["stand_in"] = True
    mixing.named("Eva: Hello there")[0][mixing.TAG] = __import__("json").dumps(how)
    event('MOUSEMOVE', 'NOTHING', x, y + 200)
    yield 0.5
    check("a line that waits for a voice always shows its microphone", has("sound.mic.Eva: Hello there"))
    shot("sound_waits")
    yield from click("sound.mic.Eva: Hello there")
    yield 0.6
    check("the panel opens, and the microphone is still off", io().open == "voice" and has("voice.record") and Pretend.on == 0)
    shot("voice_ready")
    yield from click("voice.record")
    yield 0.4
    check("Record switches it on", Pretend.on == 1 and has("voice.stop"))
    shot("voice_listening")
    yield from until(lambda: has("voice.keep"), 12.0)
    check("it goes off by itself after the last word", Pretend.on == 0 and has("voice.keep") and has("voice.again"))
    shot("voice_done")
    yield from click("voice.keep")
    yield 2.5
    how = mixing.named("Eva: Hello there")[1]
    check("the line has the person's voice now", not how.get("stand_in") and how["voice"][0] == "own" and how["first"] == 30 and len(how["words"]) == 6 and io().open != "voice", (how, voice._now["note"]))
    yield from click("bench.sound")
    yield 0.5
    check("the button Sound offers a recording and files", has("sound.0") and has("sound.2"))
    shot("sound_choices")
    yield from click("sound.0")
    yield 0.5
    yield from click("voice.record")
    yield 0.5
    check("and records without a line, too", Pretend.on == 1)
    yield from click_at(700, 120)  # Beside it.
    yield 0.4
    check("closing the panel switches the microphone off at once", Pretend.on == 0 and io().open != "voice" and voice._now["samples"] is None, (Pretend.on, io().open))

    # Playing, with sound.
    before = bpy.context.scene.frame_current
    yield from click("bench.play")
    yield 1.5
    check("it plays", bpy.context.screen.is_animation_playing and bpy.context.scene.frame_current != before)
    yield from click("bench.play")
    yield 0.4

    yield from click("sound.Music happy")
    x, y = center("sound.Music happy")
    event('MOUSEMOVE', 'NOTHING', x, y)
    yield 0.3
    yield from click("sound.bin.Music happy")
    yield 1.2
    check("the sign takes it out of the film", mixing.named("Music happy") is None and not has("sound.Music happy"))
    shot("sound_less")
    yield from close()


run(steps)
