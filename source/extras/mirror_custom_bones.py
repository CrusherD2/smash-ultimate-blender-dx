"""Left / right animation mirror across the armature's rest symmetry plane.

Every mirrored bone follows one rule: a vertex skinned to the source lands on
its mirror image skinned to the target,

    target world = R @ source world @ A^-1 @ R @ B

with R the rest reflection and A, B the source and target rest matrices. When
the parents follow it too they cancel, so the target basis is just the source
basis conjugated by F = A^-1 @ R @ B, whatever the rig's bone axes. Trans
keeps its direction of travel, the character keeps facing the same way, and
IK controls cross to the other side like any other bone.

Without an offset in F the change is linear in the channels, so the F-Curves
are recombined exactly, handles and all. Bones whose two rests are not mirror
images of each other are sampled on their own keyed frames instead.
"""
import math
import re

from mathutils import Euler, Matrix, Quaternion, Vector

from .anim_flip import (
    collect_unchecked_custom_mirror_bones, create_mirror_map, is_face_rig_bone, mirrors_in_rest_space,
    should_exclude_bone_from_mirroring,
)


_Y_REFLECTION = Matrix.Diagonal((1.0, -1.0, 1.0, 1.0))
_X_REFLECTION = Matrix.Diagonal((-1.0, 1.0, 1.0, 1.0))


def rest_reflection(obj):
    """The armature plane the rest skeleton is left/right symmetric across
    (armature X for an imported Smash skeleton)."""
    bones = obj.data.bones
    spread = [0.0, 0.0]
    for source, target in create_mirror_map(bones.keys()).items():
        if source != target:
            offset = bones[source].head_local - bones[target].head_local
            spread[0] += abs(offset.x)
            spread[1] += abs(offset.y)
    return _X_REFLECTION if spread[0] > spread[1] else _Y_REFLECTION


def effective_rests(obj):
    """The rest each bone's world ends up on.

    A bone whose whole transform another bone copies lands on that bone's
    rest: an IK rig's MATCH / PULL helpers feed the deform limb, so they
    mirror by the limb's rest, not their own (Venom's hands are a few degrees
    off symmetric while the helpers are built symmetric).
    """
    copied_by = {}
    for pose_bone in obj.pose.bones:
        for con in pose_bone.constraints:
            if (con.type == 'COPY_TRANSFORMS' and con.target == obj and con.subtarget in obj.pose.bones
                    and con.mix_mode == 'REPLACE' and con.target_space == con.owner_space
                    and con.target_space in ('WORLD', 'POSE')):
                copied_by.setdefault(con.subtarget, pose_bone.name)
    rests = {}

    def rest(name, seen):
        if name not in rests:
            consumer = copied_by.get(name)
            rests[name] = (rest(consumer, seen | {name}) if consumer and consumer not in seen
                           else obj.data.bones[name].matrix_local)
        return rests[name]

    return {name: rest(name, frozenset()) for name in obj.data.bones.keys()}


class Mirror:
    """Per-armature mirror setup: the rest reflection and effective rests."""

    def __init__(self, obj, reflection=None):
        self.obj = obj
        self.reflection = rest_reflection(obj) if reflection is None else reflection
        self.rests = effective_rests(obj)

    def maps(self, source, target):
        """(P, Q): the target basis is P @ source basis @ Q.

        Q = E_s^-1 @ R @ E_t puts the target's world on the mirror image of
        the source's, measured from their effective rests E. P undoes the
        parent's own mirror, so the result holds whatever the parent does.
        A bone mirrored onto itself (Selected Bones Only, or an off-centre
        bone with no counterpart) keeps its side: its motion is reflected
        about its own head.
        """
        bones, reflection = self.obj.data.bones, self.reflection
        a, b = bones[source], bones[target]
        if source == target:
            change = a.matrix_local.inverted() @ reflection @ a.matrix_local
            change.translation = (0.0, 0.0, 0.0)
            return change.inverted(), change
        q = self.rests[source].inverted() @ reflection @ self.rests[target]
        if a.parent is None or b.parent is None:
            left = reflection
        else:
            left = (b.parent.matrix_local @ self.rests[b.parent.name].inverted() @ reflection
                    @ self.rests[a.parent.name] @ a.parent.matrix_local.inverted())
        return b.matrix_local.inverted() @ left @ a.matrix_local, q


def mirrored_basis(obj, source, target, basis, mirror=None):
    pose_bone = obj.pose.bones[source]
    if _is_weight_control(pose_bone):
        basis = basis.copy()
        if _flips_look(pose_bone):
            basis.translation.x *= -1
        return basis
    left, right = (mirror or Mirror(obj)).maps(source, target)
    mirrored = left @ basis @ right
    # Non-uniform scale on axes the change does not keep would need shear,
    # which bone channels cannot hold. Drop only the shear: the head and the
    # bone's own axis (where its children hang) stay exact.
    m = mirrored.to_3x3()
    y = m.col[1].normalized()
    x = (m.col[0] - y * y.dot(m.col[0])).normalized()
    z = x.cross(y)
    rotation = Matrix((x, y, z)).transposed()
    scale = (x.dot(m.col[0]), m.col[1].length, z.dot(m.col[2]))
    return Matrix.LocRotScale(mirrored.translation, rotation, scale)


