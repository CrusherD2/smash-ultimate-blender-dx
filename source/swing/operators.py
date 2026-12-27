# BPY Imports
import bpy
from bpy.types import (
    Operator, Context, CopyTransformsConstraint, CopyLocationConstraint, TrackToConstraint, Collection, Object, Mesh, Armature)
from bpy.props import (
    IntProperty, StringProperty, EnumProperty, BoolProperty, FloatProperty, CollectionProperty, PointerProperty, FloatVectorProperty)
# Standard Library Imports
from pathlib import Path
from math import radians, degrees
from mathutils import Vector
# 3rd Party Imports
from ...dependencies import pyprc
# Local Project Imports
from ..model.tools import create_meshes
from ..core.blender_compat import ensure_bone_collection
from ..core.param_labels import add_hash_label, batch_add_hash_labels, deferred_hash_labels, load_param_labels
from .sub_swing_data import *
from .sub_swing_data import _active_chain_and_bone, _BONE_VALUE_PROPS, _BONE_ARRAY_PROPS
import os
import importlib.util
import re

# Global variable to store the active mismatch operator instance
_active_mismatch_operator = None

def add_hash_to_param_labels(hash_value: str, label: str, labels_paths=None):
    """Add a new hash-label pair to the user ParamLabels.csv if it doesn't already exist."""
    return add_hash_label(label, extra_paths=labels_paths or ())

def swing_bone_chain_hash_labels(chain_name: str, start_bone_name: str, end_bone_name: str, bone_names: list) -> list[str]:
    """Labels a swing bone chain needs in ParamLabels.csv, in the order they are written."""
    # Bone names are lowercase as they're used in the PRC; each bone also has a "<bone>col" collision list.
    labels = [chain_name, start_bone_name.lower(), end_bone_name.lower()]
    for bone_name in bone_names:
        labels += [bone_name.lower(), bone_name.lower() + "col"]
    return labels

def save_swing_bone_chain_hashes(chain_name: str, start_bone_name: str, end_bone_name: str, bone_names: list):
    """Save all relevant hashes for a swing bone chain to ParamLabels.csv"""
    for label in swing_bone_chain_hash_labels(chain_name, start_bone_name, end_bone_name, bone_names):
        add_hash_to_param_labels(label, label)

def get_preset_bone_enum_items(self, context):
    """Generate enum items for preset bone selection"""
    global _active_mismatch_operator
    
    items = [('NONE', 'None', 'Skip this target bone', 'X', 0)]
    
    if _active_mismatch_operator:
        for i in range(_active_mismatch_operator.preset_bone_count):
            items.append((str(i), f"Preset Bone {i+1}", f"Apply values from preset bone {i+1}", 'BONE_DATA', i+1))
    
    return items

class SUB_PG_bone_mapping(bpy.types.PropertyGroup):
    """Property group for individual bone mapping"""
    target_bone_name: bpy.props.StringProperty(
        name="Target Bone",
        description="Name of the target bone"
    )
    preset_bone_index: bpy.props.IntProperty(
        name="Preset Bone Index",
        description="Index of preset bone to map from (-1 for none)",
        default=-1,
        min=-1
    )
    preset_bone_selection: bpy.props.EnumProperty(
        name="Preset Bone",
        description="Select which preset bone to map from",
        items=get_preset_bone_enum_items,
        update=lambda self, context: self.update_preset_bone_index(context)
    )
    
    def update_preset_bone_index(self, context):
        """Update the preset_bone_index when the enum selection changes"""
        if self.preset_bone_selection == 'NONE':
            self.preset_bone_index = -1
        else:
            self.preset_bone_index = int(self.preset_bone_selection)

def fill_armature_swing_bones(context):
    ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
    ssd.armature_swing_bones.clear()
    arma_data: bpy.types.Armature = context.object.data
    bone: bpy.types.Bone
    for bone in arma_data.bones:
        if bone.name.startswith('S_') and not bone.name.endswith('_null'):
            armature_swing_bone = ssd.armature_swing_bones.add()
            armature_swing_bone.name = bone.name

def fill_armature_swing_bone_children(context: Context, swing_bone_name: str):
    ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
    ssd.armature_swing_bone_children.clear()
    arma_data: bpy.types.Armature = context.object.data
    start_bone = arma_data.bones.get(swing_bone_name)
    if start_bone is None:
        return
    # Re-add the original back into the list, since a chain of 1 is valid.
    swing_bone_child = ssd.armature_swing_bone_children.add()
    swing_bone_child.name = swing_bone_name
    for bone in start_bone.children_recursive:
        if bone.name.startswith('S_') and not bone.name.endswith('_null'):
            swing_bone_child = ssd.armature_swing_bone_children.add()
            swing_bone_child.name = bone.name

def start_bone_name_update(self, context):
    if self.start_bone_name != '' and context.object and context.object.type == 'ARMATURE':
        fill_armature_swing_bone_children(context, self.start_bone_name)

def is_one_child_only_chain(bone: bpy.types.Bone) -> tuple[bool, bpy.types.Bone]:
    if len(bone.children) == 0:
        return True, None
    if len(bone.children) != 1:
        return False, bone
    return is_one_child_only_chain(bone.children[0])

def is_end_bone_valid(end_bone: bpy.types.Bone) -> bool:
    return len(end_bone.children) == 1


class SUB_OP_add_null_swing_bones(Operator):
    bl_idname = 'sub.add_null_swing_bones'
    bl_label = 'Add Null Swing Bones'
    bl_description = 'Extend each selected terminal swing bone with a matching _null child'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        armature = context.object
        if armature is None or armature.type != 'ARMATURE' or not armature.data.is_editable:
            return False
        if context.mode not in {'EDIT_ARMATURE', 'POSE'}:
            cls.poll_message_set('Switch to Edit or Pose Mode to add null swing bones')
            return False
        return True

    def execute(self, context):
        armature = context.object.data
        in_pose_mode = context.mode == 'POSE'
        if in_pose_mode:
            selected = [bone.bone for bone in context.selected_pose_bones_from_active_object or ()]
            bones = armature.bones
        else:
            bones = armature.edit_bones
            selected = [bone for bone in bones if bone.select and not bone.hide_select and not bone.hide]

        names = {bone.name.casefold() for bone in bones}
        parents = [bone for bone in selected if bone.name.startswith('S_') and not bone.name.endswith('_null')]
        eligible = [bone.name for bone in parents if not bone.children
                    and (bone.name + '_null').casefold() not in names]
        if not eligible:
            self.report({'WARNING'}, 'Select a childless S_ bone with an unused _null name')
            return {'CANCELLED'}

        if in_pose_mode:
            bpy.ops.object.mode_set(mode='EDIT')
        added = 0
        try:
            bones = armature.edit_bones
            for parent_name in eligible:
                parent = bones[parent_name]
                name = parent_name + '_null'
                child = bones.new(name)
                if child.name != name:
                    # Blender truncates long bone names. Keep the required suffix intact.
                    bones.remove(child)
                    continue
                child.head = parent.tail
                child.tail = parent.tail + (parent.tail - parent.head)
                child.roll = parent.roll
                child.parent = parent
                child.use_connect = True
                child.use_deform = False
                for collection_name in ('Swing Bones', 'Null Swing Bones'):
                    ensure_bone_collection(armature, collection_name).assign(child)
                child.color.palette = 'THEME10'
                added += 1
        finally:
            if in_pose_mode:
                bpy.ops.object.mode_set(mode='POSE')

        if not added:
            self.report({'WARNING'}, 'The selected bone names are too long to append _null')
            return {'CANCELLED'}
        skipped = len(parents) - added
        message = f'Added {added} null swing bone(s)'
        if skipped:
            message += f'. Skipped {skipped} with existing children or unavailable _null names'
        self.report({'INFO'}, message)
        return {'FINISHED'}


class SUB_OP_swing_bone_chain_add(Operator):
    bl_description = 'Create a physics chain between the chosen start and end bones'
    bl_idname = 'sub.swing_bone_chain_add'
    bl_label = 'Add Swing Bone Chain'
    bl_options = {'REGISTER', 'UNDO'}

    start_bone_name: StringProperty(name='Start Bone Name', default='', update=start_bone_name_update)
    end_bone_name: StringProperty(name='End Bone Name', default='')

    @classmethod
    def poll(cls, context):
        return bool(context.object and context.object.type == 'ARMATURE')

    def invoke(self, context: Context, event):
        wm = context.window_manager
        self.start_bone_name = ''
        self.end_bone_name = ''
        fill_armature_swing_bones(context)
        return wm.invoke_props_dialog(self)

    def draw(self, context):
        ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        layout = self.layout
        row = layout.row()
        row.prop_search(self, 'start_bone_name', ssd, 'armature_swing_bones', text='Start Bone', icon='BONE_DATA')

        row = layout.row()
        if self.start_bone_name == '':
            row.enabled = False
        row.prop_search(self, 'end_bone_name', ssd, 'armature_swing_bone_children', text='End Bone', icon='BONE_DATA')

    def execute(self, context):
        if any(bone_name == '' for bone_name in (self.start_bone_name, self.end_bone_name)):
            self.report({'ERROR'}, 'Start Bone or End Bone not specified, cancelling.')
            return {'CANCELLED'}
        
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        arma_data: bpy.types.Armature = context.object.data
        start_bone: bpy.types.Bone = arma_data.bones.get(self.start_bone_name)
        end_bone = arma_data.bones.get(self.end_bone_name)
        if start_bone is None:
            self.report({'ERROR'}, f'Somehow the specified start bone {self.start_bone_name} is no longer in the armature.')
            return {'CANCELLED'}
        if end_bone is None:
            self.report({'ERROR'}, f'Somehow the specified end bone {self.end_bone_name} is no longer in the armature.')
            return {'CANCELLED'}

        is_valid_chain, problematic_bone = is_one_child_only_chain(start_bone)
        if not is_valid_chain:
            self.report({'ERROR'}, f"Chain can't start at {start_bone.name}, the bone {problematic_bone.name} has multiple children!")
            return {'CANCELLED'}
        
        end_bone = arma_data.bones.get(self.end_bone_name)
        if not is_end_bone_valid(end_bone):
            self.report({'ERROR'}, f"Chain can't end at {end_bone.name}, that bone has no child! (Add a '_null' swing bone if its the last bone in the chain)")
            return {'CANCELLED'}

        bones_in_chain: list[bpy.types.Bone] = []
        for blender_bone in [start_bone] + start_bone.children_recursive:
            if blender_bone.name == end_bone.children[0].name:
                break
            bones_in_chain.append(blender_bone)

        if end_bone not in bones_in_chain:
            self.report({'ERROR'}, f'Somehow the specified end bone {end_bone.name} was not a child of {start_bone.name}')
            return {'CANCELLED'}
        
        for blender_bone in bones_in_chain:
            sub_blender_bone_data: SUB_PG_blender_bone_data = blender_bone.sub_swing_blender_bone_data
            chain_index = sub_blender_bone_data.swing_bone_chain_index
            if chain_index != -1:
                self.report({'ERROR'}, f"Chain can't contain {blender_bone.name}, that bone is already in the swing bone chain '{sub_swing_data.swing_bone_chains[chain_index].name}'")
                return {'CANCELLED'}


        new_chain: SUB_PG_swing_bone_chain = sub_swing_data.swing_bone_chains.add()
        new_chain.name = self.start_bone_name[2:].lower()
        new_chain.start_bone_name = self.start_bone_name
        new_chain.end_bone_name = self.end_bone_name
        new_chain_index = sub_swing_data.swing_bone_chains.find(new_chain.name)

        master_collection: Collection = get_swing_mesh_master_collection(context, context.object)
        master_collection_props: SUB_PG_sub_swing_master_collection_props = master_collection.sub_swing_collection_props
        chain_collection = new_swing_collection(new_chain.name)
        chain_swing_bones_collection = new_swing_collection(f'{new_chain.name} swing bones')
        chain_collision_collection = new_swing_collection(f'{new_chain.name} collisions')
        master_collection_props.swing_chains_collection.children.link(chain_collection)
        chain_collection.children.link(chain_swing_bones_collection)
        chain_collection.children.link(chain_collision_collection)

        for bone_index, blender_bone in enumerate(bones_in_chain):
            new_swing_bone: SUB_PG_swing_bone = new_chain.swing_bones.add()
            new_swing_bone.name = blender_bone.name
            sub_blender_bone_data: SUB_PG_blender_bone_data = blender_bone.sub_swing_blender_bone_data
            sub_blender_bone_data.swing_bone_chain_index = sub_swing_data.swing_bone_chains.find(new_chain.name)
            sub_blender_bone_data.swing_bone_index = bone_index
            cap = create_meshes.make_capsule_object(
                new_swing_bone.name,
                new_swing_bone.collision_size[0],
                new_swing_bone.collision_size[1],
                (0,0,0),
                (0,0,0),
                blender_bone,
                blender_bone.children[0],
            )
            new_swing_bone.blender_object = cap
            parent_swing_bone_collision(context.object, cap, new_chain_index, bone_index)
            chain_swing_bones_collection.objects.link(cap)
            swing_bone_collision_collection = new_swing_collection(f'{new_chain.name} {new_swing_bone.name} collisions')
            chain_collision_collection.children.link(swing_bone_collision_collection)
        sub_swing_data.active_swing_bone_chain_index = len(sub_swing_data.swing_bone_chains)-1

        # Save hashes to ParamLabels.csv
        bone_names = [bone.name for bone in bones_in_chain]
        save_swing_bone_chain_hashes(new_chain.name, new_chain.start_bone_name, new_chain.end_bone_name, bone_names)
        self.report({'INFO'}, f"Created swing bone chain '{new_chain.name}' and saved hashes to ParamLabels.csv")

        return {'FINISHED'}

class SUB_OP_swing_bone_chain_auto_detect(Operator):
    bl_idname = 'sub.swing_bone_chain_auto_detect'
    bl_label = 'Auto-Detect Swing Bone Chains'
    bl_description = 'Automatically detect and add all valid swing bone chains from the armature'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if not context.object:
            return False
        return context.object.type == 'ARMATURE'

    def execute(self, context):
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        arma_data: bpy.types.Armature = context.object.data
        
        detected_chains = []
        chains_added = 0
        chains_skipped = 0
        # Written in one batch at the end: each separate write re-reads the whole ~90k-row CSV.
        hash_labels: list[str] = []
        
        # Find all potential start bones (S_ bones that aren't already in chains and don't have S_ parents)
        potential_start_bones = []
        for bone in arma_data.bones:
            if not bone.name.startswith('S_') or bone.name.endswith('_null'):
                continue
                
            # Skip if already in a chain
            if bone.sub_swing_blender_bone_data.swing_bone_chain_index != -1:
                continue
                
            # Check if this bone has a parent that's also an S_ bone (not a root)
            is_chain_start = True
            if bone.parent:
                if bone.parent.name.startswith('S_') and not bone.parent.name.endswith('_null'):
                    is_chain_start = False
            
            if is_chain_start:
                potential_start_bones.append(bone)
        
        # For each potential start bone, try to detect a complete chain
        for start_bone in potential_start_bones:
            chain_info = self.detect_chain_from_start_bone(start_bone, arma_data)
            if chain_info:
                detected_chains.append(chain_info)
        
        # Create chains for all detected valid chains
        for chain_info in detected_chains:
            start_bone, end_bone, bones_in_chain = chain_info
            
            # Double-check that none of the bones are already in a chain
            bones_already_used = False
            for bone in bones_in_chain:
                if bone.sub_swing_blender_bone_data.swing_bone_chain_index != -1:
                    bones_already_used = True
                    break
            
            if bones_already_used:
                chains_skipped += 1
                continue
            
            # Create the chain using the same logic as manual creation
            try:
                new_chain: SUB_PG_swing_bone_chain = sub_swing_data.swing_bone_chains.add()
                # Same unique name as the rename hook gives, minus its per-chain CSV write; the batch below saves it.
                new_chain['name'] = start_bone.name[2:].lower()  # Remove 'S_' prefix
                if not is_entry_name_unique_in_collection_property(new_chain, sub_swing_data.swing_bone_chains):
                    new_chain['name'] = get_unique_name_for_entry_in_collection_property(new_chain, sub_swing_data.swing_bone_chains)
                new_chain.start_bone_name = start_bone.name
                new_chain.end_bone_name = end_bone.name
                new_chain_index = sub_swing_data.swing_bone_chains.find(new_chain.name)

                # Create collections
                master_collection: Collection = get_swing_mesh_master_collection(context, context.object)
                master_collection_props: SUB_PG_sub_swing_master_collection_props = master_collection.sub_swing_collection_props
                chain_collection = new_swing_collection(new_chain.name)
                chain_swing_bones_collection = new_swing_collection(f'{new_chain.name} swing bones')
                chain_collision_collection = new_swing_collection(f'{new_chain.name} collisions')
                master_collection_props.swing_chains_collection.children.link(chain_collection)
                chain_collection.children.link(chain_swing_bones_collection)
                chain_collection.children.link(chain_collision_collection)

                # Add swing bones to the chain
                for bone_index, blender_bone in enumerate(bones_in_chain):
                    new_swing_bone: SUB_PG_swing_bone = new_chain.swing_bones.add()
                    new_swing_bone.name = blender_bone.name
                    sub_blender_bone_data: SUB_PG_blender_bone_data = blender_bone.sub_swing_blender_bone_data
                    sub_blender_bone_data.swing_bone_chain_index = new_chain_index
                    sub_blender_bone_data.swing_bone_index = bone_index
                    
                    # Create collision mesh
                    cap = create_meshes.make_capsule_object(
                        new_swing_bone.name,
                        new_swing_bone.collision_size[0],
                        new_swing_bone.collision_size[1],
                        (0,0,0),
                        (0,0,0),
                        blender_bone,
                        blender_bone.children[0],
                    )
                    new_swing_bone.blender_object = cap
                    parent_swing_bone_collision(context.object, cap, new_chain_index, bone_index)
                    chain_swing_bones_collection.objects.link(cap)
                    swing_bone_collision_collection = new_swing_collection(f'{new_chain.name} {new_swing_bone.name} collisions')
                    chain_collision_collection.children.link(swing_bone_collision_collection)
                
                bone_names = [bone.name for bone in bones_in_chain]
                hash_labels += swing_bone_chain_hash_labels(new_chain.name, new_chain.start_bone_name, new_chain.end_bone_name, bone_names)

                chains_added += 1
                
            except Exception as e:
                self.report({'WARNING'}, f"Failed to create chain starting from {start_bone.name}: {str(e)}")
                chains_skipped += 1
        
        if hash_labels:
            _added, _skipped, _files, error = batch_add_hash_labels(hash_labels)
            if error:
                self.report({'WARNING'}, f"Could not save chain names to ParamLabels.csv: {error}")

        # Set active chain to the last added one
        if chains_added > 0:
            sub_swing_data.active_swing_bone_chain_index = len(sub_swing_data.swing_bone_chains) - 1
        
        # Report results
        if chains_added > 0:
            self.report({'INFO'}, f"Successfully detected and added {chains_added} swing bone chain(s). {chains_skipped} skipped.")
        else:
            self.report({'INFO'}, "No new swing bone chains detected.")
        
        return {'FINISHED'}
    
    def detect_chain_from_start_bone(self, start_bone: bpy.types.Bone, arma_data: bpy.types.Armature):
        """
        Detect a complete swing bone chain starting from the given bone.
        Returns (start_bone, end_bone, bones_in_chain) if valid, None otherwise.
        """
        # Check if the chain is linear (each bone has only one child)
        is_valid_chain, problematic_bone = is_one_child_only_chain(start_bone)
        if not is_valid_chain:
            return None
        
        # Find the end bone by following the chain
        current_bone = start_bone
        bones_in_chain = [start_bone]
        
        # Follow the chain until we find a valid end bone
        while current_bone.children:
            if len(current_bone.children) != 1:
                return None  # Invalid chain structure
            
            child_bone = current_bone.children[0]
            
            # Check if this child is a valid end bone (has a _null child or no children)
            if child_bone.name.startswith('S_'):
                if child_bone.name.endswith('_null'):
                    # Don't include the _null bone in the chain, but it's a valid end marker
                    end_bone = current_bone
                    break
                else:
                    # Continue the chain
                    bones_in_chain.append(child_bone)
                    current_bone = child_bone
            else:
                # Non-S_ bone found - current_bone is the end
                end_bone = current_bone
                break
        else:
            # No children found - current_bone is the end
            end_bone = current_bone
        
        # Validate that we have at least one bone and a valid end
        if len(bones_in_chain) == 0:
            return None
        
        # Check if the end bone is valid (has a child - either _null or non-S_)
        if not is_end_bone_valid(end_bone):
            return None
        
        return (start_bone, end_bone, bones_in_chain)

def _remove_preview_object(obj):
    if obj is None:
        return
    try:
        mesh = obj.data if obj.type == 'MESH' else None
        bpy.data.objects.remove(obj, do_unlink=True)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    except (ReferenceError, RuntimeError):
        pass


