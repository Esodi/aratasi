# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Make the index of the free library that comes with aratasi.

    python library_index.py [FOLDER]

It asks Poly Haven (CC0; its API is free for any use and wants to be named where its things are shown), ambientCG (CC0; may be searched and downloaded
by programs) and Amazon Berkeley Objects (CC BY 4.0; furniture, lamps and rugs at their real size, by Amazon.com, who want to be named) what there is, and
writes one line for each thing: what it is called, what it is, the words it can be found by and how large it is. FOLDER may hold answers fetched before,
as textures.json, hdris.json, models.json, ambientcg_material.json, ambientcg_hdri.json, 3dmodels.csv.gz and listings_0.json.gz to listings_f.json.gz.
No picture is taken along.
"""

import csv
import gzip
import io
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts", "startup", "ui_aratasi", "assets", "library", "index.json")
KINDS = (("textures", 'SURFACE'), ("hdris", 'SKY'), ("models", 'MODEL'))
_EMPTY = set("a an and are as at by for free from in into is it its of on or that the this to with your you ideal perfect great use used texture textures pbr hdri hdr model "
             "seamless scenes scene 3d 2k 4k 8k 16k 24k cc0 download high quality realistic".split())


def answer(folder, name):
    path = os.path.join(folder, name + ".json") if folder else ""
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    request = urllib.request.Request("https://api.polyhaven.com/assets?type=" + name, headers={"User-Agent": "aratasi"})
    with urllib.request.urlopen(request, timeout=60) as reply:
        return json.load(reply)


def ambient(folder, kind):
    """All pages of ambientCG's list of one kind. One person runs it, so they are asked for slowly."""
    path = os.path.join(folder, "ambientcg_" + kind + ".json") if folder else ""
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    rows, total = [], 1
    while len(rows) < total:
        url = "https://ambientcg.com/api/v3/assets?type={:s}&limit=250&offset={:d}&sort=popular&include=tags,title,dimensions,downloads".format(kind, len(rows))
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "aratasi"}), timeout=60) as reply:
            page = json.load(reply)
        total = page["totalResults"] if page["assets"] else 0
        rows += page["assets"]
        time.sleep(1.0)
    return rows


_ABO = "https://amazon-berkeley-objects.s3.amazonaws.com/"
# Pictures for walls are left out, because they may be the work of others; so are covers and small electric parts, which nobody looks for.
_NOT = {"WALL_ART", "FURNITURE_COVER", "FLAT_SCREEN_DISPLAY_MOUNT", "MULTIPORT_HUB", "ELECTRONIC_CABLE", "COMPUTER_ADD_ON", "CE_ACCESSORY", "MOUSE_PAD", "PORTABLE_ELECTRONIC_DEVICE_COVER",
        "PORTABLE_ELECTRONIC_DEVICE_MOUNT", "CELLULAR_PHONE_CASE", "ELECTRONIC_ADAPTER", "BATTERY", "CONSUMER_ELECTRONICS", "ACCESSORY_OR_PART_OR_SUPPLY", "BISS", "AUTO_ACCESSORY",
        "PROFESSIONAL_HEALTHCARE", "BUILDING_MATERIAL", "PAPER_PRODUCT", "INSTRUMENT_PARTS_AND_ACCESSORIES", "JANITORIAL_SUPPLY"}
_ART = re.compile(r"(?i)\b(wall art|art print|canvas|poster|print|painting|photograph|cover|slipcover|bracket|mount|cable)\b")
_BRANDS = re.compile(r"(?i)\b(amazon ?brand|amazon ?basics|amazon|rivet|stone ?& ?beam|ravenna home|movian|alkove|umi|solimo|pinzon|find|strathwood|ravenna|infinitely home|now house by jonathan adler|"
                     r"jonathan adler|the drop|whole foods market|365)\b")
_MEASURE = re.compile(r"(?i)\b\d+[\d.,/' ]*(?:-| )?(?:\"|''|'|inch(?:es)?|in\b|cm|mm|foot|feet|ft|w\b|h\b|d\b|l\b|pack|piece|set)[^,;]*|\b(?:set|pack) of \d+|\bbulbs? included\b|\bincluded\b")


