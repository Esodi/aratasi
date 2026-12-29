# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
What models and services cannot do, and what is done about it, so that each of them can use every tool.

Some forget the beginning of a long job, some write a call as text, misspell a name or send a number as words, some
services are busy for a moment or refuse the way a tool is described. None of that should cost the person the work.
Nothing here touches ``bpy``: it runs on the thread that talks to the model.
"""

import difflib
import json
import re

MOST_LETTERS = 9500  # Of one answer of a tool. Antigravity cuts what is longer than 10,000 in the middle.
WAITS = [3, 10, 30]  # Seconds before a busy service is asked again.
LONGEST_WAIT = 90  # What a service may ask for.
TRIES = 3  # Unusable replies in a row before giving up.

BUSY = frozenset((408, 429, 500, 502, 503, 504, 529))
_NOT_SOON = re.compile(r"per[- ]?day|daily|quota|credit|billing|payment|balance|month|upgrade", re.I)
_TOO_LONG = re.compile(
    r"context[ _-]?(length|window|size|limit)|maximum context|too many (input )?tokens|(prompt|input|request|conversation) is too long|"
    r"exceeds? the .{0,30}(token|context)|token limit|reduce the length", re.I)
_TOOL_WORDS = re.compile(r"schema|tools?\b|function|parameter|propert|invalid_argument|invalid argument", re.I)

CUT_OFF = ("Your last reply was cut off because it was too long, and nothing of it was run. Go on in smaller steps: fewer points, objects or "
           "calls at a time.")
EMPTY = ("Your last reply was empty. Go on with the work by calling the next tool. If everything is done, say in a sentence what you "
         "changed.")
UNREADABLE = ("Your last tool call could not be read, so nothing was run. Send it again as one complete JSON object, with fewer points or "
              "objects at a time.")
GARBLED = "the arguments were not a readable JSON object, so nothing was run. Send the call again, complete and shorter"


# -----------------------------------------------------------------------------
# Services

def may_wait(code, message, tried, wanted=0.0):
    """Seconds to wait before the same request is sent again, or None if that is no use."""
    if code not in BUSY or tried >= len(WAITS) or (code == 429 and _NOT_SOON.search(message)):
        return None
    if wanted > LONGEST_WAIT:
        return None
    return max(WAITS[tried], wanted)


def too_long(code, message):
    return code in {0, 400, 413, 422} and _TOO_LONG.search(message) is not None


def refuses_tools(code, message):
    return code in {0, 400, 404, 422, 500} and _TOOL_WORDS.search(message) is not None


def portable(schema):
    """
    A description of arguments that every service takes: with a type everywhere, and no object without known keys.
    What has to become text for that is read as JSON when it comes back.
    """
    kind = schema.get("type")
    words = schema.get("description", "")
    if kind == "object" and not schema.get("properties"):
        return {"type": "string", "description": (words + " A JSON object, written as text.").strip()}
    if kind is None:
        return {"type": "string", "description": (words + " Text, or a number, list, true or false written as JSON.").strip()}
    kept = {key: schema[key] for key in ("type", "description", "enum") if key in schema}
    if kind == "object":
        kept["properties"] = {key: portable(item) for key, item in schema["properties"].items()}
        if schema.get("required"):
            kept["required"] = list(schema["required"])
    elif kind == "array":
        kept["items"] = portable(schema.get("items", {}))
    return kept


# -----------------------------------------------------------------------------
# Room in the model's memory

def tokens(text):
    """About how many pieces a model reads ``text`` as. Most of them take every digit for one."""
    digits = sum(map(str.isdigit, text))
    marks = sum(not c.isalnum() and not c.isspace() for c in text)
    return int(digits + marks * 0.7 + (len(text) - digits - marks) / 4.5) + 1


class Shelf:
    """
    The tools for a model that cannot keep all their descriptions in mind and work as well. Those the work needs are described in full:
    the most common ones, those the request and its guides name, and those it used. Of all others it is told in a line that they are
    there; it can call them just the same, and is told what they take when it does.

    What is said of the tools comes before the conversation. If it changed at every step, the model would have to read everything anew
    each time, and would keep a copy of what it had read before. So it only changes with a new request.
    """

    _ALWAYS = ("get_scene", "look", "add_object", "update_object", "set_material", "plan", "place", "delete_objects", "check_scene", "read_skill", "create_mesh", "set_lighting", "undo")
    _SHORT = " (Only in short here. Call it without values: then it says what it takes.)"

    def __init__(self, tools):
        self.tools = {tool["name"]: tool for tool in tools}
        self.wanted = []  # The latest last.
        self.full = frozenset(self.tools)
        self._told = None  # What was laid out last, and for how much room.
        self._renew = False
        self._sizes = {name: tokens(json.dumps(tool)) + 12 for name, tool in self.tools.items()}
        self._brief = {name: self._in_short(tool) for name, tool in self.tools.items()}
        self._names = re.compile(r"(?<![\w@])(?:{:s})(?!\w)".format("|".join(sorted(map(re.escape, self.tools), key=len, reverse=True))))

    def _in_short(self, tool):
        first = re.split(r"(?<=[.:;])\s", tool["description"], maxsplit=1)[0].rstrip(".:; ")
        if len(first) > 110:
            first = first[:110].rpartition(" ")[0].rstrip(",;: ") + " ..."
        return {"name": tool["name"], "description": first + "." + self._SHORT, "parameters": {"type": "object", "properties": {}}}

    def want(self, names):
        for name in names:
            if name in self.tools:
                if name in self.wanted:
                    self.wanted.remove(name)
                self.wanted.append(name)

    def named_in(self, text):
        """The tools a text speaks of, the first one as the most wanted."""
        return list(dict.fromkeys(self._names.findall(text)))[::-1]

    def begin(self, text):
        """A new request with its guides."""
        names = self.named_in(text)
        self.want(names)
        self._renew = self._renew or not set(self.wanted) <= self.full

    def laid_out(self, room):
        """All tools in their order, as many as fit into ``room`` in full."""
        if self._told is None or self._renew or self._told[0] != room:
            self._told, self._renew = (room, self._lay_out(room)), False
        return self._told[1]

    def _lay_out(self, room):
        if sum(self._sizes.values()) <= room:
            self.full = frozenset(self.tools)
            return list(self.tools.values())
        short = {name: tokens(json.dumps(tool)) + 12 for name, tool in self._brief.items()}
        left, full = room - sum(short.values()), set()
        for name in dict.fromkeys((*self._ALWAYS[:5], *reversed(self.wanted), *self._ALWAYS)):
            more = self._sizes.get(name, 0) - short.get(name, 0)
            if name in self.tools and more <= left:
                full.add(name)
                left -= more
        self.full = frozenset(full)
        return [tool if name in full else self._brief[name] for name, tool in self.tools.items()]

    def opened(self, name, arguments):
        """What to say to a call of a tool that was only described in short, or "" if it can be run as it is."""
        tool = self.tools.get(name)
        if tool is None or name in self.full:
            return ""
        takes = tool["parameters"]
        known = takes.get("properties", {})
        if isinstance(arguments, dict) and (arguments or not known) and set(arguments) <= set(known) and all(key in arguments for key in takes.get("required", ())):
            return ""
        return "Nothing was done yet. {:s}: {:s}\nIt takes: {:s}\nCall it again with these values.".format(name, tool["description"], json.dumps(takes))


_PICTURE = 1200  # Pieces, about.


def size(message):
    count = 8
    content = message.get("content")
    if isinstance(content, list):
        count += sum(tokens(part["text"]) if part.get("type") == "text" else _PICTURE for part in content)
    elif content:
        count += tokens(content)
    count += _PICTURE * len(message.get("images") or ())
    for key in ("tool_calls", "reasoning_details", "thinking"):
        if message.get(key):
            count += tokens(json.dumps(message[key], ensure_ascii=False))
    return count


def _briefly(text, most):
    if len(text) <= most:
        return text
    # What went wrong and what was measured comes last.
    return text[:most * 2 // 3].rstrip() + " ... (left out to make room) ... " + text[-(most // 3):].lstrip()


def _short_call(item):
    """A call without its long lists and scripts."""
    function = item.get("function") or {}
    arguments, as_text = function.get("arguments"), isinstance(function.get("arguments"), str)
    if as_text:
        try:
            arguments = json.loads(arguments)
        except ValueError:
            arguments = {}
    if not isinstance(arguments, dict):
        return item
    short = {}
    for key, value in arguments.items():
        written = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        short[key] = value if len(written) <= 160 else "(left out to make room: {:d} letters)".format(len(written))
    return {**item, "function": {**function, "arguments": json.dumps(short, ensure_ascii=False) if as_text else short}}


def fit(messages, room, asked=None, reminder=""):
    """
    Make a conversation smaller than ``room``, in place, and return whether it now is. The system message, what the
    person asks for now (``asked``) and the last few messages stay as they are; the oldest goes first.
    """
    recent = 6

    def total():
        return sum(map(size, messages))

    def old():
        return [m for m in messages[1:max(len(messages) - recent, 1)] if m is not asked]

    if total() <= room:
        return True
    # Well below, so that it is not needed again at the next step: the model then has to read everything anew.
    goal = room * 0.6

    for message in old():
        message.pop("thinking", None)
    pictures = [m for m in messages if m.get("images") or isinstance(m.get("content"), list)]
    for message in pictures[:-1]:
        if message is asked:
            continue
        message.pop("images", None)
        if isinstance(message.get("content"), list):
            message["content"] = "\n".join(p["text"] for p in message["content"] if p.get("type") == "text")
        message["content"] = (message.get("content") or "") + " (an earlier picture, left out to make room)"
    for most in (700, 250):
        for message in old():
            if total() <= goal:
                return True
            message.pop("reasoning_details", None)
            if isinstance(message.get("content"), str):
                message["content"] = _briefly(message["content"], most)
            if message.get("tool_calls"):
                message["tool_calls"] = [_short_call(item) for item in message["tool_calls"]]
    if total() <= goal:
        return True

    # Then whole steps, from the oldest: a call always together with its answers.
    note = None
    while total() > goal and len(messages) > recent + 2:
        first = next((i for i, m in enumerate(messages) if i and m is not asked and m is not note), None)
        if first is None or first >= len(messages) - recent:
            break
        end = first + 1
        while end < len(messages) and messages[end]["role"] == "tool":
            end += 1
        if end > len(messages) - 2:
            break
        del messages[first:end]
        if note is None:
            note = {"role": "user", "content": (
                "(Earlier steps of this conversation were left out to make room. The work done in them is in the scene: get_scene shows it."
                + ("\nYour plan:\n" + _briefly(reminder, 2500) if reminder else "") + ")")}
            place = next((i for i, m in enumerate(messages) if m is asked), 0) + 1
            messages.insert(place, note)
    if total() > room:
        for message in messages[1:-1]:
            if message is not asked and message is not note and isinstance(message.get("content"), str):
                message["content"] = _briefly(message["content"], 1200)
    return total() <= room


def cap(text, report="", most=MOST_LETTERS):
    """The answer of a tool with what was measured after it, not longer than every assistant can take in."""
    if len(text) + len(report) + 1 <= most:
        return text + "\n" + report if report else text
    if len(report) > most // 2:
        report = report[:most // 2 - 60].rsplit("\n", 1)[0] + "\n ... and more; ask for one thing at a time"
    room = most - len(report) - 160
    if len(text) > room:
        head, tail = text[:room * 4 // 5], text[-(room // 5):]
        head = head.rsplit("\n", 1)[0] if "\n" in head[len(head) // 2:] else head
        tail = tail.split("\n", 1)[1] if "\n" in tail[:len(tail) // 2] else tail
        text = "{:s}\n... ({:d} letters are left out here: ask for less at a time, by name, limit or offset) ...\n{:s}".format(
            head, len(text) - len(head) - len(tail), tail)
    return text + "\n" + report if report else text


# -----------------------------------------------------------------------------
# What the model sends

def _plain(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def closest(name, known):
    """The one of ``known`` that is certainly meant by ``name``, or an empty string."""
    if name in known:
        return name
    wanted = _plain(name)
    same = [item for item in known if _plain(item) == wanted]
    if len(same) != 1 and wanted:
        # One against several of it: "names" and "name", "strokes" and "stroke".
        same = [item for item in known if _plain(item).rstrip("s") == wanted.rstrip("s")]
    return same[0] if len(same) == 1 else ""


# What people and models say for a word that a tool knows by another name: only where one thing alone can be meant.
_FRAMINGS = {"CLOSE_UP": 'FACE', "CLOSEUP": 'FACE', "CLOSE": 'FACE', "EXTREME_CLOSE_UP": 'EYES', "MEDIUM_CLOSE_UP": 'SHOULDERS', "PORTRAIT": 'SHOULDERS', "BUST": 'SHOULDERS',
             "MEDIUM": 'HALF', "MEDIUM_SHOT": 'HALF', "WAIST": 'HALF', "FULL": 'WHOLE', "FULL_SHOT": 'WHOLE', "FULL_BODY": 'WHOLE', "BODY": 'WHOLE', "LONG": 'WIDE', "LONG_SHOT": 'WIDE',
             "WIDE_SHOT": 'WIDE', "ESTABLISHING": 'VERY_WIDE', "EXTREME_WIDE": 'VERY_WIDE'}
SAID = {
    "set_material": {"preset": {"WOOD": 'OAK', "PINE_WOOD": 'OAK', "PINE": 'OAK', "BIRCH": 'OAK', "DARK_WOOD": 'WALNUT', "MAHOGANY": 'WALNUT', "STEEL": 'METAL', "IRON": 'METAL', "CHROME": 'METAL',
                                "SILVER": 'METAL', "ALUMINIUM": 'METAL', "ALUMINUM": 'METAL', "BRASS": 'GOLD', "ROCK": 'STONE', "CONCRETE": 'STONE', "MARBLE": 'STONE', "CLOTH": 'FABRIC',
                                "COTTON": 'FABRIC', "WOOL": 'FABRIC', "CERAMIC": 'CLAY', "TERRACOTTA": 'CLAY', "WHITE_PAINT": 'PAINT'}},
    "add_hair": {"kind": {"HAIR": 'SCALP', "HEAD": 'SCALP', "BROWS": 'EYEBROWS', "BROW": 'EYEBROWS', "EYELASHES": 'LASHES'}},
    "add_object": {"shape": {"BOX": 'CUBE', "BALL": 'SPHERE', "TUBE": 'CYLINDER', "RING": 'TORUS', "DONUT": 'TORUS', "FLOOR": 'PLANE', "PYRAMID": 'CONE'}},
    "film": {"framing": _FRAMINGS, "framing_to": _FRAMINGS,
             "move": {"STATIC": 'STAY', "STILL": 'STAY', "FIXED": 'STAY', "DOLLY_IN": 'PUSH_IN', "ZOOM_IN": 'PUSH_IN', "DOLLY_OUT": 'PULL_OUT', "ZOOM_OUT": 'PULL_OUT', "TRACK": 'FOLLOW',
                      "TRACKING": 'FOLLOW', "CIRCLE": 'ORBIT', "FLYOVER": 'FLY', "FLY_OVER": 'FLY', "DRONE": 'FLY'}},
    "set_lighting": {"preset": {"DAWN": 'MORNING', "SUNRISE": 'MORNING', "DUSK": 'SUNSET', "SUNNY": 'DAY', "DAYLIGHT": 'DAY', "CLOUDY": 'OVERCAST', "STUDIO": 'SOFT', "HORROR": 'SCARY'}},
    "landscape": {"kind": {"MEADOW": 'PLAIN', "FIELD": 'PLAIN', "GRASSLAND": 'PLAIN', "FLAT": 'PLAIN', "DESERT": 'DUNES', "BEACH": 'ISLAND', "POND": 'LAKE'}},
    "grow": {"kind": {"TREE": 'OAK', "FIR": 'PINE', "SPRUCE": 'PINE', "STONE": 'ROCK', "BOULDER": 'ROCK'}},
    "furnish": {"kind": {"COUCH": 'SOFA', "BOOKSHELF": 'SHELF', "BOOKCASE": 'SHELF', "WARDROBE": 'CABINET', "CUPBOARD": 'CABINET', "TV": 'SCREEN', "TELEVISION": 'SCREEN', "MONITOR": 'SCREEN',
                         "CARPET": 'RUG', "FLOOR_LAMP": 'LAMP', "CEILING_LAMP": 'PENDANT', "STREETLIGHT": 'STREET_LAMP', "LANTERN": 'STREET_LAMP', "PAINTING": 'PICTURE', "PLANT": 'POT_PLANT',
                         "STAIRCASE": 'STAIRS'}},
    "act": {"motion": {"STAND_UP": 'STAND', "SIT_DOWN": 'SIT', "JOG": 'RUN', "SQUAT": 'CROUCH', "KNEEL": 'CROUCH', "GRAB": 'REACH', "LOOK_AT": 'LOOK'}},
    "small_motion": {"expression": {"HAPPY": 'SMILE', "SMILING": 'SMILE', "LAUGH": 'LAUGHING', "SHOUT": 'SHOUTING', "SCREAMING": 'SHOUTING', "FEAR": 'AFRAID', "SCARED": 'AFRAID', "SURPRISE": 'SURPRISED',
                                    "SADNESS": 'SAD', "ANGER": 'ANGRY', "CALM": 'NEUTRAL', "DISGUST": 'DISGUSTED'},
                     "kind": {"BREATHE": 'ALIVE', "BREATHING": 'ALIVE', "IDLE": 'ALIVE', "SMILE": 'EXPRESSION', "CRY": 'TEARS'}},
    "effect": {"kind": {"EXPLODE": 'EXPLOSION', "BREAK": 'SHATTER', "LIGHTNING": 'BOLT', "LASER": 'BEAM', "FIREWORKS": 'FIREWORK', "FORCE_FIELD": 'SHIELD', "GLOW": 'AURA', "VANISH": 'DISSOLVE'}},
    "simulate": {"kind": {"RIGID_BODY": 'FALL', "FALLING": 'FALL', "COLLISION": 'FALL', "FLUID": 'WATER', "SOFT_BODY": 'JELLY'}},
    "animate": {"motion": {"ROTATE": 'SPIN', "HOVER": 'FLOAT', "JUMP": 'HOP'}},
}


def in_our_words(tool, arguments):
    """The arguments with the words this tool uses."""
    if not isinstance(arguments, dict) or tool not in SAID:
        return arguments
    read = dict(arguments)
    for key, words in SAID[tool].items():
        if isinstance(read.get(key), str):
            read[key] = words.get(re.sub(r"[\s-]+", "_", read[key].strip()).upper(), read[key])
    if tool == "small_motion" and str(arguments.get("kind", "")).upper() == "SMILE":
        read.setdefault("expression", 'SMILE')
    return read


def like(name, known, count=3):
    """Names a wrong one may have been meant for."""
    plain = {_plain(item): item for item in known}
    return [plain[key] for key in difflib.get_close_matches(_plain(name), plain, count, 0.6)]


_PREFIX = re.compile(r"^(?:functions?|tools?|default_api|aratasi|mcp)(?:\.|:|/|__|_(?=aratasi))", re.I)


def tool_name(name, known):
    """The tool that is meant, without what some programs and models put before a name."""
    name = str(name or "").strip()
    while name not in known:
        shorter = _PREFIX.sub("", name)
        if shorter == name:
            break
        name = shorter
    return closest(name, known) or name


_FENCE = re.compile(r"```(?:json|tool_call|tool_code)?\s*(.*?)```", re.S)
_TAGGED = re.compile(r"<(tool_call|function_call|tool)>\s*(.*?)\s*(?:</\1>|$)", re.S)


def calls_in_text(text, known):
    """
    Calls that a model wrote out instead of making: ``[(tool, arguments)]``. Only when what it wrote is nothing but a
    call, or marked as one; an example in an answer is not run.
    """
    text = text.strip()
    pieces = [m.group(2) for m in _TAGGED.finditer(text)]
    if not pieces:
        fenced = _FENCE.findall(text)
        rest = _FENCE.sub("", text).strip()
        pieces = fenced if fenced and len(rest) < 200 else [text]
    found = []
    for piece in pieces:
        try:
            data = json.loads(piece)
        except ValueError:
            continue
        for item in data if isinstance(data, list) else [data]:
            if not isinstance(item, dict):
                continue
            item = item.get("function") if isinstance(item.get("function"), dict) else item
            name = item.get("name") or item.get("tool") or item.get("tool_name") or item.get("function")
            arguments = next((item[key] for key in ("arguments", "parameters", "args", "input") if key in item), None)
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    continue
            if isinstance(name, str) and isinstance(arguments, dict) and tool_name(name, known) in known:
                found.append((tool_name(name, known), arguments))
    return found


_INTENDS = re.compile(
    r"\b(I will|I'll|I’ll|let me|let's|I am going to|I'm going to|I’m going to|next,? I|now I|I need to|I should|first,? I|proceeding to|"
    r"the next step is)\b", re.I)
_CLAIMS = re.compile(
    r"\bI(?: have|'ve|’ve)? (?:now |just |also |successfully )?(added|created|made|built|changed|moved|placed|set|updated|finished|modeled|"
    r"sculpted|painted|rendered|animated|removed|deleted)\b|\b(?:has|have) been (?:added|created|changed|updated|placed|removed)\b", re.I)
_ASKS = re.compile(r"^\s*(what|how|why|which|who|when|where|did|does|do you|is|are|can you (tell|explain)|explain|tell me|describe)\b|\?\s*$", re.I)


def only_words(request, answer):
    """
    What to tell a model that ended its turn without having used a tool that changes anything, though it says that it
    will or that it did. Empty if its words may stand for themselves.
    """
    end = answer.strip()[-600:]
    if not end or end.endswith("?") or _ASKS.search(request.strip()):
        return ""
    if _INTENDS.search(end):
        return ("You said what you will do, but called no tool, so nothing has happened. Do it now by calling the tools. If you only wanted to "
                "answer, repeat your answer.")
    if _CLAIMS.search(end):
        return ("No tool has changed the scene since the person asked, so this has not been done. Do it now by calling the tools. If you "
                "meant earlier work, repeat your answer.")
    return ""
