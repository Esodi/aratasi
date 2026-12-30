# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Make the index of the free library that comes with aratasi.

    python library_index.py [FOLDER]

It asks Poly Haven (CC0; its API is free for any use and wants to be named where its things are shown) and ambientCG (CC0; may be searched and downloaded
by programs) what there is, and writes one line for each thing: what it is called, what it is, the words it can be found by and how large it is. FOLDER may
hold answers fetched before, as textures.json, hdris.json, models.json, ambientcg_material.json and ambientcg_hdri.json. No picture is taken along.
"""

import json
import os
import re
import sys
import time
import urllib.request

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
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as handle:
        handle.write('{"version": 1, "things": [\n' + ",\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in rows) + "\n]}\n")
    print(len(rows), "things,", os.path.getsize(OUT) // 1024, "KB")


main()
