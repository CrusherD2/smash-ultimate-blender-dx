from pathlib import Path
from types import SimpleNamespace

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
export = importlib.import_module(MODULE + '.source.anim.export_anim')
ik = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
bpy.ops.object.armature_add()
obj = bpy.context.object
bpy.ops.object.mode_set(mode='EDIT')
obj.data.edit_bones[0].name = 'LegL'
for name in ('FootIKL', ik.PREFIX + 'LegL', ik.POSE_PREFIX + 'LegL', ik.OFFSET_PREFIX + 'LegL'):
    bone = obj.data.edit_bones.new(name)
    bone.head, bone.tail = (0, 0, 0), (0, 1, 0)
bpy.ops.object.mode_set(mode='POSE')
owner = obj.pose.bones['FootIKL']
for bone in obj.pose.bones:
    if bone.name.startswith(ik.PREFIX):
        bone.bone[ik.STORE_KEY] = owner.name
        for _attr, size, prop in ik.stored_channels(bone):
            owner[prop] = [0.0] * size
            owner.keyframe_insert('["' + prop + '"]', frame=1)
owner[ik.POLE_ANGLE_PROP] = 0.0
owner.keyframe_insert('["' + ik.POLE_ANGLE_PROP + '"]', frame=1)
owner['unsupported_user_property'] = 1.0
owner.keyframe_insert('["unsupported_user_property"]', frame=1)
obj.pose.bones['LegL'].location.x = 0.5
obj.pose.bones['LegL'].keyframe_insert('location', frame=1)
action = obj.animation_data.action
before = [(fc.data_path, fc.array_index) for fc in curves.get_all_action_fcurves(action)]
reports = []
def report(*args, **kwargs):
    reports.append(kwargs.get('message', args[-1] if args else ''))
with tempfile.TemporaryDirectory() as folder:
    path = str(Path(folder) / 'ik.nuanmb')
    export.export_model_anim_fast(bpy.context, SimpleNamespace(report=report), obj,
                                 path, True, False, False, 1, 1)
    data = export.ssbh_data_py.anim_data.read_anim(path)
    nodes = [node for group in data.groups for node in group.nodes if node.name == 'LegL']
    assert nodes and abs(nodes[0].tracks[0].values[0].translation[0] - 0.5) < 1e-5
assert not any('_IK ' in message for message in reports), reports
assert any('unsupported_user_property' in message for message in reports), reports
assert obj.animation_data.action == action
assert before == [(fc.data_path, fc.array_index) for fc in curves.get_all_action_fcurves(action)]
print('IK STORED CHANNEL EXPORT PASSED')
