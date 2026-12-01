from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
from types import SimpleNamespace
export = importlib.import_module(MODULE + '.source.anim.export_anim')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
ssbh = export.ssbh_data_py
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.object.armature_add()
obj = bpy.context.object
bpy.ops.object.mode_set(mode='EDIT')
obj.data.edit_bones.remove(obj.data.edit_bones[0])
kept = {'Hip', 'Waist', 'Bust', 'Neck', 'Head', 'ClavicleL', 'ShoulderR', 'ArmL', 'HandR', 'LegL', 'KneeR', 'FootL', 'ToeL', 'ToeR'}
removed = {'Trans', 'Rot', 'Throw', 'ThrowN', 'LegC', 'ClavicleC', 'ClavCL', 'FingerL11', 'Hair', 'ArmLHelper'}
for name in sorted(kept | removed):
    b = obj.data.edit_bones.new(name)
    b.head = (0, 0, 0)
    b.tail = (0, 1, 0)
bpy.ops.object.mode_set(mode='POSE')
for pb in obj.pose.bones:
    for frame in (1, 3):
        pb.location = (frame * .1, 0, 0)
        pb.keyframe_insert('location', frame=frame)
        pb.keyframe_insert('rotation_quaternion', frame=frame)
        pb.keyframe_insert('scale', frame=frame)
action = obj.animation_data.action
def snapshot():
    return [(fc.data_path, fc.array_index, [tuple(k.co) for k in fc.keyframe_points])
            for fc in curves.get_all_action_fcurves(action)]
before = snapshot()
ssp = bpy.context.scene.sub_scene_properties
assert bpy.ops.sub.apply_override_preset_thrown() == {'FINISHED'}
assert {i.name for i in ssp.anim_override_bone_list} == kept
assert ssp.anim_export_keep_list_only
op = SimpleNamespace(report=lambda *args, **kwargs: None)
with tempfile.TemporaryDirectory() as folder:
    def run(names, stem):
        path = str(Path(folder) / (stem + '.nuanmb'))
        export.export_model_anim_fast(bpy.context, op, obj, path, True, False, False, 1, 3,
                                     transform_keep_bone_names=names, strip_translation=names is not None)
        data = ssbh.anim_data.read_anim(path)
        return {n.name: n for g in data.groups if g.group_type == ssbh.anim_data.GroupType.Transform for n in g.nodes}
    full = run(None, 'full')
    filtered = run([i.name for i in ssp.anim_override_bone_list], 'thrown')
    assert set(full) == kept | removed
    assert set(filtered) == kept
    for name, node in filtered.items():
        assert len(node.tracks[0].values) == 3
        for a, b in zip(node.tracks[0].values, full[name].tracks[0].values):
            assert list(a.translation) == [0.0, 0.0, 0.0]
            assert node.tracks[0].transform_flags.override_translation
            assert list(a.rotation) == list(b.rotation)
            assert list(a.scale) == list(b.scale)
    assert run([], 'empty') == {}
    # Exercise the actual UI export path, with rig baking and paired raw output.
    rig = importlib.import_module(MODULE + '.source.rig.create_animation_rig')
    obj.data[rig.ARMATURE_FLAG] = True
    ssp.anim_include_raw_animation = True
    bpy.context.scene.sub_doctor.run_before_export = False
    operator = SimpleNamespace(filepath=str(Path(folder) / 'paired.nuanmb'),
        include_transform_track=True, include_material_track=False, include_visibility_track=False,
        first_blender_frame=1, last_blender_frame=3, transform_compensate_scale=False,
        transform_override_translation=False, transform_override_rotation=False,
        transform_override_scale=False, transform_override_compensate_scale=False,
        report=lambda *args, **kwargs: None)
    list(export.SUB_OP_anim_export.export_steps(operator, bpy.context))
    assert snapshot() == before
    ssp.action_export_list.clear()
    item = ssp.action_export_list.add()
    item.name = 'batch_thrown'
    item.action = action
    item.export = True
    operator.directory = folder
    operator.use_auto_range = False
    bpy.context.scene.frame_end = 3
    list(export.SUB_OP_batch_export_anim.export_steps(operator, bpy.context))
    batch = ssbh.anim_data.read_anim(str(Path(folder) / 'batch_thrown.nuanmb'))
    batch_nodes = [n for g in batch.groups if g.group_type == ssbh.anim_data.GroupType.Transform for n in g.nodes]
    assert {n.name for n in batch_nodes} == kept
    assert all(n.tracks[0].transform_flags.override_translation for n in batch_nodes)
    assert all(list(v.translation) == [0, 0, 0] for n in batch_nodes for v in n.tracks[0].values)
    assert snapshot() == before
    result = ssbh.anim_data.read_anim(operator.filepath)
    nodes = [n for g in result.groups if g.group_type == ssbh.anim_data.GroupType.Transform for n in g.nodes]
    assert {n.name for n in nodes} == kept
    assert all(n.tracks[0].transform_flags.override_translation for n in nodes)
    assert all(list(v.translation) == [0, 0, 0] for n in nodes for v in n.tracks[0].values)
    import json
    rawpath = str(Path(folder) / 'paired.rawanim')
    payload = json.loads(Path(rawpath).read_text())
    assert {fc['bone'] for fc in payload['fcurves']} == kept
    assert all(fc['property'] != 'location' for fc in payload['fcurves'])
    importer = importlib.import_module(MODULE + '.source.anim.import_anim')
    importer.import_model_anim(bpy.context, operator.filepath, True, False, False, 1, obj)
    assert not obj.animation_data.action.get('sub_rig_import_matched')
    imported = curves.get_all_action_fcurves(obj.animation_data.action)
    assert {fc.data_path.split('"')[1] for fc in imported} == kept
    assert not any(fc.data_path.endswith('.location') for fc in imported)
    raw = importlib.import_module(MODULE + '.source.anim.raw_anim')
    assert raw.import_raw_animation(bpy.context, obj, rawpath)
    imported = curves.get_all_action_fcurves(obj.animation_data.action)
    assert {fc.data_path.split('"')[1] for fc in imported} == kept
    assert not any(fc.data_path.endswith('.location') for fc in imported)

assert snapshot() == before
ssp.anim_override_bone_list.clear()
export.ensure_override_bone_list_populated(bpy.context)
assert len(ssp.anim_override_bone_list) == 0
print('Thrown export keep-list checks passed')
