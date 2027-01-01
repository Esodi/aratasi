# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Real surfaces, skies and things from free libraries, found by the words of a request.

What there is stands in an index that comes with aratasi, so that searching needs no internet and tells nobody what is looked for. Some of the files
come with aratasi too. The others are fetched when they are used, after the person has said yes to that once, and are kept. Each file is compared
with the checksum the library names, or its size where it names none, before it is opened.

What Poly Haven and ambientCG give is in the public domain (CC0). The things of Amazon Berkeley Objects are under CC BY 4.0: for any use, but their maker
wants to be named beside the work. Such things carry their credit with them, and ``credits`` says what a scene has to name.
"""

import concurrent.futures
import hashlib
import io
import json
import math
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import bpy

from .. import hardware, sky, state
from .base import ToolError, find, one_line

SOURCES = {'polyhaven': "Poly Haven", 'ambientcg': "ambientCG", 'amazon': "Amazon Berkeley Objects"}
ABOUT = "Photographed surfaces, skies and things from Poly Haven and ambientCG, and furniture from Amazon Berkeley Objects, free for any use. aratasi tells you where a maker wants to be named. " \
    "Off: it asks the first time. They learn your internet address and what is fetched, nothing about your scene"
CREDITS = {'amazon': "3D models: Amazon.com, Amazon Berkeley Objects, CC BY 4.0 (creativecommons.org/licenses/by/4.0), changed"}
CREDIT = "aratasi_credit"  # On a thing: what has to be named.
_API = "https://api.polyhaven.com/files/"
_AMBIENT = "https://ambientcg.com/api/v3/assets?include=downloads&limit=1&id="
_AMAZON = "https://amazon-berkeley-objects.s3.amazonaws.com/3dmodels/original/"
_FROM = {"api.polyhaven.com", "dl.polyhaven.org", "dl.polyhaven.com", "ambientcg.com", "acg-download.struffelproductions.com", "amazon-berkeley-objects.s3.amazonaws.com"}
_AGENT = {"User-Agent": "aratasi"}  # They ask for the name of the program, and nothing else is told.
_MOST = 160_000_000  # Bytes of one thing.
_ENDINGS = {".jpg", ".jpeg", ".png", ".exr", ".hdr", ".gltf", ".glb", ".bin"}  # No .blend: such a file can bring scripts along.
_MAPS = (("Diffuse", "diff"), ("nor_gl", "nor_gl"), ("Rough", "rough"), ("Metal", "metal"))
_PARTS = {"Color": "diff", "NormalGL": "nor_gl", "Roughness": "rough", "Metalness": "metal", "Opacity": "opacity"}  # What is taken out of a package of ambientCG.
_KINDS = {'SURFACE': "surface", 'SKY': "sky", 'MODEL': "thing"}

# Words for the same, so that a couch finds a sofa.
_SAME = [group.split() for group in (
    "sofa couch settee", "armchair recliner", "wood wooden timber plank planks", "oak hardwood", "metal steel iron metallic", "rust rusty rusted corroded", "stone rock", "tile tiles tiled",
    "fabric cloth textile linen cotton upholstery", "leather hide", "rug carpet", "street road asphalt tarmac", "pavement sidewalk paving", "grass lawn meadow", "forest woods woodland",
    "sunset dusk evening", "sunrise dawn morning", "cloudy overcast", "night nighttime midnight", "lamp light lantern", "cupboard cabinet", "plaster stucco", "concrete cement", "dirt soil mud earth",
    "beach shore coast seaside", "city urban town", "house home", "workshop garage", "table desk", "plant shrub bush", "pot planter vase", "old aged antique vintage", "worn weathered scratched", "marble",
    "brick bricks brickwork", "roof roofing shingles", "wet damp puddles rain", "snow snowy winter", "sand sandy dune", "bark trunk", "studio photostudio", "kitchen", "bathroom", "wallpaper")]
_GROUPS = {word: group for group in _SAME for word in group}
_GROUPS.update({word: [word, *others.split()] for word, others in {  # What comes near it, where there is none of its own. Not the other way round.
    "chrome": "metal polished", "aluminium": "metal brushed", "aluminum": "metal brushed", "brass": "metal gold", "copper": "metal", "jeans": "denim", "velvet": "fabric", "silk": "fabric", "wool": "fabric knit",
    "suede": "leather", "parquet": "herringbone wood floor", "mahogany": "wood veneer", "walnut": "wood veneer", "teak": "wood veneer", "pine": "wood", "slate": "stone roof", "cobble": "cobblestone paving",
    "cobbled": "cobblestone paving", "persian": "rug", "puddle": "wet", "lawn": "grass", "car": "vehicle", "mug": "cup", "photographer": "studio"}.items()})
_COLORS = frozenset("black blue brown gray green grey orange pink purple red white yellow beige dark light bright".split())  # Can be dyed, so they say less.
_EMPTY = frozenset("a an and are as at be by can do for from give have i in into is it its like look looks make made me my new of on one or put real realistic really some that the their them there this to "
                   "up use want with would you your please create add build scene picture nice good beautiful big small large little".split())
_things, _files, _where = {}, {}, {}


class Thing:
    __slots__ = ("source", "key", "kind", "name", "named", "strong", "tags", "weak", "size", "liked", "file")

    def __init__(self, row):
        self.source, self.key, self.kind, self.name, strong, tags, weak, self.size, self.liked, *self.file = row  # file: bytes and checksum, where they are known.
        self.strong, self.tags, self.weak = (frozenset(map(_stem, text.split())) for text in (strong, tags, weak))
        self.named = frozenset(map(_stem, re.findall(r"[a-z]+", self.name.lower())))

    @property
    def id(self):
        return self.key


def _stem(word):
    word = word.lower()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("shes", "ches", "xes", "sses")):
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def things():
    """Everything there is, by its id."""
    if not _things:
        path = os.path.join(os.path.dirname(__file__), "..", "assets", "library", "index.json")
        try:
            with open(path, encoding="utf-8") as handle:
                for row in json.load(handle)["things"]:
                    thing = Thing(row)
                    _things[thing.id] = thing
        except (OSError, ValueError, KeyError) as ex:
            print("aratasi: the index of the library cannot be read:", ex)
    return _things


def _places():
    """Where each word stands: ``{word: {thing: how much it says there}}``."""
    if not _where:
        for thing in things().values():
            for words, much in ((thing.weak, 0.3), (thing.tags, 0.7), (thing.strong, 0.85), (thing.named, 1.0)):
                for word in words:
                    _where.setdefault(word, {})[thing] = much
    return _where


def _known(word, _often={}):
    """How many things are known by a word."""
    if word not in _often:
        _often[word] = sum(much > 0.5 for much in _places().get(word, {}).values())
    return _often[word]


def _rare(word):
    """How much a word says: one that is in every line says nothing."""
    return math.log(1 + len(things()) / (1 + _known(word))) * (0.4 if word in _COLORS else 1.0)


def search(query, kind=None, count=8):
    """The things that fit some words best: ``[(share of the words that fit, thing)]``."""
    asked = [word for word in dict.fromkeys(re.findall(r"[a-z]{2,}", query.lower())) if word not in _EMPTY]
    asked = [(_stem(word), [_stem(other) for other in _GROUPS.get(word, _GROUPS.get(_stem(word), ())) if _stem(other) != _stem(word)]) for word in asked]
    strange = [word for word, others in asked if not _known(word) and not any(map(_known, others))]
    asked = [(word, others) for word, others in asked if word not in strange]
    whole = sum(_rare(word) if _known(word) else max(_rare(o) for o in others if _known(o)) for word, others in asked)
    if not whole:
        return []
    whole += 3.0 * len(strange)  # What it has never heard of, it does not have.
    scores = {}
    for word, others in asked:
        best = {}
        for one, much in ((word, 1.0), *((other, 0.8) for other in others)):
            for thing, place in _places().get(one, {}).items():
                if (not kind or thing.kind == kind) and place * much > best.get(thing, 0.0):
                    best[thing] = place * much
        worth = _rare(word if _known(word) else next(o for o in others if _known(o)))
        for thing, much in best.items():
            scores[thing] = scores.get(thing, 0.0) + much * worth
    found = []
    for thing, points in scores.items():
        if points > 0.25 * whole:  # Of two that fit as well, rather the one that is here, or that wants nobody named.
            found.append((points / whole + 0.012 * math.log10(1 + thing.liked) + (0.05 if here(thing) else 0.0) - (0.04 if thing.source in CREDITS else 0.0), points / whole, thing))
    found.sort(key=lambda row: (-row[0], row[2].name))
    return [(fits, thing) for _order, fits, thing in found[:count]]


# -----------------------------------------------------------------------------
# Files

def _built_in(thing):
    return os.path.join(os.path.dirname(__file__), "..", "assets", "library", "files", thing.key)


def _kept(thing):
    return os.path.join(bpy.utils.user_resource('DATAFILES'), "aratasi_library", thing.key)


def _whole(folder):
    """What lies complete in ``folder``: ``{resolution: [paths]}``."""
    try:
        with open(os.path.join(folder, "files.json"), encoding="utf-8") as handle:
            known = json.load(handle)
        return {res: [os.path.join(folder, *name.split("/")) for name in names] for res, names in known.items()
                if all(os.path.isfile(os.path.join(folder, *name.split("/"))) for name in names)}
    except (OSError, ValueError, AttributeError):
        return {}


def here(thing):
    """The files of a thing that need not be fetched, by resolution."""
    return {**_whole(_built_in(thing)), **_whole(_kept(thing))}


def _ask(url, most):
    def ours(address):
        parts = urllib.parse.urlsplit(address)
        return parts.scheme == "https" and parts.hostname in _FROM
    if not ours(url):
        raise ToolError("the library named an address that is not its own")
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=_AGENT), timeout=30) as reply:
            if not ours(reply.url):
                raise ToolError("the library sent us to another address")
            data = reply.read(most + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as ex:
        raise ToolError("the library cannot be reached: {!s}. Work without it, or try again later".format(getattr(ex, "reason", ex))) from None
    if len(data) > most:
        raise ToolError("the file is larger than the library said")
    return data


def _listed(thing):
    if thing.key not in _files:
        if thing.source == 'ambientcg':
            found = [a for a in json.loads(_ask(_AMBIENT + urllib.parse.quote(thing.key), 4_000_000))["assets"] if a["id"] == thing.key]
            if not found:
                raise ToolError("{:s} is not in the library any more".format(thing.name))
            _files[thing.key] = found[0]
        else:
            _files[thing.key] = json.loads(_ask(_API + urllib.parse.quote(thing.key), 4_000_000))
    return _files[thing.key]


def _sum(data, like):
    """The checksum of some data in the way ``like`` was made: the MD5 of it all, or, with a dash, that of the MD5s of its parts of 8 MB each, as Amazon's storage does."""
    def md5(part):
        return hashlib.md5(part, usedforsecurity=False)
    if "-" not in like:
        return md5(data).hexdigest()
    part = 8 * 2 ** 20
    starts = range(0, len(data), part)
    return "{:s}-{:d}".format(md5(b"".join(md5(data[at:at + part]).digest() for at in starts)).hexdigest(), len(starts))


