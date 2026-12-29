"""One number for a version, in all places at once, and a code that tells two copies of it apart."""

import datetime
import importlib.util
import io
import os
import sys
import tempfile
import types
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(os.path.dirname(HERE), "tools")]

import bpy

import common
from common import check

import version
from ui_aratasi import brand, ui_splash

LOG = "# aratasi changes\n\n## Unreleased\n\n- Something new.\n\n## 1.0.0 (2026-12-27)\n\nThe first version.\n"


def refused(function, *arguments, **named):
    """Why it was refused, or nothing if it was not."""
    try:
        function(*arguments, **named)
    except version.Refused as ex:
        return str(ex)
    return ""


def practice(log=LOG, number="1.0.0"):
    """The real files in a folder of their own, all at one version."""
    root = tempfile.mkdtemp(dir=common.out_folder())
    for name, pattern in version.PLACES:
        text = version._read(version.ROOT, name)
        os.makedirs(os.path.dirname(os.path.join(root, name)), exist_ok=True)
        with open(os.path.join(root, name), "w", encoding="utf-8", newline="") as handle:
            handle.write(version.re.sub(pattern, lambda m: m.group(1) + number + m.group(3), text))
    os.makedirs(os.path.join(root, "aratasi"))
    with open(os.path.join(root, version.CHANGELOG), "w", encoding="utf-8", newline="") as handle:
        handle.write(log)
    return root


def everything(root):
    return {name: version._read(root, name) for name in [name for name, _pattern in version.PLACES] + [version.CHANGELOG]}


def in_the_sources():
    found = version.places()
    check("all places name the same version", len(set(found.values())) == 1, found)
    check("and it is the one that runs", brand.VERSION in found.values(), brand.VERSION)
    released = version._released(version._read(version.ROOT, version.CHANGELOG))
    check("the changelog names no version twice", len(set(released)) == len(released), released)
    check("no released version is higher than this one", all(version._number(one) <= version._number(brand.VERSION) for one in released), released)


def a_new_number():
    root = practice()
    before = everything(root)
    names = version.change("1.1.0", root)
    after = everything(root)
    check("every place has the new number", set(version.places(root).values()) == {"1.1.0"} and version.current(root) == "1.1.0", version.places(root))
    check("nothing else in them is changed", all(after[n].replace("1.1.0", "1.0.0") == before[n] for n, _p in version.PLACES))
    check("a changelog that is ready is left alone", after[version.CHANGELOG] == LOG and version.CHANGELOG not in names, names)
    for number, why in (("1.0.9", "lower"), ("1.1.0", "already"), ("1.2", "three numbers"), ("1.02.0", "three numbers"), ("v1.2.0", "three numbers"),
                        ("1.2.0\n", "three numbers"), ("", "three numbers")):
        check("{!r} is refused".format(number), why in refused(version.change, number, root))
    check("and then nothing is written", everything(root) == after)
    version.change("1.10.0", root)
    check("ten comes after nine", "lower" in refused(version.change, "1.9.0", root))

    name = version.PLACES[1][0]
    with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
        handle.write('#define ARATASI_VERSION_STRING "1.0.0"\n')
    check("places that do not agree are named", name in refused(version.current, root) and "agree" in refused(version.release, root))
    version.change("1.10.0", root)
    check("and can be put right", version.current(root) == "1.10.0")
    with open(os.path.join(root, name), "w", encoding="utf-8") as handle:
        handle.write("// nothing\n")
    check("a place without a number is noticed", name in refused(version.change, "2.0.0", root))


def released():
    root = practice()
    check("a version cannot come out twice", "already" in refused(version.release, root))
    version.change("1.1.0", root)
    check("it says which one came out", version.release(root, datetime.date(2027, 1, 5)) == "1.1.0")
    log = version._read(root, version.CHANGELOG)
    check("the changes got the number and the date", log == LOG.replace("## Unreleased", "## 1.1.0 (2027-01-05)"), log)
    check("without changes nothing comes out", "nothing to release" in refused(version.release, root))
    version.change("1.1.1", root)
    log = version._read(root, version.CHANGELOG)
    check("the next number opens a new list", log.startswith("# aratasi changes\n\n## Unreleased\n\n## 1.1.0 (2027-01-05)\n"), log[:90])
    check("an empty list does not come out", "nothing is written" in refused(version.release, root))
    root = practice(LOG.replace("\n", "\r\n"))
    version.change("1.1.0", root)
    version.release(root, datetime.date(2027, 1, 5))
    log = version._read(root, version.CHANGELOG)
    check("Windows line ends stay", log.count("\n") == log.count("\r\n") == LOG.count("\n"))