def _of(folder, name, url):
    path = os.path.join(folder, name) if folder else ""
    if path and os.path.exists(path):
        with open(path, "rb") as handle:
            return handle.read()
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "aratasi"}), timeout=120) as reply:
        return reply.read()


def _stored():
    """How large each model is and its checksum, as the storage names them: ``{id: (bytes, etag)}``."""
    found, more = {}, ""
    while more is not None:
        query = {"list-type": "2", "prefix": "3dmodels/original/", **({"continuation-token": more} if more else {})}
        tree = xml.etree.ElementTree.fromstring(_of("", "", _ABO + "?" + urllib.parse.urlencode(query)))
        space = tree.tag[:tree.tag.index("}") + 1]
        for row in tree.findall(space + "Contents"):
            key, size, etag = (row.find(space + name).text for name in ("Key", "Size", "ETag"))
            if key.endswith(".glb"):
                found[os.path.basename(key)[:-4]] = (int(size), etag.strip('"'))
        more = getattr(tree.find(space + "NextContinuationToken"), "text", None)
    return found


def plain(text):
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def amazon(folder):
    """Things from Amazon Berkeley Objects, under names without the brand and the measures."""
    models = {row["3dmodel_id"]: row for row in csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(_of(folder, "3dmodels.csv.gz", _ABO + "3dmodels/metadata/3dmodels.csv.gz"))), "utf-8"))}
    stored, rows = _stored(), {}

    def english(about, field):
        return next((str(entry["value"]) for entry in about.get(field) or () if str(entry.get("language_tag", "")).startswith("en")), "")
    for digit in "0123456789abcdef":
        name = "listings_{:s}.json.gz".format(digit)
        for line in gzip.decompress(_of(folder, name, _ABO + "listings/metadata/" + name)).splitlines():
            about = json.loads(line)
            key = about.get("3dmodel_id")
            title, family = english(about, "item_name"), about["product_type"][0]["value"]
            if key not in models or key not in stored or key in rows or not title or family in _NOT or _ART.search(title):
                continue
            model = models[key]
            wide, high, deep = (round(float(model["extent_" + axis]), 3) for axis in "xyz")  # The file has y upwards.
            if stored[key][0] > 64_000_000 or int(model["faces"]) > 200_000 or not 0.03 < max(wide, high, deep) < 6 or english(about, "brand") and len(english(about, "brand")) > 60:
                continue
            title = plain(title)
            for brand in (english(about, "brand"), english(about, "model_name")):
                title = re.sub(r"(?i)\b" + re.escape(brand) + r"\b", " ", title) if len(brand) > 2 and not set(words(brand)) & _THINGS else title
            title = _MEASURE.sub(" ", _BRANDS.sub(" ", title))
            parts = [re.sub(r"\s+", " ", part).strip(" -.&/()'\"") for part in re.split(r"[,;]| - ", title)]
            parts = [part for part in parts if len(words(part)) > 0]
            if not parts:
                continue
            shown = re.sub(r"\(([^)]*)$", r"\1", parts[0])
            shown = shown if len(shown) <= 60 else shown[:60].rsplit(" ", 1)[0]
            what = "" if family in {"HOME", "HOME_FURNITURE_AND_DECOR", "FURNITURE", "OUTDOOR_LIVING", "OFFICE_PRODUCTS", "SPORTING_GOODS"} else family.replace("_SEATING", "").replace("_", " ").title()
            if what and len(words(shown)) == 1 and what.lower() not in shown.lower():  # Only the name of a model.
                shown += " " + what
            color = plain(english(about, "color")).split(",")[0].strip()
            if color and len(color) < 24 and not set(words(color)) <= set(words(shown)) and color.lower() not in {"multi", "multicolor"}:
                shown += ", " + color
            strong = words(shown) + words(family.replace("_", " ") if family not in {"HOME", "HOME_FURNITURE_AND_DECOR"} else "")
            path = [w for node in about.get("node", ()) for part in plain(str(node.get("node_name", ""))).split("/")[2:][-2:] if str(node.get("node_name", "")).startswith("/Categories/")
                    for w in words(part)]
            material = [w for w in words(english(about, "material")) if w not in {"stone", "beam", "steel"} or w in words(title)]
            tags = [w for w in dict.fromkeys(path + material + words(" ".join(parts[1:]))) if w not in strong][:14]
            rows[key] = ["amazon", key, 'MODEL', shown, " ".join(dict.fromkeys(strong)), " ".join(tags), "", [wide, deep, high], 0, *stored[key]]
    return [rows[key] for key in sorted(rows)]


