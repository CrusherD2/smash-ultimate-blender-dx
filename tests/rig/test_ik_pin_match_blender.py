"""Pin in Place on a matched IK rig keeps the *deform* foot still.

Matching an imported animation keys per-frame residuals (BL_SUB_IK_MATCH_*)
so the IK output reproduces FK details pole IK cannot. Holding the IK control
alone lets the foot wander by those residuals; the pin must hold FootL itself.
"""
from pathlib import Path
import importlib
import math
from mathutils import Vector
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

pin = importlib.import_module(MODULE + '.source.rig.ik.ik_pin')
arm, action = F.build_limb_armature('PinMatch')
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 30
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='POSE')
# Body drifts forward while the FK foot slides and its local offset wobbles:
# an offset chain no pole solve reproduces, so the match keeps residuals.
trans, foot = arm.pose.bones['Trans'], arm.pose.bones['FootL']
for frame in range(1, 31):
    trans.location = (0.01 * frame, 0, 0)
    trans.keyframe_insert('location', frame=frame)
    foot.location = (0.03 * math.sin(frame * .7), 0.02 * math.cos(frame * .5), 0)
    foot.keyframe_insert('location', frame=frame)
assert bpy.ops.sub.create_ik_bones('EXEC_DEFAULT', match_position=True) == {'FINISHED'}
# Real rigs (scaled/sliding SSBU legs) leave per-frame offsets on the stored pose channel:
# FootIKL["_IK Pose FootL Location"] drives BL_SUB_IK_POSE_FootL (and BL_SUB_IK_PULL_FootL
# when stretch is on), changing every frame independently of the IK control's own transform.
foot_ik = arm.pose.bones['FootIKL']
pose_prop = '_IK Pose FootL Location'
for frame in range(1, 31):
    foot_ik[pose_prop] = [0.04 * math.sin(frame * .6), 0.03 * math.cos(frame * .45), 0.02 * math.sin(frame * .3)]
    foot_ik.keyframe_insert(f'["{pose_prop}"]', frame=frame)


def world(name, frame):
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    ev = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
    return ev.matrix_world @ ev.pose.bones[name].matrix


raw = {f: world('FootL', f) for f in range(1, 31)}
# The residual moves the foot relative to its control within the pin range.
offsets = [(world('FootL', f).translation - world('FootIKL', f).translation) for f in range(5, 13)]
assert max((o - offsets[0]).length for o in offsets) > 0.02

control = arm.pose.bones['FootIKL']
assert pin.chain(arm, control) == ('LegL', 'KneeL', 'FootL')
scene.frame_set(5)
pin.pin(bpy.context, arm, arm.pose.bones['FootIKL'], 5)
pin.end(bpy.context, arm, arm.pose.bones['FootIKL'], 12)
control = arm.pose.bones['FootIKL']
# The limb is solved on a hidden duplicate armature; the real rig gains no bones.
ghost = pin.ghost(arm)
assert ghost is not None and ghost.type == 'ARMATURE' and ghost.hide_get()
assert not any(b.name.startswith('BL_SUB_PIN_') for b in arm.data.bones)
assert not pin.reach_errors(bpy.context, arm, control)
# The knee takes the shin swing weighted by shin length, through a driver
# that must evaluate without Python script execution.
bend = pin.ghost(arm, 'ghost_out').pose.bones['KneeL'].constraints[pin.BEND]
fc = pin.ghost(arm, 'ghost_out').animation_data.drivers.find(bend.path_from_id('influence'))
assert fc is not None and fc.driver.is_valid and fc.driver.is_simple_expression


def check_planted(label, snapshot):
    for f in range(5, 13):
        held = world('FootL', f)
        knee = world('KneeL', f)
        assert (held.translation - snapshot.translation).length < 2e-4, (label, f, held.translation, snapshot.translation)
        assert held.to_quaternion().rotation_difference(snapshot.to_quaternion()).angle < 1e-3, (label, f)
        # Matched rigs key the knee and foot offsets per frame (the limb
        # stretches). The pin keeps the hip-to-knee offset exactly and the
        # knee-to-foot offset's direction (the shin may stretch a little), so
        # local channels match the unpinned animation's and blend at subframes.
        leg = world('LegL', f)
        src_leg, src_knee, src_foot = (pin._source(arm, n) for n in ('LegL', 'KneeL', 'FootL'))
        pull_knee = (world(src_leg, f).inverted() @ world(src_knee, f)).translation
        assert ((leg.inverted() @ knee).translation - pull_knee).length < 2e-3, (label, 'knee offset', f)
        pull = (world(src_knee, f).inverted() @ world(src_foot, f)).translation
        offset = (knee.inverted() @ held).translation
        assert offset.angle(pull) < 1e-3, (label, 'leg disconnected', f, offset, pull)
        assert 0.7 < offset.length / pull.length < 1.4, (label, 'shin stretch', f)