def _wanted(thing, res):
    """What has to be fetched: ``(resolution, {name in the folder: (address, bytes, md5)})``."""
    if thing.source == 'amazon':  # One file, as fine as it is.
        if not re.fullmatch(r"[A-Z0-9]{10}", thing.key):
            raise ToolError("the library named a file that aratasi does not take")
        return "4k", {thing.key + ".glb": ("{:s}{:s}/{:s}.glb".format(_AMAZON, thing.key[-1], thing.key), *thing.file)}
    known, order = _listed(thing), {"1k": 1, "2k": 2, "4k": 4, "8k": 8}

    def nearest(there):
        fine = [r for r in there if r in order]
        if not fine:
            raise ToolError("the library has no files of a usable size for {:s}".format(thing.name))
        return min(fine, key=lambda r: abs(math.log2(order[r] / order[res])))

    def one(entry):
        return entry["url"], int(entry["size"]), str(entry["md5"])
    found = {}
    if thing.kind == 'SKY':
        res = nearest(known["hdri"])
        found[thing.key + "_" + res + ".hdr"] = one(known["hdri"][res]["hdr"])
    elif thing.kind == 'SURFACE':
        # Cloth that comes in several colours has col_1, col_2 or coll1 instead. The first one is taken; color can dye it.
        colors = sorted(name for name in known if re.fullmatch(r"(?i)col(l|or|our)?[_ ]?\d*", name))
        first = "Diffuse" if "Diffuse" in known or not colors else colors[0]
        if first not in known:
            raise ToolError("the library has no colour for {:s}".format(thing.name))
        res = nearest(known[first])
        for name, short in _MAPS:
            entry = known.get(first if name == "Diffuse" else name, {}).get(res, {})
            entry = entry.get("jpg") or entry.get("png")
            if entry:
                found["{:s}_{:s}_{:s}{:s}".format(thing.key, short, res, os.path.splitext(entry["url"])[1])] = one(entry)
    else:
        res = nearest(known["gltf"])
        entry = known["gltf"][res]["gltf"]
        found[res + "/" + os.path.basename(urllib.parse.urlsplit(entry["url"]).path)] = one(entry)
        for name, part in (entry.get("include") or {}).items():
            found[res + "/" + name] = one(part)
    for name, (_url, size, _md5) in found.items():
        parts = name.split("/")
        if os.path.splitext(name)[1].lower() not in _ENDINGS or any(part in {"", ".", ".."} or re.search(r'[\\:*?"<>|]', part) for part in parts) or size > _MOST:
            raise ToolError("the library named a file that aratasi does not take")
    if sum(size for _url, size, _md5 in found.values()) > _MOST:
        raise ToolError("{:s} is too large to be fetched".format(thing.name))
    return res, found


