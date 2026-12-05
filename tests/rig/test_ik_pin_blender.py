"""blender --background --factory-startup --python-exit-code 1 --python tests/test_ik_pin_blender.py"""
import importlib
from pathlib import Path
import sys
import types

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
for name, directory in [('pin_test', ROOT), ('pin_test.source', ROOT / 'source'),
                        ('pin_test.source.core.feature_registration', ROOT / 'source/core/feature_registration'),
                        ('pin_test.source.anim', ROOT / 'source/anim')]:
    package = types.ModuleType(name)
    package.__path__ = [str(directory)]
    sys.modules[name] = package
pin = importlib.import_module('pin_test.source.rig.ik.ik_pin')
pin.register()

scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 40


def world(arm, name):
    bpy.context.view_layer.update()
    graph = bpy.context.evaluated_depsgraph_get()
    ev = arm.evaluated_get(graph)
    return ev.matrix_world @ ev.pose.bones[name].matrix


def at(frame, name='FootIKL'):
    scene.frame_set(frame)
    return world(arm, name)


def same(a, b, message, tol=1e-4):
    diff = max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))
    assert diff < tol, (message, diff, a, b)


def differ(a, b, message):
    assert (a.translation - b.translation).length > 1e-3, message


data = bpy.data.armatures.new('Pin test')
arm = bpy.data.objects.new('Pin test', data)
scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
arm.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
trans = data.edit_bones.new('Trans')
trans.head, trans.tail = (0, 0, 0), (0, 1, 0)
for side, x in (('L', 1), ('R', -1)):
    foot = data.edit_bones.new('FootIK' + side)
    foot.head, foot.tail, foot.parent = (x, 0, 1), (x, 1, 1), trans
bpy.ops.object.mode_set(mode='POSE')

# Parent and child both move, so a local-space hold could never stay planted.
root, foot = arm.pose.bones['Trans'], arm.pose.bones['FootIKL']
foot.rotation_mode = 'XYZ'
for frame, x, rz in ((1, 0, 0), (40, 4, 1.2)):
    root.location = (x, 0, 0)
    root.rotation_quaternion = Matrix.Rotation(rz, 4, 'Z').to_quaternion()
    root.keyframe_insert('location', frame=frame)
    root.keyframe_insert('rotation_quaternion', frame=frame)
    foot.location = (0, x * .25, 0)
    foot.rotation_euler = (rz * .5, 0, 0)
    foot.keyframe_insert('location', frame=frame)
    foot.keyframe_insert('rotation_euler', frame=frame)

raw = {f: at(f) for f in range(1, 41)}
raw_right = {f: at(f, 'FootIKR') for f in (13, 20)}

# Pin on 13, end on 20: frames 13-20 use frame 13's transform exactly.
scene.frame_set(13)
pin.pin(bpy.context, arm, foot, 13)
scene.frame_set(20)
pin.end(bpy.context, arm, foot, 20)
assert pin.segments(arm, foot) == [(13, 20, 21)], pin.segments(arm, foot)
assert pin.describe(arm, foot) == '13–20'
for f in range(13, 21):
    same(at(f), raw[13], f'held on {f}')
for f in (1, 12, 21, 30):
    same(at(f), raw[f], f'unpinned on {f}')
differ(raw[13], raw[20], 'fixture must move during the pin')
same(at(20, 'FootIKR'), raw_right[20], 'other bones untouched')
holder = pin.holder(arm, foot)
assert holder.hide_get() and holder.parent == arm and holder[pin.OWNER] == arm
assert foot.constraints[-1].name == pin.CONSTRAINT

# The pin rides with the armature object, not with the world origin.
arm.location = (0, 0, 5)
same(at(16), Matrix.Translation((0, 0, 5)) @ raw[13], 'pins follow the armature object')
arm.location = (0, 0, 0)

# A second pin with a blend-out: 30-33 held, 34-35 easing, 36 released.
scene.frame_set(30)
pin.pin(bpy.context, arm, foot, 30)
pin.end(bpy.context, arm, foot, 33, blend=2)
assert pin.segments(arm, foot) == [(13, 20, 21), (30, 33, 36)], pin.segments(arm, foot)
assert pin.describe(arm, foot) == '13–20, 30–33 (+2)'
same(at(33), raw[30], 'second pin uses its own snapshot')
same(at(18), raw[13], 'first pin keeps its snapshot')
mid = at(34).translation
assert (mid - raw[30].translation).length > 1e-4 and (mid - raw[34].translation).length > 1e-4, 'blending'
same(at(36), raw[36], 'blend finishes')
for f in (22, 29):
    same(at(f), raw[f], f'gap {f} unpinned')

