# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The project: a folder on this computer, and a name for everything in it and in the scene.

Whatever has a name here can be pointed at with ``@name`` when talking to the assistant. Files
are only ever looked for inside the folder the person opened.
"""

import os
import re
import time

import bpy

from . import desk, lighting, stages, state

FOLDERS = ("Scenes", "Models", "Pictures", "Renders")  # What a new project starts with.

_KINDS = {
    'SCENE': ("scene", "leaf", (".blend",)),
    'MODEL': ("3D model", "box", (".glb", ".gltf", ".obj", ".fbx", ".stl", ".ply", ".usd", ".usda", ".usdc", ".usdz", ".abc")),
    'DRAWING': ("drawing", "gentle", (".svg",)),
    'PICTURE': ("picture", "picture", (".png", ".jpg", ".jpeg", ".webp", ".exr", ".hdr", ".tif", ".tiff", ".bmp", ".tga")),
    'FILM': ("film", "film", (".mp4", ".mov", ".mkv", ".avi", ".webm")),
    'SOUND': ("sound", "file", (".wav", ".mp3", ".flac", ".ogg")),
    'TEXT': ("text", "file", (".txt", ".md", ".csv", ".pdf")),
}
_BY_ENDING = {ending: kind for kind, (_words, _icon, endings) in _KINDS.items() for ending in endings}
_SKIPPED = {"desktop.ini", "thumbs.db", "__pycache__"}
_MANY = 3000  # Files and folders to know the names of.

_listing = {}  # folder: (when it was read, its entries)
_all = {"since": -10.0, "folder": "", "entries": []}


class Entry:
    """A file or a folder."""
    __slots__ = ("path", "name", "kind", "size", "when")

    def __init__(self, path, name, kind, size, when):
        self.path, self.name, self.kind, self.size, self.when = path, name, kind, size, when


def kind_of(path):
    return _BY_ENDING.get(os.path.splitext(path)[1].lower(), 'OTHER')


def words_for(kind):
    return "folder" if kind == 'FOLDER' else _KINDS[kind][0] if kind in _KINDS else "file"


def icon_for(kind):
    return "folder" if kind == 'FOLDER' else _KINDS[kind][1] if kind in _KINDS else "file"


# -----------------------------------------------------------------------------
# The folder

def root():
    """The folder that is open, or an empty string."""
    folder = state.data["project_folder"]
    return folder if folder and os.path.isdir(folder) else ""


def open_folder(path):
    state.put("project_folder", os.path.normpath(path) if path else "")
    forget()


def forget():
    """Read the folder again the next time it is shown."""
    _listing.clear()
    _all["since"] = -10.0


def create(path):
    """Make a new project folder and open it. Returns why not, or an empty string."""
    path = os.path.normpath(path)
    _name, problem = _checked(os.path.basename(path))
    if problem:
        return problem
    if os.path.lexists(path) and (not os.path.isdir(path) or os.listdir(path)):
        return "There is already something called {:s} there".format(os.path.basename(path))
    try:
        for name in FOLDERS:
            os.makedirs(os.path.join(path, name), exist_ok=True)
    except OSError as ex:
        return "Could not make the folder: {:s}".format(ex.strerror or str(ex))
    open_folder(path)
    return ""


def inside(path):
    """Whether ``path`` really is in the open folder, wherever links on the way lead."""
    base = root()
    if not base:
        return False
    top, real = (os.path.normcase(os.path.realpath(p)) for p in (base, path))
    try:
        return os.path.commonpath((top, real)) == top
    except ValueError:  # Another drive.
        return False


def relative(path, base=None):
    """
    The name of a file in the project: its way from the folder, with the same strokes on every system. For many files at once,
    give ``base`` the folder: asking for it each time looks at the disk each time.
    """
    return os.path.relpath(path, base or root()).replace(os.sep, "/")


def _natural(name):
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name.lower())]


def entries(folder):
    """What is in ``folder``, folders first. Read again when it is asked for two seconds later."""
    now = time.monotonic()
    known = _listing.get(folder)
    if known is not None and now - known[0] < 2.0:
        return known[1]
    found = []
    try:
        with os.scandir(folder) as items:
            for item in items:
                if item.name.startswith(".") or item.name.lower() in _SKIPPED or re.search(r"\.blend\d+$|\.blend@$", item.name):
                    continue
                try:
                    if item.is_symlink() or item.is_junction():
                        continue  # It could lead out of the project, or around in a circle.
                    is_folder = item.is_dir(follow_symlinks=False)
                    info = item.stat(follow_symlinks=False)
                except OSError:
                    continue
                found.append(Entry(item.path, item.name, 'FOLDER' if is_folder else kind_of(item.name), info.st_size, info.st_mtime))
                if len(found) >= _MANY:
                    break
    except OSError:
        pass
    found.sort(key=lambda entry: (entry.kind != 'FOLDER', _natural(entry.name)))
    _listing[folder] = now, found
    return found


def everything():
    """Every file and folder of the project, the outer ones first, up to a few thousand."""
    base, now = root(), time.monotonic()
    if not base:
        return []
    if _all["folder"] == base and now - _all["since"] < 4.0:
        return _all["entries"]
    found, waiting = [], [base]
    while waiting and len(found) < _MANY and time.monotonic() - now < 0.4:
        inner = entries(waiting.pop(0))
        found += inner
        waiting += [entry.path for entry in inner if entry.kind == 'FOLDER']
    _all.update(since=time.monotonic(), folder=base, entries=found[:_MANY])
    return _all["entries"]


def find_file(text):
    """The entry somebody means by a way through the folder or by a file's own name, or None."""
    wanted = str(text).strip().strip('"').replace("\\", "/").removeprefix("./").strip("/").lower()
    if not wanted:
        return None
    known = everything()
    exact = [entry for entry in known if relative(entry.path).lower() == wanted]
    named = exact or [entry for entry in known if entry.name.lower() == wanted] or [
        entry for entry in known if os.path.splitext(entry.name)[0].lower() == wanted]
    return named[0] if len(named) == 1 and inside(named[0].path) else None


