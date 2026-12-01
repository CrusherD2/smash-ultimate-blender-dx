"""Evaluate actions into ActionSamples for the Loop & Transition Lab."""
import re

import bpy

from ...core.blender_compat import assign_action
from ..fcurve_compat import (
    DOPESHEET_SPACER_PATH, get_all_action_fcurves, is_material_fcurve, is_visibility_fcurve,
)
from .analysis import ActionSamples, BoneSample

_VIS_INDEX = re.compile(r'vis_track_entries\[(\d+)\]')


def paired_sap_action(arma, action):
    if arma is None or action is None:
        return None
    return bpy.data.actions.get(f'{arma.name} {action.name} SAP Data')


ROOT_MOTION_BONE = 'Trans'


def root_motion_bones(action):
    """Bones whose travel is intended: Trans on actions flagged Move in the motion list."""
    motion = getattr(action, 'sub_motion', None)
    return {ROOT_MOTION_BONE} if motion is not None and motion.synced and motion.flag_move else set()


def action_frames(action):
    start, end = action.frame_range
    return list(range(int(round(start)), int(round(end)) + 1))


def assign(id_data, action):
    if id_data.animation_data is None:
        if action is None:
            return
        id_data.animation_data_create()
    assign_action(id_data.animation_data, action)


def current_actions(arma):
    obj = arma.animation_data.action if arma.animation_data else None
    data = arma.data.animation_data.action if arma.data.animation_data else None
    return obj, data


def _sample(matrix):
    loc, rot, scale = matrix.decompose()
    rot.normalize()
    return BoneSample(tuple(loc), tuple(rot), tuple(scale))


def sample_action(scene, arma, action, sap_action=None, frames=None):
    """Evaluate action frame by frame; restores actions and frame afterwards.

    The SAP auto-sync handler may swap the data action on frame change, so
    both actions are always restored.
    """
    frames = frames or action_frames(action)
    saved_frame = scene.frame_current
    saved_object, saved_data = current_actions(arma)
    names = [pose_bone.name for pose_bone in arma.pose.bones]
    bones = {name: [] for name in names}
    basis = {name: [] for name in names}
    try:
        assign(arma, action)
        if sap_action is not None:
            assign(arma.data, sap_action)
        for frame in frames:
            scene.frame_set(frame)
            for pose_bone in arma.pose.bones:
                matrix = pose_bone.matrix
                if pose_bone.parent is not None:
                    matrix = pose_bone.parent.matrix.inverted_safe() @ matrix
                bones[pose_bone.name].append(_sample(matrix))
                basis[pose_bone.name].append(_sample(pose_bone.matrix_basis))
    finally:
        assign(arma, saved_object)
        assign(arma.data, saved_data)
        scene.frame_set(saved_frame)
    vis, mat = _sap_values(arma, sap_action, frames)
    lengths = {bone.name: bone.length for bone in arma.data.bones}
    extra = _extra_values(action, sap_action, frames)
    return ActionSamples(frames, bones, lengths, basis, vis, mat, extra)


def _extra_values(action, sap_action, frames):
    """Non-bone object curves and non-visibility/material data curves."""
    extra = {}
    for fcurve in get_all_action_fcurves(action, id_type='OBJECT'):
        if not fcurve.data_path.startswith('pose.bones['):
            extra[('OBJECT', fcurve.data_path, fcurve.array_index)] = [fcurve.evaluate(f) for f in frames]
    if sap_action is not None:
        for fcurve in get_all_action_fcurves(sap_action, id_type='ARMATURE'):
            if (is_visibility_fcurve(fcurve) or is_material_fcurve(fcurve)
                    or fcurve.data_path == DOPESHEET_SPACER_PATH):
                continue
            extra[('ARMATURE', fcurve.data_path, fcurve.array_index)] = [fcurve.evaluate(f) for f in frames]
    return extra


def _sap_values(arma, sap_action, frames):
    vis, mat = {}, {}
    if sap_action is None:
        return vis, mat
    entries = arma.data.sub_anim_properties.vis_track_entries
    for fcurve in get_all_action_fcurves(sap_action, id_type='ARMATURE'):
        if is_visibility_fcurve(fcurve):
            index = int(_VIS_INDEX.search(fcurve.data_path).group(1))
            if index < len(entries):
                vis[entries[index].name] = [fcurve.evaluate(frame) >= 0.5 for frame in frames]
        elif is_material_fcurve(fcurve):
            mat[(fcurve.data_path, fcurve.array_index)] = [fcurve.evaluate(frame) for frame in frames]
    return vis, mat


def action_fingerprint(action):
    """Cheap signature that changes whenever a key is added, removed or moved."""
    if action is None:
        return ()
    signature = []
    for fcurve in get_all_action_fcurves(action):
        points = fcurve.keyframe_points
        coordinates = [0.0] * (len(points) * 2)
        if points:
            points.foreach_get('co', coordinates)
        signature.append((fcurve.data_path, fcurve.array_index, len(points), round(sum(coordinates), 6)))
    return tuple(signature)