def _sync_linked_chain_indices(ssd: SUB_PG_sub_swing_data):
    for ci, chain in enumerate(ssd.swing_bone_chains):
        for bi, sb in enumerate(chain.swing_bones):
            obj = sb.blender_object
            if obj is not None and obj.data is not None:
                linked = obj.data.sub_swing_data_linked_mesh
                linked.swing_chain_index = ci
                linked.swing_bone_index = bi


def _sync_linked_shape_indices(collection):
    for idx, item in enumerate(collection):
        obj = getattr(item, 'blender_object', None)
        if obj is not None and obj.data is not None:
            obj.data.sub_swing_data_linked_mesh.collision_collection_index = idx


class SUB_OP_swing_bone_chain_remove(Operator):
    bl_description = 'Delete the selected physics chain from the swing data'
    bl_idname = 'sub.swing_bone_chain_remove'
    bl_label = 'Remove Swing Bone Chain'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        try:
            sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        except Exception:
            return False
        return 0 <= sub_swing_data.active_swing_bone_chain_index < len(sub_swing_data.swing_bone_chains)

    def execute(self, context):
        arma_data: bpy.types.Armature = context.object.data
        sub_swing_data: SUB_PG_sub_swing_data = arma_data.sub_swing_data
        active_index = sub_swing_data.active_swing_bone_chain_index
        if not (0 <= active_index < len(sub_swing_data.swing_bone_chains)):
            return {'CANCELLED'}
        chain = sub_swing_data.swing_bone_chains[active_index]
        for swing_bone in chain.swing_bones:
            _remove_preview_object(swing_bone.blender_object)
        for bone in arma_data.bones:
            sub_blender_bone_data: SUB_PG_blender_bone_data = bone.sub_swing_blender_bone_data
            if sub_blender_bone_data.swing_bone_chain_index == active_index:
                sub_blender_bone_data.swing_bone_chain_index = -1
                sub_blender_bone_data.swing_bone_index = -1
            elif sub_blender_bone_data.swing_bone_chain_index > active_index:
                sub_blender_bone_data.swing_bone_chain_index -= 1

        sub_swing_data.swing_bone_chains.remove(active_index)
        _sync_linked_chain_indices(sub_swing_data)
        sub_swing_data.active_swing_bone_chain_index = max(0, min(active_index, len(sub_swing_data.swing_bone_chains) - 1))
        return {'FINISHED'}


class SUB_OP_swing_bone_chain_length_edit(Operator):
    bl_description = 'Change the start and end bones of the selected physics chain'
    bl_idname = 'sub.swing_bone_chain_length_edit'
    bl_label = 'Edit Start/End of Swing Bone Chain'
    bl_options = {'REGISTER', 'UNDO'}

    start_bone_name: StringProperty(name='Start Bone Name', default='', update=start_bone_name_update)
    end_bone_name: StringProperty(name='End Bone Name', default='')

    @classmethod
    def poll(cls, context):
        obj = getattr(context, 'object', None)
        if obj is None or obj.type != 'ARMATURE':
            return False
        ssd = obj.data.sub_swing_data
        return 0 <= ssd.active_swing_bone_chain_index < len(ssd.swing_bone_chains)

    def invoke(self, context: Context, event):
        ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        chain = ssd.swing_bone_chains[ssd.active_swing_bone_chain_index]
        fill_armature_swing_bones(context)
        self.start_bone_name = chain.start_bone_name
        if self.start_bone_name:
            fill_armature_swing_bone_children(context, self.start_bone_name)
        self.end_bone_name = chain.end_bone_name
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        layout = self.layout
        row = layout.row()
        row.prop_search(self, 'start_bone_name', ssd, 'armature_swing_bones', text='Start Bone', icon='BONE_DATA')
        row = layout.row()
        if not self.start_bone_name:
            row.enabled = False
        row.prop_search(self, 'end_bone_name', ssd, 'armature_swing_bone_children', text='End Bone', icon='BONE_DATA')

    def execute(self, context):
        if not self.start_bone_name or not self.end_bone_name:
            self.report({'ERROR'}, 'Start Bone or End Bone not specified.')
            return {'CANCELLED'}
        arma_obj = context.object
        arma_data: bpy.types.Armature = arma_obj.data
        ssd: SUB_PG_sub_swing_data = arma_data.sub_swing_data
        chain_index = ssd.active_swing_bone_chain_index
        if not (0 <= chain_index < len(ssd.swing_bone_chains)):
            return {'CANCELLED'}
        chain = ssd.swing_bone_chains[chain_index]

        start_bone = arma_data.bones.get(self.start_bone_name)
        end_bone = arma_data.bones.get(self.end_bone_name)
        if start_bone is None or end_bone is None:
            self.report({'ERROR'}, 'Start Bone or End Bone was not found in the armature.')
            return {'CANCELLED'}
        is_valid_chain, problematic_bone = is_one_child_only_chain(start_bone)
        if not is_valid_chain:
            self.report({'ERROR'}, f"Chain can't start at {start_bone.name}, the bone {problematic_bone.name} has multiple children!")
            return {'CANCELLED'}
        if not is_end_bone_valid(end_bone):
            self.report({'ERROR'}, f"Chain can't end at {end_bone.name}, that bone has no child! (Add a '_null' swing bone if it's the last bone in the chain)")
            return {'CANCELLED'}

        bones_in_chain: list[bpy.types.Bone] = []
        for blender_bone in [start_bone] + start_bone.children_recursive:
            if blender_bone.name == end_bone.children[0].name:
                break
            bones_in_chain.append(blender_bone)
        if end_bone not in bones_in_chain:
            self.report({'ERROR'}, f'End bone {end_bone.name} is not a descendant of {start_bone.name}.')
            return {'CANCELLED'}

        for blender_bone in bones_in_chain:
            other_idx = blender_bone.sub_swing_blender_bone_data.swing_bone_chain_index
            if other_idx != -1 and other_idx != chain_index:
                other_name = ssd.swing_bone_chains[other_idx].name if 0 <= other_idx < len(ssd.swing_bone_chains) else str(other_idx)
                self.report({'ERROR'}, f"Chain can't contain {blender_bone.name}, that bone is already in chain '{other_name}'.")
                return {'CANCELLED'}

        # Preserve existing physics settings & collisions by bone name.
        saved = {}
        for old_bone in chain.swing_bones:
            saved[old_bone.name] = (
                {
                    prop: tuple(getattr(old_bone, prop)) if prop in _BONE_ARRAY_PROPS else getattr(old_bone, prop)
                    for prop in _BONE_VALUE_PROPS
                },
                [(c.collision_type, c.collision_index) for c in old_bone.collisions],
            )
            _remove_preview_object(old_bone.blender_object)

        for bone in arma_data.bones:
            if bone.sub_swing_blender_bone_data.swing_bone_chain_index == chain_index:
                bone.sub_swing_blender_bone_data.swing_bone_chain_index = -1
                bone.sub_swing_blender_bone_data.swing_bone_index = -1

        chain.swing_bones.clear()
        chain.start_bone_name = self.start_bone_name
        chain.end_bone_name = self.end_bone_name

        master_collection = get_swing_mesh_master_collection(context, arma_obj)
        master_props = master_collection.sub_swing_collection_props
        target_coll = master_props.swing_chains_collection
        for child_coll in target_coll.children:
            if child_coll.name == chain.name:
                for sub_coll in child_coll.children:
                    if sub_coll.name.endswith('swing bones'):
                        target_coll = sub_coll
                        break
                break

        for bone_index, blender_bone in enumerate(bones_in_chain):
            new_bone = chain.swing_bones.add()
            new_bone.name = blender_bone.name
            if blender_bone.name in saved:
                vals, cols = saved[blender_bone.name]
                for prop, val in vals.items():
                    setattr(new_bone, prop, val)
                for ctype, cidx in cols:
                    entry = new_bone.collisions.add()
                    entry.collision_type = ctype
                    entry.collision_index = cidx
            blender_bone.sub_swing_blender_bone_data.swing_bone_chain_index = chain_index
            blender_bone.sub_swing_blender_bone_data.swing_bone_index = bone_index
            cap = create_meshes.make_capsule_object(
                new_bone.name,
                new_bone.collision_size[0],
                new_bone.collision_size[1],
                (0, 0, 0),
                (0, 0, 0),
                blender_bone,
                blender_bone.children[0],
            )
            new_bone.blender_object = cap
            parent_swing_bone_collision(arma_obj, cap, chain_index, bone_index)
            target_coll.objects.link(cap)

        chain.active_swing_bone_index = max(0, min(chain.active_swing_bone_index, len(chain.swing_bones) - 1))
        save_swing_bone_chain_hashes(chain.name, chain.start_bone_name, chain.end_bone_name, [b.name for b in bones_in_chain])
        self.report({'INFO'}, f"Updated chain '{chain.name}' ({len(bones_in_chain)} bone(s))")
        return {'FINISHED'}


def _unassigned_collisions_enum(context, collision_type: str, collection_attr: str):
    ssd, _, active_bone = _active_chain_and_bone(context)
    if ssd is None or active_bone is None:
        return []
    existing_indices = {c.collision_index for c in active_bone.collisions if c.collision_type == collision_type}
    return [(s.name, s.name, s.name) for index, s in enumerate(getattr(ssd, collection_attr)) if index not in existing_indices]


def _can_add_collision_type(cls, context, collision_type: str, collection_attr: str, label: str) -> bool:
    ssd, _, active_bone = _active_chain_and_bone(context)
    if ssd is None or active_bone is None:
        return False
    shapes = getattr(ssd, collection_attr)
    if len(shapes) == 0:
        cls.poll_message_set(f'No {label} collision shapes exist yet')
        return False
    existing_indices = {c.collision_index for c in active_bone.collisions if c.collision_type == collision_type}
    if len(existing_indices) >= len(shapes):
        cls.poll_message_set(f'All {label} collision shapes are already assigned to this bone')
        return False
    return True


def _assign_collision_by_name(operator, context, collision_type: str, collection_attr: str, name: str):
    ssd, _, active_bone = _active_chain_and_bone(context)
    if ssd is None or active_bone is None:
        return {'CANCELLED'}
    index = getattr(ssd, collection_attr).find(name)
    if index < 0:
        operator.report({'WARNING'}, f'Collision shape "{name}" was not found')
        return {'CANCELLED'}
    if any(c.collision_type == collision_type and c.collision_index == index for c in active_bone.collisions):
        return {'CANCELLED'}
    new_collision: SUB_PG_swing_bone_collision = active_bone.collisions.add()
    new_collision.collision_type = collision_type
    new_collision.collision_index = index
    active_bone.active_collision_index = len(active_bone.collisions) - 1
    return {'FINISHED'}


def get_spheres_enum(self, context):
    return _unassigned_collisions_enum(context, 'SPHERE', 'spheres')

class SUB_OP_swing_bone_collision_add_sphere(Operator):
    bl_description = 'Assign a sphere collision to the selected swing bone'
    bl_idname = 'sub.swing_bone_collision_add_sphere'
    bl_label = 'Add Swing Bone Sphere Collision'
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = 'sphere'
    
    sphere: EnumProperty(items=get_spheres_enum)

    @classmethod
    def poll(cls, context):
        return _can_add_collision_type(cls, context, 'SPHERE', 'spheres', 'sphere')

    def invoke(self, context: Context, event):
        context.window_manager.invoke_search_popup(self)
        return {'FINISHED'}

    def execute(self, context):
        return _assign_collision_by_name(self, context, 'SPHERE', 'spheres', self.sphere)

def get_ovals_enum(self, context):
    return _unassigned_collisions_enum(context, 'OVAL', 'ovals')

class SUB_OP_swing_bone_collision_add_oval(Operator):
    bl_description = 'Assign an oval collision to the selected swing bone'
    bl_idname = 'sub.swing_bone_collision_add_oval'
    bl_label = 'Add Swing Bone Oval Collision'
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = 'oval'
    
    oval: EnumProperty(items=get_ovals_enum)

    @classmethod
    def poll(cls, context):
        return _can_add_collision_type(cls, context, 'OVAL', 'ovals', 'oval')
        
    def invoke(self, context: Context, event):
        context.window_manager.invoke_search_popup(self)
        return {'FINISHED'}

    def execute(self, context):
        return _assign_collision_by_name(self, context, 'OVAL', 'ovals', self.oval)

def get_ellipsoids_enum(self, context):
    return _unassigned_collisions_enum(context, 'ELLIPSOID', 'ellipsoids')

class SUB_OP_swing_bone_collision_add_ellipsoid(Operator):
    bl_description = 'Assign an ellipsoid collision to the selected swing bone'
    bl_idname = 'sub.swing_bone_collision_add_ellipsoid'
    bl_label = 'Add Swing Bone Ellipsoid Collision'
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = 'ellipsoid'
    
    ellipsoid: EnumProperty(items=get_ellipsoids_enum)

    @classmethod
    def poll(cls, context):
        return _can_add_collision_type(cls, context, 'ELLIPSOID', 'ellipsoids', 'ellipsoid')
        
    def invoke(self, context: Context, event):
        context.window_manager.invoke_search_popup(self)
        return {'FINISHED'}

    def execute(self, context):
        return _assign_collision_by_name(self, context, 'ELLIPSOID', 'ellipsoids', self.ellipsoid)

def get_capsules_enum(self, context):
    return _unassigned_collisions_enum(context, 'CAPSULE', 'capsules')

class SUB_OP_swing_bone_collision_add_capsule(Operator):
    bl_description = 'Assign a capsule collision to the selected swing bone'
    bl_idname = 'sub.swing_bone_collision_add_capsule'
    bl_label = 'Add Swing Bone Capsule Collision'
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = 'capsule'
    
    capsule: EnumProperty(items=get_capsules_enum)

    @classmethod
    def poll(cls, context):
        return _can_add_collision_type(cls, context, 'CAPSULE', 'capsules', 'capsule')

    def invoke(self, context: Context, event):
        context.window_manager.invoke_search_popup(self)
        return {'FINISHED'}

    def execute(self, context):
        return _assign_collision_by_name(self, context, 'CAPSULE', 'capsules', self.capsule)

def get_planes_enum(self, context):
    return _unassigned_collisions_enum(context, 'PLANE', 'planes')

class SUB_OP_swing_bone_collision_add_plane(Operator):
    bl_description = 'Assign a plane collision to the selected swing bone'
    bl_idname = 'sub.swing_bone_collision_add_plane'
    bl_label = 'Add Swing Bone Plane Collision'
    bl_options = {'REGISTER', 'UNDO'}
    bl_property = 'plane'
    
    plane: EnumProperty(items=get_planes_enum)

    @classmethod
    def poll(cls, context):
        return _can_add_collision_type(cls, context, 'PLANE', 'planes', 'plane')

    def invoke(self, context: Context, event):
        context.window_manager.invoke_search_popup(self)
        return {'FINISHED'}

    def execute(self, context):
        return _assign_collision_by_name(self, context, 'PLANE', 'planes', self.plane)

class SUB_OP_swing_bone_collision_remove(Operator):
    bl_description = 'Remove the selected collision assignment from this swing bone'
    bl_idname = 'sub.swing_bone_collision_remove'
    bl_label = 'Remove Swing Bone Collision'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        _, _, active_bone = _active_chain_and_bone(context)
        return active_bone is not None and 0 <= active_bone.active_collision_index < len(active_bone.collisions)

    def execute(self, context):
        _, _, active_bone = _active_chain_and_bone(context)
        if active_bone is None or not (0 <= active_bone.active_collision_index < len(active_bone.collisions)):
            return {'CANCELLED'}
        i = active_bone.active_collision_index
        active_bone.collisions.remove(i)
        active_bone.active_collision_index = max(0, min(i, len(active_bone.collisions) - 1))
        return {'FINISHED'} 


def _default_bone_name(context: Context) -> str:
    bone = context.active_bone
    return bone.name if bone is not None else ''


def _default_end_bone_name(context: Context) -> str:
    bone = context.object.data.bones.get(_default_bone_name(context))
    return bone.children[0].name if bone is not None and bone.children else ''


def _unique_shape_name(collection, base: str, extra_collections=()) -> str:
    if not base:
        return ''
    existing = {item.name for item in collection}
    for extra in extra_collections:
        existing.update(item.name for item in extra)
    name, suffix = base, 1
    while name in existing:
        name, suffix = f'{base}_{suffix}', suffix + 1
    return name


def _unique_collision_name(ssd: SUB_PG_sub_swing_data, base: str) -> str:
    return _unique_shape_name(
        ssd.spheres, base, (ssd.ovals, ssd.ellipsoids, ssd.capsules, ssd.planes)
    )


def _active_swing_target(context: Context):
    _, chain, bone = _active_chain_and_bone(context)
    return chain, bone


def _dialog_layout(operator: Operator):
    layout = operator.layout.column()
    layout.use_property_split = True
    layout.use_property_decorate = False
    return layout


def _draw_attach_options(operator: Operator, layout, context: Context):
    chain, bone = _active_swing_target(context)
    if bone is None:
        return
    layout.separator()
    col = layout.column(heading='Collide With')
    col.prop(operator, 'attach_to_bone', text=bone.name)
    col.prop(operator, 'attach_to_chain', text=f'Whole Chain {chain.name}')


def _attach_new_shape(operator: Operator, context: Context, collision_type: str, index: int):
    chain, bone = _active_swing_target(context)
    if bone is None:
        return
    if operator.attach_to_chain:
        targets = list(chain.swing_bones)
    elif operator.attach_to_bone:
        targets = [bone]
    else:
        return
    add_collision_to_bones(targets, collision_type, index)


def add_collision_to_bones(bones, collision_type: str, index: int) -> int:
    added = 0
    for target in bones:
        if any(c.collision_type == collision_type and c.collision_index == index for c in target.collisions):
            continue
        entry = target.collisions.add()
        entry.collision_type = collision_type
        entry.collision_index = index
        added += 1
    return added


class SUB_OT_swing_shape_attach(Operator):
    bl_idname = 'sub.swing_shape_attach'
    bl_label = 'Collide With Shape'
    bl_description = 'Make the selected swing bone, or its whole chain, collide with this shape'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    shape_type: EnumProperty(items=collision_types)
    index: IntProperty(min=0)
    whole_chain: BoolProperty(name='Whole Chain', default=False)

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == 'ARMATURE'

    def execute(self, context):
        chain, bone = _active_swing_target(context)
        if bone is None:
            self.report({'WARNING'}, 'Select a swing bone first')
            return {'CANCELLED'}
        ssd = context.object.data.sub_swing_data
        coll_name = SHAPE_COLLECTIONS.get(self.shape_type)
        if not coll_name or not (0 <= self.index < len(getattr(ssd, coll_name))):
            self.report({'WARNING'}, 'Selected collision shape no longer exists')
            return {'CANCELLED'}
        targets = list(chain.swing_bones) if self.whole_chain else [bone]
        added = add_collision_to_bones(targets, self.shape_type, self.index)
        self.report({'INFO'}, f'{added} swing bone{"" if added == 1 else "s"} now collide with this shape')
        return {'FINISHED'}


# (draft field, add-operator property) per shape type, in the order the form shows them.
DRAFT_OP_FIELDS = {
    'SPHERE': (('bone_name', 'bone_name'), ('name', 'sphere_name'), ('offset', 'offset'), ('radius', 'radius')),
    'OVAL': (('start_bone_name', 'start_bone_name'), ('end_bone_name', 'end_bone_name'), ('name', 'oval_name'),
             ('radius', 'radius'), ('start_offset', 'start_offset'), ('end_offset', 'end_offset')),
    'ELLIPSOID': (('bone_name', 'bone_name'), ('name', 'ellipsoid_name'), ('offset', 'offset'),
                  ('rotation', 'rotation'), ('scale', 'scale')),
    'CAPSULE': (('start_bone_name', 'start_bone_name'), ('end_bone_name', 'end_bone_name'), ('name', 'capsule_name'),
                ('start_offset', 'start_offset'), ('end_offset', 'end_offset'),
                ('start_radius', 'start_radius'), ('end_radius', 'end_radius')),
    'PLANE': (('bone_name', 'bone_name'), ('name', 'plane_name'), ('nx', 'nx'), ('ny', 'ny'), ('nz', 'nz'),
              ('distance', 'distance')),
    'CONNECTION': (('start_bone_name', 'start_bone_name'), ('end_bone_name', 'end_bone_name'),
                   ('radius', 'radius'), ('length', 'length')),
}
SHAPE_COLLECTIONS = {'SPHERE': 'spheres', 'OVAL': 'ovals', 'ELLIPSOID': 'ellipsoids', 'CAPSULE': 'capsules', 'PLANE': 'planes'}


def shape_defaults(context: Context, kind: str) -> dict:
    """Starting values for a new shape, keyed by draft field."""
    zero = (0.0, 0.0, 0.0)
    if kind == 'CONNECTION':
        fill_armature_swing_bones(context)
        return {'start_bone_name': '', 'end_bone_name': '', 'radius': 1.0, 'length': 1.0}
    ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
    bone = _default_bone_name(context)
    values = {'name': _unique_collision_name(ssd, bone.lower())}
    if kind in {'OVAL', 'CAPSULE'}:
        values.update(start_bone_name=bone, end_bone_name=_default_end_bone_name(context), start_offset=zero, end_offset=zero)
    else:
        values['bone_name'] = bone
    values.update({
        'SPHERE': {'offset': zero, 'radius': 1.0},
        'OVAL': {'radius': 1.0},
        'ELLIPSOID': {'offset': zero, 'rotation': zero, 'scale': (1.0, 1.0, 1.0)},
        'CAPSULE': {'start_radius': 1.0, 'end_radius': 1.0},
        'PLANE': {'nx': 1.0, 'ny': 1.0, 'nz': 1.0, 'distance': 1.0},
    }[kind])
    return values