def _unpacked(thing, res):
    """The files of a package of ambientCG: ``(resolution, {name in the folder: bytes}, bytes fetched)``. Only pictures that are known are taken out of it."""
    order = {"1K": 1, "2K": 2, "4K": 4, "8K": 8}
    ending = "-JPG" if thing.kind == 'SURFACE' else ""
    offered = {d["attributes"][:2]: d for d in _listed(thing)["downloads"] if d["extension"] == "zip" and d["attributes"][:2] in order and d["attributes"][2:] == ending and int(d["size"]) <= _MOST}
    if not offered:
        raise ToolError("the library has no files of a usable size for {:s}".format(thing.name))
    best = min(offered, key=lambda r: abs(math.log2(order[r] / int(res[0]))))
    size = int(offered[best]["size"])
    data = _ask(offered[best]["url"], size)
    if len(data) != size:
        raise ToolError("{:s} did not arrive whole".format(thing.name))
    found = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            for info in package.infolist():
                part = re.fullmatch(re.escape(thing.key) + r"_[0-9]K(?:-JPG_([A-Za-z]+)\.jpg|(?:[-_]HDR|_TONEMAPPED)?\.(exr|hdr))", info.filename)
                if part is None or info.file_size > _MOST or part.group(1) and part.group(1) not in _PARTS or bool(part.group(2)) != (thing.kind == 'SKY'):
                    continue
                name = "{:s}_{:s}_{:s}.jpg".format(thing.key, _PARTS[part.group(1)], best.lower()) if part.group(1) else "{:s}_{:s}.{:s}".format(thing.key, best.lower(), part.group(2))
                found[name] = package.read(info)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as ex:
        raise ToolError("{:s} did not arrive whole".format(thing.name)) from ex
    if not found or thing.kind == 'SURFACE' and not any("_diff_" in name for name in found):
        raise ToolError("there is nothing usable in the package of {:s}".format(thing.name))
    return best.lower(), found, size


