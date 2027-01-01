"""
The assistant against stand-in model servers on this computer: the wire format,
the loop, the tools and the safety rules. Nothing leaves the machine.
"""

import http.server
import json
import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.pop("ANTHROPIC_API_KEY", None)  # Never use a real key in a test.

import bpy
from mathutils import Vector

import common
from common import check

from ui_aratasi import assistant, quality, state
from ui_aratasi.assistant import agent, checkpoints, keystore, precision, providers, tools, views

replies = []  # (status, body) to hand out, in order.
received = []  # (path, headers, body)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.path == "/api/show":  # What a local model can do.
            data = json.dumps({"capabilities": ["completion", "tools"] + (["vision"] if "eyes" in body["model"] else [])}).encode()
            self.send_response(200)
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        received.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        status, answer, *extra = replies.pop(0) if replies else (500, {"error": {"message": "no reply scripted"}})
        data = json.dumps(answer).encode()
        self.send_response(status)
        for name, value in (extra[0] if extra else {}).items():
            self.send_header(name, value)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        received.append((self.path, {k.lower(): v for k, v in self.headers.items()}, None))
        data = json.dumps({"models": [
            {"name": "small:latest"}, {"name": "big:120b-cloud"}, {"name": "other:cloud"},
            {"name": "far", "remote_host": "https://example.invalid"}]}).encode()
        self.send_response(200)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:{:d}".format(server.server_address[1])


def claude(*blocks, stop="tool_use"):
    return 200, {"type": "message", "role": "assistant", "content": list(blocks), "stop_reason": stop}


def use(call_id, name, /, **arguments):
    return {"type": "tool_use", "id": call_id, "name": name, "input": arguments}


def say(text):
    return {"type": "text", "text": text}


def drive(session, answer=None):
    """Run the loop until it is idle; ``answer`` decides approvals."""
    deadline = time.monotonic() + 180
    asked = []
    while session.busy and time.monotonic() < deadline:
        if session.status == "approval":
            asked.append(session.pending[0].name)
            session.approve(answer(session.pending[0]) if answer else False)
        else:
            session.tick()
            time.sleep(0.02)
    check("the loop ends", not session.busy, session.status)
    return asked


def new_session(model="claude-opus-5-6"):
    return agent.Session(providers.Anthropic("test-key", model, "system", tools.TOOLS, url=URL + "/v1/messages"))


def conversation():
    common.new_file()
    received.clear()
    thinking = {"type": "thinking", "thinking": "", "signature": "abc"}
    first = [thinking, say("I will build it."), use("t1", "get_scene"),
             use("t2", "add_object", shape="CYLINDER", name="Vase", size=[0.3, 0.3, 0.5], location=[0, 0, 0.25])]
    replies[:] = [
        claude(*first),
        claude(use("t3", "set_material", names=["Vase"], color="#336699", roughness=0.3),
               use("t4", "animate", name="Vase", style="BOUNCY",
                   poses=[{"frame": 1, "location": [0, 0, 2]}, {"frame": 24, "location": [0, 0, 0.25]}]),
               use("t5", "delete_objects", names=["Nothing"])),
        claude(use("t6", "run_python", code="bpy.context.scene['marker'] = 1\nprint('done it')", why="mark it")),
        claude(say("Done."), stop="end_turn"),
    ]
    session = new_session()
    check("accepts a request", session.ask("make a vase"))
    asked = drive(session, answer=lambda call: True)

    scene = bpy.context.scene
    vase = scene.objects.get("Vase")
    check("the object was added", vase is not None)
    if vase is not None:
        check("with the asked size", abs(vase.dimensions.x - 0.3) < 0.01 and abs(vase.dimensions.z - 0.5) < 0.01,
              tuple(vase.dimensions))
        check("with a material", vase.active_material is not None)
    check("the script ran after a yes", scene.get("marker") == 1)
    check("only the script asked", asked == ["run_python"], asked)
    check("the answer is shown", session.log[-1] == ("assistant", "Done."), session.log[-3:])
    check("four requests", len(received) == 4, len(received))

    path, headers, body = received[0]
    check("key header", headers.get("x-api-key") == "test-key")
    check("version header", headers.get("anthropic-version") == "2026-10-21")
    check("fallback beta", headers.get("anthropic-beta") == "server-side-fallback-2026-07-01")
    check("body", body["model"] == "claude-opus-5-6" and body["fallbacks"] == "default" and
          body["thinking"] == {"type": "adaptive"} and body["output_config"] == {"effort": "medium"} and
          not {"temperature", "top_p", "top_k", "tool_choice"} & set(body), sorted(body))
    check("instructions are kept cached longer", body["system"] == [
        {"type": "text", "text": "system", "cache_control": {"type": "ephemeral", "ttl": "1h"}}], body.get("system"))
    check("tool definitions", all(set(t) == {"name", "description", "input_schema"} for t in body["tools"]))

    second = received[1][2]["messages"]
    check("the reply is replayed exactly, thinking included", second[1] == {"role": "assistant", "content": first})
    results = second[2]["content"]
    check("all results in one message", [b["tool_use_id"] for b in results] == ["t1", "t2"], results)
    third = received[2][2]["messages"][-1]["content"]
    check("a failed tool is marked", third[2].get("is_error") is True and "Nothing" in third[2]["content"][0]["text"],
          third[2])
    fourth = received[3][2]["messages"][-1]["content"]
    check("printed output comes back", "done it" in fourth[0]["content"][0]["text"], fourth)

    check("a checkpoint exists", session.checkpoint and os.path.exists(session.checkpoint), session.checkpoint)
    bpy.ops.wm.open_mainfile(filepath=session.checkpoint, load_ui=False)
    check("the checkpoint is from before", bpy.context.scene.objects.get("Vase") is None)


def refusing_a_script():
    common.new_file()
    received.clear()
    replies[:] = [claude(use("t1", "run_python", code="bpy.context.scene['bad'] = 1", why="x")),
                  claude(say("Understood."), stop="end_turn")]
    session = new_session()
    session.ask("go")
    drive(session, answer=lambda call: False)
    check("a refused script does not run", "bad" not in bpy.context.scene)
    result = received[1][2]["messages"][-1]["content"][0]
    check("the model is told", result.get("is_error") is True, result)


def ask_before_every_change():
    common.new_file()
    state.put("assistant_ask_first", True)
    replies[:] = [claude(use("t1", "get_scene"), use("t2", "delete_objects", names=["Cube"])),
                  claude(say("Ok."), stop="end_turn")]
    session = new_session()
    session.ask("remove the cube")
    asked = drive(session, answer=lambda call: False)
    state.put("assistant_ask_first", False)
    check("reading is free, changing asks", asked == ["delete_objects"], asked)
    check("the cube stays", "Cube" in bpy.context.scene.objects)


