from pathlib import Path
import importlib
from math import radians

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
rolls = importlib.import_module(MODULE + '.source.model.tools.armature_rolls')
assert len(rolls.REFERENCE_ROLLS) == 34
rig = bpy.data.objects.new('Roll test', bpy.data.armatures.new('Roll test'))
bpy.context.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
null = rig.data.collections.new('Null Swing Bones')
swing = rig.data.collections.new('Swing Bones')
finger_names = tuple(f"Finger{side}{digit}{segment}" for side in "LR" for digit in "1234" for segment in "0123456789")
limb_rolls = (("ArmL", 180), ("ArmR", 0), ("ShoulderL", 180), ("ShoulderR", 0),
              ("LegL", 90), ("LegR", 90), ("KneeL", 90), ("KneeR", 90))
for name in ('ClavicleC', 'ClavicleL', 'FingerL51', 'S_Custom', 'NullCustom', 'Unknown', 'CollectionOnly') + finger_names + tuple(name for name, _ in limb_rolls):
    bone = rig.data.edit_bones.new(name)
    bone.head = (0, 0, 0)
    bone.tail = (0, 0, 1)
    bone.roll = 0.25
null.assign(rig.data.edit_bones['NullCustom'])
swing.assign(rig.data.edit_bones['CollectionOnly'])
for mode in ('EDIT', 'OBJECT', 'POSE'):
    bpy.ops.object.mode_set(mode=mode)
    assert bpy.ops.sub.set_armature_rolls() == {'FINISHED'}
    assert rig.mode == mode
    assert rolls.pending_bones(rig.data) == ['CollectionOnly', 'FingerL51', 'Unknown']
    bpy.ops.object.mode_set(mode='EDIT')
    for name, expected in (('ClavicleC', 90), ('ClavicleL', -180), ('S_Custom', -90), ('NullCustom', -90)) + limb_rolls:
        bone = rig.data.edit_bones[name]
        assert abs(bone.roll - radians(expected)) < 1e-5, (name, bone.roll)
        assert tuple(bone.head) == (0, 0, 0) and tuple(bone.tail) == (0, 0, 1)
    assert abs(rig.data.edit_bones['Unknown'].roll - 0.25) < 1e-6
    for name in finger_names:
        assert abs(rig.data.edit_bones[name].roll - radians(-90)) < 1e-6, name
    assert abs(rig.data.edit_bones['FingerL51'].roll - 0.25) < 1e-6

assert bpy.ops.sub.set_unmatched_rolls() == {'FINISHED'}
assert not rolls.pending_bones(rig.data)
for name in ('FingerL51', 'Unknown', 'CollectionOnly'):
    assert abs(rig.data.edit_bones[name].roll - radians(-90)) < 1e-6
assert abs(rig.data.edit_bones['ClavicleC'].roll - radians(90)) < 1e-6
compat = importlib.import_module(MODULE + '.source.core.blender_compat')
assert not bpy.context.scene.sub_scene_properties.armature_roll_selected_only
bpy.context.scene.sub_scene_properties.armature_roll_selected_only = True
for mode in ('EDIT', 'POSE'):
    bpy.ops.object.mode_set(mode='EDIT')
    for bone in rig.data.edit_bones:
        bone.roll = 0.25
        bone.select = bone.select_head = bone.select_tail = False
    if mode == 'EDIT':
        for name in ('ArmL', 'Unknown'):
            bone = rig.data.edit_bones[name]
            bone.select = bone.select_head = bone.select_tail = True
    else:
        bpy.ops.object.mode_set(mode='POSE')
        for bone in rig.pose.bones:
            compat.set_pose_bone_select(bone, bone.name in {'ArmL', 'Unknown'})
    assert bpy.ops.sub.set_armature_rolls() == {'FINISHED'}
    assert rig.mode == mode
    assert rolls.pending_bones(rig.data) == ['Unknown']
    assert bpy.ops.sub.set_unmatched_rolls() == {'FINISHED'}
    assert rig.mode == mode
    bpy.ops.object.mode_set(mode='EDIT')
    for bone in rig.data.edit_bones:
        expected = radians(180) if bone.name == 'ArmL' else radians(-90) if bone.name == 'Unknown' else 0.25
        assert abs(bone.roll - expected) < 1e-6, (mode, bone.name, bone.roll)
        bone.select = bone.select_head = bone.select_tail = False
    if mode == 'POSE':
        bpy.ops.object.mode_set(mode='POSE')
        for bone in rig.pose.bones:
            compat.set_pose_bone_select(bone, False)
    assert bpy.ops.sub.set_armature_rolls() == {'FINISHED'}
    assert rig.mode == mode
    bpy.ops.object.mode_set(mode='EDIT')
    assert abs(rig.data.edit_bones['ArmR'].roll - 0.25) < 1e-6
    assert abs(rig.data.edit_bones['ArmL'].roll - radians(180)) < 1e-6
print('SELECTED-ONLY ROLLS PASSED: Edit/Pose, fallback, unselected and empty selection')
# In OBJECT mode, armature_roll_selected_only must not filter by hidden stale bone selection,
# and clear_unmatched_rolls must dismiss pending_bones without altering rolls.
bpy.ops.object.mode_set(mode='EDIT')
for bone in rig.data.edit_bones:
    bone.roll = 0.25
    bone.select = bone.select_head = bone.select_tail = False
bpy.ops.object.mode_set(mode='OBJECT')
assert bpy.context.scene.sub_scene_properties.armature_roll_selected_only is True
assert bpy.ops.sub.set_armature_rolls() == {'FINISHED'}
assert rolls.pending_bones(rig.data) == ['CollectionOnly', 'FingerL51', 'Unknown']
assert bpy.ops.sub.clear_unmatched_rolls.poll()
assert bpy.ops.sub.clear_unmatched_rolls() == {'FINISHED'}
assert not rolls.pending_bones(rig.data)
bpy.ops.object.mode_set(mode='EDIT')
assert abs(rig.data.edit_bones['ArmR'].roll - radians(0)) < 1e-6
assert abs(rig.data.edit_bones['Unknown'].roll - 0.25) < 1e-6
bpy.ops.object.mode_set(mode='OBJECT')
linked = bpy.data.objects.new('Linked rig', rig.data)
bpy.context.collection.objects.link(linked)
bpy.context.view_layer.update()
assert not bpy.ops.sub.set_armature_rolls.poll()
print('ARMATURE ROLLS: consensus, prefixes, null collection, fallback, modes, geometry and shared-data guard passed')
addon_utils.disable(MODULE, default_set=False)
