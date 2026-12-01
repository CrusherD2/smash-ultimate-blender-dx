"""Sample the evaluated animation rig without changing or dismantling its controls."""

from contextlib import contextmanager
import bpy
from ..anim.layers import anim_layers_compat
from ..anim.fcurve_bulk import PoseKeyWriter
from ..anim.fcurve_compat import get_all_action_fcurves, remove_fcurve
from ..core.blender_compat import assign_action


def export_bone_names(obj):
    from .ik.apply_ik_animation import get_ik_bone_names
    from .ik.ik_channels import chains, foot_controls, toe_articulation

    controls = set(get_ik_bone_names(obj.data))
    for kind, names, target, pole in chains(obj):
        controls.update((target, pole))
        foot = foot_controls(names, obj) if kind == 'LEGS' else None
        if foot:
            controls.update(foot[:2])
            articulation = toe_articulation(obj, names)
            if articulation:
                controls.add(articulation[0])
    # Include non-deforming skeleton ancestors, but not rig mechanism/control leaves.
    skeleton = {
        b.name for b in obj.data.bones if b.use_deform and not b.name.startswith('BL_')
    }
    for name in tuple(skeleton):
        skeleton.update(b.name for b in obj.data.bones[name].parent_recursive)
    skeleton.update(name for name in ('Trans', 'Hip', 'Rot') if name in obj.data.bones)
    return [
        b.name
        for b in obj.data.bones
        if b.name in skeleton
        and not b.name.startswith('BL_')
        and b.name not in controls
        and not b.get('sub_component_control')
    ]


def needs_bake(obj):
    from ..anim.throw_preview import is_preview_constraint
    from .create_animation_rig import armature_has_animation_rig, armature_has_ik

    return (
        anim_layers_compat.needs_stack_eval(obj)
        or anim_layers_compat.needs_stack_eval(obj.data)
        or armature_has_animation_rig(obj)
        or armature_has_ik(obj)
        or any(not is_preview_constraint(con) for pb in obj.pose.bones for con in pb.constraints)
        or bool(obj.animation_data and obj.animation_data.drivers)
    )


def _sap_channels(data):
    """{(data_path, index): group} for every Smash material/visibility channel
    any layer of the armature data animates."""
    channels = {}
    for action in anim_layers_compat.stack_actions(data, contributing_only=True):
        for fc in get_all_action_fcurves(action, id_type='ARMATURE'):
            if fc.data_path.startswith('sub_anim_properties.'):
                group = fc.group.name if fc.group else ''
                channels.setdefault((fc.data_path, fc.array_index), group)
    return channels


def _resolve_channel(data, path, index):
    try:
        value = data.path_resolve(path)
    except ValueError:
        return None
    if hasattr(value, '__len__') and not isinstance(value, str):
        return float(value[index]) if index < len(value) else None
    return float(value)


