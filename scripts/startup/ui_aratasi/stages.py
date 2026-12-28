# SPDX-FileCopyrightText: 2026 aratasi authors
#
# SPDX-License-Identifier: GPL-2.0-or-later

"""
The six stages (Model, Sculpt, Paint, Animate, Light, Render): each is a
workspace plus the mode that goes with it. Where Blender would leave a dead end,
such as a magenta object in Texture Paint, offer to set up what is missing.
"""

import os

import bpy
from bpy.app.handlers import persistent
from bpy.props import EnumProperty

from . import hardware, materials, state

STAGES = (
    ('MODEL', "Model", "Build shapes"),
    ('SCULPT', "Sculpt", "Push and pull the surface like clay"),
    ('PAINT', "Paint", "Paint colour onto the surface"),
    ('ANIMATE', "Animate", "Make things move"),
    ('LIGHT', "Light", "Place lamps and set the mood"),
    ('RENDER', "Render", "Turn the scene into a picture or film"),
)
LABELS = {key: label for key, label, _ in STAGES}

# Built-in workspace names, for files that were not made with our layout.
_KNOWN_WORKSPACES = {
    "Layout": 'MODEL', "Modeling": 'MODEL', "Sculpting": 'SCULPT', "Texture Paint": 'PAINT',
    "Animation": 'ANIMATE', "Shading": 'LIGHT', "Rendering": 'RENDER',
}

_WORKSPACE_TAG = "aratasi_stage"

LAYOUT_FILE = os.path.join(os.path.dirname(__file__), "assets", "layout.blend")

_DETAIL_TARGET = {"LIGHT": 64, "BALANCED": 100, "STRONG": 160}
_VERTEX_LIMIT = {"LIGHT": 400_000, "BALANCED": 1_500_000, "STRONG": 6_000_000}


def workspace_stage(workspace):
    """The stage a workspace is for, or None for one we do not know."""
    return workspace.get(_WORKSPACE_TAG) or _KNOWN_WORKSPACES.get(workspace.name)


def current_stage(context):
    workspace = context.workspace
    if workspace is None:
        return 'MODEL'
    stage = workspace_stage(workspace)
    if stage:
        return stage
    return {'SCULPT': 'SCULPT', 'PAINT_TEXTURE': 'PAINT', 'POSE': 'ANIMATE'}.get(context.mode, 'MODEL')


def ensure_workspace(stage):
    """The workspace of a stage, appended from our layout file if the file lacks it."""
    for workspace in bpy.data.workspaces:
        if workspace.get(_WORKSPACE_TAG) == stage:
            return workspace
    if not os.path.exists(LAYOUT_FILE):
        return None
    with bpy.data.libraries.load(LAYOUT_FILE, link=False) as (source, target):
        target.workspaces = [name for name in source.workspaces if name == LABELS[stage]]
    for workspace in target.workspaces:
        if workspace is not None:
            workspace[_WORKSPACE_TAG] = stage
            return workspace
    return None


def view3d_area(screen):
    """The largest 3D viewport of a screen, or ``None``."""
    areas = [area for area in screen.areas if area.type == 'VIEW_3D']
    return max(areas, key=lambda a: a.width * a.height, default=None)


def view3d_override(window):
    area = view3d_area(window.screen)
    if area is None:
        return {"window": window}
    region = next(r for r in area.regions if r.type == 'WINDOW')
    return {"window": window, "screen": window.screen, "area": area, "region": region}


def mesh_to_work_on(context):
    view_layer = context.view_layer
    obj = view_layer.objects.active
    if obj is not None and obj.type == 'MESH' and obj.visible_get(view_layer=view_layer):
        return obj
    meshes = [o for o in view_layer.objects if o.type == 'MESH' and o.visible_get(view_layer=view_layer)]
    selected = [o for o in meshes if o.select_get(view_layer=view_layer)]
    return (selected or meshes or [None])[0]


