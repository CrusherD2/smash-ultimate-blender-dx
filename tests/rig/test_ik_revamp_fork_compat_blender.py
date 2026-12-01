"""Fork-specific 5.1.0 IK revamp regressions: Leg Pull, Pin in Place upgrade, styled vs plain upgrade, and NLA guard."""
from pathlib import Path
import importlib
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

ik = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')
rig = importlib.import_module(MODULE + '.source.rig.create_animation_rig')
pin = importlib.import_module(MODULE + '.source.rig.ik.ik_pin')
upgrade = importlib.import_module(MODULE + '.source.rig.ik.ik_rig_upgrade')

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

# 3. Rev 3 -> Rev 4 fast upgrade WITH active Pin in Place (moving hidden keys without re-solving).
arm2.data[upgrade.REVISION_KEY] = 3
assert upgrade.needs_update(arm2)
upgrade.update_in_place(bpy.context, arm2)
assert arm2.data.get(upgrade.REVISION_KEY) == upgrade.CURRENT_REVISION
assert not upgrade.needs_update(arm2)
assert pin.ghost(arm2) is not None, 'Pin in Place must survive Rev 3 -> Rev 4 fast upgrade'
for f in range(5, 13):
    pos = foot_world(arm2, f)
    assert (pos.translation - planted_before.translation).length < 2e-3, ('rev3->4 pinned', f, pos.translation, planted_before.translation)

# 4. Multi-layer NLA rig is excluded from auto_only pending_rigs (no broken auto-popup).
arm2.data[upgrade.REVISION_KEY] = 2
track1 = arm2.animation_data.nla_tracks.new()
track1.strips.new('Base', 1, arm2.animation_data.action)
track2 = arm2.animation_data.nla_tracks.new()
track2.strips.new('Layer2', 1, arm2.animation_data.action)
assert arm2 not in upgrade.pending_rigs(scene, auto_only=True)
assert arm2 in upgrade.pending_rigs(scene, auto_only=False)

# 5. Mirror Animation on a 5.1.1 stored-channel IK rig (asymmetric L/R + sliding joints + full & single-frame mirror).
mirror = importlib.import_module(MODULE + '.source.anim.tools.mirror_animation')
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
from mathutils import Matrix

data3 = bpy.data.armatures.new('MirrorStoredTest')
arm3 = bpy.data.objects.new('MirrorStoredTest', data3)
scene.collection.objects.link(arm3)
bpy.context.view_layer.objects.active = arm3
arm3.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
trans3 = data3.edit_bones.new('Trans')
trans3.head, trans3.tail = (0.0, 0.0, 0.0), (0.0, 0.0, 0.5)
hip3 = data3.edit_bones.new('Hip')
hip3.head, hip3.tail, hip3.parent = (0.0, 0.0, 1.0), (0.0, 0.0, 1.4), trans3
for side, s in (('L', 1.0), ('R', -1.0)):
    p = hip3
    for name, head, tail in (
        ('Shoulder' + side, (s * 0.2, 0.0, 1.4), (s * 0.6, 0.08, 1.4)),
        ('Arm' + side, (s * 0.6, 0.08, 1.4), (s * 1.0, 0.0, 1.4)),
        ('Hand' + side, (s * 1.0, 0.0, 1.4), (s * 1.2, 0.0, 1.4)),
    ):
        b = data3.edit_bones.new(name)
        b.head, b.tail, b.parent = head, tail, p
        p = b
    p = hip3
    for name, head, tail in (
        ('Leg' + side, (s * 0.15, 0.0, 1.0), (s * 0.15, -0.05, 0.5)),
        ('Knee' + side, (s * 0.15, -0.05, 0.5), (s * 0.15, 0.0, 0.05)),
        ('Foot' + side, (s * 0.15, 0.0, 0.05), (s * 0.15, -0.2, 0.05)),
    ):
        b = data3.edit_bones.new(name)
        b.head, b.tail, b.parent = head, tail, p
        p = b