_THINGS = set("chair sofa table lamp light rug wood home furniture house".split())

# How wide such a picture usually is in metres, where the library does not say.
_WIDE = {"Fabric": 0.4, "Leather": 0.5, "Carpet": 1.0, "Wicker": 0.4, "Wood": 1.0, "WoodFloor": 2.0, "Planks": 2.0, "WoodSiding": 2.0, "PaintedWood": 1.5, "Marble": 1.5, "Granite": 1.0, "Onyx": 1.5,
         "Travertine": 1.5, "Terrazzo": 1.0, "Metal": 1.0, "MetalPlates": 2.0, "PaintedMetal": 1.5, "Rust": 1.0, "CorrugatedSteel": 2.0, "Bricks": 2.0, "PavingStones": 2.0, "Tiles": 1.5, "Ground": 2.0,
         "Rock": 2.0, "Gravel": 1.5, "Asphalt": 2.5, "Road": 4.0, "Concrete": 2.0, "Facade": 10.0, "RoofingTiles": 2.5, "Bark": 1.0, "Grass": 1.5, "Snow": 2.0, "Paper": 0.3, "Cardboard": 0.5, "Cork": 0.5,
         "Chainmail": 0.2, "Plastic": 0.5, "Rubber": 0.5, "Pizza": 0.35, "Net": 0.3}
_SKIP = {"SurfaceImperfections", "Fingerprints", "Smear", "Scratches", "Footsteps", "Sign", "ChristmasTreeOrnament", "TactilePaving"}  # Laid over others, or no surface.


def words(text):
    return [w for w in re.findall(r"[a-z]{2,}", text.lower()) if w not in _EMPTY]


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else ""
    rows = []
    for name, kind in KINDS:
        for key, about in sorted(answer(folder, name).items()):
            strong = words(about.get("name", key)) + words(str(about.get("category", "")).replace("/", " "))
            attributes = [str(v) for value in (about.get("attributes") or {}).values() for v in (value if isinstance(value, list) else [value]) if isinstance(v, str)]
            tags = [w for part in (*about.get("categories", ()), *about.get("tags", ()), *attributes) if not str(part).startswith("collection") for w in words(str(part).replace("_", " "))]
            weak = words(about.get("description") or "")
            tags = [w for w in dict.fromkeys(tags) if w not in strong]
            weak = [w for w in dict.fromkeys(weak) if w not in strong and w not in tags]
            size = [round(v / 1000, 4) for v in about.get("dimensions") or ()]
            rows.append(["polyhaven", key, kind, about.get("name", key), " ".join(dict.fromkeys(strong)), " ".join(tags), " ".join(weak), size, int(about.get("download_count", 0))])
    for name, kind in (("material", 'SURFACE'), ("hdri", 'SKY')):
        found = ambient(folder, name)
        for place, about in enumerate(found):
            family = re.match(r"[A-Za-z]+", about["id"]).group()
            if family in _SKIP or not about.get("downloads"):
                continue
            own = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", family)
            strong = [w for w in words(own) if w != "environment"]
            tags = [w for tag in about.get("tags", ()) if not re.search(r"\d", tag) for w in words(tag) if w not in strong and w not in {"environment", family.lower()}]
            wide = about["dimensions"]["width"] / 100 or _WIDE.get(family, 1.5)
            size = [round(wide, 3), round((about["dimensions"]["height"] / 100) or wide, 3)] if kind == 'SURFACE' else []
            # The list is in order of popularity, and there are no numbers.
            rows.append(["ambientcg", about["id"], kind, about["title"], " ".join(dict.fromkeys(strong)), " ".join(dict.fromkeys(tags)), "", size, int(200000 / (1 + place) ** 0.6)])
    rows += amazon(folder)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write('{"version": 1, "things": [\n' + ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows) + "\n]}\n")
    print(len(rows), "things,", os.path.getsize(OUT) // 1024, "KB")


main()
