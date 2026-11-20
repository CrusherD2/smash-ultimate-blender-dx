"""Turn a Smash animation without rotating its gameplay root channels."""

from itertools import count
from math import ceil, degrees, floor, radians

import bpy
from bpy.props import EnumProperty, FloatProperty, StringProperty
from mathutils import Matrix, Vector

from ..anim import data_overlay
from ..anim.fcurve_compat import ensure_fcurve_for_datablock, get_fcurves_for_assigned_slot
from . import anim_layers_compat as layers, data_layers
from .create_animation_rig import canonical_bone_name, find_target_armature


def _base_clip(rig):
    if layers.anim_layers_enabled(rig):
        strip = layers.layer_strip(rig, 0)
        if strip is not None and strip.action is not None:
            return strip.action, strip.action_slot
    anim = rig.animation_data
    if anim is not None and anim.action is not None and not anim.use_tweak_mode:
        return anim.action, anim.action_slot
    return layers.viewport_driving_action(rig)


def _base_data_clip(rig, action):
    from ..anim.loop_lab.sampling import paired_sap_action

    if layers.anim_layers_enabled(rig):
        base = next(iter(layers.layers(rig)), None)
        uid = base.get(data_layers.UID_KEY) if base is not None else None
        for track in data_layers.tagged_tracks(rig.data):
            if data_layers.track_uid(track) == uid and not data_layers.is_vis_track(track) and track.strips:
                return track.strips[0].action
        return paired_sap_action(rig, action)
    paired = paired_sap_action(rig, action)
    if paired is not None:
        return paired
    return data_overlay.base_action(rig.data.animation_data)


def _turn_roots(rig, locked, excluded):
    # Protect ancestors too: rotating an ancestor would move a protected bone
    # even if the protected bone's local curves were copied verbatim.
    protected = set()
    excluded_roots = set()
    for bone in rig.pose.bones:
        name = canonical_bone_name(bone.name).casefold()
        if name in excluded:
            excluded_roots.add(bone.name)
        if name in locked or name in excluded:
            protected.add(bone.name)
            protected.update(parent.name for parent in bone.parent_recursive)
    return [
        bone for bone in rig.pose.bones
        if bone.name not in protected
        and (bone.parent is None or bone.parent.name in protected)
        and not any(parent.name in excluded_roots for parent in bone.parent_recursive)
    ]


def _clip_bounds(action, curves):
    if action.use_frame_range:
        return tuple(action.frame_range)
    keyed = [curve.range() for curve in curves if not curve.is_empty]
    if not keyed:
        raise ValueError('The selected action slot has no animation.')
    return min(bounds[0] for bounds in keyed), max(bounds[1] for bounds in keyed)


def _time_samples(scene, action, curves, scope):
    if scope == 'CURRENT':
        return [scene.frame_current + scene.frame_subframe]
    if scope == 'SCENE':
        start, end = scene.frame_start, scene.frame_end
    else:
        start, end = _clip_bounds(action, curves)
    return sorted({start, end, *range(ceil(start), floor(end) + 1)})


def _boundary_samples(action, curves, frames, scope):
    """Keep new or edited channels from extrapolating the turn across the clip."""
    if scope == 'ACTION':
        return set()
    low, high = _clip_bounds(action, curves)
    before, after = ceil(frames[0]) - 1, floor(frames[-1]) + 1
    return {frame for frame in (before, after) if low <= frame <= high}


def _rotation_property(bone):
    if bone.rotation_mode == 'QUATERNION':
        return 'rotation_quaternion'
    if bone.rotation_mode == 'AXIS_ANGLE':
        return 'rotation_axis_angle'
    return 'rotation_euler'