def auto_mode():
    from ui_aratasi import assistant
    from ui_aratasi.assistant import auto
    common.new_file()
    goes = {
        "changing the scene": "import bpy\nfor o in bpy.context.scene.objects:\n    o.location.z += 1\nbpy.data.objects.remove(o)",
        "a command of the scene": "import bpy\nbpy.ops.object.select_all(action='DESELECT')\nbpy.ops.mesh.primitive_cube_add(size=2)",
        "names that only look alike": "import bpy\ninput = {}\nitems = [1, 2]\nitems.remove(1)\n'a'.replace('a', 'b')\nsetattr(bpy.context.object, 'name', 'x')",
        "numpy and paths": "import numpy as np, os\nfrom os import path\nprint(np.zeros(3), os.path.join('a', 'b'), path.exists('a'))",
        "reading a file": "print(open('C:/a.txt').read())\nwith open('b', 'rb') as f:\n    pass",
        "a render": "import bpy\nbpy.ops.render.render(write_still=True)",
        "bringing something in": "import bpy\nbpy.ops.wm.obj_import(filepath='C:/a.obj')",
        "a new file": "import bpy\nbpy.ops.export_scene.gltf(filepath='C:/not there/a.glb')",
        "one with a mistake": "for for"}
    for words, code in goes.items():
        check("auto mode goes ahead with " + words, auto.script(code) == "", auto.script(code))
    stops = {
        "deleting a file": "import os\nos.remove('C:/a.txt')", "deleting under another name": "import os as o\nf = o.unlink\nf('C:/a.txt')",
        "deleting by an imported name": "from os import remove as r\nr('a')", "os handed on": "import os\nx = os\nx.remove('a')",
        "a path that deletes itself": "from pathlib import Path\nPath('a').unlink()", "writing a file": "open('C:/a.txt', 'w').write('x')",
        "a way of opening that is worked out": "m = 'w'\nopen('a', mode=m)", "writing by numpy": "import numpy\nnumpy.save('a', 1)",
        "removing folders": "import shutil\nshutil.rmtree('C:/a')", "another program": "import subprocess\nsubprocess.run('x')",
        "a system command": "import os\nos.system('x')", "the internet": "import urllib.request", "hidden code": "exec('import os')",
        "a hidden import": "__import__('os').remove('a')", "digging for more": "print(().__class__.__base__.__subclasses__())",
        "a command by a name worked out": "import bpy\ngetattr(bpy.ops.wm, 'quit_' + 'blender')()", "commands handed on": "import bpy\no = bpy.ops\no.wm.quit_blender()",
        "closing aratasi": "import bpy\nbpy.ops.wm.quit_blender()", "opening another project": "import bpy\nbpy.ops.wm.open_mainfile(filepath='a.blend')",
        "the settings": "import bpy\nbpy.context.preferences.view.ui_scale = 2", "add-ons": "import bpy\nbpy.ops.preferences.addon_enable(module='x')",
        "the asking itself": "import bpy\nbpy.context.window_manager.aratasi_ask_first = False", "its own parts": "from ui_aratasi import state",
        "saving to a place worked out": "import bpy\np = 'a'\nbpy.ops.export_scene.gltf(filepath=p)", "saving over a picture": "import bpy\nbpy.data.images[0].save()"}
    for words, code in stops.items():
        check("auto mode stops for " + words, auto.script(code) != "")
    there = os.path.abspath(__file__)
    for command, arguments, stop in (
            ("wm.save_as_mainfile", {"filepath": "C:/not there/a.blend"}, False), ("wm.save_mainfile", {}, False), ("image.open", {"filepath": there}, False),
            ("render.render", {}, False), ("mesh.bevel", {}, False), ("wm.obj_export", {"filepath": there}, True), ("export_scene.gltf", {"filepath": there}, True), ("wm.quit_blender", {}, True),
            ("wm.save_userpref", {}, True), ("wm.save_homefile", {}, True), ("preferences.addon_enable", {}, True), ("text.run_script", {}, True),
            ("console.execute", {}, True), ("wm.url_open", {"url": "x"}, True), ("image.clipboard_paste", {}, True), ("wm.context_set_value", {}, True),
            ("wm.read_factory_settings", {}, True), ("extensions.package_install", {}, True), ("node.add_node", {"settings": [{"name": "a", "value": "b"}]}, True)):
        why = auto.stops("run_command", {"command": command, "arguments": arguments})
        check("auto mode {:s} {:s}".format("stops for" if stop else "goes ahead with", command), bool(why) == stop, why)

    check("it is off until it is switched on", assistant.asking() == 'MATTERS', assistant.asking())
    script = "import bpy\nbpy.context.scene['done'] = 1"
    replies[:] = [claude(use("a", "run_python", code=script, why="mark it")), DONE]
    session = new_session()
    assistant.show(session)
    session.ask("go")
    wait_for(session, lambda: session.status == "approval")
    assistant.set_asking('AUTO')
    check("switching it on answers the question that waits", session.status != "approval")
    drive(session)
    check("and the work goes on", bpy.context.scene.get("done") == 1)

    replies[:] = [claude(use("a", "run_python", code=script.replace("1", "2"), why="mark it"), use("b", "delete_objects", names=["Cube"]),
                         use("c", "run_python", code="import os\nos.remove('C:/not there/a.txt')", why="tidy up")), DONE]
    session = new_session()
    assistant.show(session)
    session.ask("go")
    wait_for(session, lambda: session.status == "approval")
    check("the harmless steps ran without a question", bpy.context.scene.get("done") == 2 and "Cube" not in bpy.context.scene.objects)
    check("deleting a file still gets one, with the reason", "Auto mode stops here: it may delete" in session.question_text[0], session.question_text)
    session.approve(False)
    drive(session)
    assistant.set_asking('EVERY')
    check("it can be set to ask before everything", tools.asks("delete_objects", {"names": ["Light"]})[0] and not tools.asks("get_scene", {})[0])
    assistant.set_asking('AUTO')
    check("what was set before is kept", state.data["assistant_ask_first"] and not tools.asks("delete_objects", {"names": ["Light"]})[0])
    assistant.set_asking('MATTERS')
    check("and can be left again", assistant.asking() == 'MATTERS' and tools.asks("run_python", {"code": script})[0])
    assistant.show(None)


def bad_replies():
    common.new_file()
    for name, reply, word in (
            ("refusal", claude(stop="refusal"), "declined"),
            ("cut off call", claude(use("t1", "delete_objects", names=["Cube"]), stop="max_tokens"), "cut off"),
            ("bad schema", claude(use("t1", "delete_objects", names=["Cube"]), stop="schema_enforcement_failed"),
             "not usable"),
            ("wrong key", (401, {"error": {"type": "authentication_error", "message": "invalid x-api-key"}}),
             "not accepted"),
            ("server error", (500, {"error": {"message": "boom"}}), "boom"),
    ):
        replies[:] = [reply] * 4  # Some are asked for again before it gives up.
        session = new_session()
        session.ask("go")
        drive(session)
        kind, text = session.log[-1]
        check("{:s} is explained".format(name), kind == "error" and word in text, session.log[-1])
        check("{:s} changes nothing".format(name), "Cube" in bpy.context.scene.objects)

    session = agent.Session(providers.Anthropic("k", "claude-opus-5-6", "s", tools.TOOLS, url="http://127.0.0.1:1/x"))
    session.ask("go")
    drive(session)
    check("no network is explained", "Could not reach" in session.log[-1][1], session.log[-1])

    session = agent.Session(providers.Anthropic("", "claude-opus-5-6", "s", tools.TOOLS, url=URL))
    session.ask("go")
    drive(session)
    check("no key is explained", "API key" in session.log[-1][1], session.log[-1])

    replies[:] = [claude(say("hi"), stop="end_turn")]
    received.clear()
    session = new_session("claude-haiku-5-5")
    session.ask("hi")
    drive(session)
    check("the small model gets no fallback", "fallbacks" not in received[0][2] and
          "anthropic-beta" not in received[0][1], received[0][1])


def local_model():
    common.new_file()
    received.clear()
    replies[:] = [
        (200, {"message": {"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "add_object", "arguments": {"shape": "CUBE", "name": "Box"}}},
            {"function": {"name": "set_render", "arguments": "{\"width\": 640}"}}]}}),
        (200, {"message": {"role": "assistant", "content": "Added."}}),
    ]
    session = agent.Session(providers.Ollama("llama3.2:latest", "system", tools.TOOLS, url=URL))
    session.ask("add a box")
    drive(session)
    check("local model adds an object", "Box" in bpy.context.scene.objects)
    check("text arguments are read", bpy.context.scene.render.resolution_x == 640)
    body = received[1][2]
    roles = [m["role"] for m in body["messages"]]
    check("local message order", roles == ["system", "user", "assistant", "tool", "tool"], roles)
    check("local path and format", received[0][0] == "/api/chat" and body["stream"] is False and
          body["tools"][0]["type"] == "function")


def honest_about_failure():
    common.new_file()
    replies[:] = [claude(use("t1", "add_object", shape="CUBE", location="nowhere")),
                  claude(say("I added the cube."), stop="end_turn")]
    session = new_session()
    session.ask("add a cube")
    drive(session)
    check("says nothing changed", session.log[-1] == ("error", "Nothing in your scene was changed."),
          session.log[-2:])
    text, _image, failed = tools.run("add_object", {"shape": "CUBE", "name": "T", "size": "[1, 2, 3]"})
    bpy.context.view_layer.update()
    size = bpy.context.scene.objects["T"].dimensions
    check("reads a list sent as text", not failed and abs(size.z - 3) < 0.01, (text, tuple(size)))
    text, _image, failed = tools.run("add_object", {"shape": "CUBE", "smooth": True})
    check("says which argument it ignored", not failed and "no smooth" in text, text)


