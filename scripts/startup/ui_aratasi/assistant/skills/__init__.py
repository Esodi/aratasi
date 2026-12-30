# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Skills: short guides on how to do one kind of work well, whichever model does it.

Each is a text file beside this one. Its first lines say what it is for::

    title: Animating
    for: making things move
    stage: ANIMATE
    words: animat, bounc
    here: move, turn
    tools: animate, run_command anim.
    about: ball, wheel

A word also counts with an ending. Those after ``here`` only count on the skill's own stage: "move it to
the left" is no wish for a film elsewhere.

The guides that fit are sent along with a request, chosen by its words and by the stage that is
open, because a small model does not think of looking one up. A capable one can read the others with
the tool ``read_skill``. And whoever takes up a tool named under ``tools`` (with a word after it: only if that is among
what the tool is given) gets the guide for it with the first answer, the one whose ``words`` or ``about`` are in the request before others, otherwise
the one that names the tool first: see ``at_hand``. To add a skill, add a file.

Which trades follow each other for a request is another matter: see ``ways``.
"""

import functools
import os
import re

_AT_ONCE = 3
AT_HAND = 5  # So many guides may come with the tools of one request.
_ANYTHING, _WEAK = frozenset(("model", "build", "make a", "make an", "make me", "create")), 0.3  # Said of a film or a song as well.


class Skill:
    __slots__ = ("key", "title", "use", "stage", "words", "here", "tools", "about", "text")

    def __init__(self, key, head, text):
        self.key = key
        self.title = head.get("title", key.title())
        self.use = head.get("for", "")
        self.stage = head.get("stage", "")
        self.words, self.here, self.tools, self.about = ([word.strip().lower() for word in head.get(name, "").split(",") if word.strip()]
                                                         for name in ("words", "here", "tools", "about"))
        self.text = text.strip()


def files_in(folder):
    """``(key, head, text)`` of every guide in a folder."""
    for file in sorted(os.listdir(folder)):
        if not file.endswith(".md"):
            continue
        with open(os.path.join(folder, file), encoding="utf-8") as handle:
            head, _line, text = handle.read().partition("\n---\n")
        pairs = (line.partition(":") for line in head.splitlines() if ":" in line)
        yield file[:-3], {key.strip(): value.strip() for key, _colon, value in pairs}, text


@functools.lru_cache(maxsize=1)
def known():
    """Every skill, by its key."""
    return {key: Skill(key, head, text) for key, head, text in files_in(os.path.dirname(__file__))}


def overview():
    """One line for each, for the model's instructions."""
    return "\n".join("- {:s}: {:s}".format(key, skill.use) for key, skill in known().items())


def said(word, text):
    """Where a word is said. Short ones must stand alone, or a car would be found in care."""
    return [found.span() for found in re.finditer(r"(?<![\w@]){:s}{:s}".format(re.escape(word), r"(?:s|es)?(?!\w)" if len(word) <= 4 else ""), text)]


def ranked(text, stage):
    """The skills that have to do with a request, the best first: after it those that are about what none before them is about."""
    words, hits = text.lower(), {}
    for key, skill in known().items():
        spans = {span: _WEAK if word in _ANYTHING else 1.0
                 for word in skill.words + (skill.here if skill.stage == stage else []) for span in said(word, words)[:1]}
        if spans:
            hits[key] = spans
    found, covered = [], []
    while hits:
        def fresh(key):
            new = sum(weight for (a, b), weight in hits[key].items() if not any(a < d and c < b for c, d in covered))
            return new + (0.5 if new and known()[key].stage == stage else 0.0)
        best = max(hits, key=lambda key: (fresh(key), -min(hits[key])[0]))
        if fresh(best) <= 0:
            break
        found.append((best, fresh(best)))
        covered += hits.pop(best)
    return found


def choose(text, stage, given=()):
    """The skills that fit a request and were not sent before, the best first."""
    found = ranked(text, stage)
    best = [key for key, score in found if score >= found[0][1] * 0.5][:_AT_ONCE]
    if not best and not given:
        best = [key for key, skill in known().items() if skill.stage == stage][:1]
    return [known()[key] for key in best if key not in given]


def besides(text, stage, given=()):
    """What else a request is about, as keys: guides that are not sent along, to keep it short, but worth reading before that part."""
    sent = {skill.key for skill in choose(text, stage)}
    return [key for key, score in ranked(text, stage) if key not in sent and key not in given and score >= 0.9][:4]


def at_hand(tool, arguments, request, given=()):
    """
    The guide for a tool that has just been taken up, or None: of those that name it, the one that has most to do with the request.
    One that names what the tool was given goes before one that only names the tool. If the best is known already, another
    only comes if the request is about it.
    """
    told, words, found = str(arguments).lower(), request.lower(), []
    for skill in known().values():
        for place, entry in enumerate(skill.tools):
            name, _space, rest = entry.partition(" ")
            if name != tool or (rest and rest not in told):
                continue
            hits = sum(bool(said(word, words)) for word in skill.words + skill.about if not word.startswith(tool))
            # Of guides that fit alike, the special one, which has the tool further down in its list.
            found.append(((-hits, not rest, -place if hits else place), skill))
    found.sort(key=lambda fits: fits[0])
    for at, ((hits, _any, _place), skill) in enumerate(found):
        if skill.key not in given and (at == 0 or hits):
            return skill
    return None


def read(key):
    skill = known().get(key)
    return "{:s}\n\n{:s}".format(skill.title, skill.text) if skill is not None else ""
