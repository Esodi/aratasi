# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""Pictures of the work for the assistant, attached files, and measuring against a picture. No window needed."""

import base64
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy
import numpy as np

import common
from common import check
from ui_aratasi import desk, state
from ui_aratasi.assistant import agent, attach, providers, tools, views

_folder = tempfile.TemporaryDirectory()  # The program's own is emptied with every new scene.
FOLDER = _folder.name


def empty():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    views.reference["path"] = ""
    at = desk.now()
    at.clear()
    at.plan = None
    at.references.clear()


def run(tool, /, **arguments):
    return tools.run(tool, arguments)


def box(name, size, at):
    text, _image, failed = run("add_object", shape="CUBE", name=name, size=list(size), location=list(at))
    assert not failed, text


def drawing(name, paint, size=(300, 400), ground=(1, 1, 1, 1)):
    """A picture file; ``paint(rows)`` draws on rows counted from the top."""
    wide, high = size
    rows = np.empty((high, wide, 4), dtype=np.float32)
    rows[:] = ground
    paint(rows)
    path = os.path.join(FOLDER, name)
    with open(path, "wb") as handle:
        handle.write(base64.b64decode(views.encoded(rows, "drawn.png")))
    return path


def size_of(image):
    data = base64.b64decode(image)
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


def bottle(rows):
    rows[40:140, 130:170] = (0.1, 0.3, 0.2, 1)   # A neck, 40 wide and 100 high,
    rows[140:360, 90:210] = (0.1, 0.3, 0.2, 1)   # on a body, 120 wide and 220 high.


def attached():
    empty()
    text, _image, failed = run("look", view="REFERENCE")
    check("without a picture that is said", failed and "not added a reference picture" in text, text)
    one = drawing("bottle.png", bottle)
    two = drawing("colours.png", lambda rows: rows.__setitem__(slice(0, 200), (1, 0, 0, 1)), (640, 480))
    notes = os.path.join(FOLDER, "notes.txt")
    with open(notes, "w", encoding="utf-8") as handle:
        handle.write("\n".join("line {:d}".format(i) for i in range(1, 701)))
    refused = attach.add([one, two, notes, os.path.join(FOLDER, "missing.png"), one])
    check("several files can be attached", len(attach.all_of()) == 3 and len(refused) == 1 and "not a file" in refused[0][1], refused)
    note = attach.note(desk.now())
    check("the assistant is told what they are", "1. bottle.png, a picture" in note and "3. notes.txt, a text: read it" in note, note)
    check("but not where they are", FOLDER not in note and os.path.basename(FOLDER) + os.sep not in note, note)
    text, image, failed = run("look", view="REFERENCE", reference="1")
    check("each can be looked at by number", not failed and "bottle.png, 300 by 400" in text and size_of(image) == (300, 400), text)
    text, image, failed = run("look", view="REFERENCE", reference="colours")
    check("or by name", not failed and size_of(image) == (640, 480), text)
    text, image, failed = run("look", view="REFERENCE")
    check("the last one, if none is named", "colours.png" in text, text)
    text, _image, failed = run("read_reference", reference="notes.txt")
    check("a text can be read", not failed and "lines 1 to 300 of 700" in text and "line 300" in text and "from_line 301" in text, text[-80:])
    text, _image, failed = run("read_reference", reference="3", from_line=601)
    check("to its end", "line 700" in text and "continues" not in text, text[-80:])
    text, _image, failed = run("read_reference", reference="bottle.png")
    check("a picture is not read as text", failed and "view REFERENCE" in text, text)
    text, _image, failed = run("look", view="REFERENCE", reference="other.png")
    check("a wrong name lists the right ones", failed and "2. colours.png" in text and FOLDER not in text, text)
    attach.remove(one)
    check("they can be taken away again", len(attach.all_of()) == 2)

    box("Chair", (1, 1, 1), (0, 0, 0.5))
    model = os.path.join(FOLDER, "part.obj")
    bpy.ops.wm.obj_export(filepath=model)
    attach.add([model])
    check("bringing in an attached model needs no yes", not tools.needs_approval("bring_file", False, {"file": "part.obj"}))
    text, _image, failed = run("bring_file", file="part.obj")
    check("and works without a project", not failed and "brought in from part.obj" in text and len(bpy.data.objects) == 2, text)