def make_active(context, obj):
    view_layer = context.view_layer
    current = view_layer.objects.active
    if current is not None and current != obj and current.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    for other in view_layer.objects.selected:
        if other != obj:
            other.select_set(False, view_layer=view_layer)
    obj.select_set(True, view_layer=view_layer)
    view_layer.objects.active = obj


def set_mode(mode):
    obj = bpy.context.view_layer.objects.active
    if obj is not None and obj.mode != mode and bpy.ops.object.mode_set.poll():
        bpy.ops.object.mode_set(mode=mode)


def get_view(window):
    """Where the 3D view is looking from, unless it looks through the camera."""
    area = view3d_area(window.screen)
    if area is None:
        return None
    view = area.spaces.active.region_3d
    if view.view_perspective == 'CAMERA':
        return None
    return view.view_location.copy(), view.view_rotation.copy(), view.view_distance, view.view_perspective


def set_view(window, view):
    area = view3d_area(window.screen)
    if area is not None and view is not None:
        target = area.spaces.active.region_3d
        target.view_location, target.view_rotation, target.view_distance, target.view_perspective = view


def tidy_views(screen):
    """Brushes are on the tool strip, the second brush strip along the bottom is not needed."""
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            if not space.is_property_readonly("show_region_asset_shelf"):
                space.show_region_asset_shelf = False


def set_shading(screen, kind):
    for area in screen.areas:
        if area.type == 'VIEW_3D':
            area.spaces.active.shading.type = kind


def paint_image(obj):
    """The picture that painting would change, or ``None``."""
    node = _paint_node(obj)
    return node.image if node is not None else None


def paints_over(obj):
    """Whether what is painted by hand lies as a clear layer over a pattern, so that only real materials show it."""
    node = _paint_node(obj) if obj is not None and obj.type == 'MESH' else None
    return node is not None and any(link.to_node.type == 'MIX' for output in node.outputs for link in output.links)


def _paint_node(obj):
    if not obj.data.uv_layers:
        return None
    material = obj.active_material
    # Not the person's own texture files, which are laid on without a layout, nor what the assistant keeps in pictures: where edges are, and labels.
    if material is None or material.node_tree is None:
        return None
    own = next((n for n in material.node_tree.nodes if "aratasi_by_hand" in n and n.image is not None), None)
    if own is not None or "aratasi_pictures" in material:
        return own
    for node in material.node_tree.nodes:
        if node.type != 'TEX_IMAGE' or node.image is None or "aratasi_layer" in node or "aratasi_label" in node:
            continue
        image = node.image
        if image.packed_file or image.source == 'GENERATED' or os.path.exists(bpy.path.abspath(image.filepath)):
            return node
    return None


def has_little_detail(obj):
    return len(obj.data.vertices) < 2000 and not any(m.type == 'MULTIRES' for m in obj.modifiers)


def _dialog(operator_name, **properties):
    if bpy.app.background:
        return  # There is nobody to ask, and a pop-up without a window crashes.
    group, name = operator_name.split(".")
    getattr(getattr(bpy.ops, group), name)('INVOKE_DEFAULT', **properties)