# Extending a pin through a gap and re-pinning inside one.
pin.end(bpy.context, arm, foot, 24)
assert pin.segments(arm, foot)[0] == (13, 24, 25), pin.segments(arm, foot)
same(at(24), raw[13], 'extended pin')
scene.frame_set(17)
pin.pin(bpy.context, arm, foot, 17)
assert [s[0] for s in pin.segments(arm, foot)] == [13, 17, 30]
same(at(16), raw[13], 'before re-pin')
same(at(17), raw[17], 're-pin snapshots the unpinned pose')
same(at(24), raw[17], 're-pin held until the end')

# Clearing the middle pin leaves the one before it ending on 16.
pin.clear(bpy.context, arm, foot, 20)
assert pin.segments(arm, foot) == [(13, 16, 17), (30, 33, 36)], pin.segments(arm, foot)
same(at(20), raw[20], 'cleared frames follow the animation')
same(at(15), raw[13], 'earlier pin intact')

# Open-ended pin holds to the end of the scene.
pin.clear(bpy.context, arm, foot, 31)
scene.frame_set(35)
pin.pin(bpy.context, arm, foot, 35)
assert pin.segments(arm, foot)[-1] == (35, None, None)
same(at(40), raw[35], 'open pin')

# Backward: End Pin Here before an open pin holds that pin's snapshot from
# there, easing in over the blend: 30-32 easing, 33-35 held at frame 35.
pin.end(bpy.context, arm, foot, 33, blend=3)
assert pin.segments(arm, foot) == [(13, 16, 17), (33, 35, 36)], pin.segments(arm, foot)
assert pin.describe(arm, foot) == '13–16, (+3) 33–35', pin.describe(arm, foot)
for f in (33, 34, 35):
    same(at(f), raw[35], f'backward pin held on {f}')
for f in (29, 36, 40):
    same(at(f), raw[f], f'outside the backward pin on {f}')
same(at(15), raw[13], 'earlier pin intact after a backward end')
mid = at(31).translation
assert (mid - raw[35].translation).length > 1e-4 and (mid - raw[31].translation).length > 1e-4, 'easing in'
assert pin.segment_at(arm, foot, 31) is None and pin.segment_at(arm, foot, 31, include_blend=True)


def rejected(frame, blend):
    try:
        pin.end(bpy.context, arm, foot, frame, blend=blend)
    except ValueError:
        return True
    return False


# A release blend may not run into the next pin's blend-in, and a blend-in
# may not run into the previous pin's release.
assert rejected(28, 2), 'blend overlapping the next pin must be rejected'
scene.frame_set(38)
pin.pin(bpy.context, arm, foot, 38)
assert rejected(37, 2), 'blend-in overlapping the previous release must be rejected'
pin.end(bpy.context, arm, foot, 37)
assert pin.segments(arm, foot)[-1] == (37, 38, 39), pin.segments(arm, foot)
same(at(37), raw[38], 'backward pin without a blend')
same(at(36), raw[36], 'adjacent release')

# Removing a bone's pins removes its constraint, keys and helpers.
pin.remove(arm, foot)
assert pin.constraint(foot) is None
assert not any('SUB Pin' in fc.data_path for fc in pin._fcurves(arm))
assert not any(o.get(pin.OWNER) == arm for o in bpy.data.objects), 'holder removed'

# Removing IK bones cleans up their pins too.
scene.frame_set(5)
pin.pin(bpy.context, arm, arm.pose.bones['FootIKR'], 5)
pin.remove_bones(arm, {'FootIKR'})
assert pin.constraint(arm.pose.bones['FootIKR']) is None
assert not any(o.get(pin.OWNER) == arm for o in bpy.data.objects)

# Operator: acts on selected pose bones.
for b in arm.pose.bones:
    # Blender 5 moved bone selection onto pose bones.
    owner = b if hasattr(b, 'select') else b.bone
    owner.select = b.name == 'FootIKR'