def _is_weight_control(pose_bone):
    """Expression sliders and eye pads: channels are weights, not space."""
    return bool(pose_bone.get('expression')) or (
        pose_bone.name.endswith('_Look') and bool(pose_bone.bone.get('sub_face_owner')))


def _flips_look(pose_bone):
    # Eye pads and Look X / Y use authored Left/Right channels.
    return pose_bone.get('expression') == 'Look X / Y' or not pose_bone.get('expression')


def _depth(bone):
    depth = 0
    while bone.parent is not None:
        bone, depth = bone.parent, depth + 1
    return depth


#########################################################################################
# Channel remapping
#########################################################################################

_TRANSFORMS = ('location', 'rotation_quaternion', 'rotation_euler', 'rotation_axis_angle', 'scale')
_ROTATIONS = {'QUATERNION': 'rotation_quaternion', 'AXIS_ANGLE': 'rotation_axis_angle'}
_BONE_PATH = re.compile(r'^pose\.bones\["((?:[^"\\]|\\.)*)"\](.*)$')
_POLE_ANGLE = re.compile(r'^\.constraints\["((?:[^"\\]|\\.)*)"\]\.pole_angle$')


def _static_channels(pose_bone):
    return {(path, i): value for path in _TRANSFORMS
            for i, value in enumerate(getattr(pose_bone, path))}


def _channel_terms(obj, source, target, mirror):
    """{target (path, index): [(source (path, index) or None, coefficient)]},
    or None when the pair has to be sampled. A None source is a constant.

    Without an offset in Q the mirror P @ basis @ Q is linear in the
    channels: location' = P loc + P's offset, the quaternion is multiplied
    on both sides, and scale follows the axes Q carries it onto.
    """
    source_bone, target_bone = obj.pose.bones[source], obj.pose.bones[target]
    if _is_weight_control(source_bone):
        flip_x = _flips_look(source_bone)
        return {key: [(key, -1.0 if key == ('location', 0) and flip_x else 1.0)]
                for key in _static_channels(source_bone)}
    mode = source_bone.rotation_mode
    if mode != target_bone.rotation_mode:
        return None
    left, right = mirror.maps(source, target)
    scale = max(1.0, obj.data.bones[source].head_local.length)
    if right.translation.length > 1e-5 * scale:
        return None
    p, q = left.to_3x3(), right.to_3x3()

    def terms_for(row):
        return [(i, c) for i, c in enumerate(row) if abs(c) > 1e-6]

    terms = {}
    for j in range(3):
        terms[('location', j)] = [(('location', i), c) for i, c in terms_for(p[j])]
        if abs(left.translation[j]) > 1e-6:
            terms[('location', j)].append((None, left.translation[j]))
        terms[('scale', j)] = [(('scale', i), q[i][j] * q[i][j]) for i in range(3) if abs(q[i][j]) > 1e-6]
    # Both factors are improper; their negatives are rotations.
    qp, qq = (p * -1).to_quaternion(), (q * -1).to_quaternion()
    if (qp @ qq).w < 0:
        qp.negate()
    unit = ((1, 0, 0, 0), (0, 1, 0, 0), (0, 0, 1, 0), (0, 0, 0, 1))
    columns = [qp @ Quaternion(e) @ qq for e in unit]
    rotation = [[columns[k][j] for k in range(4)] for j in range(4)]
    keeps_w = abs(rotation[0][0] - 1) < 1e-6 and all(
        abs(rotation[0][k]) < 1e-6 and abs(rotation[k][0]) < 1e-6 for k in range(1, 4))
    if mode == 'QUATERNION':
        for j in range(4):
            terms[('rotation_quaternion', j)] = [(('rotation_quaternion', k), c)
                                                 for k, c in terms_for(rotation[j])]
    elif mode == 'AXIS_ANGLE':
        if not keeps_w:
            return None
        terms[('rotation_axis_angle', 0)] = [(('rotation_axis_angle', 0), 1.0)]
        for j in range(1, 4):
            terms[('rotation_axis_angle', j)] = [(('rotation_axis_angle', k), c)
                                                 for k, c in terms_for(rotation[j]) if k]
    else:
        # An Euler order survives only a change that keeps every axis.
        if not keeps_w or any([k for k, _c in terms_for(rotation[j])] != [j] for j in range(1, 4)):
            return None
        for j in range(3):
            terms[('rotation_euler', j)] = [(('rotation_euler', j), rotation[j + 1][j + 1])]
    return terms


