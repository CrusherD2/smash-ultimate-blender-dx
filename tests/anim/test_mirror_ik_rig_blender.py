"""Mirroring an IK-driven Smash animation must mirror the visible limbs.

Requires the IK benchmark baseline (.tests/benchmarks/ik_apply/out/baseline.blend);
skips when it is absent, since there is no synthetic stand-in for a real
Smash limb chain.

After FK→IK transfer the Smash limb bones only follow the IK controls, so the
mirror has to move FootIK/KneeIK/HandIK/ArmIK, their foot-roll children, the
solver chain and the keyed pole angles to the other side. The check is that
every bone mirrors the mesh deformation across the rest symmetry plane
(armature X): mirrored world = X @ opposite world @ rest^-1 @ X @ own rest.
Trans keeps its direction of travel, and mirroring twice restores every key.
"""
from pathlib import Path
import importlib
import os

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
from mathutils import Matrix

ik_channels = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')
mirror = importlib.import_module(MODULE + '.source.anim.tools.mirror_animation')
flip = importlib.import_module(MODULE + '.source.anim.tools.anim_flip')

BASELINE = Path(os.environ.get(
    'SUB_BASELINE_BLEND',
    ROOT / '.tests' / 'benchmarks' / 'ik_apply' / 'out' / 'baseline.blend'))
if not BASELINE.exists():
    print(f'SKIP mirror IK rig, no baseline at {BASELINE}')
    raise SystemExit(0)

bpy.ops.wm.open_mainfile(filepath=str(BASELINE))
obj = next(o for o in bpy.context.scene.objects if o.type == 'ARMATURE')
bpy.context.view_layer.objects.active = obj
for other in bpy.context.scene.objects:
    other.select_set(other is obj)
bpy.ops.object.mode_set(mode='POSE')
ik_channels.create_controls(bpy.context, obj, 'BOTH')
bpy.ops.sub.fk_to_ik_transfer(
    'EXEC_DEFAULT', cleanup_mode='BOTH', entire_animation=True,
    auto_keyframe=True, clean_animation=False)
assert any(flip.is_ik_control(n) for n in obj.pose.bones.keys())

action = obj.animation_data.action
start, end = (int(round(v)) for v in action.frame_range)
frames = sorted({start, (start + end) // 2, end})
LIMBS = [name for name in obj.pose.bones.keys()
         if name.endswith('L') and name[:-1] + 'R' in obj.pose.bones
         and name.startswith(('Leg', 'Knee', 'Foot', 'Toe', 'Shoulder', 'Arm', 'Hand'))
         and 'IK' not in name]
assert {'LegL', 'KneeL', 'FootL', 'ArmL', 'HandL'} <= set(LIMBS), LIMBS

def keys(act):
    return {(fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points]
            for fc in mirror.get_fcurves(act)}


before = {}
for frame in frames:
    bpy.context.scene.frame_set(frame)
    before[frame] = {p.name: p.matrix.copy() for p in obj.pose.bones}
original_keys = keys(action)

assert mirror.apply_mirror_to_action(bpy.context, obj, action, 'Y', include_fingers=True)

X = Matrix.Diagonal((-1, 1, 1, 1))
mirror_map = flip.create_mirror_map(obj.pose.bones.keys())
excluded = flip.collect_excluded_bone_names(obj, include_fingers=True) - {
    n for n in obj.pose.bones.keys() if flip.mirrors_in_rest_space(n)}
worst = (0, None)
for frame in frames:
    bpy.context.scene.frame_set(frame)
    for dst in obj.pose.bones.keys():
        src = mirror_map[dst]
        if src in excluded or dst in excluded or obj.data.bones[dst].parent and (
                mirror_map[obj.data.bones[dst].parent.name] != getattr(obj.data.bones[src].parent, 'name', None)):
            continue
        expected = (X @ before[frame][src] @ obj.data.bones[src].matrix_local.inverted()
                    @ X @ obj.data.bones[dst].matrix_local)
        got = obj.pose.bones[dst].matrix
        position = (got.translation - expected.translation).length
        rotation = max(abs(got[r][c] - expected[r][c]) for r in range(3) for c in range(3))
        worst = max(worst, (max(position, rotation), (frame, src, dst, position, rotation)))
    # Trans keeps travelling the same way: only armature X is reflected.
    trans = obj.pose.bones['Trans'].matrix.translation
    assert (trans - X.to_3x3() @ before[frame]['Trans'].translation).length < 1e-4, (frame, trans)
print('worst bone error', worst)
assert worst[0] < 2e-3, worst
assert {'LegL', 'FootIKL', 'KneeIKL', 'HandIKL', 'ArmIKL'} <= set(obj.pose.bones.keys())

# Mirroring twice gives back the original animation, key for key.
assert mirror.apply_mirror_to_action(bpy.context, obj, action, 'Y', include_fingers=True)
again = keys(action)
assert again.keys() == original_keys.keys(), set(again) ^ set(original_keys)
drift = max((abs(a - b), path) for path in again for k, o in zip(again[path], original_keys[path])
            for a, b in zip(k, o))
print('mirror twice drift', drift)
assert drift[0] < 1e-4, drift
print('MIRROR IK RIG TEST PASSED')