@contextmanager
def temporary_rig_bake(
    context, obj, start, end, include_transform=True, include_material=True,
    include_sap=None,
):
    """Sample the evaluated rig (and, when layered, the whole NLA stack) into
    temporary actions for the F-curve exporter; restore everything afterwards.

    ``include_sap`` samples every animated material/visibility channel. It
    defaults to ``include_material`` and only matters when the armature data
    is layered; otherwise the exporter reads the SAP action directly.
    """
    if not needs_bake(obj):
        yield
        return
    if end < start:
        raise ValueError('End frame must be greater than or equal to start frame')
    from .facial import eye_rig
    from . import create_animation_rig as rig

    if include_sap is None:
        include_sap = include_material
    stack = anim_layers_compat.needs_stack_eval(obj)
    data_stack = include_sap and anim_layers_compat.needs_stack_eval(obj.data)
    if not (include_transform or include_material or data_stack):
        yield
        return
    temporary = []
    bases = {pb.name: pb.matrix_basis.copy() for pb in obj.pose.bones}
    auto = context.scene.tool_settings.use_keyframe_insert_auto
    try:
        context.scene.tool_settings.use_keyframe_insert_auto = False
        with rig.defer_pose_tool_updates(), anim_layers_compat.snapshot(obj, context), \
                anim_layers_compat.stack_live((obj, obj.data)):
            anim = obj.animation_data or obj.animation_data_create()
            # Named after, and carrying the settings of, the motion being exported.
            source = anim_layers_compat.base_action(obj) if stack else anim.action
            action = (
                source.copy() if source else bpy.data.actions.new('Rig Export Bake')
            )
            temporary.append(action)
            writer = PoseKeyWriter(obj)
            material_writer = PoseKeyWriter(obj.data)
            names = export_bone_names(obj) if include_transform else []
            name_set = set(names)
            transform_paths = {
                obj.pose.bones[n].path_from_id() + '.' + prop
                for n in names
                for prop in (
                    'location',
                    'scale',
                    'rotation_euler',
                    'rotation_quaternion',
                    'rotation_axis_angle',
                )
            }
            # Fresh sampled curves must not retain Noise/Cycles modifiers or a
            # second rotation representation from the copied source action.
            for fc in list(get_all_action_fcurves(action, id_type='OBJECT')):
                if fc.data_path in transform_paths:
                    remove_fcurve(action, fc, id_type='OBJECT')
            eye = (
                obj.pose.bones.get(eye_rig.EYE_CTRL_BONE) if include_material else None
            )
            tracks = []
            if eye and hasattr(obj.data, 'sub_anim_properties'):
                for ti, track in enumerate(obj.data.sub_anim_properties.mat_tracks):
                    if track.name not in eye_rig.EYE_TRACKS:
                        continue
                    for pi, prop in enumerate(track.properties):
                        if prop.name == eye_rig.CV31:
                            tracks.append((ti, pi, track.name))
            if stack:
                # NLA evaluation only writes channels some contributing layer
                # animates; the rest must read as rest pose (as in single-action
                # export), not whatever the last evaluation left behind.
                from mathutils import Matrix
                for name in names:
                    obj.pose.bones[name].matrix_basis = Matrix.Identity(4)
            sap_channels = _sap_channels(obj.data) if data_stack else {}
            sap_samples = {key: [] for key in sap_channels}
            # Sample everything together before writing any keys. Fingers, custom
            # components, arbitrary driver rigs, IK and every unmuted NLA layer
            # see the same live graph.
            for frame in range(int(start), int(end) + 1):
                context.scene.frame_set(frame)
                context.view_layer.update()
                evaluated = obj.evaluated_get(context.evaluated_depsgraph_get())
                for name in names:
                    pb = evaluated.pose.bones[name]
                    if pb.parent and pb.parent.name in name_set:
                        relative = pb.parent.matrix.inverted_safe() @ pb.matrix
                        rest = (
                            pb.parent.bone.matrix_local.inverted_safe()
                            @ pb.bone.matrix_local
                        )
                        basis = rest.inverted_safe() @ relative
                    else:
                        basis = pb.bone.matrix_local.inverted_safe() @ pb.matrix
                    writer.stash_matrix_basis(
                        obj.pose.bones[name], frame, basis, rotation_mode='QUATERNION'
                    )
                for (path, index), samples in sap_samples.items():
                    value = _resolve_channel(obj.data, path, index)
                    if value is not None:
                        samples.append((frame, value))
                if tracks:
                    left, right, vertical, pupil = eye_rig.compute_cv31(
                        obj, eye, context.scene.sub_scene_properties
                    )
                    for ti, pi, name in tracks:
                        path = f'sub_anim_properties.mat_tracks[{ti}].properties[{pi}].custom_vector'
                        material_writer.stash_channel(
                            path, 2, frame, left if name == 'EyeL' else right, name
                        )
                        material_writer.stash_channel(path, 3, frame, vertical, name)
                        if pupil is not None:
                            for axis in (0, 1):
                                material_writer.stash_channel(
                                    path, axis, frame, pupil, name
                                )
            # The eye rig's computed values win over sampled ones.
            eye_keys = set(material_writer._channels)
            for key, samples in sap_samples.items():
                if key in eye_keys:
                    continue
                for frame, value in samples:
                    material_writer.stash_channel(key[0], key[1], frame, value, sap_channels[key])
            writer.flush(action)
            if stack:
                anim.use_nla = False
            assign_action(anim, action)
            if material_writer:
                obj.data.animation_data_create()
                data_anim = obj.data.animation_data
                if data_stack:
                    source = anim_layers_compat.base_action(obj.data)
                    sap = bpy.data.actions.new(
                        source.name + ' Layer Bake' if source else 'Rig Export Material Bake'
                    )
                else:
                    source = data_anim.action
                    sap = (
                        source.copy()
                        if source
                        else bpy.data.actions.new('Rig Export Material Bake')
                    )
                temporary.append(sap)
                for fc in list(get_all_action_fcurves(sap, id_type='ARMATURE')):
                    if (fc.data_path, fc.array_index) in material_writer._channels:
                        remove_fcurve(sap, fc, id_type='ARMATURE')
                material_writer.flush(sap)
                if data_stack:
                    data_anim.use_nla = False
                assign_action(data_anim, sap)
            yield
    finally:
        for action in temporary:
            bpy.data.actions.remove(action)
        for name, basis in bases.items():
            obj.pose.bones[name].matrix_basis = basis
        context.scene.tool_settings.use_keyframe_insert_auto = auto
