# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Claude through Claude Code, the program Anthropic publishes, signed in by the person.
See :mod:`programs` for what such a program is given and what it is not.
"""

import json
import os
import secrets
import uuid

from . import programs

# Set by a Claude Code that happens to have started aratasi: they belong to that session.
_SESSION_VARIABLES = (
    "CLAUDECODE", "CLAUDE_PID", "CLAUDE_EFFORT", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID",
    "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_CHILD_NOTES_DIR",
    "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_EXECPATH",
    "CLAUDE_CODE_STARTER_READS_FOLDER_SETTINGS",
)


class ClaudeCode(programs.Program):
    key = "claude_code"
    name = "Claude"
    title = "Claude Code"
    install_url = "https://code.claude.com/docs/en/setup"
    MODELS = (
        ('', "Your usual model", "Whatever Claude Code would pick"),
        ('opus', "Claude Opus", "Best results"),
        ('sonnet', "Claude Sonnet", "Uses your limits more slowly"),
        ('haiku', "Claude Haiku", "Fastest, lightest on limits"),
    )

    @classmethod
    def find(cls):
        home = os.path.expanduser("~")
        return programs.locate(
            "claude",
            [os.path.join(home, ".local", "bin", "claude.exe"),
             os.path.join(os.environ.get("APPDATA", ""), "npm", "claude.cmd")],
            [os.path.join(home, ".local", "bin", "claude"), "/usr/local/bin/claude", "/opt/homebrew/bin/claude"],
            [("node_modules", "@anthropic-ai", "claude-code", "bin", "claude.exe")])

    @classmethod
    def environment(cls):
        """
        How the person signs in is left as it is; what is switched off is everything of
        theirs that would add tools.
        """
        env = {key: value for key, value in os.environ.items() if key not in _SESSION_VARIABLES}
        env.update({
            "ENABLE_CLAUDEAI_MCP_SERVERS": "false",  # Connectors of the account.
            "CLAUDE_CODE_DISABLE_ARTIFACT": "1",
            "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",  # Notes written for programming work.
            "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
            "ENABLE_TOOL_SEARCH": "false",  # All of aratasi's tools are there from the start.
        })
        return programs.with_usual_places(env)

    @classmethod
    def ask_status(cls, executable):
        data = json.loads(cls.ask(executable, "auth", "status").stdout.decode("utf-8", "replace"))
        if not data.get("loggedIn"):
            return False, ""
        plan = data.get("subscriptionType") or ""
        if data.get("authMethod") != "claude.ai":
            return True, "an API account, billed per use"
        return True, "your Claude {:s} plan".format(plan.title()) if plan else "your Claude account"

    @classmethod
    def login_arguments(cls):
        return ["auth", "login"]

    def prepare(self, executable, session, prompt):
        mine = secrets.token_hex(4)
        day = 24 * 60 * 60 * 1000  # A question may wait as long as the person likes.
        tools_file = self.write("tools-{:s}.json".format(mine), json.dumps({"mcpServers": {programs.SERVER: {
            "type": "http", "url": self.bridge.url, "headers": self.bridge.headers,
            "alwaysLoad": True, "timeout": day}}}))
        system_file = self.write("system-{:s}.md".format(mine), self.system)
        settings_file = self.write("settings-{:s}.json".format(mine), json.dumps({"disableAllHooks": True}))
        command = [
            executable, "-p", "--output-format", "stream-json", "--verbose",
            # The person's own settings stay, as how they sign in can be part of them,
            # but their hooks, plugins' commands, skills and servers are left out.
            "--setting-sources", "user", "--settings", settings_file,
            "--tools", "",  # None of its own tools.
            "--strict-mcp-config", "--mcp-config", tools_file,
            "--allowedTools", "mcp__" + programs.SERVER, "--permission-mode", "dontAsk",
            "--disable-slash-commands", "--no-chrome",
            "--system-prompt-file", system_file,
        ]
        if session:
            command += ["--resume", session]
        else:
            self._starting = str(uuid.uuid4())
            command += ["--session-id", self._starting]
        if self.model:
            command += ["--model", self.model]
        return command, prompt.encode("utf-8")

    def understand(self, event):
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "api_retry":
            # A refused sign-in does not get better by asking again, and Claude Code asks ten
            # times, for minutes. The first tries are left to it, to renew an expired sign-in.
            refused = event.get("error") == "authentication_failed" and (event.get("attempt") or 0) >= 3
            return [("give_up", event["error"])] if refused else []
        if kind == "system" and event.get("subtype") == "init":
            problem = _unsafe(event)
            return [("unsafe", problem)] if problem else []
        if kind == "result":
            if event.get("is_error") or event.get("subtype") != "success":
                errors = " ".join(map(str, event.get("errors") or ()))
                return [("failed", str(event.get("result") or errors or "it could not finish"))]
            return [("done", None)]
        if kind != "assistant" or event.get("parent_tool_use_id") or event.get("isApiErrorMessage"):
            return []
        content = (event.get("message") or {}).get("content") or []
        words = "\n".join(
            block.get("text", "") for block in content
            if isinstance(block, dict) and block.get("type") == "text").strip()
        return [("words", words)] if words else []


def _unsafe(init):
    """
    Why this start of Claude Code must not be used, or an empty string. Anything it
    offers beyond aratasi's tools could act without the person being asked.
    """
    ours = "mcp__{:s}__".format(programs.SERVER)
    extra = [name for name in init.get("tools") or () if not name.startswith(ours) and name != "EndConversation"]
    if extra:
        return ("Claude Code offered tools of its own ({:s}), so the request was stopped. "
                "This version may not work with aratasi yet.".format(", ".join(extra[:5])))
    for server in init.get("mcp_servers") or ():
        if server.get("name") == programs.SERVER and server.get("status") in ("failed", "needs-auth", "disabled"):
            return "Claude Code could not reach aratasi's tools"
    return ""
