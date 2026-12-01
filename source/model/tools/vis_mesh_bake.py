"""Bake sampled facial geometry into skinned meshes for Smash visibility."""

from math import floor

import bpy
from bpy.props import (
    BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty,
)
from mathutils import Matrix

from ...anim.visibility_tracks import is_excluded_visibility_name, visibility_name_from_mesh
from ...core.blender_compat import playable_action_slot, slot_display_name, slot_has_channels, slot_id_type
from ...anim.layers import anim_layers_compat as layers


def _deforming_rig(mesh):
    rigs = {mod.object for mod in mesh.modifiers if mod.type == 'ARMATURE' and mod.show_viewport and mod.object}
    if len(rigs) != 1:
        raise ValueError('The source mesh needs exactly one deforming armature in its enabled modifiers.')
    return rigs.pop()


def _resolve_slot(rig, action, name, preferred):
    if name:
        matching = [slot for slot in action.slots if name in {slot.identifier, slot_display_name(slot)}]
        slot = matching[0] if len(matching) == 1 else None
    else:
        keyed = [slot for slot in action.slots if slot_has_channels(action, slot)]
        slot = playable_action_slot(action, rig, preferred=preferred) if keyed else None
    if slot is None or slot_id_type(slot) != 'OBJECT' or not slot_has_channels(action, slot):
        raise ValueError(f'Choose the keyed object slot for {action.name}.')
    return slot


def _output_name(value):
    name = value.strip()
    if not name or not visibility_name_from_mesh(name) or is_excluded_visibility_name(name):
        raise ValueError('Enter a visibility name other than the Gamemodel placeholder.')
    return name if visibility_name_from_mesh(name) != name else name + 'Shape'


def _weight_map(mesh, rig, target, remaps, fallback):
    deform_names = {bone.name for bone in rig.data.bones if bone.use_deform}
    target_names = {bone.name for bone in target.data.bones if bone.use_deform}
    if fallback not in target_names:
        raise ValueError(f'Choose a deform bone for the fallback. {fallback!r} is unavailable.')
    invalid = [f'{origin} → {dest}' for origin, dest in remaps.items()
               if origin not in deform_names or dest not in target_names]
    if invalid:
        raise ValueError(f'Invalid deform bone remap: {", ".join(invalid)}.')
    indices = {}
    collapsed = set()
    for group in mesh.vertex_groups:
        name = group.name
        if name not in deform_names:
            continue
        indices[group.index] = remaps.get(name, name if name in target_names else fallback)
        if name not in remaps and name not in target_names:
            collapsed.add(name)
    return indices, collapsed


def _remapped_weights(mesh_data, indices, fallback, limit_weights):
    assignments = {}
    truncated = unweighted = 0
    for vertex in mesh_data.vertices:
        weights = {}
        for source in vertex.groups:
            name = indices.get(source.group)
            if name is not None and source.weight > 0:
                weights[name] = weights.get(name, 0.0) + source.weight
        if not weights:
            weights[fallback] = 1.0
            unweighted += 1
        if len(weights) > 4:
            if not limit_weights:
                raise ValueError(f'Vertex {vertex.index} has more than four destination weights. Enable Limit to Four Weights or adjust the remap.')
            weights = dict(sorted(weights.items(), key=lambda entry: (-entry[1], entry[0]))[:4])
            truncated += 1
        total = sum(weights.values())
        for name, weight in weights.items():
            assignments.setdefault(name, []).append((vertex.index, weight / total))
    return assignments, truncated, unweighted