def enter(context, stage, *, ask=True):
    """Put the window of ``context`` into the mode of ``stage``."""
    screen = context.window.screen
    obj = context.view_layer.objects.active

    if stage in {'SCULPT', 'PAINT'}:
        mesh = mesh_to_work_on(context)
        if mesh is None:
            if ask:
                _dialog("aratasi.add_ball", stage=stage)
            return
        make_active(context, mesh)
        if stage == 'SCULPT':
            set_mode('SCULPT')
            set_shading(screen, 'SOLID')
            if ask and has_little_detail(mesh):
                _dialog("aratasi.sculpt_detail", action='ADD')
        elif paint_image(mesh) is None:
            set_mode('OBJECT')
            if ask:
                _dialog("aratasi.paint_setup")
        else:
            mesh.active_material.node_tree.nodes.active = _paint_node(mesh)
            set_mode('TEXTURE_PAINT')
            set_shading(screen, 'MATERIAL')
        return

    if obj is not None:
        if stage == 'MODEL' and obj.mode not in {'OBJECT', 'EDIT'}:
            set_mode('OBJECT')
        elif stage == 'ANIMATE':
            set_mode('POSE' if obj.type == 'ARMATURE' else 'OBJECT')
        elif stage in {'LIGHT', 'RENDER'}:
            set_mode('OBJECT')
    if stage == 'LIGHT':
        set_shading(screen, 'RENDERED')
    elif stage in {'MODEL', 'ANIMATE'}:
        set_shading(screen, 'SOLID')
    elif stage == 'RENDER' and context.scene.camera is not None:
        area = view3d_area(screen)
        if area is not None:
            area.spaces.active.region_3d.view_perspective = 'CAMERA'


def prepare_editors(screen):
    """Show our panels: the settings editor has to be on the scene tab."""
    for area in screen.areas:
        if area.type == 'PROPERTIES':
            space = area.spaces.active
            try:
                space.context = 'TOOL'
            except TypeError:
                pass
            # Clicking in the list of objects must not turn this into another tab.
            space.outliner_sync = 'NEVER'
            space.show_region_header = False


def in_studio():
    from .studio import shell  # It builds on this module.
    return not bpy.app.background and shell.shown_anywhere()


def switch(window, stage):
    """Show ``stage`` in ``window``. The mode follows once the screen has changed."""
    if in_studio():
        from .studio import shell, work
        shell.later(lambda: work.go(bpy.context, stage))
        return
    # Each screen remembers its own viewpoint: carry the current one over, so the work stays in sight.
    view = None if stage == 'RENDER' else get_view(window)
    workspace = ensure_workspace(stage)
    if workspace is not None:
        window.workspace = workspace

    def tidy():
        tidy_views(window.screen)
        return None

    def finish():
        from . import column  # It builds on this module.

        with bpy.context.temp_override(**view3d_override(window)):
            prepare_editors(window.screen)
            set_view(window, view)
            enter(bpy.context, stage)
        column.request(window)
        state.redraw()
        if not bpy.app.background:
            # The brush strip only exists once the mode change has been drawn.
            bpy.app.timers.register(tidy, first_interval=0.1)
        return None

    if bpy.app.background:
        finish()
    else:
        # The window shows the new screen only after this operator has returned.
        bpy.app.timers.register(finish, first_interval=0.05)


class ARATASI_OT_stage(bpy.types.Operator):
    bl_idname = "aratasi.stage"
    bl_label = "Go to stage"

    stage: EnumProperty(items=STAGES)

    @classmethod
    def description(cls, _context, properties):
        return next(text for key, _label, text in STAGES if key == properties.stage)

    def execute(self, context):
        switch(context.window, self.stage)
        return {'FINISHED'}


class ARATASI_OT_add_ball(bpy.types.Operator):
    """Add a round, detailed object to start from"""
    bl_idname = "aratasi.add_ball"
    bl_label = "Add a ball"
    bl_options = {'REGISTER', 'UNDO'}

    stage: EnumProperty(items=STAGES, default='SCULPT')

    def invoke(self, context, _event):
        title = "There is nothing to sculpt yet" if self.stage == 'SCULPT' else "There is nothing to paint yet"
        return context.window_manager.invoke_props_dialog(self, width=380, title=title, confirm_text="Add a ball")

    def draw(self, _context):
        self.layout.label(text="Start from a ball, then shape it.")

    def execute(self, context):
        set_mode('OBJECT')
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=6 if self.stage == 'SCULPT' else 4, radius=1.0)
        context.active_object.name = "Ball"
        bpy.ops.object.shade_smooth()
        if context.window is not None:
            switch(context.window, self.stage)
        return {'FINISHED'}


