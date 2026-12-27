# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Claude through Claude Code, the program Anthropic publishes, signed in by the person.

aratasi never sees a password or a token: Claude Code keeps its own sign-in. What it
gets from aratasi is the conversation and aratasi's own tools, served to it on this
computer only. Its own tools (shell, files, web) are switched off, so every change
still passes the assistant's questions, as with the other choices.

To the assistant this is a provider like any other: ``step`` returns the next tool
call Claude Code wants, the tool runs where all tools run, and ``add_results`` hands
the answer back to the waiting call. Nothing here may touch ``bpy``.
"""

import atexit
import json
import os
import queue
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import providers

SERVER = "aratasi"
INSTALL_URL = "https://code.claude.com/docs/en/setup"

# Models offered in the settings; '' leaves the choice to Claude Code.
MODELS = (
    ('', "Your usual model", "Whatever Claude Code would pick"),
    ('opus', "Claude Opus", "Best results"),
    ('sonnet', "Claude Sonnet", "Uses your limits more slowly"),
    ('haiku', "Claude Haiku", "Fastest, lightest on limits"),
)

_QUIET_LIMIT = 900  # Seconds without a word from Claude Code before giving up.
_REQUEST_LIMIT = 16 * 1024 * 1024  # Bytes of one tool call.

# Set by a Claude Code that happens to have started aratasi: they belong to that session.
_SESSION_VARIABLES = (
    "CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_CHILD_NOTES_DIR",
    "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_STARTER_READS_FOLDER_SETTINGS",
)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def environment():
    """
    What Claude Code is started with. How the person signs in is left as it is;
    what is switched off is everything of theirs that would add tools.
    """
    env = {key: value for key, value in os.environ.items() if key not in _SESSION_VARIABLES}
    env.update({
        "ENABLE_CLAUDEAI_MCP_SERVERS": "false",  # Connectors of the account.
        "CLAUDE_CODE_DISABLE_ARTIFACT": "1",
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",  # Notes written for programming work.
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "ENABLE_TOOL_SEARCH": "false",  # All of aratasi's tools are there from the start.
    })
    return env


def find():
    """The Claude Code program, or an empty string."""
    found = shutil.which("claude")
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        places = [os.path.join(home, ".local", "bin", "claude.exe"),
                  os.path.join(os.environ.get("APPDATA", ""), "npm", "claude.cmd")]
    else:
        places = [os.path.join(home, ".local", "bin", "claude"), "/usr/local/bin/claude",
                  "/opt/homebrew/bin/claude"]
    for path in [found, *places]:
        if not path or not os.path.isfile(path):
            continue
        if not path.lower().endswith((".cmd", ".bat", ".ps1")):
            return path
        # A script in front of the program: its arguments would be read by the shell.
        program = os.path.join(os.path.dirname(path), "node_modules", "@anthropic-ai", "claude-code", "bin",
                               "claude.exe")
        if os.path.isfile(program):
            return program
    return ""


def status(executable=""):
    """
    ``{"installed", "signed_in", "account"}``, asked of Claude Code. ``account`` says in
    words what use is counted against; no name or address is read.
    """
    executable = executable or find()
    if not executable:
        return {"installed": False, "signed_in": False, "account": ""}
    try:
        answer = subprocess.run(
            [executable, "auth", "status"], capture_output=True, timeout=30, env=environment(),
            stdin=subprocess.DEVNULL, creationflags=_NO_WINDOW)
        data = json.loads(answer.stdout.decode("utf-8", "replace"))
        signed_in = bool(data.get("loggedIn"))
        plan = data.get("subscriptionType") or ""
        method = data.get("authMethod") or ""
    except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
        return {"installed": True, "signed_in": None, "account": ""}
    account = ""
    if signed_in:
        if method == "claude.ai" and plan:
            account = "your Claude {:s} plan".format(plan.title())
        elif method == "claude.ai":
            account = "your Claude account"
        else:
            account = "an API account, billed per use"
    return {"installed": True, "signed_in": signed_in, "account": account}


_known = {"value": None, "asking": False}


def known_status():
    """What was last heard, without asking again. ``None`` before the first answer."""
    return _known["value"]


def refresh_status():
    """Ask again on a thread of its own, as it takes a second."""
    if _known["asking"]:
        return
    _known["asking"] = True

    def work():
        try:
            _known["value"] = status()
        finally:
            _known["asking"] = False

    threading.Thread(target=work, daemon=True).start()


def asking():
    return _known["asking"]


def forget_status():
    _known["value"] = None


def sign_in(executable=""):
    """
    Start Claude Code's own sign-in, which opens the browser. On Windows it gets a
    window of its own, where it can also ask for the code the page shows.
    """
    executable = executable or find()
    if not executable:
        raise providers.ProviderError("Claude Code is not installed on this computer")
    options = {}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NEW_CONSOLE
    try:
        return subprocess.Popen([executable, "auth", "login"], env=environment(), **options)
    except OSError as ex:
        raise providers.ProviderError("Claude Code could not be started: {!s}".format(ex)) from None


class _Slot:
    """One tool call of Claude Code's, waiting for its answer."""

    def __init__(self):
        self.ready = threading.Event()
        self.result = None

    def answer(self, result):
        self.result = result
        self.ready.set()