def bake_vis_meshes(context, source, target, entries, *, fallback='Head', remaps=None, limit_weights=False):
    """Sample each (name, action, slot, frame) row and publish the batch together."""
    from ...anim.import_anim import setup_visibility_drivers

    if source is None or source.type != 'MESH' or target is None or target.type != 'ARMATURE':
        raise ValueError('Choose a source mesh and a destination armature.')
    if not source.visible_get(view_layer=context.view_layer):
        raise ValueError('Make the source mesh visible in this view layer before baking.')
    if target.name not in context.view_layer.objects or not target.data.is_editable:
        raise ValueError('Choose an editable destination armature in this view layer.')
    rig = _deforming_rig(source)
    if rig.name not in context.view_layer.objects or not rig.is_editable:
        raise ValueError('The deforming armature must be editable in this view layer.')
    indices, collapsed = _weight_map(source, rig, target, remaps or {}, fallback)
    existing = {obj.name.casefold() for obj in bpy.data.objects}
    current, current_slot = layers.viewport_driving_action(rig)
    plan = []
    for label, action, slot_name, frame in entries:
        name = _output_name(label)
        if name.casefold() in existing:
            raise ValueError(f'Mesh name {name!r} is already in use or repeated in this batch.')
        if action is None:
            raise ValueError(f'Choose an action for {name}.')
        slot = _resolve_slot(rig, action, slot_name, current_slot if action == current else None)
        plan.append((name, action, slot, frame))
        existing.add(name.casefold())
    if not plan:
        raise ValueError('Add a bake row with a visibility name, an action, and a frame.')

    created = []
    meshes = []
    trimmed = unweighted = 0
    try:
        # Geometry is sampled in the source rig's space so side-by-side rigs
        # bind at the same relative origin. The destination skin uses its rest pose.
        for name, action, slot, frame in plan:
            with layers.isolated_action(rig, context, action, slot):
                whole = floor(frame)
                context.scene.frame_set(whole, subframe=frame - whole)
                graph = context.evaluated_depsgraph_get()
                evaluated = source.evaluated_get(graph)
                relative = rig.evaluated_get(graph).matrix_world.inverted() @ evaluated.matrix_world
                materials = [
                    slot.material.original if slot.material is not None else None
                    for slot in evaluated.material_slots
                ]
                data = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=graph)
                meshes.append(data)
            if not data.vertices or not data.polygons:
                raise ValueError(f'{name} has no evaluated faces.')
            weights, truncated, empty = _remapped_weights(data, indices, fallback, limit_weights)
            trimmed += truncated
            unweighted += empty
            for index, material in enumerate(materials):
                if index < len(data.materials):
                    data.materials[index] = material
            data.name = name
            baked = bpy.data.objects.new(name, data)
            created.append(baked)
            if baked.name != name:
                raise ValueError(f'{name!r} is too long for a Blender object name.')
            # Evaluated meshes can still carry the source deform assignments.
            # Remove them before constructing the destination's groups.
            for group in source.vertex_groups:
                baked.vertex_groups.new(name=group.name)
            baked.vertex_groups.clear()
            for group_name, assignments in weights.items():
                group = baked.vertex_groups.new(name=group_name)
                for index, weight in assignments:
                    group.add([index], weight, 'REPLACE')
            baked.parent = target
            baked.matrix_parent_inverse = relative
            baked.matrix_basis = Matrix.Identity(4)
            deform = baked.modifiers.new('Armature', 'ARMATURE')
            deform.object = target

        for baked in created:
            context.collection.objects.link(baked)
        setup_visibility_drivers(target, meshes=created)
    except Exception:
        for baked in created:
            bpy.data.objects.remove(baked, do_unlink=True)
        for data in meshes:
            bpy.data.meshes.remove(data)
        raise
    return created, collapsed, trimmed, unweighted


class SUB_PG_vis_mesh_bake_row(bpy.types.PropertyGroup):
    name: StringProperty(name='Visibility Name')
    action: PointerProperty(name='Action', type=bpy.types.Action)
    slot: StringProperty(name='Slot', description='Choose a slot if the action has multiple keyed object slots')
    frame: FloatProperty(name='Frame', default=1)


class SUB_PG_vis_mesh_bake_settings(bpy.types.PropertyGroup):
    source: PointerProperty(name='Source Mesh', type=bpy.types.Object, poll=lambda self, obj: obj.type == 'MESH')
    target: PointerProperty(name='Destination Rig', type=bpy.types.Object, poll=lambda self, obj: obj.type == 'ARMATURE')
    fallback: StringProperty(name='Fallback Bone', default='Head')
    remaps: StringProperty(name='Weight Remaps', description='Comma-separated Source=Destination deform bone names')
    limit_weights: BoolProperty(name='Limit to Four Weights', description='Keep the four strongest influences and normalize')
    rows: CollectionProperty(type=SUB_PG_vis_mesh_bake_row)
    active: IntProperty(default=0, min=0)


class SUB_UL_vis_mesh_bake_rows(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, 'name', text='', emboss=False, icon='MESH_DATA')
        row.label(text=item.action.name if item.action else 'Choose an action')
        row.label(text=f'{item.frame:g}')


