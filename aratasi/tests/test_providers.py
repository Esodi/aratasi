"""
The choices of where the assistant's model runs: OpenRouter and Kilo against a
stand-in service on this computer, and Claude Code against a stand-in program.
Nothing leaves the machine, and no real key or sign-in is used.
"""

import http.client
import http.server
import json
import os
import shutil
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
for name in ("ANTHROPIC_API_KEY", "OPENROUTER_API_KEY", "KILO_API_KEY"):
    os.environ.pop(name, None)  # Never use a real key in a test.

import bpy

import common
from common import check

from ui_aratasi import assistant, state
from ui_aratasi.assistant import agent, claude_code, keystore, providers, tools

replies = []  # (status, body) to hand out, in order.
received = []  # (path, headers, body)

MODELS = {"data": [
    {"id": "zed/talker", "name": "Talker", "supported_parameters": ["temperature"]},
    {"id": "zed/free:free", "name": "Zed Free", "supported_parameters": ["tools"],
     "architecture": {"input_modalities": ["text"]}, "mayTrainOnYourPrompts": True},
    {"id": "zed/paid", "name": "Zed Paid", "supported_parameters": ["tools"],
     "architecture": {"input_modalities": ["text", "image"]}, "pricing": {"prompt": "0.000001", "completion": "0.000004"}},
    {"id": "anthropic/claude-x", "name": "Claude X", "supported_parameters": ["tools"],
     "architecture": {"input_modalities": ["text", "image"]}, "pricing": {"prompt": "-1", "completion": "-1"}},
    {"id": "anthropic/claude-x:batch", "name": "Claude X batch", "supported_parameters": ["tools"]},
]}