def _fetch(thing, res):
    """Get a thing from its library. Nothing of it is used before all of it is there and is what the library says it is."""
    folder, unpacked, fetched = _kept(thing), {}, 0
    if thing.source == 'ambientcg':
        res, unpacked, fetched = _unpacked(thing, res)
        wanted = dict.fromkeys(unpacked, (None, 0, None))
    else:
        res, wanted = _wanted(thing, res)

    def get(row):
        name, (url, size, md5) = row
        data = unpacked[name] if name in unpacked else _ask(url, size)
        if name not in unpacked and (len(data) != size or _sum(data, md5) != md5):
            raise ToolError("{:s} did not arrive whole".format(name))
        target = os.path.join(folder, *name.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target + ".part", "wb") as handle:
            handle.write(data)
        os.replace(target + ".part", target)
    try:
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(get, wanted.items()))
        known = {}
        try:
            with open(os.path.join(folder, "files.json"), encoding="utf-8") as handle:
                known = json.load(handle)
        except (OSError, ValueError):
            pass
        known[res] = list(wanted)
        with open(os.path.join(folder, "files.json"), "w", encoding="utf-8") as handle:
            json.dump(known, handle)
    except OSError as ex:
        raise ToolError("the files cannot be kept: {:s}".format(ex.strerror or str(ex))) from None
    return res, [os.path.join(folder, *name.split("/")) for name in wanted], fetched or sum(size for _url, size, _md5 in wanted.values())


