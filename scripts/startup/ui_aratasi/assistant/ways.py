# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Ways of working: the order in which experts go about one kind of request, from the first look at a reference to the last picture.

A guide in ``skills`` says how to do one trade well. A way says which trades a request needs, one after the other, and when each is
finished. Each is a text file in ``skills/ways``, with the guides for a step in square brackets. The one that fits is sent with every
request, to every model, because none of them asks for it by itself.

What a request is about is told by its words: first whether something is to be made, changed or moved, then what it is. Whoever writes
in a language these words are not from gets the list of all ways, and the model chooses.
"""

import functools
import os
import re

from . import skills

PREFIX = "way_"
_SUBJECTS = ("thing", "vehicle", "figure", "creature", "room", "place", "sculpture", "graphics")  # What something is.
_NUMBER = r"(?:an?|some|one|two|three|four|five|six|seven|eight|nine|ten|several|many|\d+)"
# "Make a chair", "I want two of them", or only "a red car by the sea": something new. "Make the chair higher" is not.
_NEW = re.compile(r"\b(?:make|build|create|model|sculpt|design|draw|generate|add|put|show|give|want|need|like|produce|film|animate|render|do)\s+(?:me\s+|us\s+|up\s+|in\s+)*(?:(?:the\s+)?(?:model|picture|image|scene|film|video|clip|render|animation)s?\s+(?:of|about|with|where|in which)\s+)?" + _NUMBER + r"\b"
                  r"|^\W*(?:please\s+)?(?:an?|some|two|three|four|five|\d+)\s", re.I)
_THERE = re.compile(r"\b(?:the|its?|this|that|these|those|his|her|their|my|them|him)\b|@\w", re.I)
_ASKS = re.compile(r"^\W*(?:what|why|who|when|which|how (?:do|does|can|much|many|long|old|is|are)|is|are|does|did|can you (?:explain|tell)|tell me|explain)\b", re.I)


class Way:
    __slots__ = ("key", "title", "words", "text", "guides")

    def __init__(self, key, head, text):
        self.key, self.title, self.text = key, head.get("title", key), text.strip()
        self.words = [word.strip().lower() for word in head.get("words", "").split(",") if word.strip()]
        self.guides = [name for name in dict.fromkeys(re.findall(r"[a-z_]+", " ".join(re.findall(r"\[([^\]]*)\]", text)))) if name in skills.known()]


@functools.lru_cache(maxsize=1)
def known():
    folder = os.path.join(os.path.dirname(skills.__file__), "ways")
    return {key: Way(key, head, text) for key, head, text in skills.files_in(folder)}


def keys():
    """How the ways are called for the tool read_skill."""
    return [PREFIX + key for key in known()]


def _hits(text, keys_of):
    """Where the words of these ways are said: ``[(start, end, way)]``, of words that lie over each other the longest."""
    found = [(a, b, key) for key in keys_of for word in known()[key].words for a, b in skills.said(word, text)]
    best = []
    for a, b, key in sorted(found, key=lambda hit: (hit[0] - hit[1], hit[0])):
        if not any(a < d and c < b for c, d, _key in best):
            best.append((a, b, key))
    return sorted(best)


def _subjects(text):
    """What a request is about, the main thing first. Of words side by side the last one counts: a kitchen table is a table."""
    hits = _hits(text, _SUBJECTS)
    hits = [hit for hit, after in zip(hits, hits[1:] + [None]) if after is None or text[hit[1]:after[0]].strip(" -") or not text[hit[1]:after[0]]]
    return list(dict.fromkeys(key for _a, _b, key in hits))


def choose(text, there=False):
    """
    The ways for a request, the main one first and at most two. ``there`` tells that something is in the scene already.
    """
    said = " ".join(text.lower().split())
    if _ASKS.match(said):
        return []
    new = bool(_NEW.search(said))
    old = there and bool(_THERE.search(said)) and not new
    subjects = _subjects(said)
    about = {key: bool(_hits(said, (key,))) for key in ("film", "movement", "picture", "surface", "change")}
    if about["film"]:
        found = ["film"]
    elif old:
        found = [key for key in ("movement", "surface", "picture", "change") if about[key]][:1]
    else:
        if not subjects and "sculpt" in said:  # Said of anything, so it only counts alone.
            subjects = ["sculpture"]
        found = subjects[:1] + [key for key in ("movement", "picture") if about[key]][:1]
        found = found or [key for key in ("surface", "change") if about[key]][:1]
    return [known()[key] for key in found]


def note(text, given=(), there=False):
    """``(what goes to the model with a request, the keys of the ways in it)``."""
    found = choose(text, there)
    fresh = [way for way in found if PREFIX + way.key not in given]
    if not found:
        if len(text.split()) < 3 or _ASKS.match(text) or any(key.startswith(PREFIX) for key in given) or skills.ranked(text, ""):
            return "", []
        return "(If this is one of these kinds of work, read how experts go about it first, with read_skill: {:s}.)".format(
            ", ".join("{:s}{:s} ({:s})".format(PREFIX, way.key, way.title) for way in known().values())), []
    if not fresh:
        return "", []
    also = [key for key in _subjects(" ".join(text.lower().split())) if key not in {way.key for way in found}][:3]
    words = "\n".join("<way name=\"{:s}\">\n{:s}\n</way>".format(way.title, way.text) for way in fresh)
    return "(This is how experts go about it. Take the steps in this order and finish each before the next; leave out what this request does not need. " \
        "A name in square brackets is a guide: read it with read_skill when you come to that step, unless it is here already.{:s})\n{:s}".format(
            " For other parts of this there are " + ", ".join(PREFIX + key for key in also) + "." if also else "", words), [PREFIX + way.key for way in fresh]


def read(key):
    way = known().get(key[len(PREFIX):]) if key.startswith(PREFIX) else None
    return "{:s}\n\n{:s}".format(way.title, way.text) if way is not None else ""
