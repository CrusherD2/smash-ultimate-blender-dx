"""Temporary preview actions (repeated cycles, A → B transitions).

Entering a preview saves the armature's actions, slots and the scene range on
scene.sub_loop_lab.preview; exiting restores them exactly and deletes every
preview action and marker.
"""
import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, IntProperty, PointerProperty, StringProperty
from mathutils import Quaternion

from ..fcurve_bulk import PoseKeyWriter
from .sampling import (
    ROOT_MOTION_BONE, assign, current_actions, paired_sap_action, root_motion_bones, sample_action,
)
from .timeline import (
    blend_length, cycle_index, cycle_seams, cycle_source_frames, lerp, slerp, transition_frames,
)

PREVIEW_NAME = 'LoopLab_Preview'
CANCEL_FRAME_MARKER = 'Cancel Frame'
# Where game_dash calls enable_transition_term(FIGHTER_STATUS_TRANSITION_TERM_ID_DASH_TO_RUN).
DASH_TO_RUN_MARKER = 'Dash To Run'
MARKER_PREFIX = 'LoopLab: '
_CONSTANT_MATERIAL = ('custom_bool', 'pattern_index')


class SUB_PG_loop_lab_preview(bpy.types.PropertyGroup):
    active: BoolProperty()
    armature: PointerProperty(type=bpy.types.Object)
    object_action: PointerProperty(type=bpy.types.Action)
    object_slot: StringProperty()
    data_action: PointerProperty(type=bpy.types.Action)
    data_slot: StringProperty()
    frame_start: IntProperty()
    frame_end: IntProperty()
    frame_current: IntProperty()


def _state(scene):
    return scene.sub_loop_lab.preview


def _slot_identifier(id_data):
    anim = id_data.animation_data
    slot = getattr(anim, 'action_slot', None) if anim is not None else None
    return getattr(slot, 'identifier', '') if slot is not None else ''


def _restore(id_data, action, identifier):
    assign(id_data, action)
    if action is None or not identifier or not hasattr(action, 'slots'):
        return
    slot = next((slot for slot in action.slots if slot.identifier == identifier), None)
    if slot is not None:
        try:
            id_data.animation_data.action_slot = slot
        except (AttributeError, TypeError, RuntimeError):
            pass


def source_action(scene, arma):
    state = _state(scene)
    if state.active and state.armature == arma:
        return state.object_action
    return current_actions(arma)[0] if arma is not None else None


def _remove_preview_data(scene):
    for action in [action for action in bpy.data.actions if PREVIEW_NAME in action.name]:
        bpy.data.actions.remove(action)
    for marker in [marker for marker in scene.timeline_markers if marker.name.startswith(MARKER_PREFIX)]:
        scene.timeline_markers.remove(marker)


def exit_preview(scene):
    state = _state(scene)
    if not state.active:
        return
    arma = state.armature
    if arma is not None:
        _restore(arma, state.object_action, state.object_slot)
        _restore(arma.data, state.data_action, state.data_slot)
    scene.frame_start, scene.frame_end = state.frame_start, state.frame_end
    scene.frame_set(state.frame_current)
    _remove_preview_data(scene)
    state.active = False
    state.armature = None
    state.object_action = None
    state.data_action = None
    state.object_slot = state.data_slot = ''


@persistent
def exit_stale_previews(_=None):
    for scene in bpy.data.scenes:
        if scene.sub_loop_lab.preview.active:
            exit_preview(scene)


def _enter(scene, arma):
    """Save state (exiting any active preview first) and return fresh preview actions."""
    exit_preview(scene)
    state = _state(scene)
    state.armature = arma
    state.object_action, state.data_action = current_actions(arma)
    state.object_slot = _slot_identifier(arma)
    state.data_slot = _slot_identifier(arma.data)
    state.frame_start, state.frame_end = scene.frame_start, scene.frame_end
    state.frame_current = scene.frame_current
    state.active = True
    _remove_preview_data(scene)
    bone_preview = bpy.data.actions.new(PREVIEW_NAME)
    sap_preview = bpy.data.actions.new(f'{arma.name} {PREVIEW_NAME} SAP Data')
    assign(arma, bone_preview)
    assign(arma.data, sap_preview)
    return bone_preview, sap_preview


