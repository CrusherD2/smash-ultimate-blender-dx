"""PoseKeyWriter holds whole vectors back until flush; the keys it writes must
be exactly what stashing every component individually wrote.

The reference below is the per-component writer this optimisation replaced:
same values, same channel creation order, and a per-component stash mixed into
a vector-stashed path must still land after the rows stashed before it.
"""
from pathlib import Path
import importlib

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
import bpy
from mathutils import Quaternion, Vector

fcurve_bulk = importlib.import_module(MODULE + '.source.anim.fcurve_bulk')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')


class Reference(fcurve_bulk.PoseKeyWriter):
    """The pre-optimisation stash_vector: one stash_channel per component."""

    def stash_vector(self, data_path, frame, values, group=''):
        for index, value in enumerate(values):
            self.stash_channel(data_path, index, frame, value, group)


def armature(name):
    data = bpy.data.armatures.new(name)
    obj = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    for bone_name in ('A', 'B'):
        bone = data.edit_bones.new(bone_name)
        bone.tail = (0, 1, 0)
    bpy.ops.object.mode_set(mode='POSE')
    obj.pose.bones['B'].rotation_mode = 'XYZ'
    return obj


def exercise(writer, obj):
    a, b = obj.pose.bones['A'], obj.pose.bones['B']
    for frame in range(1, 6):
        a.location = (frame * .1, -frame, .25)
        # Hemisphere flips must still be aligned across held-back rows.
        a.rotation_quaternion = Quaternion((1, 0, 0), frame * 1.3)
        if frame % 2:
            a.rotation_quaternion.negate()
        b.rotation_euler = (frame, 0, -frame)
        writer.stash_pose_bone(a, frame)
        writer.stash_pose_bone(b, frame)
    # Per-component stash into a vector-stashed path, then vectors again.
    writer.stash_channel(a.path_from_id() + '.location', 1, 7, 9.5, 'A')
    writer.stash_vector(a.path_from_id() + '.location', 8, Vector((1, 2, 3)), 'A')
    # A scalar channel and a vector whose length changes on the same path.
    writer.stash_channel('["custom"]', 0, 2, 4.0)
    writer.stash_vector(b.path_from_id() + '.scale', 9, (1, 2), 'B')
    writer.flush()


def dump(obj):
    out = []
    for fc in curves.get_all_action_fcurves(obj.animation_data.action, id_type='OBJECT'):
        co = [0.0] * (2 * len(fc.keyframe_points))
        fc.keyframe_points.foreach_get('co', co)
        out.append((fc.data_path, fc.array_index, fc.group.name if fc.group else '', tuple(co)))
    return out


expected_obj = armature('Reference')
exercise(Reference(expected_obj), expected_obj)
actual_obj = armature('Vectors')
exercise(fcurve_bulk.PoseKeyWriter(actual_obj), actual_obj)

expected, actual = dump(expected_obj), dump(actual_obj)
assert len(expected) == 20, expected
assert actual == expected, next((pair for pair in zip(expected, actual) if pair[0] != pair[1]),
                                (len(expected), len(actual)))
print('POSE KEY WRITER OK', len(actual), 'channels')
