from pathlib import Path
fixture=Path(__file__).with_name('test_export_scope_custom_mirror_blender.py')
exec(compile(fixture.read_text(encoding='utf-8').split("for frame in (1,5,9):")[0],str(fixture),'exec'))
import json
idle=importlib.import_module(MODULE+'.source.anim.tools.idle_pose_library')
bpy.ops.object.mode_set(mode='EDIT')
for name in ('LegCL','LegCR','ClavicleCL','ClavicleCR','LegC','ClavicleC'):
    b=obj.data.edit_bones.new(name)
    b.head=(0,0,1)
    b.tail=(0,0,2)
bpy.ops.object.mode_set(mode='POSE')
scene=bpy.context.scene
scene.frame_set(1)
pose={n:{'translation':[.3,.7,.2],'rotation':[0,0,0,1],'scale':[1,1,1]} for n in obj.pose.bones.keys()}
# LegC / ClavicleC are skipped unconditionally: the engine rejects keys there.
assert all(idle.is_engine_fixed_bone(n) for n in ('LegC', 'ClavicleC', 'LegCL', 'ClavicleCR'))
assert not idle.is_engine_fixed_bone('LegL')
result,message=idle.apply_pose_with_options(bpy.context,json.dumps(pose))
assert result=={'FINISHED'},message
curves=importlib.import_module(MODULE+'.source.anim.fcurve_compat')
action=obj.animation_data.action
assert not any('LegC' in fc.data_path or 'ClavicleC' in fc.data_path for fc in curves.get_all_action_fcurves(action))
# A deliberately stale imported cache must never replace a changed idle pose:
# the mirror works from the live keys.
flip.store_smash_pose_cache(action, {'1': {'Trans': {'translation':[99,99,99], 'rotation':[0,0,0,1], 'scale':[1,1,1]}}})
custom=importlib.import_module(MODULE+'.source.anim.tools.mirror_custom_bones')
scene.frame_set(1)
bpy.context.view_layer.update()
wanted=custom.mirrored_basis(obj,'Trans','Trans',obj.pose.bones['Trans'].matrix_basis.copy())
scene.frame_set(2)
scene.frame_set(1)
assert mirror.apply_mirror_to_action(bpy.context,obj,action,'Y',only_active_frame=True,include_fingers=True)
bpy.context.view_layer.update()
actual=obj.pose.bones['Trans'].matrix_basis
assert max(abs(actual[i][j]-wanted[i][j]) for i in range(4) for j in range(4))<1e-5
# There is no opt-out any more: re-applying still leaves the fixed bones alone.
assert not hasattr(ssp,'idle_pose_exclude_fixed_bones')
result,message=idle.apply_pose_with_options(bpy.context,json.dumps(pose))
assert result=={'FINISHED'},message
assert not any('LegC' in fc.data_path or 'ClavicleC' in fc.data_path
               for fc in curves.get_all_action_fcurves(action))
print('LIVE EDIT MIRROR AND IDLE FIXED-BONE EXCLUSION PASSED')

# Mirrored library imports swap and reflect asymmetric finger poses.
bpy.ops.object.mode_set(mode='EDIT')
for name in ('FingerL11', 'FingerR11'):
    bone = obj.data.edit_bones.new(name)
    bone.head, bone.tail = (0, 0, 1), (0, 0, 2)
bpy.ops.object.mode_set(mode='POSE')
finger_pose = {
    'FingerL11': {'translation': [.2, .4, .7], 'rotation': [.2, 0, 0, .9797959], 'scale': [1, 1, 1]},
    'FingerR11': {'translation': [.8, .3, -.1], 'rotation': [0, .3, 0, .9539392], 'scale': [1, 1, 1]},
}
expected = {}
for name, data in flip.mirror_smash_pose_data(finger_pose).items():
    bone = obj.pose.bones[name]
    bone.rotation_mode = 'QUATERNION'
    flip.apply_smash_node_to_bone(bone, data)
    bpy.context.view_layer.update()
    expected[name] = bone.matrix.copy()
result, message = idle.apply_pose_with_options(bpy.context, json.dumps(finger_pose), mirrored=True)
assert result == {'FINISHED'}, message
for name, wanted in expected.items():
    actual = obj.pose.bones[name].matrix
    assert max(abs(actual[i][j] - wanted[i][j]) for i in range(4) for j in range(4)) < 1e-5, name
print('IDLE MIRRORED FINGERS PASSED')
