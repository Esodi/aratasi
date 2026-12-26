"""
The assistant against stand-in model servers on this computer: the wire format,
the loop, the tools and the safety rules. Nothing leaves the machine.
"""

import http.server
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ.pop("ANTHROPIC_API_KEY", None)  # Never use a real key in a test.

import bpy

import common
from common import check

from ui_aratasi import assistant, state
from ui_aratasi.assistant import agent, keystore, providers, tools

replies = []  # (status, body) to hand out, in order.
received = []  # (path, headers, body)


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        received.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        status, answer = replies.pop(0) if replies else (500, {"error": {"message": "no reply scripted"}})
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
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
        replies[:] = [reply]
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
        ("add_modifier", {"name": "Ball", "kind": "SUBSURF", "levels": 9}),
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
        ("delete_objects", {"names": ["Pyramid"]}),
        ("run_python", {"code": "print(len(bpy.data.objects))", "why": "count"}),
    )
    for name, arguments in calls:
        text, _image, failed = tools.run(name, arguments)
        check("tool " + name, not failed, text)
    scene = bpy.context.scene
    check("every tool is covered", {name for name, _ in calls} | {"look"} == {t["name"] for t in tools.TOOLS})

    engine, percent, path = scene.render.engine, scene.render.resolution_percentage, scene.render.filepath
    text, image, failed = tools.run("look", {})
    check("look returns a picture", not failed and image and image.startswith("iVBOR"), text)
    check("look restores the settings", (scene.render.engine, scene.render.resolution_percentage,
                                         scene.render.filepath) == (engine, percent, path))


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
            ("set_material", {"names": "Cube", "preset": "OAK"}),
            ("run_python", {"code": "raise SystemExit(3)", "why": "x"}),
            ("run_python", {"code": "1/0", "why": "x"}),
    ):
        count = len(bpy.data.objects)
        text, _image, failed = tools.run(name, arguments)
        check("refuses {:s} {!s}".format(name, arguments), failed and text and len(bpy.data.objects) == count, text)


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


def off_until_asked():
    check("off by default", not state.data["assistant_enabled"])
    state.put("assistant_provider", "anthropic")
    check("without access or a key it says so", assistant.problem_before_sending() != "")
    check("send refuses", assistant.send("hello") != "" and assistant.session() is None)


for function in (off_until_asked, key_storage, conversation, refusing_a_script, ask_before_every_change,
                 bad_replies, local_model, honest_about_failure, every_tool, bad_arguments):
    common.section(function)
server.shutdown()
common.finish()
