from pathlib import Path

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))

rig = bpy.data.objects.new('Cleanup Rig', bpy.data.armatures.new('Cleanup Rig'))
bpy.context.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
for name in ('Standard', 'H_Exo_Paired', 'H_Exo_Unused', 'H_Exo_Orphan'):
    bone = rig.data.edit_bones.new(name)
    bone.tail.y = 1
rig.data.edit_bones['H_Exo_Unused'].parent = rig.data.edit_bones['H_Exo_Paired']
bpy.ops.object.mode_set(mode='OBJECT')
constraint = rig.data.sub_helper_bone_data.orient_constraints.add()
constraint.source_bone_name = 'Standard'
constraint.target_bone_name = 'H_Exo_Paired'


def mesh(name: str, parent: bpy.types.Object | None) -> bpy.types.Object:
    data = bpy.data.meshes.new(name)
    data.from_pydata([(0, 0, 0), (1, 0, 0)], [], [])
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    obj.parent = parent
    modifier = obj.modifiers.new('Armature', 'ARMATURE')
    modifier.object = rig
    obj.vertex_groups.new(name='H_Exo_Unused').add([0, 1], 0.75, 'REPLACE')
    obj.vertex_groups.new(name='H_Exo_Paired').add([0], 0.25, 'REPLACE')
    obj.vertex_groups.new(name='H_Exo_Orphan').add([1], 0.25, 'REPLACE')
    return obj


direct = mesh('A Direct', rig)
unparented = mesh('B Modifier Only', None)
container = bpy.data.objects.new('Container', None)
bpy.context.collection.objects.link(container)
container.parent = rig
nested = mesh('C Nested', container)
linked = direct.copy()
linked.name = 'D Linked'
bpy.context.collection.objects.link(linked)
assert linked.data == direct.data
# An unrelated linked user must retain its original group indices and weights.
unrelated = direct.copy()
unrelated.name = 'E Unrelated'
unrelated.parent = None
unrelated.modifiers.clear()
bpy.context.collection.objects.link(unrelated)

assert bpy.ops.sub.cleanup_unused_exo_bones() == {'FINISHED'}
assert 'H_Exo_Unused' not in rig.data.bones
assert 'H_Exo_Orphan' in rig.data.bones
for obj in (direct, unparented, nested, linked):
    assert 'H_Exo_Unused' not in obj.vertex_groups, obj.name
    target = obj.vertex_groups['H_Exo_Paired']
    assert abs(target.weight(0) - 1.0) < 1e-6, obj.name
    assert abs(target.weight(1) - 0.75) < 1e-6, obj.name
    assert abs(obj.vertex_groups['H_Exo_Orphan'].weight(1) - 0.25) < 1e-6
assert abs(unrelated.vertex_groups['H_Exo_Unused'].weight(0) - 0.75) < 1e-6
assert abs(unrelated.vertex_groups['H_Exo_Paired'].weight(0) - 0.25) < 1e-6
print('EXO CLEANUP WEIGHT PRESERVATION PASSED (4 bound meshes, unrelated linked user, orphan guard)')
