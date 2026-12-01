"""Run in factory background Blender with --python-exit-code 1."""
from pathlib import Path
import importlib
import tempfile
from types import SimpleNamespace

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
channels = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')
model = importlib.import_module(MODULE + '.source.model.import_model')
progress = importlib.import_module(MODULE + '.source.core.export_progress')

with tempfile.TemporaryDirectory() as folder:
    root = Path(folder)
    costume = root / 'fighter/test/model/body/c03'
    shared = root / 'fighter/test/motion/body/c00/a00defaulteyelid.nuanmb'
    specific = shared.parent.parent / 'c03' / shared.name
    assert model.find_default_eyelid(costume) is None
    shared.parent.mkdir(parents=True)
    shared.touch()
    assert model.find_default_eyelid(costume) == shared
    specific.parent.mkdir()
    specific.touch()
    assert model.find_default_eyelid(costume) == specific
    assert model.find_default_eyelid(root / 'fighter/other/model/body/c03') is None

    # The importer toggle follows whichever model the list has selected.
    ssp = bpy.context.scene.sub_scene_properties
    ssp.model_import_models.clear()
    ssp.auto_import_default_eyelid = False
    has_eyelid = ssp.model_import_models.add()
    has_eyelid.name, has_eyelid.path = 'c03', str(costume)
    assert model.sync_auto_import_default_eyelid(ssp) is True
    assert ssp.auto_import_default_eyelid is True
    no_eyelid = ssp.model_import_models.add()
    no_eyelid.name = 'other'
    no_eyelid.path = str(root / 'fighter/other/model/body/c03')
    ssp.model_import_models_index = 1
    assert ssp.auto_import_default_eyelid is False
    ssp.model_import_models_index = 0
    assert ssp.auto_import_default_eyelid is True
    ssp.model_import_models.clear()
    ssp.model_import_models_index = 0

    # Browsing to a folder must turn the toggle on without clicking the list first.
    costume.mkdir(parents=True)
    for suffix in ('.numdlb', '.nusktb', '.numshb', '.numatb'):
        (costume / ('model' + suffix)).touch()
    for selector in (bpy.ops.sub.ssbh_model_folder_selector, bpy.ops.sub.ssbh_individual_model_selector):
        folder_to_pick = root if selector == bpy.ops.sub.ssbh_model_folder_selector else costume
        ssp.auto_import_default_eyelid = False
        assert selector('EXEC_DEFAULT', directory=str(folder_to_pick)) == {'FINISHED'}
        assert ssp.auto_import_default_eyelid is True, selector
    specific.unlink()
    shared.unlink()
    ssp.auto_import_default_eyelid = True
    assert bpy.ops.sub.ssbh_model_folder_selector('EXEC_DEFAULT', directory=str(root)) == {'FINISHED'}
    assert ssp.auto_import_default_eyelid is False
    ssp.model_import_models.clear()
    ssp.model_import_models_index = 0
    ssp.model_import_folder_path = ssp.last_model_folder = ''

calls = []
context = SimpleNamespace(window_manager=SimpleNamespace(
    progress_begin=lambda *args: calls.append('begin'),
    progress_end=lambda: calls.append('end')))
try:
    with progress.ExportProgress(context):
        with progress.ExportProgress(context):
            raise ValueError('test cleanup')
except ValueError:
    pass
assert calls == ['begin', 'end'] and not importlib.import_module(MODULE + '.source.core.progress')._stack

bpy.ops.object.armature_add()
obj = bpy.context.object
bpy.ops.object.mode_set(mode='EDIT')
bones = obj.data.edit_bones
bones.remove(bones[0])
parent = None
names = ('LegL', 'UpperOffsetL', 'KneeL', 'LowerOffsetL', 'FootL')
points = [(0, 0, 4), (0, -.2, 3), (0, -.4, 2), (0, -.2, 1), (0, 0, 0), (0, 1, 0)]
for i, name in enumerate(names):
    bone = bones.new(name)
    bone.head, bone.tail = points[i], points[i+1]
    bone.parent = parent
    bone.use_connect = parent is not None
    parent = bone
bpy.ops.object.mode_set(mode='OBJECT')
assert channels.create_controls(bpy.context, obj, 'LEGS') == 1
con = channels.solve_bone(obj, ('LegL', 'KneeL', 'FootL')).constraints['SUB IK Solve']
assert con.chain_count == 4
assert (obj.pose.bones[channels.PREFIX + 'FootL'].matrix.translation - obj.pose.bones['FootIKL'].matrix.translation).length < .02
assert con.id_data == obj
for name in names:
    solver = obj.pose.bones[channels.PREFIX + name]
    assert obj.pose.bones[name].constraints.get(channels.OUTPUT)
assert obj.data.bones['KneeL'].parent.name == 'UpperOffsetL'
control = obj.pose.bones['FootIKL']
control.location.x += .3
control.location.y += .5
obj.update_tag()
bpy.context.view_layer.update()
end = obj.pose.bones[channels.PREFIX + 'FootL']
assert (end.matrix.translation - control.matrix.translation).length < .02, (tuple(end.matrix.translation), tuple(control.matrix.translation))
channels.create_controls(bpy.context, obj, 'LEGS')
assert sum(c.name.startswith(channels.OUTPUT) for c in obj.pose.bones['KneeL'].constraints) == 1
print('EXPORT / EYELID / INTERMEDIATE IK TESTS PASSED')
