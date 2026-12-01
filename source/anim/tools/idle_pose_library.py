import bpy
import json
import re
from pathlib import Path
from bpy.types import Operator
from bpy.props import StringProperty

from ....dependencies import ssbh_data_py
from ..import_anim import get_hierarchy_order
from .anim_flip import apply_smash_node_to_bone, collect_excluded_bone_names, mirror_smash_pose_data
from .mirror_animation import rotate_hip_180


# LegC and ClavicleC are fixed in the SSBU engine: keys written there are
# rejected, so the idle poses never touch them.
_ENGINE_FIXED_BONES = re.compile(r"(?:LegC|ClavicleC)[LR]?(?:\.\d+)?", re.IGNORECASE)


def is_engine_fixed_bone(name):
    return bool(_ENGINE_FIXED_BONES.fullmatch(name))


def get_predefined_poses():
    """Get list of predefined pose names"""
    return [
        ("a00wait1", "a00wait1", "Basic wait animation"),
        ("a02run", "a02run", "Run animation"),
        ("a05squatwait", "a05squatwait", "Squat wait animation"),
        ("a04fall", "a04fall", "Fall animation"),
        ("a04fallaerial", "a04fallaerial", "Aerial fall animation"),
        ("a04fallspecial", "a04fallspecial", "Special fall animation"),
    ]

def initialize_predefined_poses(context):
    """Refresh predefined poses from the current animation folder."""
    ssp = context.scene.sub_scene_properties
    
    refresh_idle_poses(ssp)


def refresh_idle_poses(ssp):
    """Rebuild file-backed entries from the active folder; retain saved custom poses."""
    selected = (ssp.idle_pose_list[ssp.idle_pose_list_index].name
                if 0 <= ssp.idle_pose_list_index < len(ssp.idle_pose_list) else '')
    predefined = {pose[0] for pose in get_predefined_poses()}
    for index in reversed(range(len(ssp.idle_pose_list))):
        pose = ssp.idle_pose_list[index]
        if pose.name in predefined and not pose.is_custom:
            ssp.idle_pose_list.remove(index)
    folder = ssp.animation_import_folder_path
    available = ({p.stem.casefold() for p in Path(bpy.path.abspath(folder)).glob('*.nuanmb')}
                 if folder else set())
    existing_names = [pose.name for pose in ssp.idle_pose_list]
    
    # Add missing predefined poses
    for name, _, description in get_predefined_poses():
        if name not in existing_names and name.casefold() in available:
            new_pose = ssp.idle_pose_list.add()
            new_pose.name = name
            new_pose.data = ""  # Empty data indicates predefined pose
    ssp.idle_pose_list_index = next(
        (i for i, pose in enumerate(ssp.idle_pose_list) if pose.name == selected), 0)

def apply_pose_with_options(context, pose_data_str, include_trans=True, mirrored=False, rotate_180=False, ik_enabled=None):
    """Apply pose data with the specified options.

    ik_enabled=None matches IK controls whenever the rig has them; an explicit
    True/False is kept for scripts and tests. Finger and custom-component
    controls on an animation rig are always matched to the idle pose.
    """
    # Animation Layers' depsgraph handler re-syncs the NLA during the per-bone
    # updates below, which re-evaluates the animation over the pose being set.
    from ..layers import anim_layers_compat
    with anim_layers_compat.paused():
        return _apply_pose_with_options(context, pose_data_str, include_trans, mirrored, rotate_180, ik_enabled)