def asks(args):
    """Whether using this means going online for the first time, which is the person's to decide."""
    thing = things().get(str((args or {}).get("id", "")))
    return thing is not None and not here(thing) and not state.data["assistant_library"]


def question(args):
    thing = things()[str(args["id"])]
    *first, last = SOURCES.values()
    return "Fetch {:s} from the free library {:s}. After this yes it may fetch what it needs from {:s} and {:s} without asking again, mostly a few megabytes for each thing. " \
        "They learn your internet address and what is fetched, nothing about your scene".format(one_line(thing.name), SOURCES[thing.source], ", ".join(first), last)


def credits():
    """What has to be named beside a picture or film of this scene, one line for each maker."""
    return sorted({str(obj[CREDIT]) for obj in bpy.context.scene.objects if CREDIT in obj and not obj.hide_render})


def _files_of(thing, res):
    there = here(thing)
    if res in there or there and not (state.data["assistant_library"] and bpy.app.online_access):
        best = res if res in there else max(there, key=lambda r: int(r[:-1]))
        return best, there[best], ""
    if not bpy.app.online_access:
        raise ToolError("{:s} has to be fetched, and the person has not allowed aratasi to go online. Use something that find_in_library marks as here".format(thing.name))
    res, paths, size = _fetch(thing, res)
    return res, paths, ", fetched {:.1f} MB from {:s}".format(size / 1e6, SOURCES[thing.source])


# -----------------------------------------------------------------------------
# The tools

def describe(args):
    """What using a thing is called in the transcript."""
    thing = things().get(str(args.get("id", "")))
    name = one_line(thing.name if thing else str(args.get("id", "something")))[:60]
    return "Taking {:s} from the library".format(name) + (" for" if args.get("names") else "")


def find_in_library(args):
    """The tool ``find_in_library``."""
    query, kind = str(args["words"]), args.get("kind")
    found = search(query, kind, int(min(max(args.get("count", 8), 1), 20)))
    if not found:
        return "nothing in the library fits {!r}. Try the plain name of the material, place or thing".format(one_line(query)[:80])
    lines = []
    for fits, thing in found:
        size = ""
        if thing.size and thing.kind == 'SURFACE':
            size = ", {:.3g} m wide".format(thing.size[0])
        elif thing.size:
            size = ", {:s} m".format(" by ".join("{:.3g}".format(v) for v in thing.size))
        about = sorted(thing.strong | thing.tags)
        lines.append("- {:s} ({:s} {:s}{:s}): fits {:.0f} %; {:s}{:s}".format(
            thing.id, _KINDS[thing.kind], one_line(thing.name), size, 100 * fits, " ".join(about[:14]), "; here" if here(thing) else ""))
    return "from free libraries, the best first; use one with use_from_library:\n" + "\n".join(lines)