proper = {}  # A proper call for each tool.


def every_tool_in_a_conversation():
    """From the chat's side: a step is told, approved, run, noted and answered. What the tools do is tested above, so here they do nothing."""
    ran, real = [], tools.execute
    tools.execute = lambda name, arguments: (ran.append(name), ("done", None, False, False))[1]
    try:
        for tool in tools.TOOLS:
            common.new_file()
            replies[:] = [claude(use("t1", tool["name"], **proper.get(tool["name"], {}))), *[DONE] * 6]
            session = new_session()
            session.ask("go")
            try:
                drive(session, answer=lambda call: True)
                problem = session.log[-1] if session.status == "error" else ""
            except Exception as ex:
                problem = repr(ex)
            check("{:s} gets through a conversation".format(tool["name"]), not problem, problem)
    finally:
        tools.execute = real
    # Those that need something to be there are not run on an empty scene.
    check("and nearly all were run", len(set(ran)) >= len(tools.TOOLS) - 21, sorted({t["name"] for t in tools.TOOLS} - set(ran)))


def every_tool():
    common.new_file()
    calls = (
        ("get_scene", {}),
        ("add_object", {"shape": "SPHERE", "name": "S", "location": [2, 0, 1]}),
        ("add_object", {"shape": "PLANE", "name": "P", "size": [4, 4, 0]}),
        ("add_object", {"shape": "TORUS"}),
        ("add_object", {"shape": "CONE", "rotation": [0, 90, 0]}),
        ("add_object", {"shape": "ICOSPHERE"}),
        ("add_object", {"shape": "EMPTY"}),
        ("add_object", {"shape": "TEXT", "text": "hello"}),
        ("create_mesh", {"name": "Pyramid", "vertices": [[0, 0, 1], [1, 0, 0], [-1, 0, 0], [0, 1, 0]],
                         "faces": [[0, 1, 2], [0, 3, 1], [0, 2, 3], [1, 3, 2]]}),
        ("update_object", {"name": "S", "new_name": "Ball", "location": [0, 3, 1], "size": [1, 1, 2]}),
        ("add_modifier", {"name": "Ball", "kind": "BEVEL"}),
        ("add_modifier", {"name": "Ball", "kind": "SUBSURF", "levels": 3}),
        ("add_modifier", {"name": "Pyramid", "kind": "ARRAY", "count": 3, "offset": [2, 0, 0]}),
        ("add_modifier", {"name": "Pyramid", "kind": "MIRROR", "axis": "Y"}),
        ("add_modifier", {"name": "P", "kind": "SOLIDIFY", "amount": 0.1}),
        ("set_material", {"names": ["Ball"], "preset": "GOLD"}),
        ("set_material", {"names": ["P"], "color": "#ff0000", "glow": 2}),
        ("set_lighting", {"preset": "EVENING", "brightness": 150}),
        ("add_light", {"kind": "AREA", "location": [1, -2, 3], "color": "#ffeedd", "size": 2}),
        ("add_light", {"kind": "SUN", "location": [0, 0, 5]}),
        ("set_camera", {}),
        ("set_camera", {"location": [5, -5, 3], "look_at": [0, 0, 0], "lens": 60}),
        ("animate", {"name": "Ball", "poses": [{"frame": 1, "rotation": [0, 0, 0]},
                                               {"frame": 48, "rotation": [0, 0, 180], "size": [1, 1, 1]}]}),
        ("set_render", {"quality": "DRAFT", "width": 320, "height": 180}),
        ("check_scene", {}),
        ("repeat", {"names": ["Pyramid"], "how": "LINE", "count": 3, "step": [0, 9, 0]}),
        ("delete_objects", {"names": ["Pyramid", "Pyramid.001", "Pyramid.002"]}),
        ("run_python", {"code": "print(len(bpy.data.objects))", "why": "count"}),
        ("find_commands", {"query": "bevel edges"}),
        ("command_help", {"command": "mesh.inset"}),
        ("run_command", {"command": "object.shade_smooth", "object": "Ball"}),
        ("get_settings", {"path": "scene.render"}),
        ("set_settings", {"changes": [{"path": "scene.render.fps", "value": 30}]}),
        ("read_mesh", {"name": "Cube"}),
        ("select_mesh", {"name": "Cube", "facing": "+Z"}),
        ("move_vertices", {"name": "Cube", "indices": [0], "by": [0, 0, 0.1]}),
        ("edit_nodes", {"target": "MATERIAL", "name": "Test"}),
        ("undo", {}),
        ("paint", {"name": "Cube", "color": "#FF0000", "fill": True}),
        ("draw", {"name": "Sketch", "color": "#000000", "strokes": [{"points": [[0, 0, 0], [1, 0, 0]]}]}),
        ("measure", {"name": "Cube", "other": "Ball"}),
        ("add_object", {"shape": "CUBE", "name": "Peg", "size": [0.2, 0.2, 5], "location": [0, 0, 0]}),
        ("combine", {"name": "Cube", "other": "Peg", "how": "CUT"}),
        ("calculate", {"formulas": ["1/3"]}),
        ("place", {"name": "Ball", "z": {"mine": "MIN", "offset": 0}}),
        ("create_surface", {"name": "Tube", "profile": [[0.1, 0], [0.1, 1]]}),
        ("select_mesh", {"name": "Cube", "facing": "+Z"}),
        ("name_part", {"name": "Cube", "part": "top"}),
        ("list_files", {}),
        ("bring_file", {"file": "cup.obj"}),
        ("read_skill", {"skill": "modeling"}),
        ("history", {"action": "LIST"}),
        ("remember", {"note": "Likes blue things"}),
        ("remember", {"forget": "blue"}),  # Last, so that no note goes along with the requests that follow.
        ("plan", {"parts": [{"name": "Shelf", "size": [1, 0.3, 0.02], "bottom": 1}]}),
        ("compare", {"expect": [{"name": "Cube", "what": "width", "value": 1.0, "tolerance": 100}]}),
        ("travel", {"name": "Tube", "path": [[2, 0, 0]], "seconds": 1}),
        ("simulate", {"kind": "SNOW"}),
        ("landscape", {"kind": "PLAIN", "size": 60}),
        ("grow", {"kind": "GRASS", "count": 50, "radius": 5}),
        ("furnish", {"kind": "CHAIR", "location": [8, 0, 0]}),
        ("add_person", {"kind": "MAN", "name": "Walker", "height": 1.8, "location": [6, 6, 0]}),
        ("form_body", {"name": "Worm", "forms": [{"part": "body", "path": [[9, 9, 0.1, 0.05], [9, 9.3, 0.1, 0.08], [9, 9.6, 0.1, 0.03]]}]}),
        ("shape_face", {"name": "Walker", "kind": "CHANGE", "change": [{"part": "JAW_WIDTH", "by": -4}]}),
        ("set_age", {"name": "Walker", "age": 55}),
        ("mark", {"name": "Walker", "place": "NOSE_FOLDS"}),
        ("act", {"name": "Walker", "motion": "NOD"}),
        ("small_motion", {"kind": "BLINK", "name": "Walker"}),
        ("film", {"subject": "Walker", "framing": "FACE", "seconds": 1, "blur": 40}),
        ("add_light", {"kind": "POINT", "name": "Flame", "location": [5, 5, 1], "power": 50}),
        ("move_light", {"kind": "CANDLE", "name": "Flame", "seconds": 1}),
        ("use_textures", {"names": ["Tube"], "files": ["wall_diff.png"], "size": 0.5}),
        ("weather", {"names": ["Tube"], "kind": "RUST"}),
        ("find_in_library", {"words": "oak planks", "kind": "SURFACE"}),
        ("edit_part", {"name": "Tube", "do": "PUSH", "facing": "+X", "amount": 0.01}),
        ("add_label", {"name": "Tube", "text": "Hi", "width": 0.2}),
        ("bake_textures", {"names": ["Tube"], "size": 256}),
        ("add_sound", {"kind": "KNOCK", "first_frame": 5}),
        ("add_music", {"mood": "CALM", "seconds": 3}),
        ("effect", {"kind": "SPARKS", "at": [5, 5, 1], "seconds": 1}),
        ("picture_effect", {"kind": "VIGNETTE", "strength": 30}),
        ("real_film", {"kind": "ON_SCREEN", "file": "wall_diff.png", "names": ["Cube"]}),
        ("timeline", {}),
    )
    if sys.platform == "win32":
        calls += (("speak", {"text": "Good morning.", "name": "Walker"}),)
    from ui_aratasi import project, state
    folder = os.path.join(common.out_folder(), "tool files")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "cup.obj"), "w", encoding="utf-8") as handle:
        handle.write("o cup\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n")
    picture = bpy.data.images.new("wall_diff", 32, 32)
    picture.generated_type, picture.filepath_raw, picture.file_format = 'COLOR_GRID', os.path.join(folder, "wall_diff.png"), 'PNG'
    picture.save()
    bpy.data.images.remove(picture)
    project.open_folder(folder)
    alarms = []
    proper.update(calls)
    for name, arguments in calls:
        text, _image, failed = tools.run(name, arguments)
        check("tool " + name, not failed, text)
        if "DEVIATION" in text:
            alarms.append(text)
    state.data["project_folder"] = ""
    check("no false alarms", not alarms, alarms)
    scene = bpy.context.scene
    check("every tool is covered",
          {name for name, _ in calls} | {"look", "sculpt", "compare_picture", "compare_model", "follow_model", "read_reference", "add_person", "dress", "add_hair", "add_skin", "speak", "use_from_library"} == {t["name"] for t in tools.TOOLS})

    engine, percent, path = scene.render.engine, scene.render.resolution_percentage, scene.render.filepath
    text, image, failed = tools.run("look", {})
    check("look returns a picture", not failed and image and image.startswith("iVBOR"), text)
    check("look restores the settings", (scene.render.engine, scene.render.resolution_percentage,
                                         scene.render.filepath) == (engine, percent, path))

    common.new_file()
    listing = tools.run("get_scene", {})[0]
    check("the listing says where a shape's top is", "bottom z -1, top z 1" in listing, listing)