def apply_shape_defaults(target, context: Context, kind: str, use_draft_names: bool = False):
    defaults = shape_defaults(context, kind)
    for draft_field, op_field in DRAFT_OP_FIELDS[kind]:
        setattr(target, draft_field if use_draft_names else op_field, defaults[draft_field])
    if kind != 'CONNECTION':
        target.attach_to_bone, target.attach_to_chain = True, False


def _plain(value):
    return value if isinstance(value, (str, int, float, bool)) else tuple(value)


class SUB_OT_swing_shape_add_start(Operator):
    bl_idname = 'sub.swing_shape_add_start'
    bl_label = 'Add Collision Shape'
    bl_description = 'Fill in a new collision shape below the list'
    bl_options = {'INTERNAL'}

    shape_type: EnumProperty(items=SHAPE_TYPE_ITEMS)

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == 'ARMATURE'

    def execute(self, context):
        draft = context.object.data.sub_swing_data.shape_draft
        apply_shape_defaults(draft, context, self.shape_type, use_draft_names=True)
        draft.adding = self.shape_type
        return {'FINISHED'}


class SUB_OT_swing_shape_add_cancel(Operator):
    bl_idname = 'sub.swing_shape_add_cancel'
    bl_label = 'Cancel'
    bl_description = 'Discard this new collision shape'
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return context.object is not None and context.object.type == 'ARMATURE'

    def execute(self, context):
        context.object.data.sub_swing_data.shape_draft.adding = 'NONE'
        return {'FINISHED'}


class SUB_OT_swing_shape_add_confirm(Operator):
    bl_idname = 'sub.swing_shape_add_confirm'
    bl_label = 'Add Collision Shape'
    bl_description = 'Create this collision shape'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return (context.object is not None and context.object.type == 'ARMATURE'
                and context.object.data.sub_swing_data.shape_draft.adding != 'NONE')

    def execute(self, context):
        draft = context.object.data.sub_swing_data.shape_draft
        kind = draft.adding
        kwargs = {op_field: _plain(getattr(draft, draft_field)) for draft_field, op_field in DRAFT_OP_FIELDS[kind]}
        if kind != 'CONNECTION':
            kwargs.update(attach_to_bone=draft.attach_to_bone, attach_to_chain=draft.attach_to_chain)
        else:
            kwargs['recursive'] = draft.recursive
        add = getattr(bpy.ops.sub, f'swing_data_{kind.lower()}_add')
        try:
            result = add('EXEC_DEFAULT', **kwargs)
        except RuntimeError as error:
            self.report({'ERROR'}, f'Could not add the shape: {error}')
            return {'CANCELLED'}
        if result != {'FINISHED'}:
            self.report({'WARNING'}, 'Choose the bone(s) for this shape first')
            return {'CANCELLED'}
        draft.adding = 'NONE'
        return {'FINISHED'}


class SUB_OT_swing_draft_pick_active_bone(Operator):
    bl_idname = 'sub.swing_draft_pick_active_bone'
    bl_label = 'Use Active Bone'
    bl_description = 'Fill this field with the active (last selected) bone'
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    field: EnumProperty(items=(
        ('bone_name', 'Bone', ''), ('start_bone_name', 'Start Bone', ''), ('end_bone_name', 'End Bone', '')))

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj is not None and obj.type == 'ARMATURE' and obj.data.bones.active is not None

    def execute(self, context):
        arm_data = context.object.data
        ssd = arm_data.sub_swing_data
        name = arm_data.bones.active.name
        if ssd.shape_draft.adding == 'CONNECTION' and not any(
                swing_bone.name == name for chain in ssd.swing_bone_chains for swing_bone in chain.swing_bones):
            self.report({'WARNING'}, f'{name} is not a swing bone; connections join swing bones')
            return {'CANCELLED'}
        setattr(ssd.shape_draft, self.field, name)
        return {'FINISHED'}


SHAPE_INDEX_PROPS = {
    'SPHERE': 'active_sphere_index', 'OVAL': 'active_oval_index',
    'ELLIPSOID': 'active_ellipsoid_index', 'CAPSULE': 'active_capsule_index',
    'PLANE': 'active_plane_index', 'CONNECTION': 'active_connection_index',
}


def select_swing_bone_in_lists(ssd, bone) -> str | None:
    """Select the chain and swing bone matching an armature bone. Returns why it couldn't, or None."""
    if not bone.name.startswith('S_'):
        return f'{bone.name} is not a swing bone (swing bone names start with S_)'
    if bone.name.endswith('_null'):
        return f'{bone.name} is the null end bone of a chain and has no swing settings'
    data = bone.sub_swing_blender_bone_data
    chain_index, bone_index = data.swing_bone_chain_index, data.swing_bone_index
    chains = ssd.swing_bone_chains
    stored_ok = (0 <= chain_index < len(chains) and 0 <= bone_index < len(chains[chain_index].swing_bones)
                 and chains[chain_index].swing_bones[bone_index].name == bone.name)
    if not stored_ok:
        # The stored indices go stale when chains are removed or reordered, so fall back to a name search.
        found = next(((ci, bi) for ci, chain in enumerate(chains)
                      for bi, swing_bone in enumerate(chain.swing_bones) if swing_bone.name == bone.name), None)
        if found is None:
            return f'{bone.name} is not in a swing bone chain yet'
        chain_index, bone_index = found
    ssd.active_swing_bone_chain_index = chain_index
    chains[chain_index].active_swing_bone_index = bone_index
    return None


def follow_active_bone_timer():
    """Mirror the viewport's active bone in the swing lists for armatures with Follow on."""
    try:
        obj = bpy.context.view_layer.objects.active
    except AttributeError:
        return 0.25
    if obj is None or obj.type != 'ARMATURE':
        return 0.25
    ssd = obj.data.sub_swing_data
    if not ssd.follow_active_bone:
        return 0.25
    active = obj.data.bones.active
    name = active.name if active is not None else ''
    # Only react when the active bone changes, so clicking around the lists isn't undone.
    if name == ssd.followed_bone_name:
        return 0.25
    ssd.followed_bone_name = name
    if active is not None and select_swing_bone_in_lists(ssd, active) is None:
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == 'PROPERTIES':
                    area.tag_redraw()
    return 0.25


class SUB_OT_swing_select_active_bone(Operator):
    bl_idname = 'sub.swing_select_active_bone'
    bl_label = 'Select Active Bone'
    bl_description = 'Select the bone that is active in the viewport in the chain and bone lists'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        if context.object is None or context.object.type != 'ARMATURE':
            return False
        if context.active_bone is None:
            cls.poll_message_set('Click a bone in the viewport first')
            return False
        return True

    def execute(self, context):
        # active_bone is an EditBone in Edit Mode; the swing data lives on the Bone.
        bone = context.object.data.bones.get(context.active_bone.name)
        if bone is None:
            self.report({'WARNING'}, 'Leave Edit Mode to pick up a newly added bone')
            return {'CANCELLED'}
        problem = select_swing_bone_in_lists(context.object.data.sub_swing_data, bone)
        if problem:
            self.report({'WARNING'}, problem)
            return {'CANCELLED'}
        return {'FINISHED'}


class SUB_OT_swing_shape_select(Operator):
    bl_idname = 'sub.swing_shape_select'
    bl_label = 'Select Collision Shape'
    bl_description = "Show this collision shape's settings"
    bl_options = {'INTERNAL'}

    shape_type: EnumProperty(items=SHAPE_TYPE_ITEMS)
    index: IntProperty(min=0)

    def execute(self, context):
        ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        coll_attr = SHAPE_COLLECTIONS.get(self.shape_type, 'connections')
        if not (0 <= self.index < len(getattr(ssd, coll_attr))):
            return {'CANCELLED'}
        ssd.active_shape_type = self.shape_type
        setattr(ssd, SHAPE_INDEX_PROPS[self.shape_type], self.index)
        return {'FINISHED'}


class SUB_OP_swing_data_sphere_add(Operator):
    bl_description = 'Create a sphere collision shape in the swing data'
    bl_idname = 'sub.swing_data_sphere_add'
    bl_label = 'Add Sphere Collision'
    bl_options = {'REGISTER', 'UNDO'}
    
    sphere_name: StringProperty(name="Sphere Name", default="")
    bone_name: StringProperty(name='Bone Name', default='', )
    offset: FloatVectorProperty(name="Offset", size=3, subtype='XYZ_LENGTH')
    radius: FloatProperty(name="Radius", subtype='DISTANCE', min=0.0)

    attach_to_bone: BoolProperty(name='Collide With Active Swing Bone', default=True)
    attach_to_chain: BoolProperty(name='Collide With Whole Chain', default=False)

    @classmethod
    def poll(cls, context):
        if not context.object:
            return False
        return context.object.type == 'ARMATURE'

    def invoke(self, context: Context, event):
        apply_shape_defaults(self, context, 'SPHERE')
        return context.window_manager.invoke_props_dialog(self, title='Add Sphere', confirm_text='Add Sphere')

    def draw(self, context):
        layout = _dialog_layout(self)
        layout.prop_search(self, 'bone_name', context.object.data, 'bones', text='Bone', icon='BONE_DATA')
        layout.prop(self, 'sphere_name', text='Name')
        layout.prop(self, 'offset')
        layout.prop(self, 'radius')
        _draw_attach_options(self, layout, context)

    def execute(self, context):
        arma_obj: Object = context.object
        arma_data: bpy.types.Armature = arma_obj.data

        sub_swing_data: SUB_PG_sub_swing_data = arma_data.sub_swing_data

        if self.bone_name == "":
            return {'CANCELLED'}
        bone = arma_data.bones.get(self.bone_name)
        if bone is None:
            self.report({'WARNING'}, f'Bone "{self.bone_name}" not found in armature')
            return {'CANCELLED'}
        
        if self.sphere_name == "":
            self.sphere_name = _unique_collision_name(sub_swing_data, self.bone_name.lower())
        new_sphere: SUB_PG_swing_sphere = sub_swing_data.spheres.add()
        new_sphere.name = self.sphere_name
        new_sphere.bone = self.bone_name
        new_sphere.offset = self.offset
        new_sphere.radius = self.radius
        new_sphere.blender_object = create_meshes.make_sphere_object_2(
                            new_sphere.name,
                            new_sphere.radius,
                            new_sphere.offset,
                            bone)
        
        new_sphere_index = len(sub_swing_data.spheres) - 1

        parent_swing_child_to_parent_obj_armature_deform(
            parent = context.object,
            child = new_sphere.blender_object,
            type = 'SPHERE',
            index = new_sphere_index)
        
        master_collection: Collection = get_swing_mesh_master_collection(context, context.object)
        master_collection_props: SUB_PG_sub_swing_master_collection_props = master_collection.sub_swing_collection_props

        master_collection_props.spheres_collection.objects.link(new_sphere.blender_object)

        sub_swing_data.active_sphere_index = new_sphere_index
        sub_swing_data.active_shape_type = 'SPHERE'
        _attach_new_shape(self, context, 'SPHERE', new_sphere_index)

        # Save collision name hash to ParamLabels.csv
        add_hash_to_param_labels(new_sphere.name, new_sphere.name)
        # Also save the bone name hash (lowercase as used in PRC)
        add_hash_to_param_labels(new_sphere.bone.lower(), new_sphere.bone.lower())

        return {'FINISHED'}

def remove_active_collision_from_collection(collision_type: str, sub_swing_data: SUB_PG_sub_swing_data):
    if collision_type == "SPHERE":
        active_index = sub_swing_data.active_sphere_index
        collision_collection = sub_swing_data.spheres
    elif collision_type == "OVAL":
        active_index = sub_swing_data.active_oval_index
        collision_collection = sub_swing_data.ovals
    elif collision_type == "ELLIPSOID":
        active_index = sub_swing_data.active_ellipsoid_index
        collision_collection = sub_swing_data.ellipsoids
    elif collision_type == "CAPSULE":
        active_index = sub_swing_data.active_capsule_index
        collision_collection = sub_swing_data.capsules
    elif collision_type == "PLANE":
        active_index = sub_swing_data.active_plane_index
        collision_collection = sub_swing_data.planes
    else:
        return

    if not (0 <= active_index < len(collision_collection)):
        return

    for swing_bone_chain in sub_swing_data.swing_bone_chains:
        for swing_bone in swing_bone_chain.swing_bones:
            for col_i in range(len(swing_bone.collisions) - 1, -1, -1):
                col = swing_bone.collisions[col_i]
                if col.collision_type == collision_type:
                    if col.collision_index > active_index:
                        col.collision_index -= 1
                    elif col.collision_index == active_index:
                        swing_bone.collisions.remove(col_i)
            swing_bone.active_collision_index = max(0, min(swing_bone.active_collision_index, len(swing_bone.collisions) - 1))

    collision_collection.remove(active_index)
    _sync_linked_shape_indices(collision_collection)
    new_index = max(0, min(active_index, len(collision_collection) - 1))
    if collision_type == "SPHERE":
        sub_swing_data.active_sphere_index = new_index
    elif collision_type == "OVAL":
        sub_swing_data.active_oval_index = new_index
    elif collision_type == "ELLIPSOID":
        sub_swing_data.active_ellipsoid_index = new_index
    elif collision_type == "CAPSULE":
        sub_swing_data.active_capsule_index = new_index
    elif collision_type == "PLANE":
        sub_swing_data.active_plane_index = new_index


class SUB_OP_swing_data_sphere_remove(Operator):
    bl_description = 'Delete the selected sphere collision from the swing data'
    bl_idname = 'sub.swing_data_sphere_remove'
    bl_label = 'Remove Sphere Collision'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        try:
            sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        except Exception:
            return False
        return 0 <= sub_swing_data.active_sphere_index < len(sub_swing_data.spheres)

    def execute(self, context):
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        if not (0 <= sub_swing_data.active_sphere_index < len(sub_swing_data.spheres)):
            return {'CANCELLED'}
        active_sphere: SUB_PG_swing_sphere = sub_swing_data.spheres[sub_swing_data.active_sphere_index]
        _remove_preview_object(active_sphere.blender_object)
        remove_active_collision_from_collection("SPHERE", sub_swing_data)
        return {'FINISHED'}


class SUB_OP_swing_data_oval_add(Operator):
    bl_description = 'Create an oval collision shape in the swing data'
    bl_idname = 'sub.swing_data_oval_add'
    bl_label = 'Add Oval Collision'
    bl_options = {'REGISTER', 'UNDO'}

    oval_name: StringProperty(name='Oval Name')
    start_bone_name: StringProperty(name='Start Bone Name')
    end_bone_name: StringProperty(name='End Bone Name')
    radius: FloatProperty(name='Radius', min=0.0)
    start_offset: FloatVectorProperty(name='Start Offset', subtype='XYZ', size=3)
    end_offset: FloatVectorProperty(name='End Offset', subtype='XYZ', size=3)

    attach_to_bone: BoolProperty(name='Collide With Active Swing Bone', default=True)
    attach_to_chain: BoolProperty(name='Collide With Whole Chain', default=False)

    @classmethod
    def poll(cls, context):
        if not context.object:
            return False
        return context.object.type == 'ARMATURE'
    
    def invoke(self, context: Context, event):
        apply_shape_defaults(self, context, 'OVAL')
        return context.window_manager.invoke_props_dialog(self, title='Add Oval', confirm_text='Add Oval')

    def draw(self, context):
        layout = _dialog_layout(self)
        layout.prop_search(self, 'start_bone_name', context.object.data, 'bones', text='Start Bone', icon='BONE_DATA')
        layout.prop_search(self, 'end_bone_name', context.object.data, 'bones', text='End Bone', icon='BONE_DATA')
        layout.prop(self, 'oval_name', text='Name')
        layout.prop(self, 'radius')
        layout.prop(self, 'start_offset')
        layout.prop(self, 'end_offset')
        _draw_attach_options(self, layout, context)

    def execute(self, context):
        arma_obj: Object = context.object
        arma_data: Armature = arma_obj.data

        sub_swing_data: SUB_PG_sub_swing_data = arma_data.sub_swing_data
        if self.start_bone_name == "" or self.end_bone_name == "":
            return {'CANCELLED'}
        start_bone = arma_data.bones.get(self.start_bone_name)
        end_bone = arma_data.bones.get(self.end_bone_name)
        if start_bone is None or end_bone is None:
            self.report({'WARNING'}, 'Start or End bone not found in armature')
            return {'CANCELLED'}
        
        if self.oval_name == "":
            self.oval_name = _unique_collision_name(sub_swing_data, self.start_bone_name.lower())
        new_oval: SUB_PG_swing_oval = sub_swing_data.ovals.add()
        new_oval.name = self.oval_name
        new_oval.start_bone_name = self.start_bone_name
        new_oval.end_bone_name = self.end_bone_name
        new_oval.radius = self.radius
        new_oval.start_offset = self.start_offset
        new_oval.end_offset = self.end_offset
        new_oval.blender_object = create_meshes.make_capsule_object(
            name = new_oval.name,
            start_radius = new_oval.radius,
            end_radius = new_oval.radius,
            start_offset = new_oval.start_offset,
            end_offset = new_oval.end_offset,
            start_bone = start_bone,
            end_bone = end_bone,)
        
        new_oval_index = len(sub_swing_data.ovals) - 1

        parent_swing_child_to_parent_obj_armature_deform(
            parent = arma_obj,
            child = new_oval.blender_object,
            type = 'OVAL',
            index = new_oval_index,)

        master_collection_props: SUB_PG_sub_swing_master_collection_props = get_swing_mesh_master_collection(
            context = context, 
            arma_obj = arma_obj).sub_swing_collection_props
        
        master_collection_props.ovals_collection.objects.link(new_oval.blender_object)

        sub_swing_data.active_oval_index = new_oval_index
        sub_swing_data.active_shape_type = 'OVAL'
        _attach_new_shape(self, context, 'OVAL', new_oval_index)

        # Save collision name hash to ParamLabels.csv
        add_hash_to_param_labels(new_oval.name, new_oval.name)
        # Also save the bone name hashes (lowercase as used in PRC)
        add_hash_to_param_labels(new_oval.start_bone_name.lower(), new_oval.start_bone_name.lower())
        add_hash_to_param_labels(new_oval.end_bone_name.lower(), new_oval.end_bone_name.lower())

        return {'FINISHED'}


class SUB_OP_swing_data_oval_remove(Operator):
    bl_description = 'Delete the selected oval collision from the swing data'
    bl_idname = 'sub.swing_data_oval_remove'
    bl_label = 'Remove Oval Collision'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        try:
            sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        except Exception:
            return False
        return 0 <= sub_swing_data.active_oval_index < len(sub_swing_data.ovals)
        
    def execute(self, context):
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        if not (0 <= sub_swing_data.active_oval_index < len(sub_swing_data.ovals)):
            return {'CANCELLED'}
        active_oval: SUB_PG_swing_oval = sub_swing_data.ovals[sub_swing_data.active_oval_index]
        _remove_preview_object(active_oval.blender_object)
        remove_active_collision_from_collection('OVAL', sub_swing_data)
        return {'FINISHED'}