def _apply_pose_with_options(context, pose_data_str, include_trans=True, mirrored=False, rotate_180=False, ik_enabled=None):
    armature = context.active_object
    current_frame = context.scene.frame_current
    
    if not armature or armature.type != 'ARMATURE':
        return {'CANCELLED'}, "No armature selected"
    
    if not pose_data_str:
        return {'CANCELLED'}, "No pose data available"
    
    from ...rig.ik import ik_channels
    from ...rig import create_animation_rig as rig
    output_states = [(con, con.mute) for _, con, _ in ik_channels.outputs(armature)]
    output_states.extend((con, con.mute) for _, con, _ in ik_channels.toe_outputs(armature))
    paused = rig._IK_FK_MUTE_SYNC_PAUSED
    rig.pause_ik_fk_mute_sync(True)
    try:
        for con, _ in output_states:
            con.mute = True
        context.view_layer.update()
        reordered_bones = get_hierarchy_order(list(armature.pose.bones))
        
        # Get the stored pose data
        pose_data = json.loads(pose_data_str)
        
        # Same Smash-space flip as Mirror Animation / Studio SB (Hip and Trans included).
        if mirrored:
            excluded_bones = collect_excluded_bone_names(armature, include_fingers=True)
            pose_data = mirror_smash_pose_data(pose_data, excluded_bones=excluded_bones)
        
        # Create a mapping for quick access to stored node data
        bone_to_node_data = {}
        for bone in armature.pose.bones:
            if bone.name in pose_data:
                if is_engine_fixed_bone(bone.name):
                    # SSBU rejects keys on these, so never pose or key them.
                    continue
                # Skip Trans bone if include_trans is False
                if not include_trans and bone.name == "Trans":
                    continue
                
                bone_to_node_data[bone] = pose_data[bone.name]
        
        # Process bones in hierarchy order using the shared Smash→Blender apply path
        for bone in reordered_bones:
            if bone not in bone_to_node_data:
                continue
            apply_smash_node_to_bone(bone, bone_to_node_data[bone])
            context.view_layer.update()
        
        bones_to_key = list(bone_to_node_data.keys())
        additive_note = ""

        keyframed_count = 0
        from ..layers import anim_layers_compat
        if anim_layers_compat.anim_layers_enabled(armature):
            # Key the active layer so the layers up to it combine to this pose
            # (offsets on Add/Combine layers); the blend type is left alone.
            values = {}
            for bone in bones_to_key:
                rotation = 'rotation_quaternion' if bone.rotation_mode == 'QUATERNION' else 'rotation_euler'
                for prop in ('location', rotation, 'scale'):
                    values[f'{bone.path_from_id()}.{prop}'] = dict(enumerate(getattr(bone, prop)))
                keyframed_count += 1
            conflicts = anim_layers_compat.write_pose_to_active_layer(
                context, armature, {current_frame: values},
                group_for=lambda path: path.split('"')[1])
            if conflicts:
                additive_note = f" (layers above override it: {', '.join(conflicts)})"
        else:
            for bone in bones_to_key:
                bone.keyframe_insert(data_path="location", frame=current_frame, group=bone.name)

                if bone.rotation_mode == 'QUATERNION':
                    bone.keyframe_insert(data_path="rotation_quaternion", frame=current_frame, group=bone.name)
                else:
                    bone.keyframe_insert(data_path="rotation_euler", frame=current_frame, group=bone.name)

                bone.keyframe_insert(data_path="scale", frame=current_frame, group=bone.name)
                keyframed_count += 1
        
        
        # Update the view and ensure pose is fully applied before mirroring
        context.view_layer.update()
        for area in context.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()
        
        # Small delay to ensure pose is fully processed
        import time
        time.sleep(0.01)
        
        # No need for additional mirroring - it's already done in the pose data if requested
        
        # Apply 180 rotate if requested (after pose application and mirroring)
        if rotate_180 and armature.animation_data and armature.animation_data.action:
            rotate_hip_180(armature, 'Y', only_active_frame=True, current_frame=current_frame)
        
        has_ik = bool(list(ik_channels.chains(armature)))
        if has_ik and (ik_enabled is None or ik_enabled):
            from ...rig import finger_sliders
            from ...rig.ik import ik_floor_contact
            # Keep stale component poses out of the IK source sample, as
            # animation import does. Live Floor Contact would also bake its
            # offset into the match, so it is off for the solve.
            muted_components = [(con, con.mute) for pb in armature.pose.bones for con in pb.constraints
                                if con.name.startswith('SUB Component ') or con.name.startswith(finger_sliders.FINGER_CON_PREFIX)]
            try:
                for con, _ in muted_components:
                    con.mute = True
                context.view_layer.update()
                with ik_floor_contact.suspended(context, armature):
                    ik_channels.match(context, armature, entire=False, key=True)
            finally:
                for con, state in muted_components:
                    try:
                        con.mute = state
                    except ReferenceError:
                        pass
                context.view_layer.update()
            rig._key_use_ik(armature, current_frame, limbs='BOTH', enabled=True)
            rig._set_ik_enabled(context, armature, True, limbs='BOTH')

        if rig.armature_has_animation_rig(armature):
            from ...rig.components import component_matching, component_workflow
            from ...rig import finger_sliders
            has_fingers = finger_sliders.has_finger_slider_constraints(armature)
            has_components = component_workflow.has_components(armature)
            if has_fingers or has_components:
                driving, _slot = anim_layers_compat.viewport_driving_action(armature)
                if driving is not None:
                    component_matching.match_animation(
                        context, armature, current_frame, current_frame,
                        include_fingers=has_fingers, match_ik=False)

        # Update the view
        for area in context.screen.areas:
            area.tag_redraw()
        
        return {'FINISHED'}, f"Applied idle pose to frame {current_frame}{additive_note}"
        
    except Exception as e:
        return {'CANCELLED'}, f"Error applying idle pose: {str(e)}"
    finally:
        for con, mute in output_states:
            con.mute = mute
        rig.pause_ik_fk_mute_sync(paused)
        context.view_layer.update()