def _combine(terms, data, static):
    """(curve data, scale, offset) for the sum of coefficient * source, a
    constant when no source is keyed, or None when the keyed sources do not
    share their key and handle frames."""
    keyed = [(data[key], c) for key, c in terms if key in data]
    constant = sum(c * (1.0 if key is None else static[key]) for key, c in terms if key not in data)
    if not keyed:
        return constant
    if len(keyed) == 1:
        return keyed[0][0], keyed[0][1], constant
    first = keyed[0][0]
    for curve, _c in keyed[1:]:
        if curve['count'] != first['count'] or any(
                abs(a - b) > 1e-4 for name in _KEY_FLOATS
                for a, b in zip(curve[name][0::2], first[name][0::2])):
            return None
    combined = dict(first)
    for name in _KEY_FLOATS:
        values = list(first[name])
        values[1::2] = [constant + sum(c * curve[name][2 * k + 1] for curve, c in keyed)
                        for k in range(first['count'])]
        combined[name] = values
    # Summed auto handles are no longer auto; keep their shape.
    smooth = {_HANDLE_TYPES[name] for name in ('AUTO', 'AUTO_CLAMPED', 'ALIGNED')}
    for name in ('handle_left_type', 'handle_right_type'):
        combined[name] = [
            _HANDLE_TYPES['ALIGNED'] if all(curve[name][k] in smooth for curve, _c in keyed)
            else _HANDLE_TYPES['FREE'] for k in range(first['count'])]
    return combined, 1.0, 0.0


#########################################################################################
# Curves
#########################################################################################

_KEY_FLOATS = ('co', 'handle_left', 'handle_right')
_KEY_ENUMS = ('interpolation', 'easing', 'handle_left_type', 'handle_right_type', 'type')
_KEY_SCALARS = ('back', 'amplitude', 'period')
_HANDLE_TYPES = {'FREE': 0, 'ALIGNED': 1, 'VECTOR': 2, 'AUTO': 3, 'AUTO_CLAMPED': 4}
_INTERPOLATION = {'CONSTANT': 0, 'LINEAR': 1, 'BEZIER': 2}
# The IK / FK switch mutes the inactive side's curves.
_CURVE_FLAGS = ('mute', 'lock', 'hide')


def _read_curve(fc):
    points = fc.keyframe_points
    count = len(points)
    data = {'count': count, 'extrapolation': fc.extrapolation,
            'group': fc.group.name if fc.group else '',
            'flags': {name: getattr(fc, name) for name in _CURVE_FLAGS}}
    for name in _KEY_FLOATS:
        buffer = [0.0] * (2 * count)
        points.foreach_get(name, buffer)
        data[name] = buffer
    for name in _KEY_ENUMS:
        buffer = [0] * count
        points.foreach_get(name, buffer)
        data[name] = buffer
    for name in _KEY_SCALARS:
        buffer = [0.0] * count
        points.foreach_get(name, buffer)
        data[name] = buffer
    data['cycles'] = [
        (m.mode_before, m.mode_after, m.cycles_before, m.cycles_after)
        for m in fc.modifiers if m.type == 'CYCLES']
    return data


def _write_curve(action, path, index, group, data, sign=1.0, offset=0.0):
    """New curve with the keys of ``data``, values mapped to offset + sign * y."""
    from ..anim.fcurve_compat import new_fcurve
    fc = new_fcurve(action, path, index=index, action_group=group)
    points = fc.keyframe_points
    points.add(data['count'])
    for name in _KEY_FLOATS:
        values = list(data[name])
        values[1::2] = [offset + sign * v for v in values[1::2]]
        points.foreach_set(name, values)
    for name in _KEY_ENUMS + _KEY_SCALARS:
        points.foreach_set(name, data[name])
    fc.extrapolation = data['extrapolation']
    for name, value in data.get('flags', {}).items():
        setattr(fc, name, value)
    for mode_before, mode_after, cycles_before, cycles_after in data['cycles']:
        modifier = fc.modifiers.new('CYCLES')
        modifier.mode_before, modifier.mode_after = mode_before, mode_after
        modifier.cycles_before, modifier.cycles_after = cycles_before, cycles_after
    fc.update()
    return fc


def _channel(curves, bone, path, index, frame):
    fc = curves.get((path, index))
    if fc is not None:
        return fc.evaluate(frame)
    return getattr(bone, path)[index]


def _basis_at(curves, bone, frame):
    location = Vector([_channel(curves, bone, 'location', i, frame) for i in range(3)])
    scale = Vector([_channel(curves, bone, 'scale', i, frame) for i in range(3)])
    mode = bone.rotation_mode
    if mode == 'QUATERNION':
        quaternion = Quaternion([_channel(curves, bone, 'rotation_quaternion', i, frame) for i in range(4)])
        rotation = quaternion.normalized().to_matrix() if quaternion.magnitude > 1e-12 else Matrix.Identity(3)
    elif mode == 'AXIS_ANGLE':
        angle, *axis = [_channel(curves, bone, 'rotation_axis_angle', i, frame) for i in range(4)]
        axis = Vector(axis)
        rotation = Matrix.Rotation(angle, 3, axis) if axis.length > 1e-12 else Matrix.Identity(3)
    else:
        rotation = Euler([_channel(curves, bone, 'rotation_euler', i, frame) for i in range(3)], mode).to_matrix()
    return Matrix.LocRotScale(location, rotation, scale)