def all_or_nothing():
    root = practice()
    before = everything(root)
    name = version.PLACES[2][0]
    real = version.open if hasattr(version, "open") else open

    def locked(path, mode="r", **named):
        if "w" in mode and str(path).endswith("winblender.rc"):
            raise PermissionError("in use")
        return real(path, mode, **named)
    version.open = locked
    try:
        why = refused(version.change, "1.1.0", root)
    finally:
        del version.open
    check("a file that cannot be written is named", name in why, why)
    check("and the others are as they were", everything(root) == before)


def told_apart():
    """The code in About and in reports."""
    path, real = brand._CODE, brand.bpy
    brand._CODE = os.path.join(common.out_folder(), "build_code.txt")

    def copy(program, scripts=None, name="aratasi.exe"):
        """What a copy says of itself whose program and scripts are of these states."""
        brand.bpy = types.SimpleNamespace(app=types.SimpleNamespace(build_hash=program, binary_path="/some/where/" + name))
        if os.path.exists(brand._CODE):
            os.remove(brand._CODE)
        if scripts is not None:
            with open(brand._CODE, "w", encoding="utf-8") as handle:
                handle.write(scripts)
        return brand.full_version()
    v = brand.VERSION
    try:
        for name, said, wanted in (
                ("a build names its state", copy(b"0b6d66d9341f"), v + ", build 0b6d66d9"),
                ("on other systems too", copy(b"0b6d66d9341f", name="Aratasi"), v + ", build 0b6d66d9"),
                ("newer scripts in it are told apart", copy(b"0b6d66d9341f", "feb01ede\n"), v + ", build feb01ede (program 0b6d66d9)"),
                ("the same scripts are not said twice", copy(b"feb01ede1234", "feb01ede\n"), v + ", build feb01ede"),
                ("so are scripts nobody has committed", copy(b"unknown", "feb01ede+\n"), v + ", build feb01ede+"),
                ("a build that does not know says nothing", copy(b"unknown"), v),
                ("the commit of another program is not ours", copy(b"5a2d7ded1748", name="blender.exe"), v),
                ("what is no code is not shown", copy(b"0b6d66d9341f", "\u00e4 long story \x00" * 9), v + ", build 0b6d66d9")):
            check(name, said == wanted, said)
        lines = []
        for program, scripts in ((b"0b6d66d9341f", "feb01ede"), (b"0b6d66d9341f", None), (b"unknown", None)):
            copy(program, scripts)
            lines.append(_about())
    finally:
        brand._CODE, brand.bpy = path, real
    check("About shows the version with the build", "aratasi {:s}, build feb01ede".format(v) in lines[0], lines[0][:4])
    check("and that of the program where it is another", any(line.startswith("Program of") and line.endswith("build 0b6d66d9") for line in lines[0]), lines[0][:4])
    check("which is not said twice", sum("0b6d66d9" in line for line in lines[1]) == 1, lines[1][:4])
    check("nor left open where it is not known", not any("build" in line for line in lines[2][:4]), lines[2][:4])


def _about():
    """The lines of the About window."""
    lines = []

    class Layout:
        def __getattr__(self, name):
            if name == "label":
                return lambda text="", **_named: lines.append(text)
            return lambda *_arguments, **_named: Layout()
    ui_splash._about(types.SimpleNamespace(layout=Layout()), None, None)
    return lines


def _of_source(name):
    """A part of the program as it is in the sources. The program these tests run in may have an older one."""
    path = os.path.join(version.ROOT, "scripts", "modules", "_bpy_internal", "system_info", name + ".py")
    spec = importlib.util.spec_from_file_location("aratasi_test_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def in_reports():
    text = io.StringIO()
    _of_source("text_generate_runtime").write(text)
    text = text.getvalue()
    check("the system report begins with aratasi's own version", "= aratasi {:s} System".format(brand.full_version()) in text[:400], text[:200])
    check("and still names the core", bpy.app.version_string in text)
    try:
        import gpu
        gpu.platform.renderer_get()
    except SystemError:
        print("no graphics here, so the address of a bug report is not made")
        return
    body = urllib.parse.parse_qs(urllib.parse.urlparse(_of_source("url_prefill_runtime").url_from_blender()).query)["body"][0]
    check("a bug report names it too", "**aratasi:** " + brand.full_version() in body and bpy.app.version_string in body, body)


for part in (in_the_sources, a_new_number, released, all_or_nothing, told_apart, in_reports):
    common.section(part)
common.finish()
