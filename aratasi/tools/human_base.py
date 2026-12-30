# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
Pack the free body of MakeHuman into the one file that ``add_person`` starts from.

    python aratasi/tools/human_base.py FOLDER [--fetch]

``FOLDER`` holds, or with ``--fetch`` receives, the base mesh, the shapes and the painted weights of MakeHuman. All of these are CC0 1.0
(see LICENSE.ASSETS.md of the MakeHuman project). Left out are the shapes of children, everything that belongs to the mesh of the
genitals, the pictures of skin, and the names of people. What is packed: the skin without the hollow of the mouth (the lips are closed,
mouth.py opens them), where the joints and the eyes are, how much each bone holds, and by how much every shape moves the points.

Needs numpy only. Writes ``scripts/startup/ui_aratasi/assets/human/body.npz``.
"""

import collections
import json
import pathlib
import re
import sys
import urllib.request

import numpy as np

ROOT = pathlib.Path(__file__).resolve().parents[2]
OUT = ROOT / "scripts/startup/ui_aratasi/assets/human/body.npz"
SOURCE = "makehumancommunity/makehuman"
MANY = 19158  # Points of the base mesh with its helpers.
SKIN = 13380  # The first of them are the skin.
LIP = 474  # In the middle of the upper lip, on the ring where the lips meet.
LID_POINTS = 28  # So many points has each ring around the opening of an eye.
JOINTS = {  # What we call it: the joint of MakeHuman's skeleton.
    "pelvis": "root____head", "waist": "spine04____head", "ribs": "spine02____head", "throat": "neck01____head", "skull": "head____head", "collar": "clavicle.L____head",
    "shoulder": "upperarm01.L____head", "elbow": "lowerarm01.L____head", "wrist": "wrist.L____head", "hip": "upperleg01.L____head", "knee": "lowerleg01.L____head",
    "ankle": "foot.L____head", "ball": "toe1-1.L____head", "toe": "toe1-2.L____tail",
    **{"finger {:d}-{:d}".format(finger, part + 1): "finger{:d}-{:d}.L____{:s}".format(finger, min(part + 1, 3), "head" if part < 3 else "tail") for finger in range(1, 6) for part in range(4)}}
WANTED = re.compile(r"makehuman/data/(3dobjs/base\.obj|rigs/default\.mhskel|rigs/default_weights\.mhw|targets/(macrodetails/(african|asian|caucasian)-(fe)?male-(young|old)|"
                    r"macrodetails/universal-(fe)?male-(young|old)-(min|average|max)muscle-(min|average|max)weight|(cheek|chin|ears|eyebrows|eyes|forehead|head|mouth|neck|nose)/[^/]+)\.target)$")


def fetch(folder):
    """Load what is needed from the project's own pages."""
    def load(address):
        with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "asset-library-check/1.0"}), timeout=60) as answer:
            return answer.read()
    tree = json.loads(load("https://api.github.com/repos/{:s}/git/trees/master?recursive=1".format(SOURCE)))
    for item in tree["tree"]:
        if WANTED.match(item["path"]):
            to = folder / item["path"].removeprefix("makehuman/data/").replace("/", "__")
            if not to.exists():
                to.write_bytes(load("https://raw.githubusercontent.com/{:s}/{:s}/{:s}".format(SOURCE, tree["sha"], item["path"])))


def turned(p):
    """Decimetres with Y up, looking along +Z, become metres with Z up, looking along -Y."""
    return np.stack([p[..., 0], -p[..., 2], p[..., 1]], axis=-1) * 0.1


def read_mesh(path):
    points, places, groups, now = [], [], collections.defaultdict(list), ""
    for line in path.read_text(encoding="utf-8").splitlines():
        word, _, rest = line.partition(" ")
        if word == "v":
            points.append([float(v) for v in rest.split()[:3]])
        elif word == "vt":
            places.append([float(v) for v in rest.split()[:2]])
        elif word == "g":
            now = rest.strip()
        elif word == "f":
            groups[now].append([[int(v) - 1 for v in corner.split("/")[:2]] for corner in rest.split()])
    return turned(np.array(points)), np.array(places), groups


