# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Assistants that are programs of their own, such as Claude Code.

The person installs the program and signs in to it; aratasi never sees a password or
a token. What the program gets from aratasi is the conversation and aratasi's own
tools, served to it on this computer only. The program's own tools (shell, files,
web) are switched off, so every change still passes the assistant's questions, as
with the other choices.

To the assistant each is a provider like any other: ``step`` returns the next tool
call the program wants, the tool runs where all tools run, and ``add_results`` hands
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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import providers

SERVER = "aratasi"  # The name the programs know aratasi's tools by.
QUIET_LIMIT = 900  # Seconds without a word from a program before giving up.
_REQUEST_LIMIT = 16 * 1024 * 1024  # Bytes of one tool call.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# What was last heard about each program, and which are being asked right now.
known = {}
_asking = set()


def refresh_status(program):
    """Ask again on a thread of its own, as it takes a second."""
    if program.key in _asking:
        return
    _asking.add(program.key)

    def work():
        try:
            known[program.key] = program.status()
        finally:
            _asking.discard(program.key)

    threading.Thread(target=work, daemon=True).start()


def asking(key=""):
    """Whether that program, or any, is being asked about."""
    return key in _asking if key else bool(_asking)


def locate(name, windows_places, other_places, behind_script=()):
    """
    The program called ``name``, or an empty string. A script standing in front of a
    program is never run, as the shell would read its arguments: ``behind_script``
    says where the program itself lies beside it.
    """
    for path in [shutil.which(name), *(windows_places if sys.platform == "win32" else other_places)]:
        if not path or not os.path.isfile(path):
            continue
        if sys.platform != "win32" or path.lower().endswith(".exe"):
            return path
        for parts in behind_script:
            behind = os.path.join(os.path.dirname(path), *parts)
            if os.path.isfile(behind):
                return behind
    return ""


def with_usual_places(env):
    """
    ``env`` with the folders where programs are usually installed added to where they are looked for. A program started from
    the desktop of a Mac or Linux gets hardly any of them, and one installed with npm then does not find Node.
    """
    if sys.platform != "win32":
        places = ["/opt/homebrew/bin", "/usr/local/bin", os.path.join(os.path.expanduser("~"), ".local", "bin")]
        known_places = env.get("PATH", "").split(os.pathsep)
        env["PATH"] = os.pathsep.join([p for p in known_places if p] + [p for p in places if p not in known_places])
    return env


class _Slot:
    """One tool call of the program's, waiting for its answer."""

    def __init__(self):
        self.ready = threading.Event()
        self.result = None

    def answer(self, result):
        self.result = result
        self.ready.set()


class Bridge:
    """aratasi's tools, offered over MCP on this computer only."""

    def __init__(self, tools, events, prefix):
        self.events = events
        self.prefix = prefix  # Of the call ids.
        self.token = secrets.token_urlsafe(32)
        self.slots = {}
        self.closed = False
        self._count = 0
        self._lock = threading.Lock()
        self.tools = [
            {"name": t["name"], "description": t["description"], "inputSchema": t["parameters"],
             # Scene listings can be long, and there is no file tool to read them from.
             "_meta": {"anthropic/maxResultSizeChars": 400000, "anthropic/alwaysLoad": True,
                       "antigravity/alwaysLoad": True}}
            for t in tools]
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler(self))
        self.server.daemon_threads = True
        self.url = "http://127.0.0.1:{:d}/mcp".format(self.server.server_address[1])
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def headers(self):
        return {"Authorization": "Bearer " + self.token}

    def place(self, name, arguments):
        """Queue a call for the assistant and return what will carry its answer."""
        slot = _Slot()
        with self._lock:
            self._count += 1
            call = providers.Call("{:s}_{:d}".format(self.prefix, self._count), name, arguments)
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
        content.append({"type": "image", "data": result.image_png, "mimeType": result.image_type})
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

        def _drain(self):
            # Closing with the request unread resets the connection, and the refusal is lost.
            try:
                left = min(int(self.headers.get("Content-Length", 0)), _REQUEST_LIMIT)
                while left > 0:
                    got = self.rfile.read(min(left, 65536))
                    if not got:
                        break
                    left -= len(got)
            except (ValueError, OSError):
                pass

        def do_GET(self):
            self._plain(405 if self._trusted() else 403)

        do_DELETE = do_GET

        def do_POST(self):
            if not self._trusted() or self.path != "/mcp":
                self._drain()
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
                pass  # The program has gone.

    return Handler


