# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Talk to a language model. Plain HTTPS with the standard library, so nothing has
to be installed.

A provider keeps the conversation in its own wire format. ``step`` sends it and
returns a :class:`Reply`; it runs on a worker thread and must not touch ``bpy``.
"""

import email.utils
import json
import threading
import time
import urllib.error
import urllib.request

from . import adapt

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2026-10-21"
OLLAMA_URL = "http://127.0.0.1:11434"

# Services that offer many models behind one key: (name, address, where to get a key).
SERVICES = {
    'openrouter': ("OpenRouter", "https://openrouter.ai/api/v1", "openrouter.ai"),
    'kilo': ("Kilo", "https://ai-gateway.kilo.ai/api/v1", "kilo.ai"),
}

# Offered first behind those services; the whole list is a search away.
SERVICE_MODELS = (
    ('anthropic/claude-opus-5.6', "Claude Opus 5.6", "Best results"),
    ('anthropic/claude-sonnet-5.6', "Claude Sonnet 5.6", "Half the price of Opus"),
    ('anthropic/claude-haiku-5.5', "Claude Haiku 5.5", "Fastest and cheapest"),
)

# Models offered in the settings. The first is the default.
ANTHROPIC_MODELS = (
    ('claude-opus-5-6', "Claude Opus 5.6", "Best results"),
    ('claude-sonnet-5-6', "Claude Sonnet 5.6", "Half the price of Opus"),
    ('claude-haiku-5-5', "Claude Haiku 5.5", "Fastest and cheapest"),
)


class ProviderError(Exception):
    """Something the person can act on: no key, no network, service says no."""

    def __init__(self, message, code=0, wait=0.0):
        super().__init__(message)
        self.code = code  # The HTTP status, when the service answered.
        self.wait = wait  # Seconds after which the service wants to be asked again.


class Call:
    __slots__ = ("id", "name", "input")

    def __init__(self, call_id, name, arguments):
        self.id = call_id
        self.name = name
        self.input = arguments


class Result:
    __slots__ = ("call", "text", "image_png", "is_error", "image_type")

    def __init__(self, call, text, *, image_png=None, is_error=False, image_type="image/png"):
        self.call = call
        self.text = text
        self.image_png = image_png  # Base64, for models that can look.
        self.image_type = image_type  # Another only where a program had to be sent a smaller one.
        self.is_error = is_error


class Reply:
    def __init__(self, text="", calls=(), stop="done", note="", tell=""):
        self.text = text
        self.calls = list(calls)
        # "done", "tools", "continue", "failed", or "again": it was of no use, but the model can do better.
        self.stop = stop
        self.note = note
        self.tell = tell  # What the model is told then.


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Following one would carry the key, and what was typed, to another address."""

    def redirect_request(self, *_args, **_kwargs):
        return None


_ONLINE = urllib.request.build_opener(_NoRedirect())
# For this computer only: never by way of a proxy.
_LOCAL = urllib.request.build_opener(_NoRedirect(), urllib.request.ProxyHandler({}))

_REDIRECTED = "The address tried to send the request somewhere else, so it was not followed"


def _wanted_wait(headers):
    """Seconds, from a ``retry-after`` in either of its two forms."""
    value = (headers.get("retry-after") or "").strip() if headers is not None else ""
    try:
        return max(float(value), 0.0)
    except ValueError:
        pass
    try:
        return max(email.utils.parsedate_to_datetime(value).timestamp() - time.time(), 0.0)
    except (TypeError, ValueError):
        return 0.0


class _Patient:
    """What providers share that are asked over HTTP: waiting for a service that is busy, until the person stops it."""

    waiting = False  # Shown to the person.
    _stopped = None

    def interrupt(self):
        """The request was given up: do not ask again."""
        if self._stopped is not None:
            self._stopped.set()

    close = interrupt

    def _patiently(self, send, busy=adapt.BUSY):
        stopped = self._stopped = threading.Event()
        tried = 0
        while True:
            try:
                return send()
            except ProviderError as ex:
                seconds = adapt.may_wait(ex.code, str(ex), tried, ex.wait) if ex.code in busy else None
                if seconds is None:
                    raise
                tried += 1
                self.waiting = True
                try:
                    if stopped.wait(seconds):
                        raise
                finally:
                    self.waiting = False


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
            {401: "The API key was not accepted", 402: "Your account has no credit left for this",
             403: "This key may not do that",
             404: "No such model", 429: "Too many requests, wait a moment",
             301: _REDIRECTED, 302: _REDIRECTED, 303: _REDIRECTED, 307: _REDIRECTED, 308: _REDIRECTED,
             529: "The service is busy, try again"}.get(ex.code, "The service returned an error"),
            ex.code, ": " + detail if detail else ""), ex.code, _wanted_wait(ex.headers)) from None
    except (urllib.error.URLError, TimeoutError, OSError) as ex:
        raise ProviderError("Could not reach {:s}: {!s}".format(
            url.split("/")[2], getattr(ex, "reason", ex))) from None
    except ValueError:
        raise ProviderError("The reply could not be read") from None


