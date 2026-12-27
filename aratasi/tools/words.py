# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Find the text that names Blender, and write the list ``aratasi_words`` rewords.

Run it with the built program after merging a new upstream release:

    aratasi --background --factory-startup --python aratasi/tools/words.py
"""

import ast
import os
import re
import sys
import warnings

import bpy

REPOSITORY = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_WORD = re.compile(r"\bBlender\b(?!::|[_.]\w)")
_PYTHON_FOLDERS = ("scripts/startup", "scripts/modules", "scripts/addons_core", "scripts/presets")
_C_FOLDERS = ("source", "intern/ghost/intern")
_C_TOKEN = re.compile(r'//[^\n]*|/\*.*?\*/|R"(\w*)\(.*?\)\1"|"(?:[^"\\\n]|\\.)*"|\'(?:[^\'\\\n]|\\.)+\'', re.S)
# Command-line help and the Python reference are read in a terminal or a manual, not in the program.
_C_SKIPPED_FOLDERS = ("source/blender/python/", "source/creator/")
_C_SKIPPED_CALLS = ("CLOG", "printf", "fprintf", "PyDoc_STRVAR", "BLI_assert", "BLI_STATIC_ASSERT")


def from_program():
    """``{(context, text)}``: every name and description the running program reports."""
    found = set()

    def note(context, text):
        if isinstance(text, str) and (_WORD.search(text) or "blender installation" in text or text == "filter_blender"):
            found.add((context or "*", text))

    def walk(rna):
        note(rna.translation_context, rna.name)
        note("*", rna.description)
        for prop in rna.properties:
            if prop.identifier == "rna_type":
                continue
            note(prop.translation_context, prop.name)
            note("*", prop.description)
            if prop.type == 'ENUM':
                for item in prop.enum_items_static_ui:
                    note(prop.translation_context, item.name)
                    note("*", item.description)

    for name in dir(bpy.types):
        cls = getattr(bpy.types, name)
        rna = getattr(cls, "bl_rna", None)
        if rna is not None:
            walk(rna)
        for attribute in ("bl_label", "bl_description"):
            note(getattr(cls, "bl_translation_context", "*"), getattr(cls, attribute, None))
    for module in dir(bpy.ops):
        for operator in dir(getattr(bpy.ops, module)):
            walk(getattr(getattr(bpy.ops, module), operator).get_rna_type())
    return found


def _files(folders, extensions, repository):
    for root in folders:
        for folder, names, files in os.walk(os.path.join(repository, root)):
            names[:] = [n for n in names if n not in {"tests", "test", "ui_aratasi", "aratasi_words"}]
            for name in files:
                if name.endswith(extensions):
                    path = os.path.join(folder, name)
                    yield path, os.path.relpath(path, repository).replace(os.sep, "/")


def _python(repository):
    for path, _short in _files(_PYTHON_FOLDERS, (".py",), repository):
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        documentation = set()
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                first = node.body[0] if node.body else None
                if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                    documentation.add(id(first.value))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in documentation \
                    and _WORD.search(node.value):
                yield node.value


def _c(repository):
    for path, short in _files(_C_FOLDERS, (".cc", ".c", ".hh", ".h"), repository):
        if short.startswith(_C_SKIPPED_FOLDERS):
            continue
        with open(path, encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        if "Blender" not in text:
            continue
        tokens = [m for m in _C_TOKEN.finditer(text) if not m.group().startswith(("//", "/*"))]
        index = 0
        while index < len(tokens):
            first = tokens[index]
            parts = [first.group()]
            index += 1
            # Literals with only space between them are one string.
            while index < len(tokens) and tokens[index].group().startswith('"') and \
                    not text[tokens[index - 1].end():tokens[index].start()].strip():
                parts.append(tokens[index].group())
                index += 1
            if not parts[0].startswith('"'):
                continue
            value = "".join(part[1:-1] for part in parts)
            value = value.replace('\\"', '"').replace("\\n", "\n").replace("\\t", "\t").replace("\\\\", "\\")
            if not _WORD.search(value):
                continue
            before = text[max(0, first.start() - 60):first.start()]
            call = re.search(r"([A-Za-z_]+)\s*\(\s*(?:[^()\"]{0,40},\s*)?$", before)
            if re.search(r"#\s*include\s*$", before) or call and call.group(1).startswith(_C_SKIPPED_CALLS):
                continue
            yield value


def from_sources(repository=REPOSITORY):
    """Text written into the interface's code that names Blender."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # Upstream scripts may hold odd escapes.
        return set(_python(repository)) | set(_c(repository))


def write():
    from aratasi_words import KEEP
    texts = sorted(({text for _context, text in from_program()} | from_sources()) - set(KEEP))
    path = os.path.join(REPOSITORY, "scripts", "startup", "aratasi_words", "messages.py")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("# SPDX-FileCopyrightText: 2026 aratasi authors\n#\n"
                     "# SPDX-License-Identifier: GPL-2.0-or-later\n\n"
                     "# Written by aratasi/tools/words.py: do not edit by hand.\n\n"
                     "MESSAGES = (\n")
        for text in texts:
            handle.write("    {!a},\n".format(text))
        handle.write(")\n")
    print("wrote", len(texts), "texts to", path)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    write()
