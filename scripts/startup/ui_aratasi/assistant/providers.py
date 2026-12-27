# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Talk to a language model. Plain HTTPS with the standard library, so nothing has
to be installed.

A provider keeps the conversation in its own wire format. ``step`` sends it and
returns a :class:`Reply`; it runs on a worker thread and must not touch ``bpy``.
"""

import json
import urllib.error
import urllib.request

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2026-10-21"
OLLAMA_URL = "http://127.0.0.1:11434"

# Models offered in the settings. The first is the default.
ANTHROPIC_MODELS = (
    ('claude-opus-5-6', "Claude Opus 5.6", "Best results"),
    ('claude-sonnet-5-6', "Claude Sonnet 5.6", "Half the price of Opus"),
    ('claude-haiku-5-5', "Claude Haiku 5.5", "Fastest and cheapest"),
)


class ProviderError(Exception):
    """Something the person can act on: no key, no network, service says no."""

    def __init__(self, message, code=0):
        super().__init__(message)
        self.code = code  # The HTTP status, when the service answered.


class Call:
    __slots__ = ("id", "name", "input")

    def __init__(self, call_id, name, arguments):
        self.id = call_id
        self.name = name
        self.input = arguments


class Result:
    __slots__ = ("call", "text", "image_png", "is_error")

    def __init__(self, call, text, *, image_png=None, is_error=False):
        self.call = call
        self.text = text
        self.image_png = image_png  # Base64, for models that can look.
        self.is_error = is_error


class Reply:
    def __init__(self, text="", calls=(), stop="done", note=""):
        self.text = text
        self.calls = list(calls)
        self.stop = stop  # "done", "tools", "continue" or "failed".
        self.note = note


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following one would carry the key, and what was typed, to another address."""

    def redirect_request(self, *_args, **_kwargs):
        return None


_ONLINE = urllib.request.build_opener(_NoRedirect())
# For this computer only: never by way of a proxy.
_LOCAL = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))

_REDIRECTED = "The address tried to send the request somewhere else, so it was not followed"


def _post(url, body, headers, timeout, opener=_ONLINE):
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"content-type": "application/json", "user-agent": "aratasi", **headers})
    try:
        with opener.open(request, timeout=timeout) as response:
            return json.load(response)
    except urllib.error.HTTPError as ex:
        detail = ""
        try:
            error = json.load(ex).get("error")
            detail = error.get("message", "") if isinstance(error, dict) else str(error or "")
        except (ValueError, OSError):
            pass
        raise ProviderError("{:s} ({:d}){:s}".format(
            {401: "The API key was not accepted", 403: "This key may not do that",
             404: "No such model", 429: "Too many requests, wait a moment",
             301: _REDIRECTED, 302: _REDIRECTED, 303: _REDIRECTED, 307: _REDIRECTED, 308: _REDIRECTED,
             529: "The service is busy, try again"}.get(ex.code, "The service returned an error"),
            ex.code, ": " + detail if detail else ""), ex.code) from None
    except (urllib.error.URLError, TimeoutError, OSError) as ex:
        raise ProviderError("Could not reach {:s}: {!s}".format(
            url.split("/")[2], getattr(ex, "reason", ex))) from None
    except ValueError:
        raise ProviderError("The reply could not be read") from None


