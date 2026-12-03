from pathlib import Path

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
core = importlib.import_module(MODULE + '.source.doctor.core')
rig = importlib.import_module(MODULE + '.source.rig.create_animation_rig')
bpy.ops.object.armature_add()
obj = bpy.context.object
obj.data[rig.ARMATURE_FLAG] = True
bpy.ops.object.mode_set(mode='EDIT')
obj.data.edit_bones[0].name = 'LegL'
helper = obj.data.edit_bones.new('BL_SUB_IK_FootL')
helper.head, helper.tail = (0, 0, 0), (0, 1, 0)
bpy.ops.object.mode_set(mode='OBJECT')
obj.data.bones['BL_SUB_IK_FootL'].inherit_scale = 'NONE'
obj.data.bones['BL_SUB_IK_FootL'].use_inherit_rotation = False
ids = {'armature.ik_bones', 'bone_scale_compensation'}
results = core.run_checks(bpy.context, ('ANIM',), ids)
assert not results, results
# Real exported skeleton hazards must still be reported.
obj.data.bones['LegL'].inherit_scale = 'NONE'
results = core.run_checks(bpy.context, ('ANIM',), ids)
assert len(results) == 1 and results[0].sub_target == 'LegL', results
# Model and combined scans must not assume an animation bake will run.
bpy.context.scene.sub_scene_properties.model_export_arma = obj
for scopes in (('MODEL',), ('MODEL', 'ANIM')):
    results = core.run_checks(bpy.context, scopes, ids)
    assert any(r.check_id == 'armature.ik_bones' for r in results), results
    assert any(r.sub_target == 'BL_SUB_IK_FootL' for r in results), results
assert obj.data.bones['BL_SUB_IK_FootL'].inherit_scale == 'NONE'
assert not obj.data.bones['BL_SUB_IK_FootL'].use_inherit_rotation
print('DOCTOR IK BAKE PASSED')