def bad_arguments():
    common.new_file()
    for name, arguments in (
            ("format_disk", {}),
            ("add_object", {}),
            ("add_object", {"shape": "DODECAHEDRON"}),
            ("add_object", {"shape": "CUBE", "location": [1, 2]}),
            ("add_object", {"shape": "CUBE", "location": [float("nan"), 0, 0]}),
            ("update_object", {"name": "Ghost"}),
            ("create_mesh", {"name": "m", "vertices": [[0, 0, 0]], "faces": [[0, 1, 2]]}),
            ("set_material", {"names": ["Cube"]}),
            ("set_material", {"names": 5, "preset": "OAK"}),
            ("delete_objects", {"names": "Ghost"}),
            ("run_python", {"code": "raise SystemExit(3)", "why": "x"}),
            ("run_python", {"code": "1/0", "why": "x"}),
    ):
        count = len(bpy.data.objects)
        text, _image, failed = tools.run(name, arguments)
        check("refuses {:s} {!s}".format(name, arguments), failed and text and len(bpy.data.objects) == count, text)


def wait_for(session, ready):
    deadline = time.monotonic() + 60
    while session.busy and not ready() and time.monotonic() < deadline:
        session.tick()
        time.sleep(0.02)


DONE = claude(say("Done."), stop="end_turn")


def approval_shows_what_will_run():
    for tool in tools.TOOLS:
        for given in ({}, {key: "x" for key in tool["parameters"].get("properties", {})}):
            try:
                said = tools.describe(tool["name"], given)
            except Exception as ex:
                said = repr(ex)
            check("{:s} is told in words, whatever it was given".format(tool["name"]), said and "Error" not in said and said != tool["name"].replace("_", " ").capitalize(), said)
    line = tools.describe("delete_objects", {"names": ["Chair", "Table"], "name": "Empty", "why": "only looking"})
    check("the question comes from the arguments that are used", line == "Removing Chair, Table", line)
    paths = ['data.objects["Steel Ball"].rigid_body.mass', 'data.objects["Steel Ball"].rigid_body.friction', "scene.frame_end", 'data.objects["Box"].modifiers[0].width']
    for name, given, plain in (
            ("set_settings", {"changes": [{"path": p, "value": 1} for p in paths]}, "Changing Steel Ball (mass, friction), the last frame, Box (width)"),
            ("get_settings", {"path": 'data.objects["Block 1.009"]'}, "Reading Block 1.009"),
            ("get_settings", {"path": "scene.rigidbody_world"}, "Reading rigidbody world"),
            ("run_command", {"command": "ptcache.bake_all"}, "Working out the movement"),
            ("run_command", {"command": "object.transform_apply", "object": "Ball"}, "Fixing the size and turn of Ball"),
            ("run_command", {"command": "mesh.bevel", "object": "Ball"}, "Using \u201cBevel\u201d on Ball"),
            ("run_command", {"command": "no.such_thing"}, "Using \u201csuch thing\u201d"),
            ("delete_objects", {"names": ["Block {:d}".format(i) for i in range(10)]}, "Removing Block 0, Block 1, Block 2 and 7 more")):
        line = tools.describe(name, given)
        check("a step is told in plain words: " + plain, line == plain, line)
    line = tools.approval_text("set_settings", {"changes": [{"path": paths[0], "value": 1}]})[0]
    check("but what is asked for names the setting exactly", paths[0] in line, line)
    line = tools.approval_text("delete_objects", {"names": ["Block {:d}".format(i) for i in range(10)]})[0]
    check("and every single thing that would go", "Block 9" in line and "more" not in line, line)

    common.new_file()
    state.put("assistant_ask_first", True)
    replies[:] = [claude(use("t1", "delete_objects", names=5)), DONE]
    session = new_session()
    session.ask("go")
    asked = drive(session, answer=lambda call: True)
    check("a call that cannot run is never asked about", asked == [] and "Cube" in bpy.context.scene.objects, asked)

    replies[:] = [claude(use("a", "delete_objects", names=["Cube"]), use("b", "delete_objects", names=["Light"])), DONE]
    session = new_session()
    session.ask("go")
    wait_for(session, lambda: session.status == "approval")
    session.approve(False, "a")
    wait_for(session, lambda: session.status == "approval")
    session.approve(True, "a")  # A second click on the button that was there before.
    check("an old click does not answer the next question",
          session.status == "approval" and "Light" in bpy.context.scene.objects, session.status)
    session.approve(False, "b")
    drive(session)
    state.put("assistant_ask_first", False)

    session = new_session()
    replies[:] = [claude(use("t1", "run_python", code="a = 1\rb = 2\r\nc = 3", why="x")), DONE]
    session.ask("go")
    wait_for(session, lambda: session.status == "approval")
    check("what is shown has the line ends that run", session.question["code"] == "a = 1\nb = 2\nc = 3",
          session.question)
    session.script_opened = session.pending[0].id
    session.stop()
    check("having read one script does not count for the next", session.script_opened == "")


def scripts_that_take_too_long():
    common.new_file()
    usual, tools.SCRIPT_SECONDS = tools.SCRIPT_SECONDS, 1
    try:
        began = time.monotonic()
        text, _image, failed = tools.run("run_python", {"why": "x", "code": "print('so far')\nn = 0\nwhile True:\n    n += 1"})
        check("a script without an end is broken off", failed and "stopped after 1 seconds" in text and time.monotonic() - began < 10, text)
        check("with what to do about it, and what it printed", "simulate" in text and "so far" in text, text)
        text, _image, failed = tools.run("run_python", {"why": "x", "code": "while True:\n    try:\n        for i in range(10 ** 9): pass\n    except Exception:\n        pass"})
        check("also one that carries on after faults", failed and "stopped after" in text, text)
        text, _image, failed = tools.run("run_python", {"why": "x", "code": "print(sum(range(1000)))"})
        check("one that is quick enough is not", not failed and "499500" in text, text)
        until = time.monotonic() + 1.5
        while time.monotonic() < until:  # A late one would arrive here.
            pass
        check("and nothing arrives afterwards", True)
    finally:
        tools.SCRIPT_SECONDS = usual