def _write_frames(arma, bone_preview, sap_preview, frames):
    """frames: list of (frame, {bone: (loc, rot, scale)}, {vis name: bool}, {(path, index): value},
    {(target, path, index): value})."""
    bones_writer = PoseKeyWriter(arma, interpolation='LINEAR')
    constant_writer = PoseKeyWriter(arma.data, interpolation='CONSTANT')
    linear_writer = PoseKeyWriter(arma.data, interpolation='LINEAR')
    entries = {entry.name: index for index, entry in enumerate(arma.data.sub_anim_properties.vis_track_entries)}
    previous_euler = {}
    for frame, poses, vis, mat, extra in frames:
        for (target, path, index), value in extra.items():
            writer = bones_writer if target == 'OBJECT' else linear_writer
            writer.stash_channel(path, index, frame, value, 'LoopLab Extras')
        for name, (loc, rot, scale) in poses.items():
            pose_bone = arma.pose.bones.get(name)
            if pose_bone is None:
                continue
            base = pose_bone.path_from_id()
            bones_writer.stash_vector(f'{base}.location', frame, loc, name)
            bones_writer.stash_vector(f'{base}.scale', frame, scale, name)
            quaternion = Quaternion(rot)
            mode = pose_bone.rotation_mode
            if mode == 'QUATERNION':
                path = f'{base}.rotation_quaternion'
                bones_writer.stash_vector(path, frame, quaternion, name)
                bones_writer.mark_quaternion(path)
            elif mode == 'AXIS_ANGLE':
                axis, angle = quaternion.to_axis_angle()
                bones_writer.stash_vector(f'{base}.rotation_axis_angle', frame, (angle, *axis), name)
            else:
                euler = quaternion.to_euler(mode, previous_euler[name]) if name in previous_euler else quaternion.to_euler(mode)
                previous_euler[name] = euler
                bones_writer.stash_vector(f'{base}.rotation_euler', frame, euler, name)
        for vis_name, visible in vis.items():
            index = entries.get(vis_name)
            if index is not None:
                constant_writer.stash_channel(
                    f'sub_anim_properties.vis_track_entries[{index}].value', 0, frame, float(visible), 'Visibility')
        for (path, index), value in mat.items():
            writer = constant_writer if path.endswith(_CONSTANT_MATERIAL) else linear_writer
            writer.stash_channel(path, index, frame, value, 'Material Preview')
    bones_writer.flush(bone_preview)
    constant_writer.flush(sap_preview)
    linear_writer.flush(sap_preview)


def _pose_at(samples, index, root_offset=None):
    pose = {name: (values[index].loc, values[index].rot, values[index].scale)
            for name, values in samples.basis.items()}
    if root_offset is not None and ROOT_MOTION_BONE in pose:
        loc, rot, scale = pose[ROOT_MOTION_BONE]
        pose[ROOT_MOTION_BONE] = (tuple(p + q for p, q in zip(loc, root_offset)), rot, scale)
    return pose


def _root_location(samples, index):
    values = samples.basis.get(ROOT_MOTION_BONE)
    return values[index].loc if values else None


def _marker_frame(action, name):
    marker = action.pose_markers.get(name) if name else None
    return None if marker is None else int(marker.frame)


def _vis_at(samples, index):
    return {name: values[index] for name, values in samples.vis.items()}


def _mat_at(samples, index):
    return {key: values[index] for key, values in samples.mat.items()}


def _extra_at(samples, index):
    return {key: values[index] for key, values in samples.extra.items()}


def _finish(scene, first, last, markers):
    scene.frame_start, scene.frame_end = first, last
    for name, frame in markers:
        scene.timeline_markers.new(MARKER_PREFIX + name, frame=frame)
    scene.frame_set(first)


def _bake(scene, arma, frames, markers):
    """Enter preview and write frames; on any failure restore the saved state."""
    bone_preview, sap_preview = _enter(scene, arma)
    try:
        _write_frames(arma, bone_preview, sap_preview, frames)
        _finish(scene, frames[0][0], frames[-1][0], markers)
    except BaseException:
        exit_preview(scene)
        raise


