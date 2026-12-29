# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The version of aratasi: one number, written in several places that must agree.

    python aratasi/tools/version.py              what it is, and whether all places say the same
    python aratasi/tools/version.py 1.2.0        from now on it is 1.2.0, everywhere
    python aratasi/tools/version.py --release    the changes under "Unreleased" become those of this version, with today's date

It only writes files. Committing, the tag and publishing stay with people. The version of Blender that aratasi is built on is another
number, and is left alone.

    1.1.0 to 1.1.1    only put right, or a small Blender update
    1.1.0 to 1.2.0    something new, or a larger Blender update
    1.1.0 to 2.0.0    something people rely on changes or stops working
"""

import argparse
import datetime
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CHANGELOG = "aratasi/CHANGELOG.md"
UNRELEASED = "## Unreleased"

# The file, and what stands around the number there.
PLACES = (
    ("scripts/startup/ui_aratasi/brand.py", r'(?m)^(VERSION = ")([^"]*)(")'),
    ("source/blender/blenkernel/BKE_aratasi_version.h", r'(#define ARATASI_VERSION_STRING ")([^"]*)(")'),
    ("release/windows/icons/winblender.rc", r'(VALUE "ProductVersion", ")([^"]*)(")'),
)


class Refused(Exception):
    """Nothing was written, and why."""


def _read(root, name):
    with open(os.path.join(root, name), encoding="utf-8", newline="") as handle:
        return handle.read()


def _write(root, texts):
    """All of them or, if one cannot be written, none."""
    before = {name: _read(root, name) for name in texts}
    done = []
    try:
        for name, text in texts.items():
            done.append(name)
            with open(os.path.join(root, name), "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
    except OSError as ex:
        for name in done:
            try:
                with open(os.path.join(root, name), "w", encoding="utf-8", newline="") as handle:
                    handle.write(before[name])
            except OSError:
                pass  # The one that could not be written, and so was not changed.
        raise Refused("{:s} cannot be written: {!s}".format(done[-1], ex)) from None


def _number(text):
    if not re.fullmatch(r"(0|[1-9]\d{0,3})(\.(0|[1-9]\d{0,3})){2}", text):
        raise Refused("a version has three numbers, like 1.2.0, not {!r}".format(text))
    return tuple(int(part) for part in text.split("."))


def places(root=ROOT):
    """What each place says: ``{file: number}``."""
    found = {}
    for name, pattern in PLACES:
        said = re.findall(pattern, _read(root, name))
        if len(said) != 1:
            raise Refused("{:s} should name the version once, but does so {:d} times".format(name, len(said)))
        found[name] = said[0][1]
    return found


def current(root=ROOT):
    """The version, if all places agree on it."""
    found = places(root)
    if len(set(found.values())) != 1:
        raise Refused("the places do not agree:\n" + "\n".join("  {:8s} {:s}".format(number, name) for name, number in found.items()))
    number = next(iter(found.values()))
    _number(number)
    return number


def _sections(text):
    """The headings of the changelog with what stands under them."""
    parts = re.split(r"(?m)^(## [^\r\n]*)", text)
    return parts[0], list(zip(parts[1::2], parts[2::2]))


def _released(text):
    """The versions the changelog calls released, the newest first."""
    return [found.group(1) for heading, _body in _sections(text)[1] if (found := re.match(r"## (\d+\.\d+\.\d+) \(", heading))]


def change(number, root=ROOT):
    """From now on this is the version."""
    new = _number(number)
    found = places(root)
    highest = max(_number(said) for said in found.values())
    if new == highest and len(set(found.values())) == 1:
        raise Refused("it is {:s} already".format(number))
    if new < highest:  # An equal one puts places right that do not agree.
        raise Refused("{:s} is lower than {:s}. A copy with a higher number would count as newer than this one".format(number, ".".join(map(str, highest))))
    log = _read(root, CHANGELOG)
    if number in _released(log):
        raise Refused("{:s} was released already, says {:s}".format(number, CHANGELOG))
    texts = {name: re.sub(pattern, lambda m: m.group(1) + number + m.group(3), _read(root, name)) for name, pattern in PLACES}
    start, sections = _sections(log)
    if not sections or sections[0][0] != UNRELEASED:
        end = "\r\n" if "\r\n" in log else "\n"
        texts[CHANGELOG] = start + UNRELEASED + end * 2 + log[len(start):]
    _write(root, texts)
    return sorted(texts)


def release(root=ROOT, today=None):
    """What is under "Unreleased" becomes the changes of this version. Returns the version."""
    number = current(root)
    log = _read(root, CHANGELOG)
    start, sections = _sections(log)
    if not sections or sections[0][0] != UNRELEASED:
        raise Refused("{:s} does not begin with \"{:s}\", so there is nothing to release".format(CHANGELOG, UNRELEASED))
    if not sections[0][1].strip():
        raise Refused("nothing is written under \"{:s}\" in {:s}".format(UNRELEASED, CHANGELOG))
    if number in _released(log):
        raise Refused("{:s} was released already. Give the version a new number first".format(number))
    day = (today or datetime.date.today()).isoformat()
    _write(root, {CHANGELOG: "{:s}## {:s} ({:s}){:s}".format(start, number, day, log[len(start) + len(UNRELEASED):])})
    return number


def _tagged(number, root):
    """Whether the tag is there. None without git."""
    try:
        answer = subprocess.run(["git", "-C", root, "tag", "--list", "v" + number], capture_output=True, text=True, timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    return bool(answer.stdout.strip())


def main(words=None):
    parser = argparse.ArgumentParser(description="The version of aratasi, in all places at once.")
    parser.add_argument("number", nargs="?", help="the new version, like 1.2.0")
    parser.add_argument("--release", action="store_true", help="date the changes under \"Unreleased\" with this version")
    asked = parser.parse_args(words)
    try:
        if asked.number and asked.release:
            raise Refused("first the number, then --release: between them the tests should run")
        if asked.number:
            for name in change(asked.number):
                print("changed", name)
            print("aratasi is {:s} now. The programs say so after the next build.".format(asked.number))
        elif asked.release:
            number = current()
            if _tagged(number, ROOT):
                raise Refused("the tag v{:s} exists already. Give the version a new number first".format(number))
            release()
            print("{:s} names the changes of {:s} now.".format(CHANGELOG, number))
            print("Next, once the tests pass:")
            print("  1. Commit it and upload the branch aratasi.")
            print("  2. On GitHub, start \"aratasi Windows build\" on that branch: a changed changelog alone does not start it.")
            print("  3. When it has succeeded, tag that same commit v{:s} and upload the tag. The installers are made from it.".format(number))
        else:
            number, log = current(), _read(ROOT, CHANGELOG)
            print("aratasi {:s}, {:s}. All {:d} places agree.".format(number, "released" if number in _released(log) else "not released yet", len(PLACES)))
    except Refused as ex:
        print("Nothing was changed:", ex, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