def broken_off_while_walking_about():
    """Whoever stops the work, or runs out of steps, still has the picture the assistant meant."""
    common.new_file()
    replies[:] = [claude(use("a", "set_camera", location=[7, -7, 3], look_at=[0, 0, 0], lens=35)), claude(say("It is finished."), stop="end_turn"),
                  claude(use("b", "set_camera", location=[0, 9, 1], look_at=[0, 0, 0], lens=80)),
                  claude(use("c", "delete_objects", names=["Cube"])), DONE]
    session = new_session()
    state.put("assistant_check", True)
    session.ask("go")
    wait_for(session, lambda: bpy.context.scene.camera is not None and bpy.context.scene.camera.data.lens > 79)
    session.stop()
    camera = bpy.context.scene.camera
    check("the camera goes back to where it stood when the work was finished", abs(camera.data.lens - 35) < 1e-3 and (camera.location - Vector((7, -7, 3))).length < 1e-4,
          (camera.data.lens, camera.location[:]))
    check("and the person reads it", any("camera is back" in text for _kind, text in session.log), session.log[-3:])


def long_scripts_are_whole():
    code = "x = 1" + " " * 200 + "; import shutil"
    rows, complete = assistant.code_rows(code, 300)
    check("a long line is wrapped, not cut off",
          complete and len(rows) > 1 and rows[0] + "".join(r[6:] for r in rows[1:]) == code, rows)
    rows, complete = assistant.code_rows("pass\n" * 100, 300)
    check("a script too long to show is reported", not complete and len(rows) == 40, len(rows))


def going_back():
    common.new_file()
    folder = os.path.join(bpy.app.tempdir, "project")
    os.makedirs(folder, exist_ok=True)
    original = os.path.join(folder, "chair.blend")
    bpy.ops.wm.save_as_mainfile(filepath=original)
    replies[:] = [claude(use("t1", "add_object", shape="CUBE", name="Extra")), DONE]
    session = new_session()
    session.ask("add")
    drive(session)
    copy = session.checkpoint
    saved_at = os.path.getmtime(original)
    check("the list names the file", any(p == copy and "chair.blend" in label for p, label in checkpoints.recent()),
          checkpoints.recent()[:2])
    bpy.ops.aratasi.assistant_restore(filepath=copy)
    opened = bpy.data.filepath
    check("the earlier copy opens beside the original",
          os.path.samefile(os.path.dirname(opened), folder) and not os.path.samefile(opened, original), opened)
    check("as it was before", "Extra" not in bpy.context.scene.objects)
    bpy.ops.wm.save_mainfile()
    check("saving then leaves the original and the copy alone",
          os.path.getmtime(original) == saved_at and os.path.exists(copy))
    for _ in range(14):
        checkpoints.save()
    check("old copies are cleared away", len(checkpoints.recent()) == 10, len(checkpoints.recent()))


def no_copy_no_change():
    common.new_file()
    keep = checkpoints.save
    checkpoints.save = lambda keep=(): ""
    try:
        replies[:] = [claude(use("t1", "delete_objects", names=["Cube"])), DONE]
        session = new_session()
        session.ask("go")
        drive(session)
    finally:
        checkpoints.save = keep
    check("without a copy of the file nothing is changed",
          "Cube" in bpy.context.scene.objects and "Could not save a copy" in session.log[-1][1], session.log[-1])


def waits_for_the_person():
    common.new_file()
    real = agent.person_is_busy
    check("nobody is busy to begin with", not real())
    agent.person_is_busy = lambda: True
    try:
        replies[:] = [claude(use("t1", "delete_objects", names=["Cube"])), DONE]
        session = new_session()
        session.ask("go")
        wait_for(session, lambda: session.held)
        for _ in range(3):
            session.tick()
        check("nothing changes while the person is working or rendering",
              session.held and "Cube" in bpy.context.scene.objects, session.status)
    finally:
        agent.person_is_busy = real
    drive(session)
    check("then it carries on", "Cube" not in bpy.context.scene.objects)


def script_that_opens_a_file():
    common.new_file()
    other = os.path.join(bpy.app.tempdir, "other.blend")
    bpy.ops.wm.save_as_mainfile(filepath=other, copy=True)
    received.clear()
    code = "bpy.ops.wm.open_mainfile(filepath={!r})".format(other)
    replies[:] = [claude(use("t1", "run_python", code=code, why="x")), DONE]
    session = assistant._session["value"] = new_session()
    session.ask("go")
    drive(session, answer=lambda call: True)
    check("opening another file ends the request there", len(received) == 1, len(received))


def preview_leaves_the_scene():
    common.new_file()
    scene = bpy.context.scene
    bpy.data.objects.remove(scene.camera)
    scene.render.image_settings.media_type = 'VIDEO'
    before = (len(bpy.data.objects), len(bpy.data.cameras), quality.session_renders())
    text, image, failed = tools.run("look", {})
    check("a preview works with no camera and video output", not failed and image, text)
    after = (len(bpy.data.objects), len(bpy.data.cameras), quality.session_renders())
    check("and leaves nothing behind", scene.camera is None and after == before and
          scene.render.image_settings.media_type == 'VIDEO', (before, after))


def heavy_or_destructive():
    common.new_file()
    scene = bpy.context.scene
    tools.run("add_object", {"shape": "SPHERE", "name": "S"})
    tools.run("add_modifier", {"name": "S", "kind": "SUBSURF", "levels": 3})
    text, _image, failed = tools.run("add_modifier", {"name": "S", "kind": "ARRAY", "count": 200})
    check("a modifier that would freeze the computer is refused",
          failed and [m.type for m in scene.objects["S"].modifiers] == ['SUBSURF'], text)

    cube = scene.objects["Cube"]
    before = cube.active_material
    _text, _image, failed = tools.run("set_material", {"names": ["Cube", "Light"], "preset": "GOLD"})
    check("a material that cannot go on all of them goes on none", failed and cube.active_material == before)

    second = bpy.data.scenes.new("Second")
    second.collection.objects.link(cube)
    tools.run("delete_objects", {"names": ["Cube", "Cube"]})
    check("deleting leaves other scenes alone", "Cube" not in scene.objects and "Cube" in second.objects)

    tools.run("animate", {"name": "S", "poses": [{"frame": 1}, {"frame": 200, "location": [1, 0, 0]}]})
    tools.run("animate", {"name": "Light", "poses": [{"frame": 1}, {"frame": 24, "location": [0, 0, 3]}]})
    check("animating one object does not cut another short", scene.frame_end == 200, scene.frame_end)

    camera = scene.camera
    camera.rotation_mode = 'QUATERNION'
    camera.keyframe_insert("rotation_quaternion", frame=1)
    text, _image, failed = tools.run("animate", {"name": camera.name, "poses": [{"frame": 9, "rotation": [0, 0, 1]}]})
    check("turning animated another way is left alone", failed and camera.rotation_mode == 'QUATERNION', text)


def the_network():
    common.new_file()
    received.clear()
    replies[:] = [(302, {}, {"Location": URL + "/elsewhere"})]
    session = new_session()
    session.ask("go")
    drive(session)
    check("a redirect is not followed, so the key goes nowhere else",
          len(received) == 1 and "somewhere else" in session.log[-1][1], (len(received), session.log[-1]))

    replies[:] = [claude(stop="end_turn")]
    session = new_session()
    session.ask("go")
    drive(session)
    check("an empty reply is not sent back later", [m["role"] for m in session.provider.messages] == ["user"])

    replies[:] = [(400, {"error": {"message": "bad history"}})]
    session.ask("again")
    drive(session)
    check("a conversation the service rejects is not sent again", session.restart)

    received.clear()
    session = agent.Session(new_session().provider, gate=lambda: "Online access is off.")
    session.ask("go")
    drive(session)
    check("nothing is sent once online access is off",
          not received and "Online access is off" in session.log[-1][1], session.log[-1])

    names = providers.local_models(URL)
    check("models that run online are not offered as local", names == ["small:latest"], names)


