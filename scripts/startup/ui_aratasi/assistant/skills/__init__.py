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

A word also counts with an ending. Those after ``here`` only count on the skill's own stage: "move it to
the left" is no wish for a film elsewhere.

The guides that fit are sent along with a request, chosen by its words and by the stage that is
open, because a small model does not think of looking one up. A capable one can read the others with
the tool ``read_skill``. To add a skill, add a file.
"""

import functools
import os
import re

_AT_ONCE = 2


class Skill:
    __slots__ = ("key", "title", "use", "stage", "words", "here", "text")

    def __init__(self, key, head, text):
        self.key = key
        self.title = head.get("title", key.title())
        self.use = head.get("for", "")
        self.stage = head.get("stage", "")
        self.words, self.here = ([word.strip().lower() for word in head.get(name, "").split(",") if word.strip()]
                                 for name in ("words", "here"))
        self.text = text.strip()


@functools.lru_cache(maxsize=1)
def known():
    """Every skill, by its key."""
    found = {}
    folder = os.path.dirname(__file__)
    for file in sorted(os.listdir(folder)):
        if not file.endswith(".md"):
            continue
        with open(os.path.join(folder, file), encoding="utf-8") as handle:
            head, _line, text = handle.read().partition("\n---\n")
        pairs = (line.partition(":") for line in head.splitlines() if ":" in line)
        found[file[:-3]] = Skill(file[:-3], {key.strip(): value.strip() for key, _colon, value in pairs}, text)
    return found


def overview():
    """One line for each, for the model's instructions."""
    return "\n".join("- {:s}: {:s}".format(key, skill.use) for key, skill in known().items())


def _said(word, text):
    """Short words must stand alone, or a car would be found in care."""
    return re.search(r"(?<![\w@]){:s}{:s}".format(re.escape(word), r"(?:s|es)?(?!\w)" if len(word) <= 4 else ""), text) is not None


def choose(text, stage, given=()):
    """The skills that fit a request and were not sent before, the best first."""
    said = text.lower()
    scores = {}
    for key, skill in known().items():
        hits = sum(_said(word, said) for word in skill.words + (skill.here if skill.stage == stage else []))
        if hits:
            scores[key] = hits + (0.5 if skill.stage == stage else 0.0)
    best = sorted(scores, key=lambda key: -scores[key])[:_AT_ONCE]
    best = [key for key in best if scores[key] >= scores[best[0]] * 0.6]
    if not best and not given:
        best = [key for key, skill in known().items() if skill.stage == stage][:1]
    return [known()[key] for key in best if key not in given]


def read(key):
    skill = known().get(key)
    return "{:s}\n\n{:s}".format(skill.title, skill.text) if skill is not None else ""