def _basis_channels(basis, mode, previous=None, w=None):
    """{path: values} for a pose basis, continuous with ``previous``. A
    quaternion takes the sign of ``w`` when given: the mirror keeps the
    rotation's w, so the source key's sign carries over."""
    location, quaternion, scale = basis.decompose()
    values = {'location': tuple(location), 'scale': tuple(scale)}
    if mode == 'QUATERNION':
        if w is not None and abs(w) > 1e-6:
            if (quaternion.w < 0) != (w < 0):
                quaternion.negate()
        elif previous is not None and quaternion.dot(Quaternion(previous['rotation_quaternion'])) < 0:
            quaternion.negate()
        values['rotation_quaternion'] = tuple(quaternion)
    elif mode == 'AXIS_ANGLE':
        axis, angle = quaternion.to_axis_angle()
        values['rotation_axis_angle'] = (angle, *axis)
    else:
        euler = (quaternion.to_euler(mode, Euler(previous['rotation_euler'], mode))
                 if previous is not None else quaternion.to_euler(mode))
        values['rotation_euler'] = tuple(euler)
    return values


def _set_channels(pose_bone, values):
    for path, channel in values.items():
        setattr(pose_bone, path, channel)


def _key_channels(action, target, values, frame, interpolation=None):
    from ..anim.fcurve_compat import find_fcurve, new_fcurve
    for path, channel in values.items():
        data_path = f'pose.bones["{_escape(target)}"].{path}'
        for index, value in enumerate(channel):
            fc = find_fcurve(action, data_path, index=index)
            if fc is None:
                fc = new_fcurve(action, data_path, index=index, action_group=target)
            key = fc.keyframe_points.insert(frame, value)
            if interpolation:
                key.interpolation = interpolation


def _escape(name):
    return name.replace('\\', '\\\\').replace('"', '\\"')


def _unescape(name):
    return re.sub(r'\\(.)', r'\1', name)


def _action_bone_curves(action):
    """({bone: {(path, index): fcurve}}, [(bone, rest of path, fcurve)])."""
    from ..anim.fcurve_compat import get_fcurves
    transforms, extras = {}, []
    for fc in get_fcurves(action):
        match = _BONE_PATH.match(fc.data_path)
        if not match:
            continue
        bone, rest = _unescape(match.group(1)), match.group(2)
        if rest.startswith('.') and rest[1:] in _TRANSFORMS:
            transforms.setdefault(bone, {})[(rest[1:], fc.array_index)] = fc
        else:
            extras.append((bone, rest, fc))
    return transforms, extras


#########################################################################################
# IK pole angles
#########################################################################################

def _chain_root(obj, owner, constraint):
    bone = obj.data.bones[owner]
    if not constraint.use_tail and bone.parent is not None:
        bone = bone.parent
    length = 1
    while bone.parent is not None and (constraint.chain_count == 0 or length < constraint.chain_count):
        bone, length = bone.parent, length + 1
    return bone


def _pole_offset(obj, source, target, name, reflection):
    """c in target angle = c - source angle, or None without a pole.

    A reflection reverses the chain's roll about its axis; c is the roll
    between the reflected source root's X axis and the target root's own.
    """
    source_con = obj.pose.bones[source].constraints.get(name)
    target_con = obj.pose.bones[target].constraints.get(name)
    if (source_con is None or target_con is None or source_con.type != 'IK'
            or target_con.type != 'IK' or source_con.pole_target is None
            or target_con.pole_target is None):
        return None
    a = _chain_root(obj, source, source_con).matrix_local.to_3x3()
    b = _chain_root(obj, target, target_con).matrix_local.to_3x3()
    y = b.col[1].normalized()
    x = reflection.to_3x3() @ a.col[0]
    x = (x - y * x.dot(y)).normalized()
    b_x = b.col[0].normalized()
    return math.atan2(y.dot(x.cross(b_x)), x.dot(b_x))


#########################################################################################
# Mirror
#########################################################################################

def mirror_exclusions(obj, include_fingers, selected=(), unchecked=()):
    """Bones the left/right mirror leaves alone: the face rig (swing bones
    in it too, such as a tongue under the jaw), helper (H_) bones, fingers
    unless included, and custom bones unchecked in the list. Other swing
    bones and IK controls are mirrored."""
    excluded = {
        name for name in obj.pose.bones.keys()
        if (should_exclude_bone_from_mirroring(name, obj, include_fingers)
            and not mirrors_in_rest_space(name)) or is_face_rig_bone(obj, name)
    }
    return (excluded | set(unchecked)) - set(selected)


def _stored_ik_maps(obj):
    """Lookup tables translating 5.1.1 stored control properties <-> hidden IK bones."""
    from . import ik_channels as ik
    stored_bones = set()
    from_extra = {}       # (owner_name, prop_rest) -> (hidden_name, attr)
    to_extra = {}         # (hidden_name, attr) -> (owner_name, prop_rest, prop_name)
    owner_children = {}   # owner_name -> [hidden_name, ...]
    pole_from_extra = {}  # (pole_name, prop_rest) -> (solve_name, 'SUB IK Solve')
    pole_to_extra = {}    # (solve_name, 'SUB IK Solve') -> (pole_name, prop_rest, prop_name)
    pole_rest = f'["{_escape(ik.POLE_ANGLE_PROP)}"]'
    for pb in obj.pose.bones:
        owner = pb.bone.get(ik.STORE_KEY)
        if isinstance(owner, str) and owner in obj.pose.bones:
            stored_bones.add(pb.name)
            owner_children.setdefault(owner, []).append(pb.name)
            for attr, _size, prop in ik.stored_channels(pb):
                rest = f'["{_escape(prop)}"]'
                from_extra[(owner, rest)] = (pb.name, attr)
                to_extra[(pb.name, attr)] = (owner, rest, prop)
        pole = pb.bone.get(ik.POLE_STORE_KEY)
        if isinstance(pole, str) and pole in obj.pose.bones and pb.constraints.get('SUB IK Solve') is not None:
            pole_from_extra[(pole, pole_rest)] = (pb.name, 'SUB IK Solve')
            pole_to_extra[(pb.name, 'SUB IK Solve')] = (pole, pole_rest, ik.POLE_ANGLE_PROP)
    return stored_bones, from_extra, to_extra, owner_children, pole_from_extra, pole_to_extra