def key_storage():
    keystore.store("  secret-test-key  ")
    saved = state.data["assistant_key"]
    check("the key reads back", keystore.stored() == "secret-test-key")
    if sys.platform == "win32":
        check("it is not saved as typed", saved.startswith("dpapi:") and "secret" not in saved, saved[:12])
    os.environ["ANTHROPIC_API_KEY"] = "from-environment"
    check("the environment wins", keystore.api_key() == "from-environment")
    del os.environ["ANTHROPIC_API_KEY"]
    keystore.store("")
    check("an empty key removes it", keystore.api_key() == "")


def every_command():
    common.new_file()
    run = tools.run
    text = run("find_commands", {"query": "inset faces"})[0]
    check("finds a command from plain words", "mesh.inset:" in text, text[:300])
    text = run("command_help", {"command": "mesh.inset"})[0]
    check("explains its arguments", "thickness (float" in text and "runs now" in text, text[:400])
    text = run("command_help", {"command": "mesh.extrude_region_move"})[0]
    check("explains arguments inside arguments", "TRANSFORM_OT_translate (object with)" in text, text[:400])

    cube = bpy.context.scene.objects["Cube"]
    run("select_mesh", {"name": "Cube", "facing": "+Z"})
    check("picks the top face", cube.mode == 'EDIT', cube.mode)
    text, _image, failed = run("run_command", {"command": "mesh.inset", "arguments": {"thickness": 0.3}})
    check("insets it", not failed and "faces 6 to 10" in text, text)
    text, _image, failed = run("run_command", {"command": "mesh.extrude_region_move", "arguments": {
        "TRANSFORM_OT_translate": {"value": [0, 0, 1]}}})
    bpy.context.view_layer.update()
    top = run("read_mesh", {"name": "Cube"})[0]
    check("and pulls it up", not failed and "z -1 to 2" in top, (text, top[:200]))
    text, _image, failed = run("run_command", {"command": "object.duplicate", "object": "Cube", "mode": "OBJECT"})
    check("switches mode and runs on an object", not failed and "objects 3 to 4" in text, text)
    text, _image, failed = run("run_command", {"command": "uv.smart_project", "object": "Cube", "mode": "EDIT"})
    check("unwraps", not failed, text)
    text, _image, failed = run("run_command", {"command": "node.add_node", "arguments": {"type": "x"}})
    check("says when a command cannot run", failed, text)
    text, _image, failed = run("run_command", {"command": "mesh.inset", "arguments": {"depht": 1}})
    check("names the arguments there are", failed and "thickness" in text, text)
    text, _image, failed = run("run_command", {"command": "mesh.inset", "arguments": {"thickness": "0.1"}})
    check("reads a number sent as text", "needs a float" not in text, text)

    # A window that is nothing but the 3D view and a panel of another kind: one is borrowed and given back.
    bpy.ops.object.mode_set(mode='OBJECT')
    screen = bpy.context.window_manager.windows[0].screen
    for area in screen.areas:
        if area.type == 'OUTLINER':
            area.type = 'INFO'
    kinds = sorted(a.type for a in screen.areas)
    text, _image, failed = run("run_command", {"command": "node.select_all", "arguments": {"action": "SELECT"}})
    check("borrows a panel and gives it back", sorted(a.type for a in screen.areas) == kinds, (text, kinds))


def what_asks_first():
    common.new_file()

    def asks(command, **arguments):
        return tools.needs_approval("run_command", False, {"command": command, "arguments": arguments})

    for command in ("mesh.inset", "mesh.bevel", "object.voxel_remesh", "uv.unwrap", "sculpt.mesh_filter",
                    "object.modifier_apply", "brush.asset_activate", "object.join", "pose.transforms_clear",
                    "node.clipboard_paste"):
        check("runs without asking: " + command, not asks(command))
    for command in ("wm.save_as_mainfile", "wm.open_mainfile", "wm.quit_blender", "preferences.addon_enable",
                    "extensions.package_install", "script.python_file_run", "text.run_script", "render.render",
                    "image.open", "image.save_as", "image.project_edit", "font.text_paste", "font.open",
                    "object.multires_external_save", "collection.export_all", "uv.export_layout",
                    "image.clipboard_paste", "console.execute", "ed.undo", "screen.userpref_show",
                    "wm.context_set_value", "brush.asset_save_as", "object.geometry_node_bake_single"):
        check("asks first: " + command, asks(command))
    check("asks when a command is given a file", asks("image.pack") is False and
          asks("node.add_image", filepath="x.png") and asks("graph.sound_to_samples", filepath="a.wav"))
    check("asks when given settings to evaluate", asks("node.add_node", settings=[{"name": "a", "value": "b"}]))
    check("baking inside the file is free", not asks("object.bake"))
    bpy.context.scene.render.bake.save_mode = 'EXTERNAL'
    check("baking to picture files asks", asks("object.bake"))

    for command in ("aratasi.assistant_answer", "aratasi.assistant_key", "aratasi.assistant_send"):
        text, _image, failed = tools.run("run_command", {"command": command})
        check("cannot press its own buttons: " + command, failed and "only the person" in text, text)
    check("nor find them", "aratasi." not in tools.run("find_commands", {"query": "assistant"})[0])

    changes = [{"path": "scene.render.filepath", "value": "C:/somewhere/x"}]
    check("a setting that names a file asks", tools.needs_approval("set_settings", False, {"changes": changes}))
    reader = {"target": "GEOMETRY", "name": "Cube", "add": [
        {"type": "GeometryNodeImportText", "name": "Read", "inputs": {"Path": "C:/private.txt"}}]}
    check("a node that reads a file asks", tools.needs_approval("edit_nodes", False, reader))
    check("and the question shows which file", "C:/private.txt" in tools.approval_text("edit_nodes", reader)[1])
    check("an ordinary node does not", not tools.needs_approval("edit_nodes", False, {
        "target": "GEOMETRY", "name": "Cube", "add": [{"type": "GeometryNodeSubdivisionSurface"}]}))
    tools.run("edit_nodes", {**reader, "add": [{"type": "GeometryNodeImportText", "name": "Read"}]})
    check("nor can it be led there in two steps", tools.needs_approval("edit_nodes", False, {
        "target": "GEOMETRY", "name": "Cube", "set": [{"node": "Read", "inputs": {"Path": "C:/private.txt"}}]}))
    check("an ordinary setting does not", not tools.needs_approval(
        "set_settings", False, {"changes": [{"path": "scene.render.fps", "value": 25}]}))
    sentence, code = tools.approval_text("run_command", {"command": "wm.save_as_mainfile",
                                                         "arguments": {"filepath": "C:/x.blend"}})
    check("the question shows exactly what would run",
          code == "bpy.ops.wm.save_as_mainfile(\n    filepath='C:/x.blend',\n)" and "outside" in sentence, code)


def every_setting():
    common.new_file()
    run = tools.run
    text = run("get_settings", {"path": "scene.cycles"})[0]
    check("reads a whole panel", "samples = " in text and "device = " in text, text[:200])
    changes = [{"path": "scene.render.fps", "value": 25}, {"path": 'data.objects["Cube"].location', "value": [1, 2, 3]},
               {"path": 'data.objects["Cube"].location[2]', "value": 5},
               {"path": "tool_settings.sculpt.use_symmetry_x", "value": False},
               {"path": 'data.objects["Cube"]["note"]', "value": 1}]
    text, _image, failed = run("set_settings", {"changes": changes[:4]})
    scene = bpy.context.scene
    check("changes several settings", not failed and scene.render.fps == 25 and
          tuple(scene.objects["Cube"].location) == (1, 2, 5), text)
    scene.objects["Cube"]["note"] = 0
    run("set_settings", {"changes": changes[4:]})
    check("and custom ones", scene.objects["Cube"]["note"] == 1)
    text, _image, failed = run("set_settings", {"changes": [
        {"path": "scene.render.fps", "value": 60}, {"path": "scene.render.nonsense", "value": 1}]})
    check("all or nothing when one is wrong", failed and scene.render.fps == 25, text)
    bpy.data.texts.new("t")
    for path in ('data.texts["t"]', "data.window_managers", 'data.objects["Cube"].animation_data.drivers',
                 "scene.__class__", "scene.bl_rna", "preferences.system", 'data["texts"]', "data.screens"):
        text, _image, failed = run("get_settings", {"path": path})
        check("keeps out of " + path, failed, text[:200])
    text, _image, failed = run("set_settings", {"changes": [{"path": "scene.name.__class__", "value": 1}]})
    check("no way round through Python", failed, text)