def _output_name(rig, source, angle, paired):
    # Earlier supported Blender versions limit ID names to 63 UTF-8 bytes.
    # Leave room for the SAP lookup convention and for repeated turns.
    budget = 63 - (len(f'{rig.name}  SAP Data'.encode('utf-8')) if paired else 0)
    label = f'Turn {degrees(angle):+.1f}°'
    for index in count():
        ending = f'.{index:03}' if index else ''
        available = budget - len(ending)
        if available <= 0:
            raise ValueError('The armature name is too long to name its rotated action and paired SAP data.')
        prefix_bytes = available - len(label.encode('utf-8')) - 1
        if prefix_bytes > 0:
            prefix = source.name.encode('utf-8')[:prefix_bytes].decode('utf-8', errors='ignore')
            name = f'{prefix} {label}{ending}'.lstrip()
        else:
            name = label.encode('utf-8')[:available].decode('utf-8', errors='ignore') + ending
        if name not in bpy.data.actions and (not paired or f'{rig.name} {name} SAP Data' not in bpy.data.actions):
            return name


def rotate_clip(context, rig, angle, *, scope='ACTION', pivot='Hip',
                locked=('Trans', 'Rot', 'Hip'), excluded=('Throw',)):
    source, slot = _base_clip(rig)
    if source is None or slot is None:
        raise ValueError('Assign a pose action to the armature before rotating.')
    scene = context.scene
    roots = _turn_roots(rig, {name.casefold() for name in locked}, {name.casefold() for name in excluded})
    if not roots:
        raise ValueError('No bone branches are eligible for rotation.')
    pivot_bone = rig.pose.bones.get(pivot) if pivot else None
    if pivot and pivot_bone is None:
        matches = [bone for bone in rig.pose.bones if canonical_bone_name(bone.name) == pivot]
        if len(matches) != 1:
            raise ValueError(f'Choose a pivot bone. {pivot!r} is missing or ambiguous.')
        pivot_bone = matches[0]

    data_source = _base_data_clip(rig, source)
    output_name = _output_name(rig, source, angle, data_source is not None)
    rotation = Matrix.Rotation(angle, 4, 'Z')
    paths = {
        bone.name: (bone.path_from_id('location'), bone.path_from_id(_rotation_property(bone)))
        for bone in roots
    }
    edited_paths = {path for pair in paths.values() for path in pair}
    samples = {}
    previous = {}
    connected = set()
    output = data_output = None
    try:
        with layers.isolated_action(rig, context, source, slot) as anim:
            curves = get_fcurves_for_assigned_slot(rig)
            frames = _time_samples(scene, source, curves, scope)
            boundaries = _boundary_samples(source, curves, frames, scope)
            for curve in curves:
                if curve.data_path in edited_paths and (curve.sampled_points or any(
                    not modifier.mute for modifier in curve.modifiers
                )):
                    raise ValueError(f'Bake the sampled or modified F-Curve first. {curve.data_path}')
            for frame in sorted(set(frames) | boundaries):
                whole = floor(frame)
                scene.frame_set(whole, subframe=frame - whole)
                center = pivot_bone.head.copy() if pivot_bone is not None else Vector((0, 0, 0))
                turn = Matrix.Translation(center) @ rotation @ Matrix.Translation(-center)
                for bone in roots:
                    rest = bone.bone.matrix_local
                    parent = bone.parent
                    parent_space = {} if parent is None else {
                        'parent_matrix': parent.matrix,
                        'parent_matrix_local': parent.bone.matrix_local,
                    }
                    # Transform local channels before constraints so they still
                    # evaluate once, against the rotated IK controls.
                    pose = bone.bone.convert_local_to_pose(bone.matrix_basis, rest, **parent_space)
                    basis = bone.matrix_basis if frame in boundaries else bone.bone.convert_local_to_pose(
                        turn @ pose, rest, invert=True, **parent_space,
                    )
                    location, quaternion, _ = basis.decompose()
                    if bone.bone.use_connect:
                        if (location - bone.location).length > 1e-5:
                            connected.add(bone.name)
                        location = bone.location.copy()
                    mode = bone.rotation_mode
                    prior = previous.get(bone.name)
                    if mode == 'QUATERNION':
                        quaternion.make_compatible(prior if prior is not None else bone.rotation_quaternion)
                        value = quaternion
                    elif mode == 'AXIS_ANGLE':
                        axis, angle_value = quaternion.to_axis_angle()
                        value = (angle_value, *axis)
                    else:
                        value = quaternion.to_euler(mode, prior if prior is not None else bone.rotation_euler)
                    previous[bone.name] = value
                    for path, channels in zip(paths[bone.name], (location, value)):
                        for index, channel in enumerate(channels):
                            samples.setdefault((bone.name, path, index), []).append((frame, channel))

            output = source.copy()
            output.name = output_name
            output.use_fake_user = True
            anim.action = output
            anim.action_slot = output.slots[slot.identifier]
            for (name, path, index), values in samples.items():
                curve = ensure_fcurve_for_datablock(output, rig, path, index, name)
                for key in reversed(list(curve.keyframe_points)):
                    if frames[0] <= key.co.x <= frames[-1]:
                        curve.keyframe_points.remove(key, fast=True)
                for frame, value in values:
                    if frame in boundaries and any(key.co.x == frame for key in curve.keyframe_points):
                        continue
                    key = curve.keyframe_points.insert(frame, value, options={'FAST'})
                    key.interpolation = 'LINEAR'
                curve.update()
        if data_source is not None:
            data_output = data_source.copy()
            data_output.name = f'{rig.name} {output.name} SAP Data'
            data_output.use_fake_user = True
    except Exception:
        for action in (data_output, output):
            if action is not None:
                bpy.data.actions.remove(action)
        raise
    return output, sorted(connected)