def use_from_library(args):
    """The tool ``use_from_library``."""
    thing = things().get(str(args["id"]))
    if thing is None:
        near = [other.id for _fits, other in search(str(args["id"]).replace("_", " "), None, 4)]
        raise ToolError("the library has no {!r}{:s}".format(one_line(str(args["id"]))[:60], ". Did you mean " + ", ".join(near) if near else ". Look with find_in_library"))
    if state.data["assistant_library"] is False and not here(thing):
        state.put("assistant_library", True)  # It was asked for this call, see asks().
    return {'SURFACE': _surface, 'SKY': _sky, 'MODEL': _model}[thing.kind](thing, args)


def _surface(thing, args):
    from . import dressing, realism
    if not args.get("names"):
        raise ToolError("names says which things get this surface")
    objects = [find(name) for name in args["names"]]
    wide = args.get("size") or (thing.size[0] if thing.size else 1.0)
    near = max(realism.dots_in_a_metre(obj, max(obj.dimensions)) for obj in objects)
    need = 0.7 * near * wide
    res = "1k" if need <= 1100 else "2k" if need <= 2200 or hardware.profile_name() == "LIGHT" else "4k"
    res, paths, said = _files_of(thing, res)
    given = {key: args[key] for key in ("names", "turn", "relief") if key in args}
    text = dressing.use_textures({**given, "size": wide}, paths=paths, title=thing.name, tint=args.get("color"))
    return "{:s}. Its real width was used{:s}".format(text, said) if not args.get("size") else text + said


def _sky(thing, args):
    scene = bpy.context.scene
    fine = "4k" if scene.camera is not None and hardware.profile_name() != "LIGHT" and args.get("seen", True) else "2k"
    res, paths, said = _files_of(thing, fine)
    strength = float(args.get("strength", 1.0))
    if not 0 <= strength <= 100:
        raise ToolError("strength is 1 for the light as it was, 0.5 for half of it")
    sky.from_picture(scene, paths[0], thing.name, turn=float(args.get("turn", 0.0)), strength=strength, seen=bool(args.get("seen", True)))
    return "the scene is lit by {:s} ({:s}){:s}. {:s}. Lamps that were there stay: take them away if they fight with it".format(
        one_line(thing.name), res, said, "It is seen as the background too" if args.get("seen", True) else "It gives light and reflections, but the background stays plain")


def _model(thing, args):
    from .. import project
    need = "2k" if thing.size and max(thing.size) > 0.5 and hardware.profile_name() != "LIGHT" else "1k"
    res, paths, said = _files_of(thing, need)
    path = next(p for p in paths if p.lower().endswith((".gltf", ".glb")))
    before, pictures = set(bpy.data.objects), set(bpy.data.images)
    try:
        project.bring(path)
    except RuntimeError as ex:
        raise ToolError("it could not be brought in: " + one_line(str(ex))[:200]) from None
    bpy.context.view_layer.update()
    new = [obj for obj in bpy.data.objects if obj not in before]
    tops = [obj for obj in new if obj.parent not in new]
    if not new:
        raise ToolError("there was nothing in the file of {:s}".format(thing.name))
    from mathutils import Matrix, Vector
    corners = [obj.matrix_world @ Vector(c) for obj in new if obj.type == 'MESH' for c in obj.bound_box]
    low, high = (Vector(f(c[i] for c in corners) for i in range(3)) for f in (min, max))
    foot = Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))
    move = Matrix.Translation(Vector(args.get("location", (0, 0, 0)))) @ Matrix.Rotation(math.radians(float(args.get("turn", 0.0))), 4, 'Z') @ \
        Matrix.Scale(float(args.get("scale", 1.0)), 4) @ Matrix.Translation(-foot)
    for obj in tops:
        obj.matrix_world = move @ obj.matrix_world
    title = str(args.get("name") or thing.name)
    meshes = [obj for obj in new if obj.type == 'MESH']
    _smaller([image for image in bpy.data.images if image not in pictures], {"1k": 1024, "2k": 2048}[need], title)
    if thing.source in CREDITS:
        for obj in meshes:
            obj[CREDIT] = CREDITS[thing.source]
        said += ". Tell the person that wherever they show the work they have to name: \u201c{:s}\u201d. aratasi reminds them when a picture or film is ready".format(CREDITS[thing.source])
    for obj in meshes:
        obj.name = title if len(meshes) == 1 else "{:s} {:s}".format(title, re.sub(r"[_.]+", " ", obj.name).strip()[:30])
    bpy.context.view_layer.update()
    size = (high - low) * float(args.get("scale", 1.0))
    return "brought in {:s}: {:s}; {:.3g} by {:.3g} by {:.3g} m, its foot at {!s}, its front towards -Y before turning. Tell the person that it comes from the free library {:s}{:s}".format(
        one_line(thing.name), ", ".join(one_line(obj.name) for obj in meshes[:12]), *size, [round(float(v), 4) for v in args.get("location", (0, 0, 0))], SOURCES[thing.source], said)