class ARATASI_OT_sculpt_detail(bpy.types.Operator):
    """Rebuild the surface with more or fewer points"""
    bl_idname = "aratasi.sculpt_detail"
    bl_label = "Change detail"
    bl_options = {'REGISTER', 'UNDO'}

    action: EnumProperty(items=(('ADD', "Add detail", ""), ('MORE', "More", ""), ('LESS', "Less", "")))

    def invoke(self, context, _event):
        if self.action != 'ADD':
            return self.execute(context)
        return context.window_manager.invoke_props_dialog(
            self, width=420, title="Too few points to sculpt", confirm_text="Add detail")

    def draw(self, context):
        obj = context.active_object
        col = self.layout.column()
        if obj is not None:
            col.label(text="{:s} has only {:,d} points.".format(obj.name, len(obj.data.vertices)))
        col.label(text="Sculpting needs many more. This rebuilds the surface evenly.")

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            self.report({'ERROR'}, "Select an object first")
            return {'CANCELLED'}
        corners = obj.bound_box
        extent = max(max(c[i] for c in corners) - min(c[i] for c in corners) for i in range(3))
        if extent <= 0:
            self.report({'ERROR'}, "This object has no size")
            return {'CANCELLED'}
        profile = hardware.profile_name()
        size = obj.data.remesh_voxel_size
        if self.action == 'ADD':
            size = extent / _DETAIL_TARGET[profile]
        else:
            # Start from the current surface, the stored size may be unrelated.
            area = sum(p.area for p in obj.data.polygons)
            size = (area / max(len(obj.data.polygons), 1)) ** 0.5
            size *= 0.7 if self.action == 'MORE' else 1.45
        estimated = sum(p.area for p in obj.data.polygons) / max(size, 1e-6) ** 2
        if estimated > _VERTEX_LIMIT[profile]:
            self.report({'WARNING'}, "That is more detail than this computer handles well")
            return {'CANCELLED'}
        if any(m.type == 'MULTIRES' for m in obj.modifiers):
            self.report({'ERROR'}, "This object uses multiresolution: change detail there")
            return {'CANCELLED'}
        obj.data.remesh_voxel_size = size
        bpy.ops.object.voxel_remesh()
        self.report({'INFO'}, "{:,d} points".format(len(obj.data.vertices)))
        return {'FINISHED'}