class SUB_OP_swing_data_ellipsoid_add(Operator):
    bl_description = 'Create an ellipsoid collision shape in the swing data'
    bl_idname = 'sub.swing_data_ellipsoid_add'
    bl_label = 'Add Ellipsoid Collision'
    bl_options = {'REGISTER', 'UNDO'}

    ellipsoid_name: StringProperty(name='Ellipsoid Name Hash40')
    bone_name: StringProperty(name='Bone Name')
    offset: FloatVectorProperty(name='Offset', subtype='XYZ', size=3)
    rotation: FloatVectorProperty(name='Rotation', subtype='XYZ', size=3)
    scale: FloatVectorProperty(name='Scale', subtype='XYZ', size=3)

    attach_to_bone: BoolProperty(name='Collide With Active Swing Bone', default=True)
    attach_to_chain: BoolProperty(name='Collide With Whole Chain', default=False)

    @classmethod
    def poll(cls, context):
        if not context.object:
            return False
        return context.object.type == 'ARMATURE'
    
    def invoke(self, context: Context, event):
        apply_shape_defaults(self, context, 'ELLIPSOID')
        return context.window_manager.invoke_props_dialog(self, title='Add Ellipsoid', confirm_text='Add Ellipsoid')

    def draw(self, context):
        layout = _dialog_layout(self)
        layout.prop_search(self, 'bone_name', context.object.data, 'bones', text='Bone', icon='BONE_DATA')
        layout.prop(self, 'ellipsoid_name', text='Name')
        layout.prop(self, 'offset')
        layout.prop(self, 'rotation')
        layout.prop(self, 'scale')
        _draw_attach_options(self, layout, context)

    def execute(self, context):
        arma_obj: Object = context.object
        arma_data: Armature = arma_obj.data

        sub_swing_data: SUB_PG_sub_swing_data = arma_data.sub_swing_data
        if self.bone_name == "":
            return {'CANCELLED'}
        bone = arma_data.bones.get(self.bone_name)
        if bone is None:
            self.report({'WARNING'}, f'Bone "{self.bone_name}" not found in armature')
            return {'CANCELLED'}
        
        if self.ellipsoid_name == "":
            self.ellipsoid_name = _unique_collision_name(sub_swing_data, self.bone_name.lower())
        new_ellipsoid: SUB_PG_swing_ellipsoid = sub_swing_data.ellipsoids.add()
        new_ellipsoid.name = self.ellipsoid_name
        new_ellipsoid.bone_name = self.bone_name
        new_ellipsoid.offset = self.offset
        new_ellipsoid.rotation = self.rotation
        new_ellipsoid.scale = self.scale
        new_ellipsoid.blender_object = create_meshes.make_ellipsoid_object(
            name = new_ellipsoid.name,
            offset = new_ellipsoid.offset,
            rotation = new_ellipsoid.rotation,
            scale = new_ellipsoid.scale,
            bone = bone)
        
        new_ellipsoid_index = len(sub_swing_data.ellipsoids) - 1

        parent_swing_child_to_parent_obj_armature_deform(
            parent = arma_obj,
            child = new_ellipsoid.blender_object,
            type = 'ELLIPSOID',
            index = new_ellipsoid_index,)
        
        master_collection_props: SUB_PG_sub_swing_master_collection_props = get_swing_mesh_master_collection(
            context = context, 
            arma_obj = arma_obj).sub_swing_collection_props
        
        master_collection_props.ellipsoids_collection.objects.link(new_ellipsoid.blender_object)

        sub_swing_data.active_ellipsoid_index = new_ellipsoid_index
        sub_swing_data.active_shape_type = 'ELLIPSOID'
        _attach_new_shape(self, context, 'ELLIPSOID', new_ellipsoid_index)

        # Save collision name hash to ParamLabels.csv
        add_hash_to_param_labels(new_ellipsoid.name, new_ellipsoid.name)
        # Also save the bone name hash (lowercase as used in PRC)
        add_hash_to_param_labels(new_ellipsoid.bone_name.lower(), new_ellipsoid.bone_name.lower())

        return {'FINISHED'}

class SUB_OP_swing_data_ellipsoid_remove(Operator):
    bl_description = 'Delete the selected ellipsoid collision from the swing data'
    bl_idname = 'sub.swing_data_ellipsoid_remove'
    bl_label = 'Remove Ellipsoid Collision'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        try:
            sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        except Exception:
            return False
        return 0 <= sub_swing_data.active_ellipsoid_index < len(sub_swing_data.ellipsoids)
        
    def execute(self, context):
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        if not (0 <= sub_swing_data.active_ellipsoid_index < len(sub_swing_data.ellipsoids)):
            return {'CANCELLED'}
        active_ellipsoid = sub_swing_data.ellipsoids[sub_swing_data.active_ellipsoid_index]
        _remove_preview_object(active_ellipsoid.blender_object)
        remove_active_collision_from_collection('ELLIPSOID', sub_swing_data)
        return {'FINISHED'}


class SUB_OP_swing_data_capsule_add(Operator):
    bl_description = 'Create a capsule collision shape in the swing data'
    bl_idname = 'sub.swing_data_capsule_add'
    bl_label = 'Add Capsule Collision'
    bl_options = {'REGISTER', 'UNDO'}

    capsule_name: StringProperty(name='Capsule Name')
    start_bone_name: StringProperty(name='Start Bone Name')
    end_bone_name: StringProperty(name='End Bone Name')
    start_offset: FloatVectorProperty(name='Start Offset', subtype='XYZ', size=3)
    end_offset: FloatVectorProperty(name='End Offset', subtype='XYZ', size=3)
    start_radius: FloatProperty(name='Start Radius', min=0.0)
    end_radius: FloatProperty(name='End Radius', min=0.0)

    attach_to_bone: BoolProperty(name='Collide With Active Swing Bone', default=True)
    attach_to_chain: BoolProperty(name='Collide With Whole Chain', default=False)

    @classmethod
    def poll(cls, context):
        if not context.object:
            return False
        return context.object.type == 'ARMATURE'
    
    def invoke(self, context: Context, event):
        apply_shape_defaults(self, context, 'CAPSULE')
        return context.window_manager.invoke_props_dialog(self, title='Add Capsule', confirm_text='Add Capsule')

    def draw(self, context):
        layout = _dialog_layout(self)
        layout.prop_search(self, 'start_bone_name', context.object.data, 'bones', text='Start Bone', icon='BONE_DATA')
        layout.prop_search(self, 'end_bone_name', context.object.data, 'bones', text='End Bone', icon='BONE_DATA')
        layout.prop(self, 'capsule_name', text='Name')
        layout.prop(self, 'start_offset')
        layout.prop(self, 'end_offset')
        row = layout.row(align=True, heading='Radius Start / End')
        row.prop(self, 'start_radius', text='')
        row.prop(self, 'end_radius', text='')
        _draw_attach_options(self, layout, context)

    def execute(self, context):
        arma_obj: Object = context.object
        arma_data: Armature = arma_obj.data

        sub_swing_data: SUB_PG_sub_swing_data = arma_data.sub_swing_data
        if self.start_bone_name == "" or self.end_bone_name == "":
            return {'CANCELLED'}
        start_bone = arma_data.bones.get(self.start_bone_name)
        end_bone = arma_data.bones.get(self.end_bone_name)
        if start_bone is None or end_bone is None:
            self.report({'WARNING'}, 'Start or End bone not found in armature')
            return {'CANCELLED'}
        
        if self.capsule_name == "":
            self.capsule_name = _unique_collision_name(sub_swing_data, self.start_bone_name.lower())
        new_capsule: SUB_PG_swing_capsule = sub_swing_data.capsules.add()
        new_capsule.name            = self.capsule_name
        new_capsule.start_bone_name = self.start_bone_name
        new_capsule.end_bone_name   = self.end_bone_name
        new_capsule.start_offset    = self.start_offset
        new_capsule.end_offset      = self.end_offset
        new_capsule.start_radius    = self.start_radius
        new_capsule.end_radius      = self.end_radius
        new_capsule.blender_object = create_meshes.make_capsule_object(
            name = new_capsule.name,
            start_radius=new_capsule.start_radius,
            end_radius=new_capsule.end_radius,
            start_offset=new_capsule.start_offset,
            end_offset=new_capsule.end_offset,
            start_bone=start_bone,
            end_bone=end_bone)
        
        new_capsule_index = len(sub_swing_data.capsules) - 1

        parent_swing_child_to_parent_obj_armature_deform(
            parent = arma_obj,
            child = new_capsule.blender_object,
            type = 'CAPSULE',
            index = new_capsule_index,)

        master_collection_props: SUB_PG_sub_swing_master_collection_props = get_swing_mesh_master_collection(
            context = context, 
            arma_obj = arma_obj).sub_swing_collection_props
        
        master_collection_props.capsules_collection.objects.link(new_capsule.blender_object)

        sub_swing_data.active_capsule_index = new_capsule_index
        sub_swing_data.active_shape_type = 'CAPSULE'
        _attach_new_shape(self, context, 'CAPSULE', new_capsule_index)
        
        # Save collision name hash to ParamLabels.csv
        add_hash_to_param_labels(new_capsule.name, new_capsule.name)
        # Also save the bone name hashes (lowercase as used in PRC)
        add_hash_to_param_labels(new_capsule.start_bone_name.lower(), new_capsule.start_bone_name.lower())
        add_hash_to_param_labels(new_capsule.end_bone_name.lower(), new_capsule.end_bone_name.lower())
        
        return {'FINISHED'}

class SUB_OP_swing_data_capsule_remove(Operator):
    bl_description = 'Delete the selected capsule collision from the swing data'
    bl_idname = 'sub.swing_data_capsule_remove'
    bl_label = 'Remove Capsule Collision'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        try:
            sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        except Exception:
            return False
        return 0 <= sub_swing_data.active_capsule_index < len(sub_swing_data.capsules)
        
    def execute(self, context):
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        if not (0 <= sub_swing_data.active_capsule_index < len(sub_swing_data.capsules)):
            return {'CANCELLED'}
        active_capsule = sub_swing_data.capsules[sub_swing_data.active_capsule_index]
        _remove_preview_object(active_capsule.blender_object)
        remove_active_collision_from_collection('CAPSULE', sub_swing_data)
        return {'FINISHED'}


class SUB_OP_swing_data_plane_add(Operator):
    bl_description = 'Create a plane collision shape in the swing data'
    bl_idname = 'sub.swing_data_plane_add'
    bl_label = 'Add Plane Collision'
    bl_options = {'REGISTER', 'UNDO'}

    plane_name: StringProperty(name='Plane Name',)
    bone_name: StringProperty(name='Bone Name')
    nx: FloatProperty(name='nx')
    ny: FloatProperty(name='ny')
    nz: FloatProperty(name='nz')
    distance: FloatProperty(name='d')

    attach_to_bone: BoolProperty(name='Collide With Active Swing Bone', default=True)
    attach_to_chain: BoolProperty(name='Collide With Whole Chain', default=False)

    @classmethod
    def poll(cls, context):
        if not context.object:
            return False
        return context.object.type == 'ARMATURE'

    def invoke(self, context: Context, event):
        apply_shape_defaults(self, context, 'PLANE')
        return context.window_manager.invoke_props_dialog(self, title='Add Plane', confirm_text='Add Plane')

    def draw(self, context):
        layout = _dialog_layout(self)
        layout.prop_search(self, 'bone_name', context.object.data, 'bones', text='Bone', icon='BONE_DATA')
        layout.prop(self, 'plane_name', text='Name')
        row = layout.row(align=True, heading='Normal')
        row.prop(self, 'nx', text='X')
        row.prop(self, 'ny', text='Y')
        row.prop(self, 'nz', text='Z')
        layout.prop(self, 'distance', text='Distance')
        _draw_attach_options(self, layout, context)

    def execute(self, context):
        arma_obj: Object = context.object
        arma_data: Armature = arma_obj.data

        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        if self.bone_name == "":
            return {'CANCELLED'}
        bone = arma_data.bones.get(self.bone_name)
        if bone is None:
            self.report({'WARNING'}, f'Bone "{self.bone_name}" not found in armature')
            return {'CANCELLED'}
        
        if self.plane_name == "":
            self.plane_name = _unique_collision_name(sub_swing_data, self.bone_name.lower())
        new_plane: SUB_PG_swing_plane = sub_swing_data.planes.add()
        new_plane.name = self.plane_name
        new_plane.bone_name = self.bone_name
        new_plane.nx = self.nx
        new_plane.ny = self.ny
        new_plane.nz = self.nz
        new_plane.distance = self.distance
        new_plane.blender_object = create_meshes.make_plane_object(
            name= new_plane.name,
            bone= bone,
            nx= new_plane.nx,
            ny= new_plane.ny,
            nz= new_plane.nz,
            d= new_plane.distance,)
        
        new_plane_index = len(sub_swing_data.planes) - 1

        parent_swing_child_to_parent_obj_armature_deform(
            parent = arma_obj,
            child = new_plane.blender_object,
            type = 'PLANE',
            index = new_plane_index,)
        
        master_collection_props: SUB_PG_sub_swing_master_collection_props = get_swing_mesh_master_collection(
            context = context, 
            arma_obj = arma_obj).sub_swing_collection_props
        
        master_collection_props.planes_collection.objects.link(new_plane.blender_object)

        sub_swing_data.active_plane_index = new_plane_index
        sub_swing_data.active_shape_type = 'PLANE'
        _attach_new_shape(self, context, 'PLANE', new_plane_index)

        # Save collision name hash to ParamLabels.csv
        add_hash_to_param_labels(new_plane.name, new_plane.name)
        # Also save the bone name hash (lowercase as used in PRC)
        add_hash_to_param_labels(new_plane.bone_name.lower(), new_plane.bone_name.lower())

        return {'FINISHED'}

class SUB_OP_swing_data_plane_remove(Operator):
    bl_description = 'Delete the selected plane collision from the swing data'
    bl_idname = 'sub.swing_data_plane_remove'
    bl_label = 'Remove Plane Collision'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        try:
            sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        except Exception:
            return False
        return 0 <= sub_swing_data.active_plane_index < len(sub_swing_data.planes)
        
    def execute(self, context):
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        if not (0 <= sub_swing_data.active_plane_index < len(sub_swing_data.planes)):
            return {'CANCELLED'}
        active_plane: SUB_PG_swing_plane = sub_swing_data.planes[sub_swing_data.active_plane_index]
        _remove_preview_object(active_plane.blender_object)
        remove_active_collision_from_collection('PLANE', sub_swing_data)
        return {'FINISHED'}


class SUB_OP_swing_data_connection_add(Operator):
    bl_description = 'Create a connection collision between swing bones'
    bl_idname = 'sub.swing_data_connection_add'
    bl_label = 'Add Swing Bone Connection Collision'
    bl_options = {'REGISTER', 'UNDO'}

    start_bone_name: StringProperty(name='Start Bone Name Hash40')
    end_bone_name: StringProperty(name='End Bone Name Hash40')
    radius: FloatProperty(name='Radius', min=0.0)
    length: FloatProperty(name='Length', min=0.0)
    recursive: BoolProperty(name='Recursive Creation', default=False,
        description='When both bones are in swing chains, also connect the following bones of each chain pairwise')

    @classmethod
    def poll(cls, context):
        if not context.object:
            return False
        return context.object.type == 'ARMATURE'

    def invoke(self, context: Context, event):
        apply_shape_defaults(self, context, 'CONNECTION')
        return context.window_manager.invoke_props_dialog(self, title='Add Connection', confirm_text='Add Connection')

    def draw(self, context):
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        layout = _dialog_layout(self)
        layout.prop_search(self, 'start_bone_name', sub_swing_data, 'armature_swing_bones', text='Start Bone', icon='BONE_DATA')
        layout.prop_search(self, 'end_bone_name', sub_swing_data, 'armature_swing_bones', text='End Bone', icon='BONE_DATA')
        layout.prop(self, 'radius')
        layout.prop(self, 'length')
        layout.prop(self, 'recursive')

    def execute(self, context):
        arma_obj: Object = context.object
        arma_data: Armature = arma_obj.data

        sub_swing_data: SUB_PG_sub_swing_data = arma_data.sub_swing_data
        if self.start_bone_name == "" or self.end_bone_name == "":
            return {'CANCELLED'}
        if self.start_bone_name == self.end_bone_name:
            self.report({'WARNING'}, 'Start and End bones must be different')
            return {'CANCELLED'}
        start_bone = arma_data.bones.get(self.start_bone_name)
        end_bone = arma_data.bones.get(self.end_bone_name)
        if start_bone is None or end_bone is None:
            self.report({'WARNING'}, 'Start or End bone not found in armature')
            return {'CANCELLED'}
        pairs = connection_pairs(sub_swing_data, self.start_bone_name, self.end_bone_name, self.recursive)
        existing = {(c.start_bone_name, c.end_bone_name) for c in sub_swing_data.connections}
        created = 0
        first_rest = connection_rest_length(arma_data, self.start_bone_name, self.end_bone_name)
        for pair_index, (start_name, end_name) in enumerate(pairs):
            if pair_index and (start_name, end_name) in existing:
                continue
            start_bone, end_bone = arma_data.bones.get(start_name), arma_data.bones.get(end_name)
            if start_bone is None or end_bone is None:
                break
            length = self.length
            if pair_index and first_rest:
                # Lower pairs sit further apart; keep the same slack relative to their rest distance.
                length *= connection_rest_length(arma_data, start_name, end_name) / first_rest
            self._add_connection(context, arma_obj, start_bone, end_bone, length)
            created += 1
        if self.recursive and len(pairs) == 1:
            self.report({'INFO'}, 'Recursive Creation: the bones are not in two swing chains with bones below them')
        elif created > 1:
            self.report({'INFO'}, f'Created {created} connections')
        return {'FINISHED'}

    def _add_connection(self, context, arma_obj, start_bone, end_bone, length):
        sub_swing_data: SUB_PG_sub_swing_data = arma_obj.data.sub_swing_data
        new_connection: SUB_PG_swing_connection = sub_swing_data.connections.add()
        new_connection.start_bone_name = start_bone.name
        new_connection.end_bone_name = end_bone.name
        new_connection.radius = self.radius
        new_connection.length = length
        new_connection.blender_object = create_meshes.make_connection_obj(
            connection_name= f'{new_connection.start_bone_name} -> {new_connection.end_bone_name}',
            radius= new_connection.radius,
            start_bone=start_bone,
            end_bone=end_bone,
        )

        new_connection_index = len(sub_swing_data.connections) - 1

        parent_swing_child_to_parent_obj_armature_deform(
            parent = arma_obj,
            child = new_connection.blender_object,
            type = 'CONNECTION',
            index = new_connection_index,)

        master_collection_props: SUB_PG_sub_swing_master_collection_props = get_swing_mesh_master_collection(
            context = context, 
            arma_obj = arma_obj).sub_swing_collection_props
        
        master_collection_props.connections_collection.objects.link(new_connection.blender_object)

        sub_swing_data.active_connection_index = new_connection_index
        sub_swing_data.active_shape_type = 'CONNECTION'

        # Save bone name hashes to ParamLabels.csv (lowercase as used in PRC)
        add_hash_to_param_labels(new_connection.start_bone_name.lower(), new_connection.start_bone_name.lower())
        add_hash_to_param_labels(new_connection.end_bone_name.lower(), new_connection.end_bone_name.lower())


def connection_pairs(sub_swing_data, start_name, end_name, recursive):
    """(start, end) bone names to connect; recursive pairs bones further down two chains in step."""
    pairs = [(start_name, end_name)]
    if not recursive:
        return pairs

    def locate(name):
        for chain in sub_swing_data.swing_bone_chains:
            names = [swing_bone.name for swing_bone in chain.swing_bones]
            if name in names:
                return names, names.index(name)
        return None, -1

    start_chain, start_index = locate(start_name)
    end_chain, end_index = locate(end_name)
    if start_chain is None or end_chain is None or start_chain is end_chain:
        return pairs
    step = 1
    while start_index + step < len(start_chain) and end_index + step < len(end_chain):
        pairs.append((start_chain[start_index + step], end_chain[end_index + step]))
        step += 1
    return pairs


class SUB_OP_swing_data_connection_remove(Operator):
    bl_description = 'Delete the selected connection collision from the swing data'
    bl_idname = 'sub.swing_data_connection_remove'
    bl_label = 'Remove Swing Bone Connection Collision'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        try:
            sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        except Exception:
            return False
        return 0 <= sub_swing_data.active_connection_index < len(sub_swing_data.connections)
        
    def execute(self, context):
        sub_swing_data: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
        active_connection_index = sub_swing_data.active_connection_index
        if not (0 <= active_connection_index < len(sub_swing_data.connections)):
            return {'CANCELLED'}
        active_connection: SUB_PG_swing_connection = sub_swing_data.connections[active_connection_index]
        _remove_preview_object(active_connection.blender_object)
        sub_swing_data.connections.remove(active_connection_index)
        _sync_linked_shape_indices(sub_swing_data.connections)
        sub_swing_data.active_connection_index = max(0, min(active_connection_index, len(sub_swing_data.connections) - 1))
        return {'FINISHED'}


class SUB_OP_swing_import(Operator):
    bl_idname = 'sub.swing_import'
    bl_label = 'Import swing.prc'
    bl_description = 'Choose and import a swing.prc file for the active armature'
    bl_options = {'REGISTER', 'UNDO'}

    filter_glob: StringProperty(
        default='*.prc',
        options={'HIDDEN'},
    )

    filepath: StringProperty(subtype='FILE_PATH')

    #rename_uncracked_things: BoolProperty(default=True)

    @classmethod
    def poll(cls, context):
        if not context.object:
            return False
        return context.object.type == 'ARMATURE'

    def invoke(self, context, _event):
        ssp = context.scene.sub_scene_properties
        
        # First priority: Use the last swing directory if available
        if ssp.last_swing_directory:
            import os
            self.filepath = os.path.join(ssp.last_swing_directory, 'swing.prc')
        # Second priority: Try to derive motion path from last imported model path
        elif ssp.last_imported_model_path:
            import os
            from pathlib import Path
            
            try:
                model_path = Path(ssp.last_imported_model_path)
                # Convert model path to motion path by replacing '/model/' with '/motion/'
                model_path_str = str(model_path)
                if '/model/' in model_path_str or '\\model\\' in model_path_str:
                    # Handle both forward and backward slashes
                    motion_path_str = model_path_str.replace('/model/', '/motion/').replace('\\model\\', '\\motion\\')
                    motion_path = Path(motion_path_str)
                    
                    if motion_path.exists():
                        self.filepath = str(motion_path / 'swing.prc')
                        self.report({'INFO'}, f"Auto-navigated to motion folder: {motion_path}")
                    else:
                        self.filepath = 'swing.prc'
                        self.report({'WARNING'}, f"Motion folder not found: {motion_path}")
                else:
                    self.filepath = 'swing.prc'
            except Exception as e:
                self.filepath = 'swing.prc'
                self.report({'WARNING'}, f"Could not derive motion path: {str(e)}")
        else:
            self.filepath = 'swing.prc'
            
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        path = Path(bpy.path.abspath(self.filepath))
        if not self.filepath.strip() or not path.is_file():
            self.report({'ERROR'}, f'Swing PRC file not found: {self.filepath}')
            return {'CANCELLED'}
        if path.suffix.lower() != '.prc':
            self.report({'ERROR'}, 'Choose a .prc file to import')
            return {'CANCELLED'}
        ssp = context.scene.sub_scene_properties
        ssp.last_swing_directory = str(path.parent)

        with deferred_hash_labels():
            ok = swing_prc_import(self, context, str(path))
        if not ok:
            return {'CANCELLED'}
        arma_obj = context.object
        collection = get_swing_mesh_master_collection(context, arma_obj)
        setup_bone_meshes(self, context, collection)
        return {'FINISHED'}
    
