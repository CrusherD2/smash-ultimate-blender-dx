"""Exo (H_Exo_) bones bake to keys that reproduce their helper-constraint pose."""
import importlib
import math
import sys
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
addon = importlib.import_module(ROOT.name)
addon.register()
exo_bake = importlib.import_module(ROOT.name + '.source.extras.exo_bake')
import_model = importlib.import_module(ROOT.name + '.source.model.import_model')

data = bpy.data.armatures.new('ExoTest')
obj = bpy.data.objects.new('ExoTest', data)
bpy.context.collection.objects.link(obj)
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
hip = data.edit_bones.new('Hip')
hip.head, hip.tail = (0, 0, 0), (0, 0, 1)
arm = data.edit_bones.new('ArmL')
arm.head, arm.tail, arm.parent = (0, 0, 1), (1, 0, 1), hip
exo = data.edit_bones.new('H_Exo_ArmL')
exo.head, exo.tail, exo.parent = (0, 0, 1), (1, 0, 1.2), hip
bpy.ops.object.mode_set(mode='POSE')

# Without exo bones the toggle is hidden.
plain = bpy.data.objects.new('NoExo', bpy.data.armatures.new('NoExo'))
assert not exo_bake.has_exo_bones(plain)
assert exo_bake.exo_bone_names(obj) == ['H_Exo_ArmL']

entry = data.sub_helper_bone_data.orient_constraints.add()
entry.name = 'nuHelperBoneRotateInterp3000'
entry.parent_bone_name1 = entry.parent_bone_name2 = 'Hip'
entry.source_bone_name = 'ArmL'
entry.target_bone_name = 'H_Exo_ArmL'
# Partial influence: keys + live constraints would apply it twice.
entry.constraint_axes = [0.5, 0.25, 0.75]
import_model.setup_helper_bone_constraints(obj)
assert len(obj.pose.bones['H_Exo_ArmL'].constraints) == 3

arm_pb = obj.pose.bones['ArmL']
arm_pb.rotation_mode = 'XYZ'
for frame, angle in ((1, 0.0), (5, 60.0), (10, -30.0)):
    arm_pb.rotation_euler = (math.radians(angle), math.radians(angle * 0.5), math.radians(-angle))
    arm_pb.keyframe_insert('rotation_euler', frame=frame)

scene = bpy.context.scene
expected = {}
for frame in range(1, 11):
    scene.frame_set(frame)
    expected[frame] = obj.pose.bones['H_Exo_ArmL'].matrix.copy()
assert (expected[5].to_quaternion().rotation_difference(expected[1].to_quaternion()).angle) > 0.1

count = exo_bake.bake_exo_bones(bpy.context, obj, 1, 10)
assert count == 10, count
exo_pb = obj.pose.bones['H_Exo_ArmL']
assert all(con.mute for con in exo_pb.constraints)
fcurve_compat = importlib.import_module(ROOT.name + '.source.anim.fcurve_compat')
paths = {fc.data_path for fc in fcurve_compat.get_all_action_fcurves(obj.animation_data.action)}
assert exo_pb.path_from_id('rotation_quaternion') in paths, paths
for frame in range(1, 11):
    scene.frame_set(frame)
    got = exo_pb.matrix
    for row in range(4):
        for col in range(4):
            assert abs(got[row][col] - expected[frame][row][col]) < 1e-4, (frame, got, expected[frame])

# All three bake dialogs carry the toggle, off by default.
for op in (bpy.ops.sub.bake_and_remove_rig, bpy.ops.sub.apply_ik_animation, bpy.ops.sub.bulk_ik_bake_all):
    prop = op.get_rna_type().properties['bake_exo']
    assert prop.default is False, op

print('EXO BAKE TESTS PASSED')