class Program:
    """One conversation with such a program. A subclass says how that program is spoken to."""

    key = ""  # Its name in the settings.
    name = ""  # Of the model, in messages.
    title = ""  # Of the program.
    install_url = ""
    MODELS = ()  # (id, name, what to know); '' leaves the choice to the program.
    sees_images = True
    warning = ""  # A risk the person has to accept before this program is used.
    status_goes_online = False  # Whether asking about the sign-in already reaches its service.

    # -----------------------------------------------------------------------
    # What a subclass answers.

    @classmethod
    def find(cls):
        """The program, or an empty string."""
        raise NotImplementedError

    @classmethod
    def ask_status(cls, executable):
        """``(signed in: True, False or None if it would not say, account in words)``."""
        raise NotImplementedError

    @classmethod
    def login_arguments(cls):
        raise NotImplementedError

    @classmethod
    def environment(cls):
        return with_usual_places(dict(os.environ))

    def prepare(self, executable, session, prompt):
        """``(command, bytes for its input)``. ``session`` is empty for a new conversation."""
        raise NotImplementedError

    def understand(self, event):
        """
        What one line of the program's output means, as a list of ``("words", text)``,
        ``("conversation", id)``, ``("done", None)``, ``("failed", message)`` and
        ``("unsafe", why it must be stopped)``.
        """
        raise NotImplementedError

    def explain(self, message):
        """``(what to show the person, whether it is about the sign-in)``."""
        message = message.strip()
        lower = message.lower()
        if any(words in lower for words in ("/login", "not logged in", "not signed in", "invalid api key",
                                             "authentication", "unauthorized", "401")):
            return "{:s} is not signed in. Use Sign in under the Assistant settings".format(self.title), True
        if "unknown option" in lower or "unknown argument" in lower or "unexpected argument" in lower:
            return "This {:s} is too old for aratasi. Update it".format(self.title), False
        return "{:s}: {:s}".format(self.title, message[-600:]), False

    # -----------------------------------------------------------------------
    # The same for all.

    @classmethod
    def status(cls, executable=""):
        """
        ``{"installed", "signed_in", "account"}``. ``account`` says in words what use
        is counted against; no name or address is read.
        """
        executable = executable or cls.find()
        if not executable:
            return {"installed": False, "signed_in": False, "account": ""}
        try:
            signed_in, account = cls.ask_status(executable)
        except (OSError, subprocess.SubprocessError, ValueError, AttributeError):
            signed_in, account = None, ""
        return {"installed": True, "signed_in": signed_in, "account": account}

    @classmethod
    def ask(cls, executable, *arguments):
        """Run the program for a short answer."""
        return subprocess.run(
            [executable, *arguments], capture_output=True, timeout=30, env=cls.environment(),
            stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)

    @classmethod
    def sign_in(cls, executable=""):
        """
        Start the program's own sign-in, which opens the browser. On Windows it gets a
        window of its own, where it can also ask for the code the page shows.
        """
        executable = executable or cls.find()
        if not executable:
            raise providers.ProviderError("{:s} is not installed on this computer".format(cls.title))
        options = {}
        if sys.platform == "win32":
            options["creationflags"] = subprocess.CREATE_NEW_CONSOLE
        try:
            return subprocess.Popen([executable, *cls.login_arguments()], env=cls.environment(), **options)
        except OSError as ex:
            raise providers.ProviderError("{:s} could not be started: {!s}".format(cls.title, ex)) from None

    def __init__(self, model, system, tools, *, folder="", executable=""):
        self.model = model
        self.system = system
        self.folder = folder  # Where the program is run.
        self.executable = executable
        self._tools = tools
        self._session = ""  # The program's conversation, once a turn has gone through.
        self._starting = ""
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

    @property
    def bridge(self):
        return self._bridge

    def write(self, name, text):
        """A file for one turn, in the program's folder."""
        path = os.path.join(self.folder, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # Readable by its owner only: it can hold the key to the tools.
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        self._files.append(path)
        return path

    def _start(self):
        executable = self.executable or self.find()
        if not executable:
            raise providers.ProviderError("{:s} is not installed on this computer".format(self.title))
        if not self.folder:
            self.folder = tempfile.mkdtemp(prefix="aratasi-assistant-")
        prompt = "\n\n".join(self._prompt)
        self._prompt = []
        self._events = events = queue.Queue()
        self._starting = self._session
        try:
            os.makedirs(self.folder, exist_ok=True)
            if self._bridge is None:
                self._bridge = Bridge(self._tools, events, self.key)
            self._bridge.events = events
            command, standard_input = self.prepare(executable, self._session, prompt)
            process = subprocess.Popen(
                command, cwd=self.folder, env=self.environment(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, creationflags=NO_WINDOW)
        except OSError as ex:
            self._tidy()
            raise providers.ProviderError("{:s} could not be started: {!s}".format(self.title, ex)) from None
        with self._lock:
            if not self._wanted:
                process.kill()
                self._tidy()
                raise providers.ProviderError("Stopped")
            self._process = process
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
                process.stdin.write(standard_input)
                process.stdin.close()
            except OSError:
                pass  # It stopped early; its own message says why.

        threading.Thread(target=write, daemon=True).start()

    def _refused(self, message):
        """The error to show for what the program said went wrong."""
        message, about_sign_in = self.explain(message)
        if about_sign_in:
            known.pop(self.key, None)  # What was known about the sign-in is out of date.
        return providers.ProviderError(message)

    def step(self):
        if self._process is None:
            if not self._prompt:
                raise providers.ProviderError("{:s} stopped. Ask again".format(self.title))
            self._start()
        events = self._events
        text = []
        while True:
            try:
                kind, value = events.get(timeout=QUIET_LIMIT)
            except queue.Empty:
                self.interrupt()
                raise providers.ProviderError("{:s} sent nothing for a long time".format(self.title)) from None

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
                for kind, value in later:
                    if kind == "event":
                        kind, value = "meant", self.understand(value)  # Each line is understood once.
                    if kind == "meant" and all(found == "words" for found, _ in value):
                        text += [words for _, words in value]
                    else:
                        events.put((kind, value))
                return providers.Reply("\n".join(text).strip(), calls, stop="tools")

            if kind == "stopped":
                raise providers.ProviderError("Stopped")

            if kind == "exit":
                self.interrupt()
                raise self._refused(value or "it ended without an answer")

            for found, detail in value if kind == "meant" else self.understand(value):
                if found == "words":
                    text.append(detail)
                elif found == "conversation":
                    self._starting = detail
                elif found == "unsafe":
                    self.interrupt()
                    raise providers.ProviderError(detail)
                elif found == "give_up":  # It would go on failing: it is not waited for.
                    self.interrupt()
                    raise self._refused(detail)
                elif found == "failed":
                    self._end()
                    raise self._refused(detail)
                elif found == "done":
                    self._end()
                    self._session = self._starting
                    return providers.Reply("\n".join(text).strip())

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
