# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
One assistant with the eyes of several trades.

When the work is right by the numbers, it is looked at again as a specialist would, one trade at a
time, for what is still missing. Which trades look depends on what was asked for: nobody needs an
anatomist for a box, and a small change to finished work needs none at all.
"""

import re

MOST = 4  # Trades that look at one piece of work.

_PERSON = r"\b(m[ae]n|wom[ae]n|person|people|humans?|portrait|boy|girl|face|head|character|warrior|soldier|king|queen|hero|figure|bust)\b"
_CREATURE = r"\b(animal|creature|monster|dragon|dog|cat|horse|lion|bird|fish|wolf|bear|elephant)s?\b"
_FINE = r"\b(realis\w*|detail\w*|high quality|quality|precise\w*|photo\w*|lifelike|believable|professional|perfect\w*|accura\w*)\b"
_PICTURE = r"\b(render\w*|picture|photo\w*|portrait|scene|film|movie|poster|product shot)\b"
_PLACE = r"\b(rooms?|kitchen|bathroom|bedroom|living room|office|shop|bar|caf[e\u00e9]|restaurant|street|city|town|village|garden|park|forest|beach|lake|landscape|house|cabin|castle|interior|exterior)\b"
_PLAIN = re.compile(  # A plain shape, asked for by its name.
    r"^\W*(?:please\s+)?(?:add|make|create|put|insert|give me)?\s*(?:me\s+)?(?:an?|one|two|three|four|five|\d+|some|the)?\s*"
    r"(?:(?:small|little|big|large|simple|plain|basic|grey|gray|white|black|red|green|blue|yellow|orange|purple|pink|brown|[\d.,]+ ?(?:mm|cm|m|metres?|meters?)|high|wide|long)\s+)*"
    r"(?:cubes?|box|boxes|spheres?|balls?|cylinders?|cones?|planes?|torus|rings?|circles?|pyramids?|texts?)\b(?!\s+of\b)[^.;\n]{0,40}$", re.I)
_COPIED = re.compile(r"\b(duplicate|cop(?:y|ies)|import|bring in|open|load|mirror|array)\b", re.I)
_SMALL = re.compile(
    r"\b(a bit|a little|slightly|a touch|just|only|move|rename|delete|remove|undo|rotate|turn|colou?r|\d+ ?(?:%|mm|cm))\b", re.I)

# key, words that call for it, name for the person, what it looks for
_TRADES = (
    ("anatomist", _PERSON, "an anatomist",
     "Look from FRONT, RIGHT and BACK. Is the figure seven and a half heads tall, with the eyes halfway up the head and the hands reaching the "
     "middle of the thighs? Does weight rest on the feet? Is this a particular person, with a jaw, nose and build of their own, and small "
     "differences between left and right?"),
    ("animals", _CREATURE, "an animal anatomist",
     "Look from FRONT, RIGHT and TOP. Are the joints where the real animal has them, and do they bend the right way? Are head, neck, body "
     "and legs in its real proportions? Are eyes, ears, claws, teeth, fur or scales there?"),
    ("skin", _PERSON, "a skin artist",
     "Look closely, style RENDERED and width 0.08, at the forehead, a cheek, the nose, the lips and a hand. Are there pores and fine lines, "
     "redness on nose, cheeks and ears, shinier places, and a few marks that differ, such as a pimple, a mole or freckles? Do the lips "
     "differ from the skin, and are there nails? Even, spotless skin looks like plastic."),
    ("hair", _PERSON + "|" + _CREATURE, "a hair artist",
     "Look closely at the hairline, the brows, the lashes and the back of the head. Is hair made of single strands of real thickness, with "
     "some that go their own way? Is the hairline uneven, is there no bare patch, does nothing grow through the skin?"),
    ("maker", _FINE, "a maker of such things",
     "How is the real thing made? Look closely at edges and where parts meet. Real edges are rounded by 0.5 to 3 mm and catch the light. Are "
     "thicknesses real? Are joints, seams, screws, handles, feet and gaps there, each at its real size?"),
    ("materials", _FINE, "a materials artist",
     "Look closely, style RENDERED. Does each part look like what it is made of, with grain or weave at its real scale, uneven roughness, "
     "and a little wear where hands and floors touch it? Nothing real has one even colour."),
    ("light", _PICTURE, "a photographer",
     "Look through the camera. Is the subject clear and well placed, is there one main light with soft shadows, does it stand out from the "
     "background, is nothing cut off? Only lamps, lit windows, signs and the sun may be white. At night do not dim those: see that ground and walls can "
     "still be read between them, else raise the exposure."),
)
_JUDGE = ("judge", "somebody who has never seen it", (
    "Take the finished picture: look with style FINAL, from CORNER or through the camera if there is one, and once closely at what matters most (around and width). If the person attached "
    "a photo, it stands beside your work: compare form, colour, light and surface one after the other. Would a stranger take this for a photograph? Name for yourself what gives it "
    "away first: a wrong proportion, an edge too sharp, a surface too clean or too even, a pattern too large, light without direction, something that floats."))


def for_request(request, *, made, sees=True, planned=False, built=None, style='REALISTIC'):
    """
    The trades to look at the work of ``request``, as ``(key, name, what to look for)``. ``built`` is whether something with a surface
    is new, and not only a lamp or a camera. What is to look real is looked at even if nobody said so.
    """
    if style == 'QUICK' or not made and _SMALL.search(request):
        return []
    if not sees:  # Judging a form takes eyes. Whether all that was planned is there does not.
        return [("details", "the one who planned it", "")] if planned else []
    built = made if built is None else built
    fine = re.search(_FINE, request, re.I) is not None
    real = style == 'REALISTIC' and built and (fine or not _PLAIN.search(request) and not _COPIED.search(request))
    living = re.search(_PERSON + "|" + _CREATURE, request, re.I) is not None
    found = []
    for key, words, name, task in _TRADES:
        said = re.search(words, request, re.I) and (made or fine)
        if style == 'STYLISED' and key not in {"anatomist", "animals", "light"}:
            said = said and fine and key == "maker"
        if said or real and (key in {"maker", "materials"} and not living or key == "light" and re.search(_PLACE, request, re.I)):
            found.append((key, name, task))
    found = found[:MOST]
    if real and found:
        found.append(_JUDGE)  # Last of all, and by the finished picture.
    return found


def message(name, task, details, *, sees):
    """What to ask the model, as this trade."""
    if not sees:
        return "The sizes are right. These are the small things you planned: {:s}.\nGo through them one by one with get_scene, read_mesh and " \
            "edit_nodes: has each really been made? Make only what is missing, at its real size, and change nothing else: no sizes, no " \
            "proportions. Then give the account of the whole work in at most three sentences. If all of them are there, answer with only " \
            "these two words: ALL RIGHT".format("; ".join(details))
    text = "The numbers are right. Now look at the work once more as {:s}, who has to put a name to it.\n{:s}\n".format(name, task)
    if details:
        text += "Small things you planned, each of which must really be there: {:s}.\n".format("; ".join(details))
    return text + "Choose what is weakest, at most three things, and improve them with the tools, at their real size. Leave alone what is good " \
        "and what this trade does not look at. Then give the account of the whole work in at most three sentences. If nothing can be better, " \
        "answer with only these two words: ALL RIGHT"
