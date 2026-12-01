"""Model export dialog options, default-eyelid checkbox, import deselection,
and the Smash Viewport auto-enable preference.

blender --background --factory-startup --python-exit-code 1 --python tests/test_workflow_options_blender.py
"""
from pathlib import Path
from types import SimpleNamespace
import importlib
import sys
import tempfile

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

export_model = importlib.import_module(MODULE + '.source.model.export_model')
import_model = importlib.import_module(MODULE + '.source.model.import_model')
export_anim = importlib.import_module(MODULE + '.source.anim.export_anim')
viewport = importlib.import_module(MODULE + '.source.viewport.smash_viewport')
prefs_module = importlib.import_module(MODULE + '.source.core.addon_preferences')
scene = bpy.context.scene
ssp = scene.sub_scene_properties
folder = tempfile.TemporaryDirectory()
root = Path(folder.name)

# 1. Model export dialog lists every option again (not just Convert Materials).
log = []
layout = F.StubLayout(log)
op = SimpleNamespace(layout=layout, material_count=0)
export_model.SUB_OP_model_exporter.draw(op, bpy.context)
drawn = {c[1][1] for c in log if c[0] == 'prop' and len(c[1]) > 1}
expected = {'include_numdlb', 'include_numshb', 'include_numshexb', 'include_nusktb',
            'include_numatb', 'include_nuhlpb', 'include_nutexb', 'linked_nusktb_settings',
            'optimize_mesh_weights_to_parent_bone', 'armature_position', 'apply_modifiers',
            'split_shape_keys', 'ignore_underscore_meshes', 'convert_materials', 'use_debug_timer'}
assert expected <= drawn, sorted(expected - drawn)
for name in expected:
    assert name in export_model.SUB_OP_model_exporter.__annotations__, name


# 2. The eyelid checkbox follows the first model of a freshly browsed folder.
def make_model(base, fighter, eyelid):
    model = base / 'fighter' / fighter / 'model' / 'body' / 'c00'
    model.mkdir(parents=True)
    for suffix in import_model.REQUIRED_MODEL_SUFFIXES:
        (model / f'model{suffix}').write_bytes(b'')
    if eyelid:
        motion = base / 'fighter' / fighter / 'motion' / 'body' / 'c00'
        motion.mkdir(parents=True)
        (motion / 'a00defaulteyelid.nuanmb').write_bytes(b'')
    return model


with_eyelid = make_model(root / 'with', 'mario', True)
without = make_model(root / 'without', 'luigi', False)
ssp.auto_import_default_eyelid = False
assert import_model.populate_individual_model(ssp, str(with_eyelid)) == 1
assert ssp.model_import_models_index == 0
assert ssp.auto_import_default_eyelid, 'checked without clicking the model'
assert import_model.populate_individual_model(ssp, str(without)) == 1
assert not ssp.auto_import_default_eyelid, 'cleared for a model without the eyelid'
assert import_model.populate_mods_directory_models(ssp, str(root / 'with')) >= 1
assert ssp.auto_import_default_eyelid, 'mods directory: first entry has the eyelid'

# 3. Import Selected deselects what imported; failures stay selected.
source, _, _ = F.build_armature('Source', with_sap=False)
anim_dir = root / 'anims'
anim_dir.mkdir()
for name in ('a00wait1', 'a00wait2'):
    export_anim.export_model_anim_fast(bpy.context, F.reporter(), source, str(anim_dir / f'{name}.nuanmb'),
                                       True, False, False, 1, 10)
target, _, _ = F.build_armature('Target', with_sap=False)
for other in bpy.context.view_layer.objects:
    other.select_set(other == target)
bpy.context.view_layer.objects.active = target
ssp.animation_import_files.clear()
entries = [('a00wait1', anim_dir / 'a00wait1.nuanmb', True), ('a00wait2', anim_dir / 'a00wait2.nuanmb', False),
           ('missing', anim_dir / 'missing.nuanmb', True)]
for name, path, selected in entries:
    item = ssp.animation_import_files.add()
    item.name, item.path, item.selected = name, str(path), selected
result = bpy.ops.sub.import_selected_anim()
assert result == {'FINISHED'}, result
states = {item.name: item.selected for item in ssp.animation_import_files}
assert states == {'a00wait1': False, 'a00wait2': False, 'missing': True}, states

# 4. Smash Viewport auto-enable preference (off by default).
assert prefs_module.SUB_AddonPreferences.bl_rna.properties['auto_enable_smash_viewport'].default is False
fake = SimpleNamespace(auto_enable_smash_viewport=False)
original_prefs, original_plugin = prefs_module.get_addon_preferences, viewport.native_plugin_path
prefs_module.get_addon_preferences = lambda context=None: fake
viewport.native_plugin_path = lambda: 'plugin.dll'
try:
    ssp.smash_viewport = False
    assert not viewport.auto_enable_if_requested(scene)
    assert not ssp.smash_viewport, 'off by default'
    fake.auto_enable_smash_viewport = True
    assert viewport.auto_enable_if_requested(scene)
    assert ssp.smash_viewport
    viewport.native_plugin_path = lambda: None
    ssp.smash_viewport = False
    assert not viewport.auto_enable_if_requested(scene), 'no plugin: leave it off'
finally:
    prefs_module.get_addon_preferences, viewport.native_plugin_path = original_prefs, original_plugin
    ssp.smash_viewport = False
print('workflow options: OK')