class Anthropic(_Patient):
    name = "Claude"
    sees_images = True
    takes_pictures = True  # Also together with what the person says, not only as the result of a tool.

    def __init__(self, api_key, model, system, tools, *, url=ANTHROPIC_URL):
        self.api_key = api_key
        self.model = model
        self.system = system
        self.url = url
        self.tools = [
            {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
        self.messages = []

    def add_user(self, text, pictures=()):
        """``pictures`` are ``(what it is, base64 PNG)``."""
        if not pictures:
            self.messages.append({"role": "user", "content": text})
            return
        content = []
        for words, data in pictures:
            content += [{"type": "text", "text": words},
                        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}]
        self.messages.append({"role": "user", "content": [*content, {"type": "text", "text": text}]})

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
            # The instructions and tools are the same every time. Kept for an hour, so that a pause to look at the work
            # does not mean paying to have them read in afresh; the conversation itself is kept the usual five minutes.
            "system": [{"type": "text", "text": self.system, "cache_control": {"type": "ephemeral", "ttl": "1h"}}],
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
        data = self._patiently(lambda: _post(self.url, self.request_body(), self.request_headers(), timeout=600))
        content = data.get("content") or []
        reason = data.get("stop_reason")
        text = "\n".join(b.get("text", "") for b in content if b.get("type") == "text").strip()

        if reason == "refusal":
            return Reply(text, stop="failed", note="The model declined this request.")
        if reason == "schema_enforcement_failed":
            return Reply(stop="again", note="The reply was not usable, please ask again.")  # The same again can succeed.

        calls = [Call(b["id"], b["name"], b.get("input") or {}) for b in content if b.get("type") == "tool_use"]
        if reason != "tool_use" and calls:
            # Cut off in the middle of a call: never run it, and leave it out of the history.
            return Reply(stop="again", note="The reply was cut off, ask for a smaller step.", tell=adapt.CUT_OFF)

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


_about = {}  # What is known of each local model that was asked about.


def about_local_model(model, url=OLLAMA_URL):
    """
    What a model on this computer can do: whether it ``sees`` pictures and takes ``tools`` (None: it does not say), and
    how much it can keep in mind (``room``, 0: unknown). What could not be asked is asked again the next time.
    """
    if (url, model) not in _about:
        nothing = {"sees": False, "tools": None, "room": 0}
        if not model or _is_online_model(model):
            return nothing
        try:
            data = _post(url + "/api/show", {"model": model}, {}, timeout=2.0, opener=_LOCAL)
        except (ProviderError, ValueError):
            return nothing
        can = data.get("capabilities")
        rooms = [value for key, value in (data.get("model_info") or {}).items()
                 if key.endswith(".context_length") and isinstance(value, int)]
        _about[url, model] = {
            "sees": "vision" in (can or ()), "tools": "tools" in can if can else None, "room": max(rooms, default=0)}
    return _about[url, model]


_ROOM = 32768  # Pieces a local model is given to keep a conversation in: more needs more memory than many computers have.
_LEAST_ROOM = 16384  # The tools and instructions alone take six thousand, even in short.
_FOR_REPLY = 5000
_FOR_TOOLS = 0.5  # Of what is left. All of them in full would take more than two thirds of the memory.
_OPENED_AT_ONCE = 3  # How often in a row a model may ask what a tool takes before that counts as a step.


class Ollama(_Patient):
    name = "Local model"
    local = True  # Small: it may see, but does not judge what it sees well enough to go by that.
    takes_pictures = True
    coaxed = True  # Told so when it only says what it will do.

    def __init__(self, model, system, tools, *, url=OLLAMA_URL):
        self.model = model
        self.url = url
        self.about = about_local_model(model, url)
        self.sees_images = self.about["sees"]
        self.names = [t["name"] for t in tools]
        self.shelf = adapt.Shelf([{key: t[key] for key in ("name", "description", "parameters")} for t in tools])
        self.tools = [{"type": "function", "function": tool} for tool in self.shelf.tools.values()]  # In short once it is asked: see _make_room.
        self.messages = [{"role": "system", "content": system}]
        self.asked = None  # The message with what the person wants now: see mark.
        self.reminder = ""  # The plan, for when the message that had it is left out.
        self._count = 0
        self._scale = 1.0  # How much more pieces a text is for this model than was thought.
        self._tools_size = 0

    def mark(self):
        """The last message is what the person asks for: it is never forgotten."""
        self.asked = self.messages[-1]
        self.shelf.begin(self.asked["content"])

    def _make_room(self):
        room = min(self.about["room"] or _ROOM, _ROOM)
        if room < _LEAST_ROOM:
            raise ProviderError(
                "{:s} can keep only {:,d} word pieces in mind, and aratasi's tools need at least {:,d}. Choose another local model".format(
                    self.model, room, _LEAST_ROOM))
        self.tools = [{"type": "function", "function": tool} for tool in self.shelf.laid_out((room - _FOR_REPLY) * _FOR_TOOLS)]
        self._tools_size = adapt.tokens(json.dumps(self.tools))
        # Numbers weigh more than words, and what comes next may have more of them than what was measured.
        adapt.fit(self.messages, (room - _FOR_REPLY) / max(self._scale * 1.1, 0.8) - self._tools_size, self.asked, self.reminder)
        return room

    def add_user(self, text, pictures=()):
        message = {"role": "user", "content": text}
        if pictures:
            message["content"] = "\n".join([words for words, _data in pictures] + [text])
            message["images"] = [data for _words, data in pictures]
        self.messages.append(message)

    def add_results(self, results):
        pictures = []
        for result in results:
            text = result.text or "done"
            if result.is_error:
                text = "ERROR: " + text
            self.messages.append({"role": "tool", "tool_name": result.call.name, "content": text})
            if result.image_png:
                pictures.append(result.image_png)
        if pictures:
            self.messages.append({"role": "user", "content": "The pictures the tools above made:", "images": pictures})

    def step(self):
        if not self.model:
            raise ProviderError("Choose a local model in the Assistant settings first")
        if _is_online_model(self.model):
            raise ProviderError("That model runs online, not on this computer. Choose another one")
        if self.about["tools"] is None:
            self.about = about_local_model(self.model, self.url)  # Ollama may have been started since.
        if self.about["tools"] is False:
            raise ProviderError("{:s} cannot use tools, so it could only talk. Choose a local model that can, such as gemma4 or gpt-oss".format(
                self.model))
        for again in range(_OPENED_AT_ONCE, -1, -1):
            reply = self._once()
            if not reply.calls:
                return reply
            told = [self.shelf.opened(call.name, call.input) for call in reply.calls]
            self.shelf.want([call.name for call in reply.calls])
            if not again or not all(told) or self._stopped.is_set():
                return reply
            # It only asked what the tools take. Nobody else needs to know of that.
            self.messages += [{"role": "tool", "tool_name": call.name, "content": words} for call, words in zip(reply.calls, told)]

    def _once(self):
        room = self._make_room()
        try:
            data = self._patiently(lambda: _post(
                self.url + "/api/chat",
                {"model": self.model, "messages": self.messages, "tools": self.tools, "stream": False,
                 "options": {"num_ctx": room}},
                {}, timeout=900, opener=_LOCAL), busy={503})  # What else goes wrong on this computer goes wrong again.
        except ProviderError as ex:
            if "parsing tool call" in str(ex):
                return Reply(stop="again", note="The model sent a call that could not be read.", tell=adapt.UNREADABLE)
            if "support tools" in str(ex):
                raise ProviderError("{:s} cannot use tools, so it could only talk. Choose a local model that can, such as gemma4 or "
                                    "gpt-oss".format(self.model)) from None
            raise
        message = data.get("message")
        if not isinstance(message, dict):
            raise ProviderError("The local model sent no reply")
        read = data.get("prompt_eval_count")
        if isinstance(read, int):
            # Learn from what it really came to. Older versions leave out what they still had in mind: far too few are not believed.
            share = read / max(self._tools_size + sum(map(adapt.size, self.messages)), 1)
            self._scale = min(share, 2.0) if share > 0.6 else max(self._scale, 1.0)
        text = (message.get("content") or "").strip()
        if data.get("done_reason") == "length":
            return Reply(stop="again", note="The reply was cut off, ask for a smaller step.", tell=adapt.CUT_OFF)
        if not message.get("tool_calls"):
            written = adapt.calls_in_text(text, self.names)
            if written:
                message["tool_calls"] = [{"function": {"name": name, "arguments": arguments}} for name, arguments in written]
                message["content"] = text = ""
            elif not text:
                return Reply(stop="again", note="The model sent no answer.", tell=adapt.EMPTY)
        self.messages.append(message)
        calls = []
        for item in message.get("tool_calls") or []:
            function = item.get("function") or {}
            arguments = function.get("arguments")
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    arguments = adapt.GARBLED
            self._count += 1
            calls.append(Call("call_{:d}".format(self._count), function.get("name", ""), arguments or {}))
        return Reply(text, calls, stop="tools" if calls else "done")


class Gateway(_Patient):
    """OpenRouter and Kilo, in the chat completions format both offer for every model."""

    takes_pictures = True
    coaxed = True

    def __init__(self, service, api_key, model, system, tools, *, url=None):
        self.service = service
        self.name = SERVICES[service][0]
        self.api_key = api_key
        self.model = model
        self.url = (url or SERVICES[service][1]) + "/chat/completions"
        self.sees_images = True  # Until the model says otherwise.
        self.names = [t["name"] for t in tools]
        self.asked = None  # As for a local model.
        self.reminder = ""
        self.tools = [
            {"type": "function", "function": {
                "name": t["name"], "description": t["description"], "parameters": t["parameters"]}}
            for t in tools]
        self.messages = [{"role": "system", "content": system}]
        self._count = 0

    def add_user(self, text, pictures=()):
        if not pictures:
            self.messages.append({"role": "user", "content": text})
            return
        content = []
        for words, data in pictures:
            content += [{"type": "text", "text": words},
                        {"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}}]
        self.messages.append({"role": "user", "content": [*content, {"type": "text", "text": text}]})

    def add_results(self, results):
        pictures = []
        for result in results:
            text = result.text or "done"
            if result.is_error:
                text = "ERROR: " + text
            self.messages.append({"role": "tool", "tool_call_id": result.call.id, "content": text})
            if result.image_png:
                pictures.append({"type": "image_url",
                                 "image_url": {"url": "data:image/png;base64," + result.image_png}})
        if pictures:
            # A tool's result is text only here, so pictures follow in a turn of their own.
            self.messages.append({"role": "user", "content": [
                {"type": "text", "text": "The pictures the tools above made:"}, *pictures]})

    def mark(self):
        """The last message is what the person asks for: it is never forgotten."""
        self.asked = self.messages[-1]

    def _shorten(self):
        """The conversation is too long for this model: keep a good half of it. Returns whether that made it shorter."""
        before = sum(map(adapt.size, self.messages))
        adapt.fit(self.messages, before * 0.8, self.asked, self.reminder)
        return sum(map(adapt.size, self.messages)) < before * 0.9

    def _plainer_tools(self):
        """Describe the tools in the plainest way, for a service that does not take them. Returns whether that is new."""
        plain = [{"type": "function", "function": {**t["function"], "parameters": adapt.portable(t["function"]["parameters"])}}
                 for t in self.tools]
        changed = plain != self.tools
        self.tools = plain
        return changed

    def _send_adapted(self):
        """Send, and where the model or its service refuses something, do without it."""
        for _ in range(6):
            try:
                return self._patiently(self._send)
            except ProviderError as ex:
                message, code = str(ex), ex.code
                if "tool use" in message and "endpoints" in message:
                    raise ProviderError("{:s} cannot use tools, so it could only talk. Choose another model".format(self.model), code) from None
                if "image" in message.lower() and self._drop_pictures():
                    self.sees_images = False
                elif not (adapt.too_long(code, message) and self._shorten() or
                          adapt.refuses_tools(code, message) and self._plainer_tools()):
                    raise
        return self._patiently(self._send)

    def _drop_pictures(self):
        """Take the pictures out of the conversation. Returns whether there were any."""
        found = False
        for message in self.messages:
            if isinstance(message.get("content"), list):
                # What was said beside it stays.
                message["content"] = "\n".join([part["text"] for part in message["content"] if part.get("type") == "text"] + [
                    "(a picture was here, which this model cannot look at)"])
                found = True
        return found

    def request_body(self):
        body = {"model": self.model, "messages": self.messages, "tools": self.tools}
        if self.model.startswith("anthropic/"):
            # Others have limits of their own, and refuse a request above them.
            body["max_tokens"] = 16000
            if self.service == 'openrouter':
                body["cache_control"] = {"type": "ephemeral"}  # What was sent before is then far cheaper.
        return body

    def _send(self):
        headers = {"authorization": "Bearer " + self.api_key}
        data = _post(self.url, self.request_body(), headers, timeout=600)
        error = data.get("error")
        if error and not data.get("choices"):
            message = error.get("message", "") if isinstance(error, dict) else str(error)
            code = error.get("code") if isinstance(error, dict) else 0
            raise ProviderError("{:s}: {:s}".format(self.name, message or "no reply"),
                                code if isinstance(code, int) else 0)
        return data

    def step(self):
        if not self.api_key:
            raise ProviderError("Add your {:s} key in the Assistant settings first".format(self.name))
        if not all("!" <= c <= "~" for c in self.api_key):
            raise ProviderError("The API key has characters a key cannot have, paste it again")
        data = self._send_adapted()
        choice = (data.get("choices") or [{}])[0]
        message = choice.get("message")
        if not isinstance(message, dict):
            raise ProviderError("{:s} sent no reply".format(self.name))
        reason = choice.get("finish_reason")
        content = message.get("content")
        if isinstance(content, list):
            content = "\n".join(part.get("text", "") for part in content if isinstance(part, dict))
        text = (content or "").strip()
        if reason == "content_filter" or message.get("refusal"):
            return Reply(text, stop="failed", note="The model declined this request.")

        items = message.get("tool_calls") or []
        if items and reason == "length":
            return Reply(stop="again", note="The reply was cut off, ask for a smaller step.", tell=adapt.CUT_OFF)
        written = adapt.calls_in_text(text, self.names) if not items else ()
        if written:
            items = message["tool_calls"] = [
                {"type": "function", "function": {"name": name, "arguments": json.dumps(arguments, ensure_ascii=False)}}
                for name, arguments in written]
            message["content"] = text = ""
        elif not items and not text:
            return Reply(stop="again", note="The model sent no answer.", tell=adapt.EMPTY)
        calls = []
        for item in items:
            function = item.get("function") or {}
            try:
                arguments = json.loads(function.get("arguments") or "{}")
            except (ValueError, TypeError):
                arguments = None
            if not isinstance(arguments, dict):
                arguments = adapt.GARBLED  # It is told so, as the result of this call.
                item["function"] = {**function, "arguments": "{}"}  # Services take nothing else back.
            if not item.get("id"):
                self._count += 1
                item["id"] = "call_{:d}".format(self._count)
            calls.append(Call(item["id"], function.get("name", ""), arguments))

        # Some models need their reasoning back exactly as it came.
        kept = {key: message[key] for key in ("content", "tool_calls", "reasoning_details") if message.get(key)}
        if kept:
            self.messages.append({"role": "assistant", "content": None, **kept})
        if calls:
            return Reply(text, calls, stop="tools")
        note = "The reply was cut off at its length limit." if reason == "length" else ""
        return Reply(text, note=note)


def list_models(service, *, url=None, timeout=10.0):
    """
    The service's models that can use tools, as ``[(id, name, note)]``, Claude first.
    The list is public: nothing about the person is sent.
    """
    request = urllib.request.Request((url or SERVICES[service][1]) + "/models", headers={"user-agent": "aratasi"})
    try:
        with _ONLINE.open(request, timeout=timeout) as response:
            entries = json.load(response)["data"]
        found = []
        for entry in entries:
            key = entry["id"]
            if "tools" not in (entry.get("supported_parameters") or ()) or key.endswith(":batch"):
                continue
            notes = []
            if key.endswith(":free") or entry.get("isFree"):
                notes.append("Free")
            else:
                price = entry.get("pricing") or {}
                try:
                    cost = float(price["prompt"]) * 1e6, float(price["completion"]) * 1e6
                    if min(cost) >= 0:
                        notes.append("${:g} in, ${:g} out per million".format(*(round(c, 2) for c in cost)))
                except (KeyError, TypeError, ValueError):
                    pass
            if "image" not in ((entry.get("architecture") or {}).get("input_modalities") or ()):
                notes.append("cannot see pictures")
            if entry.get("mayTrainOnYourPrompts"):
                notes.append("may train on what you type")
            found.append((key, entry.get("name") or key, ", ".join(notes)))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError, TypeError) as ex:
        raise ProviderError("Could not read the list of models: {!s}".format(getattr(ex, "reason", ex))) from None
    found.sort(key=lambda item: (not item[0].startswith("anthropic/"), item[1].lower()))
    return found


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