def pdf_of(name, *pages, packed=False):
    """A PDF with a line of text for each string of a page, and a red square on it."""
    import zlib
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
               "<< /Type /Pages /Count {:d} /Kids [{:s}] >>".format(len(pages), " ".join("{:d} 0 R".format(4 + 2 * i) for i in range(len(pages)))).encode(),
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    for i, lines in enumerate(pages):
        text = "1 0 0 rg 100 100 200 200 re f 0 g BT /F1 14 Tf 72 720 Td 18 TL " + " ".join("({:s}) Tj T*".format(line.replace("(", "\\(").replace(")", "\\)")) for line in lines) + " ET"
        data = zlib.compress(text.encode("cp1252")) if packed else text.encode("cp1252")
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {:d} 0 R >>".format(5 + 2 * i).encode())
        objects.append("<< /Length {:d}{:s} >>\nstream\n".format(len(data), " /Filter /FlateDecode" if packed else "").encode() + data + b"\nendstream")
    out, places = b"%PDF-1.4\n", []
    for i, body in enumerate(objects, 1):
        places.append(len(out))
        out += "{:d} 0 obj\n".format(i).encode() + body + b"\nendobj\n"
    end = len(out)
    out += "xref\n0 {:d}\n0000000000 65535 f \n".format(len(objects) + 1).encode() + b"".join("{:010d} 00000 n \n".format(p).encode() for p in places)
    out += "trailer << /Size {:d} /Root 1 0 R >>\nstartxref\n{:d}\n%%EOF\n".format(len(objects) + 1, end).encode()
    path = os.path.join(common.out_folder(), name)
    with open(path, "wb") as handle:
        handle.write(out)
    return path


def papers_read():
    """PDFs: their words on every computer, and their pages as pictures on Windows."""
    from ui_aratasi.assistant import papers
    empty()
    at = desk.now()
    path = pdf_of("plan.pdf", ["The table (oak) is 1.2 m long", "Legs: 60 mm"], ["Second page: 35\u00b0 roof"], packed=True)
    attach.add([path, pdf_of("drawn.pdf", [])])
    text, _image, failed = run("read_reference", reference="plan.pdf")
    check("the words of a PDF, page by page", not failed and "The table (oak) is 1.2 m long\nLegs: 60 mm" in text and "page 2 of 2 ---\nSecond page: 35\u00b0 roof" in text, text)
    text, _image, failed = run("read_reference", reference="2")
    check("one without words says so", failed and "hardly any writing" in text, text)
    check("the model is told of it", "a PDF: " in attach.note(at) and "read_reference 1" in attach.note(at), attach.note(at))
    for name, data, word in (("fake.pdf", b"hello", "is no PDF"), ("torn.pdf", open(path, "rb").read()[:60], "no pages"), ("locked.pdf", open(path, "rb").read().replace(b"trailer <<", b"trailer << /Encrypt 9 0 R"), "protected")):
        bad = os.path.join(common.out_folder(), name)
        with open(bad, "wb") as handle:
            handle.write(data)
        attach.add([bad])
        text, _image, failed = run("read_reference", reference=name)
        check("{:s} is refused with a reason".format(name), failed and word in text, text)
        attach.remove(os.path.abspath(bad))
    if not papers.can_show():
        text, _image, failed = run("look", view="REFERENCE", reference="1")
        check("where pages cannot be shown that is said", failed and "read_reference" in text, text)
        return
    text, image, failed = run("look", view="REFERENCE", reference="1", page=2)
    check("a page is shown", not failed and "page 2 of 2" in text and max(size_of(image)) == 1536, (text, image and size_of(image)))
    text, _image, failed = run("look", view="REFERENCE", reference="1", page=9)
    check("a page that is not there", failed and "no page 9" in text, text)
    given = attach.pictures(at)
    check("a model is given the first pages", len(given) == 2 and all(image for _text, image in given), [text for text, _image in given])
    box("Square", [1, .1, 1], [0, 0, .5])
    text, _image, failed = run("compare_picture", view="FRONT", reference="drawn.pdf", page=1)
    check("a drawing in a PDF can be measured against", not failed and "drawn.pdf by 100 %" in text, text)