def read_shape(path):
    rows = [line.split() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
    found = np.zeros((MANY, 3))
    found[[int(row[0]) for row in rows]] = turned(np.array([[float(v) for v in row[1:4]] for row in rows]).reshape(-1, 3))
    return found


class Net:
    def __init__(self, faces):
        self.faces, self.near, self.at = faces, collections.defaultdict(set), collections.defaultdict(list)
        for number, face in enumerate(faces):
            for a, b in zip(face, face[1:] + face[:1]):
                self.near[a].add(b)
                self.near[b].add(a)
                self.at[a].append(number)

    def ring(self, a, b):
        """The closed row of edges that goes straight on from a over b."""
        row = [a, b]
        while True:
            a, b = row[-2:]
            beside = {j for number in self.at[b] if a in self.faces[number] for j in self.faces[number]}
            ahead = self.near[b] - beside
            if len(self.near[b]) != 4 or len(ahead) != 1:
                raise SystemExit("the net of the base mesh is not the one this was written for")
            ahead = ahead.pop()
            if ahead == row[0]:
                return row
            row.append(ahead)


def closed_lips(faces, corners, points):
    """Without the hollow of the mouth, and with a strip of faces between the lips."""
    net = Net(faces)
    ring = net.ring(LIP, min((j for j in net.near[LIP] if points[j, 0] > 1e-5), key=lambda j: abs(points[j, 2] - points[LIP, 2])))
    held, todo = set(ring), [j for j in net.near[LIP] if j not in ring and points[j, 1] > points[LIP, 1] and points[j, 2] < points[LIP, 2] + 0.002]
    start = max(todo, key=lambda j: points[j, 1])
    inside, todo = {start}, [start]
    while todo:
        for j in net.near[todo.pop()]:
            if j not in inside and j not in held:
                inside.add(j)
                todo.append(j)
    if len(inside) > 2000:
        raise SystemExit("the hollow of the mouth is not closed off by the lips")
    gone = [any(i in inside for i in face) for face in faces]
    # Faces between two points of the ring that lie inside have only points of the ring: there are none in this net.
    place_of = {}
    for face, corner, out in zip(faces, corners, gone):
        if not out:
            place_of.update({i: c for i, c in zip(face, corner) if i in held})
    kept = [(face, corner) for face, corner, out in zip(faces, corners, gone) if not out]
    # From corner to corner, once above and once below.
    turn = max(range(len(ring)), key=lambda k: points[ring[k], 0])
    ring = ring[turn:] + ring[:turn]
    other = min(range(len(ring)), key=lambda k: points[ring[k], 0])
    one, two = ring[:other + 1], [ring[0]] + ring[:other - 1:-1]
    upper, lower = (one, two) if LIP in one else (two, one)
    a = b = 0
    strip = []
    while a < len(upper) - 1 or b < len(lower) - 1:
        up, low = upper[min(a + 1, len(upper) - 1)], lower[min(b + 1, len(lower) - 1)]
        if a < len(upper) - 1 and b < len(lower) - 1 and abs(points[up, 0] - points[low, 0]) < 0.0012:
            face, a, b = [upper[a], lower[b], low, up], a + 1, b + 1
        elif b >= len(lower) - 1 or (a < len(upper) - 1 and points[up, 0] > points[low, 0]):
            face, a = [upper[a], lower[b], up], a + 1
        else:
            face, b = [upper[a], lower[b], low], b + 1
        strip.append(list(dict.fromkeys(face)))
    strip = [face for face in strip if len(face) > 2]
    whole = Net([face for face, _ in kept])
    first = strip[len(strip) // 2]  # The strip looks outwards: each edge is used once in each direction.
    along = {(f[k], f[(k + 1) % len(f)]) for f in whole.faces for k in range(len(f))}
    if any((first[k], first[(k + 1) % len(first)]) in along for k in range(len(first))):
        strip = [face[::-1] for face in strip]
    kept += [(face, [place_of[i] for i in face]) for face in strip]
    return kept, sorted(inside), upper, lower


def lids(net, points, eye):
    """The three rings of the edge of the left lids: behind the edge, where it lies on the ball, and in front."""
    middle, found = points[eye].mean(axis=0), {}
    size = np.ptp(points[eye][:, 0]) / 2
    off = points[:SKIN] - middle
    for i in np.flatnonzero((np.linalg.norm(off, axis=1) < size * 1.25) & (off[:, 1] < -size * 0.35) & (np.abs(off[:, 0]) < size * 0.3)):
        for j in net.near[int(i)]:
            try:
                ring = net.ring(int(i), j)
            except SystemExit:  # It ends somewhere.
                continue
            wide, high = np.ptp(points[ring][:, 0]) / size, np.ptp(points[ring][:, 2]) / size
            if len(ring) == LID_POINTS and wide < 2.2 and high < 1.0:
                found[frozenset(ring)] = ring
    if len(found) < 3:
        raise SystemExit("the lids are not where they were: {:d} rings".format(len(found)))
    rings = sorted(found.values(), key=lambda ring: np.linalg.norm(points[ring] - middle, axis=1).mean())[:3]  # Further out the lid goes on.
    # Each begins at the outer corner and goes round the same way, so that points of the same number belong together.
    begun = [int(points[rings[1]][:, 0].argmax())]
    order = [rings[1][begun[0]:] + rings[1][:begun[0]]]
    if points[order[0][7], 2] < points[order[0][21], 2]:
        order[0] = [order[0][0]] + order[0][:0:-1]
    for ring in (rings[0], rings[2]):
        order.append([next(j for j in ring if j in net.near[i]) for i in order[0]])
    return order[1], order[0], order[2]


def main(folder):
    folder = pathlib.Path(folder)
    if "--fetch" in sys.argv:
        folder.mkdir(parents=True, exist_ok=True)
        fetch(folder)
    base, places, groups = read_mesh(folder / "3dobjs__base.obj")
    faces = [[i for i, _ in face] for face in groups["body"]]
    corners = [[c for _, c in face] for face in groups["body"]]
    kept, inside, upper, lower = closed_lips(faces, corners, base)
    stays = np.setdiff1d(np.arange(SKIN), inside)
    new = np.full(MANY, -1)
    new[stays] = np.arange(len(stays))
    used, at = np.unique([c for _, corner in kept for c in corner], return_inverse=True)
    many = np.array([len(face) for face, _ in kept], np.uint8)
    uses = collections.Counter(tuple(sorted((f[k], f[(k + 1) % len(f)]))) for f, _ in kept for k in range(len(f)))
    print("skin", len(stays), "faces", len(kept), "of three", int((many == 3).sum()), "edges by faces", dict(collections.Counter(uses.values())))

    # Joints and eyes are points as well, so that they go along with every shape.
    skeleton = json.loads((folder / "rigs__default.mhskel").read_text(encoding="utf-8"))["joints"]
    eye = sorted({i for face in groups["helper-l-eye"] for i, _ in face})
    out = base[eye]
    ends = [eye[int(out[:, axis].argmin())] for axis in range(3)] + [eye[int(out[:, axis].argmax())] for axis in range(3)]
    more = [skeleton[name] for name in JOINTS.values()] + [eye] + [[i] for i in ends]

    def ours(p):
        return np.concatenate([p[stays], np.array([p[list(some)].mean(axis=0) for some in more])])

    pack = {"points": ours(base).astype(np.float32), "many": many, "corner": new[np.array([i for face, _ in kept for i in face])].astype(np.uint16),
            "uv": places[used].astype(np.float32), "uv_corner": at.astype(np.uint16), "joints": np.array(list(JOINTS) + ["eye"]),
            "lids": new[np.array(lids(Net(faces), base, eye))].astype(np.uint16), "lip_upper": new[upper].astype(np.uint16), "lip_lower": new[lower].astype(np.uint16)}

    painted = json.loads((folder / "rigs__default_weights.mhw").read_text(encoding="utf-8"))["weights"]
    names, rows = sorted(painted), []
    for number, name in enumerate(names):
        rows += [(new[i], number, round(w * 255)) for i, w in painted[name] if i < SKIN and new[i] >= 0 and w > 0.003]
    rows = np.array(sorted(rows))
    pack.update({"bones": np.array(names), "held_point": rows[:, 0].astype(np.uint16), "held_bone": rows[:, 1].astype(np.uint8), "held": rows[:, 2].astype(np.uint8)})

    # The shapes. What there is for the left and for the right is one shape here.
    shapes = {}
    for path in sorted(folder.glob("targets__*.target")):
        group, _, name = path.stem.removeprefix("targets__").rpartition("__")
        if group not in {"macrodetails", "cheek", "chin", "ears", "eyebrows", "eyes", "forehead", "head", "mouth", "neck", "nose"}:
            continue
        name = re.sub(r"^[lr]-", "", name)
        shapes[name] = shapes.get(name, 0) + ours(read_shape(path))
    index, moves, start, size = [], [], [0], []
    for name, far in shapes.items():
        some = np.flatnonzero(np.abs(far).max(axis=1) > 1.5e-5)
        most = max(float(np.abs(far).max()), 1e-9)
        index.append(some.astype(np.uint16))
        moves.append(np.round(far[some] / most * 32767).astype(np.int16))
        start.append(start[-1] + len(some))
        size.append(most)
    pack.update({"shapes": np.array(list(shapes)), "shape_start": np.array(start, np.int32), "shape_size": np.array(size, np.float32),
                 "shape_point": np.concatenate(index), "shape_move": np.concatenate(moves)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(OUT, **pack)
    print(len(shapes), "shapes,", start[-1], "moves,", OUT.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main(sys.argv[1])