class SUB_OP_store_idle_pose(Operator):
    bl_idname = "sub.store_idle_pose"
    bl_label = "Store Idle Pose"
    bl_description = "Store the first frame of an idle animation for later use"
    bl_options = {'REGISTER', 'UNDO'}
    
    filter_glob: StringProperty(
        default='*.nuanmb',
        options={'HIDDEN'}
    )
    filepath: StringProperty(subtype="FILE_PATH")
    
    @classmethod
    def poll(cls, context):
        return (context.mode == 'POSE' or context.mode == 'OBJECT') and context.active_object and context.active_object.type == 'ARMATURE'
    
    def invoke(self, context, event):
        # Check if we have a current animation folder from the animation importer
        ssp = context.scene.sub_scene_properties
        if hasattr(ssp, 'animation_import_folder_path') and ssp.animation_import_folder_path:
            # Set the filepath to start in the animation folder
            self.filepath = ssp.animation_import_folder_path
        
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}
    
    def execute(self, context):
        armature = context.active_object
        
        if not armature or armature.type != 'ARMATURE':
            self.report({'ERROR'}, "No armature selected")
            return {'CANCELLED'}
        
        # Store the filepath to access it later
        context.scene["idle_pose_filepath"] = self.filepath
        
        try:
            # Read the animation data
            ssbh_anim_data = ssbh_data_py.anim_data.read_anim(self.filepath)
            
            # Get the transform group
            transform_group = None
            for group in ssbh_anim_data.groups:
                if group.group_type.name == 'Transform':
                    transform_group = group
                    break
            
            if not transform_group:
                self.report({'ERROR'}, "No transform data found in animation")
                return {'CANCELLED'}
            
            # Store first frame pose data in scene properties
            pose_data = {}
            
            for node in transform_group.nodes:
                # Check if the bone exists in the armature
                if node.name in armature.pose.bones:
                    # Only process if there are values (should always be true)
                    if node.tracks and len(node.tracks) > 0 and len(node.tracks[0].values) > 0:
                        # Get the first frame's data
                        track = node.tracks[0]
                        
                        if len(track.values) > 0:
                            transform = track.values[0]
                            
                            # Store the serializable data
                            transform_data = {
                                "scale": [transform.scale[0], transform.scale[1], transform.scale[2]],
                                "rotation": [transform.rotation[0], transform.rotation[1], transform.rotation[2], transform.rotation[3]],
                                "translation": [transform.translation[0], transform.translation[1], transform.translation[2]],
                                "flags": {
                                    "override_translation": track.transform_flags.override_translation,
                                    "override_rotation": track.transform_flags.override_rotation,
                                    "override_scale": track.transform_flags.override_scale,
                                    "compensate_scale": track.compensate_scale
                                }
                            }
                            
                            # Store the data
                            pose_data[node.name] = transform_data
            
            # Store the pose data in a custom property as a JSON string
            context.scene["idle_pose_data"] = json.dumps(pose_data)
            
            # Store animation name for display
            context.scene["idle_pose_name"] = Path(self.filepath).stem
            
            # Add to the idle pose list
            ssp = context.scene.sub_scene_properties
            pose_name = Path(self.filepath).stem
            
            # Check if pose already exists in the list
            existing_pose = None
            for pose in ssp.idle_pose_list:
                if pose.name == pose_name:
                    existing_pose = pose
                    break
            
            if existing_pose:
                # Update existing pose
                existing_pose.data = json.dumps(pose_data)
                existing_pose.is_custom = True
            else:
                # Add new pose
                new_pose = ssp.idle_pose_list.add()
                new_pose.name = pose_name
                new_pose.data = json.dumps(pose_data)
                new_pose.is_custom = True
            
            self.report({'INFO'}, f"Successfully stored idle pose from {Path(self.filepath).name}")
            return {'FINISHED'}
            
        except Exception as e:
            self.report({'ERROR'}, f"Error reading animation file: {str(e)}")
            return {'CANCELLED'}


class SUB_OP_apply_idle_pose(Operator):
    bl_idname = "sub.apply_idle_pose"
    bl_label = "Apply Idle Pose"
    bl_description = "Apply the stored idle pose to the current frame"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        return (context.mode == 'POSE' or context.mode == 'OBJECT') and \
               context.active_object and context.active_object.type == 'ARMATURE' and \
               "idle_pose_data" in context.scene
    
    def execute(self, context):
        if "idle_pose_data" not in context.scene:
            self.report({'ERROR'}, "No idle pose data stored. Please store an idle pose first.")
            return {'CANCELLED'}
        
        # Get options from scene properties
        ssp = context.scene.sub_scene_properties
        include_trans = ssp.idle_pose_include_trans
        mirrored = ssp.idle_pose_mirrored
        rotate_180 = ssp.idle_pose_180_rotate
        
        # Get the stored pose data
        pose_data_str = context.scene["idle_pose_data"]
        
        # Apply the pose using the helper function
        result, message = apply_pose_with_options(context, pose_data_str, include_trans, mirrored, rotate_180)
        
        if result == {'FINISHED'}:
            self.report({'INFO'}, message)
        else:
            self.report({'ERROR'}, message)
        
        return result