def measured():
    empty()
    path = drawing("bottle.png", bottle)
    attach.add([path])
    box("Body", (0.12, 0.12, 0.22), (0, 0, 0.11))
    box("Neck", (0.04, 0.04, 0.1), (0, 0, 0.27))
    before = [(o.name, o.hide_render) for o in bpy.data.objects], bpy.context.scene.render.film_transparent
    text, image, failed = run("compare_picture", view="FRONT")
    share = int(text.split(" by ")[1].split(" %")[0]) if not failed else 0
    check("the same outline agrees", share >= 97 and "DEVIATION" not in text, text)
    check("with a picture of both", image and size_of(image)[1] == 480)
    run("update_object", name="Neck", size=[0.08, 0.04, 0.1])
    text, _image, failed = run("compare_picture", view="FRONT")
    check("a neck twice as wide is found, in metres", "DEVIATION from the picture" in text and "should be 0.04 m" in text and
          abs(float(text.split(": ")[-2].split(" m wide")[0].split()[-1]) - 0.08) < 2e-4 if " m wide" in text else False, text)
    check("only where it is wrong, in one line", text.count("\n- from") == 1 and "from 70 to 100 % of the height" in text, text)
    run("update_object", name="Neck", size=[0.04, 0.04, 0.1])
    box("Floor", (5, 5, 0.1), (0, 0, -0.05))
    text, _image, failed = run("compare_picture", view="FRONT", names=["Body", "Neck"])
    check("other things can be left out", "DEVIATION" not in text, text)
    bpy.data.objects.remove(bpy.data.objects["Floor"])
    check("and nothing stays hidden", ([(o.name, o.hide_render) for o in bpy.data.objects],
                                       bpy.context.scene.render.film_transparent) == before)

    generator = np.random.default_rng(1)
    attach.add([drawing("photo.png", lambda rows: rows.__setitem__((..., slice(3)), generator.random((*rows.shape[:2], 3))))])
    text, _image, failed = run("compare_picture", view="FRONT", reference="photo.png")
    check("a busy background is not guessed at", failed and "not plain" in text, text)
    clear = drawing("clear.png", bottle, ground=(0, 0, 0, 0))
    attach.add([clear])
    text, _image, failed = run("compare_picture", view="FRONT", reference="clear.png")
    check("a transparent one is understood", not failed and "DEVIATION" not in text, text)


class Scripted:
    name = "Stand-in"

    def __init__(self, sees, *turns):
        self.sees_images, self.turns, self.heard, self.results = sees, list(turns), [], []

    def add_user(self, text):
        self.heard.append(text)

    def add_results(self, results):
        self.results.append([(r.text, r.image_png) for r in results])

    def step(self):
        turn = self.turns.pop(0) if self.turns else "ALL RIGHT"
        if isinstance(turn, str):
            return providers.Reply(turn, [], stop="done")
        return providers.Reply("", [providers.Call("c{:d}".format(i), *step) for i, step in enumerate(turn)], stop="tools")


def nothing_attached():
    desk.now().references.clear()
    text, _image, bad = run("compare_picture", view="FRONT", reference="image_front")
    check("without a picture it says what to use instead", bad and "attached no picture" in text and "use look" in text, text)


def work(sees, *turns, files=()):
    empty()
    session = agent.Session(Scripted(sees, *turns))
    attach.add(files, session.desk)
    session.ask("make a box")
    began = time.monotonic()
    while session.busy and time.monotonic() - began < 30:
        session.tick()
        time.sleep(0.002)
    return session.provider


def seen_while_working():
    cube = ("add_object", {"shape": "CUBE", "name": "Box", "size": [1, 1, 1], "location": [0, 0, 0.5]})
    ball = ("add_object", {"shape": "SPHERE", "name": "Ball", "size": [1, 1, 1], "location": [2, 0, 0.5]})
    path = drawing("bottle.png", bottle)
    provider = work(True, [cube, ball], [("get_scene", {})], [("update_object", {"name": "Box", "move_by": [0, 0, 1]}), ("look", {"view": "TOP"})],
                    "Done.", files=[path])
    first, second, third = provider.results[:3]
    check("a model that sees gets one picture per turn", [bool(image) for _text, image in first] == [False, True], first[1][0][-200:])
    check("of all that changed, from four sides", size_of(first[1][1]) == (1028, 772) and "PICTURE of the result" in first[1][0])
    check("none if nothing changed", not any(image for _text, image in second))
    check("nor a second one if it looked itself", sum(bool(image) for _text, image in third) == 1 and "PICTURE of" not in str(third[0][0]))
    check("it is told about the attached files", "1. bottle.png, a picture" in provider.heard[0], provider.heard[0])
    left = [o.name for o in bpy.data.objects], [c.name for c in bpy.data.cameras], [i.name for i in bpy.data.images]
    check("nothing of it stays in the scene", sorted(left[0]) == ["Ball", "Box"] and "Assistant" not in str(left), left)
    provider = work(False, [cube], "Done.")
    check("a model that cannot see gets the numbers only", not any(image for turn in provider.results for _text, image in turn))
    state.data["assistant_look"] = False
    provider = work(True, [cube], "Done.")
    state.data["assistant_look"] = True
    check("it can be switched off", not any(image for turn in provider.results for _text, image in turn))

    began = time.perf_counter()
    views.sheet(["Box"])
    print("     one picture from four sides: {:.0f} ms".format((time.perf_counter() - began) * 1000))


