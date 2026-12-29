# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Whether every kind of assistant can use every tool in spite of what it cannot do: forgetful, clumsy, silent, busy or
picky ones, played by a server on this computer.
"""

import http.server
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import bpy

import common
from common import check
from ui_aratasi import progress
from ui_aratasi.assistant import adapt, agent, antigravity, claude_code, codex, commands, programs, providers, tools

replies, received = [], []
about = {}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        if self.path == "/api/show":
            status, answer, headers = 200, about.get(body["model"], {"capabilities": ["completion", "tools"]}), {}
        else:
            received.append(body)
            status, answer, *more = replies.pop(0) if replies else (418, {"error": {"message": "no reply scripted"}})
            headers = more[0] if more else {}
        data = json.dumps(answer).encode()
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:{:d}".format(server.server_address[1])


def local(content="", calls=(), reason="stop", **more):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = [{"function": {"name": name, "arguments": arguments}} for name, arguments in calls]
    return 200, {"message": message, "done_reason": reason, **more}


def online(content="", calls=(), reason="stop"):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = [{"id": "c{:d}".format(i), "type": "function", "function": {"name": name, "arguments": arguments}}
                                 for i, (name, arguments) in enumerate(calls)]
    return 200, {"choices": [{"message": message, "finish_reason": reason}]}


def error(code, message, **headers):
    return code, {"error": {"message": message}}, {key.replace("_", "-"): value for key, value in headers.items()}


def ollama(model="small"):
    return providers.Ollama(model, "system words", tools.TOOLS, url=URL)


def gateway(model="zed/paid"):
    return providers.Gateway("openrouter", "key", model, "system words", tools.TOOLS, url=URL)


def talk(provider, request, *answers, limit=30):
    replies[:] = answers
    received.clear()
    session = agent.Session(provider)
    session.ask(request)
    began = time.monotonic()
    while session.busy and time.monotonic() - began < limit:
        if session.status == "approval":
            session.approve(False)
        session.tick()
        time.sleep(0.005)
    check("it comes to an end", not session.busy, session.status)
    return session


def errors(session):
    return [text for kind, text in session.log if kind == "error"]


def cube(name="Box", **more):
    return "add_object", {"shape": "CUBE", "name": name, "location": [0, 0, 0.5], **more}


# -----------------------------------------------------------------------------

def everyone_has_every_tool():
    names = [tool["name"] for tool in tools.TOOLS]
    check("each tool can run", set(names) - {"undo"} <= set(tools._RUN), set(names) - set(tools._RUN))
    made = {"Claude": [t["name"] for t in providers.Anthropic("k", "m", "s", tools.TOOLS).tools],
            "local": [t["function"]["name"] for t in ollama().tools], "online": [t["function"]["name"] for t in gateway().tools]}
    for kind in (claude_code.ClaudeCode, codex.Codex, antigravity.Antigravity):
        program = kind("m", "s", tools.TOOLS, folder=bpy.app.tempdir)
        bridge = programs.Bridge(program._tools, None, program.key)
        made[kind.__name__] = [t["name"] for t in bridge.tools]
        bridge.close()
    for kind, found in made.items():
        check("{:s}: all {:d}".format(kind, len(names)), found == names, set(names) ^ set(found))
    check("each says what it takes", all(tools.signature(name).startswith(name + " takes") for name in names))
    plain = json.dumps([adapt.portable(t["parameters"]) for t in tools.TOOLS])

    def walk(schema):
        yield schema
        for item in schema.get("properties", {}).values():
            yield from walk(item)
        if "items" in schema:
            yield from walk(schema["items"])
    every = [part for t in tools.TOOLS for part in walk(adapt.portable(t["parameters"]))]
    check("in the plain form everything has a type and known keys", all(
        "type" in p and (p["type"] != "object" or p.get("properties")) for p in every if p is not every[0]) and
        "additionalProperties" not in plain)


def a_forgetful_one():
    words = "word " * 2000
    asked = {"role": "user", "content": "Make a chair, please."}
    messages = [{"role": "system", "content": "system " * 200}, {"role": "user", "content": "An old request " * 80}, asked]
    for i in range(40):
        messages.append({"role": "assistant", "content": "", "tool_calls": [
            {"function": {"name": "create_mesh", "arguments": {"name": "Leg", "vertices": [[0.123, 0.456, 0.789]] * 40}}}]})
        messages.append({"role": "tool", "tool_name": "create_mesh", "content": words[:4000] + "END {:d}".format(i)})
    check("it is let be while it fits", adapt.fit(messages, 10 ** 7, asked) and len(messages) == 83)
    system, last = dict(messages[0]), [dict(m) for m in messages[-6:]]
    fits = adapt.fit(messages, 12000, asked, "Leg 0.45 m")
    size = sum(map(adapt.size, messages))
    check("then it is made to fit, well below", fits and size <= 12000 * 0.62, size)
    check("instructions, request and the last steps stay whole", messages[0] == system and any(m is asked for m in messages) and
          asked["content"] == "Make a chair, please." and messages[-6:] == last)
    adapt.fit(messages, 6000, asked, "Leg 0.45 m")
    check("in a small one whole steps go, and the plan is said again", any("Leg 0.45 m" in str(m["content"]) for m in messages) and
          any(m is asked for m in messages) and len(messages) < 30, len(messages))
    roles = [m["role"] for m in messages]
    check("no answer is left without its call", all(roles[i - 1] in {"assistant", "tool"} for i, r in enumerate(roles) if r == "tool"), roles)

    common.new_file()
    provider = ollama()
    provider.add_user("the old one")
    for i in range(60):
        provider.messages.append({"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "get_scene", "arguments": {}}}]})
        provider.messages.append({"role": "tool", "tool_name": "get_scene", "content": "Cube at [0.12345, 1.23456, 2.34567] " * 60})
    session = talk(provider, "Add a box called Box", local(calls=[cube()]), local("Added the box."))
    sent = received[0]
    total = adapt.tokens(json.dumps(sent["tools"])) + sum(map(adapt.size, sent["messages"]))
    check("a long conversation is sent short enough", total < sent["options"]["num_ctx"] - 4000, total)
    check("half of the memory is left for the work", adapt.tokens(json.dumps(sent["tools"])) < sent["options"]["num_ctx"] * 0.45, adapt.tokens(json.dumps(sent["tools"])))
    check("with the request in it", any("Add a box called Box" in m["content"] for m in sent["messages"] if m["role"] == "user"))
    check("and the work is done", "Box" in bpy.data.objects and not errors(session), session.log)

    about["tiny"] = {"capabilities": ["completion", "tools"], "model_info": {"zed.context_length": 4096}}
    about["mute"] = {"capabilities": ["completion"], "model_info": {"zed.context_length": 131072}}
    about["mid"] = {"capabilities": ["completion", "tools"], "model_info": {"zed.context_length": 20000}}
    check("too small a one is refused plainly", "Choose another local model" in errors(talk(ollama("tiny"), "go"))[-1] and not received)
    check("so is one without tools", "cannot use tools" in errors(talk(ollama("mute"), "go"))[-1] and not received)
    talk(ollama("mid"), "hello", local("Hello."))
    check("one in between gets what it can take", received[0]["options"]["num_ctx"] == 20000, received[0]["options"])
    check("and still has room to work", adapt.tokens(json.dumps(received[0]["tools"])) < 8000, adapt.tokens(json.dumps(received[0]["tools"])))

    # Not every tool is described in full to a small model, but it can use each of them.
    def in_full(sent):
        return {tool["function"]["name"] for tool in sent["tools"] if tool["function"]["parameters"]["properties"]}
    common.new_file()
    provider = ollama()
    session = talk(provider, "Put a box there. <skill>First furnish, then act.</skill>", local(calls=[cube("There")]), local("Done."))
    names = {tool["function"]["name"] for tool in received[0]["tools"]}
    check("it knows of every tool", names == {tool["name"] for tool in tools.TOOLS})
    check("in full are those the work needs", {"add_object", "get_scene", "furnish", "act"} <= in_full(received[0]) and "landscape" not in in_full(received[0]), in_full(received[0]))
    session = talk(provider, "Add a lamp", local(calls=[("add_light", {})]), local(calls=[("add_light", {"kind": "POINT", "name": "Flame", "location": [0, 0, 2]})]), local("Done."))
    said = received[1]["messages"][-1]
    check("a call without values is told what the tool takes, and costs no step", said["role"] == "tool" and "It takes" in said["content"] and '"location"' in said["content"] and session.steps == 2,
          (said, session.steps))
    check("the work is done", "Flame" in bpy.data.objects and not errors(session), session.log)
    check("what is said of the tools stays the same during a request, so that it is read once", received[0]["tools"] == received[1]["tools"] == received[2]["tools"])
    talk(provider, "Another one", local("Done."))
    check("with the next request what was used is described in full", "add_light" in in_full(received[0]), in_full(received[0]))
    session = talk(ollama(), "Add a lamp", local(calls=[("draw", {"dialogue": "Hello"})]), local("Done."), local("Done."), local("Done."))
    check("a word the tool does not know is answered with those it knows", "It takes" in received[1]["messages"][-1]["content"], received[1]["messages"][-1])
    text = tools.run("set_camera", {"place": "here"})[0]
    check("and so it is if it was described in full", "set_camera takes" in text or "has no place" in text, text)
    provider = ollama()
    session = talk(provider, "Add a lamp", local(calls=[("add_light", {"kind": "POINT", "name": "Known", "location": [0, 0, 2]})]), local("Done."))
    check("one that knows what it takes is let do it", "Known" in bpy.data.objects and session.steps == 2, session.log)
    session = talk(provider, "Do it", *[local(calls=[(name, {})]) for name in ("simulate", "landscape", "weather", "speak", "film", "repeat")], local("Done."), limit=60)
    check("nor does it ask for ever", len(received) <= 7, len(received))

    provider = gateway()
    for i in range(30):
        provider.add_user("something said before " * 100)
    session = talk(provider, "Add a box called Late", error(400, "This model's maximum context length is 8192 tokens"),
                   online(calls=[("add_object", json.dumps(cube("Late")[1]))]), online("Added."))
    check("an online one that is full is sent less", len(json.dumps(received[1]["messages"])) < len(json.dumps(received[0]["messages"])) * 0.8
          and "Late" in bpy.data.objects and not errors(session), session.log)


def a_busy_service():
    common.new_file()
    session = talk(gateway(), "Add a box", error(429, "slow down"), error(503, "overloaded"),
                   online(calls=[("add_object", json.dumps(cube()[1]))]), error(529, "busy"), online("Added."))
    check("it is asked again, and the work goes on", "Box" in bpy.data.objects and not errors(session) and len(received) == 5, session.log)
    session = talk(gateway(), "go", error(429, "Rate limit exceeded: free-models-per-day"), online("no"))
    check("not when it is over for today", len(received) == 1 and "per-day" in errors(session)[-1], session.log)
    session = talk(gateway(), "go", error(401, "no"), online("no"))
    check("nor for a wrong key", len(received) == 1)
    check("what the service asks for is waited", adapt.may_wait(429, "", 0, 42.0) == 42.0 and adapt.may_wait(429, "", 0, 4000) is None)
    check("but not for ever", adapt.may_wait(503, "", len(adapt.WAITS)) is None)
    check("its wish is read", providers._wanted_wait({"retry-after": "7"}) == 7 and providers._wanted_wait({}) == 0 and
          0 <= providers._wanted_wait({"retry-after": "Wed, 21 Oct 2015 07:28:00 GMT"}) == 0)

    kept, adapt.WAITS[:] = list(adapt.WAITS), [30, 30, 30]
    try:
        replies[:] = [error(503, "overloaded"), online("too late")]
        received.clear()
        session = agent.Session(gateway())
        session.ask("go")
        began = time.monotonic()
        while not session.provider.waiting and time.monotonic() - began < 10:
            session.tick()
            time.sleep(0.01)
        check("the person sees what it waits for", "busy" in progress.follow(session)[1], progress.follow(session))
        session.stop()
        time.sleep(0.3)
        check("and can stop it", not session.busy and not session.provider.waiting and len(received) == 1)
    finally:
        adapt.WAITS[:] = kept


def a_picky_service():
    common.new_file()
    session = talk(gateway("zed/gem"), "Give the cube a colour",
                   error(400, "Invalid value at 'tools[0].function_declarations[24].parameters': schema properties should be non-empty for OBJECT type"),
                   online(calls=[("add_object", json.dumps(cube("Wall")[1])),
                                 ("run_command", json.dumps({"command": "object.shade_smooth", "object": "Wall", "arguments": "{\"keep_sharp_edges\": false}"})),
                                 ("set_settings", json.dumps({"changes": [
                                     {"path": "object.location", "value": "[1, 2, 3]"}, {"path": "object.show_name", "value": "true"},
                                     {"path": "object.display_type", "value": "WIRE"}]}))]),
                   online("Done."))
    wall = bpy.data.objects.get("Wall")
    check("the tools are described more plainly", json.dumps(received[0]["tools"]) != json.dumps(received[1]["tools"]) and
          len(received[1]["tools"]) == len(tools.TOOLS))
    check("and work all the same", wall is not None and tuple(wall.location) == (1, 2, 3) and wall.show_name and wall.display_type == 'WIRE' and
          wall.data.polygons[0].use_smooth and not errors(session), session.log)
    session = talk(gateway("zed/no"), "go", error(404, "No endpoints found that support tool use. Try disabling \"add_object\"."))
    check("one without tools is named", "cannot use tools" in errors(session)[-1], session.log)


def a_clumsy_one():
    common.new_file()
    for how, answer in (
            ("as text", local(json.dumps({"name": "add_object", "arguments": cube("AsText")[1]}))),
            ("in a fence", local("```json\n" + json.dumps({"name": "add_object", "parameters": cube("Fenced")[1]}) + "\n```")),
            ("in a tag", local("I add it.\n<tool_call>\n" + json.dumps({"name": "add_object", "arguments": cube("Tagged")[1]}) + "\n</tool_call>")),
            ("with a longer name", local(calls=[("functions.mcp__aratasi__add_object", cube("Named")[1])])),
            ("in another wrapping", local(calls=[("add_object", {"arguments": json.dumps(cube("Wrapped")[1])})]))):
        session = talk(ollama(), "Add it", answer, local("Added it."))
        check("a call {:s} is understood".format(how), any(
            name in bpy.data.objects for name in ("AsText", "Fenced", "Tagged", "Named", "Wrapped")) and not errors(session), session.log)
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj)
    example = "You could send this:\n```json\n" + json.dumps({"name": "delete_objects", "arguments": {"names": ["Cube"]}}) + "\n```\n" + "It would " * 40
    check("an example in an answer is not run", adapt.calls_in_text(example, tools._BY_NAME) == [])

    loose = {"Shape": "cube", "name": "Loose", "location": "1, 2, 0.5", "size": 0.5}
    run = tools.run("add_object", loose)
    box = bpy.data.objects.get("Loose")
    check("numbers as words, other capitals and one size for all", box is not None and tuple(box.location) == (1, 2, 0.5) and
          [round(v, 5) for v in box.dimensions] == [0.5] * 3, run)
    text, _image, bad = tools.run("set_material", {"names": "loose", "color": "#FF0000"})
    check("one name instead of a list, and in small letters", not bad and box.active_material is not None, text)
    text, _image, bad = tools.run("update_object", {"name": "Loose", "location": {"x": 0, "y": 0, "z": 1}})
    check("a place by its letters", not bad and box.location.z == 1, text)
    text, _image, bad = tools.run("place", {"name": "Loose", "against": None, "z": {"mine": "MIN", "theirs": None, "offset": 0.2}})
    check("nothing for what is left out", not bad and abs(box.location.z - 0.45) < 1e-6, text)
    text, _image, bad = tools.run("add_object", {"name": "No"})
    check("what is missing is said, with what the tool takes", bad and "shape is missing" in text and "add_object takes {shape: CUBE|" in text, text)
    check("a wrong name brings the right one", "add_object" in tools.run("add_objct_new", {})[0], tools.run("add_objct_new", {})[0])
    text = tools.run("run_command", {"command": "bpy.ops.mesh.insett()"})[0]
    check("also for commands", "mesh.inset" in text and "did you mean" in text, text)

    session = agent.Session(ollama())
    replies[:] = [local(calls=[("mcp__aratasi__run_python", {"why": "x", "code": "import bpy; bpy.data.objects.remove(bpy.data.objects[0])"})]), local("Ok.")]
    session.ask("go")
    began = time.monotonic()
    while session.status not in {"approval", "idle"} and time.monotonic() - began < 10:
        session.tick()
        time.sleep(0.005)
    check("a script under another name still asks", session.status == "approval" and "Loose" in bpy.data.objects, session.log)
    session.stop()


def one_that_gives_up_early():
    common.new_file()
    for how, bad in (("cut off", local(calls=[cube("Half")], reason="length")), ("empty", local(""))):
        session = talk(ollama(), "Add a box", bad, local(calls=[cube("Whole")]), local("Added it."))
        check("after a reply that was {:s} it goes on".format(how), "Whole" in bpy.data.objects and "Half" not in bpy.data.objects and
              not errors(session), session.log)
        bpy.data.objects.remove(bpy.data.objects["Whole"])
    session = talk(ollama(), "Add a box", (500, {"error": "error parsing tool call: raw='{\"na' invalid character"}),
                   local(calls=[cube("Whole")]), local("Added it."))
    check("one that Ollama itself could not read is asked for again", "Whole" in bpy.data.objects and not errors(session), session.log)
    bpy.data.objects.remove(bpy.data.objects["Whole"])
    session = talk(ollama(), "go", (500, {"error": "model requires more system memory (12 GiB) than is available"}), local("no"))
    check("too little memory is said at once", len(received) == 1 and "more system memory" in errors(session)[-1], session.log)
    session = talk(ollama(), "Add a box", *[local("")] * 9)
    check("but not for ever", len(received) == adapt.TRIES and "no answer" in errors(session)[0], session.log)
    session = talk(gateway(), "Add a box", online(calls=[("add_object", "{\"shape\": \"CUBE\", \"na")]),
                   online(calls=[("add_object", json.dumps(cube("Whole")[1]))]), online("Added it."))
    check("a garbled call is sent again", "Whole" in bpy.data.objects and any("readable JSON" in m["content"] for m in received[1]["messages"]
                                                                              if m["role"] == "tool"), session.log)

    session = talk(ollama(), "Add a ball", local("I will now add a ball for you."), local(calls=[cube("Ball")]), local("I added a ball."))
    check("one that only says so is told to do it", "Ball" in bpy.data.objects and "called no tool" in received[1]["messages"][-1]["content"],
          session.log)
    session = talk(ollama(), "Add a ball", *[local("I have added a ball.")] * 9)
    check("one that claims it too, twice at most", len(received) == 3, len(received))
    for request, answer in (("What did you do?", "I added a ball."), ("Add a ball", "Which size should it have?"), ("Thanks", "You are welcome.")):
        talk(ollama(), request, local(answer), local("again"))
        check("an answer is let be: " + answer, len(received) == 1)


def one_that_writes_scripts():
    common.new_file()
    script = local(calls=[("run_python", {"why": "to cut", "code": "m = bpy.data.objects['Cube'].modifiers.new('a', 'BOOLEAN')"})])
    session = talk(ollama(), "Cut it", script, script, local("Could not."))
    told = [m["content"] for m in received[1]["messages"] if m["role"] == "tool"]
    check("the first time it hears which tool does it", "combine cuts" in told[0] and "Not run yet" in told[0], told)
    check("the second time the person is asked", any("You said no" in text for _kind, text in session.log), session.log)
    session = talk(ollama(), "Say hello", local(calls=[("run_python", {"why": "hello", "code": "print('hello')"})]), local("Done."))
    check("a script no tool can replace is asked about at once", any("You said no" in text for _kind, text in session.log), session.log)


def one_that_goes_round():
    common.new_file()
    wrong = local(calls=[("update_object", {"name": "Nothing", "size": [1, 1, 1]})])
    session = talk(ollama(), "Make it wider", *[wrong] * 30)
    told = [m["content"] for m in received[2]["messages"] if m["role"] == "tool"]
    check("it is told that this has failed before", "failed 2 times" in told[1] and "failed" not in told[0].split("there is")[0], told)
    check("and stopped when it does not listen", len(received) == agent._SAME_FAILURE and "kept repeating" in errors(session)[-1], len(received))
    look = local(calls=[("get_scene", {})])
    session = talk(ollama(), "What is there?", look, look, look, local("A cube."))
    told = [m["content"] for m in received[3]["messages"] if m["role"] == "tool"]
    check("one that reads the same again and again as well", "nothing has changed" not in told[1] and "nothing has changed" in told[2], told)


def long_answers():
    common.new_file()
    for i in range(700):  # Each with a shape of its own: those that share one are told in one line.
        obj = bpy.data.objects.new("Thing number {:03d}".format(i), bpy.data.meshes.new("m"))
        obj.location.x = i
        bpy.context.scene.collection.objects.link(obj)
    longest = {}
    for name, arguments in (("get_scene", {}), ("check_scene", {}), ("find_commands", {"query": "select"}), ("command_help", {"command": "wm.obj_export"}),
                            ("get_settings", {"path": "scene.render"}), ("get_settings", {"path": "data.objects"}),
                            ("update_object", {"name": "nobody"}), ("delete_objects", {"names": ["Thing number {:03d}".format(i) for i in range(300)]}),
                            ("run_python", {"why": "x", "code": "print('a line of words\\n' * 5000)"})):
        text = tools.run(name, arguments)[0]
        longest[name] = max(longest.get(name, 0), len(text))
    check("no answer is longer than every assistant can take", max(longest.values()) <= 10000, longest)
    text = tools.run("get_scene", {})[0]
    offset = int(text.split("with offset ")[1].split()[0])
    check("a long list goes on where it stopped", "camera:" in text and "Thing number {:03d} ".format(699) in tools.run(
        "get_scene", {"names": ["thing number 699"]})[0] and tools.run("get_scene", {"offset": offset})[0].startswith("Thing number"), text[-300:])
    cut = adapt.cap("first\n" + "middle line\n" * 3000 + "last", "MEASURED: 1")
    check("a cut answer says so and keeps both ends", cut.startswith("first") and "left out here" in cut and "last\nMEASURED: 1" in cut and
          len(cut) <= adapt.MOST_LETTERS, len(cut))


def commands_that_need_something():
    common.new_file()
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    tools.run("add_object", {"shape": "CUBE", "name": "Box", "size": [1, 1, 1], "location": [0, 0, 0.5]})
    tools.run("run_command", {"command": "mesh.select_all", "arguments": {"action": "SELECT"}})
    text, _image, bad = tools.run("run_command", {"command": "bpy.ops.mesh.subdivide()", "arguments": {"number_cuts": 2}})
    check("a command goes to the mode it needs", not bad and bpy.data.objects["Box"].mode == 'EDIT', text)
    tools.run("run_command", {"command": "mesh.select_all", "arguments": {"action": "DESELECT"}})
    text, _image, bad = tools.run("run_command", {"command": "mesh.delete", "arguments": {"type": "FACE"}})
    print("     " + text.splitlines()[-1][:200])
    text, _image, bad = tools.run("run_command", {"command": "pose.armature_apply"})
    check("where that is no use, it says how things stand", bad and "Box [MESH] in EDIT mode" in text and "POSE mode" in text, text)
    check("and leaves them so", bpy.data.objects["Box"].mode == 'EDIT')
    bpy.ops.object.mode_set(mode='OBJECT')
    for command, word in (("paint.vertex_paint", "paint, sculpt or draw"), ("view3d.edit_mesh_extrude_move_normal", "mesh.extrude_region_move"),
                          ("sequencer.strip_modifier_add", "needs type")):
        text, _image, bad = tools.run("run_command", {"command": command})
        check("{:s} is not run into the wall".format(command), bad and word in text, text)
    check("what to use instead exists", all(commands._lookup(words.split()[0]) for words in commands._BY_HAND.values()))
    text = tools.run("find_commands", {"query": "please bevel the edges nicely"})[0]
    check("a search with too many words finds something", "mesh.bevel" in text, text)


def said_otherwise():
    """Everyday words for what a tool knows by another name."""
    from ui_aratasi.assistant import adapt
    wrong = []
    for tool, keys in adapt.SAID.items():
        properties = next(t for t in tools.TOOLS if t["name"] == tool)["parameters"]["properties"]
        for key, words in keys.items():
            wrong += [(tool, key, word, aim) for word, aim in words.items() if aim not in properties[key]["enum"] or word in properties[key]["enum"]]
    check("every such word leads to one the tool has, and hides none", not wrong, wrong)
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    tools.run("add_object", {"shape": "box", "name": "Plank"})
    text = tools.run("set_material", {"names": ["Plank"], "preset": "pine"})[0]
    check("pine is wood, not green paint", "Oak wood" in text, text)
    text = tools.run("set_material", {"names": ["Plank"], "preset": "GREEN_PAINT"})[0]
    check("green paint has a name of its own", "Painted green" in text, text)
    text = tools.run("film", {"subject": "Plank", "framing": "full shot", "move": "dolly in", "seconds": 1})[0]
    check("a camera is told in the words of films", "comes nearer" in text, text)


for part in (everyone_has_every_tool, a_forgetful_one, a_busy_service, a_picky_service, a_clumsy_one, one_that_gives_up_early, one_that_writes_scripts, one_that_goes_round,
             long_answers, commands_that_need_something, said_otherwise):
    common.section(part)
server.shutdown()
common.finish()