class SUB_OP_rotate_animation(bpy.types.Operator):
    bl_idname = 'sub.rotate_animation'
    bl_label = 'Rotate Animation'
    bl_description = 'Turn the base clip into a new action while keeping its root motion and gameplay keys'
    bl_options = {'REGISTER', 'UNDO'}

    angle: FloatProperty(name='Turn', subtype='ANGLE', default=radians(35), soft_min=-radians(180), soft_max=radians(180))
    scope: EnumProperty(name='Frames', items=(
        ('ACTION', 'Whole Action', 'Rotate the complete base clip'),
        ('SCENE', 'Scene Range', 'Rotate the scene frame range in the copy'),
        ('CURRENT', 'Current Frame', 'Rotate only at the current frame in the copy'),
    ))
    pivot: StringProperty(name='Pivot Bone', default='Hip', description='Clear to turn around the armature origin')
    locked: StringProperty(name='Keep Keys', default='Trans, Rot, Hip', description='Comma-separated bones whose keys stay intact')
    excluded: StringProperty(name='Exclude Branches', default='Throw', description='Comma-separated roots whose entire branches stay intact')

    @classmethod
    def poll(cls, context):
        rig = find_target_armature(context)
        return context.mode in {'POSE', 'OBJECT'} and rig is not None and _base_clip(rig)[0] is not None

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        rig = find_target_armature(context)
        source, _ = _base_clip(rig)
        if source is not None:
            self.layout.label(text=f'Source action: {source.name}', icon='ACTION')
        self.layout.prop(self, 'angle')
        self.layout.prop(self, 'scope')
        self.layout.prop_search(self, 'pivot', rig.data, 'bones')
        self.layout.prop(self, 'locked')
        self.layout.prop(self, 'excluded')

    def execute(self, context):
        rig = find_target_armature(context)
        try:
            output, connected = rotate_clip(
                context, rig, self.angle, scope=self.scope, pivot=self.pivot,
                locked={name.strip() for name in self.locked.split(',') if name.strip()},
                excluded={name.strip() for name in self.excluded.split(',') if name.strip()},
            )
        except (RuntimeError, ValueError) as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        if connected:
            self.report({'WARNING'}, f'Created {output.name}. Connected bones turn at their joints: {", ".join(connected)}.')
        else:
            self.report({'INFO'}, f'Created action {output.name}. Select it in the Action Editor to preview.')
        return {'FINISHED'}