def mirror_action_lr(context, obj, action, *, in_place=None, frame=None, include_fingers=False,
                     custom_items=None):
    """Mirror ``action`` left / right on armature ``obj``.

    ``in_place`` (bone names) mirrors just those bones' motion without
    swapping sides. ``frame`` changes only keys on that frame. Returns the
    number of bones written.
    """
    from ..anim.fcurve_compat import remove_fcurve
    mirror = Mirror(obj)
    reflection = mirror.reflection
    unchecked = collect_unchecked_custom_mirror_bones(obj, custom_items or [])
    excluded = mirror_exclusions(obj, include_fingers, in_place or (), unchecked)
    transforms, raw_extras = _action_bone_curves(action)
    bones = obj.pose.bones
    (stored_bones, stored_from_extra, stored_to_extra,
     owner_children, pole_from_extra, pole_to_extra) = _stored_ik_maps(obj)

    # Unpack stored hidden-bone and pole-angle properties into their logical bone
    # channels so the standard mirror math mirrors them without duplication.
    extras = []
    pole_keyed_bones = set()
    for bone, rest, fc in raw_extras:
        mapped = stored_from_extra.get((bone, rest))
        if mapped is not None:
            hidden_name, attr = mapped
            transforms.setdefault(hidden_name, {})[(attr, fc.array_index)] = fc
            continue
        pole_mapped = pole_from_extra.get((bone, rest))
        if pole_mapped is not None:
            solve_name, con_name = pole_mapped
            extras.append((solve_name, f'.constraints["{_escape(con_name)}"].pole_angle', fc))
            pole_keyed_bones.add(solve_name)
            continue
        extras.append((bone, rest, fc))

    def keyed(name):
        curves = transforms.get(name, {})
        if frame is None:
            return bool(curves) or name in pole_keyed_bones
        if any(abs(k.co.x - frame) < 1e-3 for fc in curves.values() for k in fc.keyframe_points):
            return True
        if name in pole_keyed_bones:
            return any(
                b == name and any(abs(k.co.x - frame) < 1e-3 for k in fc.keyframe_points)
                for b, _r, fc in extras
            )
        return False

    if in_place is not None:
        expanded = list(in_place)
        for name in list(expanded):
            for child in owner_children.get(name, ()):
                if child not in expanded:
                    expanded.append(child)
        pairs = {name: name for name in expanded if name in bones and keyed(name)}
    else:
        mapping = control_mirror_map(obj, action)
        pairs = {}
        for name in bones.keys():
            target = mapping.get(name, name)
            if target not in bones or mapping.get(target, target) != name:
                target = name
            if name in excluded or target in excluded:
                continue
            if keyed(name) or keyed(target):
                pairs[name] = target

    # Read every source before anything is written: each target is also the
    # source of its counterpart.
    start = action.frame_range[0]
    plans = []
    for source, target in pairs.items():
        curves = transforms.get(source, {})
        terms = None if frame is not None else _channel_terms(obj, source, target, mirror)
        if terms is not None:
            data = {key: _read_curve(fc) for key, fc in curves.items()}
            static = _static_channels(bones[source])
            outputs = {}
            for key, sources in terms.items():
                if not any(k in data for k, _c in sources) and key not in transforms.get(target, {}):
                    continue  # Neither side keys this channel.
                outputs[key] = _combine(sources, data, static)
                if outputs[key] is None:
                    break
            else:
                # Curves of an unused rotation mode come along unchanged.
                used = {k for sources in terms.values() for k, _c in sources}
                outputs.update({key: (curve, 1.0, 0.0) for key, curve in data.items() if key not in used})
                plans.append((source, target, outputs, None, None))
                continue
        frames = [frame] if frame is not None else sorted({
            round(k.co.x, 4) for fc in curves.values() for k in fc.keyframe_points}) or [start]
        interpolation = {}
        for fc in curves.values():
            for k in fc.keyframe_points:
                interpolation.setdefault(round(k.co.x, 4), k.interpolation)
        flags = next(({name: getattr(fc, name) for name in _CURVE_FLAGS} for fc in curves.values()), {})
        quaternion = bones[source].rotation_mode == 'QUATERNION'
        samples = [(f, mirrored_basis(obj, source, target, _basis_at(curves, bones[source], f), mirror),
                    _channel(curves, bones[source], 'rotation_quaternion', 0, f) if quaternion else None)
                   for f in frames]
        plans.append((source, target, None, samples, (interpolation, flags)))

    pole_plans = []
    moved_extras = []
    for bone, rest, fc in extras:
        if bone not in pairs:
            continue
        target = pairs[bone]
        pole = _POLE_ANGLE.match(rest)
        if pole:
            name = _unescape(pole.group(1))
            offset = _pole_offset(obj, bone, target, name, reflection)
            if offset is not None:
                pole_plans.append((bone, target, name, offset, fc))
                continue
        if target != bone:
            try:
                obj.path_resolve(f'pose.bones["{_escape(target)}"]{rest}')
            except ValueError:
                continue  # Nothing to receive it on the other side.
            moved_extras.append((bone, target, rest, fc))
    def _target_channel(target, path):
        stored = stored_to_extra.get((target, path))
        if stored is not None:
            owner_name, prop_rest, _prop = stored
            return f'pose.bones["{_escape(owner_name)}"]{prop_rest}', owner_name, True
        if target in stored_bones:
            return None, None, True
        return f'pose.bones["{_escape(target)}"].{path}', target, False

    def _target_pole(target, con_name):
        stored = pole_to_extra.get((target, con_name))
        if stored is not None:
            pole_name, prop_rest, prop = stored
            return f'pose.bones["{_escape(pole_name)}"]{prop_rest}', pole_name, True, (pole_name, prop)
        return f'pose.bones["{_escape(target)}"].constraints["{_escape(con_name)}"].pole_angle', target, False, None

    def _source_pole_value(source, con):
        stored = pole_to_extra.get((source, con.name))
        if stored is not None:
            pole_name, _rest, prop = stored
            value = bones[pole_name].get(prop)
            if isinstance(value, (int, float)):
                return float(value)
        return con.pole_angle

    # A keyed pole whose counterpart is unkeyed is replaced by the
    # counterpart's mirrored constant.
    keyed_poles = {(bone, name) for bone, _t, name, _o, _fc in pole_plans}
    static_poles = []
    for source, target in pairs.items():
        for con in bones[source].constraints:
            if (source, con.name) in keyed_poles or (target, con.name) not in keyed_poles:
                continue
            offset = _pole_offset(obj, source, target, con.name, reflection)
            if offset is not None:
                static_poles.append((target, con.name, offset - _source_pole_value(source, con)))

    wrote_stored = False
    if frame is None:
        pole_data = [(target, name, offset, _read_curve(fc))
                     for _bone, target, name, offset, fc in pole_plans]
        extra_data = [(target, rest, fc.array_index, _read_curve(fc))
                      for _bone, target, rest, fc in moved_extras]
        for source, _target, *_rest in plans:
            for fc in transforms.get(source, {}).values():
                remove_fcurve(action, fc)
        for *_head, fc in pole_plans + moved_extras:
            remove_fcurve(action, fc)
        for source, target, remap, data, sampled in plans:
            if remap is not None:
                for (path, index), output in remap.items():
                    data_path, group, is_stored = _target_channel(target, path)
                    if data_path is None:
                        continue
                    if isinstance(output, (int, float)):
                        # A source channel left unkeyed replaces a keyed one
                        # with its constant.
                        fc = _key_extra(action, obj, data_path, index, start, output, group)
                        if is_stored and fc is not None:
                            fc.hide = True
                    else:
                        curve, scale, offset = output
                        fc = _write_curve(action, data_path, index, group, curve, scale, offset)
                        if is_stored:
                            fc.hide = True
                    wrote_stored = wrote_stored or is_stored
                continue
            interpolation, flags = sampled
            previous = None
            rows = []
            for f, basis, w in data:
                previous = _basis_channels(basis, bones[target].rotation_mode, previous, w)
                rows.append((f, previous))
            for path in rows[0][1]:
                data_path, group, is_stored = _target_channel(target, path)
                if data_path is None:
                    continue
                for index in range(len(rows[0][1][path])):
                    curve_flags = dict(flags)
                    if is_stored:
                        curve_flags['hide'] = True
                    curve = {
                        'count': len(rows), 'extrapolation': 'CONSTANT', 'group': group, 'cycles': [],
                        'flags': curve_flags,
                        'co': [v for f, values in rows for v in (f, values[path][index])],
                        'interpolation': [_INTERPOLATION.get(interpolation.get(f, 'BEZIER'), 2) for f, _v in rows],
                        'easing': [0] * len(rows), 'type': [0] * len(rows),
                        'back': [1.70158] * len(rows), 'amplitude': [0.8] * len(rows), 'period': [4.1] * len(rows),
                    }
                    curve['handle_left'] = curve['handle_right'] = curve['co']
                    curve['handle_left_type'] = curve['handle_right_type'] = [_HANDLE_TYPES['AUTO_CLAMPED']] * len(rows)
                    _write_curve(action, data_path, index, group, curve)
                wrote_stored = wrote_stored or is_stored
        for target, name, offset, curve in pole_data:
            ys = curve['co'][1::2]
            if ys:
                mid = 0.5 * (min(ys) + max(ys))
                offset = math.remainder(offset - mid, math.tau) + mid
            data_path, group, is_stored, _pole_ref = _target_pole(target, name)
            fc = _write_curve(action, data_path, 0, group if is_stored else (curve['group'] or group), curve, -1.0, offset)
            if is_stored:
                fc.hide = True
                wrote_stored = True
        for target, rest, index, curve in extra_data:
            _write_curve(action, f'pose.bones["{_escape(target)}"]{rest}', index, curve['group'] or target, curve)
        for target, name, value in static_poles:
            value = math.remainder(value, math.tau)
            data_path, group, is_stored, _pole_ref = _target_pole(target, name)
            fc = _key_extra(action, obj, data_path, 0, start, value, group)
            if is_stored and fc is not None:
                fc.hide = True
                wrote_stored = True
    else:
        # Read every value on this frame before writing any of them.
        keyed_here = {(bone, rest): fc for bone, rest, fc in extras
                      if any(abs(k.co.x - frame) < 1e-3 for k in fc.keyframe_points)}
        writes = []
        stored_pole_sets = []
        for source, target in pairs.items():
            for con in bones[source].constraints:
                offset = _pole_offset(obj, source, target, con.name, reflection)
                if offset is None:
                    continue
                rest = f'.constraints["{_escape(con.name)}"].pole_angle'
                if (source, rest) not in keyed_here and (target, rest) not in keyed_here:
                    continue
                fc = next((fc for bone, r, fc in extras if bone == source and r == rest), None)
                value = fc.evaluate(frame) if fc is not None else _source_pole_value(source, con)
                mirrored_angle = math.remainder(offset - value, math.tau)
                data_path, group, is_stored, pole_ref = _target_pole(target, con.name)
                writes.append((data_path, 0, mirrored_angle, group, is_stored))
                if pole_ref is not None:
                    stored_pole_sets.append((pole_ref[0], pole_ref[1], mirrored_angle))
        for bone, target, rest, fc in moved_extras:
            if (bone, rest) in keyed_here:
                writes.append((f'pose.bones["{_escape(target)}"]{rest}', fc.array_index,
                               fc.evaluate(frame), target, False))
        for source, target, _remap, samples, (interpolation, _flags) in plans:
            values = _basis_channels(samples[0][1], bones[target].rotation_mode, w=samples[0][2])
            if target in stored_bones:
                for path, channel in values.items():
                    stored = stored_to_extra.get((target, path))
                    if stored is None:
                        continue
                    owner_name, prop_rest, prop = stored
                    data_path = f'pose.bones["{_escape(owner_name)}"]{prop_rest}'
                    bones[owner_name][prop] = [float(v) for v in channel]
                    for index, value in enumerate(channel):
                        fc = _key_extra(action, obj, data_path, index, frame, value, owner_name,
                                        interpolation=interpolation.get(round(frame, 4)))
                        if fc is not None:
                            fc.hide = True
                    wrote_stored = True
            else:
                _key_channels(action, target, values, frame, interpolation.get(round(frame, 4)))
                _set_channels(bones[target], values)
        for path, index, value, group, is_stored in writes:
            fc = _key_extra(action, obj, path, index, frame, value, group)
            if is_stored and fc is not None:
                fc.hide = True
                wrote_stored = True
        for pole_name, prop, value in stored_pole_sets:
            bones[pole_name][prop] = float(value)
            wrote_stored = True
    if wrote_stored:
        obj.update_tag(refresh={'OBJECT'})
    return len(pairs)


