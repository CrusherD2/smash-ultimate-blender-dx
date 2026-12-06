"""ArmIK supports independent position (Pull without Stretch+Chain), rotation, and scale.

blender --background --factory-startup --python-exit-code 1 --python tests/rig/test_ik_arm_independent_transforms_blender.py
"""
import importlib
import math
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Vector

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT.parent))
addon = importlib.import_module(ROOT.name)
addon.register()
ik = importlib.import_module(ROOT.name + '.source.rig.ik.ik_channels')
appearance = importlib.import_module(ROOT.name + '.source.rig.components.control_appearance')

data = bpy.data.armatures.new('ArmIKIndependent')
obj = bpy.data.objects.new('ArmIKIndependent', data)
bpy.context.collection.objects.link(obj)
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
previous = None
for name, head, tail in (
    ('ShoulderL', (0, 0, 0), (0, 3, 0)),
    ('ArmL', (0, 3, 0), (0, 5, 0)),
    ('HandL', (0, 5, 0), (0, 6, 0)),
):
    bone = data.edit_bones.new(name)
    bone.head, bone.tail = head, tail
    bone.parent, bone.use_connect = previous, previous is not None
    previous = bone
bpy.ops.object.mode_set(mode='POSE')

assert ik.create_controls(bpy.context, obj, 'ARMS') == 1
_kind, names, target, pole = next(ik.chains(obj, 'ARMS'))
pb = obj.pose.bones
arm_ik = pb[pole]
hand_ik = pb[target]

# ArmIK is unparented, red (THEME01), unlocked for full TRS, and uses builtin.transform.
assert data.bones[pole].parent is None
assert data.bones[pole].color.palette == 'THEME01'
assert tuple(arm_ik.lock_location) == (False, False, False)
assert tuple(arm_ik.lock_rotation) == (False, False, False)
assert tuple(arm_ik.lock_scale) == (False, False, False)
assert appearance.controls(obj)[pole][3] == 'builtin.transform'

# Stretch and Chain stay OFF for all independent ArmIK tests below.
assert not data.sub_ik_stretch_arms
assert not data.sub_ik_stretch_chain_arms


def eval_bone(name):
    bpy.context.view_layer.update()
    return obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones[name]


# Capture baseline un-transformed pose.
base_arm_head = eval_bone('ArmL').head.copy()
base_arm_quat = eval_bone('ArmL').matrix.to_quaternion()
base_arm_scale = eval_bone('ArmL').matrix.to_scale()
assert (base_arm_scale - Vector((1.0, 1.0, 1.0))).length < 1e-4

# 1. Independent Rotation on ArmIK (Pull = 0, Stretch = False, Chain = False).
arm_ik.rotation_mode = 'XYZ'
delta_euler = Euler((math.radians(20.0), math.radians(-30.0), math.radians(45.0)), 'XYZ')
arm_ik.rotation_euler = delta_euler
expected_quat = delta_euler.to_quaternion() @ base_arm_quat
got_quat = eval_bone('ArmL').matrix.to_quaternion()
assert expected_quat.rotation_difference(got_quat).angle < 1e-3, (expected_quat, got_quat)

# Resetting rotation restores exact baseline.
arm_ik.rotation_euler = (0.0, 0.0, 0.0)
assert base_arm_quat.rotation_difference(eval_bone('ArmL').matrix.to_quaternion()).angle < 1e-4

# 2. Independent Scale on ArmIK (Pull = 0, Stretch = False, Chain = False).
target_scale = Vector((1.3, 1.8, 0.7))
arm_ik.scale = target_scale
got_scale = eval_bone('ArmL').matrix.to_scale()
assert (got_scale - target_scale).length < 1e-3, (got_scale, target_scale)
# HandL keeps HandIK's scale (1, 1, 1).
assert (eval_bone('HandL').matrix.to_scale() - Vector((1.0, 1.0, 1.0))).length < 1e-3

arm_ik.scale = (1.0, 1.0, 1.0)
assert (eval_bone('ArmL').matrix.to_scale() - Vector((1.0, 1.0, 1.0))).length < 1e-4

# 3. Independent Position on ArmIK (Pull = 1.0, Stretch = False, Chain = False).
arm_ik.location += Vector((1.5, -0.5, 0.8))
arm_ik.bone.sub_ik_arm_pull = 1.0
pulled_arm = eval_bone('ArmL')
pulled_shoulder = eval_bone('ShoulderL')
pulled_hand = eval_bone('HandL')
assert (pulled_arm.head - eval_bone(pole).head).length < 1e-3, (pulled_arm.head, eval_bone(pole).head)
shoulder_dir = (pulled_shoulder.tail - pulled_shoulder.head).normalized()
to_elbow = (pulled_arm.head - pulled_shoulder.head).normalized()
assert shoulder_dir.angle(to_elbow) < 1e-4, shoulder_dir.angle(to_elbow)
assert (pulled_hand.head - eval_bone(target).head).length < 1e-3

# 4. Combined Position + Rotation + Scale simultaneously (Stretch/Chain still OFF).
arm_ik.rotation_euler = delta_euler
arm_ik.scale = target_scale
combined_arm = eval_bone('ArmL')
assert (combined_arm.head - eval_bone(pole).head).length < 1e-3
assert (combined_arm.matrix.to_scale() - target_scale).length < 1e-3
# Rotation delta still applies on top of the pulled solve.
arm_ik.rotation_euler = (0.0, 0.0, 0.0)
pulled_unrot_quat = eval_bone('ArmL').matrix.to_quaternion()
arm_ik.rotation_euler = delta_euler
pulled_rot_quat = eval_bone('ArmL').matrix.to_quaternion()
assert (delta_euler.to_quaternion() @ pulled_unrot_quat).rotation_difference(pulled_rot_quat).angle < 1e-3

# Turning Pull back to 0 clears pull constraints and returns to POSE source.
arm_ik.rotation_euler = (0.0, 0.0, 0.0)
arm_ik.scale = (1.0, 1.0, 1.0)
arm_ik.bone.sub_ik_arm_pull = 0.0
bpy.context.view_layer.update()
assert not pb[ik.PULL_PREFIX + 'ArmL'].constraints
assert pb['ArmL'].constraints[ik.OUTPUT].subtarget == ik.POSE_PREFIX + 'ArmL'

print('ARM IK INDEPENDENT POSITION, ROTATION, AND SCALE PASSED')