class Handler(http.server.BaseHTTPRequestHandler):
    def _send(self, status, answer):
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        received.append((self.path, {k.lower(): v for k, v in self.headers.items()}, body))
        status, answer = replies.pop(0) if replies else (500, {"error": {"message": "no reply scripted"}})
        self._send(status, answer)

    def do_GET(self):
        received.append((self.path, {k.lower(): v for k, v in self.headers.items()}, None))
        self._send(200, MODELS)

    def log_message(self, *_args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
URL = "http://127.0.0.1:{:d}".format(server.server_address[1])


def said(content="", calls=(), reason="stop", **extra):
    message = {"role": "assistant", "content": content, **extra}
    if calls:
        message["tool_calls"] = [
            {"id": "t{:d}".format(i), "type": "function", "function": {"name": name, "arguments": args}}
            for i, (name, args) in enumerate(calls)]
    return 200, {"choices": [{"message": message, "finish_reason": "tool_calls" if calls else reason}]}


def gateway(service="openrouter", model="anthropic/claude-x", key="test-key"):
    return providers.Gateway(service, key, model, "system words", tools.TOOLS, url=URL)


def finish(session, answer=None, limit=60.0):
    """Tick the session until it is idle; ``answer`` replies to any question."""
    end = time.monotonic() + limit
    while session.busy and time.monotonic() < end:
        if session.status == "approval" and answer is not None:
            session.approve(answer)
        session.tick()
        time.sleep(0.02)
    return not session.busy


def texts(session, kind):
    return [text for found, text in session.log if found == kind]


# -----------------------------------------------------------------------------
print("OpenRouter and Kilo")

replies[:] = [
    said(calls=[("add_object", json.dumps({"shape": "CUBE", "name": "ByGateway", "location": [0, 0, 1]}))],
         reasoning_details=[{"type": "reasoning.text", "text": "thought", "signature": "abc"}]),
    said("Added it."),
]
received.clear()
session = agent.Session(gateway())
session.ask("add a box")
check("a tool call is run and the answer shown", finish(session) and "ByGateway" in bpy.data.objects
      and texts(session, "assistant") == ["Added it."], session.log)
path, headers, body = received[0]
check("sent to chat completions with the key", path == "/chat/completions"
      and headers["authorization"] == "Bearer test-key", (path, headers.get("authorization")))
check("system words and every tool go along", body["messages"][0] == {"role": "system", "content": "system words"}
      and {t["function"]["name"] for t in body["tools"]} == {t["name"] for t in tools.TOOLS})
check("Claude there is cached and given room", body.get("cache_control") == {"type": "ephemeral"}
      and body.get("max_tokens") == 16000)
second = received[1][2]["messages"]
check("reasoning goes back as it came", second[2].get("reasoning_details", [{}])[0].get("signature") == "abc",
      second[2])
check("the result answers its call", second[3]["role"] == "tool" and second[3]["tool_call_id"] == "t0", second[3])

replies[:] = [said("hello")]
received.clear()
session = agent.Session(gateway("kilo", "zed/paid"))
session.ask("hello")
finish(session)
body = received[0][2]
check("other models get no Claude settings", "cache_control" not in body and "max_tokens" not in body, sorted(body))

provider = gateway()
call = providers.Call("t9", "look", {})
provider.add_user("look")
provider.add_results([providers.Result(call, "a view", image_png="iVBORw0KGgo=")])
last = provider.messages[-1]
check("pictures follow in a turn of their own", last["role"] == "user"
      and last["content"][1]["image_url"]["url"].startswith("data:image/png;base64,iVBOR"), last)
replies[:] = [(404, {"error": {"message": "No endpoints found that support image input"}}), said("fine")]
received.clear()
reply = provider.step()
check("a model that cannot see is told there was a picture", reply.text == "fine" and not provider.sees_images
      and all(not isinstance(m.get("content"), list) for m in received[1][2]["messages"]))


def failure(provider):
    provider.add_user("x")
    try:
        provider.step()
    except providers.ProviderError as ex:
        return str(ex), ex.code
    return "", 0


replies[:] = [(200, {"error": {"code": 400, "message": "bad thing"}})]
check("an error inside a good answer is shown", failure(gateway()) == ("OpenRouter: bad thing", 400))
replies[:] = [(402, {"error": {"message": "Insufficient credits"}})]
message, code = failure(gateway())
check("no credit is said plainly", code == 402 and "no credit" in message, message)
replies[:] = [(401, {"error": {"message": "no"}})]
check("a wrong key is said plainly", "key was not accepted" in failure(gateway())[0])
check("without a key nothing is sent", "Add your Kilo key" in failure(gateway("kilo", key=""))[0])
check("a key with a line break is not sent", "characters" in failure(gateway(key="a\nb"))[0])

provider = gateway()
provider.add_user("x")
replies[:] = [said(calls=[("add_object", '{"shape": "CU')], reason="length")]
reply = provider.step()
check("a half written call is not run", reply.stop == "failed" and not reply.calls, reply.note)
replies[:] = [said(calls=[("add_object", "[1, 2]")])]
reply = provider.step()
check("arguments that are no object are not run", reply.stop == "failed" and not reply.calls, reply.note)

received.clear()
found = providers.list_models("openrouter", url=URL)
check("the list has only models with tools, Claude first",
      [m[0] for m in found] == ["anthropic/claude-x", "zed/free:free", "zed/paid"], [m[0] for m in found])
notes = dict((m[0], m[2]) for m in found)
check("price, free, sight and training are said", notes["zed/paid"] == "$1 in, $4 out per million"
      and "Free" in notes["zed/free:free"] and "cannot see" in notes["zed/free:free"]
      and "may train" in notes["zed/free:free"] and notes["anthropic/claude-x"] == "", notes)
check("asking for the list sends no key", "authorization" not in received[0][1])

# -----------------------------------------------------------------------------
print("Keys")

keystore.store("router-secret", "openrouter")
keystore.store("kilo-secret", "kilo")
check("each service keeps its own key", keystore.api_key("openrouter") == "router-secret"
      and keystore.api_key("kilo") == "kilo-secret" and keystore.api_key() == "")
check("keys are not kept in clear on Windows", sys.platform != "win32"
      or "router-secret" not in json.dumps(state.data))
os.environ["OPENROUTER_API_KEY"] = "from-environment"
check("the environment wins for its own service", keystore.api_key("openrouter") == "from-environment"
      and keystore.api_key("kilo") == "kilo-secret")
del os.environ["OPENROUTER_API_KEY"]
keystore.store("", "openrouter")
keystore.store("", "kilo")
check("an empty key removes it", keystore.api_key("openrouter") == "" and keystore.api_key("kilo") == "")

# -----------------------------------------------------------------------------
print("Choosing")

check("five places to run", [c[0] for c in assistant.CHOICES] ==
      ["claude_code", "anthropic", "openrouter", "kilo", "ollama"])
bpy.context.preferences.system.use_online_access = True
claude_code._known["value"] = {"installed": True, "signed_in": True, "account": "your Claude Max plan"}
kinds = {"claude_code": claude_code.ClaudeCode, "anthropic": providers.Anthropic, "openrouter": providers.Gateway,
         "kilo": providers.Gateway, "ollama": providers.Ollama}
for choice, kind in kinds.items():
    state.put("assistant_provider", choice)
    made = assistant.make_provider()
    check("{:s} makes its provider".format(choice), isinstance(made, kind), type(made).__name__)
    check("{:s} says where it all goes".format(choice), bool(assistant.privacy_note()))
    assistant._close(made)

state.put("assistant_provider", "openrouter")
check("a key is asked for", "OpenRouter key" in assistant.problem_before_sending(),
      assistant.problem_before_sending())
keystore.store("router-secret", "openrouter")
check("then it is ready", assistant.problem_before_sending() == "")
state.put("assistant_model_openrouter", "zed/free:free")
check("a free model comes with its warning", "learn from it" in assistant.privacy_note())
check("the chosen model is offered", "zed/free:free" in [m[0] for m in assistant.model_choices()])
bpy.context.preferences.system.use_online_access = False
check("offline nothing is sent", assistant.problem_before_sending() == "Online access is off.")
state.put("assistant_provider", "claude_code")
check("offline Claude Code is not used either", assistant.problem_before_sending() == "Online access is off.")
bpy.context.preferences.system.use_online_access = True
claude_code._known["value"] = {"installed": True, "signed_in": False, "account": ""}
check("signing in is asked for", "Sign in" in assistant.problem_before_sending()
      and assistant.claude_summary() == ("Not signed in yet.", "sign_in"))
claude_code._known["value"] = {"installed": False, "signed_in": False, "account": ""}
check("a missing program is said", "not installed" in assistant.problem_before_sending()
      and assistant.claude_summary()[1] == "install")
claude_code._known["value"] = {"installed": True, "signed_in": True, "account": "your Claude Pro plan"}
check("ready when signed in", assistant.problem_before_sending() == ""
      and assistant.claude_summary() == ("Signed in: use counts against your Claude Pro plan.", ""))
state.put("assistant_provider", "something-newer")
check("an unknown choice falls back", assistant.chosen() == "anthropic")
keystore.store("", "openrouter")
for command in ("sign_in", "find_model", "key", "provider"):
    try:
        tools.execute("run_command", {"command": "aratasi.assistant_" + command})
    except Exception:
        pass
    refused = tools.execute("run_command", {"command": "aratasi.assistant_" + command})[2]
    check("the assistant cannot run assistant_" + command, refused)

# -----------------------------------------------------------------------------
print("Claude Code")

STAND_IN = r'''
import json, sys, time, urllib.request
args = sys.argv[1:]
def value(flag):
    return args[args.index(flag) + 1]
config = json.load(open(value("--mcp-config")))["mcpServers"]["aratasi"]
prompt = sys.stdin.buffer.read().decode("utf-8")
with open(sys.argv[0] + ".log", "a", encoding="utf-8") as log:
    log.write(json.dumps({"args": args, "prompt": prompt, "config": config,
                          "settings": json.load(open(value("--settings")))}) + "\n")
def out(event):
    sys.stdout.write(json.dumps(event) + "\n")
    sys.stdout.flush()
def ask(method, params=None, number=1):
    request = urllib.request.Request(config["url"], json.dumps(
        {"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}}).encode(), config["headers"])
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=120) as response:
        body = response.read().decode()
    if "data: " in body:
        body = body.split("data: ", 1)[1].split("\n\n", 1)[0]
    return json.loads(body)["result"]
if "CRASH" in prompt:
    sys.exit("something broke inside")
ask("initialize", {"protocolVersion": "2025-06-18"})
names = [t["name"] for t in ask("tools/list")["tools"]]
offered = ["mcp__aratasi__" + n for n in names] + (["Bash"] if "EXTRA" in prompt else [])
out({"type": "system", "subtype": "init", "tools": offered, "mcp_servers": [{"name": "aratasi", "status": "connected"}]})
if "NOLOGIN" in prompt:
    out({"type": "result", "subtype": "success", "is_error": True, "result": "Not logged in \u00b7 Please run /login"})
    sys.exit(1)
heard = []
for line in prompt.splitlines():
    if line.startswith("CALL "):
        _, name, arguments = line.split(" ", 2)
        out({"type": "assistant", "message": {"content": [{"type": "text", "text": "Using " + name}]}})
        answer = ask("tools/call", {"name": name, "arguments": json.loads(arguments)})
        heard.append([name, answer["isError"], answer["content"][0]["text"][:300], len(answer["content"])])
out({"type": "assistant", "message": {"content": [{"type": "text", "text": json.dumps(heard)}]}})
out({"type": "result", "subtype": "success", "is_error": False, "result": "done"})
'''

folder = os.path.join(common.out_folder(), "claude stand-in")  # A space, as user folders often have.
shutil.rmtree(folder, ignore_errors=True)
os.makedirs(folder, exist_ok=True)
program = os.path.join(folder, "stand_in.py")
with open(program, "w", encoding="utf-8") as handle:
    handle.write(STAND_IN)


class StandIn(claude_code.ClaudeCode):
    def command(self, executable, *rest):
        return [executable, program] + super().command(executable, *rest)[1:]


def stand_in(model=""):
    return StandIn(model, "system words", tools.TOOLS, folder=folder, executable=sys.executable)


def runs():
    with open(program + ".log", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


def heard(session):
    try:
        return json.loads(texts(session, "assistant")[-1])
    except (IndexError, ValueError):
        print("the conversation was:", session.log)
        raise


claude_code._known["value"] = {"installed": True, "signed_in": True, "account": "x"}
claude_code._QUIET_LIMIT = 60  # A fault here must end the test, not hang it.
provider = stand_in("haiku")
session = agent.Session(provider)
session.ask('CALL add_object {"shape": "CUBE", "name": "ByClaude", "location": [0, 0, 1]}\n'
            'CALL run_python {"why": "a test", "code": "import bpy\\nbpy.data.objects.new(\'Sneaked\', None)"}\n'
            'CALL run_command {"command": "aratasi.assistant_key"}\n'
            'CALL no_such_tool {}')
check("a turn with tools finishes", finish(session, answer=False), session.log)
results = heard(session)
check("its call ran in aratasi", "ByClaude" in bpy.data.objects and not results[0][1], results[0])
check("a script asks first, and no is no", results[1][1] and "did not allow" in results[1][2]
      and "Sneaked" not in bpy.data.objects, results[1])
check("aratasi's own commands stay refused", results[2][1], results[2])
check("a tool that does not exist is an error", results[3][1] and "no tool" in results[3][2], results[3])
check("what Claude says between steps is shown", "Using add_object" in texts(session, "assistant"))
first = runs()[-1]
args = first["args"]
check("its own tools are switched off", args[args.index("--tools") + 1] == ""
      and "--strict-mcp-config" in args and args[args.index("--permission-mode") + 1] == "dontAsk"
      and args[args.index("--allowedTools") + 1] == "mcp__aratasi" and first["settings"] == {"disableAllHooks": True},
      args)
check("nothing that skips the questions is passed",
      not any("dangerously" in a or a == "bypassPermissions" for a in args))
check("the model and a new conversation are set", args[args.index("--model") + 1] == "haiku"
      and "--session-id" in args and "--resume" not in args)
check("its files are removed afterwards", sorted(os.listdir(folder)) == ["stand_in.py", "stand_in.py.log"],
      os.listdir(folder))

session.ask("and again")
finish(session)
args = runs()[-1]["args"]
check("the next request continues the conversation", "--resume" in args
      and args[args.index("--resume") + 1] == first["args"][first["args"].index("--session-id") + 1], args)

# The door to the tools.
config = provider._bridge.config()["mcpServers"]["aratasi"]
port = provider._bridge.server.server_address[1]


def knock(headers, method="POST", path="/mcp"):
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    link.request(method, path, body if method == "POST" else None, headers)
    status = link.getresponse().status
    link.close()
    return status


good = dict(config["headers"])
check("the tools answer only with the key", knock(good) == 200 and knock({}) == 403
      and knock({"Authorization": "Bearer wrong"}) == 403)
check("a web page cannot reach them", knock({**good, "Origin": "https://example.invalid"}) == 403
      and knock({**good, "Host": "example.invalid"}) == 403 and knock(good, path="/other") == 403)
check("it listens on this computer only", provider._bridge.server.server_address[0] == "127.0.0.1")
provider.close()


def one(words, **options):
    provider = stand_in()
    session = agent.Session(provider)
    session.ask(words)
    finish(session, **options)
    provider.close()
    return session


session = one('NOLOGIN')
check("not signed in is said plainly", any("not signed in" in t for t in texts(session, "error"))
      and claude_code.known_status() is None, session.log)
claude_code._known["value"] = {"installed": True, "signed_in": True, "account": "x"}
session = one('EXTRA\nCALL add_object {"shape": "CUBE", "name": "NeverMade"}')
check("tools of its own stop the request", any("tools of its own" in t for t in texts(session, "error"))
      and "NeverMade" not in bpy.data.objects, session.log)
session = one('CRASH')
check("a crash is reported", any("something broke inside" in t for t in texts(session, "error")), session.log)
check("the default model is left to Claude Code", "--model" not in runs()[-1]["args"])

# Stopping while a question waits.
provider = stand_in()
session = agent.Session(provider)
session.ask('CALL run_python {"why": "a test", "code": "pass"}')
end = time.monotonic() + 30
while session.status != "approval" and time.monotonic() < end:
    session.tick()
    time.sleep(0.02)
check("it waits for the answer", session.status == "approval")
process = provider._process
session.stop()
check("stopping ends Claude Code", process is not None and process.poll() is not None and provider._process is None,
      process and process.poll())
provider.add_user("once more")
reply = provider.step()
check("and it can be asked again", reply.stop == "done", reply.text)
provider.close()

common.finish()
