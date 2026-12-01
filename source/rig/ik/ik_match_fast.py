"""Restricted exact detached FK sampling and viewport handler suspension.

Unsupported animation/dependencies fall back to the ordinary scene evaluation path.
"""
from contextlib import contextmanager
import bpy
from mathutils import Matrix
from ...anim.tools import pose_math
from . import ik_match_diag as diag


def known_handlers():
    """User handlers may depend on scene identity or write after frame_set."""
    package = __package__.rsplit('.source',1)[0] + '.source.'
    return all(getattr(fn,'__module__','').startswith(package)
               for name in ('frame_change_pre','frame_change_post',
                            'depsgraph_update_pre','depsgraph_update_post')
               for fn in getattr(bpy.app.handlers,name))


# Viewport and UI synchronisation only. None of these feeds the solve, and each
# runs once per depsgraph update, which matching performs thousands of times.
SUSPENDED_HANDLERS = (
    ('source.anim.motion_list_ui', 'motion_list_auto_sync_handler'),
    ('source.model.material.solid_preview', '_frame'),
    ('source.model.material.solid_preview', '_changed'),
    ('source.stage.light_nuanmb', '_stage_light_depsgraph_update'),
    ('source.anim.retargeting', 'auto_detect_smash_armature'),
    ('source.anim.layers.data_layers', '_depsgraph_post'),
)


@contextmanager
def suspend_viewport_handlers():
    """Remove this add-on's own viewport handlers for the duration.

    Skipped entirely when a foreign handler is registered, matching the guard
    the rest of this module applies: a user handler may depend on seeing every
    update, and we do not know what it does.
    """
    if not known_handlers():
        yield
        return
    package = __package__.rsplit('.source', 1)[0] + '.'
    wanted = {package + module + '.' + name for module, name in SUSPENDED_HANDLERS}
    removed = []
    try:
        for listname in ('frame_change_pre', 'frame_change_post',
                         'depsgraph_update_pre', 'depsgraph_update_post'):
            handlers = getattr(bpy.app.handlers, listname)
            for index in range(len(handlers) - 1, -1, -1):
                function = handlers[index]
                identity = (getattr(function, '__module__', '') + '.'
                            + getattr(function, '__name__', ''))
                if identity in wanted:
                    removed.append((listname, index, function))
                    handlers.remove(function)
        yield
    finally:
        # Reinsert at the original index so handler order is preserved. The
        # removals ran high index first, so replaying them in reverse restores
        # the lower indices before the higher ones depend on them.
        for listname, index, function in reversed(removed):
            getattr(bpy.app.handlers, listname).insert(index, function)


def sample_fk(obj, frames, names, curves):
    """Return exact detached FK samples, or None for unsupported inputs.

    Use Blender's channel-to-basis conversion and stored bone_mat/head offsets.
    Reconstructing offsets from inverse rest matrices changes float rounding.
    Identity parent rest avoids that inversion in convert_local_to_pose, while
    the actual evaluated parent pose preserves Blender's composition order.
    """
    anim = obj.animation_data
    if not anim or not anim.action:
        return diag.reject('sample', 'no_action')
    if anim.action_blend_type != 'REPLACE' or anim.action_influence != 1.0:
        return diag.reject('sample', 'action_blend')
    if anim.use_nla and any(not t.mute for t in anim.nla_tracks):
        return diag.reject('sample', 'nla_track_active')
    if len(getattr(anim.action, 'slots', ())) > 1:
        return diag.reject('sample', 'multi_slot_action')
    if not known_handlers():
        return diag.reject('sample', 'foreign_handler')
    needed = set(names)
    for name in names:
        needed.update(b.name for b in obj.pose.bones[name].parent_recursive)
    originals = [obj.pose.bones[n] for n in needed]
    if any(not pose_math.supports(pb) or pb.bone.use_connect
           or any(not con.mute for con in pb.constraints) for pb in originals):
        return diag.reject('sample', 'constrained_source')
    # Even a fully muted constraint stack can pass through Blender's object
    # space conversions. With a transformed object those round-trips need not
    # reproduce a direct armature-space composition exactly. Read matrix_basis
    # too: matrix_world can still be stale immediately after editing transforms.
    identity_rows = tuple(tuple(r) for r in Matrix.Identity(4))
    if any(pb.constraints for pb in originals) and (
            tuple(tuple(r) for r in obj.matrix_basis) != identity_rows
            or tuple(tuple(r) for r in obj.matrix_world) != identity_rows):
        return diag.reject('sample', 'transformed_object')
    props = ('location','rotation_quaternion','rotation_euler','rotation_axis_angle','scale')
    paths = {pb.path_from_id()+'.'+p for pb in originals for p in props}
    prefixes = tuple(pb.path_from_id()+'.' for pb in originals)
    curves = list(curves)
    object_transforms = {'location','rotation_euler','rotation_quaternion',
                         'rotation_axis_angle','scale','delta_location',
                         'delta_rotation_euler','delta_rotation_quaternion','delta_scale'}
    if any(pb.constraints for pb in originals) and any(
            not fc.mute and fc.data_path in object_transforms for fc in curves):
        return diag.reject('sample', 'animated_object')
    seen = set()
    for fc in curves:
        if fc.mute:
            continue
        if fc.data_path.startswith(prefixes):
            channel = (fc.data_path,fc.array_index)
            if fc.data_path not in paths or channel in seen:
                return diag.reject('sample', 'unsupported_channel')
            seen.add(channel)
    if any(fc.data_path.startswith(prefixes) for fc in anim.drivers):
        # Muted output-constraint influence drivers cannot move sampled FK.
        muted = {c.path_from_id()+'.influence' for pb in originals
                 for c in pb.constraints if c.mute}
        if any(fc.data_path.startswith(prefixes) and fc.data_path not in muted
               for fc in anim.drivers):
            return diag.reject('sample', 'source_driver')
    clone = obj.copy()
    try:
        clone.animation_data_clear()
        bones = sorted((clone.pose.bones[n] for n in needed),
                       key=lambda b:len(b.parent_recursive))
        offsets, channels = {}, {}
        identity = Matrix.Identity(4)
        bone_steps = []
        for pb in bones:
            offset = pb.bone.matrix.to_4x4()
            offset.translation = pb.bone.head
            if pb.parent:
                offset[1][3] += pb.parent.bone.length
            offsets[pb.name] = offset
            bone_steps.append((
                pb.name,
                pb,
                pb.bone.convert_local_to_pose,
                offset,
                pb.parent.name if pb.parent else None,
            ))
            for p in props:
                channels[pb.path_from_id()+'.'+p] = (getattr(pb, p), p)
        relevant = [(fc.evaluate, channels[fc.data_path][0], fc.array_index) for fc in curves
                    if not fc.mute and fc.data_path in channels]
        result = {}
        for frame in frames:
            for evaluate, prop_val, array_index in relevant:
                prop_val[array_index] = evaluate(frame)
            worlds = {}
            for name, pb, convert, offset, parent_name in bone_steps:
                if parent_name is not None:
                    worlds[name] = convert(
                        pb.matrix_basis, offset,
                        parent_matrix=worlds[parent_name],
                        parent_matrix_local=identity)
                else:
                    worlds[name] = convert(pb.matrix_basis, offset)
            result[frame] = {n: worlds[n] for n in names}
        diag.accept('sample')
        return result
    finally:
        bpy.data.objects.remove(clone)