def _key_extra(action, obj, path, index, frame, value, group, interpolation=None):
    from ..anim.fcurve_compat import find_fcurve, new_fcurve
    try:
        obj.path_resolve(path)
    except ValueError:
        return None
    fc = find_fcurve(action, path, index=index)
    if fc is None:
        fc = new_fcurve(action, path, index=index, action_group=group)
    key = fc.keyframe_points.insert(frame, value)
    if interpolation:
        key.interpolation = interpolation
    return fc


#########################################################################################
# Counterparts
#########################################################################################

# Side markers, plus the common "_flip" suffix for a mirrored copy.
_SIDE_MARKERS = {'l', 'r', '_l', '_r', '.l', '.r', 'left', 'right', '_left', '_right',
                 'flip', '_flip'}


_FLIP_PAIRS_CACHE = {}


def flip_prc_path(obj, action=None):
    """The fighter's flip.prc: beside the imported .nuanmb, else the vanilla
    flip.prc chosen for model export."""
    from pathlib import Path
    import bpy
    candidates = []
    source = action.get('sub_anim_source_path', '') if action is not None else ''
    if source:
        candidates.append(Path(source).with_name('flip.prc'))
    ssp = getattr(bpy.context.scene, 'sub_scene_properties', None)
    vanilla = getattr(ssp, 'vanilla_flip_prc', '') if ssp is not None else ''
    if vanilla:
        candidates.append(Path(bpy.path.abspath(vanilla)))
    return next((path for path in candidates if path.is_file()), None)