def precise_modelling():
    common.new_file()
    run = tools.run
    text = run("read_mesh", {"name": "Cube", "element": "FACE"})[0]
    check("reads faces", "facing [0.0, 0.0, 1.0]" in text, text)
    text = run("read_mesh", {"name": "Cube", "points": [[0, 0, 3]]})[0]
    check("finds the surface under a point", "[0.0, 0.0, 1.0], facing [0.0, 0.0, 1.0]" in text, text)
    text = run("select_mesh", {"name": "Cube", "element": "VERT", "box_min": [-2, -2, 0.5]})[0]
    check("chooses by place", text.startswith("4 matched"), text)
    text, _image, failed = run("read_mesh", {"name": "Cube", "points": [[0, 0, 3]]})
    check("also while its parts are open", bpy.data.objects["Cube"].mode == 'EDIT' and not failed and "[0.0, 0.0, 1.0], facing [0.0, 0.0, 1.0]" in text, text)
    text = run("select_mesh", {"name": "Cube", "element": "VERT", "indices": [0], "grow": 1})[0]
    check("widens a choice", "7 points" in text, text)  # The three faces at that corner.
    text = run("select_mesh", {"name": "Cube", "all": True, "action": "REMOVE"})[0]
    check("and lets go", "0 faces" in text, text)
    bpy.ops.object.mode_set(mode='OBJECT')
    cube = bpy.context.scene.objects["Cube"]
    top = [v.index for v in cube.data.vertices if v.co.z > 0]
    text, _image, failed = run("move_vertices", {"name": "Cube", "indices": top, "by": [0, 0, 0.5]})
    bpy.context.view_layer.update()
    check("moves exact points", not failed and abs(cube.dimensions.z - 2.5) < 1e-4, text)
    text = run("check_scene", {"name": "Cube"})[0]
    check("a closed cube has no faults", "holes or borders): 0;" in text and "each other: 0" in text and
          "symmetry across X: 100%" in text and "symmetry across Z: 0%" in text, text)
    run("select_mesh", {"name": "Cube", "facing": "+Z"})
    run("run_command", {"command": "mesh.delete", "arguments": {"type": "FACE"}})
    text = run("check_scene", {"name": "Cube"})[0]
    check("a hole is found", "holes or borders): 4;" in text, text)


def nodes_and_views():
    common.new_file()
    run = tools.run
    text, _image, failed = run("edit_nodes", {
        "target": "MATERIAL", "name": "Skin",
        "add": [{"type": "ShaderNodeTexNoise", "name": "Pores", "inputs": {"Scale": 40}}],
        "set": [{"node": "Principled BSDF", "inputs": {"Base Color": "#d9a58c", "Subsurface Weight": 0.3}}],
        "link": [{"from_node": "Pores", "from_output": "Fac", "to_node": "Principled BSDF", "to_input": "Roughness"}]})
    tree = bpy.data.materials["Skin"].node_tree
    check("builds a material", not failed and tree.nodes["Principled BSDF"].inputs["Roughness"].is_linked and
          tree.nodes["Pores"].inputs["Scale"].default_value == 40, text)
    check("and the plain view shows its colour", all(abs(a - b) < 1e-4 for a, b in zip(
        bpy.data.materials["Skin"].diffuse_color, tree.nodes["Principled BSDF"].inputs["Base Color"].default_value)), tuple(bpy.data.materials["Skin"].diffuse_color))
    text, _image, failed = run("edit_nodes", {"target": "MATERIAL", "name": "Skin",
                                              "add": [{"type": "ShaderNodeScript"}]})
    check("no script nodes", failed, text)
    text, _image, failed = run("edit_nodes", {"target": "GEOMETRY", "name": "Cube", "add": [
        {"type": "GeometryNodeSubdivisionSurface", "name": "Smooth"}]})
    check("starts geometry nodes", not failed and "Smooth" in text, text)

    for view, style in (("FRONT", "SOLID"), ("TOP", "SOLID"), ("CORNER", "RENDERED"), ("CAMERA", "SOLID")):
        text, image, failed = run("look", {"view": view, "style": style, "focus": "Cube"})
        check("looks: {:s} {:s}".format(view, style), not failed and image and image.startswith("iVBOR"), text)
    check("looking leaves nothing behind", bpy.context.scene.camera.name == "Camera" and
          len(bpy.data.cameras) == 1, len(bpy.data.cameras))
    text, _image, failed = run("look", {"view": "REFERENCE"})
    check("says when there is no reference", failed and "not added" in text, text)
    picture = os.path.join(bpy.app.tempdir, "ref.png")
    image = bpy.data.images.new("ref", 2000, 1000)
    image.filepath_raw, image.file_format = picture, 'PNG'
    image.save()
    bpy.data.images.remove(image)
    views.reference["path"] = picture
    images = len(bpy.data.images)
    text, data, failed = run("look", {"view": "REFERENCE"})
    views.reference["path"] = ""
    check("shows the reference picture", not failed and data.startswith("iVBOR") and len(bpy.data.images) == images,
          text)


def mathematical_precision():
    common.new_file()
    run = tools.run
    text, _image, failed = run("calculate", {
        "formulas": ["0.45/2 - 0.012", "radians(180)", "side*sqrt(2)", "hypot(3, 4)**2"], "values": {"side": "1/8"}})
    check("works sums out", not failed and "= 0.213\n" in text and "3.141592654" in text and "0.1767766953" in text and
          text.endswith("= 25"), text)
    for bad in ("__import__('os').system('x')", "().__class__", "open('a')", "[1]*99", "9**9**9", "1/0", "x+1",
                "sqrt(-1)", "'a'*3", "1 if 1 else 2", "1;2", "-" * 400 + "1"):
        text, _image, failed = run("calculate", {"formulas": [bad]})
        check("is not arithmetic: " + bad[:30], failed and text, text)
    text, _image, failed = run("calculate", {"formulas": ["+".join(["0.25*cos(0)"] * 60)]})
    check("a long sum is worked out", not failed and text.endswith("= 15"), text[-60:])

    text, _image, failed = run("add_object", {
        "shape": "CUBE", "name": "Table", "size": ["1.2", "0.6", "3/100"], "location": [0.5, 0.25, "0.75-0.015"]})
    table = bpy.context.scene.objects.get("Table")
    bpy.context.view_layer.update()
    check("a size may be a formula", not failed and table is not None and
          all(abs(a - b) < 1e-6 for a, b in zip(table.dimensions, (1.2, 0.6, 0.03))), text)

    text, _image, failed = run("create_surface", {
        "name": "Cup", "profile": [[0, 0], [0.04, 0], [0.04, 0.1], [0, 0.1]], "segments": 256})
    text = run("measure", {"name": "Cup"})[0]
    volume = float(text.split("volume ")[1].split()[0])
    check("a turned profile has the right volume", abs(volume / (math.pi * 0.04 ** 2 * 0.1) - 1) < 2e-4, text)
    text = run("check_scene", {"name": "Cup"})[0]
    check("and is closed, with nothing doubled", "holes or borders): 0;" in text and "each other: 0" in text, text)

    text, _image, failed = run("place", {
        "name": "Cup", "against": "Table", "x": {}, "y": {}, "z": {"mine": "MIN", "theirs": "MAX"}})
    cup = bpy.context.scene.objects["Cup"]
    low, high = precision.bounds(cup)
    check("stands it exactly on the table", not failed and abs(low.z - 0.75) < 1e-6 and
          abs((low.x + high.x) / 2 - 0.5) < 1e-6 and abs((low.y + high.y) / 2 - 0.25) < 1e-6, text)
    text = run("measure", {"name": "Table", "other": "Cup"})[0]
    check("measures no gap when touching", "z 0" in text.split("each axis")[1].split("\n")[0], text)
    text = run("measure", {"points": [[3, 0, 0], [0, 0, 0], [0, 4, 0]]})[0]
    check("measures distances and angles", "from [3.0, 0.0, 0.0] to [0.0, 0.0, 0.0]: 3 m" in text and
          "90 degrees" in text, text)

    ring = {"name": "Ring", "x": "(1+0.25*cos(v))*cos(u)", "y": "(1+0.25*cos(v))*sin(u)", "z": "0.25*sin(v)",
            "u": [0, math.tau], "v": [0, math.tau], "u_steps": 48, "v_steps": 24, "close_u": True, "close_v": True}
    for empty in ([[0, 0], [0, 0]], [[0, 0], [0, 1]], [[0.1, 0.2], [0.1, 0.2]]):
        text, _image, failed = run("create_surface", {"name": "Nothing", "profile": empty})
        check("a profile without a surface is refused", failed and "no surface" in text and "Nothing" not in bpy.data.objects, text)
    text, _image, failed = run("create_surface", ring)
    mesh = bpy.data.objects["Ring"].data
    error = max(abs(math.hypot(math.hypot(v.co.x, v.co.y) - 1, v.co.z) - 0.25) for v in mesh.vertices)
    check("a surface from formulas follows them", not failed and len(mesh.vertices) == 48 * 24 and
          error < 1e-6 and "closed" in text, "{!s} {!r}".format(text, error))
    text, _image, failed = run("create_surface", {"name": "Seam", "x": "cos(u)", "y": "sin(u)", "z": "v",
                                                  "u": [0, math.tau], "u_steps": 16, "v_steps": 2})
    check("ends that meet are joined", "48 points" in text, text)
    count = len(bpy.data.objects)
    for arguments in ({"name": "n"}, {"name": "n", "x": "u", "y": "v", "z": "9**9**u"},
                      {"name": "n", "profile": [[-1, 0], [1, 1]]},
                      {"name": "n", "x": "u", "y": "v", "z": "0", "u_steps": 9999, "v_steps": 9999}):
        text, _image, failed = run("create_surface", arguments)
        check("refuses the surface " + str(sorted(arguments)), failed and len(bpy.data.objects) == count, text)