def struct_get(param_struct, input, fallback=None):
    return dict(param_struct).get(pyprc.hash(input), fallback)

def struct_get_str(param_struct, input):
    h = struct_get(param_struct, input)
    return str(h.value) if h is not None else None 

def struct_get_val(param_struct, input):
    r = struct_get(param_struct, input)
    return r.value if r is not None else None

def swing_prc_import(operator: Operator, context: Context, filepath: str) -> bool:
    arma_obj: bpy.types.Object = context.object
    arma_data: bpy.types.Armature = arma_obj.data
    ssd: SUB_PG_sub_swing_data = arma_data.sub_swing_data
    filepath = os.path.abspath(bpy.path.abspath(filepath))
    try:
        prc_root = pyprc.param(filepath)
    except Exception as exc:
        operator.report({'ERROR'}, f'Could not read Swing PRC: {exc}')
        return False
    from ..link.anim_state import remember_item
    remember_item(context, 'SWING')
    
    # Clear existing swing data & Blender Objects before importing
    master_collection = get_swing_mesh_master_collection(context, arma_obj)
    if master_collection:
        # Delete child objects from collections first
        collections_to_clear = [
            master_collection.sub_swing_collection_props.spheres_collection,
            master_collection.sub_swing_collection_props.ovals_collection,
            master_collection.sub_swing_collection_props.ellipsoids_collection,
            master_collection.sub_swing_collection_props.capsules_collection,
            master_collection.sub_swing_collection_props.planes_collection,
            master_collection.sub_swing_collection_props.connections_collection,
        ]
        swing_chains_collection = master_collection.sub_swing_collection_props.swing_chains_collection
        if swing_chains_collection:
            collections_to_clear.append(swing_chains_collection)
            for chain_coll in swing_chains_collection.children:
                collections_to_clear.append(chain_coll)
                for bone_coll_parent in chain_coll.children: # e.g., "chain_name swing bones", "chain_name collisions"
                    collections_to_clear.append(bone_coll_parent)
                    for bone_coll in bone_coll_parent.children: # e.g., individual bone collision collections
                        collections_to_clear.append(bone_coll)
        
        for coll in collections_to_clear:
            if coll: # Check if the collection reference exists
                for obj in list(coll.objects): # Iterate over a copy for safe removal
                    bpy.data.objects.remove(obj, do_unlink=True)
        
        # Delete the collections themselves after clearing objects
        # Child collections must be removed before parent collections
        if swing_chains_collection:
            for chain_coll in list(swing_chains_collection.children): # Iterate over a copy
                 for bone_coll_parent in list(chain_coll.children):
                     for bone_coll in list(bone_coll_parent.children):
                         bpy.data.collections.remove(bone_coll)
                     bpy.data.collections.remove(bone_coll_parent)
                 bpy.data.collections.remove(chain_coll)
            bpy.data.collections.remove(swing_chains_collection)

        collision_shapes_coll = master_collection.sub_swing_collection_props.collision_shapes_collection
        if collision_shapes_coll:
            for coll in list(collision_shapes_coll.children): # Iterate over a copy
                bpy.data.collections.remove(coll)
            bpy.data.collections.remove(collision_shapes_coll)
        
        # Finally, remove the master collection itself
        bpy.data.collections.remove(master_collection)

    # Clear Property Group Data
    ssd.source_path = ''
    ssd.spheres.clear()
    ssd.ovals.clear()
    ssd.ellipsoids.clear()
    ssd.capsules.clear()
    ssd.planes.clear()
    ssd.connections.clear()
    ssd.swing_bone_chains.clear()
    
    # Reset bone swing metadata
    for bone in arma_data.bones:
        bone.sub_swing_blender_bone_data.swing_bone_chain_index = -1
        bone.sub_swing_blender_bone_data.swing_bone_index = -1
    
    load_param_labels()

    raw_hash_to_blender_bone = {pyprc.hash(bone.name.lower()) : bone for bone in arma_data.bones}
    
    try:
        prc_spheres = list(dict(prc_root).get(pyprc.hash('spheres')))
    except:
        operator.report({'ERROR'}, 'No "spheres" list in the prc!')
        return

    for prc_sphere in prc_spheres:
        matched_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_sphere, 'bonename').value)
        if matched_bone is None:
            operator.report({'WARNING'}, f"Could not match bone for a sphere. {struct_get_str(prc_sphere, 'name')}, {struct_get_str(prc_sphere, 'bonename')}")
            continue
        new_sphere: SUB_PG_swing_sphere = ssd.spheres.add()
        new_sphere.name = struct_get_str(prc_sphere, 'name')
        new_sphere.bone = matched_bone.name
        new_sphere.offset.x = -(struct_get_val(prc_sphere, 'cy'))
        new_sphere.offset.y = struct_get_val(prc_sphere, 'cx')
        new_sphere.offset.z = struct_get_val(prc_sphere, 'cz')
        new_sphere.radius = struct_get_val(prc_sphere, 'radius')

    
    try:
        prc_ovals = list(dict(prc_root).get(pyprc.hash('ovals')))
    except:
        operator.report({'ERROR'}, 'No "ovals" list in the prc!')
        return

    for prc_oval in prc_ovals:
        matched_start_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_oval, 'start_bonename').value)
        matched_end_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_oval, 'end_bonename').value)
        if matched_start_bone is None or matched_end_bone is None:
            start_bone_hash = struct_get_str(prc_oval, 'start_bonename')
            end_bone_hash = struct_get_str(prc_oval, 'end_bonename')
            operator.report({'WARNING'}, f'Could not match bones for a oval. {start_bone_hash=}, {end_bone_hash=}')
            continue
        new_oval: SUB_PG_swing_oval = ssd.ovals.add()
        new_oval.name = struct_get_str(prc_oval, 'name')
        new_oval.start_bone_name = matched_start_bone.name
        new_oval.end_bone_name = matched_end_bone.name
        new_oval.radius = struct_get_val(prc_oval, 'radius')
        new_oval.start_offset.x = -(struct_get_val(prc_oval, 'start_offset_y'))
        new_oval.start_offset.y = struct_get_val(prc_oval, 'start_offset_x')
        new_oval.start_offset.z = struct_get_val(prc_oval, 'start_offset_z')
        new_oval.end_offset.x = -(struct_get_val(prc_oval, 'end_offset_y'))
        new_oval.end_offset.y = struct_get_val(prc_oval, 'end_offset_x') 
        new_oval.end_offset.z = struct_get_val(prc_oval, 'end_offset_z')

    try:
        prc_ellipsoids = list(dict(prc_root).get(pyprc.hash('ellipsoids')))
    except:
        operator.report({'ERROR'}, 'No "ellipsoids" list in the prc!')
        return
    
    for prc_ellipsoid in prc_ellipsoids:
        matched_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_ellipsoid, 'bonename').value)
        if matched_bone is None:
            operator.report({'WARNING'}, f"Could not match bone for a ellipsoid. {struct_get_str(prc_ellipsoid, 'name')}, {struct_get_str(prc_ellipsoid, 'bonename')}")
            continue
        new_ellipsoid: SUB_PG_swing_ellipsoid = ssd.ellipsoids.add()
        new_ellipsoid.name = struct_get_str(prc_ellipsoid, 'name')
        new_ellipsoid.bone_name = matched_bone.name
        new_ellipsoid.offset.x =  -(struct_get_val(prc_ellipsoid, 'cy')) 
        new_ellipsoid.offset.y = struct_get_val(prc_ellipsoid, 'cx')
        new_ellipsoid.offset.z = struct_get_val(prc_ellipsoid, 'cz')
        new_ellipsoid.rotation.x =  -(struct_get_val(prc_ellipsoid, 'ry'))
        new_ellipsoid.rotation.y = struct_get_val(prc_ellipsoid, 'rx')
        new_ellipsoid.rotation.z = struct_get_val(prc_ellipsoid, 'rz')
        new_ellipsoid.scale.x = struct_get_val(prc_ellipsoid, 'sy')
        new_ellipsoid.scale.y = struct_get_val(prc_ellipsoid, 'sx')
        new_ellipsoid.scale.z = struct_get_val(prc_ellipsoid, 'sz')
    
    try:
        prc_capsules = list(dict(prc_root).get(pyprc.hash('capsules')))
    except:
        operator.report({'ERROR'}, 'No "capsules" list in the prc!')
        return
    
    for prc_capsule in prc_capsules:
        matched_start_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_capsule, 'start_bonename').value)
        matched_end_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_capsule, 'end_bonename').value)
        if matched_start_bone is None or matched_end_bone is None:
            start_bone_hash = struct_get_str(prc_capsule, 'start_bonename')
            end_bone_hash = struct_get_str(prc_capsule, 'end_bonename')
            operator.report({'WARNING'}, f'Could not match bones for a capsule. {start_bone_hash=}, {end_bone_hash=}')
            continue
        new_capsule: SUB_PG_swing_capsule = ssd.capsules.add()
        new_capsule.name = struct_get_str(prc_capsule, 'name')
        new_capsule.start_bone_name = matched_start_bone.name
        new_capsule.end_bone_name = matched_end_bone.name
        new_capsule.start_offset.x = -(struct_get_val(prc_capsule, 'start_offset_y'))
        new_capsule.start_offset.y = struct_get_val(prc_capsule, 'start_offset_x') 
        new_capsule.start_offset.z = struct_get_val(prc_capsule, 'start_offset_z')
        new_capsule.end_offset.x = -(struct_get_val(prc_capsule, 'end_offset_y'))
        new_capsule.end_offset.y = struct_get_val(prc_capsule, 'end_offset_x') 
        new_capsule.end_offset.z = struct_get_val(prc_capsule, 'end_offset_z')
        new_capsule.start_radius = struct_get_val(prc_capsule, 'start_radius')
        new_capsule.end_radius = struct_get_val(prc_capsule, 'end_radius')

    try:
        prc_planes = list(dict(prc_root).get(pyprc.hash('planes')))
    except:
        operator.report({'ERROR'}, 'No "planes" list in the prc!')
        return

    for prc_plane in prc_planes:
        matched_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_plane, 'bonename').value)
        if matched_bone is None:
            operator.report({'WARNING'}, f"Could not match bone for a plane. {struct_get_str(prc_plane, 'name')}, {struct_get_str(prc_plane, 'bonename')}")
            continue
        new_plane: SUB_PG_swing_plane = ssd.planes.add()
        new_plane.name = struct_get_str(prc_plane, 'name')
        new_plane.bone_name = matched_bone.name
        new_plane.nx = -(struct_get_val(prc_plane, 'ny'))
        new_plane.ny = struct_get_val(prc_plane, 'nx')
        new_plane.nz = struct_get_val(prc_plane, 'nz')
        new_plane.distance = struct_get_val(prc_plane, 'distance')

    try:
        prc_connections = list(dict(prc_root).get(pyprc.hash('connections')))
    except:
        operator.report({'ERROR'}, 'No "connections" list in the prc!')
        return

    for prc_connection in prc_connections:
        matched_start_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_connection, 'start_bonename').value)
        matched_end_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(prc_connection, 'end_bonename').value)
        if matched_start_bone is None:
            start_bone_hash = struct_get_str(prc_connection, 'start_bonename')
            end_bone_hash = struct_get_str(prc_connection, 'end_bonename')
            operator.report({'WARNING'}, f'Could not match start bone for a connection. {start_bone_hash=}, {end_bone_hash=}')
            continue
        elif matched_end_bone is None:
            start_bone_hash = struct_get_str(prc_connection, 'start_bonename')
            end_bone_hash = struct_get_str(prc_connection, 'end_bonename')
            operator.report({'WARNING'}, f'Could not match end bone for a connection. {start_bone_hash=}, {end_bone_hash=}')
            continue
        new_connection: SUB_PG_swing_connection = ssd.connections.add()
        new_connection.start_bone_name = matched_start_bone.name
        new_connection.end_bone_name = matched_end_bone.name
        new_connection.radius = struct_get_val(prc_connection, 'radius')
        new_connection.length = struct_get_val(prc_connection, 'length')
    
    try:
        prc_swing_bone_chains = list(dict(prc_root).get(pyprc.hash('swingbones')))
    except:
        operator.report({'ERROR'}, 'No "swingbones" list in the prc!')
        return
    for chain in prc_swing_bone_chains:
        matched_start_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(chain, 'start_bonename').value)
        matched_end_bone: bpy.types.Bone = raw_hash_to_blender_bone.get(struct_get(chain, 'end_bonename').value)
        if matched_start_bone is None or matched_end_bone is None:
            chain_name = struct_get_str(chain, 'name')
            start_bone_hash = struct_get_str(chain, 'start_bonename')
            end_bone_hash = struct_get_str(chain, 'end_bonename')
            operator.report({'WARNING'}, f'Could not match bones for the bone chain "{chain_name}", skipping this chain. {start_bone_hash=}, {end_bone_hash=}')
            continue

        if multi_child_bones:= {bone.name for bone in {matched_start_bone} | set(matched_start_bone.children_recursive) if len(bone.children) > 1}:
            chain_name = struct_get_str(chain, 'name')
            operator.report({'WARNING'}, f'The bone chain "{chain_name}" is not a linear hierarchy! Skipping this chain. (The following bones had more than one child: {multi_child_bones})')
            continue

        new_chain: SUB_PG_swing_bone_chain = ssd.swing_bone_chains.add()
        new_chain.name            = struct_get_str(chain, 'name')
        new_chain.start_bone_name = matched_start_bone.name
        new_chain.start_bone = matched_start_bone
        new_chain.end_bone = matched_end_bone
        new_chain.end_bone_name   = matched_end_bone.name
        new_chain.is_skirt        = struct_get_val(chain, 'isskirt')
        new_chain.rotate_order    = struct_get_val(chain, 'rotateorder')
        new_chain.curve_rotate_x  = struct_get_val(chain, 'curverotatex')
        unk_8 = struct_get_val(chain, 0x0f7316a113)
        if unk_8 is not None:
            new_chain.has_unk_8 = True
            new_chain.unk_8 = unk_8
        
        for prc_swing_bone_parameters in list(struct_get(chain, 'params')):
            new_swing_bone: SUB_PG_swing_bone           = new_chain.swing_bones.add()
            new_swing_bone.air_resistance       = struct_get_val(prc_swing_bone_parameters, 'airresistance')
            new_swing_bone.water_resistance     = struct_get_val(prc_swing_bone_parameters, 'waterresistance')
            #new_swing_bone.min_angle_z          = struct_get_val(prc_swing_bone_parameters, 'minanglez')
            #new_swing_bone.max_angle_z          = struct_get_val(prc_swing_bone_parameters, 'maxanglez')
            new_swing_bone.angle_z[0]           = radians(struct_get_val(prc_swing_bone_parameters, 'minanglez'))
            new_swing_bone.angle_z[1]           = radians(struct_get_val(prc_swing_bone_parameters, 'maxanglez'))
            #new_swing_bone.min_angle_y          = struct_get_val(prc_swing_bone_parameters, 'minangley')
            #new_swing_bone.max_angle_y          = struct_get_val(prc_swing_bone_parameters, 'maxangley')
            new_swing_bone.angle_y[0]           = radians(struct_get_val(prc_swing_bone_parameters, 'minangley'))
            new_swing_bone.angle_y[1]           = radians(struct_get_val(prc_swing_bone_parameters, 'maxangley'))
            #new_swing_bone.collision_size_tip   = struct_get_val(prc_swing_bone_parameters, 'collisionsizetip')
            #new_swing_bone.collision_size_root  = struct_get_val(prc_swing_bone_parameters, 'collisionsizeroot')
            new_swing_bone.collision_size[0]    = struct_get_val(prc_swing_bone_parameters, 'collisionsizeroot')
            new_swing_bone.collision_size[1]    = struct_get_val(prc_swing_bone_parameters, 'collisionsizetip')
            new_swing_bone.friction_rate        = struct_get_val(prc_swing_bone_parameters, 'frictionrate')
            new_swing_bone.goal_strength        = struct_get_val(prc_swing_bone_parameters, 'goalstrength')
            new_swing_bone.inertial_mass        = struct_get_val(prc_swing_bone_parameters, 'inertialmass')
            new_swing_bone.local_gravity        = struct_get_val(prc_swing_bone_parameters, 'localgravity')
            new_swing_bone.fall_speed_scale     = struct_get_val(prc_swing_bone_parameters, 'fallspeedscale')
            new_swing_bone.ground_hit           = struct_get_val(prc_swing_bone_parameters, 'groundhit')
            new_swing_bone.wind_affect          = struct_get_val(prc_swing_bone_parameters, 'windaffect')
            for prc_swing_bone_collision in list(struct_get(prc_swing_bone_parameters, 'collisions')):
                if str(prc_swing_bone_collision.value) == '':
                    operator.report({'INFO'}, f'A swing bone in chain {new_chain.name} has an empty collision, discarding the empty collision.')
                    continue
                col_type, col_index = get_collision_info(ssd, str(prc_swing_bone_collision.value))
                if col_type is None or col_index is None:
                    operator.report({'WARNING'}, f'A swing bone in chain {new_chain.name} references missing collision {str(prc_swing_bone_collision.value)}, discarding the missing collision.')
                    continue
                new_swing_bone_collision: SUB_PG_swing_bone_collision   = new_swing_bone.collisions.add()
                new_swing_bone_collision.collision_type = col_type
                new_swing_bone_collision.collision_index = col_index
                #new_swing_bone_collision.target_collision_name = str(prc_swing_bone_collision.value)
                #new_swing_bone_collision: SwingBoneCollision   = new_swing_bone.collisions.add()
                #new_swing_bone_collision.target_collision_name = str(prc_swing_bone_collision.value)
    swing_bone_chain: SUB_PG_swing_bone_chain
    swing_bone: SUB_PG_swing_bone
    for chain_index, swing_bone_chain in enumerate(ssd.swing_bone_chains):
        starting_blender_bone = arma_data.bones.get(swing_bone_chain.start_bone_name) 
        current_blender_bone = starting_blender_bone
        for bone_index, swing_bone in enumerate(swing_bone_chain.swing_bones):
            swing_bone.name = current_blender_bone.name
            current_blender_bone.sub_swing_blender_bone_data.swing_bone_chain_index = chain_index
            current_blender_bone.sub_swing_blender_bone_data.swing_bone_index = bone_index
            current_blender_bone = current_blender_bone.children[0]

    ssd.source_path = filepath
    return True

def get_collision_info(ssd, collision_name):
    ssd: SUB_PG_sub_swing_data = ssd
    # Needs to be in same order as the enum
    collision_collections = [
        ssd.spheres,
        ssd.ovals,
        ssd.ellipsoids,
        ssd.capsules,
        ssd.planes,
    ]
    for collection in collision_collections:
        for collision_index, collision in enumerate(collection):
            if collision.name == collision_name:
                if isinstance(collision, SUB_PG_swing_sphere):
                    return 'SPHERE', collision_index
                elif isinstance(collision, SUB_PG_swing_oval):
                    return 'OVAL', collision_index
                elif isinstance(collision, SUB_PG_swing_ellipsoid):
                    return 'ELLIPSOID', collision_index
                elif isinstance(collision, SUB_PG_swing_capsule):
                    return 'CAPSULE', collision_index
                elif isinstance(collision, SUB_PG_swing_plane):
                    return 'PLANE', collision_index
                else:
                    raise RuntimeError
    return None, None

def is_uncracked_hash(s: str) -> bool:
    try:
        int(s, base=16)
    except:
        return False
    else:
        return True

def rename_uncracked_hashes(operator: Operator, context: Context):
    # forward declaration for typechecking.
    swing_bone_chain: SUB_PG_swing_bone_chain
    swing_bone: SUB_PG_swing_bone 
    collision: SUB_PG_swing_bone_collision 
    sphere: SUB_PG_swing_sphere
    oval: SUB_PG_swing_oval
    ellipsoid: SUB_PG_swing_ellipsoid
    capsule: SUB_PG_swing_capsule
    plane: SUB_PG_swing_plane
    connection: SUB_PG_swing_connection

    ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data

    for swing_bone_chain in ssd.swing_bone_chains:
        if is_uncracked_hash(swing_bone_chain.name):
            swing_bone_chain.name = f'{swing_bone_chain.start_bone_name}_to_{swing_bone_chain.end_bone_name}'
        for swing_bone in swing_bone_chain.swing_bones:
            for collision in swing_bone.collisions:
                if True:
                    pass