def bake_cycles(scene, arma, action, cycles):
    samples = sample_action(scene, arma, action, paired_sap_action(arma, action))
    start, end = samples.frames[0], samples.frames[-1]
    index_of = {frame: index for index, frame in enumerate(samples.frames)}
    # A Move loop keeps travelling: each repeat starts where the last one ended.
    travel = None
    if root_motion_bones(action) and ROOT_MOTION_BONE in samples.basis:
        first, last = _root_location(samples, 0), _root_location(samples, -1)
        travel = tuple(q - p for p, q in zip(first, last))
    frames = []
    for offset, source in enumerate(cycle_source_frames(start, end, cycles)):
        index = index_of[source]
        repeat = cycle_index(offset, start, end)
        root_offset = tuple(v * repeat for v in travel) if travel and repeat else None
        frames.append((start + offset, _pose_at(samples, index, root_offset), _vis_at(samples, index),
                       _mat_at(samples, index), _extra_at(samples, index)))
    _bake(scene, arma, frames, [('loop', seam) for seam in cycle_seams(start, end, cycles)])


def _blend_pose(frozen, target, weight):
    blended = {}
    for name, (loc, rot, scale) in target.items():
        if name not in frozen:
            blended[name] = (loc, rot, scale)
            continue
        a_loc, a_rot, a_scale = frozen[name]
        blended[name] = (lerp(a_loc, loc, weight), slerp(a_rot, rot, weight), lerp(a_scale, scale, weight))
    return blended


def _blend_values(frozen, target, weight):
    merged = dict(frozen)
    for key, value in target.items():
        merged[key] = lerp((frozen[key],), (value,), weight)[0] if key in frozen else value
    return merged


def bake_transition(scene, arma, action_a, action_b, switch_marker, blend_override, hard_cut):
    """Play A then B. switch_marker names a pose marker on A (CANCEL_FRAME_MARKER,
    DASH_TO_RUN_MARKER) to switch at instead of A's last frame; None uses the last frame."""
    a = sample_action(scene, arma, action_a, paired_sap_action(arma, action_a))
    b = sample_action(scene, arma, action_b, paired_sap_action(arma, action_b))
    a_index = {frame: index for index, frame in enumerate(a.frames)}
    b_index = {frame: index for index, frame in enumerate(b.frames)}
    transition = a.frames[-1]
    marked = _marker_frame(action_a, switch_marker)
    if marked is not None and a.frames[0] <= marked <= transition:
        transition = marked
    motion = getattr(action_b, 'sub_motion', None)
    motion_blend = motion.blend_frames if motion is not None and motion.synced else None
    blend = blend_length(blend_override, motion_blend, hard_cut)
    plan = transition_frames(a.frames[0], transition, b.frames[0], b.frames[-1], blend)

    frozen = a_index[transition]
    # When A moves the fighter (Move flag), B continues from A's root position
    # at the switch instead of snapping back to the world origin.
    root_offset = None
    if root_motion_bones(action_a):
        root_offset = _root_location(a, frozen)
    frames = []
    first_b = blend_end = None
    for offset, step in enumerate(plan):
        frame = a.frames[0] + offset
        if step.b_frame is None:
            index = a_index[step.a_frame]
            frames.append((frame, _pose_at(a, index), _vis_at(a, index), _mat_at(a, index), _extra_at(a, index)))
            continue
        first_b = frame if first_b is None else first_b
        index = b_index[step.b_frame]
        pose, mat = _pose_at(b, index, root_offset), _mat_at(b, index)
        if step.weight < 1.0:
            pose = _blend_pose(_pose_at(a, frozen), pose, step.weight)
            mat = _blend_values(_mat_at(a, frozen), mat, step.weight)
        elif blend > 0 and blend_end is None:
            blend_end = frame
        # Switches such as IK/FK change at the transition, like visibility.
        frames.append((frame, pose, _vis_at(b, index), mat, _extra_at(b, index)))
    markers = [(f'{action_a.name} → {action_b.name}', first_b)]
    if blend_end is not None:
        markers.append(('blend end', blend_end))
    _bake(scene, arma, frames, markers)
    return blend