def game_flip_pairs(obj, path):
    """(pairs, singles) the game's flip.prc defines for this armature's bones.

    The flip table is what the game itself uses to face a fighter the other
    way, so it settles pairs no name rule can (Venom's TentaclesA / B).
    """
    import os
    key = (str(path), os.path.getmtime(path), tuple(obj.data.bones.keys()))
    if key in _FLIP_PAIRS_CACHE:
        return _FLIP_PAIRS_CACHE[key]
    from ...dependencies import pyprc
    from ..model import flip_prc
    by_hash = {flip_prc.hash40(name.lower()): name for name in obj.data.bones.keys()}
    name_key, lhs_key, rhs_key = (flip_prc.hash40(k) for k in ('name', 'lhs_name', 'rhs_name'))
    pairs, singles = {}, set()
    for list_key, value in list(pyprc.param(str(path))):
        if list_key.value not in flip_prc.KNOWN_LISTS or value.type != 11:
            continue
        for item in list(value):
            if item.type != 12:
                continue
            fields = {field.value: field_value for field, field_value in list(item)
                      if field_value.type == 9}
            if lhs_key in fields and rhs_key in fields:
                lhs = by_hash.get(fields[lhs_key].value.value)
                rhs = by_hash.get(fields[rhs_key].value.value)
                if lhs and rhs:
                    pairs[lhs], pairs[rhs] = rhs, lhs
            elif name_key in fields:
                name = by_hash.get(fields[name_key].value.value)
                if name:
                    singles.add(name)
    _FLIP_PAIRS_CACHE.clear()
    _FLIP_PAIRS_CACHE[key] = (pairs, singles - set(pairs))
    return _FLIP_PAIRS_CACHE[key]