def from_any_place():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    tools.run("add_object", {"shape": "CUBE", "name": "Wall", "size": [4, 0.2, 3], "location": [0, 0, 1.5]})
    tools.run("add_object", {"shape": "SPHERE", "name": "Behind", "size": [1, 1, 1], "location": [0, 3, 0.5]})
    tools.run("set_camera", {"location": [0, -8, 1.6], "look_at": [0, 0, 1.5], "lens": 35})
    camera = bpy.context.scene.camera
    before = camera.matrix_world.copy(), camera.data.lens
    cameras = sorted(c.name for c in bpy.data.cameras)
    text, image, failed = tools.run("look", {"from": [0, 8, 1.6], "around": [0, 3, 0.5], "width": 2, "style": "SOLID"})
    check("it can look from behind a wall", not failed and image and "picture from [0" in text, text[:300])
    text, image, failed = tools.run("look", {"from": [2, 6, 1.6], "focus": "Behind"})
    check("at a thing by its name", not failed and image, text[:300])
    check("the camera of the picture stays where it is", bpy.context.scene.camera == camera and (camera.matrix_world.copy(), camera.data.lens) == before)
    check("and nothing is left over", sorted(c.name for c in bpy.data.cameras) == cameras, [c.name for c in bpy.data.cameras])
    text, _image, failed = tools.run("look", {"from": [2, 6, 1.6]})
    check("it has to say what to look at", failed and "around" in text, text)
    text, _image, failed = tools.run("look", {"from": [2, 6, 1.6], "around": [2, 6, 1.6]})
    check("which is not where it stands", failed and "cannot be the same" in text, text)


def pictures_with_the_request():
    paths = [drawing("side {:d}.png".format(i), bottle) for i in range(5)]
    note = os.path.join(FOLDER, "wish.txt")
    with open(note, "w", encoding="utf-8") as handle:
        handle.write("green")

    class Taking(Scripted):
        takes_pictures = True

        def add_user(self, text, pictures=()):
            self.heard.append((text, list(pictures)))
    empty()
    session = agent.Session(Taking(True, "One.", "Two.", "Three."))
    attach.add([note, *paths], session.desk)
    for wish in ("make this", "and wider", "and taller"):
        session.ask(wish)
        while session.busy:
            session.tick()
            time.sleep(0.002)
    asked = [(text, shown) for text, shown in session.provider.heard if text.startswith(("make this", "and "))]
    check("attached pictures go with the request, a few at once", [len(shown) for _text, shown in asked] == [4, 1, 0], [len(s) for _t, s in asked])
    check("each with its number and name", asked[0][1][0][0] == "Attached file 2, side 0.png:" and size_of(asked[0][1][0][1]) is not None, asked[0][1][0][0])
    check("and the model knows it has them", "2. side 0.png, a picture: you were given the picture itself" in asked[0][0] and
          "6. side 4.png, a picture: look at it" in asked[0][0], asked[0][0])
    check("where they are on the disk is not said", FOLDER not in str(asked) and FOLDER.replace("\\", "/") not in str(asked))

    shown = [("Attached file 1, a.png:", "QUJD")]
    claude = providers.Anthropic("k", "claude-x", "s", [])
    claude.add_user("hello", shown)
    check("in the form Claude takes", claude.messages == [{"role": "user", "content": [
        {"type": "text", "text": "Attached file 1, a.png:"},
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "QUJD"}}, {"type": "text", "text": "hello"}]}])
    gateway = providers.Gateway('openrouter', "k", "some/model", "s", [])
    gateway.add_user("hello", shown)
    check("in the form OpenRouter and Kilo take", gateway.messages[1]["content"][1] == {
        "type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}} and gateway.messages[1]["content"][2]["text"] == "hello")
    gateway._drop_pictures()
    check("a model that refuses pictures still hears the words", "hello" in gateway.messages[1]["content"] and "QUJD" not in str(gateway.messages))
    providers._about[providers.OLLAMA_URL, "eyes"] = {"sees": True, "tools": True, "room": 0}
    providers._about[providers.OLLAMA_URL, "blind"] = {"sees": False, "tools": True, "room": 0}
    local, blind = (providers.Ollama(name, "s", []) for name in ("eyes", "blind"))
    local.add_user("hello", shown)
    local.add_results([providers.Result(providers.Call("1", "look", {}), "a picture", image_png="REVG")])
    check("in the form a local model takes", local.sees_images and local.messages[1] == {
        "role": "user", "content": "Attached file 1, a.png:\nhello", "images": ["QUJD"]} and local.messages[3]["images"] == ["REVG"], local.messages)
    check("a local model without eyes is not sent any", not blind.sees_images)


for part in (attached, papers_read, measured, nothing_attached, seen_while_working, from_any_place, pictures_with_the_request):
    common.section(part)
common.finish()