def new_swing_collection(collection_name: str) -> Collection:
    collection = bpy.data.collections.new(collection_name)
    collection.color_tag = 'COLOR_05'
    return collection

def parent_swing_child_to_parent_obj_armature_deform(parent: bpy.types.Object, child: bpy.types.Object, type: str, index: int):
    child.parent = parent
    linked_sphere_data: SUB_PG_sub_swing_data_linked_mesh = child.data.sub_swing_data_linked_mesh
    linked_sphere_data.collision_collection_type = type
    linked_sphere_data.is_swing_mesh = True
    linked_sphere_data.collision_collection_index = index
    armature_modifier: bpy.types.ArmatureModifier = child.modifiers.new("Armature", "ARMATURE")
    armature_modifier.object = parent

def parent_swing_bone_collision(parent, child, chain_index, bone_index):
    child.parent = parent
    linked_sphere_data: SUB_PG_sub_swing_data_linked_mesh = child.data.sub_swing_data_linked_mesh
    linked_sphere_data.is_swing_mesh = True
    linked_sphere_data.is_swing_bone_shape = True
    linked_sphere_data.swing_chain_index = chain_index
    linked_sphere_data.swing_bone_index = bone_index
    armature_modifier: bpy.types.ArmatureModifier = child.modifiers.new("Armature", "ARMATURE")
    armature_modifier.object = parent

def create_swing_mesh_master_collection(parent_collection: Collection, arma_obj: Object):
    swing_master_collection: Collection = new_swing_collection(f'{arma_obj.name} Swing Objects')
    sub_swing_collection_props: SUB_PG_sub_swing_master_collection_props = swing_master_collection.sub_swing_collection_props
    sub_swing_collection_props.linked_object = arma_obj
    sub_swing_collection_props.swing_chains_collection = new_swing_collection("Swing Bone Chains")
    sub_swing_collection_props.collision_shapes_collection = new_swing_collection("Collision Shapes")
    sub_swing_collection_props.spheres_collection = new_swing_collection("Spheres")
    sub_swing_collection_props.ovals_collection = new_swing_collection("Ovals")
    sub_swing_collection_props.ellipsoids_collection = new_swing_collection("Ellipsoids")
    sub_swing_collection_props.capsules_collection = new_swing_collection("Capsules")
    sub_swing_collection_props.planes_collection = new_swing_collection("Planes")
    sub_swing_collection_props.connections_collection = new_swing_collection("Connections")

    parent_collection.children.link(swing_master_collection)
    swing_master_collection.children.link(sub_swing_collection_props.swing_chains_collection)
    swing_master_collection.children.link(sub_swing_collection_props.collision_shapes_collection)

    for collision_shape_collection in (
        sub_swing_collection_props.spheres_collection,
        sub_swing_collection_props.ovals_collection,
        sub_swing_collection_props.ellipsoids_collection,
        sub_swing_collection_props.capsules_collection,
        sub_swing_collection_props.planes_collection,
        sub_swing_collection_props.connections_collection
    ):
        sub_swing_collection_props.collision_shapes_collection.children.link(collision_shape_collection)
    
    return swing_master_collection
    

def get_swing_mesh_master_collection(context: Context, arma_obj: Object) -> Collection:
    # The object could be in several collections, need to check them all
    collections: set[Collection] = {context.scene.collection} | set(context.scene.collection.children_recursive)
    arma_collections = {c for c in collections if arma_obj.name in c.objects}
    master_collection = None
    for arma_collection in arma_collections:
        for sibling_collection in arma_collection.children:
            sub_swing_collection_props: SUB_PG_sub_swing_master_collection_props = sibling_collection.sub_swing_collection_props
            if sub_swing_collection_props.linked_object is not None:
                if sub_swing_collection_props.linked_object.name == arma_obj.name:
                    master_collection = sibling_collection
    if master_collection is not None:
        return master_collection
    else:
        # Just spawn the new collection in one of the several possible ones the armature is in.
        return create_swing_mesh_master_collection(arma_collections.pop(), arma_obj)


# Each collision is exported as a PRC name hash. References in Blender are
# indices into one of these collections and must be resolved again on transfer.
_COLLISION_FIELDS = {
    'SPHERE': ('spheres', ('bone',), ('radius', 'offset')),
    'OVAL': ('ovals', ('start_bone_name', 'end_bone_name'), ('radius', 'start_offset', 'end_offset')),
    'ELLIPSOID': ('ellipsoids', ('bone_name',), ('offset', 'rotation', 'scale')),
    'CAPSULE': ('capsules', ('start_bone_name', 'end_bone_name'),
                ('start_radius', 'end_radius', 'start_offset', 'end_offset')),
    'PLANE': ('planes', ('bone_name',), ('nx', 'ny', 'nz', 'distance')),
}


def _collision_name_hash(name):
    if re.fullmatch(r'0x[\da-f]{10}', name):
        return int(name, 16)
    return pyprc.hash(name).value


def _collision_values(shape, fields):
    values = {}
    for field in fields:
        value = getattr(shape, field)
        values[field] = tuple(value) if shape.bl_rna.properties[field].is_array else value
    return values


def _add_collision_preview(armature, shape, kind, index, master_props):
    collection, bone_fields, _ = _COLLISION_FIELDS[kind]
    bones = [armature.data.bones.get(getattr(shape, field)) for field in bone_fields]
    if None in bones:
        return
    if kind == 'SPHERE':
        obj = create_meshes.make_sphere_object_2(shape.name, shape.radius, shape.offset, bones[0])
    elif kind == 'ELLIPSOID':
        obj = create_meshes.make_ellipsoid_object(
            shape.name, offset=Vector(shape.offset), rotation=Vector(shape.rotation),
            scale=Vector(shape.scale), bone=bones[0],
        )
    elif kind == 'PLANE':
        obj = create_meshes.make_plane_object(shape.name, bones[0], shape.nx, shape.ny, shape.nz, shape.distance)
    else:
        start_radius = shape.radius if kind == 'OVAL' else shape.start_radius
        end_radius = shape.radius if kind == 'OVAL' else shape.end_radius
        obj = create_meshes.make_capsule_object(
            shape.name, start_radius, end_radius, Vector(shape.start_offset),
            Vector(shape.end_offset), *bones,
        )
    shape.blender_object = obj
    parent_swing_child_to_parent_obj_armature_deform(armature, obj, kind, index)
    getattr(master_props, collection + '_collection').objects.link(obj)


def _swing_bone_pairs(source, target, mode, source_chain):
    if mode == 'SHAPES':
        return []
    if mode == 'CHAIN':
        chain_index = target.active_swing_bone_chain_index
        origin = source.swing_bone_chains.get(source_chain)
        if origin is None or not 0 <= chain_index < len(target.swing_bone_chains):
            raise ValueError('Choose a source chain and select a destination chain in Swing Data.')
        destination = target.swing_bone_chains[chain_index]
        if len(origin.swing_bones) != len(destination.swing_bones):
            raise ValueError('The source and destination chain must have the same number of swing bones.')
        return list(zip(origin.swing_bones, destination.swing_bones))
    by_name = {}
    for chain in source.swing_bone_chains:
        for bone in chain.swing_bones:
            by_name.setdefault(bone.name.lower(), []).append(bone)
    pairs = []
    for chain in target.swing_bone_chains:
        for bone in chain.swing_bones:
            candidates = by_name.get(bone.name.lower(), [])
            if len(candidates) > 1:
                raise ValueError(f'Multiple source swing bones match {bone.name}. Use the chain transfer mode.')
            if candidates:
                pairs.append((candidates[0], bone))
    return pairs


def transfer_swing_collisions(context, source, target, mode, source_chain=''):
    source_data = source.data.sub_swing_data
    target_data = target.data.sub_swing_data
    pairs = _swing_bone_pairs(source_data, target_data, mode, source_chain)
    if mode == 'MATCH_BONES' and not pairs:
        raise ValueError('The armatures have no matching swing bone names.')
    source_collections = {kind: getattr(source_data, fields[0]) for kind, fields in _COLLISION_FIELDS.items()}
    target_collections = {kind: getattr(target_data, fields[0]) for kind, fields in _COLLISION_FIELDS.items()}
    requested = {
        (ref.collision_type, ref.collision_index)
        for bone, _ in pairs for ref in bone.collisions
    }
    if mode == 'SHAPES':
        requested = {(kind, index) for kind, shapes in source_collections.items() for index in range(len(shapes))}

    by_hash = {}
    for kind, shapes in target_collections.items():
        for index, shape in enumerate(shapes):
            by_hash.setdefault(_collision_name_hash(shape.name), []).append((kind, index))
    target_bones = {}
    for bone in target.data.bones:
        target_bones.setdefault(bone.name.lower(), []).append(bone.name)

    resolved = {}
    skipped = []
    new_shapes = []
    next_index = {kind: len(shapes) for kind, shapes in target_collections.items()}
    for kind, index in sorted(requested):
        shapes = source_collections[kind]
        if not 0 <= index < len(shapes):
            skipped.append(f'{kind} index {index} is invalid')
            continue
        shape = shapes[index]
        _, bone_fields, shape_fields = _COLLISION_FIELDS[kind]
        values = _collision_values(shape, shape_fields)
        for field in bone_fields:
            name = getattr(shape, field)
            candidates = target_bones.get(name.lower(), [])
            if name in target.data.bones:
                values[field] = name
            elif len(candidates) == 1:
                values[field] = candidates[0]
            else:
                skipped.append(f'{shape.name} needs an unambiguous destination bone for {name!r}')
                break
        else:
            if not shape.name:
                skipped.append(f'{kind} index {index} has no name')
                continue
            name_hash = _collision_name_hash(shape.name)
            matches = by_hash.get(name_hash, [])
            if matches:
                if len(matches) == 1:
                    match_kind, match_index = matches[0]
                    if match_kind == kind and match_index < len(target_collections[kind]):
                        other = target_collections[kind][match_index]
                        if _collision_values(other, shape_fields) == _collision_values(shape, shape_fields) and all(
                            getattr(other, field) == values[field] for field in bone_fields
                        ):
                            resolved[(kind, index)] = matches[0]
                            continue
                skipped.append(f'{shape.name} shares a PRC name with another collision')
                continue
            target_index = next_index[kind]
            next_index[kind] += 1
            by_hash[name_hash] = [(kind, target_index)]
            resolved[(kind, index)] = kind, target_index
            new_shapes.append((kind, target_index, shape.name, values))

    if new_shapes:
        master = get_swing_mesh_master_collection(context, target).sub_swing_collection_props
        added = []
        try:
            for kind, index, name, values in new_shapes:
                shapes = target_collections[kind]
                shape = shapes.add()
                added.append((shapes, index))
                shape.name = name
                for field, value in values.items():
                    setattr(shape, field, value)
                _add_collision_preview(target, shape, kind, index, master)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            for shapes, index in reversed(added):
                obj = shapes[index].blender_object
                if obj is not None:
                    mesh = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    if mesh.users == 0:
                        bpy.data.meshes.remove(mesh)
                shapes.remove(index)
            raise

    assignments = 0
    for origin, destination in pairs:
        existing = {(ref.collision_type, ref.collision_index) for ref in destination.collisions}
        source_refs = [(ref.collision_type, ref.collision_index) for ref in origin.collisions]
        for source_ref in source_refs:
            match = resolved.get(source_ref)
            if match is not None and match not in existing:
                ref = destination.collisions.add()
                ref.collision_type, ref.collision_index = match
                existing.add(match)
                assignments += 1
    return len(new_shapes), assignments, skipped