class SUB_OP_vis_mesh_bake_row(bpy.types.Operator):
    bl_idname = 'sub.vis_mesh_bake_row'
    bl_label = 'Edit VIS Bake Rows'
    bl_options = {'UNDO', 'INTERNAL'}

    operation: EnumProperty(items=(('ADD', 'Add', ''), ('REMOVE', 'Remove', '')))

    def execute(self, context):
        settings = context.scene.sub_vis_mesh_bake
        if self.operation == 'REMOVE':
            if settings.active < len(settings.rows):
                settings.rows.remove(settings.active)
                settings.active = max(0, min(settings.active, len(settings.rows) - 1))
        else:
            row = settings.rows.add()
            settings.active = len(settings.rows) - 1
            row.frame = context.scene.frame_current + context.scene.frame_subframe
            if settings.source is not None:
                try:
                    rig = _deforming_rig(settings.source)
                except ValueError:
                    return {'FINISHED'}
                row.action, _ = layers.viewport_driving_action(rig)
        return {'FINISHED'}


class SUB_OP_vis_mesh_bake(bpy.types.Operator):
    bl_idname = 'sub.vis_mesh_bake'
    bl_label = 'Bake VIS Meshes'
    bl_description = 'Sample each facial pose into a new mesh bound to the destination rig in its rest pose'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT'

    def execute(self, context):
        settings = context.scene.sub_vis_mesh_bake
        remaps = {}
        try:
            for rule in filter(None, (part.strip() for part in settings.remaps.split(','))):
                origin, _, destination = (value.strip() for value in rule.partition('='))
                if not origin or not destination or origin in remaps:
                    raise ValueError(f'Use a unique Source=Destination pair for each remap. Check {rule!r}.')
                remaps[origin] = destination
            results, folded, trimmed, unweighted = bake_vis_meshes(
                context, settings.source, settings.target,
                [(row.name, row.action, row.slot, row.frame) for row in settings.rows],
                fallback=settings.fallback, remaps=remaps, limit_weights=settings.limit_weights,
            )
        except (RuntimeError, ValueError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        message = f'Baked {len(results)} VIS meshes.'
        if folded:
            message += f' Folded {len(folded)} source groups into {settings.fallback}.'
        if unweighted or trimmed:
            message += f' Assigned fallback to {unweighted} unweighted vertices and limited {trimmed} vertices to four weights.'
        self.report({'WARNING'} if unweighted or trimmed else {'INFO'}, message)
        return {'FINISHED'}


class SUB_PT_vis_mesh_bake(bpy.types.Panel):
    bl_idname = 'SUB_PT_vis_mesh_bake'
    bl_label = 'VIS Mesh Bake'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Ultimate'
    bl_parent_id = 'SUB_PT_model_tools'
    bl_options = {'DEFAULT_CLOSED'}

    def draw_header_preset(self, context):
        from ...core.ui_help import draw_panel_help
        draw_panel_help(self.layout, self)

    def draw(self, context):
        settings = context.scene.sub_vis_mesh_bake
        layout = self.layout
        layout.prop(settings, 'source')
        layout.prop(settings, 'target')
        if settings.target is not None:
            layout.prop_search(settings, 'fallback', settings.target.data, 'bones')
        else:
            layout.prop(settings, 'fallback')
        layout.prop(settings, 'remaps')
        layout.prop(settings, 'limit_weights')
        row = layout.row()
        row.template_list('SUB_UL_vis_mesh_bake_rows', '', settings, 'rows', settings, 'active', rows=3)
        buttons = row.column(align=True)
        buttons.operator('sub.vis_mesh_bake_row', text='', icon='ADD').operation = 'ADD'
        buttons.operator('sub.vis_mesh_bake_row', text='', icon='REMOVE').operation = 'REMOVE'
        if settings.active < len(settings.rows):
            item = settings.rows[settings.active]
            layout.prop(item, 'name')
            layout.prop(item, 'action')
            if item.action is not None and len(item.action.slots) > 1:
                layout.prop_search(item, 'slot', item.action, 'slots')
            layout.prop(item, 'frame')
        layout.operator('sub.vis_mesh_bake', icon='MESH_DATA')


_CLASSES = (
    SUB_PG_vis_mesh_bake_row, SUB_PG_vis_mesh_bake_settings, SUB_UL_vis_mesh_bake_rows,
    SUB_OP_vis_mesh_bake_row, SUB_OP_vis_mesh_bake, SUB_PT_vis_mesh_bake,
)
_registered = []


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
        _registered.append(cls)
    bpy.types.Scene.sub_vis_mesh_bake = PointerProperty(type=SUB_PG_vis_mesh_bake_settings)


def unregister():
    if hasattr(bpy.types.Scene, 'sub_vis_mesh_bake'):
        del bpy.types.Scene.sub_vis_mesh_bake
    while _registered:
        bpy.utils.unregister_class(_registered.pop())