class SUB_OP_apply_idle_pose_from_list(Operator):
    bl_idname = "sub.apply_idle_pose_from_list"
    bl_label = "Apply Selected Idle Pose"
    bl_description = "Apply the selected idle pose from the dropdown list"
    bl_options = {'REGISTER', 'UNDO'}
    
    @classmethod
    def poll(cls, context):
        return (context.mode == 'POSE' or context.mode == 'OBJECT') and \
               context.active_object and context.active_object.type == 'ARMATURE'
    
    def execute(self, context):
        ssp = context.scene.sub_scene_properties
        
        # Refresh saved scenes and pick up files added since the folder changed.
        initialize_predefined_poses(context)
        
        if not ssp.idle_pose_list:
            self.report({'ERROR'}, "No poses available in the library")
            return {'CANCELLED'}
        
        if ssp.idle_pose_list_index >= len(ssp.idle_pose_list):
            self.report({'ERROR'}, "Invalid pose selection")
            return {'CANCELLED'}
        
        selected_pose = ssp.idle_pose_list[ssp.idle_pose_list_index]
        
        # Check if this is a predefined pose without data
        pose_data_str = selected_pose.data
        if not selected_pose.is_custom and selected_pose.name in {p[0] for p in get_predefined_poses()}:
            # This is a predefined pose that needs to be loaded from animation file
            # Try to find the animation file in the animation import folder
            if hasattr(ssp, 'animation_import_folder_path') and ssp.animation_import_folder_path:
                animation_path = Path(bpy.path.abspath(ssp.animation_import_folder_path)) / f"{selected_pose.name}.nuanmb"
                if animation_path.exists():
                    # Load the animation data
                    try:
                        ssbh_anim_data = ssbh_data_py.anim_data.read_anim(str(animation_path))
                        
                        # Get the transform group
                        transform_group = None
                        for group in ssbh_anim_data.groups:
                            if group.group_type.name == 'Transform':
                                transform_group = group
                                break
                        
                        if not transform_group:
                            self.report({'ERROR'}, f"No transform data found in {selected_pose.name}")
                            return {'CANCELLED'}
                        
                        # Extract pose data
                        pose_data = {}
                        armature = context.active_object
                        
                        for node in transform_group.nodes:
                            # Check if the bone exists in the armature
                            if node.name in armature.pose.bones:
                                # Only process if there are values (should always be true)
                                if node.tracks and len(node.tracks) > 0 and len(node.tracks[0].values) > 0:
                                    # Get the first frame's data
                                    track = node.tracks[0]
                                    
                                    if len(track.values) > 0:
                                        transform = track.values[0]
                                        
                                        # Store the serializable data
                                        transform_data = {
                                            "scale": [transform.scale[0], transform.scale[1], transform.scale[2]],
                                            "rotation": [transform.rotation[0], transform.rotation[1], transform.rotation[2], transform.rotation[3]],
                                            "translation": [transform.translation[0], transform.translation[1], transform.translation[2]],
                                            "flags": {
                                                "override_translation": track.transform_flags.override_translation,
                                                "override_rotation": track.transform_flags.override_rotation,
                                                "override_scale": track.transform_flags.override_scale,
                                                "compensate_scale": track.compensate_scale
                                            }
                                        }
                                        
                                        # Store the data
                                        pose_data[node.name] = transform_data
                        
                        # Keep file-backed data local so it never outlives its folder context.
                        pose_data_str = json.dumps(pose_data)
                        
                    except Exception as e:
                        self.report({'ERROR'}, f"Error loading {selected_pose.name}: {str(e)}")
                        return {'CANCELLED'}
                else:
                    self.report({'ERROR'}, f"Animation file {selected_pose.name}.nuanmb not found in {ssp.animation_import_folder_path}")
                    return {'CANCELLED'}
            else:
                self.report({'ERROR'}, f"No animation folder path set. Please import a model first or store a custom pose.")
                return {'CANCELLED'}
        
        # Get options from scene properties
        include_trans = ssp.idle_pose_include_trans
        mirrored = ssp.idle_pose_mirrored
        rotate_180 = ssp.idle_pose_180_rotate
        
        # Apply the pose using the helper function
        result, message = apply_pose_with_options(context, pose_data_str, include_trans, mirrored, rotate_180)
        
        if result == {'FINISHED'}:
            self.report({'INFO'}, f"Applied '{selected_pose.name}' pose - {message.split('-')[-1].strip()}")
        else:
            self.report({'ERROR'}, message)
        
        return result