class SUB_OP_swing_transfer_collisions(Operator):
    bl_idname = 'sub.swing_transfer_collisions'
    bl_label = 'Transfer Swing Collisions'
    bl_description = 'Add collision shapes or assignments from another armature or swing chain'
    bl_options = {'REGISTER', 'UNDO'}

    source_armature: StringProperty(
        name='Source Armature',
        search=lambda self, context, query: [
            obj.name for obj in context.scene.objects
            if obj.type == 'ARMATURE' and query.casefold() in obj.name.casefold()
        ],
    )
    mode: EnumProperty(
        name='Transfer', default='MATCH_BONES', items=(
            ('MATCH_BONES', 'Match Swing Bone Names', 'Add assignments to existing swing bones by name'),
            ('CHAIN', 'Match Chain Order', 'Add assignments to the active destination chain by bone order'),
            ('SHAPES', 'Shapes Only', 'Add collision shapes without assigning them to swing bones'),
        ),
    )
    source_chain: StringProperty(name='Source Chain')

    @classmethod
    def poll(cls, context):
        obj = context.object
        if obj is None or obj.type != 'ARMATURE' or not obj.data.is_editable:
            return False
        if obj.mode != 'OBJECT':
            cls.poll_message_set('Switch to Object Mode to transfer swing collisions')
            return False
        return True

    def invoke(self, context, event):
        candidates = [obj for obj in context.selected_objects if obj.type == 'ARMATURE' and obj != context.object]
        if not self.source_armature and len(candidates) == 1:
            self.source_armature = candidates[0].name
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop(self, 'source_armature')
        self.layout.prop(self, 'mode')
        source = context.scene.objects.get(self.source_armature)
        if self.mode == 'CHAIN' and source is not None and source.type == 'ARMATURE':
            self.layout.prop_search(self, 'source_chain', source.data.sub_swing_data, 'swing_bone_chains')
            data = context.object.data.sub_swing_data
            if 0 <= data.active_swing_bone_chain_index < len(data.swing_bone_chains):
                self.layout.label(text=f'Destination: {data.swing_bone_chains[data.active_swing_bone_chain_index].name}')

    def execute(self, context):
        source = context.scene.objects.get(self.source_armature)
        target = context.object
        if source is None or source.type != 'ARMATURE':
            self.report({'ERROR'}, 'Choose a source armature.')
            return {'CANCELLED'}
        if source.data == target.data and self.mode != 'CHAIN':
            self.report({'ERROR'}, 'Choose an armature with different data, or use Match Chain Order.')
            return {'CANCELLED'}
        try:
            shapes, assignments, skipped = transfer_swing_collisions(context, source, target, self.mode, self.source_chain)
        except (AttributeError, RuntimeError, TypeError, ValueError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        summary = f'Added {shapes} collision shapes and {assignments} assignments.'
        if skipped:
            for reason in skipped:
                print(f'Swing collision transfer skipped: {reason}')
            self.report({'WARNING'}, f'{summary} Skipped {len(skipped)} shapes or references. {skipped[0]}.')
        else:
            self.report({'INFO'}, summary)
        return {'FINISHED'}


def setup_bone_meshes(operator: Operator, context: Context, master_collection: Collection):
    ssd: SUB_PG_sub_swing_data = context.object.data.sub_swing_data
    master_collection_props: SUB_PG_sub_swing_master_collection_props = master_collection.sub_swing_collection_props

    for kind, (collection, _, _) in _COLLISION_FIELDS.items():
        for index, shape in enumerate(getattr(ssd, collection)):
            _add_collision_preview(context.object, shape, kind, index, master_collection_props)

    swing_connection: SUB_PG_swing_connection
    for connection_index, swing_connection in enumerate(ssd.connections):
        start_bone: bpy.types.Bone = context.object.data.bones.get(swing_connection.start_bone_name)
        end_bone: bpy.types.Bone = context.object.data.bones.get(swing_connection.end_bone_name)
        connection_name = f'{start_bone.name} -> {end_bone.name}'
        connection_obj = create_meshes.make_connection_obj(
            connection_name,
            swing_connection.radius, 
            start_bone,
            end_bone)
        parent_swing_child_to_parent_obj_armature_deform(context.object, connection_obj, 'CONNECTION', connection_index)
        swing_connection.blender_object = connection_obj

        """connections_collection = shape_name_to_collection['Connections']
        connections_collection.objects.link(connection_obj)"""
        master_collection_props.connections_collection.objects.link(connection_obj)

    swing_bone_chain: SUB_PG_swing_bone_chain
    swing_bone: SUB_PG_swing_bone
    swing_bone_collision: SUB_PG_swing_bone_collision
    collision_name_to_collision = {}
    collision_lists =(ssd.spheres, ssd.ovals, ssd.ellipsoids, ssd.capsules,) #ssd.planes
    for collision_list in collision_lists:
        for collision in collision_list:
            collision_name_to_collision[collision.name] = collision
    for chain_index, swing_bone_chain in enumerate(ssd.swing_bone_chains): # type: list[SwingBoneChain]
        chain_collection = new_swing_collection(swing_bone_chain.name)
        chain_swing_bones_collection = new_swing_collection(f'{swing_bone_chain.name} swing bones')
        chain_collision_collection = new_swing_collection(f'{swing_bone_chain.name} collisions')
        """swing_chains_collection.children.link(chain_collection)"""
        master_collection_props.swing_chains_collection.children.link(chain_collection)
        chain_collection.children.link(chain_swing_bones_collection)
        chain_collection.children.link(chain_collision_collection)
        for bone_index, swing_bone in enumerate(swing_bone_chain.swing_bones):
            # Set Up Swing Bone Capsules
            blender_bone: bpy.types.Bone = context.object.data.bones.get(swing_bone.name)
            if blender_bone is None:
                continue
            if len(blender_bone.children) != 1:
                continue
            child_bone = blender_bone.children[0]
            if child_bone.name.endswith("_null"):
                skin_to_start_only = True
            else:
                skin_to_start_only = False
            cap = create_meshes.make_capsule_object(
                swing_bone.name,
                swing_bone.collision_size[0], 
                swing_bone.collision_size[1], 
                (0,0,0),
                (0,0,0),
                blender_bone,
                child_bone,
                skin_to_start_only)
            swing_bone.blender_object = cap
            parent_swing_bone_collision(context.object, cap, chain_index, bone_index)
            chain_swing_bones_collection.objects.link(cap)
            swing_bone_collision_collection = new_swing_collection(f'{swing_bone_chain.name} {swing_bone.name} collisions')
            chain_collision_collection.children.link(swing_bone_collision_collection)
            '''
            for swing_bone_collision in swing_bone.collisions:
                # Set Up A Collection for this bone's collisions, 'link' collision objects to it.
                collision = collision_name_to_collision.get(swing_bone_collision.target_collision_name)
                if collision is None:
                    operator.report({'WARNING'}, f"Could not find collision {swing_bone_collision.target_collision_name} for Swing bone {blender_bone.name}")
                    continue
                if collision.blender_object is None:
                    operator.report({'WARNING'}, f"Collision {swing_bone_collision.target_collision_name} for Swing bone {blender_bone.name} has missing blender object")
                    continue
                swing_bone_collision_collection.objects.link(collision.blender_object)
            '''

class SUB_OP_swing_export(Operator):
    bl_idname = 'sub.swing_export'
    bl_label = 'Export swing.prc'
    bl_description = 'Choose where to export swing.prc for the active armature'

    filter_glob: StringProperty(
        default='*.prc',
        options={'HIDDEN'},
    )

    filepath: StringProperty(subtype='FILE_PATH')

    @classmethod
    def poll(cls, context):
        arma: bpy.types.Object = context.object
        if not arma or arma.type != 'ARMATURE':
            return False
        ssd: SUB_PG_sub_swing_data = arma.data.sub_swing_data
        if len(ssd.swing_bone_chains) == 0:
            cls.poll_message_set('Add or import at least one swing bone chain before exporting')
            return False
        return True

    def invoke(self, context, _event):
        ssp = context.scene.sub_scene_properties
        # Use the last directory if available
        if ssp.last_swing_directory:
            self.filepath = os.path.join(ssp.last_swing_directory, 'swing.prc')
        else:
            self.filepath = 'swing.prc'
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        raw = self.filepath.strip()
        if not raw:
            self.report({'ERROR'}, 'Choose an export file path')
            return {'CANCELLED'}
        path = Path(bpy.path.abspath(raw))
        if path.suffix.lower() != '.prc':
            path = path.with_suffix('.prc')
        if path.is_dir():
            self.report({'ERROR'}, 'Choose a .prc file path, not a folder')
            return {'CANCELLED'}
        ssp = context.scene.sub_scene_properties
        ssp.last_swing_directory = str(path.parent)
        try:
            swing_prc_export(self, context, str(path))
        except OSError as exc:
            self.report({'ERROR'}, f'Could not export swing.prc: {exc}')
            return {'CANCELLED'}
        return {'FINISHED'}

'''
A 'list' in the prc is really a 'struct' with entries (hash, list).
swing.prc format
pyprc.param.struct([
    (pyprc.param.struct([
        (pyprc.hash('swingbones'), pyprc.param.list([

        ]))
    ])),
])
    swingbones: list_struct i.e. struct([(hash('swingbones'), list)])
        struct([ # One for each swing bone chain
            name: hash_struct aka struct([hash(hash_name), hash(hash_value)])
            start_bonename: hash_struct
            end_bonename: hash_struct
            params: list_struct i.e. struct([(hash('params'), list)])
                struct([ # One for each swing bone in this chain
                airresistance: float_struct i.e. struct([(hash('airresistance'))])
                ])
                ...
        ])
        ...
    list aka struct([hash(bone_name.lower() + col), list]) # the collisions for each swing bone re-listed
        hash40(collision_name)
        ...

'''
def new_prc_list(list_name):
    add_hash_label(list_name)
    return pyprc.param.struct([
        (pyprc.hash(list_name),pyprc.param.list([]))
    ])

def new_prc_struct():
    return pyprc.param.struct([])

def new_prc_hash(hash_name: str|int, hash_value: str|int):
    regex = r"^0x[\da-f]{10}$"
    if isinstance(hash_name, str):
        matches = re.match(regex, hash_name)
        if matches is not None:
            hash_name = int(hash_name, base=16)

    if isinstance(hash_value, str):
        matches = re.match(regex, hash_value)
        if matches is not None:
            hash_value = int(hash_value, base=16)

    return pyprc.param.struct([
        (pyprc.hash(hash_name), pyprc.param.hash(pyprc.hash(hash_value)))
    ])

def new_prc_float(float_name: str| int, float_value: float):
    return pyprc.param.struct([
        (pyprc.hash(float_name), pyprc.param.float(float_value))
    ])

def new_prc_byte(byte_name: str|int, byte_value: int):
    return pyprc.param.struct([
        (pyprc.hash(byte_name), pyprc.param.i8(byte_value))
    ])
def new_prc_int(int_name: str|int, int_value: int):
    return pyprc.param.struct([
        (pyprc.hash(int_name), pyprc.param.i32(int_value))
    ])
def extend_struct(struct, new_thing):
    struct.set_struct(list(struct) + list(new_thing))

class PrcStruct():
    _prc_struct = None
    def __init__(self, params: list = []):
        self._prc_struct = pyprc.param.struct([])
        for param in params:
            self += param
    def __iter__(self):
        return self._prc_struct.__iter__()
    def __iadd__(self, other):
        self.extend_struct(other)
        return self
    def __repr__(self):
        return self._prc_struct.__repr__()
    def get_param(self):
        return self._prc_struct
    def extend_struct(self, new_prc_param):
        self._prc_struct.set_struct(list(self._prc_struct) + list(new_prc_param))
        return self
    def save(self, path):
        self._prc_struct.save(path)

class PrcList(PrcStruct):
    def __init__(self, list_name: str):
        self._prc_struct = pyprc.param.struct([
            (pyprc.hash(list_name), pyprc.param.list([]))
        ])
    def __iadd__(self, other):
        self.extend_list(other)
        return self
    def get_prc_list(self):
        return list(self._prc_struct)[0][1]
    def get_prc_list_as_py_list(self):
        return list(self.get_prc_list())
    def extend_list(self, new_prc_param: PrcStruct):
        self.get_prc_list().set_list(self.get_prc_list_as_py_list() + [new_prc_param.get_param()])
        return self

class PrcHash40():
    _prc_param = None
    def __init__(self, hash_value):
        if isinstance(hash_value, str):
            regex = r"0x[\da-f]{10}"
            matches = re.match(regex, hash_value)
            if matches is not None:
                hash_value = int(hash_value, base=16)

        self._prc_param = pyprc.param.hash(pyprc.hash(hash_value))
    def get_param(self):
        return self._prc_param
    def __repr__(self):
        return self._prc_param.__repr__()

from ..core.export_progress import export_progress


def _resolve_bone_collision(ssd: SUB_PG_sub_swing_data, ref: SUB_PG_swing_bone_collision):
    attr = SHAPE_COLLECTIONS.get(ref.collision_type)
    if not attr:
        return None
    items = getattr(ssd, attr)
    return items[ref.collision_index] if 0 <= ref.collision_index < len(items) else None


def build_swing_prc(armature_data: Armature):
    """Pack the editable swing configuration without writing labels or files."""
    # forward declaration for typechecking.
    swing_bone_chain: SUB_PG_swing_bone_chain
    swing_bone: SUB_PG_swing_bone 
    collision: SUB_PG_swing_bone_collision 
    sphere: SUB_PG_swing_sphere
    oval: SUB_PG_swing_oval
    ellipsoid: SUB_PG_swing_ellipsoid
    capsule: SUB_PG_swing_capsule
    plane: SUB_PG_swing_plane
    connection: SUB_PG_swing_connection

    ssd: SUB_PG_sub_swing_data = armature_data.sub_swing_data
    prc_root = PrcStruct()
    # Add 'swingbones' list
    swing_bone_chains_list = PrcList('swingbones')
    for swing_bone_chain in ssd.swing_bone_chains:
        '''
        swing_bone_chain_struct  = PrcStruct()
        swing_bone_chain_struct += new_prc_hash('name', swing_bone_chain.name)
        swing_bone_chain_struct += new_prc_hash('start_bonename', swing_bone_chain.start_bone_name.lower())
        swing_bone_chain_struct += new_prc_hash('end_bonename', swing_bone_chain.end_bone_name.lower())
        swing_bone_param_list    = PrcList('params')
        swing_bone_chain_struct += swing_bone_param_list
        swing_bone_chain_struct += new_prc_byte('isskirt', swing_bone_chain.is_skirt)
        swing_bone_chain_struct += new_prc_int('rotateorder', swing_bone_chain.rotate_order)
        swing_bone_chain_struct += new_prc_byte('curverotatex', swing_bone_chain.is_skirt)
        if swing_bone_chain.has_unk_8 == True:
            swing_bone_chain_struct += new_prc_byte(0x0f7316a113, swing_bone_chain.unk_8)
        '''
        swing_bone_param_list    = PrcList('params')
        swing_bone_chain_struct  = PrcStruct([
            new_prc_hash('name', swing_bone_chain.name),
            new_prc_hash('start_bonename', swing_bone_chain.start_bone_name.lower()),
            new_prc_hash('end_bonename', swing_bone_chain.end_bone_name.lower()),
            swing_bone_param_list,
            new_prc_byte('isskirt', swing_bone_chain.is_skirt),
            new_prc_int('rotateorder', swing_bone_chain.rotate_order),
            new_prc_byte('curverotatex', swing_bone_chain.curve_rotate_x),
        ])
        if swing_bone_chain.has_unk_8 == True:
            swing_bone_chain_struct += new_prc_byte(0x0f7316a113, swing_bone_chain.unk_8)
        for swing_bone in swing_bone_chain.swing_bones:
            '''
            swing_bone_params_struct = PrcStruct()
            swing_bone_params_struct += new_prc_float('airresistance', swing_bone.air_resistance)
            swing_bone_params_struct += new_prc_float('waterresistance', swing_bone.water_resistance)
            swing_bone_params_struct += new_prc_float('minanglez', degrees(swing_bone.angle_z[0]))
            swing_bone_params_struct += new_prc_float('maxanglez', degrees(swing_bone.angle_z[1]))
            swing_bone_params_struct += new_prc_float('minangley', degrees(swing_bone.angle_y[0]))
            swing_bone_params_struct += new_prc_float('maxangley', degrees(swing_bone.angle_y[1]))
            swing_bone_params_struct += new_prc_float('collisionsizetip', swing_bone.collision_size[1])
            swing_bone_params_struct += new_prc_float('collisionsizeroot', swing_bone.collision_size[0])
            swing_bone_params_struct += new_prc_float('frictionrate', swing_bone.friction_rate)
            swing_bone_params_struct += new_prc_float('goalstrength', swing_bone.goal_strength)
            swing_bone_params_struct += new_prc_float(0x0cc10e5d3a, swing_bone.unk_11)
            swing_bone_params_struct += new_prc_float('localgravity', swing_bone.local_gravity)
            swing_bone_params_struct += new_prc_float('fallspeedscale', swing_bone.fall_speed_scale)
            swing_bone_params_struct += new_prc_byte('groundhit', swing_bone.ground_hit)
            swing_bone_params_struct += new_prc_float('windaffect', swing_bone.wind_affect)
            '''
            collision_list = PrcList('collisions')
            swing_bone_params_struct = PrcStruct([
                new_prc_float('airresistance', swing_bone.air_resistance),
                new_prc_float('waterresistance', swing_bone.water_resistance),
                new_prc_float('minanglez', degrees(swing_bone.angle_z[0])),
                new_prc_float('maxanglez', degrees(swing_bone.angle_z[1])),
                new_prc_float('minangley', degrees(swing_bone.angle_y[0])),
                new_prc_float('maxangley', degrees(swing_bone.angle_y[1])),
                new_prc_float('collisionsizetip', swing_bone.collision_size[1]),
                new_prc_float('collisionsizeroot', swing_bone.collision_size[0]),
                new_prc_float('frictionrate', swing_bone.friction_rate),
                new_prc_float('goalstrength', swing_bone.goal_strength),
                new_prc_float('inertialmass', swing_bone.inertial_mass),
                new_prc_float('localgravity', swing_bone.local_gravity),
                new_prc_float('fallspeedscale', swing_bone.fall_speed_scale),
                new_prc_byte('groundhit', swing_bone.ground_hit),
                new_prc_float('windaffect', swing_bone.wind_affect),
                collision_list,
            ])
            added_cols = 0
            for swing_bone_collision in swing_bone.collisions:
                c = _resolve_bone_collision(ssd, swing_bone_collision)
                if c is not None:
                    collision_list += PrcHash40(c.name)
                    added_cols += 1
            if added_cols == 0:
                collision_list += PrcHash40("")
            swing_bone_param_list += swing_bone_params_struct
        swing_bone_chains_list += swing_bone_chain_struct
    prc_root += swing_bone_chains_list

    # add spheres
    spheres_list = PrcList('spheres')
    for sphere in ssd.spheres:
        spheres_list += PrcStruct([
            new_prc_hash('name', sphere.name),
            new_prc_hash('bonename', sphere.bone.lower()),
            new_prc_float('cx', sphere.offset.y),
            new_prc_float('cy', -sphere.offset.x),
            new_prc_float('cz', sphere.offset.z),
            new_prc_float('radius', sphere.radius),
        ])
    prc_root += spheres_list
    
    # add ovals
    ovals_list = PrcList('ovals')
    for oval in ssd.ovals:
        ovals_list += PrcStruct([
            new_prc_hash('name', oval.name),
            new_prc_hash('start_bonename', oval.start_bone_name.lower()),
            new_prc_hash('end_bonename', oval.end_bone_name.lower()),
            new_prc_float('radius', oval.radius),
            new_prc_float('start_offset_x',  oval.start_offset.y),
            new_prc_float('start_offset_y', -oval.start_offset.x),
            new_prc_float('start_offset_z',  oval.start_offset.z),
            new_prc_float('end_offset_x',  oval.end_offset.y),
            new_prc_float('end_offset_y', -oval.end_offset.x),
            new_prc_float('end_offset_z',  oval.end_offset.z),
        ])
    prc_root += ovals_list

    # add ellipsoids
    ellipsoids_list = PrcList('ellipsoids')
    for ellipsoid in ssd.ellipsoids:
        ellipsoids_list += PrcStruct([
            new_prc_hash('name', ellipsoid.name),
            new_prc_hash('bonename', ellipsoid.bone_name.lower()),
            new_prc_float('cx',  ellipsoid.offset.y),
            new_prc_float('cy', -ellipsoid.offset.x),
            new_prc_float('cz',  ellipsoid.offset.z),
            new_prc_float('rx',  ellipsoid.rotation.y),
            new_prc_float('ry', -ellipsoid.rotation.x),
            new_prc_float('rz',  ellipsoid.rotation.z),
            new_prc_float('sx',  ellipsoid.scale.y),
            new_prc_float('sy',  ellipsoid.scale.x),
            new_prc_float('sz',  ellipsoid.scale.z),
        ])
    prc_root += ellipsoids_list

    # add capsules
    capsules_list = PrcList('capsules')
    for capsule in ssd.capsules:
        capsules_list += PrcStruct([
            new_prc_hash('name', capsule.name),
            new_prc_hash('start_bonename', capsule.start_bone_name.lower()),
            new_prc_hash('end_bonename', capsule.end_bone_name.lower()),
            new_prc_float('start_offset_x',  capsule.start_offset.y),
            new_prc_float('start_offset_y', -capsule.start_offset.x),
            new_prc_float('start_offset_z',  capsule.start_offset.z),
            new_prc_float('end_offset_x',  capsule.end_offset.y),
            new_prc_float('end_offset_y', -capsule.end_offset.x),
            new_prc_float('end_offset_z',  capsule.end_offset.z),
            new_prc_float('start_radius',  capsule.start_radius),
            new_prc_float('end_radius',  capsule.end_radius),
        ])
    prc_root += capsules_list

    # add planes
    planes_list = PrcList('planes')
    for plane in ssd.planes:
        planes_list += PrcStruct([
            new_prc_hash('name', plane.name),
            new_prc_hash('bonename', plane.bone_name.lower()),
            new_prc_float('nx',  plane.ny),
            new_prc_float('ny',  -plane.nx),
            new_prc_float('nz',  plane.nz),
            new_prc_float('distance', plane.distance),
        ])
    prc_root += planes_list

    # add connections
    connections_list = PrcList('connections')
    for connection in ssd.connections:
        connections_list += PrcStruct([
            new_prc_hash('start_bonename', connection.start_bone_name.lower()),
            new_prc_hash('end_bonename', connection.end_bone_name.lower()),
            new_prc_float('radius', connection.radius),
            new_prc_float('length', connection.length),
        ])
    prc_root += connections_list

    # add swing bone collisions lists
    for swing_bone_chain in ssd.swing_bone_chains:
        for swing_bone in swing_bone_chain.swing_bones:
            swing_bone_collision_list = PrcList(swing_bone.name.lower() + 'col')
            #for collision in swing_bone.collisions:
                #swing_bone_collision_list += PrcHash40(collision.target_collision_name)
            for swing_bone_collision in swing_bone.collisions:
                c = _resolve_bone_collision(ssd, swing_bone_collision)
                if c is not None:
                    swing_bone_collision_list += PrcHash40(c.name)
            prc_root += swing_bone_collision_list

    return prc_root.get_param()


@export_progress
def swing_prc_export(operator: Operator, context: Context, filepath: str):
    armature_data = context.object.data
    ssd = armature_data.sub_swing_data
    prc_root = build_swing_prc(armature_data)

    # Save all hashes used in the export to ParamLabels.csv
    operator.report({'INFO'}, "Saving hashes to ParamLabels.csv...")
    
    # Save swing bone chain hashes
    for swing_bone_chain in ssd.swing_bone_chains:
        # Chain name
        add_hash_to_param_labels(swing_bone_chain.name, swing_bone_chain.name)
        # Start and end bone names (lowercase as used in PRC)
        add_hash_to_param_labels(swing_bone_chain.start_bone_name.lower(), swing_bone_chain.start_bone_name.lower())
        add_hash_to_param_labels(swing_bone_chain.end_bone_name.lower(), swing_bone_chain.end_bone_name.lower())
        
        # Individual bone names and collision list hashes
        for swing_bone in swing_bone_chain.swing_bones:
            bone_lower = swing_bone.name.lower()
            add_hash_to_param_labels(bone_lower, bone_lower)
            # Collision list hash (bone_name + "col")
            collision_hash = bone_lower + "col"
            add_hash_to_param_labels(collision_hash, collision_hash)
    
    # Save collision hashes
    for sphere in ssd.spheres:
        add_hash_to_param_labels(sphere.name, sphere.name)
        add_hash_to_param_labels(sphere.bone.lower(), sphere.bone.lower())
    
    for oval in ssd.ovals:
        add_hash_to_param_labels(oval.name, oval.name)
        add_hash_to_param_labels(oval.start_bone_name.lower(), oval.start_bone_name.lower())
        add_hash_to_param_labels(oval.end_bone_name.lower(), oval.end_bone_name.lower())
    
    for ellipsoid in ssd.ellipsoids:
        add_hash_to_param_labels(ellipsoid.name, ellipsoid.name)
        add_hash_to_param_labels(ellipsoid.bone_name.lower(), ellipsoid.bone_name.lower())
    
    for capsule in ssd.capsules:
        add_hash_to_param_labels(capsule.name, capsule.name)
        add_hash_to_param_labels(capsule.start_bone_name.lower(), capsule.start_bone_name.lower())
        add_hash_to_param_labels(capsule.end_bone_name.lower(), capsule.end_bone_name.lower())
    
    for plane in ssd.planes:
        add_hash_to_param_labels(plane.name, plane.name)
        add_hash_to_param_labels(plane.bone_name.lower(), plane.bone_name.lower())
    
    for connection in ssd.connections:
        add_hash_to_param_labels(connection.start_bone_name.lower(), connection.start_bone_name.lower())
        add_hash_to_param_labels(connection.end_bone_name.lower(), connection.end_bone_name.lower())
    
    # Save standard PRC structure hashes
    standard_hashes = [
        'swingbones', 'spheres', 'ovals', 'ellipsoids', 'capsules', 'planes', 'connections',
        'name', 'start_bonename', 'end_bonename', 'params', 'bonename', 'collisions',
        'isskirt', 'rotateorder', 'curverotatex', 'airresistance', 'waterresistance',
        'minanglez', 'maxanglez', 'minangley', 'maxangley', 'collisionsizetip', 'collisionsizeroot',
        'frictionrate', 'goalstrength', 'inertialmass', 'localgravity', 'fallspeedscale',
        'groundhit', 'windaffect', 'cx', 'cy', 'cz', 'radius', 'start_offset_x', 'start_offset_y',
        'start_offset_z', 'end_offset_x', 'end_offset_y', 'end_offset_z', 'rx', 'ry', 'rz',
        'sx', 'sy', 'sz', 'start_radius', 'end_radius', 'nx', 'ny', 'nz', 'distance', 'length'
    ]
    
    for hash_label in standard_hashes:
        add_hash_to_param_labels(hash_label, hash_label)

    prc_root.save(filepath)

def _sanitize_preset_stem(raw: str) -> str:
    stem = raw.strip()
    if stem.lower().endswith('.py'):
        stem = stem[:-3]
    stem = re.sub(r'[^a-z0-9_-]+', '_', stem.lower()).strip('_')
    return stem


class SUB_OT_swing_preset_add(bpy.types.Operator):
    """Save the physical property values of the current swing bone as a preset"""
    bl_description = 'Save the physical property values of the current swing bone as a preset'
    bl_idname = "sub.swing_preset_add"
    bl_label = "Add Swing Values Preset"
    bl_options = {'REGISTER', 'UNDO'}
    
    preset_name: bpy.props.StringProperty(
        name="Name",
        description="Name of the preset to add",
        default="New Preset"
    )
    
    @classmethod
    def poll(cls, context):
        _, _, active_bone = _active_chain_and_bone(context)
        return active_bone is not None
    
    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)
    
    def execute(self, context):
        from . import preset_handler

        _, _, active_bone = _active_chain_and_bone(context)
        if active_bone is None:
            return {'CANCELLED'}

        stem = _sanitize_preset_stem(self.preset_name)
        if not stem:
            self.report({'ERROR'}, 'Enter a valid preset name (letters, numbers, spaces, or underscores)')
            return {'CANCELLED'}
        filename = stem + '.py'

        # Create presets directory if it doesn't exist
        presets_dir = preset_handler.get_swing_presets_dir()
        os.makedirs(presets_dir, exist_ok=True)
        filepath = os.path.join(presets_dir, filename)
        
        # Generate the preset Python code - ONLY focus on the physical properties
        with open(filepath, 'w') as f:
            f.write('import bpy\n\n')
            f.write('# This preset contains physical property values for swing bones\n')
            f.write('# Apply this to any active swing bone to use these values\n\n')
            
            f.write('def apply_preset(swing_bone):\n')
            f.write(f'    swing_bone.air_resistance = {active_bone.air_resistance}\n')
            f.write(f'    swing_bone.water_resistance = {active_bone.water_resistance}\n')
            f.write(f'    swing_bone.angle_z = ({active_bone.angle_z[0]}, {active_bone.angle_z[1]})\n')
            f.write(f'    swing_bone.angle_y = ({active_bone.angle_y[0]}, {active_bone.angle_y[1]})\n')
            f.write(f'    swing_bone.collision_size = ({active_bone.collision_size[0]}, {active_bone.collision_size[1]})\n')
            f.write(f'    swing_bone.friction_rate = {active_bone.friction_rate}\n')
            f.write(f'    swing_bone.goal_strength = {active_bone.goal_strength}\n')
            f.write(f'    swing_bone.inertial_mass = {active_bone.inertial_mass}\n')
            f.write(f'    swing_bone.local_gravity = {active_bone.local_gravity}\n')
            f.write(f'    swing_bone.fall_speed_scale = {active_bone.fall_speed_scale}\n')
            f.write(f'    swing_bone.ground_hit = {active_bone.ground_hit}\n')
            f.write(f'    swing_bone.wind_affect = {active_bone.wind_affect}\n')
            
            # Add code that runs when the preset is loaded
            f.write('\n# Get the active swing bone when preset is loaded\n')
            f.write('swing_data = bpy.context.object.data.sub_swing_data\n')
            f.write('active_chain = swing_data.swing_bone_chains[swing_data.active_swing_bone_chain_index]\n')
            f.write('active_bone = active_chain.swing_bones[active_chain.active_swing_bone_index]\n')
            f.write('apply_preset(active_bone)\n')
        
        # Update the UI to show the new preset immediately
        from . import preset_handler
        preset_handler.update_enum_items(context)
        context.scene.sub_swing_preset = os.path.splitext(filename)[0]
        
        self.report({'INFO'}, f"Saved preset: {filename}")
        return {'FINISHED'}

