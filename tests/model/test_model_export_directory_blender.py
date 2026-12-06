from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
export = importlib.import_module(MODULE + '.source.model.export_model')
prefs = importlib.import_module(MODULE + '.source.core.addon_preferences')
doctor = importlib.import_module(MODULE + '.source.doctor')
def operator():
    values = {name: prop.keywords.get('default', False)
              for name, prop in export.SUB_OP_model_exporter.__annotations__.items()}
    return SimpleNamespace(**values)


ssp = bpy.context.scene.sub_scene_properties
assert ssp.last_model_export_dir == ''
context = SimpleNamespace(scene=bpy.context.scene,
                          window_manager=SimpleNamespace(fileselect_add=lambda op: None))
with patch.object(prefs, 'model_export_folder', return_value='/configured/'), \
     patch.object(doctor, 'material_conversion_candidates', return_value=[]):
    op = operator()
    assert export.SUB_OP_model_exporter.invoke(op, context, None) == {'RUNNING_MODAL'}
    assert Path(op.directory) == Path('/configured/')
    op.directory = '/chosen/model/'
    with patch.object(doctor, 'preflight', return_value=True), \
         patch.object(export, 'export_model') as write:
        assert export.SUB_OP_model_exporter.execute(op, context) == {'FINISHED'}
        write.assert_called_once()
    assert ssp.last_model_export_dir == '/chosen/model/'
    reopened = operator()
    export.SUB_OP_model_exporter.invoke(reopened, context, None)
    assert Path(reopened.directory) == Path('/chosen/model/')
    reopened.directory = '/cancelled/'
    with patch.object(doctor, 'preflight', return_value=False):
        assert export.SUB_OP_model_exporter.execute(reopened, context) == {'CANCELLED'}
    assert ssp.last_model_export_dir == '/chosen/model/'
    with patch.object(doctor, 'preflight', return_value=True), \
         patch.object(export, 'export_model', side_effect=RuntimeError('export failed')):
        try:
            export.SUB_OP_model_exporter.execute(reopened, context)
        except RuntimeError:
            pass
        else:
            raise AssertionError('Expected export failure')
    assert ssp.last_model_export_dir == '/chosen/model/'
    # Explicit per-model configured path must take priority over scene-global last_model_export_dir.
    with patch.object(prefs, 'configured_model_export_folder', return_value='/per_model_override/'):
        per_model_op = operator()
        export.SUB_OP_model_exporter.invoke(per_model_op, context, None)
        assert Path(per_model_op.directory) == Path('/per_model_override/')
print('MODEL EXPORT DIRECTORY PASSED: initial default, remembered folder, per-model override, cancelled and failed exports')
