# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
How real things are to look: like a photograph, like a drawing, or only roughly there.

The person chooses once, and what a request says goes before that. Without a choice it is realistic, also when nobody says so: whoever
asks for a chair means one that could stand in a room.
"""

import re

from .. import state

CHOICES = (
    ('REALISTIC', "Realistic", "What it makes is to pass for a photograph, and specialists look it over. Takes longer and uses more of your allowance"),
    ('STYLISED', "Stylised", "Clear shapes and colours, like a cartoon or a toy"),
    ('QUICK', "Quick", "Simple shapes without small details, to try something out"),
)
_KEYS = tuple(key for key, _name, _tip in CHOICES)

_SAID = (
    ('STYLISED', re.compile(
        r"\b(cartoon\w*|styli[sz]ed|low[- ]?poly|anime|manga|voxels?|pixel[- ]art|chibi|claymation|comic\w*|toon\w*|isometric|minimalist\w*|abstract|"
        r"(?:not|un|isn'?t|without being) ?(?:photo)?realistic|like a (?:toy|drawing))\b", re.I)),
    ('QUICK', re.compile(
        r"\b(draft(?![- ](?:beer|horse|stopper|excluder))|block(?:ed|ing)?[- ]?out|placeholders?|mock[- ]?up|greybox\w*|(?:quick|rough|simple|basic) (?:draft|sketch|shapes?|version|model|test|idea|one)|"
        r"roughly|only (?:a )?rough|just (?:a )?(?:draft|test))\b", re.I)),
    ('REALISTIC', re.compile(r"\b((?:photo|hyper|ultra)?-?realis\w*|lifelike|life-like|true to life|like a photo\w*|like in real life)\b", re.I)),
)

# What goes to the model with a request. It is about what is made new, so that a small change stays one.
_NOTES = {
    'REALISTIC':
        "(Style: REALISTIC. Whatever you make new has to pass for a photograph of the real thing, although the person may not say so. Real sizes; edges "
        "rounded as they really are, 0.5 to 5 mm; parts, joints and seams that the real thing has; a real surface on every part, whose colour, shine and relief vary at "
        "their real scale; small differences between things of a kind; wear where hands, feet and weather touch. aratasi measures this when you finish. Add nothing that was not "
        "asked for, and a plain box or ball that was asked for stays plain.)",
    'STYLISED':
        "(Style: STYLISED. Clear, simple, slightly exaggerated shapes with soft edges and few, clean colours. No pores, grain, dirt or wear unless they are asked for. "
        "Everything still fits together exactly.)",
    'QUICK':
        "(Style: QUICK. Simple shapes at their real sizes, in the right places, with plain colours, in as few steps as you can. Leave small details out.)",
}


def chosen():
    """What the person chose for everything."""
    key = state.data.get("assistant_style", 'REALISTIC')
    return key if key in _KEYS else 'REALISTIC'


def choose(key):
    if key in _KEYS:
        state.put("assistant_style", key)


def of(request):
    """The style a request is to be done in: what it says itself, or else what was chosen."""
    for key, words in _SAID:
        if words.search(request):
            return key
    return chosen()


def note(request):
    """What the model is told about it."""
    return _NOTES[of(request)]