class SUB_OT_swing_preset_remove(bpy.types.Operator):
    """Delete the selected preset"""
    bl_description = 'Delete the selected preset'
    bl_idname = "sub.swing_preset_remove"
    bl_label = "Remove Swing Values Preset"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        return context.scene.sub_swing_preset and context.scene.sub_swing_preset != '--'
    
    def execute(self, context):
        from . import preset_handler
        preset = context.scene.sub_swing_preset
        
        if preset == '--':
            self.report({'ERROR'}, "No preset selected")
            return {'CANCELLED'}
        
        # Add .py extension if needed
        if not preset.endswith('.py'):
            preset += '.py'
        
        # Get the full path to the preset file
        presets_dir = preset_handler.get_swing_presets_dir()
        filepath = os.path.join(presets_dir, preset)
        
        # Delete the file
        if os.path.exists(filepath):
            os.remove(filepath)
            self.report({'INFO'}, f"Deleted preset: {preset}")
            
            # Reset the current selection
            context.scene.sub_swing_preset = '--'
            preset_handler.update_enum_items(context)
            
            return {'FINISHED'}
        else:
            self.report({'ERROR'}, f"Preset file not found: {filepath}")
            return {'CANCELLED'}

class SUB_OT_swing_preset_apply(bpy.types.Operator):
    """Apply physical property values from the selected preset to the current swing bone"""
    bl_description = 'Apply physical property values from the selected preset to the current swing bone'
    bl_idname = "sub.swing_preset_apply"
    bl_label = "Apply Swing Values Preset"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        _, _, active_bone = _active_chain_and_bone(context)
        return bool(active_bone is not None
                    and context.scene.sub_swing_preset
                    and context.scene.sub_swing_preset != '--')
    
    def execute(self, context):
        from . import preset_handler
        
        preset = context.scene.sub_swing_preset
        if preset == '--':
            self.report({'ERROR'}, "No preset selected")
            return {'CANCELLED'}
        
        if preset_handler.set_preset(preset, context):
            self.report({'INFO'}, f"Applied preset: {preset}")
            return {'FINISHED'}
        else:
            self.report({'ERROR'}, f"Failed to apply preset: {preset}")
            return {'CANCELLED'}

def get_preset_names():
    """Helper function to get preset names for enum property"""
    from . import preset_handler
    
    # Get the presets directory
    presets_dir = preset_handler.get_swing_presets_dir()
    
    # Check if directory exists
    if not os.path.exists(presets_dir):
        return []
    
    # Return list of Python files without extension
    return [os.path.splitext(f)[0] for f in os.listdir(presets_dir) if f.endswith('.py')]


class SUB_OT_swing_chain_preset_add(bpy.types.Operator):
    """Save the physical property values of the current swing bone chain as a preset"""
    bl_description = 'Save the physical property values of the current swing bone chain as a preset'
    bl_idname = "sub.swing_chain_preset_add"
    bl_label = "Add Swing Chain Preset"
    bl_options = {'REGISTER', 'UNDO'}
    
    preset_name: bpy.props.StringProperty(
        name="Name",
        description="Name of the chain preset to add",
        default="New Chain Preset"
    )
    
    @classmethod
    def poll(cls, context):
        _, active_chain, _ = _active_chain_and_bone(context)
        return active_chain is not None and len(active_chain.swing_bones) > 0
    
    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)
    
    def execute(self, context):
        from . import preset_handler

        _, active_chain, _ = _active_chain_and_bone(context)
        if active_chain is None or len(active_chain.swing_bones) == 0:
            return {'CANCELLED'}

        stem = _sanitize_preset_stem(self.preset_name)
        if not stem:
            self.report({'ERROR'}, 'Enter a valid preset name (letters, numbers, spaces, or underscores)')
            return {'CANCELLED'}
        filename = stem + '.py'

        # Create chain presets directory if it doesn't exist
        presets_dir = preset_handler.get_swing_chain_presets_dir()
        os.makedirs(presets_dir, exist_ok=True)
        filepath = os.path.join(presets_dir, filename)
        
        # Generate the preset Python code for the entire chain
        with open(filepath, 'w') as f:
            f.write('import bpy\n\n')
            f.write('# This preset contains chain settings and all bone values for a swing bone chain\n')
            f.write('# Apply this to any active swing bone chain to use these values\n\n')
            
            # Store chain info
            f.write('# Chain configuration\n')
            f.write('CHAIN_CONFIG = {\n')
            f.write(f'    "is_skirt": {active_chain.is_skirt},\n')
            f.write(f'    "rotate_order": {active_chain.rotate_order},\n')
            f.write(f'    "curve_rotate_x": {active_chain.curve_rotate_x},\n')
            f.write(f'    "has_unk_8": {active_chain.has_unk_8},\n')
            f.write(f'    "unk_8": {active_chain.unk_8}\n')
            f.write('}\n\n')
            
            # Store bone values for each bone in the chain
            f.write('# Bone values for each bone in the chain\n')
            f.write('BONE_VALUES = [\n')
            for i, bone in enumerate(active_chain.swing_bones):
                f.write('    {\n')
                f.write(f'        "air_resistance": {bone.air_resistance},\n')
                f.write(f'        "water_resistance": {bone.water_resistance},\n')
                f.write(f'        "angle_z": ({bone.angle_z[0]}, {bone.angle_z[1]}),\n')
                f.write(f'        "angle_y": ({bone.angle_y[0]}, {bone.angle_y[1]}),\n')
                f.write(f'        "collision_size": ({bone.collision_size[0]}, {bone.collision_size[1]}),\n')
                f.write(f'        "friction_rate": {bone.friction_rate},\n')
                f.write(f'        "goal_strength": {bone.goal_strength},\n')
                f.write(f'        "inertial_mass": {bone.inertial_mass},\n')
                f.write(f'        "local_gravity": {bone.local_gravity},\n')
                f.write(f'        "fall_speed_scale": {bone.fall_speed_scale},\n')
                f.write(f'        "ground_hit": {bone.ground_hit},\n')
                f.write(f'        "wind_affect": {bone.wind_affect}\n')
                f.write('    }')
                if i < len(active_chain.swing_bones) - 1:
                    f.write(',')
                f.write('\n')
            f.write(']\n\n')
            
            # Add function to apply chain configuration
            f.write('def apply_chain_config(chain):\n')
            f.write('    """Apply chain configuration to a swing bone chain"""\n')
            f.write('    chain.is_skirt = CHAIN_CONFIG["is_skirt"]\n')
            f.write('    chain.rotate_order = CHAIN_CONFIG["rotate_order"]\n')
            f.write('    chain.curve_rotate_x = CHAIN_CONFIG["curve_rotate_x"]\n')
            f.write('    chain.has_unk_8 = CHAIN_CONFIG["has_unk_8"]\n')
            f.write('    chain.unk_8 = CHAIN_CONFIG["unk_8"]\n\n')
            
            # Add function to apply bone values
            f.write('def apply_bone_values(bone, values):\n')
            f.write('    """Apply bone values to a swing bone"""\n')
            f.write('    bone.air_resistance = values["air_resistance"]\n')
            f.write('    bone.water_resistance = values["water_resistance"]\n')
            f.write('    bone.angle_z = values["angle_z"]\n')
            f.write('    bone.angle_y = values["angle_y"]\n')
            f.write('    bone.collision_size = values["collision_size"]\n')
            f.write('    bone.friction_rate = values["friction_rate"]\n')
            f.write('    bone.goal_strength = values["goal_strength"]\n')
            f.write('    bone.inertial_mass = values["inertial_mass"]\n')
            f.write('    bone.local_gravity = values["local_gravity"]\n')
            f.write('    bone.fall_speed_scale = values["fall_speed_scale"]\n')
            f.write('    bone.ground_hit = values["ground_hit"]\n')
            f.write('    bone.wind_affect = values["wind_affect"]\n\n')
            
            # Add function to apply preset with bone count checking
            f.write('def apply_chain_preset():\n')
            f.write('    """Apply the chain preset to the active swing bone chain"""\n')
            f.write('    swing_data = bpy.context.object.data.sub_swing_data\n')
            f.write('    active_chain = swing_data.swing_bone_chains[swing_data.active_swing_bone_chain_index]\n')
            f.write('    \n')
            f.write('    # Apply chain configuration\n')
            f.write('    apply_chain_config(active_chain)\n')
            f.write('    \n')
            f.write('    # Check bone count and handle mismatches\n')
            f.write('    preset_bone_count = len(BONE_VALUES)\n')
            f.write('    target_bone_count = len(active_chain.swing_bones)\n')
            f.write('    \n')
            f.write('    if preset_bone_count == target_bone_count:\n')
            f.write('        # Perfect match - apply directly\n')
            f.write('        for i, bone_values in enumerate(BONE_VALUES):\n')
            f.write('            apply_bone_values(active_chain.swing_bones[i], bone_values)\n')
            f.write('    else:\n')
            f.write('        # Bone count mismatch - trigger dialog\n')
            f.write('        bpy.ops.sub.swing_chain_preset_apply_mismatch(\n')
            f.write('            "INVOKE_DEFAULT",\n')
            f.write(f'            preset_name="{filename[:-3]}"\n')  # Remove .py extension
            f.write('        )\n\n')
            
            # Add code that runs when the preset is loaded
            f.write('# Apply the chain preset when this file is executed\n')
            f.write('apply_chain_preset()\n')
        
        # Update the UI to show the new preset immediately
        from . import preset_handler
        preset_handler.update_chain_enum_items(context)
        context.scene.sub_swing_chain_preset = os.path.splitext(filename)[0]
        
        self.report({'INFO'}, f"Saved chain preset: {filename}")
        return {'FINISHED'}


class SUB_OT_swing_chain_preset_remove(bpy.types.Operator):
    """Delete the selected chain preset"""
    bl_description = 'Delete the selected chain preset'
    bl_idname = "sub.swing_chain_preset_remove"
    bl_label = "Remove Swing Chain Preset"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        return context.scene.sub_swing_chain_preset and context.scene.sub_swing_chain_preset != '--'
    
    def execute(self, context):
        from . import preset_handler
        preset = context.scene.sub_swing_chain_preset
        
        if preset == '--':
            self.report({'ERROR'}, "No chain preset selected")
            return {'CANCELLED'}
        
        # Add .py extension if needed
        if not preset.endswith('.py'):
            preset += '.py'
        
        # Get the full path to the preset file
        presets_dir = preset_handler.get_swing_chain_presets_dir()
        filepath = os.path.join(presets_dir, preset)
        
        # Delete the file
        if os.path.exists(filepath):
            os.remove(filepath)
            self.report({'INFO'}, f"Deleted chain preset: {preset}")
            
            # Reset the current selection
            context.scene.sub_swing_chain_preset = '--'
            preset_handler.update_chain_enum_items(context)
            
            return {'FINISHED'}
        else:
            self.report({'ERROR'}, f"Chain preset file not found: {filepath}")
            return {'CANCELLED'}


class SUB_OT_swing_chain_preset_apply(bpy.types.Operator):
    """Apply physical property values from the selected chain preset to the current swing bone chain"""
    bl_description = 'Apply physical property values from the selected chain preset to the current swing bone chain'
    bl_idname = "sub.swing_chain_preset_apply"
    bl_label = "Apply Swing Chain Preset"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        _, active_chain, _ = _active_chain_and_bone(context)
        return bool(active_chain is not None
                    and len(active_chain.swing_bones) > 0
                    and context.scene.sub_swing_chain_preset
                    and context.scene.sub_swing_chain_preset != '--')
    
    def execute(self, context):
        from . import preset_handler
        
        preset = context.scene.sub_swing_chain_preset
        if preset == '--':
            self.report({'ERROR'}, "No chain preset selected")
            return {'CANCELLED'}
        
        status = preset_handler.set_chain_preset(preset, context)
        if status == 'APPLIED':
            self.report({'INFO'}, f"Applied chain preset: {preset}")
            return {'FINISHED'}
        if status == 'MISMATCH':
            bpy.ops.sub.swing_chain_preset_apply_mismatch(
                "INVOKE_DEFAULT",
                preset_name=preset
            )
            return {'FINISHED'}
        self.report({'ERROR'}, f"Failed to load chain preset: {preset}")
        return {'CANCELLED'}


class SUB_OT_swing_chain_preset_apply_mismatch(bpy.types.Operator):
    """Handle bone count mismatch when applying chain presets with flexible bone mapping"""
    bl_description = 'Handle bone count mismatch when applying chain presets with flexible bone mapping'
    bl_idname = "sub.swing_chain_preset_apply_mismatch"
    bl_label = "Apply Chain Preset - Bone Mapping"
    bl_options = {'REGISTER', 'UNDO'}
    
    preset_name: bpy.props.StringProperty(name="Preset Name")
    
    # Store bone mapping data
    preset_bone_count: bpy.props.IntProperty(default=0)
    target_bone_count: bpy.props.IntProperty(default=0)
    
    # Collection of bone mappings
    bone_mappings: bpy.props.CollectionProperty(type=SUB_PG_bone_mapping)
    
    def setup_bone_mappings(self, context):
        """Setup bone mappings based on target bones"""
        from . import preset_handler
        
        preset_data = preset_handler.get_chain_preset_data(self.preset_name)
        if not preset_data or 'bone_values' not in preset_data:
            return
        
        # Get current chain
        sub_swing_data = context.object.data.sub_swing_data
        active_chain = sub_swing_data.swing_bone_chains[sub_swing_data.active_swing_bone_chain_index]
        
        # Clear existing mappings
        self.bone_mappings.clear()
        
        # Create mapping for each target bone
        for i, target_bone in enumerate(active_chain.swing_bones):
            mapping = self.bone_mappings.add()
            mapping.target_bone_name = target_bone.name
            
            # Set default mapping if possible (map to corresponding preset bone)
            if i < self.preset_bone_count:
                mapping.preset_bone_index = i
                mapping.preset_bone_selection = str(i)
            else:
                mapping.preset_bone_index = -1
                mapping.preset_bone_selection = 'NONE'
    
    def invoke(self, context, event):
        global _active_mismatch_operator
        _active_mismatch_operator = self
        
        from . import preset_handler
        
        # Load preset to check bone counts
        preset_path = os.path.join(preset_handler.get_swing_chain_presets_dir(), self.preset_name + '.py')
        if not os.path.exists(preset_path):
            self.report({'ERROR'}, f"Preset file not found: {preset_path}")
            return {'CANCELLED'}
        
        # Load preset data safely
        preset_data = preset_handler.get_chain_preset_data(self.preset_name)
        if not preset_data or 'bone_values' not in preset_data:
            self.report({'ERROR'}, f"Invalid preset or preset not found: {self.preset_name}")
            return {'CANCELLED'}
        
        # Get current chain
        sub_swing_data = context.object.data.sub_swing_data
        active_chain = sub_swing_data.swing_bone_chains[sub_swing_data.active_swing_bone_chain_index]
        
        self.preset_bone_count = len(preset_data['bone_values'])
        self.target_bone_count = len(active_chain.swing_bones)
        
        # Setup bone mappings
        self.setup_bone_mappings(context)
        
        return context.window_manager.invoke_props_dialog(self, width=400)
    
    def draw(self, context):
        layout = self.layout
        
        # Header information - more compact
        row = layout.row()
        row.label(text=f"Preset: {self.preset_name}", icon='PRESET')
        
        # Bone count information - single line
        row = layout.row()
        row.label(text=f"Preset: {self.preset_bone_count} bones", icon='BONE_DATA')
        row.label(text=f"Target: {self.target_bone_count} bones", icon='ARMATURE_DATA')
        
        layout.separator()
        
        # Create the mapping list interface - more compact
        layout.label(text="Bone Mapping:")
        
        # Create a scrollable area for many bones
        col = layout.column()
        
        # Each target bone gets its own compact row
        for i, mapping in enumerate(self.bone_mappings):
            row = col.row()
            
            # Use split to control spacing better
            split = row.split(factor=0.6)
            
            # Left side: Target bone info - compact
            left = split.row()
            left.label(text=f"T{i+1}:", icon='ARMATURE_DATA')
            left.label(text=mapping.target_bone_name[:15] + "..." if len(mapping.target_bone_name) > 15 else mapping.target_bone_name)
            
            # Right side: Dropdown - takes remaining space
            right = split.row()
            right.prop(mapping, "preset_bone_selection", text="")
        
        layout.separator()
        
        # Quick action buttons - more compact
        row = layout.row()
        row.operator("sub.swing_chain_preset_mapping_auto", text="Auto", icon='AUTO').preset_name = self.preset_name
        row.operator("sub.swing_chain_preset_mapping_clear", text="Clear", icon='X').preset_name = self.preset_name
    
    def execute(self, context):
        global _active_mismatch_operator
        
        from . import preset_handler
        
        # Load preset data safely
        preset_data = preset_handler.get_chain_preset_data(self.preset_name)
        if not preset_data:
            self.report({'ERROR'}, f"Failed to load preset: {self.preset_name}")
            _active_mismatch_operator = None
            return {'CANCELLED'}
        
        # Get current chain
        sub_swing_data = context.object.data.sub_swing_data
        active_chain = sub_swing_data.swing_bone_chains[sub_swing_data.active_swing_bone_chain_index]
        
        # Apply chain configuration
        if 'chain_config' in preset_data:
            chain_config = preset_data['chain_config']
            active_chain.is_skirt = chain_config["is_skirt"]
            active_chain.rotate_order = chain_config["rotate_order"]
            active_chain.curve_rotate_x = chain_config["curve_rotate_x"]
            active_chain.has_unk_8 = chain_config["has_unk_8"]
            active_chain.unk_8 = chain_config["unk_8"]
        
        # Apply bone values with custom mapping
        bone_values = preset_data['bone_values']
        target_bones = active_chain.swing_bones
        
        applied_count = 0
        for i, mapping in enumerate(self.bone_mappings):
            if i < len(target_bones) and mapping.preset_bone_index >= 0:
                preset_index = mapping.preset_bone_index
                if preset_index < len(bone_values):
                    preset_handler.apply_bone_values_to_bone(target_bones[i], bone_values[preset_index])
                    applied_count += 1
        
        # Clear the global reference
        _active_mismatch_operator = None
        
        self.report({'INFO'}, f"Applied chain preset: {self.preset_name} with {applied_count} bone mappings")
        return {'FINISHED'}
    
    def cancel(self, context):
        global _active_mismatch_operator
        _active_mismatch_operator = None
        return {'CANCELLED'}


class SUB_OT_swing_chain_preset_mapping_auto(bpy.types.Operator):
    """Automatically map preset bones to target bones in order"""
    bl_description = 'Automatically map preset bones to target bones in order'
    bl_idname = "sub.swing_chain_preset_mapping_auto"
    bl_label = "Auto Map Bones"
    bl_options = {'REGISTER', 'UNDO'}
    
    preset_name: bpy.props.StringProperty(name="Preset Name")
    
    def execute(self, context):
        global _active_mismatch_operator
        
        # Access the active mismatch operator and auto-map bones
        if _active_mismatch_operator:
            min_count = min(_active_mismatch_operator.preset_bone_count, _active_mismatch_operator.target_bone_count)
            
            for i in range(len(_active_mismatch_operator.bone_mappings)):
                if i < min_count:
                    _active_mismatch_operator.bone_mappings[i].preset_bone_index = i
                    _active_mismatch_operator.bone_mappings[i].preset_bone_selection = str(i)
                else:
                    _active_mismatch_operator.bone_mappings[i].preset_bone_index = -1
                    _active_mismatch_operator.bone_mappings[i].preset_bone_selection = 'NONE'
            
            # Force a redraw of the dialog
            for area in context.screen.areas:
                if area.type in {'VIEW_3D', 'PROPERTIES'}:
                    area.tag_redraw()
        
        self.report({'INFO'}, f"Auto-mapped {min_count if _active_mismatch_operator else 0} bones")
        return {'FINISHED'}


class SUB_OT_swing_chain_preset_mapping_clear(bpy.types.Operator):
    """Clear all bone mappings"""
    bl_description = 'Clear all bone mappings'
    bl_idname = "sub.swing_chain_preset_mapping_clear"
    bl_label = "Clear All Mappings"
    bl_options = {'REGISTER', 'UNDO'}
    
    preset_name: bpy.props.StringProperty(name="Preset Name")
    
    def execute(self, context):
        global _active_mismatch_operator
        
        # Access the active mismatch operator and clear all mappings
        if _active_mismatch_operator:
            for mapping in _active_mismatch_operator.bone_mappings:
                mapping.preset_bone_index = -1
                mapping.preset_bone_selection = 'NONE'
            
            # Force a redraw of the dialog
            for area in context.screen.areas:
                if area.type in {'VIEW_3D', 'PROPERTIES'}:
                    area.tag_redraw()
        
        self.report({'INFO'}, "Cleared all bone mappings")
        return {'FINISHED'}