scene.frame_set(8)
assert bpy.ops.sub.ik_pin(action='PIN') == {'FINISHED'}
scene.frame_set(12)
assert bpy.ops.sub.ik_pin(action='END') == {'FINISHED'}
assert pin.segments(arm, arm.pose.bones['FootIKR']) == [(8, 12, 13)]
assert bpy.ops.sub.ik_pin(action='REMOVE', bone='FootIKR') == {'FINISHED'}
# Pinning a later frame and ending on an earlier one works the same way.
scene.frame_set(12)
assert bpy.ops.sub.ik_pin(action='PIN') == {'FINISHED'}
scene.frame_set(8)
assert bpy.ops.sub.ik_pin(action='END') == {'FINISHED'}
assert pin.segments(arm, arm.pose.bones['FootIKR']) == [(8, 12, 13)]
assert bpy.ops.sub.ik_pin(action='REMOVE', bone='FootIKR') == {'FINISHED'}
assert not pin.pinned_bones(arm)
# Panel buttons reuse an operator's last-used values unless they are SKIP_SAVE;
# a trash press on FootIKR once made the next Pin Here pin FootIKR. Python
# calls never reuse them, so check the flag and the selection path directly.
props = bpy.ops.sub.ik_pin.get_rna_type().properties
assert props['bone'].is_skip_save and props['action'].is_skip_save
for b in arm.pose.bones:
    owner = b if hasattr(b, 'select') else b.bone
    owner.select = b.name == 'FootIKL'
scene.frame_set(9)
assert bpy.ops.sub.ik_pin(action='PIN') == {'FINISHED'}
assert [pb.name for pb in pin.pinned_bones(arm)] == ['FootIKL'], [pb.name for pb in pin.pinned_bones(arm)]
assert bpy.ops.sub.ik_pin(action='REMOVE', bone='FootIKL') == {'FINISHED'}
# With nothing selected, End and Clear act on the pins running on this frame.
scene.frame_set(9)
assert bpy.ops.sub.ik_pin(action='PIN') == {'FINISHED'}
for b in arm.pose.bones:
    (b if hasattr(b, 'select') else b.bone).select = False
scene.frame_set(14)
assert bpy.ops.sub.ik_pin(action='END') == {'FINISHED'}
assert pin.segments(arm, arm.pose.bones['FootIKL']) == [(9, 14, 15)], pin.segments(arm, arm.pose.bones['FootIKL'])
scene.frame_set(10)
assert bpy.ops.sub.ik_pin(action='CLEAR') == {'FINISHED'}
assert not pin.pinned_bones(arm)

# Resume Pin holds exactly an earlier pin's spot again, not a new snapshot.
def control_at(f):
    scene.frame_set(f)
    bpy.context.view_layer.update()
    return arm.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones['FootIKL'].matrix.copy()


for b in arm.pose.bones:
    (b if hasattr(b, 'select') else b.bone).select = b.name == 'FootIKL'
scene.frame_set(3)
assert bpy.ops.sub.ik_pin(action='PIN') == {'FINISHED'}
scene.frame_set(6)
assert bpy.ops.sub.ik_pin(action='END') == {'FINISHED'}
scene.frame_set(20)
assert bpy.ops.sub.ik_pin(action='PIN') == {'FINISHED'}
scene.frame_set(22)
assert bpy.ops.sub.ik_pin(action='END') == {'FINISHED'}
first, second = control_at(3), control_at(20)
assert (first.translation - second.translation).length > 1e-3   # different snapshots
scene.frame_set(12)
assert bpy.ops.sub.ik_pin(action='RESUME', source=4) == {'FINISHED'}   # the 3-6 pin
scene.frame_set(14)
assert bpy.ops.sub.ik_pin(action='END') == {'FINISHED'}
scene.frame_set(30)
assert bpy.ops.sub.ik_pin(action='RESUME') == {'FINISHED'}   # latest earlier: 20-22
segs = pin.segments(arm, arm.pose.bones['FootIKL'])
assert segs == [(3, 6, 7), (12, 14, 15), (20, 22, 23), (30, None, None)], segs
meta = pin._meta(arm, arm.pose.bones['FootIKL'])['segments']
assert meta[1]['control'] == meta[0]['control'] and meta[1]['end_matrix'] == meta[0]['end_matrix']
assert meta[3]['control'] == meta[2]['control']
def refused(**kw):
    try:
        bpy.ops.sub.ik_pin(**kw)
    except RuntimeError as error:
        return 'to resume' in str(error)
    return False


for f, want in ((13, first), (31, second)):
    assert (control_at(f).translation - want.translation).length < 1e-5, f
assert refused(action='RESUME', source=9)   # no pin on 9
assert bpy.ops.sub.ik_pin(action='REMOVE', bone='FootIKL') == {'FINISHED'}
scene.frame_set(5)
assert refused(action='RESUME')   # nothing to resume
assert bpy.ops.sub.ik_pin.get_rna_type().properties['source'].is_skip_save

pin.unregister()
print('IK pin tests passed')