def _furniture(_words=set()):
    """The words for things of which there are many to choose from."""
    if not _words:
        _words.update(map(_stem, ("chair", "armchair", "sofa", "couch", "stool", "ottoman", "bench", "table", "desk", "nightstand", "bed", "headboard", "cabinet", "shelf", "bookcase", "dresser",
                                  "lamp", "chandelier", "pendant", "rug", "carpet", "pillow", "cushion", "mirror", "planter", "vase", "fan", "ladder", "clock", "mattress", "cart", "tray", "heater")))
    return _words


def _smaller(images, most, title):
    """Pictures no finer than they are needed: three of 4096 dots for a lamp fill the memory of a small graphics card soon."""
    for image in images:
        if image.size[0] < 2 or image.size[1] < 2:
            continue
        much = most / max(image.size)
        if much < 1:
            image.scale(max(round(image.size[0] * much), 1), max(round(image.size[1] * much), 1))
            image.pack()
        if re.fullmatch(r"(Image|Normal|texture)_.*", image.name):
            image.name = "{:s} picture".format(title[:50])


def note(request):
    """What the library has for a request, to go along with it, or an empty text."""
    lines = []
    for kind, words in (('SURFACE', "surfaces"), ('MODEL', "ready things"), ('SKY', "skies and rooms to light by")):
        if kind == 'SURFACE':  # Each word may be a material of its own.
            found = []
            for word in dict.fromkeys(re.findall(r"[a-z]{3,}", request.lower())):
                same = {_stem(word), *(_stem(other) for other in _GROUPS.get(word, _GROUPS.get(_stem(word), ())))}
                found += [thing for _fits, thing in search(word, kind, 3) if same & thing.named and thing not in found]
            found = found[:9]
        elif kind == 'MODEL':  # Each thing that is spoken of, with the words before it: a leather sofa, a round coffee table.
            spoken, found = re.findall(r"[a-z]+|[.,;:]", request.lower()), []
            for place, word in enumerate(spoken):
                same = {_stem(word), *(_stem(other) for other in _GROUPS.get(word, _GROUPS.get(_stem(word), ())))}
                if not word.isalpha() or not same & _furniture():
                    continue
                before = []
                for other in reversed(spoken[max(place - 3, 0):place]):
                    if other in _EMPTY or not other.isalpha():
                        break
                    before.insert(0, other)
                found += [thing for _fits, thing in search(" ".join((*before, word)), kind, 2) if same & (thing.named | thing.strong) and thing not in found]
            found = (found or [thing for fits, thing in search(request, kind, 5) if fits >= 0.45])[:8]
        else:
            found = [thing for fits, thing in search(request, kind, 5) if fits >= 0.45]
        if found:
            lines.append("{:s}: {:s}".format(words, ", ".join("{:s}{:s}{:s}".format(
                thing.id, " = " + one_line(thing.name) if thing.source == 'amazon' else "", " (here)" if here(thing) else "") for thing in found)))
    if not lines:
        return ""
    return "(The free library may help with this. {:s}. Look for more with find_in_library, by the material or thing you need; use one with use_from_library. A photographed surface looks more " \
        "real than one made of nodes. A ready thing is for what stands around, or if the person only needs one; what they ask you to make, make.)".format("; ".join(lines))
