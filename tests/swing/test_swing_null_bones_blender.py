"""Add terminal swing endpoints through the registered operator in Edit and Pose Mode."""
from pathlib import Path
from unittest.mock import patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
swing = importlib.import_module(MODULE + '.source.swing.operators')
compat = importlib.import_module(MODULE + '.source.core.blender_compat')

armature = bpy.data.armatures.new('Swing endpoints')
obj = bpy.data.objects.new(armature.name, armature)
bpy.context.collection.objects.link(obj)
bpy.ops.object.select_all(action='DESELECT')
obj.select_set(True)
bpy.context.view_layer.objects.active = obj
bpy.ops.object.mode_set(mode='EDIT')
bones = armature.edit_bones
for index, name in enumerate(('S_Hair1', 'S_Hair2', 'S_Ribbon', 'S_Cuff', 'S_Chain', 'S_Clash', 'S_Clash_null', 'Hip')):
    bone = bones.new(name)
    bone.head = (index, 0, 0)
    bone.tail = (index + .3, 1, 1)
    bone.roll = .4 + index * .15
bones['S_Cuff'].parent = bones['S_Chain']
bones['S_Hair2'].parent = bones['S_Hair1']
bpy.ops.armature.select_all(action='DESELECT')
for name in ('S_Hair1', 'S_Hair2', 'S_Ribbon', 'S_Chain', 'S_Clash', 'S_Clash_null', 'Hip'):
    bones[name].select = True
bones.active = bones['S_Hair2']

assert bpy.ops.sub.add_null_swing_bones() == {'FINISHED'}
assert bpy.context.mode == 'EDIT_ARMATURE'
assert set(bones.keys()) == {'S_Hair1', 'S_Hair2', 'S_Hair2_null', 'S_Ribbon', 'S_Ribbon_null',
                             'S_Cuff', 'S_Chain', 'S_Clash', 'S_Clash_null', 'Hip'}
for name in ('S_Hair2', 'S_Ribbon'):
    parent, child = bones[name], bones[name + '_null']
    assert child.parent == parent and child.use_connect and not child.use_deform
    assert (child.head - parent.tail).length < 1e-6
    assert ((child.tail - child.head) - (parent.tail - parent.head)).length < 1e-6
    assert abs(child.roll - parent.roll) < 1e-6
    assert parent.select
assert bones.active.name == 'S_Hair2'
assert bpy.ops.sub.add_null_swing_bones() == {'CANCELLED'}

bpy.ops.object.mode_set(mode='POSE')
for pose_bone in obj.pose.bones:
    compat.set_pose_bone_select(pose_bone, pose_bone.name in {'S_Cuff', 'S_Hair2'})
assert bpy.ops.sub.add_null_swing_bones() == {'FINISHED'}
assert bpy.context.mode == 'POSE'
assert compat.is_pose_bone_selected(obj.pose.bones['S_Cuff'])
for name in ('S_Cuff_null', 'S_Hair2_null', 'S_Ribbon_null'):
    child = armature.bones[name]
    assert child.parent.name == name.removesuffix('_null')
    assert {'Swing Bones', 'Null Swing Bones'} <= {collection.name for collection in child.collections}
    assert child.color.palette == 'THEME10'
    assert child.sub_swing_blender_bone_data.swing_bone_chain_index == -1

with patch.object(labels, 'add_hash_label'), patch.object(swing, 'save_swing_bone_chain_hashes'):
    assert bpy.ops.sub.swing_bone_chain_add(start_bone_name='S_Hair1', end_bone_name='S_Hair2') == {'FINISHED'}
chain = armature.sub_swing_data.swing_bone_chains[0]
assert [bone.name for bone in chain.swing_bones] == ['S_Hair1', 'S_Hair2']
assert armature.bones['S_Hair2_null'].sub_swing_blender_bone_data.swing_bone_chain_index == -1
print('NULL SWING ENDPOINTS, GEOMETRY, CLASSIFICATION AND CHAIN SETUP PASSED')
