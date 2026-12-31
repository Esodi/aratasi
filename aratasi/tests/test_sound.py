# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Speech, sounds and music: when they are heard, how loud they are, and that they follow the film. All of it is measured in the sound itself.

    aratasi --background --factory-startup --python-exit-code 1 --python test_sound.py

The environment variable PARTS names the parts to run, so that they can run side by side; without it all of them run.
Speech needs the voices of Windows; elsewhere only the message that says so is tested.
"""

import math
import os
import sys
import wave

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy  # noqa: E402
import common  # noqa: E402
import numpy as np  # noqa: E402
from common import check  # noqa: E402


def run(tool, /, _fails=False, _off=False, **arguments):
    from ui_aratasi.assistant import tools
    text, _image, failed = tools.run(tool, arguments)
    if failed != _fails:
        check("{:s} {!s}".format(tool, arguments), False, text)
    if "DEVIATION" in text and not _off:
        check("{:s} {!s} does what it says".format(tool, arguments), False, text)
    return text


def latest():
    from ui_aratasi.assistant import mixing
    return mixing.named(mixing.latest)


def empty():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)


def tone(seconds, pitch=440.0, loud=0.5):
    return loud * np.sin(2 * math.pi * pitch * np.arange(int(48000 * seconds)) / 48000)


def written(name, x, rate=48000):
    path = os.path.join(common.out_folder(), name)
    with wave.open(path, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes((x * 32767).astype("<i2").tobytes())
    return path


def bits():
    """Every sound by itself."""
    from ui_aratasi.assistant import mixing, noises, sounds
    # 997 Hz at full level on one side is -3.01 LUFS: that is how the measure is defined.
    side = np.stack([tone(3, 997, 1.0), np.zeros(48000 * 3)], axis=1)
    check("loudness is measured as broadcasters do", abs(mixing.loudness(side) + 3.01) < 0.05, mixing.loudness(side))
    check("20 dB quieter is measured as that", abs(mixing.loudness(side) - mixing.loudness(side * 0.1) - 20) < 0.05)
    bad = []
    for kind in noises.AROUND:
        x, again = noises.around(kind, 6, 0.5, 1), noises.around(kind, 6, 0.5, 1)
        if len(x) != 288000 or not np.isfinite(x).all() or mixing.loudness(x) < -60 or not np.array_equal(x, again):
            bad.append((kind, len(x), mixing.loudness(x)))
    for kind in noises.ONCE:
        x = noises.once(kind, 0.5, 1, None)
        if not np.isfinite(x).all() or mixing.loudest(x) < -60 or np.abs(x[-20:]).max() > 0.02 * np.abs(x).max():
            bad.append((kind, len(x), mixing.loudest(x)))
    rng = np.random.default_rng(1)
    for stuff in noises.STUFF:
        small, large = noises.struck(stuff, 0.05, 0.6, rng), noises.struck(stuff, 1.0, 0.6, rng)
        lows = [float((np.abs(np.fft.rfft(x, 96000)) ** 2 * np.arange(48001)).sum() / (np.abs(np.fft.rfft(x, 96000)) ** 2).sum()) for x in (small, large)]
        if lows[1] >= lows[0]:
            bad.append((stuff, lows))
    for ground in noises.GROUNDS:
        x = noises.footfall(ground, 0.6, rng)
        if not np.isfinite(x).all() or np.abs(x).max() < 1e-3:
            bad.append(ground)
    check("every sound is heard, ends without a click, and large things sound deeper", not bad, bad)
    check("every kind the tool offers can be made", set(sounds.KINDS) == {*sounds.FOLLOWS, *noises.AROUND, *noises.ONCE})


def walks():
    """Steps come when feet come down, on the ground that is there, and follow another way."""
    from ui_aratasi.assistant import mixing, sounds
    empty()
    run("add_object", shape="PLANE", name="Wooden floor", size=[14, 14, 0])
    run("add_person", name="Eva", kind="WOMAN", height=1.7, location=[-2, 0, 0])
    run("add_sound", _fails=True, kind="STEPS", name="Eva")
    run("act", name="Eva", motion="WALK", to=[2, 0, 0])
    text = run("add_sound", kind="STEPS", name="Eva")
    strip, how = latest()
    heard = sounds.frames_of(strip)
    check("the ground is found out", "on wood" in text, text)
    check("as many steps are heard as are made", len(heard) == len(how["marks"]) >= 5, (heard, how["marks"]))
    check("each at the frame at which the foot comes down", len(heard) == len(how["marks"]) and np.abs(np.array(heard) - how["marks"]).max() < 0.6, (heard, how["marks"]))
    before = len(how["marks"])
    run("act", name="Eva", motion="WALK", to=[2, 3, 0])
    said = mixing.settle()
    strip, how = latest()
    check("they follow when the way goes on", len(how["marks"]) > before and any("follows" in line for line in said), said)
    check("and settling once more changes nothing", mixing.settle() == [])
    run("add_sound", remove=True, kind="STEPS")
    check("they can be taken away", not mixing.ours())


def falls():
    """Blows when something lands, a motor and a whoosh when it goes by, thunder after the flash."""
    from ui_aratasi.assistant import mixing, sounds
    empty()
    run("add_object", shape="SPHERE", name="Glass ball", size=[0.3, 0.3, 0.3], location=[1, 1, 2])
    run("animate", name="Glass ball", motion="BOUNCE", first_frame=30, seconds=3)
    text = run("add_sound", kind="IMPACTS", name="Glass ball")
    strip, how = latest()
    heard = sounds.frames_of(strip)
    check("glass is heard where the ball lands", "of glass" in text and how["marks"][0] == 50 and len(heard) == len(how["marks"]) and np.abs(np.array(heard) - how["marks"]).max() < 0.6, (text, heard))
    bpy.context.scene.frame_end = 102
    run("add_sound", kind="IMPACTS", name="Glass ball")
    check("also what lands with the last picture, and the film goes on until it is over", latest()[1]["marks"][-1] == 102 and bpy.context.scene.frame_end > 110, latest()[1]["marks"])
    run("add_object", shape="CUBE", name="Oak board", size=[2, 0.6, 0.04], location=[-20, 0, 0.98])
    run("add_object", shape="SPHERE", name="Steel ball", size=[0.12] * 3, location=[-20.9, 0, 1.0601])
    run("simulate", kind="FALL", names=["Steel ball"], push=[1.8, 0, 0], seconds=2.5)
    text = run("add_sound", kind="ROLLING", name="Steel ball")
    strip, how = latest()
    x, rate = np.abs(mixing.samples_of(strip)), mixing.rate()
    frames, ways = sounds._ways([bpy.data.objects["Steel ball"]], 1, 120)
    begins, leaves = (int(frames[np.argmax(on)]) for on in (np.abs(ways[:, 0, 0] + 20.9) > 0.02, ways[:, 0, 2] < 1.03))
    check("a ball is heard rolling on wood while it is on the board", "metal rolling on wood" in text and leaves > begins + 15 and
          abs(how["marks"][0] - begins) <= 5 and abs(how["marks"][1] - leaves) <= 4, (text, how["marks"], begins, leaves))
    ends = how["first"] + len(x) / 48000 * rate
    check("and not while it falls off it", ends <= leaves + 3 and x[len(x) // 4:len(x) // 2].mean() > 0.01, (ends, leaves, float(x.mean())))
    run("add_sound", _fails=True, kind="ROLLING", name="Oak board")
    run("add_object", shape="CUBE", name="Red car", size=[2, 4, 1.4], location=[0, -30, 0.7])
    run("add_sound", _fails=True, kind="WHOOSH", name="Red car")
    run("travel", name="Red car", path=[[0, 30, 0]], seconds=6)
    run("set_camera", location=[8, 0, 1.6], look_at=[0, 0, 1])
    run("add_sound", kind="WHOOSH", name="Red car")
    whoosh, how = latest()
    x = np.abs(mixing.samples_of(whoosh))
    at = how["first"] + np.convolve(x, np.ones(2400), "same").argmax() / 48000 * 24
    check("the whoosh is loudest when the car goes by the camera", abs(at - 73) < 5, at)
    run("add_sound", kind="ENGINE", name="Red car")
    engine, how = latest()
    bag = bpy.context.scene.animation_data.action.layers[0].strips[0].channelbags[0]
    curves = {c.data_path.rsplit(".", 1)[1]: c for c in bag.fcurves if engine.name in c.data_path}
    check("the motor is loudest near the camera", curves["volume"].evaluate(73) > 1.8 * max(curves["volume"].evaluate(3), curves["volume"].evaluate(140)))
    check("and goes from left to right", curves["pan"].evaluate(5) < -0.7 and abs(curves["pan"].evaluate(73)) < 0.2 and curves["pan"].evaluate(140) > 0.7)
    run("add_sound", _fails=True, kind="IMPACTS", name="Red car")
    run("add_light", name="Sky lamp", kind="SUN", location=[0, 0, 10])
    run("add_sound", _fails=True, kind="THUNDER", name="Sky lamp")
    run("move_light", name="Sky lamp", kind="LIGHTNING")
    text = run("add_sound", kind="THUNDER", name="Sky lamp", strength=100)
    flashes = sounds._flashes(bpy.data.objects["Sky lamp"])
    _strip, how = latest()
    late = [round(t * 24 + 1 - f) for t, f in zip(how["thunder"], flashes)]
    check("thunder comes after every flash", len(flashes) == len(how["thunder"]) >= 1 and all(5 < one < 30 for one in late), (text, late))


def tunes():
    """Music has the length of the film, its end, and is another one with another seed."""
    from ui_aratasi.assistant import mixing, music, noises
    bad, pieces = [], {}
    for mood in music.MOODS:
        x, facts = music.compose(mood, 9.5, 1)
        pieces[mood] = x
        rest = np.sqrt((x[-4800:] ** 2).mean()) / np.sqrt((x ** 2).mean())
        if x.shape != (456000, 2) or not np.isfinite(x).all() or rest > 0.12 or facts["bars"] and not 0.5 < facts["last"] < 9.2:
            bad.append((mood, x.shape, float(rest), facts))
    check("every mood fills its time and fades away at the end", not bad, bad)
    check("the same seed is the same piece", np.array_equal(music.compose('HAPPY', 9.5, 1)[0], pieces['HAPPY']))
    check("another seed is another tune", not np.allclose(music.compose('HAPPY', 9.5, 2)[0], pieces['HAPPY'], atol=0.01))
    for seconds in (2, 3.3, 47.7):
        x, facts = music.compose('CALM', seconds, 1)
        check("a piece of {:g} s has that length".format(seconds), len(x) == noises.count(seconds) and facts["last"] < seconds, facts)
    empty()
    bpy.context.scene.frame_end = 240
    text = run("add_music", mood="HAPPY")
    check("it says where the beats are", "a beat every" in text and "last chord at frame" in text, text)
    strip, how = latest()
    check("it lasts as long as the film", abs(how["seconds"] - 10) < 0.05, how["seconds"])
    bpy.context.scene.frame_end = 360
    said = mixing.settle(always=True)
    check("and gets longer with it", abs(latest()[1]["seconds"] - 15) < 0.05, said)
    text = run("add_music", mood="SAD", seed=3)
    check("a second piece takes the place of the first", len(mixing.ours()) == 1 and "takes the place" in text, text)
    text = run("add_music", mood="CALM", seconds=45)
    check("music is no longer than a film that has something in it", abs(latest()[1]["seconds"] - 15) < 0.2 and latest()[1]["whole"], text)
    run("add_music", _fails=True)
    run("add_music", _fails=True, mood="SAD", tempo=900)
    run("add_music", remove=True)
    run("add_music", _fails=True, remove=True)


def mixed_as_before():
    """The sound is mixed without working through what is seen, and comes out as the whole scene would give it."""
    import os
    import aud
    from ui_aratasi.assistant import mixing
    scene, scenes = bpy.context.scene, len(bpy.data.scenes)
    path = os.path.join(bpy.app.tempdir, "whole_scene.wav")
    bpy.ops.sound.mixdown(filepath=path, check_existing=False, relative_path=False, container='WAV', codec='PCM', format='F32', accuracy=1024)
    whole = np.array(aud.Sound.file(path).data(), np.float32)
    os.remove(path)
    worked = []

    def note(at, *_args):
        worked.append(at == scene)
    bpy.app.handlers.frame_change_pre.append(note)
    try:
        alone = mixing.heard()
    finally:
        bpy.app.handlers.frame_change_pre.remove(note)
    check("a mixdown does not work out the scene at every frame", not any(worked), sum(worked))
    check("and sounds the same as one that does", alone.shape == whole.shape and np.abs(alone - whole).max() < 1e-4,
          (alone.shape, whole.shape, alone.shape == whole.shape and float(np.abs(alone - whole).max())))
    check("and leaves nothing behind", len(bpy.data.scenes) == scenes and bpy.context.scene == scene)


def balance():
    """Speech is understood over everything else, nothing is too loud, and what a person sets stays."""
    from ui_aratasi.assistant import mixing, verify
    empty()
    scene = bpy.context.scene
    scene.frame_end = 192
    voice = tone(2.0, 300, 0.6) * (0.6 + 0.4 * np.sign(np.sin(2 * math.pi * 4 * np.arange(96000) / 48000)))
    run("add_music", mood="EPIC")
    run("add_sound", kind="RAIN", strength=90)
    mixing.put("Voice", voice, 'SPEECH', 60, {"what": "says something", "speaker": "Eva"})
    facts = mixing.balance()
    check("speech stands out clearly", facts["above"] > 8, facts)
    check("the peak is held back", facts["peak"] < -0.9, facts)
    check("the film is about as loud as others are", -24 < facts["loudness"] < -15, facts)
    mixed_as_before()
    music = mixing.named("Music epic")[0]
    bag = scene.animation_data.action.layers[0].strips[0].channelbags[0]
    curve = next(c for c in bag.fcurves if "Music epic" in c.data_path and c.data_path.endswith("volume"))
    fall = 20 * math.log10(curve.evaluate(80) / curve.evaluate(20))
    check("music gives way while somebody speaks, and comes back", abs(fall + 9) < 0.5 and abs(curve.evaluate(190) / curve.evaluate(20) - 1) < 0.05, fall)
    loud = curve_at(20)
    mixing.louder(music, 0.5)
    mixing.balance()
    check("a volume set by hand stays", abs(mixing.named("Music epic")[1]["volume"] - 50) < 1 and abs(curve_at(20) / loud - 0.5) < 0.06, curve_at(20) / loud)
    rain = mixing.named("Rain")[0]
    was = rain.volume
    mixing.shift(mixing.named("Voice")[0], 100)
    check("a sound can be put at another moment, and the music follows", mixing.named("Voice")[0].frame_final_start == 100 and curve_at(80) > 1.5 * curve_at(130), (curve_at(80), curve_at(130)))
    check("nothing else is lost by that", rain.name == "Rain" and was > 0)
    # A film that gets shorter must not cut off what is said.
    run("add_object", shape="CUBE", name="Box", size=[1, 1, 1], location=[0, 0, 0.5])
    run("animate", name="Box", motion="SPIN", seconds=1, last_frame=30)
    check("what is said is not cut off", scene.frame_end >= 148, scene.frame_end)
    # What the last check says.
    for request, expected in (("Make the box spin with sad music", None), ("Let her say \"Good morning\"", None), ("add footsteps", None), ("remove the music", None)):
        found = verify.Check(request)
        found.starts()
        check("nothing is missing for: " + request, not [k for k in found._heard() if k[0] == "silent"], found._heard())
    for strip, _how in mixing.ours():
        mixing.take_off(strip)
    for request, tool in (("Make a film with sad music", "add_music"), ("A narrator says: \"Once upon a time\"", "speak"), ("He walks, with the sound of footsteps", "add_sound")):
        found = verify.Check(request)
        found.starts()
        check("it is noticed when this is missing: " + request, any(tool in text for text in found._heard().values()), found._heard())
    for request in ("make a red chair", "film without music", "remove all sounds", "a man who talks to his dog"):
        found = verify.Check(request)
        found.starts()
        check("nothing is asked for that nobody wanted: " + request, not found._heard(), found._heard())


def curve_at(frame, name="Music epic"):
    bag = bpy.context.scene.animation_data.action.layers[0].strips[0].channelbags[0]
    return next(c for c in bag.fcurves if name in c.data_path and c.data_path.endswith("volume")).evaluate(frame)


def saved():
    """The finished film has the sound, at the right time, also after the scene was saved and opened again."""
    import aud

    from ui_aratasi.assistant import mixing
    empty()
    scene = bpy.context.scene
    scene.frame_end = 72
    run("set_camera", location=[0, -5, 1], look_at=[0, 0, 0])
    run("add_sound", kind="CLICK", first_frame=25)
    run("add_sound", kind="CLICK", first_frame=49)
    check("two of a kind at two moments are two sounds", len(mixing.ours()) == 2, mixing.listing())
    path = os.path.join(common.out_folder(), "sound.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path)
    bpy.ops.wm.open_mainfile(filepath=path)
    scene = bpy.context.scene
    check("the sounds are in the file", len(mixing.ours()) == 2 and all(strip.sound.packed_file for strip, _how in mixing.ours()))
    render = scene.render
    render.engine, render.resolution_x, render.resolution_y, render.resolution_percentage = 'BLENDER_WORKBENCH', 64, 64, 100
    render.image_settings.media_type = 'VIDEO'
    render.ffmpeg.format, render.ffmpeg.codec, render.ffmpeg.audio_codec = 'MPEG4', 'H264', 'AAC'
    render.filepath = os.path.join(common.out_folder(), "sound.mp4")
    if bpy.app.background and not os.environ.get("DISPLAY") and sys.platform != "win32":
        render.engine = 'CYCLES'  # Without a graphics card.
        scene.cycles.samples = 1
    bpy.ops.render.render(animation=True)
    x = np.array(aud.Sound.file(render.filepath).data())
    loud = np.abs(x).max(axis=1) if x.ndim == 2 else np.abs(x)
    first = np.flatnonzero(loud > 0.2 * loud.max())[0] / 48000
    second = 1.5 + np.flatnonzero(loud[72000:] > 0.2 * loud.max())[0] / 48000
    check("in the finished film they are heard when they should be", abs(first - 1.0) < 0.03 and abs(second - 2.0) < 0.03, (first, second))


def files():
    """Sounds of the person's own."""
    from ui_aratasi import desk, project
    from ui_aratasi.assistant import mixing, music, sounds, tools
    empty()
    scene = bpy.context.scene
    scene.frame_end, scene.frame_current = 120, 1
    short, long_ = written("knock.wav", tone(0.5)), written("song.wav", tone(20, 330), 22050)
    sounds.bring(long_)
    check("a long piece in an empty film makes the film as long as it is", latest()[1]["role"] == 'MUSIC' and abs(scene.frame_end - 1 - 20 * 48000 / 22050 * 24) < 2, scene.frame_end)
    scene.frame_set(40)
    sounds.bring(short)
    check("a short one is laid at the present moment", latest()[1]["role"] == 'EFFECT' and latest()[1]["first"] == 40)
    try:
        sounds.bring(__file__)
        said = ""
    except Exception as ex:
        said = str(ex)
    check("what is no sound is refused in plain words", "Choose a sound" in said, said)
    check("a file that nobody pointed at needs a yes", not tools.needs_approval("add_sound", False, {"kind": "RAIN"}))
    check("music of any length can be cut to the film", len(music._cut(np.zeros((480000, 2)), 3)) == 144000)
    run("add_sound", _fails=True, file="nothing.wav")
    run("add_sound", _fails=True, kind="RAIN", file="nothing.wav")
    scene.frame_end = 2000
    mixing.settle(always=True)
    strip = mixing.named("song")[0]
    mixing.settle(always=True)
    check("a song that is shorter than the film is left as it is", strip == mixing.named("song")[0] and mixing.named("song")[1]["seconds"] < 60)
    knock = mixing.named("knock")[0]
    knock.volume *= 0.5
    mixing.settle(always=True)
    check("a volume that was drawn down elsewhere stays, however often all is balanced", 45 < mixing.named("knock")[1]["volume"] < 55 and not mixing.settle(always=True) and
          45 < mixing.named("knock")[1]["volume"] < 55, mixing.named("knock")[1]["volume"])
    check("both are in the list of the scene", sum("[" in line for line in mixing.listing()) == 2 and "sound knock" in run("get_scene"), mixing.listing())
    del desk, project


