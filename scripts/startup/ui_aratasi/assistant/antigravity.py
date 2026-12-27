# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Google's Antigravity CLI, the program Google publishes, signed in by the person.

It runs as an agent of aratasi's own that lists none of its tools, in a folder and a
home of aratasi's own, so that the person's settings, tool servers, rules and notes
are not read. The model is then offered aratasi's tools, and three of Antigravity's
that can do nothing by themselves (they look after background tasks and read from
tool servers, of which there is only ours). Commands, files and the web are refused
as well, should a later version offer them. See :mod:`programs`.

It passes the model no more than about 10,000 characters of a tool's result, and no
picture larger than 10 KB: larger pictures are made smaller here before they go.
"""

import json
import os
import re
import secrets
import shutil

from . import programs, providers

_AGENT = "aratasi"
# The version this was tried with. An older one could keep its own tools.
_OLDEST = (1, 6, 4)
_HARMLESS = ("manage_task", "list_resources", "read_resource")
_DENIED = ("command(*)", "read_file(*)", "write_file(*)", "read_url(*)", "execute_url(*)")
_PICTURE_LIMIT = 10000  # Bytes. A larger one is put in a file the model cannot open.
_LIMITS = ("A tool result longer than 10,000 characters is cut in the middle, so ask for less at a time. "
           "Pictures are small: look closer with focus or width to see detail.")

# aratasi's own home for the program; set before it is used.
home = {"path": ""}


class Antigravity(programs.Program):
    key = "antigravity"
    name = "Gemini"
    title = "Antigravity"
    install_url = "https://antigravity.google/docs/install/"
    MODELS = (
        ('', "Antigravity's choice", "Whatever Antigravity would pick"),
    )
    warning = ("Some people who use Antigravity inside other apps say Google suspended their account, "
               "although its terms allow that use. It is not for anyone under 18.")
    status_goes_online = True

    @classmethod
    def find(cls):
        user = os.path.expanduser("~")
        return programs.locate(
            "agy",
            [os.path.join(os.environ.get("LOCALAPPDATA", ""), "agy", "bin", "agy.exe")],
            [os.path.join(user, ".local", "bin", "agy"), "/usr/local/bin/agy", "/opt/homebrew/bin/agy"])

    @classmethod
    def environment(cls):
        """
        A home of aratasi's own. The sign-in is kept in the system's keyring, so it is
        still found; what is in the person's own home is not.
        """
        env = dict(os.environ)
        env["AGY_CLI_DISABLE_AUTO_UPDATE"] = "true"
        path = home["path"]
        if path:
            roaming, local = os.path.join(path, "AppData", "Roaming"), os.path.join(path, "AppData", "Local")
            os.makedirs(roaming, exist_ok=True)
            os.makedirs(local, exist_ok=True)
            env.update(HOME=path, USERPROFILE=path, APPDATA=roaming, LOCALAPPDATA=local)
        return env

    @classmethod
    def ask_status(cls, executable):
        done = cls.ask(executable, "login", "--status")
        if done.returncode == 0:
            return True, "your Google account"
        said = (done.stderr + done.stdout).decode("utf-8", "replace")
        return (None if "could not verify" in said else False), ""

    @classmethod
    def login_arguments(cls):
        return ["login"]

    def __init__(self, model, system, tools, *, folder="", executable=""):
        # A folder for each of these. Two that shared one would read each other's files,
        # and the calls of one would reach the other's tools.
        self._own = folder and os.path.join(folder, "work", secrets.token_hex(4))
        super().__init__(model, system, tools, folder=self._own, executable=executable)
        self._checked = ""  # The program whose version has been looked at.
        self._spoken = {}  # Text of each step so far, as it comes in pieces.

    def close(self):
        super().close()
        if self._own:
            shutil.rmtree(self._own, ignore_errors=True)

    def add_results(self, results):
        # Called where the tools run, so a picture can be worked on here.
        super().add_results([_fitted(result) for result in results])

    def settings(self):
        """For one run, never saved."""
        return {
            "permissions": {"allow": ["mcp({:s}/*)".format(programs.SERVER)], "deny": list(_DENIED)},
            "trustedWorkspaces": [self.folder],
        }

    def version(self, executable):
        """What the program says it is."""
        return self.ask(executable, "--version").stdout.decode("utf-8", "replace")

    def _version_will_do(self, executable):
        if executable == self._checked:
            return
        said = self.version(executable)
        found = re.search(r"(\d+)\.(\d+)\.(\d+)", said)
        if not found or tuple(int(part) for part in found.groups()) < _OLDEST:
            raise providers.ProviderError(
                "This Antigravity is too old for aratasi. Update it to {:s} or later".format(
                    ".".join(map(str, _OLDEST))))
        self._checked = executable

    def prepare(self, executable, session, prompt):
        self._version_will_do(executable)
        self._spoken = {}
        # The instructions are the body of the agent; it names no tool of Antigravity's.
        self.write(os.path.join(".agents", "agents", _AGENT + ".md"), "\n".join((
            "---",
            "name: " + _AGENT,
            "description: The assistant inside aratasi",
            "tools: []",
            "excludeDefaultComponents: true",
            "inheritCustomizations: false",
            "---",
            self.system,
            "",
            _LIMITS,
            "")))
        self.write(os.path.join(".agents", "mcp_config.json"), json.dumps({"mcpServers": {programs.SERVER: {
            "serverUrl": self.bridge.url, "headers": self.bridge.headers,
            "timeoutSeconds": 24 * 60 * 60}}}))  # A question may wait as long as the person likes.
        command = [
            executable, "--agent", _AGENT, "--no-server", "--disable-slash-commands",
            "--settings", json.dumps(self.settings()),
            "--input-format", "stream-json", "--output-format", "stream-json",
        ]
        if session:
            command += ["--conversation", session]
        if self.model:
            command += ["--model", self.model]
        line = json.dumps({"event": "user", "message": {"content": prompt}})
        return command, (line + "\n").encode("utf-8")

    def understand(self, event):
        kind = event.get("event")
        body = event.get(kind) or {}
        if kind == "init":
            found = event.get("conversation_id") or body.get("conversation_id")
            return [("conversation", found)] if found else []
        if kind == "result":
            meant = []
            if body.get("conversation_id"):
                meant.append(("conversation", body["conversation_id"]))
            if body.get("status") != "SUCCESS":
                return meant + [("failed", str(body.get("error") or "it could not finish"))]
            return meant + [("done", None)]
        if kind != "step_update":
            return []
        if body.get("step_type") == "tool":
            name = str(body.get("tool_name") or "")
            ours = name.startswith("mcp_{:s}_".format(programs.SERVER))
            # One that failed did nothing, such as a call to a tool that is not there.
            if body.get("state") == "DONE" and not ours and name not in _HARMLESS:
                return [("unsafe", "Antigravity used a tool of its own ({:s}), so it was stopped. "
                                   "This version may not work with aratasi yet.".format(name))]
            return []
        if body.get("step_type") != "agent_response":
            return []
        step = body.get("step_index")
        self._spoken[step] = self._spoken.get(step, "") + str(body.get("text_delta") or "")
        if body.get("state") != "DONE":
            return []
        words = self._spoken.pop(step).strip()
        return [("words", words)] if words else []

    def explain(self, message):
        if "could not verify saved credentials" in message:
            return "Antigravity could not reach Google to check your sign-in", True
        return super().explain(message)


def _fitted(result):
    """The result, its picture small enough to reach the model."""
    if not result.image_png or len(result.image_png) * 3 // 4 <= _PICTURE_LIMIT:
        return result
    from . import pictures  # Needs aratasi itself, which the rest of this module does not.
    small = pictures.small_jpeg(result.image_png, _PICTURE_LIMIT)
    text = result.text if small else result.text + "\n(The picture could not be made small enough to send.)"
    return providers.Result(result.call, text, image_png=small or None, image_type="image/jpeg",
                            is_error=result.is_error)