# -----------------------------------------------------------------------------
# New names

_RESERVED = {"con", "prn", "aux", "nul"} | {kind + str(i) for kind in ("com", "lpt") for i in range(1, 10)}


def _checked(name):
    """A name for a file as it can be used, and what is wrong with it."""
    name = name.strip().rstrip(". ")
    if not name:
        return name, "It needs a name"
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        return name, 'A file name cannot have any of < > : " / \\ | ? *'
    if name.split(".")[0].strip().lower() in _RESERVED:
        return name, "Windows keeps the name {:s} for itself".format(name)
    if len(name) > 200:
        return name, "That name is too long"
    return name, ""


def new_folder(parent):
    """Make a folder in ``parent``. Returns its path, or None."""
    if not inside(parent):
        return None
    number = 1
    while True:
        path = os.path.join(parent, "New folder" + (" {:d}".format(number) if number > 1 else ""))
        try:
            os.mkdir(path)
        except FileExistsError:
            number += 1
            continue
        except OSError:
            return None
        forget()
        return path


def _is_or_holds(path, other):
    """Whether ``other`` is ``path`` or something in it."""
    path, other = (os.path.normcase(os.path.normpath(p)) for p in (path, other))
    return other == path or other.startswith(path + os.sep)


def _follow(old, new):
    """What the scene uses from a renamed file or folder goes on being found."""
    data = bpy.data
    for items in (data.images, data.libraries, data.sounds, data.movieclips, data.fonts, data.volumes, data.cache_files):
        for item in items:
            if not item.filepath or getattr(item, "library", None) is not None and items is not data.libraries:
                continue
            full = os.path.normpath(bpy.path.abspath(item.filepath))
            if _is_or_holds(old, full):
                moved = new + full[len(old):]
                item.filepath = bpy.path.relpath(moved) if item.filepath.startswith("//") else moved