moved = max((raw[f].translation - raw[5].translation).length for f in range(5, 13))
assert moved > 0.02, moved
check_planted('pinned', raw[5])
for f in (4, 13, 20):
    assert (world('FootL', f).translation - raw[f].translation).length < 1e-4, f

# Subframes (slowdown, Witch Time): the game blends each bone's local channels
# between whole frames. Across the pin's start and release the half-frame foot
# must stay near the straight path, not swing through a different leg solve.
from mathutils import Matrix


def locals_at(f):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    bones = arm.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones
    names = ('LegL', 'KneeL', 'FootL')
    return (bones['LegL'].parent.matrix.copy(),
            [bones[n].parent.matrix.inverted() @ bones[n].matrix for n in names],
            bones['FootL'].matrix.translation.copy())


def blend(a, b):
    la, qa, sa = a.decompose()
    lb, qb, sb = b.decompose()
    if qa.dot(qb) < 0:
        qb.negate()
    return Matrix.LocRotScale(la.lerp(lb, .5), qa.slerp(qb, .5), sa.lerp(sb, .5))


for f in (4, 12):
    A, B = locals_at(f), locals_at(f + 1)
    m = blend(A[0], B[0])
    for la, lb in zip(A[1], B[1]):
        m = m @ blend(la, lb)
    off = (m.translation - (A[2] + B[2]) / 2).length
    step = (A[2] - B[2]).length
    assert off < 0.1 * step + 2e-3, ('half-frame foot leaves its path', f, off, step)

# Live: editing the body inside the pin keeps the foot planted, no re-solve.
for frame in range(1, 31):
    trans.location = (0.015 * frame, 0, 0.004 * frame)
    trans.keyframe_insert('location', frame=frame)
check_planted('after body edit', raw[5])

# Live: toggling Stretch switches the active source between POSE and PULL;
# refresh_sources must retarget the pin ghost so the foot stays planted.
arm.data.sub_ik_stretch_legs = True
bpy.context.view_layer.update()
assert pin._source(arm, 'FootL') == 'BL_SUB_IK_PULL_FootL'
check_planted('with stretch enabled', raw[5])
arm.data.sub_ik_stretch_legs = False
bpy.context.view_layer.update()
assert pin._source(arm, 'FootL') == 'BL_SUB_IK_POSE_FootL'
check_planted('with stretch disabled', raw[5])

# Backward: Pin Here on 12, then End Pin Here on 5, holds frame 12's foot for 5-12.
pin.remove(arm, arm.pose.bones['FootIKL'], bpy.context)
later = world('FootL', 12)
free = {f: world('FootL', f) for f in (4, 13)}
assert (later.translation - world('FootL', 5).translation).length > 0.02
scene.frame_set(12)
pin.pin(bpy.context, arm, arm.pose.bones['FootIKL'], 12)
pin.end(bpy.context, arm, arm.pose.bones['FootIKL'], 5)
assert pin.segments(arm, arm.pose.bones['FootIKL']) == [(5, 12, 13)]
assert not pin.reach_errors(bpy.context, arm, arm.pose.bones['FootIKL'])
check_planted('backward', later)
for f, m in free.items():
    assert (world('FootL', f).translation - m.translation).length < 1e-4, ('backward unpinned', f)

# Removing the IK limb removes the helper chain and its constraints.
ik = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')
ik.remove(bpy.context, arm, 'LEGS')
assert pin.ghost(arm) is None and not any(a.name.startswith(pin.GHOST) for a in bpy.data.armatures)
assert not any(c.name == pin.OUT for b in arm.pose.bones for c in b.constraints)
assert not any(o.get(pin.OWNER) == arm for o in bpy.data.objects)
print('IK pin match tests passed')
