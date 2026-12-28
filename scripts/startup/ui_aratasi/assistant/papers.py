# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
PDF files a person attached: what is written in them, and what their pages look like.

The words are read here, straight from the file, so that every model can use them on every computer. Pictures of the pages come from
Windows, which can show a PDF by itself. A PDF comes from anywhere, so nothing in it is ever run, and how much it may unpack to is
limited.
"""

import json
import os
import re
import subprocess
import sys
import time
import zlib

import bpy

from . import programs
from .base import ToolError, one_line

_MOST = 60_000_000  # Bytes that a file may unpack to.
_PAGES = 400
_SECONDS = 8  # A plan can hold millions of lines and no words. What was read until then is used.
_known = {}  # path: (when it was changed, its pages as text)


class _Name(str):
    """A /Name."""


class _Ref(int):
    """Points to another object."""


class _Stream:
    def __init__(self, about, data):
        self.about, self.data = about, data


_SPACE = b" \t\r\n\x0c\x00"
_TOKEN = re.compile(rb"[^\s\x00()<>\[\]{}/%]+")
_REF = re.compile(rb"(\d+)\s+(\d+)\s+R(?![A-Za-z0-9])")
_ESCAPES = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}


class _Parser:
    """Reads values out of the bytes of a PDF."""

    def __init__(self, data, at=0):
        self.data, self.at = data, at

    def skip(self):
        data, n = self.data, len(self.data)
        while self.at < n:
            c = data[self.at]
            if c in _SPACE:
                self.at += 1
            elif c == 37:  # A remark goes on to the end of its line.
                ends = [i for i in (data.find(b"\n", self.at), data.find(b"\r", self.at)) if i >= 0]
                self.at = min(ends) if ends else n
            else:
                return

    def value(self, deep=0):
        """The next value; a bare word as bytes, None at the end."""
        self.skip()
        data, at = self.data, self.at
        if at >= len(data) or deep > 60:
            self.at = len(data)
            return None
        c = data[at:at + 1]
        if c == b"/":
            found = _TOKEN.match(data, at + 1)
            self.at = found.end() if found else at + 1
            text = found.group() if found else b""
            return _Name(re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), text).decode("latin-1"))
        if data[at:at + 2] == b"<<":
            self.at, out = at + 2, {}
            while True:
                self.skip()
                if data[self.at:self.at + 2] == b">>" or self.at >= len(data):
                    self.at += 2
                    return out
                key = self.value(deep + 1)
                self.skip()
                if data[self.at:self.at + 2] == b">>":
                    continue
                item = self.value(deep + 1)
                if isinstance(key, _Name):
                    out[str(key)] = item
        if c == b"[":
            self.at, out = at + 1, []
            while True:
                self.skip()
                if data[self.at:self.at + 1] == b"]" or self.at >= len(data):
                    self.at += 1
                    return out
                out.append(self.value(deep + 1))
        if c == b"(":
            return self._text()
        if c == b"<":
            end = data.find(b">", at)
            end = len(data) if end < 0 else end
            self.at = end + 1
            digits = re.sub(rb"[^0-9A-Fa-f]", b"", data[at + 1:end])
            return bytearray(bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode()))
        found = _REF.match(data, at)
        if found:
            self.at = found.end()
            return _Ref(int(found.group(1)))
        found = _TOKEN.match(data, at)
        if not found:
            self.at = at + 1
            return data[at:at + 1]
        self.at = found.end()
        word = found.group()
        try:
            return float(word) if b"." in word else int(word)
        except ValueError:
            return {b"true": True, b"false": False}.get(word, word)

    def _text(self):
        data, at, deep, out = self.data, self.at + 1, 1, bytearray()
        while at < len(data):
            c = data[at:at + 1]
            if c == b"\\":
                after = data[at + 1:at + 2]
                octal = re.match(rb"[0-7]{1,3}", data[at + 1:at + 4])
                if octal:
                    out.append(int(octal.group(), 8) & 255)
                    at += 1 + octal.end()
                    continue
                if after == b"\r" and data[at + 2:at + 3] == b"\n":
                    at += 3
                    continue
                if after not in {b"\r", b"\n"}:
                    out += _ESCAPES.get(after, after)
                at += 2
                continue
            deep += (c == b"(") - (c == b")")
            if not deep:
                break
            out += c
            at += 1
        self.at = at + 1
        return out


_GLYPHS = {"space": " ", "comma": ",", "period": ".", "hyphen": "-", "colon": ":", "semicolon": ";", "slash": "/", "parenleft": "(", "parenright": ")", "quoteright": "\u2019", "quoteleft": "\u2018",
           "quotedblleft": "\u201c", "quotedblright": "\u201d", "endash": "\u2013", "emdash": "\u2014", "bullet": "\u2022", "fi": "fi", "fl": "fl", "ff": "ff", "ffi": "ffi", "ffl": "ffl", "zero": "0", "one": "1",
           "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "percent": "%", "plus": "+", "equal": "=", "question": "?", "exclam": "!",
           "degree": "\u00b0", "multiply": "\u00d7", "quotesingle": "'", "quotedbl": '"', "ampersand": "&", "underscore": "_", "asterisk": "*", "numbersign": "#", "at": "@", "less": "<", "greater": ">",
           "adieresis": "\u00e4", "odieresis": "\u00f6", "udieresis": "\u00fc", "Adieresis": "\u00c4", "Odieresis": "\u00d6", "Udieresis": "\u00dc", "germandbls": "\u00df", "eacute": "\u00e9", "egrave": "\u00e8",
           "agrave": "\u00e0", "ccedilla": "\u00e7", "ecircumflex": "\u00ea", "ntilde": "\u00f1", "oacute": "\u00f3", "iacute": "\u00ed", "aacute": "\u00e1", "uacute": "\u00fa"}


def _glyph(name):
    if name in _GLYPHS or len(name) == 1:
        return _GLYPHS.get(name, name)
    found = re.fullmatch(r"uni([0-9A-Fa-f]{4})|u([0-9A-Fa-f]{4,6})", name)
    return chr(int(found.group(1) or found.group(2), 16)) if found and int(found.group(1) or found.group(2), 16) < 0x110000 else ""


class _Font:
    """What the bytes of a text mean."""

    def __init__(self, pdf, about):
        self.wide = about.get("Subtype") == "Type0"
        self.table, self.plain = {}, not self.wide
        cmap = pdf.get(about.get("ToUnicode"))
        if isinstance(cmap, _Stream):
            self._mapped(pdf.unpacked(cmap))
        encoding = pdf.get(about.get("Encoding"))
        if isinstance(encoding, dict) and not self.wide:
            code = 0
            for item in pdf.get(encoding.get("Differences")) or ():
                if isinstance(item, int) and not isinstance(item, _Ref):
                    code = item
                elif isinstance(item, _Name):
                    if _glyph(item):
                        self.table.setdefault(code, _glyph(item))
                    code += 1

    def _mapped(self, data):
        def text(raw):
            return bytes(raw).decode("utf-16-be", "ignore") if len(raw) > 1 else chr(raw[0]) if raw else ""
        for block in re.findall(rb"beginbfchar(.*?)endbfchar", data, re.S):
            parser, row = _Parser(block), []
            while (value := parser.value()) is not None and len(self.table) < 70000:
                row.append(value)
                if len(row) == 2:
                    if all(isinstance(v, bytearray) for v in row):
                        self.table[int.from_bytes(row[0], "big")] = text(row[1])
                    row = []
        for block in re.findall(rb"beginbfrange(.*?)endbfrange", data, re.S):
            parser, row = _Parser(block), []
            while (value := parser.value()) is not None and len(self.table) < 70000:
                row.append(value)
                if len(row) < 3:
                    continue
                low, high, to = row
                row = []
                if not isinstance(low, bytearray) or not isinstance(high, bytearray):
                    continue
                a, b = int.from_bytes(low, "big"), int.from_bytes(high, "big")
                for i, code in enumerate(range(a, min(b, a + 65535) + 1)):
                    if isinstance(to, list):
                        if i < len(to) and isinstance(to[i], bytearray):
                            self.table[code] = text(to[i])
                    elif isinstance(to, bytearray) and to:
                        last = int.from_bytes(to[-2:], "big") + i
                        self.table[code] = text(bytes(to[:-2]) + (last & 0xFFFF).to_bytes(2, "big")) if len(to) > 1 else chr(last)

    def read(self, raw):
        if self.wide:
            codes = [int.from_bytes(raw[i:i + 2], "big") for i in range(0, len(raw) - 1, 2)]
            return "".join(self.table.get(c, "") for c in codes)
        return "".join(self.table[c] if c in self.table else bytes([c]).decode("cp1252", "ignore") for c in raw)


class _Pdf:
    def __init__(self, data):
        self.data, self.left, self.cache = data, _MOST, {}
        self.until, self.cut = time.monotonic() + _SECONDS, False
        self.places = {int(m.group(1)): m.end() for m in re.finditer(rb"(?<![0-9])(\d{1,9})\s+\d{1,5}\s+obj\b", data)}  # Of several the last holds.
        self.inside = {}
        if re.search(rb"/Encrypt\s*(\d+\s+\d+\s+R|<<)", data):
            raise ToolError("this PDF is protected, so its words cannot be read")
        for number in list(self.places):
            if re.match(rb"\s*<<[^>]{0,400}/ObjStm", data[self.places[number]:self.places[number] + 500]):
                pack = self.get(_Ref(number))
                if isinstance(pack, _Stream):
                    self._unpack(pack)

    def _unpack(self, pack):
        data, first, count = self.unpacked(pack), self.get(pack.about.get("First")), self.get(pack.about.get("N"))
        if not isinstance(first, int) or not isinstance(count, int):
            return
        head = _Parser(data[:first])
        for _ in range(min(count, 100000)):
            number, at = head.value(), head.value()
            if not isinstance(number, int) or not isinstance(at, int):
                break
            self.inside[number] = (data, first + at)

    def get(self, value, deep=0):
        """The value itself, if ``value`` only points to it."""
        while isinstance(value, _Ref) and deep < 20:
            number, deep = int(value), deep + 1
            if number in self.cache:
                value = self.cache[number]
                continue
            if number in self.places:
                parser = _Parser(self.data, self.places[number])
                value = parser.value()
                parser.skip()
                if isinstance(value, dict) and self.data[parser.at:parser.at + 6] == b"stream":
                    begin = parser.at + 6
                    begin += 2 if self.data[begin:begin + 2] == b"\r\n" else 1
                    long_ = self.get(value.get("Length"), deep)
                    end = begin + long_ if isinstance(long_, int) and not isinstance(long_, bool) and long_ >= 0 else -1
                    if end < 0 or not self.data[end:end + 20].lstrip().startswith(b"endstream"):
                        end = self.data.find(b"endstream", begin)
                    value = _Stream(value, self.data[begin:end if end >= 0 else len(self.data)])
            elif number in self.inside:
                value = _Parser(*self.inside[number]).value()
            else:
                value = None
            self.cache[number] = value
        return None if isinstance(value, _Ref) else value

    def unpacked(self, stream):
        filters = self.get(stream.about.get("Filter")) or []
        data = stream.data
        for kind in [self.get(f) for f in filters] if isinstance(filters, list) else [filters]:
            if kind == "FlateDecode":
                worker = zlib.decompressobj()
                try:
                    data = worker.decompress(data, max(self.left, 1))
                except zlib.error:
                    data = b""
                self.left -= len(data)
                if self.left <= 0:
                    raise ToolError("this PDF unpacks to far more than a document should, so it is not read")
                settings = self.get(stream.about.get("DecodeParms")) or {}
                settings = self.get(settings[0]) if isinstance(settings, list) and settings else settings
                if isinstance(settings, dict) and (settings.get("Predictor") or 1) >= 10:
                    data = _unpredicted(data, int(settings.get("Columns") or 1) * int(settings.get("Colors") or 1))
            elif kind == "ASCIIHexDecode":
                digits = re.sub(rb"[^0-9A-Fa-f]", b"", data.split(b">")[0])
                data = bytes.fromhex((digits + b"0" * (len(digits) % 2)).decode())
            elif kind == "ASCII85Decode":
                import base64
                try:
                    data = base64.a85decode(data.split(b"~>")[0].strip())
                except ValueError:
                    data = b""
            else:
                return b""  # A picture, or packed in a way that text never is.
        return data

    def pages(self):
        """Every page with what it uses, in order."""
        roots = [v for n in {*self.places, *self.inside} if isinstance(v := self.get(_Ref(n)), dict) and v.get("Type") == "Catalog"]
        found, seen = [], set()

        def walk(node, shared, deep):
            node = self.get(node)
            if not isinstance(node, dict) or id(node) in seen or deep > 40 or len(found) >= _PAGES:
                return
            seen.add(id(node))
            shared = self.get(node.get("Resources")) or shared
            if node.get("Type") == "Pages" or "Kids" in node:
                for kid in self.get(node.get("Kids")) or ():
                    walk(kid, shared, deep + 1)
            else:
                found.append((node, shared))
        for root in roots[-1:]:
            walk(root.get("Pages"), {}, 0)
        return found


def _unpredicted(data, wide):
    """Rows that were kept as differences to the row above."""
    out, above = bytearray(), bytearray(wide)
    for at in range(0, len(data) - wide, wide + 1):
        kind, row = data[at], bytearray(data[at + 1:at + 1 + wide])
        for i in range(wide):
            left = row[i - 1] if i else 0
            row[i] = (row[i] + (left if kind == 1 else above[i] if kind == 2 else (left + above[i]) // 2 if kind == 3 else 0)) & 255
        out += row
        above = row
    return bytes(out)


def _written(pdf, data, uses, deep=0):
    """The words of a page in the order in which they are drawn, with a new line wherever they jump up or down."""
    out, fonts, font, size, stack = [], {}, None, 10.0, []
    known, forms = pdf.get(uses.get("Font")) or {}, pdf.get(uses.get("XObject")) or {}
    line, last, leading, steps = [0.0, 0.0], None, 0.0, 0
    parser = _Parser(data)

    def put(raw):
        nonlocal last
        if not isinstance(raw, bytearray) or font is None:
            return
        text = font.read(raw)
        if not text:
            return
        if last is not None and out:
            if abs(line[1] - last[1]) > 0.35 * abs(size):
                out.append("\n" if abs(line[1] - last[1]) < 2.2 * abs(size) else "\n\n")
            elif line[0] != last[0] and not out[-1].endswith((" ", "\n")) and not text.startswith(" "):
                out.append(" ")
        out.append(text)
        last = tuple(line)

    while (value := parser.value()) is not None:
        if not isinstance(value, bytes) or isinstance(value, bytearray):
            stack.append(value)
            if len(stack) > 200:
                del stack[:100]
            continue
        steps += 1
        if steps % 2000 == 0 and time.monotonic() > pdf.until:
            pdf.cut = True
            break
        numbers = [float(v) for v in stack if isinstance(v, (int, float)) and not isinstance(v, (bool, _Ref))]
        if value == b"Tf" and len(stack) >= 2 and isinstance(stack[-2], _Name):
            name = str(stack[-2])
            if name not in fonts:
                about = pdf.get(known.get(name))
                fonts[name] = _Font(pdf, about) if isinstance(about, dict) else None
            font, size = fonts[name], numbers[-1] if numbers else size
        elif value == b"BT":
            line = [0.0, 0.0]
        elif value in {b"Td", b"TD"} and len(numbers) >= 2:
            line = [line[0] + numbers[-2], line[1] + numbers[-1]]
            leading = -numbers[-1] if value == b"TD" else leading
        elif value == b"Tm" and len(numbers) >= 6:
            line = [numbers[-2], numbers[-1]]
            size = abs(numbers[-3]) * (size if abs(numbers[-3]) <= 3 else 1) or size
        elif value == b"TL" and numbers:
            leading = numbers[-1]
        elif value == b"T*":
            line = [line[0], line[1] - (leading or 1.2 * size)]
        elif value == b"Tj" and stack:
            put(stack[-1])
        elif value in {b"'", b'"'} and stack:
            line = [line[0], line[1] - (leading or 1.2 * size)]
            put(stack[-1])
        elif value == b"TJ" and stack and isinstance(stack[-1], list):
            whole = ""
            for item in stack[-1]:
                if isinstance(item, bytearray) and font is not None:
                    whole += font.read(item)
                elif isinstance(item, (int, float)) and item < -180 and whole and not whole.endswith(" "):
                    whole += " "
            if whole:
                kept, font_ = font, type("Whole", (), {"read": staticmethod(lambda _raw, whole=whole: whole)})
                font = font_
                put(bytearray(b"x"))
                font = kept
        elif value == b"Do" and stack and isinstance(stack[-1], _Name) and deep < 4:
            form = pdf.get(forms.get(str(stack[-1])))
            if isinstance(form, _Stream) and form.about.get("Subtype") == "Form":
                out.append(_written(pdf, pdf.unpacked(form), pdf.get(form.about.get("Resources")) or uses, deep + 1))
        elif value == b"ID":  # A picture inside of the page: it is no text.
            end = re.compile(rb"\sEI(?=\s)").search(data, parser.at)
            parser.at = end.end() if end else len(data)
        stack.clear()
    return "".join(out)


def pages(path):
    """What is written on each page of a PDF."""
    when = os.path.getmtime(path)
    if path in _known and _known[path][0] == when:
        return _known[path][1]
    with open(path, "rb") as handle:
        data = handle.read(200_000_000)
    if b"%PDF" not in data[:2048]:
        raise ToolError("{:s} is no PDF, whatever its name says".format(one_line(os.path.basename(path))))
    pdf, found = _Pdf(data), []
    for page, uses in pdf.pages():
        if pdf.cut or time.monotonic() > pdf.until:
            pdf.cut = True
            found.append("(this page was not read, because the file is very large)")
            continue
        parts = pdf.get(page.get("Contents"))
        parts = [pdf.get(p) for p in parts] if isinstance(parts, list) else [parts]
        text = _written(pdf, b"\n".join(pdf.unpacked(p) for p in parts if isinstance(p, _Stream)), uses if isinstance(uses, dict) else {})
        text = "".join(c if c.isprintable() or c == "\n" else " " for c in text)
        found.append(re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", text)).strip())
    if not found:
        raise ToolError("no pages were found in {:s}; the file may be damaged".format(one_line(os.path.basename(path))))
    if len(_known) > 12:
        _known.clear()
    _known[path] = when, found
    return found


def is_one(path):
    return path.lower().endswith(".pdf")


def can_show():
    return sys.platform == "win32"


def picture(path, number=1, long_=1536):
    """The file with a picture of one page, and how many pages there are."""
    count, files = pictures(path, [number], long_)
    if not files:
        raise ToolError("{:s} has {:d} page{:s}, so there is no page {:d}".format(one_line(os.path.basename(path)), count, "" if count == 1 else "s", number))
    return files[0], count


def pictures(path, numbers, long_=1536):
    """Pictures of pages: ``(how many there are, [files])``."""
    if not can_show():
        raise ToolError("pages of a PDF can only be shown on Windows. read_reference reads the words in it")
    folder = os.path.join(bpy.app.tempdir, "pages")
    os.makedirs(folder, exist_ok=True)
    question, answer = os.path.join(folder, "order.json"), os.path.join(folder, "answer.json")
    if os.path.exists(answer):
        os.remove(answer)
    with open(question, "w", encoding="utf-8") as handle:
        json.dump({"path": os.path.abspath(path), "pages": [int(n) for n in numbers], "long": int(long_), "out": os.path.abspath(folder)}, handle)
    shell = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    try:
        subprocess.run([shell, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", os.path.join(os.path.dirname(__file__), "pages.ps1"), "-Order", question, "-Answer", answer],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=40, creationflags=programs.NO_WINDOW, check=False)
        with open(answer, encoding="utf-8-sig") as handle:
            found = json.load(handle)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise ToolError("Windows did not show the pages of this PDF. read_reference reads the words in it") from None
    if "error" in found:
        raise ToolError("Windows cannot show this PDF: " + one_line(found["error"])[:160])
    files = found["files"] if isinstance(found["files"], list) else [found["files"]] if found["files"] else []
    return int(found["count"]), files
