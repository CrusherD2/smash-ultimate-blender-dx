from pathlib import Path
from mathutils import Vector

fixture = Path(__file__).with_name('test_unexo_steps_blender.py')
exec(compile(fixture.read_text(), str(fixture), 'exec'))

for adjust_children in (False, True):
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    rig = bpy.data.objects.new('Clavicle Test', bpy.data.armatures.new('Clavicle Test'))
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    bones = rig.data.edit_bones
    clavicle = bones.new('ClavicleC')
    clavicle.head = (0, 0, 1)
    clavicle.tail = (0, 0, 3)
    clavicle.roll = 0.3
    exo = bones.new('H_Exo_ClavicleC')
    exo.head = (0.5, 0.25, 2)
    exo.tail = (0.5, 0.25, 4)
    for name, x in (('ClavicleL', 2), ('ClavicleR', -2)):
        bone = bones.new(name)
        bone.head = (x, 0, 3)
        bone.tail = (x * 2, 0, 3)
        bone.parent = clavicle
        child = bones.new('H_Exo_' + name)
        child.head = (x, 0.25, 4)
        child.tail = (x * 2, 0.25, 4)
        child.parent = exo
    original_axis = clavicle.tail - clavicle.head
    original_roll = clavicle.roll
    bpy.ops.object.mode_set(mode='OBJECT')
    for name in ('ClavicleC', 'ClavicleL', 'ClavicleR'):
        entry = rig.data.sub_helper_bone_data.orient_constraints.add()
        entry.source_bone_name = name
        entry.target_bone_name = 'H_Exo_' + name
    rig.data['sub_unexo_step'] = 2
    assert bpy.ops.sub.align_exo_bones(adjust_children=adjust_children) == {'FINISHED'}
    clavicle = rig.data.edit_bones['ClavicleC']
    assert (clavicle.head - Vector((0.5, 0.25, 2))).length < 1e-6
    assert ((clavicle.tail - clavicle.head) - original_axis).length < 1e-6
    assert abs(clavicle.roll - original_roll) < 1e-6
    for name in ('ClavicleL', 'ClavicleR'):
        assert (rig.data.edit_bones[name].head - rig.data.edit_bones['H_Exo_' + name].head).length < 1e-6
    bpy.ops.object.mode_set(mode='OBJECT')
print('CLAVICLE C AXIS, LENGTH AND ROLL PRESERVED (2/2)')