def rename_file(path, name):
    """Give a file or folder another name. Returns its new path and what is wrong, one of them empty."""
    if not inside(path) or not os.path.lexists(path) or _is_or_holds(path, root()):
        return "", "It is no longer there"
    name, problem = _checked(name)
    if problem:
        return "", problem
    ending = os.path.splitext(path)[1]
    if ending and os.path.isfile(path) and not name.lower().endswith(ending.lower()):
        name += ending  # Without it, nothing would know what the file is.
    if bpy.data.filepath and _is_or_holds(path, bpy.data.filepath):
        return "", "The scene that is open is in there. Open another one first"
    new = os.path.join(os.path.dirname(path), name)
    if new == path:
        return path, ""
    # The same thing under another spelling, as a Mac finds it, is not something else that is in the way.
    if os.path.lexists(new) and os.path.normcase(new) != os.path.normcase(path) and not os.path.samefile(new, path):
        return "", "There is already something called {:s} here".format(name)
    try:
        os.rename(path, new)
    except OSError as ex:
        return "", "Could not rename it: {:s}".format(ex.strerror or str(ex))
    _follow(os.path.normpath(path), os.path.normpath(new))
    forget()
    return new, ""


# -----------------------------------------------------------------------------
# From a file into the scene

_READERS = {
    ".glb": "import_scene.gltf", ".gltf": "import_scene.gltf", ".obj": "wm.obj_import", ".fbx": "wm.fbx_import",
    ".stl": "wm.stl_import", ".ply": "wm.ply_import", ".usd": "wm.usd_import", ".usda": "wm.usd_import",
    ".usdc": "wm.usd_import", ".usdz": "wm.usd_import", ".abc": "wm.alembic_import", ".svg": "import_curve.svg"}


def can_bring(kind):
    return kind in {'SCENE', 'MODEL', 'DRAWING', 'PICTURE'}


def bring(path):
    """Put what a file holds into the scene. Returns the names of the new things. Raises ``RuntimeError``."""
    kind = kind_of(path)
    if not can_bring(kind):
        raise RuntimeError("A {:s} cannot be put into the scene".format(words_for(kind)))
    window = bpy.context.window or bpy.context.window_manager.windows[0]
    scene = bpy.context.scene
    with bpy.context.temp_override(**stages.view3d_override(window)):
        stages.set_mode('OBJECT')
        before = set(scene.objects)
        if kind == 'PICTURE':
            _picture(path)
        elif kind == 'SCENE':
            _things_of(path)
        else:
            group, name = _READERS[os.path.splitext(path)[1].lower()].split(".")
            options = {"as_background_job": False} if name == "alembic_import" else {}
            getattr(getattr(bpy.ops, group), name)(filepath=path, **options)
            bpy.context.view_layer.update()
        new = [obj for obj in scene.objects if obj not in before]
        for obj in bpy.context.view_layer.objects:
            obj.select_set(obj in new)
        if new:
            bpy.context.view_layer.objects.active = next((obj for obj in new if obj.type == 'MESH'), new[0])
    if not new:
        raise RuntimeError("There is nothing in it that could be put into the scene")
    return [obj.name for obj in new]


def _things_of(path):
    """The things of another scene, without its lamps, cameras and floor."""
    if bpy.data.filepath and os.path.normcase(os.path.normpath(path)) == os.path.normcase(os.path.normpath(bpy.data.filepath)):
        raise RuntimeError("That is the scene that is open")
    with bpy.data.libraries.load(path, link=False) as (there, here):
        here.objects = list(there.objects)
    for obj in here.objects:
        if obj is None:
            continue
        if obj.type in {'LIGHT', 'CAMERA', 'LIGHT_PROBE', 'SPEAKER'} or lighting.FLOOR_TAG in obj:
            bpy.data.objects.remove(obj)
        else:
            bpy.context.scene.collection.objects.link(obj)


def _picture(path):
    """A picture as a thin upright panel, a metre high, standing on the floor."""
    image = bpy.data.images.load(path, check_existing=True)
    wide, high = image.size
    if not wide or not high:
        bpy.data.images.remove(image)
        raise RuntimeError("The picture could not be read")
    name = os.path.splitext(os.path.basename(path))[0]
    half = wide / high / 2
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([(-half, 0, 0), (half, 0, 0), (half, 0, 1), (-half, 0, 1)], [], [(0, 1, 2, 3)])
    uvs = mesh.uv_layers.new(name="UVMap")
    for corner, uv in zip(uvs.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        corner.uv = uv
    material = bpy.data.materials.new(name)
    tree = material.node_tree
    shader = next((node for node in tree.nodes if node.type == 'BSDF_PRINCIPLED'), None)
    texture = tree.nodes.new('ShaderNodeTexImage')
    texture.image = image
    texture.location = -400, 200
    if shader is not None:
        tree.links.new(texture.outputs["Color"], shader.inputs["Base Color"])
        tree.links.new(texture.outputs["Alpha"], shader.inputs["Alpha"])
        shader.inputs["Roughness"].default_value = 0.9
    tree.nodes.active = texture
    mesh.materials.append(material)
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)