class _Bridge:
    """aratasi's tools, offered to Claude Code over MCP on this computer only."""

    def __init__(self, tools, events):
        self.events = events
        self.token = secrets.token_urlsafe(32)
        self.slots = {}
        self.closed = False
        self._count = 0
        self._lock = threading.Lock()
        self.tools = [
            {"name": t["name"], "description": t["description"], "inputSchema": t["parameters"],
             # Scene listings can be long, and there is no file tool to read them from.
             "_meta": {"anthropic/maxResultSizeChars": 400000}}
            for t in tools]
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:{:d}/mcp".format(self.server.server_address[1])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def config(self):
        day = 24 * 60 * 60 * 1000  # A question may wait as long as the person likes.
        return {"mcpServers": {SERVER: {
            "type": "http", "url": self.url, "headers": {"Authorization": "Bearer " + self.token},
            "alwaysLoad": True, "timeout": day}}}

    def place(self, name, arguments):
        """Queue a call for the assistant and return what will carry its answer."""
        slot = _Slot()
        with self._lock:
            self._count += 1
            call = providers.Call("claude_{:d}".format(self._count), name, arguments)
            if self.closed:
                slot.answer(None)
                return slot
            self.slots[call.id] = slot
        self.events.put(("call", call))
        return slot

    def answer(self, result):
        with self._lock:
            slot = self.slots.pop(result.call.id, None)
        if slot is not None:
            slot.answer(result)

    def release(self):
        """Let every waiting call go, unanswered."""
        with self._lock:
            slots, self.slots = list(self.slots.values()), {}
        for slot in slots:
            slot.answer(None)

    def close(self):
        self.closed = True
        self.release()
        self.server.shutdown()
        self.server.server_close()


def _tool_content(result):
    if result is None:
        return {"content": [{"type": "text", "text": "The person stopped the assistant."}], "isError": True}
    content = [{"type": "text", "text": result.text or "done"}]
    if result.image_png:
        content.append({"type": "image", "data": result.image_png, "mimeType": "image/png"})
    return {"content": content, "isError": bool(result.is_error)}


def _handler(bridge):
    class Handler(BaseHTTPRequestHandler):
        timeout = 60  # For reading a request; waiting for an answer is not reading.

        def log_message(self, *_args):
            pass

        def _plain(self, code, body=None):
            data = b"" if body is None else json.dumps(body).encode("utf-8")
            self.send_response(code)
            if data:
                self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _trusted(self):
            # The token keeps other programs out; the rest keeps web pages out.
            sent = self.headers.get("Authorization", "").encode("utf-8", "replace")
            return (secrets.compare_digest(sent, ("Bearer " + bridge.token).encode("ascii"))
                    and self.headers.get("Host") == "127.0.0.1:{:d}".format(self.server.server_address[1])
                    and self.headers.get("Origin") is None)

        def do_GET(self):
            self._plain(405 if self._trusted() else 403)

        do_DELETE = do_GET

        def do_POST(self):
            if not self._trusted() or self.path != "/mcp":
                self._plain(403)
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
                if not 0 < length <= _REQUEST_LIMIT:
                    raise ValueError
                message = json.loads(self.rfile.read(length))
                method = message["method"]
                params = message.get("params") or {}
            except (ValueError, KeyError, TypeError, OSError):
                self._plain(400)
                return
            if "id" not in message:  # A notification needs no reply.
                self._plain(202)
                return
            reply = {"jsonrpc": "2.0", "id": message["id"]}
            if method == "initialize":
                reply["result"] = {
                    "protocolVersion": params.get("protocolVersion") or "2025-06-18",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER, "version": "1.0"}}
            elif method == "tools/list":
                reply["result"] = {"tools": bridge.tools}
            elif method == "ping":
                reply["result"] = {}
            elif method == "tools/call":
                self._call(reply, params)
                return
            else:
                reply["error"] = {"code": -32601, "message": "not offered"}
            self._plain(200, reply)

        def _call(self, reply, params):
            arguments = params.get("arguments")
            slot = bridge.place(str(params.get("name", "")), arguments if isinstance(arguments, dict) else {})
            # An open stream with a sign of life now and then: the person may take a while to answer.
            self.close_connection = True
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                while not slot.ready.wait(10):
                    self.wfile.write(b": waiting\n\n")
                    self.wfile.flush()
                reply["result"] = _tool_content(slot.result)
                self.wfile.write(b"event: message\ndata: " + json.dumps(reply).encode("utf-8") + b"\n\n")
                self.wfile.flush()
            except OSError:
                pass  # Claude Code has gone.

    return Handler