def talks():
    """Speech with the voices of this computer."""
    from ui_aratasi.assistant import mixing, speech, verify
    empty()
    if sys.platform != "win32":
        text = run("speak", _fails=True, text="Good morning.")
        check("without voices it says what to do instead", "add_sound" in text, text)
        return
    try:
        known = speech.voices()
    except Exception as ex:
        check("no voices here, and it says so", "voices" in str(ex), str(ex))
        return
    check("there are voices", len(known) > 0, known)
    text = run("speak", text="Good evening. This drum costs 15 dollars.", first_frame=20)
    strip, how = latest()
    check("every word has its frame", [word[2] for word in how["words"]][:3] == ["Good", "evening", "This"] and "Good 20" in text, how["words"])
    x = np.abs(mixing.samples_of(strip))
    wide = 480
    loud = x[:len(x) // wide * wide].reshape(-1, wide).max(axis=1)
    pause = next(word for word in how["words"] if word[2] == "This")[0]
    before = loud[int(pause * 100) - 12:int(pause * 100) - 3].max()
    after = loud[int(pause * 100):int(pause * 100) + 12].max()
    check("and that is where it is heard", after > 5 * before and loud[:4].max() > 0.03 * loud.max(), (float(before), float(after)))
    text = run("speak", text="No, it does not.", name="Robot")
    check("the next one waits until the first has finished", latest()[1]["first"] > how["first"] + how["seconds"] * 24 and "ROBOT" not in text, text)
    check("another speaker has another voice", latest()[1]["voice"] != how["voice"], (latest()[1]["voice"], how["voice"]))
    voice = latest()[1]["voice"]
    run("speak", text="I said no.", name="Robot")
    check("and keeps it", latest()[1]["voice"] == voice)
    text = run("speak", text="Me too!", first_frame=22)
    check("two at once are noticed", "WARNING" in text, text)
    found = verify.Check("talk")
    found.starts()
    check("also in the end", any("same time" in line for line in found._heard().values()), found._heard())
    run("speak", _fails=True, text="Hallo", language="xx")
    run("speak", _fails=True, text="Hello", voice="Nobody")
    run("speak", _fails=True)
    text = run("speak", remove=True, name="Robot")
    check("what one of them says can be taken away", "2 spoken parts" in text, text)


def events():
    """The timeline says what happens when, and a file of the person's own comes with its blow on the blow."""
    from ui_aratasi.assistant import mixing, music, noises, sounds
    empty()
    run("add_object", shape="SPHERE", name="Vase", size=[0.3, 0.3, 0.3], location=[1, 1, 2])
    run("animate", name="Vase", motion="BOUNCE", first_frame=30, seconds=3)
    # Half a second of silence, a quiet swelling, then the crash.
    crash = np.concatenate([np.zeros(24000), 0.05 * tone(0.25, 200, 1.0), 0.9 * tone(0.5, 900, 1.0) * np.exp(-8 * np.arange(24000) / 48000)])
    path = written("crash.wav", crash)
    from ui_aratasi import project, state
    project.open_folder(os.path.dirname(path))
    text = run("add_sound", file="crash.wav", name="Vase", when="LANDS")
    strip, how = latest()

    def struck():
        x = np.abs(mixing.samples_of(latest()[0]))
        return math.floor(latest()[1]["first"] + 1e-6) + int(np.flatnonzero(x > 0.6 * x.max())[0]) / 2000
    check("the crash in the file comes when the vase lands", how["marks"] == [50] and abs(struck() - 50) < 0.6, (text, struck()))
    run("animate", name="Vase", motion="BOUNCE", first_frame=60, seconds=3)
    said = mixing.settle()
    check("and still does when that is later", latest()[1]["marks"] == [80] and abs(struck() - 80) < 0.6, (said, struck()))
    run("add_sound", kind="CLICK", name="Vase", when="EACH_BLOW")
    check("a sound on every blow", len(latest()[1]["marks"]) >= 3 and len(sounds.frames_of(latest()[0])) == len(latest()[1]["marks"]), latest()[1]["marks"])
    run("add_sound", _fails=True, kind="CLICK", when="LANDS")
    text = run("add_sound", kind="IMPACTS", names=["Vase"], when="LANDS", first_frame=239)
    check("what can only be meant one way is done, and told", "blows" in text and "needs no when" in text and "leave out first_frame" in text, text)
    count = len(mixing.ours())
    text = run("add_sound", _fails=True, remove=True)
    check("taking away without saying which takes away nothing", "say which" in text and len(mixing.ours()) == count, text)
    run("add_sound", kind="HIT", first_frame=3, label="First blow", material="METAL")
    run("add_sound", kind="HIT", first_frame=9, label="Second blow")
    hit = mixing.named("Second blow")
    check("one blow is one blow", hit[1]["stuff"] == 'WOOD' and hit[1]["seconds"] < 0.8 and mixing.named("First blow")[1]["stuff"] == 'METAL', hit)
    run("add_sound", remove=True, label="First blow")
    check("a label says which one goes", mixing.named("First blow") is None and mixing.named("Second blow") is not None)
    run("add_sound", remove=True, label="Second blow")
    run("add_sound", kind="IMPACTS", remove=True)
    run("add_sound", _fails=True, kind="CLICK", name="Vase", when="EACH_STEP")
    run("film", subject="Vase", framing="WIDE", first_frame=1, seconds=3)
    run("film", subject="Vase", framing="WHOLE", seconds=2)
    run("add_music", mood="HAPPY")
    text = run("timeline")
    for word in ("Vase begins to move", "Vase strikes something at 80", "cut to Shot 1", "- 73: cut to Shot 2", "a beat every", "sound "):
        check("the timeline tells: " + word, word in text, text)
    check("in the order of the film", [float(line[2:].split(":")[0]) for line in text.splitlines()[1:]] == sorted(float(line[2:].split(":")[0]) for line in text.splitlines()[1:]))
    check("only part of it if asked", "Shot 1" not in run("timeline", names=["Vase"], first_frame=100, last_frame=140))
    # The beat of a piece that nobody has told anything about.
    for mood in ("HAPPY", "ELECTRONIC", "ACTION", "FUNNY"):
        x, facts = music.compose(mood, 20, 1)
        found = music.beats_of(np.concatenate([np.zeros((12000, 2)), x]))
        times = found and round(facts["beats"] * found[1] / 60, 3)
        beat = 60 / facts["beats"]
        off = found and (((found[0] - 0.25) / beat + 0.5) % 1 - 0.5) * beat
        check("the beat of a {:s} piece is found".format(mood.lower()), found and min(abs(times - one) for one in (0.5, 1, 2)) < 0.01 and abs(off) < 0.04, (facts["beats"], found, times, off))
    check("rain has no beat", music.beats_of(noises.around('RAIN', 20, 0.5, 1)) is None, music.beats_of(noises.around('RAIN', 20, 0.5, 1)))
    state.data["project_folder"] = ""


def yours():
    """A person's own voice: the words are found in it, a stand-in makes room, and nothing the assistant can call records."""
    from ui_aratasi import microphone
    from ui_aratasi.assistant import mixing, speech
    empty()
    words = "One two three four"

    class Pretend:
        """A microphone that hears a quiet room, four bursts of a voice, and a quiet room again."""
        def __init__(self):
            rng = np.random.default_rng(1)
            x = rng.standard_normal(48000 * 8) * 0.001
            for i in range(4):
                a = int(48000 * (1.0 + 0.6 * i))
                x[a:a + 14400] += (tone(0.3, 180) + tone(0.3, 720, 0.3)) * np.hanning(14400)
            self.x, self.at, self.on = x.astype(np.float32), 0, False

        def start(self):
            self.on = True

        def read(self):
            self.at += 4800
            return self.x[self.at - 4800:self.at]

        def stop(self):
            self.on = False
            return self.x[:0]
    source = Pretend()
    take = microphone.Take(source)
    take.start()
    rounds = 0
    while take.listen() and rounds < 200:
        rounds += 1
    check("it stops by itself after the last word", not source.on and 4.3 < take.seconds < 5.5, take.seconds)
    title, text, _facts = speech.own_voice(take.samples(), words, "Eva", 10)
    strip, how = mixing.named(title)
    check("the silence before and after is cut off", 1.9 < how["seconds"] < 2.6, how["seconds"])
    check("it is speech, at its frame", how["role"] == 'SPEECH' and how["first"] == 10 and "Your voice" in text, text)
    check("every word has a time, one after the other", [w[2] for w in how["words"]] == words.split() and all(a[0] < b[0] for a, b in zip(how["words"], how["words"][1:])), how["words"])
    silent = False
    try:
        speech.own_voice(np.random.default_rng(1).standard_normal(96000) * 0.0005, words)
    except Exception as ex:
        silent = "nothing is heard" in str(ex)
    check("a silent recording is refused, with what to do", silent)
    from ui_aratasi.assistant import tools
    check("nothing the assistant can call switches the microphone on", not any("microphone" in name for name in dir(tools)) and "microphone" not in open(speech.__file__, encoding="utf-8").read().replace("press the microphone", "").replace("right microphone", ""))
    if sys.platform != "win32":
        check("elsewhere it says that it cannot record", "Windows" in microphone.problem(), microphone.problem())
        return
    try:
        speech.voices()
    except Exception:
        return
    # A real sentence in another voice, slower and with a pause: the frames of its words have to be found.
    sentence = "The old clock on the wall struck nine, and nobody came."
    one = speech.said(sentence, ["Microsoft David", 1.0, 1.0, ""], 0.8)
    if not any(row[0] == "Microsoft David" for row in speech.voices()) or speech.voices()[0][0] == "Microsoft David" and len(speech.voices()) < 2:
        return
    x, true = one
    gap = int(true[8][0] * 48000)
    x = np.concatenate([x[:gap], np.zeros(24000), x[gap:]]) + np.random.default_rng(2).standard_normal(len(x) + 24000) * 0.002
    true = [[a + (0.5 if i >= 8 else 0), b, word] for i, (a, b, word) in enumerate(true)]
    keep = speech.voices
    try:
        speech.voices = lambda: [row for row in keep() if row[0] != "Microsoft David"]
        found = speech.words_of(x, sentence)
    finally:
        speech.voices = keep
    wrong = [abs(a[0] - b[0]) for a, b in zip(true, found)]
    check("the words are found in a voice that was never heard before", len(found) == len(true) and np.median(wrong) < 0.05 and max(wrong) < 0.2, [round(w, 3) for w in wrong])
    empty()
    for strip, _how in mixing.ours():
        mixing.take_off(strip)
    text = run("speak", text="Hello there.", name="Eva", voice="PERSON", first_frame=10)
    run("speak", text="How are you?", name="Adam")
    check("the computer stands in for the person, and says so", "stands in" in text and len(speech.waiting()) == 1 and "stands in" in run("get_scene"), text)
    before = latest()[1]["first"]
    line = speech.waiting()[0]
    _title, text, _facts = speech.own_voice(x, "", "", None, line)
    check("the recording takes its place", not speech.waiting() and mixing.named(line)[1]["first"] == 10 and mixing.named(line)[1]["text"] == "Hello there.", text)
    adam = next(how for _s, how in mixing.ours() if how["speaker"] == "Adam")
    check("and what is said next waits for it", adam["first"] > before and adam["first"] > 10 + mixing.named(line)[1]["seconds"] * 24, (before, adam["first"], text))


PARTS = {"events": events, "yours": yours, "bits": bits, "walks": walks, "falls": falls, "tunes": tunes, "balance": balance, "saved": saved, "files": files, "talks": talks}

if __name__ == "__main__":
    for part in os.environ.get("PARTS", "").split() or PARTS:
        common.new_file()
        common.section(PARTS[part])
    common.finish()
