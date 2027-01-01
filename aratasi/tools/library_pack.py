# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The surfaces and skies that come with aratasi, so that photographed materials are there without the internet.

    python library_pack.py pin               write down where each file is and its checksum, in library_pack.json
    python library_pack.py fetch FOLDER      get them into FOLDER, which is scripts/startup/ui_aratasi/assets/library/files of a finished build

They are kept out of the source code and fetched when the installers are packed. What is fetched is exactly what was pinned: a file that has changed since stops it.
All of it is from Poly Haven and in the public domain (CC0). Plain Python, nothing else is needed.
"""

import concurrent.futures
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

PINNED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "library_pack.json")
RES = "1k"  # Enough for what is not looked at from very near. Finer ones can be fetched by aratasi itself.
SURFACES = """
wood_table_001 wood_table_worn weathered_brown_planks wood_floor wood_cabinet_worn_long rough_wood laminate_floor_02 herringbone_parquet oak_veneer_01 dark_wood rosewood_veneer1
walnut_veneer_02 wood_peeling_paint_weathered red_brick red_brick_03 medieval_blocks_03 castle_brick_02_red rock_face_03 rock_boulder_dry concrete_floor_worn_001 concrete_floor_02
beige_wall_001 painted_plaster_wall white_plaster_02 cracked_concrete_wall grey_plaster marble_01 floor_tiles_06 granite_tile stone_tiles_02 large_floor_tiles_02 terrazzo_tiles
metal_plate green_metal_rust rust_coarse_01 rusty_metal_02 blue_metal_plate fabric_pattern_07 fabric_pattern_05 denim_fabric velour_velvet cotton_jersey curly_teddy_natural dirty_carpet
leather_red_02 brown_leather leather_white fabric_leather_02 leafy_grass sparse_grass brown_mud_leaves_01 forrest_ground_01 forest_leaves_02 brown_mud_dry sand_01 gravelly_sand
ganges_river_pebbles snow_02 asphalt_02 cobblestone_floor_04 pavement_02 roof_09 roof_slates_03 clay_roof_tiles_02 bark_brown_02 bark_willow
""".split()
SKIES = """
brown_photostudio_02 studio_small_09 studio_small_08 kloofendal_48d_partly_cloudy_puresky overcast_soil_puresky belfast_sunset_puresky venice_sunset spruit_sunrise meadow_2 je_gray_02
wide_street_01 cayley_interior dikhololo_night sunny_vondelpark
""".split()
_MAPS = (("Diffuse", "diff"), ("nor_gl", "nor_gl"), ("Rough", "rough"), ("Metal", "metal"))  # As in assistant/library.py.
_FROM = {"api.polyhaven.com", "dl.polyhaven.org", "dl.polyhaven.com"}


def _get(url, tries=4):
    for left in range(tries - 1, -1, -1):
        try:
            if urllib.parse.urlsplit(url).scheme != "https" or urllib.parse.urlsplit(url).hostname not in _FROM:
                raise SystemExit("not an address of the library: " + url)
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "aratasi"}), timeout=60) as reply:
                return reply.read()
        except OSError:
            if not left:
                raise
            time.sleep(3 * (tries - left))


def pin():
    found = {}
    for key in SURFACES + SKIES:
        known, files = json.loads(_get("https://api.polyhaven.com/files/" + key)), {}
        if key in SKIES:
            files["{:s}_{:s}.hdr".format(key, RES)] = known["hdri"][RES]["hdr"]
        else:
            colors = sorted(name for name in known if re.fullmatch(r"(?i)col(l|or|our)?[_ ]?\d*", name))  # As in assistant/library.py.
            for name, short in _MAPS:
                entry = known.get(colors[0] if name == "Diffuse" and name not in known and colors else name, {}).get(RES, {})
                entry = entry.get("jpg") or entry.get("png")
                if entry:
                    files["{:s}_{:s}_{:s}{:s}".format(key, short, RES, os.path.splitext(entry["url"])[1])] = entry
        found[key] = {name: [entry["url"], entry["size"], entry["md5"]] for name, entry in files.items()}
        if not found[key]:
            raise SystemExit("nothing usable for " + key)
        time.sleep(0.1)
    with open(PINNED, "w", encoding="utf-8", newline="\n") as handle:
        handle.write("{\n" + ",\n".join(" {:s}: {:s}".format(json.dumps(key), json.dumps(files)) for key, files in found.items()) + "\n}\n")
    total = sum(size for files in found.values() for _url, size, _md5 in files.values())
    print("{:d} things, {:d} files, {:.1f} MB".format(len(found), sum(map(len, found.values())), total / 1e6))


def fetch(folder):
    with open(PINNED, encoding="utf-8") as handle:
        pinned = json.load(handle)

    def whole(path, size, md5):
        if not os.path.isfile(path) or os.path.getsize(path) != size:
            return False
        with open(path, "rb") as handle:
            return hashlib.md5(handle.read(), usedforsecurity=False).hexdigest() == md5

    def one(row):
        key, name, (url, size, md5) = row
        path = os.path.join(folder, key, name)
        if whole(path, size, md5):
            return 0
        data = _get(url)
        if len(data) != size or hashlib.md5(data, usedforsecurity=False).hexdigest() != md5:
            raise SystemExit("{:s} is not what was pinned".format(name))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        return size
    rows = [(key, name, entry) for key, files in pinned.items() for name, entry in files.items()]
    with concurrent.futures.ThreadPoolExecutor(6) as pool:
        got = sum(pool.map(one, rows))
    for key, files in pinned.items():
        with open(os.path.join(folder, key, "files.json"), "w", encoding="utf-8", newline="\n") as handle:
            json.dump({RES: list(files)}, handle)
    print("{:d} things, {:d} files, {:.1f} MB fetched".format(len(pinned), len(rows), got / 1e6))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        pin()
    elif len(sys.argv) == 3 and sys.argv[1] == "fetch":
        fetch(sys.argv[2])
    else:
        raise SystemExit(__doc__)
