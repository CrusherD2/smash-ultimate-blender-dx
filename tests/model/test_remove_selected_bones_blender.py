from pathlib import Path
import importlib

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
compat = importlib.import_module(MODULE + '.source.core.blender_compat')
for mode in ('POSE', 'EDIT'):
    rig = bpy.data.objects.new('Removal test', bpy.data.armatures.new('Removal test'))
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    for name, parent in (('Root', None), ('Child', 'Root'), ('Grandchild', 'Child'), ('Keep', 'Root')):
        bone = rig.data.edit_bones.new(name)
        bone.head = (0, 0, 0)
        bone.tail = (0, 0, 1)
        if parent:
            bone.parent = rig.data.edit_bones[parent]
        bone.select = bone.select_head = bone.select_tail = name in {'Child', 'Grandchild'}
    bpy.ops.object.mode_set(mode='OBJECT')
    mesh = bpy.data.meshes.new('Weights')
    mesh.from_pydata([(0, 0, 0)], [], [])
    obj = bpy.data.objects.new('Weights', mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new('Armature', 'ARMATURE')
    mod.object = rig
    obj.vertex_groups.new(name='Child').add([0], 0.3, 'REPLACE')
    obj.vertex_groups.new(name='Grandchild').add([0], 0.2, 'REPLACE')
    # Also add an unrelated mesh sharing mesh data to verify shared mesh isolation.
    shared_copy = obj.copy()
    shared_copy.name = 'Shared Unrelated'
    shared_copy.modifiers.clear()
    bpy.context.collection.objects.link(shared_copy)
    assert shared_copy.data == obj.data
    bpy.ops.object.mode_set(mode=mode)
    if mode == 'POSE':
        for bone in rig.pose.bones:
            compat.set_pose_bone_select(bone, bone.name in {'Child', 'Grandchild'})
    assert bpy.ops.sub.remove_selected_bones.poll()
    assert bpy.ops.sub.remove_selected_bones() == {'FINISHED'}
    assert rig.mode == mode
    bone_names = set(rig.data.edit_bones.keys()) if mode == 'EDIT' else set(rig.data.bones.keys())
    assert bone_names == {'Root', 'Keep'}, (mode, bone_names)
    assert abs(obj.vertex_groups['Root'].weight(0) - 0.5) < 1e-6
    assert 'Child' not in obj.vertex_groups and 'Grandchild' not in obj.vertex_groups
    assert shared_copy.data != obj.data
    assert abs(shared_copy.vertex_groups['Child'].weight(0) - 0.3) < 1e-6
    # Empty selection returns CANCELLED in both Pose and Edit modes.
    if mode == 'POSE':
        for bone in rig.pose.bones:
            compat.set_pose_bone_select(bone, False)
    else:
        for bone in rig.data.edit_bones:
            bone.select = bone.select_head = bone.select_tail = False
    assert bpy.ops.sub.remove_selected_bones() == {'CANCELLED'}
    bpy.ops.object.mode_set(mode='OBJECT')
    rig.select_set(False)
print('SELECTED BONE REMOVAL PASSED: Pose/Edit selection, mode restore, shared mesh isolation, empty guard')
addon_utils.disable(MODULE, default_set=False)