# -----------------------------------------------------------------------------
# Named parts of a thing

def parts_of(obj):
    return [group.name for group in obj.vertex_groups] if obj.type == 'MESH' else []


def points_of(obj, part):
    """The numbers of the points that belong to a named part."""
    import bmesh
    group = obj.vertex_groups.get(part)
    if group is None:
        return set()
    if obj.mode != 'EDIT':
        return {v.index for v in obj.data.vertices if any(g.group == group.index and g.weight > 0 for g in v.groups)}
    mesh = bmesh.from_edit_mesh(obj.data)
    layer = mesh.verts.layers.deform.active
    mesh.verts.index_update()
    return {v.index for v in mesh.verts if v[layer].get(group.index, 0.0) > 0} if layer is not None else set()


def name_part(obj, name):
    """Give the points chosen in Reshape a name. Returns the name, which gets a number if it is taken."""
    import bmesh
    mesh = bmesh.from_edit_mesh(obj.data)
    if not any(v.select for v in mesh.verts):
        return ""
    group = obj.vertex_groups.new(name=name.strip() or "Part")
    mesh = bmesh.from_edit_mesh(obj.data)
    layer = mesh.verts.layers.deform.verify()
    for vertex in mesh.verts:
        if vertex.select:
            vertex[layer][group.index] = 1.0
    bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)
    return group.name


def choose_part(context, obj, part):
    """Open a thing for reshaping with the points of one part chosen."""
    import bmesh
    stages.make_active(context, obj)
    stages.set_mode('EDIT')
    wanted = points_of(obj, part)
    mesh = bmesh.from_edit_mesh(obj.data)
    for sequence in (mesh.faces, mesh.edges, mesh.verts):
        for item in sequence:
            item.select_set(False)
    for vertex in mesh.verts:
        if vertex.index in wanted and not vertex.hide:
            vertex.select_set(True)
    mesh.select_flush(True)
    bmesh.update_edit_mesh(obj.data, loop_triangles=False, destructive=False)


# -----------------------------------------------------------------------------
# A name for everything

class Target:
    """Something that can be pointed at. ``label`` is what stands after the @, and no two are the same."""
    __slots__ = ("kind", "label", "name", "owner", "path")

    def __init__(self, kind, label, name, owner="", path=""):
        self.kind, self.label, self.name, self.owner, self.path = kind, label, name, owner, path

    @property
    def words(self):
        return {'THING': "thing", 'LAMP': "lamp", 'CAMERA': "camera", 'PART': "part", 'EFFECT': "effect",
                'MATERIAL': "material"}.get(self.kind) or words_for(self.kind)

    @property
    def icon(self):
        return {'THING': "box", 'LAMP': "lamp", 'CAMERA': "camera", 'PART': "points", 'EFFECT': "nodes",
                'MATERIAL': "ball"}.get(self.kind) or icon_for(self.kind)


def kind_of_object(obj):
    return {'LIGHT': 'LAMP', 'CAMERA': 'CAMERA'}.get(obj.type, 'THING')


def targets(files=True):
    """Everything that has a name: things and what they are made of, then the files of the project."""
    found, taken = [], set()

    def add(kind, label, name, owner="", path=""):
        target = Target(kind, label, name, owner, path)
        if label.lower() in taken:
            target.label = "{:s} ({:s})".format(label, target.words)
        if target.label.lower() not in taken:
            taken.add(target.label.lower())
            found.append(target)
    objects = [obj for obj in bpy.context.scene.objects if lighting.FLOOR_TAG not in obj]
    for obj in objects:
        add(kind_of_object(obj), obj.name, obj.name)
    for obj in objects:
        for part in parts_of(obj):
            add('PART', obj.name + "/" + part, part, obj.name)
        for modifier in obj.modifiers:
            add('EFFECT', obj.name + "/" + modifier.name, modifier.name, obj.name)
    for material in dict.fromkeys(slot.material for obj in objects for slot in obj.material_slots if slot.material):
        add('MATERIAL', material.name, material.name)
    for entry in everything() if files else ():
        add(entry.kind, relative(entry.path), entry.name, path=entry.path)
    return found