def _pair_marked_counterparts(obj, mapping, listed=()):
    """Pair bones like Hammer / HammerR or rope / rope_flip, where only one
    name carries a side.

    Name rules cannot tell which bone is the other side's, so both conditions
    are required: the names differ only by a side marker, and the bone sits
    at the mirrored rest position under the mirrored parent. ``EmeraldR``
    (R for red) has no such twin and stays unpaired.
    """
    from .anim_flip import _difference
    bones = obj.data.bones
    reflection = rest_reflection(obj).to_3x3()
    lonely = sorted((b for b in bones if mapping.get(b.name, b.name) == b.name and b.name not in listed),
                    key=lambda b: (_depth(b), b.name))
    for bone in lonely:
        if mapping.get(bone.name, bone.name) != bone.name:
            continue
        mirrored = reflection @ bone.head_local
        tolerance = max(1e-3, 0.02 * bone.length)
        if (mirrored - bone.head_local).length <= tolerance:
            continue
        parent = mapping.get(bone.parent.name, bone.parent.name) if bone.parent else None
        for other in lonely:
            if other is bone or mapping.get(other.name, other.name) != other.name:
                continue
            if (other.parent.name if other.parent else None) != parent:
                continue
            if {part.lower() for part in _difference(bone.name, other.name)} - {''} - _SIDE_MARKERS:
                continue
            if (other.head_local - mirrored).length <= tolerance:
                mapping[bone.name], mapping[other.name] = other.name, bone.name
                break
    return mapping


def control_mirror_map(obj, action=None):
    """Bone counterparts: the fighter's flip.prc when one is found, then name
    rules, mirrored positions, and component assignments for hashed names."""
    import json
    mapping = create_mirror_map(obj.pose.bones.keys())
    listed = set()
    path = flip_prc_path(obj, action)
    if path is not None:
        try:
            pairs, singles = game_flip_pairs(obj, path)
        except Exception as error:  # A damaged flip.prc must not block mirroring.
            print(f'Mirror: could not read {path}: {error}')
        else:
            mapping.update(pairs)
            mapping.update({name: name for name in singles})
            listed = set(pairs) | singles
    mapping = _pair_marked_counterparts(obj, mapping, listed)
    definitions = json.loads(obj.get('sub_custom_components', '[]'))
    owners = {}
    for definition in definitions:
        names = frozenset(item['bone'] for item in definition.get('bones', []))
        owners[definition['uid']] = (definition.get('kind'), names)
    counterpart = {}
    for uid, (kind, names) in owners.items():
        mirrored = frozenset(mapping.get(n, n) for n in names)
        matches = [other for other, entry in owners.items() if entry == (kind, mirrored)]
        if len(matches) == 1:
            counterpart[uid] = matches[0]
    controls = [p for p in obj.pose.bones if p.bone.get('sub_component_control')]
    labels = create_mirror_map({p.get('expression', '') for p in controls})
    for source in controls:
        uid = source.bone.get('sub_face_owner', source.bone.get('sub_component_id'))
        other = counterpart.get(uid)
        if other is None:
            continue
        label = source.get('expression', '')
        is_main = bool(source.bone.get('sub_component_id'))
        candidates = [p for p in controls
                      if p.bone.get('sub_face_owner', p.bone.get('sub_component_id')) == other
                      and p.get('expression', '') == labels.get(label, label)
                      and bool(p.bone.get('sub_component_id')) == is_main]
        if len(candidates) == 1:
            mapping[source.name] = candidates[0].name
    # Isolated components can have several independent handles, whose hash
    # names are identified by the original bone's output constraint.
    isolated = {}
    for bone in obj.pose.bones:
        for con in bone.constraints:
            if con.type == 'COPY_TRANSFORMS' and con.target == obj:
                helper = obj.pose.bones.get(con.subtarget)
                if helper and helper.bone.get('sub_face_helper') and helper.parent:
                    control = helper.parent
                    if control.bone.get('sub_component_kind') == 'ISOLATED':
                        isolated[bone.name] = control.name
    for original, control in isolated.items():
        opposite = isolated.get(mapping.get(original, original))
        if opposite:
            mapping[control] = opposite
    return mapping