class ARATASI_OT_paint_setup(bpy.types.Operator):
    """Unwrap the object and give it a picture to paint on"""
    bl_idname = "aratasi.paint_setup"
    bl_label = "Set up painting"
    bl_options = {'REGISTER', 'UNDO'}

    size: EnumProperty(
        name="Detail",
        items=(
            ('1024', "1K, lightest", "Uses the least memory"),
            ('2048', "2K, recommended", "Sharp enough for most objects"),
            ('4096', "4K, more memory", "Very sharp, four times the memory of 2K"),
        ),
        default='2048',
    )

    def invoke(self, context, _event):
        if hardware.profile_name() == "LIGHT":
            self.size = '1024'
        obj = context.active_object
        name = obj.name if obj is not None else "This object"
        return context.window_manager.invoke_props_dialog(
            self, width=460, title="{:s} has nothing to paint on yet".format(name),
            confirm_text="Set up and start painting")

    def draw(self, _context):
        col = self.layout.column()
        col.label(text="aratasi can set up a paint surface for you. How much detail?")
        col.row().prop(self, "size", expand=True)

    def execute(self, context):
        obj = context.active_object
        if obj is None or obj.type != 'MESH':
            self.report({'ERROR'}, "Select an object first")
            return {'CANCELLED'}
        set_mode('OBJECT')
        mesh = obj.data
        if all(layer.name in {"Wear", "Paint", "Label"} for layer in mesh.uv_layers):  # Those are the assistant's, which makes them anew when it needs to.
            mesh.uv_layers.active = mesh.uv_layers.new(name="UVMap")
            mesh.uv_layers.active.active_render = True
            set_mode('EDIT')
            bpy.ops.mesh.select_all(action='SELECT')
            bpy.ops.uv.smart_project(island_margin=0.02)
            set_mode('OBJECT')

        material = obj.active_material
        if material is None:
            material = materials.create(obj.name, materials.hex_color("#C9D0CD"))
            materials.assign(obj, material)
        elif material.users > 1:
            material = material.copy()
            obj.active_material = material
        if material.node_tree is None:
            material.use_nodes = True
        tree = material.node_tree
        bsdf = next((n for n in tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)
        if bsdf is None:
            self.report({'ERROR'}, "This material is custom built, add a picture to it in the node editor")
            return {'CANCELLED'}

        socket = materials.own_socket(material, "Base Color", plain=False)  # Under rust, dirt and labels.
        side = int(self.size)
        image = bpy.data.images.new(obj.name + " paint", side, side, alpha=True)
        # Painted strokes are packed into the file when it is saved.
        node = tree.nodes.new("ShaderNodeTexImage")
        node.image = image
        node["aratasi_by_hand"] = True
        node.location = (bsdf.location.x - 350, bsdf.location.y)
        if socket.is_linked:  # A pattern, such as wood or bricks, stays and is painted over.
            image.generated_color = 0.0, 0.0, 0.0, 0.0
            image.alpha_mode = 'CHANNEL_PACKED'
            mix = tree.nodes.new("ShaderNodeMix")
            mix.data_type, mix.name, mix.label = 'RGBA', "Paint over", "Paint over"
            mix.location = (bsdf.location.x - 180, bsdf.location.y + 120)
            tree.links.new(socket.links[0].from_socket, mix.inputs[6])
            tree.links.new(node.outputs["Color"], mix.inputs[7])
            tree.links.new(node.outputs["Alpha"], mix.inputs[0])
            tree.links.new(mix.outputs[2], socket)
        else:  # Material colours are linear, the picture is stored as seen on screen.
            image.generated_color = [materials.linear_to_srgb(c) for c in socket.default_value[:3]] + [1.0]
            tree.links.new(node.outputs["Color"], socket)
        tree.nodes.active = node

        context.scene.tool_settings.image_paint.mode = 'MATERIAL'
        set_mode('TEXTURE_PAINT')
        if context.window is not None:
            window = context.window
            set_shading(window.screen, 'MATERIAL')
            if not bpy.app.background:
                def tidy():
                    tidy_views(window.screen)
                    return None
                bpy.app.timers.register(tidy, first_interval=0.1)
        state.redraw()
        return {'FINISHED'}


class ARATASI_OT_focus(bpy.types.Operator):
    """Show only your work. Ctrl Alt Space, or the button in the top right corner, brings everything back"""
    bl_idname = "aratasi.focus"
    bl_label = "Focus"

    def execute(self, context):
        window = context.window
        with context.temp_override(**view3d_override(window)):
            if bpy.context.area is None:
                return {'CANCELLED'}
            bpy.ops.screen.screen_full_area(use_hide_panels=True)
        return {'FINISHED'}


@persistent
def _pack_painted_images(*_args):
    """Paint strokes live in memory: keep them inside the file when it is saved."""
    for image in bpy.data.images:
        if image.is_dirty and (image.packed_file or not image.filepath_raw):
            try:
                image.pack()
            except RuntimeError as ex:
                print("aratasi: could not keep the painting in {!r}: {:s}".format(image.name, str(ex)))


classes = (
    ARATASI_OT_stage,
    ARATASI_OT_add_ball,
    ARATASI_OT_sculpt_detail,
    ARATASI_OT_paint_setup,
    ARATASI_OT_focus,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.app.handlers.save_pre.append(_pack_painted_images)


def unregister():
    bpy.app.handlers.save_pre.remove(_pack_painted_images)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