def suggestions(typed, limit=6):
    """What somebody may mean who has typed this after an @, the best first."""
    typed = typed.lower()
    ranked = []
    for index, target in enumerate(targets()):
        label, name = target.label.lower(), target.name.lower()
        if label == typed.rstrip():
            return []  # It is there already.
        rank = (0 if name.startswith(typed) or label.startswith(typed) else
                1 if re.search(r"(?<![^\W_])" + re.escape(typed), label) else 2 if len(typed) > 1 and typed in label else None)
        if rank is not None:
            ranked.append((rank, index, target))
    return [target for _rank, _index, target in sorted(ranked, key=lambda item: item[:2])[:limit]]


def mentions(text):
    """The targets named with an @ in ``text``, each once. The longest name that fits is meant."""
    if "@" not in text:
        return []
    known = {target.label.lower(): target for target in targets()}
    names = {}
    for target in known.values():  # A file can also be named without its folders.
        if target.path:
            names.setdefault(target.name.lower(), []).append(target)
    for name, those in names.items():
        if len(those) == 1:
            known.setdefault(name, those[0])
    longest_first = sorted(known, key=len, reverse=True)
    found = {}
    for match in re.finditer(r"(?<![\w.])@", text):  # Not the one of an address.
        rest = text[match.end():].lower()
        for label in longest_first:
            if rest.startswith(label) and not re.match(r"\w", rest[len(label):len(label) + 1]):
                found[known[label].label] = known[label]
                break
    return list(found.values())


def describe(target):
    """Who a target is, for the assistant."""
    name = '"{:s}"'.format(" ".join(target.name.split()))
    owner = '"{:s}"'.format(" ".join(target.owner.split()))
    if target.path:
        way = '"{:s}"'.format(" ".join(relative(target.path).split()))
        if target.kind == 'FOLDER':
            return "the folder {:s} of the project (list_files shows what is in it)".format(way)
        if bpy.data.filepath and os.path.normcase(target.path) == os.path.normcase(os.path.normpath(bpy.data.filepath)):
            return "the file {:s}, which is the scene that is open now".format(way)
        return "the file {:s} of the project, a {:s}{:s}".format(
            way, target.words, " (bring_file puts it into the scene)" if can_bring(target.kind) else "")
    if target.kind == 'PART':
        return "the part {:s} of the object {:s} (select_mesh with name {:s} and part {:s} chooses its points)".format(
            name, owner, owner, name)
    if target.kind == 'EFFECT':
        return "the modifier {:s} of the object {:s}".format(name, owner)
    if target.kind == 'MATERIAL':
        users = [obj.name for obj in bpy.context.scene.objects if any(
            slot.material and slot.material.name == target.name for slot in obj.material_slots)]
        return "the material {:s}, on {:s}".format(name, ", ".join(users[:8]) or "nothing")
    return "the object {:s}".format(name)


def rename(target, name):
    """Give anything another name. Returns what is wrong, or an empty string."""
    name = " ".join(name.split())
    if target.path:
        return rename_file(target.path, name)[1]
    if not name:
        return "It needs a name"
    if target.kind == 'MATERIAL':
        item = bpy.data.materials.get(target.name)
    elif target.kind in {'PART', 'EFFECT'}:
        owner = bpy.context.scene.objects.get(target.owner)
        item = None if owner is None else (owner.vertex_groups if target.kind == 'PART' else owner.modifiers).get(target.name)
    else:
        item = bpy.context.scene.objects.get(target.name)
    if item is None:
        return "It is no longer there"
    if getattr(item, "library", None) is not None:
        return "It belongs to another file"
    old, item.name = item.name, name
    if isinstance(item, bpy.types.Object):
        desk.renamed(old, item.name)
    return ""
