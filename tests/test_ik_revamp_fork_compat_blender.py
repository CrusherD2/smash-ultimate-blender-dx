"""Fork-specific 5.1.0 IK revamp regressions: Leg Pull, Pin in Place upgrade, styled vs plain upgrade, and NLA guard."""
from pathlib import Path
import importlib
import sys

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).parent))
import anim_layers_fixture as F

ik = importlib.import_module(MODULE + '.source.extras.ik_channels')
rig = importlib.import_module(MODULE + '.source.extras.create_animation_rig')
pin = importlib.import_module(MODULE + '.source.extras.ik_pin')
upgrade = importlib.import_module(MODULE + '.source.extras.ik_rig_upgrade')

scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 20

# 1. Leg Pull + Follow under 5.1.0 on-demand pull wiring.
arm, _ = F.build_limb_armature('LegPullTest')
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='POSE')
assert bpy.ops.sub.create_ik_bones('EXEC_DEFAULT', match_position=False) == {'FINISHED'}
assert pin._source(arm, 'FootL') == ik.POSE_PREFIX + 'FootL'
assert not arm.pose.bones[ik.PULL_PREFIX + 'LegL'].constraints

# Extend FootIKL past limb reach (straight down in armature space) and enable Stretch + Stretch Chain + Leg Pull.
from mathutils import Vector
foot_ik = arm.pose.bones['FootIKL']
knee_ik = arm.pose.bones['KneeIKL']
m = foot_ik.matrix.copy()
m.translation += Vector((0.0, 0.0, -0.8))
foot_ik.matrix = m
arm.data.sub_ik_stretch_legs = True
arm.data.sub_ik_stretch_chain_legs = True
bpy.context.view_layer.update()
assert pin._source(arm, 'FootL') == ik.PULL_PREFIX + 'FootL'
assert arm.pose.bones[ik.PULL_PREFIX + 'LegL'].constraints

# Follow moves KneeL between hip (0) and foot (1) along the stretched leg.
arm.data.sub_ik_stretch_follow_legs = 0.0
bpy.context.view_layer.update()
knee_follow_0 = arm.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones['KneeL'].head.copy()
arm.data.sub_ik_stretch_follow_legs = 1.0
bpy.context.view_layer.update()
knee_follow_1 = arm.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones['KneeL'].head.copy()
assert (knee_follow_1 - knee_follow_0).length > 0.05, ('Follow shifts knee', knee_follow_0, knee_follow_1)

# Full Leg Pull pulls KneeL onto KneeIKL and aims LegL toward it.
knee_ik.location.x += 0.4
arm.data.bones['KneeIKL'].sub_ik_leg_pull = 1.0
bpy.context.view_layer.update()
ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
assert (ev.pose.bones['KneeL'].head - ev.pose.bones['KneeIKL'].head).length < 2e-3, (
    ev.pose.bones['KneeL'].head, ev.pose.bones['KneeIKL'].head)
assert (ev.pose.bones['FootL'].head - ev.pose.bones['FootIKL'].head).length < 2e-3

# Disabling Stretch / Stretch Chain / Leg Pull clears pull constraints and returns to POSE source.
arm.data.bones['KneeIKL'].sub_ik_leg_pull = 0.0
arm.data.sub_ik_stretch_chain_legs = False
arm.data.sub_ik_stretch_legs = False
bpy.context.view_layer.update()
assert pin._source(arm, 'FootL') == ik.POSE_PREFIX + 'FootL'
assert not arm.pose.bones[ik.PULL_PREFIX + 'LegL'].constraints
bpy.ops.object.mode_set(mode='OBJECT')

# 2. Rig Upgrade preserves Pin in Place, Leg Pull, styled Animation Rig widgets, and skips pin ghosts.
arm2, _ = F.build_limb_armature('UpgradePinTest')
bpy.context.view_layer.objects.active = arm2
bpy.ops.object.mode_set(mode='POSE')
trans = arm2.pose.bones['Trans']
for f in range(1, 21):
    trans.location = (0.015 * f, 0.0, 0.0)
    trans.keyframe_insert('location', frame=f)
assert bpy.ops.sub.create_ik_bones('EXEC_DEFAULT', match_position=True) == {'FINISHED'}
arm2.data[rig.ARMATURE_FLAG] = True
rig.finalize_ik_controls(arm2, bpy.context)
assert arm2.pose.bones['FootIKL'].custom_shape is not None
assert not arm2.data.bones['FootIKL'].get(ik.PLAIN_CONTROL)

arm2.data.bones['KneeIKL'].sub_ik_leg_pull = 0.45
scene.frame_set(5)
bpy.context.view_layer.update()
pin.pin(bpy.context, arm2, arm2.pose.bones['FootIKL'], 5)
pin.end(bpy.context, arm2, arm2.pose.bones['FootIKL'], 12)
ghost = pin.ghost(arm2)
assert ghost is not None

def foot_world(obj, frame):
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    ev = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return ev.matrix_world @ ev.pose.bones['FootL'].matrix

planted_before = foot_world(arm2, 5)
assert (foot_world(arm2, 10).translation - planted_before.translation).length < 2e-4

# Simulate a legacy revision-2 rig so upgrade runs.
arm2.data[upgrade.REVISION_KEY] = 2
assert upgrade.needs_update(arm2)
assert not upgrade.needs_update(ghost), 'Pin in Place ghost armature must never be flagged for IK upgrade'

upgrade.update_in_place(bpy.context, arm2)
assert arm2.data.get(upgrade.REVISION_KEY) == upgrade.CURRENT_REVISION
assert not upgrade.needs_update(arm2)
assert abs(arm2.data.bones['KneeIKL'].sub_ik_leg_pull - 0.45) < 1e-5
assert arm2.pose.bones['FootIKL'].custom_shape is not None, 'Styled Animation Rig controls must stay styled after upgrade'
assert not arm2.data.bones['FootIKL'].get(ik.PLAIN_CONTROL)
assert pin.ghost(arm2) is not None, 'Pin in Place must be restored after upgrade'
for f in range(5, 13):
    pos = foot_world(arm2, f)
    assert (pos.translation - planted_before.translation).length < 2e-3, (f, pos.translation, planted_before.translation)

# 3. Multi-layer NLA rig is excluded from auto_only pending_rigs (no broken auto-popup).
arm2.data[upgrade.REVISION_KEY] = 2
track1 = arm2.animation_data.nla_tracks.new()
track1.strips.new('Base', 1, arm2.animation_data.action)
track2 = arm2.animation_data.nla_tracks.new()
track2.strips.new('Layer2', 1, arm2.animation_data.action)
assert arm2 not in upgrade.pending_rigs(scene, auto_only=True)
assert arm2 in upgrade.pending_rigs(scene, auto_only=False)

print('IK REVAMP FORK COMPAT (LEG PULL, PIN UPGRADE, STYLED PRESERVE, NLA GUARD) PASSED')
