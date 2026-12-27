# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
OpenAI's Codex, the program OpenAI publishes, signed in by the person.

Codex is asked for an isolated thread: it then has no tools of its own, none of the
person's tool servers and none of their notes, only the tools aratasi hands it. Its
calls come back over the same pipe, so there is no server to run. The program stays
running between requests, as such a thread cannot be taken up again once it has
gone. See :mod:`programs`.
"""

import json
import os
import queue
import subprocess
import tempfile
import threading
import time

from . import programs, providers

_HANDSHAKE_LIMIT = 60  # Seconds for Codex to start and open a thread.
# What a turn of an isolated thread is made of. Anything else means Codex acted by itself.
_EXPECTED = ("userMessage", "agentMessage", "reasoning", "plan", "dynamicToolCall", "contextCompaction",
             "hookPrompt")
_INSTRUCTIONS = "You work only through the tools you have been given."
_TRIPLES = (("codex-win32-x64", "x86_64-pc-windows-msvc"), ("codex-win32-arm64", "aarch64-pc-windows-msvc"))


class Codex(programs.Program):
    key = "codex"
    name = "GPT"
    title = "Codex"
    install_url = "https://learn.chatgpt.com/docs/codex/cli"
    MODELS = (
        ('', "Your usual model", "Whatever Codex would pick"),
        ('gpt-6.3-astra', "GPT-6.3 Astra", "Most capable"),
        ('gpt-6.2-sol', "GPT-6.2 Sol", "Fast, for everyday work"),
        ('gpt-6.1-terra', "GPT-6.1 Terra", "Good at seeing"),
        ('gpt-6-luna', "GPT-6 Luna", "Lightest on limits"),
    )

    @classmethod
    def find(cls):
        home = os.path.expanduser("~")
        behind = []
        for package, triple in _TRIPLES:
            tail = ("@openai", package, "vendor", triple, "bin", "codex.exe")
            behind.append(("node_modules", "@openai", "codex", "node_modules", *tail))
            behind.append(("node_modules", *tail))
        return programs.locate(
            "codex",
            [os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "OpenAI", "Codex", "bin", "codex.exe"),
             os.path.join(os.environ.get("APPDATA", ""), "npm", "codex.cmd")],
            [os.path.join(home, ".local", "bin", "codex"), "/usr/local/bin/codex", "/opt/homebrew/bin/codex"],
            behind)

    @classmethod
    def ask_status(cls, executable):
        done = cls.ask(executable, "login", "status")
        said = (done.stderr + done.stdout).decode("utf-8", "replace")
        if done.returncode != 0:
            return (False if "Not logged in" in said else None), ""
        # Only the kind of sign-in is read; Codex also prints part of a key.
        if "ChatGPT" in said:
            return True, "your ChatGPT plan"
        if "API key" in said:
            return True, "an OpenAI API key, billed per use"
        return True, "your OpenAI account"

    @classmethod
    def login_arguments(cls):
        return ["login"]

    def __init__(self, model, system, tools, *, folder="", executable=""):
        super().__init__(model, system, tools, folder=folder, executable=executable)
        self._number = 0  # Of our requests to Codex.
        self._calls = 0
        self._thread = ""
        self._turn = ""
        self._turn_request = 0
        self._running = False  # A turn is under way.
        self._over = set()  # Turns given up, whose last messages may still come.
        self._awaited = {}  # Our call id to Codex's request for it.
        self._complaint = ""
        self._writing = threading.Lock()

    # -----------------------------------------------------------------------
    # The pipe

    def _send(self, message):
        process = self._process
        if process is None:
            return
        try:
            with self._writing:
                process.stdin.write((json.dumps(message) + "\n").encode("utf-8"))
                process.stdin.flush()
        except (OSError, ValueError):
            pass  # It has gone; the reader says so.

    def _request(self, method, params):
        self._number += 1
        self._send({"id": self._number, "method": method, "params": params})
        return self._number

    def _next(self, limit):
        try:
            kind, value = self._events.get(timeout=limit)
        except queue.Empty:
            self._shut()
            raise providers.ProviderError("Codex sent nothing for a long time") from None
        if kind == "stopped":
            raise providers.ProviderError("Stopped")
        if kind == "exit":
            self._shut()
            raise self._refused(value or "it ended without an answer")
        return value

    def _ask(self, method, params):
        """A request whose answer is waited for, while the thread is being opened."""
        number = self._request(method, params)
        while True:
            message = self._next(_HANDSHAKE_LIMIT)
            if message.get("id") != number or "method" in message:
                continue
            if "error" in message:
                self._shut()
                raise self._refused(str((message["error"] or {}).get("message") or "it refused to start"))
            return message.get("result") or {}

    def command(self, executable):
        return [executable, "app-server"]

    def _open(self):
        """Start Codex and a thread that can only use aratasi's tools."""
        executable = self.executable or self.find()
        if not executable:
            raise providers.ProviderError("Codex is not installed on this computer")
        if not self.folder:
            self.folder = tempfile.mkdtemp(prefix="aratasi-assistant-")
        try:
            os.makedirs(self.folder, exist_ok=True)
            process = subprocess.Popen(
                self.command(executable), cwd=self.folder, env=self.environment(),
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                creationflags=programs.NO_WINDOW)
        except OSError as ex:
            raise providers.ProviderError("Codex could not be started: {!s}".format(ex)) from None
        with self._lock:
            if not self._wanted:
                process.kill()
                raise providers.ProviderError("Stopped")
            self._process = process
        self._listen(process)

        self._ask("initialize", {
            "clientInfo": {"name": "aratasi", "title": "aratasi", "version": "1.0"},
            "capabilities": {"experimentalApi": True}})
        self._send({"method": "initialized"})
        params = {
            "isolatedDynamicTools": True, "ephemeral": True, "environments": [],
            "approvalPolicy": "never", "sandbox": "read-only", "cwd": self.folder,
            "baseInstructions": self.system, "developerInstructions": _INSTRUCTIONS,
            "dynamicTools": [
                {"type": "function", "name": t["name"], "description": t["description"],
                 "inputSchema": t["parameters"]}
                for t in self._tools],
        }
        if self.model:
            params["model"] = self.model
        opened = self._ask("thread/start", params)
        # An older Codex takes no notice of the request, and would keep its own tools.
        if opened.get("isolatedDynamicTools") is not True:
            self._shut()
            raise providers.ProviderError("This Codex cannot be held to aratasi's tools alone. Update it")
        self._thread = opened["thread"]["id"]

    def _listen(self, process):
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
                    message = json.loads(line)
                except ValueError:
                    continue
                if isinstance(message, dict) and process is self._process:
                    self._events.put(("message", message))
            process.wait()
            error_thread.join(5)
            if process is self._process:  # Not one we ended ourselves.
                self._events.put(("exit", "\n".join(line for line in errors if line)))

        threading.Thread(target=read, daemon=True).start()

    # -----------------------------------------------------------------------
    # One request

    def add_results(self, results):
        for result in results:
            request = self._awaited.pop(result.call.id, None)
            if request is not None:
                self._send({"id": request, "result": _answer(result)})

    def _begin(self):
        with self._lock:
            if not self._wanted:
                raise providers.ProviderError("Stopped")
            self._events = queue.Queue()
            self._running = True
        self._awaited = {}
        self._complaint = ""
        self._turn = ""
        prompt = "\n\n".join(self._prompt)
        self._prompt = []
        if self._process is None or self._process.poll() is not None:
            self._shut()
            self._open()
        self._turn_request = self._request(
            "turn/start", {"threadId": self._thread, "input": [{"type": "text", "text": prompt}]})

    def step(self):
        try:
            if not self._running:
                if not self._prompt:
                    raise providers.ProviderError("Codex stopped. Ask again")
                self._begin()
            return self._follow()
        except providers.ProviderError:
            self._running = False
            raise

    def _follow(self):
        text, calls = [], []
        while True:
            if calls:
                time.sleep(0.1)  # Others asked for at the same moment are answered together.
                if self._events.empty():
                    return providers.Reply("\n".join(text), calls, stop="tools")
            message = self._next(programs.QUIET_LIMIT)
            method = message.get("method", "")
            params = message.get("params") or {}

            if not method:  # An answer to a request of ours.
                if message.get("id") == self._turn_request:
                    if "error" in message:
                        raise self._refused(str((message["error"] or {}).get("message") or "it refused"))
                    self._turn = self._turn or (message.get("result") or {}).get("turn", {}).get("id", "")
                continue
            turn = params.get("turnId") or (params.get("turn") or {}).get("id")
            if turn in self._over:
                continue

            if "id" in message:  # It asks something of us.
                if method != "item/tool/call":
                    self._send({"id": message["id"], "error": {"code": -32601, "message": "not offered"}})
                    self._unsafe(method)
                self._calls += 1
                arguments = params.get("arguments")
                call = providers.Call("codex_{:d}".format(self._calls), str(params.get("tool", "")),
                                      arguments if isinstance(arguments, dict) else {})
                self._awaited[call.id] = message["id"]
                calls.append(call)
            elif method in ("item/started", "item/completed"):
                item = params.get("item") or {}
                if item.get("type") not in _EXPECTED:
                    self._unsafe(str(item.get("type")))
                if method == "item/completed" and item["type"] == "agentMessage" and item.get("text", "").strip():
                    text.append(item["text"].strip())
            elif method == "turn/started":
                self._turn = turn or self._turn
            elif method == "error" and not params.get("willRetry"):
                self._complaint = str((params.get("error") or {}).get("message") or "")
            elif method == "turn/completed":
                self._running = False
                done = params.get("turn") or {}
                if done.get("status") == "completed":
                    return providers.Reply("\n".join(text))
                if done.get("status") == "interrupted":
                    raise providers.ProviderError("Stopped")
                why = (done.get("error") or {}).get("message") or self._complaint
                raise self._refused(str(why or "it could not finish"))

    def _refused(self, message):
        if self.explain(message)[1]:
            self._shut()  # So that the next try reads the new sign-in.
        return super()._refused(message)

    def _unsafe(self, what):
        self._shut()
        raise providers.ProviderError(
            "Codex did something outside aratasi's tools ({:s}), so it was stopped. "
            "This version may not work with aratasi yet.".format(what))

    # -----------------------------------------------------------------------
    # Ending it

    def _shut(self):
        """End the program; the conversation goes with it."""
        with self._lock:
            process, self._process = self._process, None
        self._thread = ""
        self._awaited = {}
        if process is None:
            return
        process.kill()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            pass

    def interrupt(self):
        """Give up on the turn in progress, keeping the conversation where possible."""
        with self._lock:
            self._wanted = False
            running, self._running = self._running, False
        if not running:
            return
        if self._turn:
            self._over.add(self._turn)
            self._request("turn/interrupt", {"threadId": self._thread, "turnId": self._turn})
            for request in list(self._awaited.values()):
                self._send({"id": request, "result": _answer(None)})
            self._awaited = {}
        else:
            self._shut()  # Codex has not yet said which turn this is.
        self._events.put(("stopped", ""))

    def close(self):
        self.interrupt()
        self._shut()
        super().close()


def _answer(result):
    if result is None:
        return {"success": False, "contentItems": [{"type": "inputText", "text": "The person stopped the assistant."}]}
    items = [{"type": "inputText", "text": result.text or "done"}]
    if result.image_png:
        items.append({"type": "inputImage", "imageUrl": "data:image/png;base64," + result.image_png})
    return {"success": not result.is_error, "contentItems": items}