class ClaudeCode:
    name = "Claude"
    sees_images = True

    def __init__(self, model, system, tools, *, folder="", executable=""):
        self.model = model
        self.system = system
        self.folder = folder  # Where Claude Code is run, and keeps its record of the conversation from.
        self.executable = executable
        self._tools = tools
        self._session = ""  # Claude Code's conversation, once a turn has gone through.
        self._prompt = []
        self._events = queue.Queue()
        self._bridge = None
        self._process = None
        self._files = []
        self._wanted = False  # Cleared when the turn is given up, also before it has started.
        self._lock = threading.Lock()
        atexit.register(self.close)

    def add_user(self, text):
        self.interrupt()  # A new request: whatever was still running belongs to the last one.
        self._prompt.append(text)
        self._wanted = True

    def add_results(self, results):
        for result in results:
            if self._bridge is not None:
                self._bridge.answer(result)

    # -----------------------------------------------------------------------
    # Running it

    def _file(self, name, text):
        path = os.path.join(self.folder, name)
        # Readable by its owner only: one of these holds the key to the tools.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        self._files.append(path)
        return path

    def command(self, executable, session, mcp_file, system_file, settings_file):
        command = [
            executable, "-p", "--output-format", "stream-json", "--verbose",
            # The person's own settings stay, as how they sign in can be part of them,
            # but their hooks, plugins' commands, skills and servers are left out.
            "--setting-sources", "user", "--settings", settings_file,
            "--tools", "",  # None of its own tools.
            "--strict-mcp-config", "--mcp-config", mcp_file,
            "--allowedTools", "mcp__" + SERVER, "--permission-mode", "dontAsk",
            "--disable-slash-commands", "--no-chrome",
            "--system-prompt-file", system_file,
        ]
        command += ["--resume", session] if self._session else ["--session-id", session]
        if self.model:
            command += ["--model", self.model]
        return command

    def _start(self):
        executable = self.executable or find()
        if not executable:
            raise providers.ProviderError("Claude Code is not installed on this computer")
        if not self.folder:
            self.folder = tempfile.mkdtemp(prefix="aratasi-claude-")
        prompt = "\n\n".join(self._prompt)
        self._prompt = []
        self._events = queue.Queue()
        session = self._session or str(uuid.uuid4())
        try:
            os.makedirs(self.folder, exist_ok=True)
            if self._bridge is None:
                self._bridge = _Bridge(self._tools, self._events)
            self._bridge.events = self._events
            mine = secrets.token_hex(4)
            mcp_file = self._file("tools-{:s}.json".format(mine), json.dumps(self._bridge.config()))
            system_file = self._file("system-{:s}.md".format(mine), self.system)
            settings_file = self._file("settings-{:s}.json".format(mine), json.dumps({"disableAllHooks": True}))
            process = subprocess.Popen(
                self.command(executable, session, mcp_file, system_file, settings_file),
                cwd=self.folder, env=environment(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=_NO_WINDOW)
        except OSError as ex:
            self._tidy()
            raise providers.ProviderError("Claude Code could not be started: {!s}".format(ex)) from None
        with self._lock:
            if not self._wanted:
                process.kill()
                self._tidy()
                raise providers.ProviderError("Stopped")
            self._process = process
        self._starting = session
        events = self._events
        errors = []

        def read_errors():
            for line in process.stderr:
                errors.append(line.decode("utf-8", "replace").strip())
                del errors[:-20]

        error_thread = threading.Thread(target=read_errors, daemon=True)
        error_thread.start()

        def read():
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if isinstance(event, dict):
                    events.put(("event", event))
            process.wait()
            error_thread.join(5)
            events.put(("exit", "\n".join(line for line in errors if line)))

        threading.Thread(target=read, daemon=True).start()

        def write():
            try:
                process.stdin.write(prompt.encode("utf-8"))
                process.stdin.close()
            except OSError:
                pass  # It stopped early; its own message says why.

        threading.Thread(target=write, daemon=True).start()

    def _refused(self, message):
        """The error to show for what Claude Code said went wrong."""
        message = _explain(message)
        if "not signed in" in message:
            forget_status()  # What was known about the sign-in is out of date.
        return providers.ProviderError(message)

    def _fail(self, message):
        self.interrupt()
        return providers.ProviderError(message)

    def step(self):
        if self._process is None:
            if not self._prompt:
                raise providers.ProviderError("Claude Code stopped. Ask again")
            self._start()
        events = self._events
        text = []
        while True:
            try:
                kind, value = events.get(timeout=_QUIET_LIMIT)
            except queue.Empty:
                raise self._fail("Claude Code sent nothing for a long time") from None

            if kind == "call":
                calls = [value]
                # Others asked for at the same moment are answered together.
                time.sleep(0.1)
                later = []
                while not events.empty():
                    item = events.get_nowait()
                    if item[0] == "call":
                        calls.append(item[1])
                    else:
                        later.append(item)
                for item in later:
                    words = _words(item[1]) if item[0] == "event" else ""
                    if words:
                        text.append(words)
                    else:
                        events.put(item)
                return providers.Reply("\n".join(text).strip(), calls, stop="tools")

            if kind == "stopped":
                raise providers.ProviderError("Stopped")

            if kind == "exit":
                self.interrupt()
                raise self._refused(value or "Claude Code ended without an answer")

            event = value
            if event.get("type") == "system" and event.get("subtype") == "init":
                problem = _unsafe(event)
                if problem:
                    raise self._fail(problem)
            elif event.get("type") == "result":
                self._end()
                if event.get("is_error") or event.get("subtype") != "success":
                    message = event.get("result") or " ".join(map(str, event.get("errors") or ())) or "it could not finish"
                    raise self._refused(str(message))
                self._session = self._starting
                return providers.Reply("\n".join(text).strip())
            else:
                words = _words(event)
                if words:
                    text.append(words)

    # -----------------------------------------------------------------------
    # Ending it

    def _end(self):
        """The turn is over: let the program finish writing and leave."""
        process, self._process = self._process, None
        if process is not None:
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
        self._tidy()

    def _tidy(self):
        for path in self._files:
            try:
                os.remove(path)
            except OSError:
                pass
        self._files = []

    def interrupt(self):
        """Give up on the turn in progress, if there is one."""
        with self._lock:
            self._wanted = False
            process, self._process = self._process, None
        if process is None:
            return
        process.kill()
        if self._bridge is not None:
            self._bridge.release()
        self._events.put(("stopped", ""))
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass
        self._tidy()

    def close(self):
        self.interrupt()
        bridge, self._bridge = self._bridge, None
        if bridge is not None:
            bridge.close()
        atexit.unregister(self.close)


def _words(event):
    """What Claude said to the person in this event."""
    if event.get("type") != "assistant" or event.get("parent_tool_use_id") or event.get("isApiErrorMessage"):
        return ""
    content = (event.get("message") or {}).get("content") or []
    return "\n".join(
        block.get("text", "") for block in content if isinstance(block, dict) and block.get("type") == "text").strip()


def _unsafe(init):
    """
    Why this start of Claude Code must not be used, or an empty string. Anything it
    offers beyond aratasi's tools could act without the person being asked.
    """
    ours = "mcp__{:s}__".format(SERVER)
    extra = [name for name in init.get("tools") or () if not name.startswith(ours) and name != "EndConversation"]
    if extra:
        return ("Claude Code offered tools of its own ({:s}), so the request was stopped. "
                "This version may not work with aratasi yet.".format(", ".join(extra[:5])))
    for server in init.get("mcp_servers") or ():
        if server.get("name") == SERVER and server.get("status") in ("failed", "needs-auth", "disabled"):
            return "Claude Code could not reach aratasi's tools"
    return ""


def _explain(message):
    message = message.strip()
    lower = message.lower()
    if "/login" in lower or "not logged in" in lower or "invalid api key" in lower or "authentication" in lower:
        return "Claude Code is not signed in. Use Sign in under the Assistant settings"
    if "unknown option" in lower or "unknown argument" in lower:
        return "This Claude Code is too old for aratasi. Update it: claude update"
    return "Claude Code: " + message[-600:]