class Anthropic:
    name = "Claude"
    sees_images = True

    def __init__(self, api_key, model, system, tools, *, url=ANTHROPIC_URL):
        self.api_key = api_key
        self.model = model
        self.system = system
        self.url = url
        self.tools = [
            {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
        self.messages = []

    def add_user(self, text):
        self.messages.append({"role": "user", "content": text})

    def add_results(self, results):
        blocks = []
        for result in results:
            content = [{"type": "text", "text": result.text or "done"}]
            if result.image_png:
                content.append({"type": "image", "source": {
                    "type": "base64", "media_type": "image/png", "data": result.image_png}})
            block = {"type": "tool_result", "tool_use_id": result.call.id, "content": content}
            if result.is_error:
                block["is_error"] = True
            blocks.append(block)
        # All results of one turn go in one message.
        self.messages.append({"role": "user", "content": blocks})

    def request_body(self):
        body = {
            "model": self.model,
            "max_tokens": 16000,
            "system": self.system,
            "tools": self.tools,
            "messages": self.messages,
            "cache_control": {"type": "ephemeral"},
            "thinking": {"type": "adaptive"},
            "output_config": {"effort": "medium"},
        }
        if not self.model.startswith("claude-haiku"):
            # If a safety check declines the request, let another model answer it.
            body["fallbacks"] = "default"
        return body

    def request_headers(self):
        headers = {"x-api-key": self.api_key, "anthropic-version": ANTHROPIC_VERSION}
        if not self.model.startswith("claude-haiku"):
            headers["anthropic-beta"] = "server-side-fallback-2026-07-01"
        return headers

    def step(self):
        if not self.api_key:
            raise ProviderError("Add your API key in the Assistant settings first")
        if not all("!" <= c <= "~" for c in self.api_key):
            raise ProviderError("The API key has characters a key cannot have, paste it again")
        data = _post(self.url, self.request_body(), self.request_headers(), timeout=600)
        content = data.get("content") or []
        reason = data.get("stop_reason")
        text = "\n".join(b.get("text", "") for b in content if b.get("type") == "text").strip()

        if reason == "refusal":
            return Reply(text, stop="failed", note="The model declined this request.")
        if reason == "schema_enforcement_failed":
            return Reply(stop="failed", note="The reply was not usable, please ask again.")

        calls = [Call(b["id"], b["name"], b.get("input") or {}) for b in content if b.get("type") == "tool_use"]
        if reason != "tool_use" and calls:
            # Cut off in the middle of a call: never run it, and leave it out of the history.
            return Reply(text, stop="failed", note="The reply was cut off, ask for a smaller step.")

        # Kept exactly as received: later requests must replay it unchanged.
        # An empty turn is left out, as the service will not take one back.
        if content:
            self.messages.append({"role": "assistant", "content": content})
        if reason == "tool_use":
            return Reply(text, calls, stop="tools")
        if reason == "pause_turn":
            return Reply(text, stop="continue")
        note = "The reply was cut off at its length limit." if reason == "max_tokens" else ""
        return Reply(text, stop="done", note=note)


class Ollama:
    name = "Local model"
    sees_images = False

    def __init__(self, model, system, tools, *, url=OLLAMA_URL):
        self.model = model
        self.url = url
        self.tools = [
            {"type": "function", "function": {
                "name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
            for t in tools]
        self.messages = [{"role": "system", "content": system}]
        self._count = 0

    def add_user(self, text):
        self.messages.append({"role": "user", "content": text})

    def add_results(self, results):
        for result in results:
            text = result.text or "done"
            if result.is_error:
                text = "ERROR: " + text
            self.messages.append({"role": "tool", "tool_name": result.call.name, "content": text})

    def step(self):
        if not self.model:
            raise ProviderError("Choose a local model in the Assistant settings first")
        if _is_online_model(self.model):
            raise ProviderError("That model runs online, not on this computer. Choose another one")
        data = _post(
            self.url + "/api/chat",
            {"model": self.model, "messages": self.messages, "tools": self.tools, "stream": False,
             "options": {"num_ctx": 32768}},
            {}, timeout=900, opener=_LOCAL)
        message = data.get("message")
        if not isinstance(message, dict):
            raise ProviderError("The local model sent no reply")
        self.messages.append(message)
        calls = []
        for item in message.get("tool_calls") or []:
            function = item.get("function") or {}
            arguments = function.get("arguments")
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    arguments = {}
            self._count += 1
            calls.append(Call("call_{:d}".format(self._count), function.get("name", ""), arguments or {}))
        text = (message.get("content") or "").strip()
        return Reply(text, calls, stop="tools" if calls else "done")


def _is_online_model(name):
    """Ollama can also list models that it runs on its maker's servers."""
    return name.endswith(("-cloud", ":cloud"))


def local_models(url=OLLAMA_URL, timeout=2.0):
    """Names of the models Ollama runs here, or an empty list if it is not running."""
    try:
        with _LOCAL.open(url + "/api/tags", timeout=timeout) as response:
            return [
                m["name"] for m in json.load(response).get("models", [])
                if not (m.get("remote_host") or m.get("remote_model") or _is_online_model(m["name"]))]
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError):
        return []