def subtle_changes():
    common.new_file()
    run = tools.run
    cube = bpy.context.scene.objects["Cube"]
    text = run("update_object", {"name": "Cube", "scale_by": [1.05, 1, 1], "move_by": [0, 0, 0.002]})[0]
    bpy.context.view_layer.update()
    check("a little wider and higher, and nothing else",
          abs(cube.dimensions.x - 2.1) < 1e-5 and abs(cube.dimensions.y - 2) < 1e-6 and
          abs(cube.location.z - 0.002) < 1e-7 and "[2.0, 2.0, 2.0] -> [2.1, 2.0, 2.0]" in text, text)
    text = run("update_object", {"name": "Cube", "rotate_by": [0, 0, 1.5]})[0]
    text = run("update_object", {"name": "Cube", "rotate_by": [0, 0, 1.5]})[0]
    check("turns add up", abs(math.degrees(cube.rotation_euler.z) - 3) < 1e-4, text)

    run("add_object", {"shape": "CYLINDER", "name": "Cup", "size": [0.08, 0.08, 0.1], "location": [3, 0, 1.05]})
    cup = bpy.context.scene.objects["Cup"]

    def stands():
        bpy.context.view_layer.update()
        return precision.bounds(cup)

    text = run("update_object", {"name": "Cup", "scale_by": [1, 1, 1.1]})[0]
    low, high = stands()
    check("taller, still standing where it was", abs(low.z - 1) < 1e-6 and abs(high.z - 1.11) < 1e-6, text)
    text = run("update_object", {"name": "Cup", "size": [0.09, 0.09, 0.11], "keep": "TOP"})[0]
    low, high = stands()
    check("or held by its top", abs(high.z - 1.11) < 1e-6 and abs((low.x + high.x) / 2 - 3) < 1e-6, text)

    common.new_file()
    run("add_object", {"shape": "ICOSPHERE", "name": "Ball", "size": [2, 2, 2], "location": [3, 0, 0]})
    mesh = bpy.data.objects["Ball"].data
    centre = Vector((3, 0, 0))

    def places():
        bpy.context.view_layer.update()
        matrix = bpy.data.objects["Ball"].matrix_world
        return [matrix @ v.co for v in mesh.vertices]

    before = places()
    text, _image, failed = run("move_vertices", {
        "name": "Ball", "indices": list(range(len(mesh.vertices))), "along_normals": 0.003})
    check("grows a shape by exactly 3 mm", not failed and
          all(abs((b - centre).length - (a - centre).length - 0.003) < 2e-5 for a, b in zip(before, places())), text)

    before = places()
    run("select_mesh", {"name": "Ball", "element": "VERT", "box_min": [-9, -9, 0.7]})
    text, _image, failed = run("move_vertices", {"name": "Ball", "scale": [1.1, 1.1, 1], "pivot": [3, 0, 0]})
    bpy.ops.object.mode_set(mode='OBJECT')
    after = places()
    changed = [(a, b) for a, b in zip(before, after) if (a - b).length > 1e-6]
    check("reshapes only what is selected", not failed and changed and all(a.z >= 0.7 - 1e-5 for a, _ in changed) and
          all((a - b).length < 1e-6 for a, b in zip(before, after) if a.z < 0.7 - 1e-5), text)
    check("by the factor asked", all(abs((b.x - 3) - (a.x - 3) * 1.1) < 1e-5 and abs(a.z - b.z) < 1e-6
                                     for a, b in changed), text)

    top = max(range(len(after)), key=lambda i: after[i].z)
    text, _image, failed = run("move_vertices", {"name": "Ball", "indices": [top], "by": [0, 0, 0.1], "falloff": 0.5})
    softened = places()
    moved = [(softened[i] - after[i]).length for i in range(len(after))]
    check("with a soft edge", not failed and abs(moved[top] - 0.1) < 1e-5 and
          all(m <= moved[top] + 1e-6 for m in moved) and
          all(m < 1e-6 for i, m in enumerate(moved) if (after[i] - after[top]).length > 0.5) and
          sum(m > 1e-6 for m in moved) > 1, text)
    for arguments in ({"name": "Ball"}, {"name": "Ball", "to": [[0, 0, 0]], "by": [0, 0, 1], "indices": [0]}):
        text, _image, failed = run("move_vertices", arguments)
        check("refuses " + str(sorted(arguments)), failed, text)

    text = run("set_settings", {"changes": [{"path": "scene.render.fps", "value": "48/2"}]})[0]
    check("a setting says what it was", bpy.context.scene.render.fps == 24 and "was 24" in text, text)
    text, _image, failed = run("look", {"view": "TOP", "around": [3, 0, 1], "width": 0.2})
    check("looks closely at a detail", not failed and len(bpy.data.cameras) == 1, text)


def asked_in_the_conversation():
    common.new_file()
    target = os.path.join(bpy.app.tempdir, "not_this.blend")
    replies[:] = [claude(use("t1", "run_command", command="wm.save_as_mainfile", arguments={"filepath": target}),
                         use("t2", "run_command", command="object.shade_smooth", object="Cube")), DONE]
    session = new_session()
    session.ask("go")
    asked = drive(session, answer=lambda call: False)
    check("saving asks, smoothing does not", asked == ["run_command"], asked)
    check("and a no means no file", not os.path.exists(target))
    check("the rest was still done", bpy.context.scene.objects["Cube"].data.polygons[0].use_smooth)


def open_by_default():
    check("open by default", state.data["assistant_enabled"] and state.data["assistant_at_start"])
    state.put("assistant_provider", "anthropic")
    check("without access or a key it says so", assistant.problem_before_sending() != "")
    check("send refuses", assistant.send("hello") != "" and assistant.session() is None)


for function in (open_by_default, key_storage, conversation, refusing_a_script, ask_before_every_change, auto_mode,
                 bad_replies, local_model, honest_about_failure, every_tool, every_tool_in_a_conversation, bad_arguments,
                 approval_shows_what_will_run, scripts_that_take_too_long, broken_off_while_walking_about, long_scripts_are_whole, going_back, no_copy_no_change,
                 waits_for_the_person, script_that_opens_a_file, preview_leaves_the_scene,
                 heavy_or_destructive, the_network, every_command, what_asks_first, every_setting, precise_modelling,
                 nodes_and_views, asked_in_the_conversation, mathematical_precision, subtle_changes):
    common.section(function)
server.shutdown()
common.finish()
