"""
The choices of where the assistant's model runs: OpenRouter and Kilo against a
stand-in service on this computer, and Claude Code, Codex and Antigravity against
stand-in programs.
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
from ui_aratasi.assistant import agent, antigravity, claude_code, codex, keystore, programs, providers, tools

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
check("a half written call is not run, and the model hears why", "readable JSON" in tools.run(reply.calls[0].name, reply.calls[0].input)[0],
      reply.calls)
replies[:] = [said(calls=[("add_object", "[1, 2]")])]
reply = provider.step()
check("arguments that are no object are not run, and the model hears why", tools.run(reply.calls[0].name, reply.calls[0].input)[2] and
      provider.messages[-1]["tool_calls"][0]["function"]["arguments"] == "{}", reply.calls)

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

check("seven places to run", [c[0] for c in assistant.CHOICES] ==
      ["claude_code", "codex", "antigravity", "anthropic", "openrouter", "kilo", "ollama"])
check("each has a short name", set(assistant.SHORT) == {c[0] for c in assistant.CHOICES})
bpy.context.preferences.system.use_online_access = True
for key in assistant.PROGRAMS:
    programs.known[key] = {"installed": True, "signed_in": True, "account": "your Claude Max plan"}
state.put("assistant_accepted_antigravity", True)
kinds = {"claude_code": claude_code.ClaudeCode, "codex": codex.Codex, "antigravity": antigravity.Antigravity,
         "anthropic": providers.Anthropic, "openrouter": providers.Gateway, "kilo": providers.Gateway,
         "ollama": providers.Ollama}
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
programs.known["claude_code"] = {"installed": True, "signed_in": False, "account": ""}
check("signing in is asked for", "Sign in" in assistant.problem_before_sending()
      and assistant.program_summary("claude_code") == ("Not signed in yet.", "sign_in"))
programs.known["claude_code"] = {"installed": False, "signed_in": False, "account": ""}
check("a missing program is said", "not installed" in assistant.problem_before_sending()
      and assistant.program_summary("claude_code")[1] == "install")
programs.known["claude_code"] = {"installed": True, "signed_in": True, "account": "your Claude Pro plan"}
check("ready when signed in", assistant.problem_before_sending() == ""
      and assistant.program_summary("claude_code") == ("Signed in: use counts against your Claude Pro plan.", ""))
# A program whose use carries a risk waits for the person to accept it.
state.put("assistant_provider", "antigravity")
state.put("assistant_accepted_antigravity", False)
programs.known.pop("antigravity")
asked = []
refresh = programs.refresh_status
programs.refresh_status = lambda program: asked.append(program.key)
check("nothing is sent before the warning is accepted", "warning" in assistant.problem_before_sending(),
      assistant.problem_before_sending())
check("nor is its sign-in asked about", assistant.program_summary("antigravity") == ("", "") and not asked, asked)
bpy.context.window_manager.aratasi_accept = True
check("the panel's switch accepts it", state.data["assistant_accepted_antigravity"])
bpy.context.preferences.system.use_online_access = False
assistant.program_status("antigravity", again=True)
check("offline its sign-in is not asked about either", not asked, asked)
bpy.context.preferences.system.use_online_access = True
assistant.program_status("antigravity")
check("then it is", asked == ["antigravity"], asked)
programs.refresh_status = refresh
check("the warning speaks of the account", "suspended" in antigravity.Antigravity.warning)


class Answer:
    def __init__(self, code, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out.encode(), err.encode()


def signed(kind, *answer):
    kind.ask = classmethod(lambda cls, executable, *arguments: Answer(*answer))
    try:
        return kind.status("program")
    finally:
        del kind.ask


class CodexAsked(codex.Codex):
    pass


class AntigravityAsked(antigravity.Antigravity):
    pass


found = signed(CodexAsked, 0, "", "Logged in using ChatGPT\n")
check("Codex with a ChatGPT plan", found["signed_in"] and found["account"] == "your ChatGPT plan", found)
found = signed(CodexAsked, 0, "", "API key configured - sk-abc***xyz\n")
check("Codex with a key, which is not repeated", found["account"] == "an OpenAI API key, billed per use"
      and "sk-" not in str(found), found)
check("Codex not signed in", signed(CodexAsked, 1, "", "Not logged in\n")["signed_in"] is False)
check("Codex that cannot tell", signed(CodexAsked, 1, "", "Error checking login status: x")["signed_in"] is None)
check("Antigravity signed in", signed(AntigravityAsked, 0)["account"] == "your Google account")
check("Antigravity not signed in", signed(AntigravityAsked, 1, "", "Error: not authenticated")["signed_in"] is False)
check("Antigravity that could not reach Google",
      signed(AntigravityAsked, 1, "", "Error: could not verify saved credentials: ...")["signed_in"] is None)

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
for word, error, pause in (("REFUSED", "authentication_failed", 30), ("BUSY", "overloaded", 0)):
    if word in prompt:
        for attempt in range(1, 6):
            out({"type": "system", "subtype": "api_retry", "attempt": attempt, "max_retries": 10, "error": error})
            time.sleep(pause if attempt > 2 else 0)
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
    def prepare(self, executable, session, prompt):
        command, standard_input = super().prepare(executable, session, prompt)
        return [executable, program] + command[1:], standard_input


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


programs.known["claude_code"] = {"installed": True, "signed_in": True, "account": "x"}
programs.QUIET_LIMIT = 60  # A fault here must end the test, not hang it.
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
port = provider.bridge.server.server_address[1]


def knock(headers, method="POST", path="/mcp"):
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    link.request(method, path, body if method == "POST" else None, headers)
    status = link.getresponse().status
    link.close()
    return status


good = dict(provider.bridge.headers)
check("the tools answer only with the key", knock(good) == 200 and knock({}) == 403
      and knock({"Authorization": "Bearer wrong"}) == 403)
check("a web page cannot reach them", knock({**good, "Origin": "https://example.invalid"}) == 403
      and knock({**good, "Host": "example.invalid"}) == 403 and knock(good, path="/other") == 403)
check("it listens on this computer only", provider.bridge.server.server_address[0] == "127.0.0.1")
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
      and programs.known.get("claude_code") is None, session.log)
programs.known["claude_code"] = {"installed": True, "signed_in": True, "account": "x"}
programs.known["claude_code"] = {"installed": True, "signed_in": True, "account": "x"}
began = time.monotonic()
session = one('REFUSED')
check("a refused sign-in is not tried for minutes", any("not signed in" in t for t in texts(session, "error"))
      and time.monotonic() - began < 20, (time.monotonic() - began, session.log))
programs.known["claude_code"] = {"installed": True, "signed_in": True, "account": "x"}
session = one('BUSY')
check("a busy service is waited for", not texts(session, "error"), session.log)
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

# -----------------------------------------------------------------------------
print("Codex")

CODEX = r'''
import json, sys
log = open(sys.argv[0] + ".log", "a", encoding="utf-8")
def note(**entry):
    log.write(json.dumps(entry) + "\n")
    log.flush()
def out(message):
    sys.stdout.write(json.dumps(message) + "\n")
    sys.stdout.flush()
def read():
    line = sys.stdin.readline()
    if not line:
        sys.exit(0)
    message = json.loads(line)
    note(got=message)
    return message
turns, model = 0, ""
note(started=sys.argv[1:])
while True:
    message = read()
    method = message.get("method")
    if method == "initialize":
        out({"id": message["id"], "result": {}})
    elif method == "thread/start":
        model = message["params"].get("model", "")
        result = {"thread": {"id": "thread-1"}, "isolatedDynamicTools": True}
        if model == "old":
            del result["isolatedDynamicTools"]
        out({"id": message["id"], "result": result})
    elif method == "turn/start":
        turns += 1
        turn = "turn-%d" % turns
        prompt = message["params"]["input"][0]["text"]
        out({"id": message["id"], "result": {"turn": {"id": turn}}})
        out({"method": "turn/started", "params": {"turn": {"id": turn}}})
        def item(kind, **more):
            out({"method": "item/completed", "params": {"turnId": turn, "item": dict(type=kind, **more)}})
        if "CRASH" in prompt:
            sys.exit("something broke inside")
        if "NOLOGIN" in prompt:
            out({"method": "turn/completed", "params": {"turn": {"id": turn, "status": "failed",
                 "error": {"message": "401 Unauthorized"}}}})
            continue
        if "EXTRA" in prompt:
            item("commandExecution", command="del everything")
        if "APPROVE" in prompt:
            out({"id": 500, "method": "item/commandExecution/requestApproval", "params": {"turnId": turn}})
        heard, stopped = [], False
        for line in prompt.splitlines():
            if not line.startswith("CALL "):
                continue
            _, name, arguments = line.split(" ", 2)
            item("agentMessage", text="Using " + name)
            out({"id": 1000 + len(heard), "method": "item/tool/call",
                 "params": {"turnId": turn, "tool": name, "arguments": json.loads(arguments)}})
            answer = read()
            while "result" not in answer:
                stopped = stopped or answer.get("method") == "turn/interrupt"
                answer = read()
            content = answer["result"]["contentItems"]
            heard.append([name, not answer["result"]["success"], content[0]["text"][:300], len(content)])
            if stopped:
                break
        if stopped:
            out({"method": "turn/completed", "params": {"turn": {"id": turn, "status": "interrupted"}}})
            continue
        item("agentMessage", text=json.dumps(heard))
        out({"method": "turn/completed", "params": {"turn": {"id": turn, "status": "completed"}}})
'''


def stand_in_program(name, source):
    folder = os.path.join(common.out_folder(), name + " stand-in")
    shutil.rmtree(folder, ignore_errors=True)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "stand_in.py")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(source)
    return folder, path


def logged(path):
    with open(path + ".log", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle]


codex_folder, codex_program = stand_in_program("codex", CODEX)


class CodexStandIn(codex.Codex):
    def command(self, executable):
        return [executable, codex_program] + super().command(executable)[1:]


def codex_one(words="", model="", **options):
    provider = CodexStandIn(model, "system words", tools.TOOLS, folder=codex_folder, executable=sys.executable)
    session = agent.Session(provider)
    if words:
        session.ask(words)
        finish(session, **options)
    return provider, session


def sent(path, method):
    return [e["got"] for e in logged(path) if e.get("got", {}).get("method") == method]


provider, session = codex_one(
    'CALL add_object {"shape": "CUBE", "name": "ByCodex", "location": [0, 0, 1]}\n'
    'CALL run_python {"why": "a test", "code": "import bpy\\nbpy.data.objects.new(\'Sneaked2\', None)"}\n'
    'CALL run_command {"command": "aratasi.assistant_key"}\n'
    'CALL no_such_tool {}', model="gpt-x", answer=False)
results = heard(session)
check("Codex's calls run in aratasi", "ByCodex" in bpy.data.objects and not results[0][1], results[0])
check("a script still asks first", results[1][1] and "Sneaked2" not in bpy.data.objects, results[1])
check("and the rest stays refused", results[2][1] and results[3][1], results[2:])
opened = sent(codex_program, "thread/start")[0]["params"]
check("it is asked for a thread with aratasi's tools alone",
      opened["isolatedDynamicTools"] is True and opened["environments"] == [] and opened["sandbox"] == "read-only"
      and opened["approvalPolicy"] == "never" and opened["ephemeral"] is True and opened["model"] == "gpt-x"
      and [t["name"] for t in opened["dynamicTools"]] == [t["name"] for t in tools.TOOLS], sorted(opened))
check("with aratasi's instructions", opened["baseInstructions"] == "system words")
process = provider._process
session.ask("and again")
finish(session)
check("the next request goes to the same conversation", provider._process is process
      and len(sent(codex_program, "thread/start")) == 1 and len(sent(codex_program, "turn/start")) == 2)
# Giving up on a turn keeps the program and its conversation.
provider.add_user('CALL add_object {"shape": "CUBE", "name": "GivenUp"}')
reply = provider.step()
provider.interrupt()
provider.add_user("after that")
reply = provider.step()
check("a turn given up leaves the conversation", reply.stop == "done" and provider._process is process
      and len(sent(codex_program, "turn/interrupt")) == 1 and "GivenUp" not in bpy.data.objects, reply.text)
provider.close()
check("closing ends the program", process.poll() is not None)

for words, expected in (("EXTRA", "outside aratasi's tools"), ("APPROVE", "outside aratasi's tools"),
                        ("CRASH", "something broke inside"), ("NOLOGIN", "not signed in")):
    programs.known["codex"] = {"installed": True, "signed_in": True, "account": "x"}
    provider, session = codex_one(words + '\nCALL add_object {"shape": "CUBE", "name": "NeverMade2"}')
    check("Codex: {:s} is stopped and said".format(words), any(expected in t for t in texts(session, "error"))
          and "NeverMade2" not in bpy.data.objects and provider._process is (None if words != "x" else 0),
          (session.log, provider._process))
    provider.close()
check("a lapsed sign-in is forgotten", "codex" not in programs.known)
provider, session = codex_one("hello", model="old")
check("a Codex that keeps its own tools is not used",
      any("cannot be held" in t for t in texts(session, "error")) and provider._process is None, session.log)
provider.close()

# -----------------------------------------------------------------------------
print("Antigravity")

ANTIGRAVITY = r'''
import json, os, sys, urllib.request
args = sys.argv[1:]
def value(flag):
    return args[args.index(flag) + 1]
server = json.load(open(os.path.join(".agents", "mcp_config.json")))["mcpServers"]["aratasi"]
agent = open(os.path.join(".agents", "agents", value("--agent") + ".md"), encoding="utf-8").read()
prompt = json.loads(sys.stdin.buffer.readline())["message"]["content"]
with open(sys.argv[0] + ".log", "a", encoding="utf-8") as log:
    log.write(json.dumps({"args": args, "agent": agent, "server": server, "prompt": prompt,
                          "settings": json.loads(value("--settings")), "cwd": os.getcwd(),
                          "home": [os.environ.get("HOME"), os.environ.get("USERPROFILE")]}) + "\n")
def out(event, **body):
    sys.stdout.write(json.dumps({"event": event, event: body}) + "\n")
    sys.stdout.flush()
def ask(method, params):
    request = urllib.request.Request(server["serverUrl"], json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(), server["headers"])
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=120) as response:
        body = response.read().decode()
    if "data: " in body:
        body = body.split("data: ", 1)[1].split("\n\n", 1)[0]
    return json.loads(body)["result"]
conversation = value("--conversation") if "--conversation" in args else "talk-1"
out("init", conversation_id=conversation)
def step(index, kind, state="DONE", **more):
    out("step_update", conversation_id=conversation, step_index=index, state=state, step_type=kind, **more)
if "FAIL" in prompt:
    out("result", conversation_id=conversation, status="ERROR", error="quota used up")
    sys.exit(3)
if "EXTRA" in prompt:
    step(1, "tool", tool_name="run_command")
step(1, "tool", state="ERROR", tool_name="no_such_thing")
step(2, "tool", tool_name="manage_task")
heard = []
for number, line in enumerate(prompt.splitlines()):
    if line.startswith("CALL "):
        _, name, arguments = line.split(" ", 2)
        step(10 + number, "agent_response", state="ACTIVE", text_delta="Using ")
        step(10 + number, "agent_response", text_delta=name)
        answer = ask("tools/call", {"name": name, "arguments": json.loads(arguments)})
        picture = [(c["mimeType"], len(c["data"]) * 3 // 4, c["data"][:4]) for c in answer["content"][1:]]
        heard.append([name, answer["isError"], answer["content"][0]["text"][:300], len(answer["content"]), picture])
step(99, "agent_response", text_delta=json.dumps(heard))
out("result", conversation_id=conversation, status="SUCCESS", response="done")
'''

agy_folder, agy_program = stand_in_program("antigravity", ANTIGRAVITY)
antigravity.home["path"] = os.path.join(agy_folder, "home")


class AntigravityStandIn(antigravity.Antigravity):
    said = "1.6.4"

    def version(self, executable):
        return self.said

    def prepare(self, executable, session, prompt):
        command, standard_input = super().prepare(executable, session, prompt)
        return [executable, agy_program] + command[1:], standard_input


def agy_one(words, said="1.6.4", **options):
    provider = AntigravityStandIn("", "system words", tools.TOOLS, folder=agy_folder, executable=sys.executable)
    provider.said = said
    session = agent.Session(provider)
    session.ask(words)
    finish(session, **options)
    return provider, session


provider, session = agy_one('CALL add_object {"shape": "CUBE", "name": "ByGemini", "location": [0, 0, 1]}\n'
                            'CALL run_python {"why": "a test", "code": "pass"}', answer=False)
results = heard(session)
check("Antigravity's calls run in aratasi", "ByGemini" in bpy.data.objects and not results[0][1], results[0])
check("a script asks first here too", results[1][1] and "did not allow" in results[1][2], results[1])
check("words that come in pieces are joined", "Using add_object" in texts(session, "assistant"),
      texts(session, "assistant"))
check("a tool that was not there, or does nothing, is let pass", not texts(session, "error"), session.log)
run = logged(agy_program)[0]
args = run["args"]
check("it runs as aratasi's agent, with a server of its own",
      args[args.index("--agent") + 1] == "aratasi" and "--no-server" in args
      and not any("dangerously" in a for a in args), args)
check("the agent names none of Antigravity's tools", "\ntools: []\n" in run["agent"]
      and "excludeDefaultComponents: true" in run["agent"] and "inheritCustomizations: false" in run["agent"]
      and "system words" in run["agent"], run["agent"])
allowed = run["settings"]["permissions"]
check("commands, files and the web are refused as well", allowed["allow"] == ["mcp(aratasi/*)"]
      and {"command(*)", "read_file(*)", "write_file(*)", "read_url(*)"} <= set(allowed["deny"]), allowed)
check("its home is aratasi's, not the person's", run["home"] == [antigravity.home["path"]] * 2, run["home"])
check("a question may take as long as it takes", run["server"]["timeoutSeconds"] == 24 * 60 * 60)
work = os.path.join(agy_folder, "work")
check("the files of the run are removed", not [f for _r, _d, files in os.walk(work) for f in files])
session.ask("and again")
finish(session)
args = logged(agy_program)[-1]["args"]
check("the next request continues the conversation", args[args.index("--conversation") + 1] == "talk-1", args)
provider.close()

for words, expected in (("EXTRA", "a tool of its own"), ("FAIL", "quota used up")):
    provider, session = agy_one(words + '\nCALL add_object {"shape": "CUBE", "name": "NeverMade3"}')
    check("Antigravity: {:s} is stopped and said".format(words), any(expected in t for t in texts(session, "error"))
          and "NeverMade3" not in bpy.data.objects, session.log)
    provider.close()
provider, session = agy_one("hello", said="1.5.20")
check("an older Antigravity is not used", any("too old" in t for t in texts(session, "error")), session.log)
provider.close()

# It passes on only small pictures.
provider, session = agy_one('CALL look {"view": "FRONT"}')
found = heard(session)[0]
check("a picture is made small enough for it", not found[1] and found[4] and found[4][0][0] == "image/jpeg"
      and 1000 < found[4][0][1] <= 10000 and found[4][0][2] == "/9j/", found)
check("and the model is told what is cut", "cut in the middle" in logged(agy_program)[-1]["agent"])
provider.close()

# Two at once, as two conversations or two windows would have them.
pair = [AntigravityStandIn("", "system words", tools.TOOLS, folder=agy_folder, executable=sys.executable)
        for _each in range(2)]
asked = []
for provider, words in zip(pair, ('CALL get_scene {}', 'CALL look {"view": "TOP"}')):
    provider.add_user(words)
    asked.append(provider.step())
check("two at once each reach their own tools", [[c.name for c in r.calls] for r in asked] == [["get_scene"], ["look"]]
      and pair[0].folder != pair[1].folder, [p.folder for p in pair])
for provider, reply in zip(pair, asked):
    provider.add_results([providers.Result(reply.calls[0], "seen")])
    provider.step()
    provider.close()
check("and leave no folder behind", not any(os.path.exists(p.folder) for p in pair))

common.finish()