bpy.ops.object.mode_set(mode='POSE')
for f in (1, 5, 10, 15, 20):
    t = f / 20.0
    for bone_name, rot, loc in (
        ('ShoulderL', (0.4 + 0.5 * t, 0.25, 0.3 * t), (0.0, 0.0, 0.0)),
        ('ArmL', (0.2, -0.35 * t, 0.9), (0.03 * t, 0.01, -0.02 * t)),
        ('HandL', (0.15 * t, 0.2, -0.1), (0.02, -0.01 * t, 0.0)),
        ('ShoulderR', (-0.2 * t, -0.1, 0.5), (0.0, 0.0, 0.0)),
        ('ArmR', (0.1, 0.25, -0.4 * t), (0.0, 0.02 * t, 0.0)),
        ('HandR', (-0.1, 0.15 * t, 0.2), (0.0, 0.0, 0.01 * t)),
        ('LegL', (0.3 * t, 0.15, -0.2), (0.0, 0.0, 0.0)),
        ('KneeL', (-0.6 - 0.3 * t, 0.1, 0.05), (0.0, 0.02 * t, 0.0)),
        ('FootL', (0.2, -0.1 * t, 0.15), (0.01 * t, 0.0, 0.0)),
        ('LegR', (-0.15, -0.2 * t, 0.1), (0.0, 0.0, 0.0)),
        ('KneeR', (-0.25 * t, -0.05, 0.0), (0.0, 0.0, 0.0)),
        ('FootR', (-0.1 * t, 0.05, -0.1), (0.0, 0.0, 0.0)),
    ):
        pb = arm3.pose.bones[bone_name]
        pb.rotation_mode = 'XYZ'
        pb.rotation_euler = rot
        pb.location = loc
        pb.keyframe_insert('rotation_euler', frame=f)
        pb.keyframe_insert('location', frame=f)

assert bpy.ops.sub.create_ik_bones('EXEC_DEFAULT', match_position=True) == {'FINISHED'}
action3 = arm3.animation_data.action
stored_curves = [fc for fc in compat.get_all_action_fcurves(action3, id_type='OBJECT')
                 if '["_IK ' in fc.data_path]
assert stored_curves and all(fc.hide for fc in stored_curves)

check_bones = ('ShoulderL', 'ArmL', 'HandL', 'ShoulderR', 'ArmR', 'HandR',
               'LegL', 'KneeL', 'FootL', 'LegR', 'KneeR', 'FootR')
X = Matrix.Diagonal((-1, 1, 1, 1))

def capture_bones(obj, frames):
    out = {}
    for f in frames:
        scene.frame_set(f)
        bpy.context.view_layer.update()
        out[f] = {n: obj.pose.bones[n].matrix.copy() for n in check_bones}
    return out

before_mirror = capture_bones(arm3, (1, 10, 20))
assert mirror.apply_mirror_to_action(bpy.context, arm3, action3, 'Y', include_fingers=True)
after_mirror = capture_bones(arm3, (1, 10, 20))
for f in (1, 10, 20):
    for dst in check_bones:
        src = dst[:-1] + ('R' if dst.endswith('L') else 'L')
        expected = (X @ before_mirror[f][src] @ arm3.data.bones[src].matrix_local.inverted()
                    @ X @ arm3.data.bones[dst].matrix_local)
        got = after_mirror[f][dst]
        pos_err = (got.translation - expected.translation).length
        rot_err = max(abs(got[r][c] - expected[r][c]) for r in range(3) for c in range(3))
        assert max(pos_err, rot_err) < 2e-3, ('mirror stored IK', f, dst, pos_err, rot_err)

# All stored curves remain hidden after mirroring and mirror-twice restores the original pose.
stored_after = [fc for fc in compat.get_all_action_fcurves(action3, id_type='OBJECT')
                if '["_IK ' in fc.data_path]
assert stored_after and all(fc.hide for fc in stored_after)
assert mirror.apply_mirror_to_action(bpy.context, arm3, action3, 'Y', include_fingers=True)
roundtrip = capture_bones(arm3, (1, 10, 20))
for f in (1, 10, 20):
    for n in check_bones:
        err = max(abs(roundtrip[f][n][r][c] - before_mirror[f][n][r][c]) for r in range(4) for c in range(4))
        assert err < 1e-3, ('mirror twice stored IK', f, n, err)

# Single-frame mirror at frame 10 mirrors frame 10 accurately without disturbing frame 1.
mirror_custom = importlib.import_module(MODULE + '.source.anim.tools.mirror_custom_bones')
scene.frame_set(10)
bpy.context.view_layer.update()
assert mirror_custom.mirror_action_lr(bpy.context, arm3, action3, frame=10, include_fingers=True)
single_after = capture_bones(arm3, (1, 10))
for dst in check_bones:
    src = dst[:-1] + ('R' if dst.endswith('L') else 'L')
    expected = (X @ before_mirror[10][src] @ arm3.data.bones[src].matrix_local.inverted()
                @ X @ arm3.data.bones[dst].matrix_local)
    got = single_after[10][dst]
    pos_err = (got.translation - expected.translation).length
    rot_err = max(abs(got[r][c] - expected[r][c]) for r in range(3) for c in range(3))
    assert max(pos_err, rot_err) < 2e-3, ('single-frame mirror stored IK', dst, pos_err, rot_err)
    f1_err = max(abs(single_after[1][dst][r][c] - before_mirror[1][dst][r][c]) for r in range(4) for c in range(4))
    assert f1_err < 1e-3, ('single-frame mirror changed frame 1', dst, f1_err)

print('IK REVAMP FORK COMPAT (LEG PULL, PIN UPGRADE, REV3->4 PIN, STYLED PRESERVE, NLA GUARD, MIRROR STORED) PASSED')
