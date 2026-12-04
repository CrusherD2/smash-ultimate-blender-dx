"""Armature Collection Presets save and restore object viewport & render visibility."""
import importlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
presets = importlib.import_module(MODULE + '.source.ui.collection_presets')

scene = bpy.context.scene
props = scene.sub_collection_presets
props.use_object_visibility = True

bpy.ops.object.armature_add()
arma = bpy.context.object
arma.name = 'FighterRig'

body = bpy.data.objects.new('BodyMesh', bpy.data.meshes.new('BodyMesh'))
hair_alt = bpy.data.objects.new('AltHairMesh', bpy.data.meshes.new('AltHairMesh'))
prop_mesh = bpy.data.objects.new('WeaponMesh', bpy.data.meshes.new('WeaponMesh'))
for obj in (body, hair_alt, prop_mesh):
    bpy.context.collection.objects.link(obj)
    obj.parent = arma

# Hide AltHairMesh with Eye icon, hide WeaponMesh with Monitor + Camera icons, leave BodyMesh visible
body.hide_set(False)
body.hide_viewport = False
body.hide_render = False

hair_alt.hide_set(True)
hair_alt.hide_viewport = False
hair_alt.hide_render = False

prop_mesh.hide_set(False)
prop_mesh.hide_viewport = True
prop_mesh.hide_render = True

preset = presets.build_preset('VisibilityTest', arma, bpy.context)
vis_section = preset['sections'].get('object_visibility')
assert isinstance(vis_section, dict), preset['sections']
assert vis_section['BodyMesh'] == {'hide': False, 'hide_viewport': False, 'hide_render': False}
assert vis_section['AltHairMesh'] == {'hide': True, 'hide_viewport': False, 'hide_render': False}
assert vis_section['WeaponMesh'] == {'hide': False, 'hide_viewport': True, 'hide_render': True}

# Simulate reimporting the model (fresh objects, all visible by default)
for obj in (body, hair_alt, prop_mesh, arma):
    bpy.data.objects.remove(obj, do_unlink=True)

bpy.ops.object.armature_add()
arma2 = bpy.context.object
arma2.name = 'FighterRig'
body2 = bpy.data.objects.new('BodyMesh', bpy.data.meshes.new('BodyMesh2'))
hair_alt2 = bpy.data.objects.new('AltHairMesh', bpy.data.meshes.new('AltHairMesh2'))
prop_mesh2 = bpy.data.objects.new('WeaponMesh', bpy.data.meshes.new('WeaponMesh2'))
for obj in (body2, hair_alt2, prop_mesh2):
    bpy.context.collection.objects.link(obj)
    obj.parent = arma2

# 1. Auto-apply on model reimport restores viewport & render visibility
preset['model_folder'] = 'cloud'
with TemporaryDirectory() as directory:
    path = Path(directory) / 'VisibilityTest.json'
    path.write_text(json.dumps(preset), encoding='utf-8')
    with patch.object(presets, '_library_dir', return_value=directory):
        presets.auto_apply_model_preset(bpy.context, arma2, 'C:/fighter/cloud/model/body/c00', Mock())

assert body2.hide_get() is False and body2.hide_viewport is False and body2.hide_render is False
assert hair_alt2.hide_get() is True and hair_alt2.hide_viewport is False and hair_alt2.hide_render is False
assert prop_mesh2.hide_get() is False and prop_mesh2.hide_viewport is True and prop_mesh2.hide_render is True

# 2. Disabling use_object_visibility leaves visibility untouched on manual apply
hair_alt2.hide_set(False)
prop_mesh2.hide_viewport = False
props.use_object_visibility = False
report = presets.apply_preset(preset, arma2, bpy.context)
assert report['visibility_applied'] == 0
assert hair_alt2.hide_get() is False and prop_mesh2.hide_viewport is False

# 3. Re-enabling use_object_visibility applies visibility and updates report
props.use_object_visibility = True
report = presets.apply_preset(preset, arma2, bpy.context)
assert report['visibility_applied'] == 4  # armature + 3 meshes
assert hair_alt2.hide_get() is True
assert prop_mesh2.hide_viewport is True
assert 'Object visibility applied: 4' in presets.format_report(preset, report, applied=True)

# 4. Old preset without object_visibility section does not alter visibility
legacy_preset = json.loads(json.dumps(preset))
legacy_preset['sections'].pop('object_visibility', None)
hair_alt2.hide_set(False)
report = presets.apply_preset(legacy_preset, arma2, bpy.context)
assert report['visibility_applied'] == 0
assert hair_alt2.hide_get() is False

# 5. Outliner collapse is opt-in; when enabled, creating collections schedules it cleanly
collapse_preset = json.loads(json.dumps(preset))
collapse_preset['sections']['scene_collections'] = [{
    'name': 'FighterPresetRoot',
    'children': [{'name': 'FighterPresetMeshes', 'children': [], 'objects': ['BodyMesh']}],
    'objects': [],
}]
with patch.object(presets, '_schedule_collapse_outliner_collections') as sched:
    report = presets.apply_preset(collapse_preset, arma2, bpy.context)
    assert 'FighterPresetRoot' in report['collections_created']
    sched.assert_not_called()
for coll_name in ('FighterPresetMeshes', 'FighterPresetRoot'):
    coll = bpy.data.collections.get(coll_name)
    if coll is not None:
        bpy.data.collections.remove(coll)
bpy.context.scene.sub_collection_presets.collapse_outliner = True
with patch.object(presets, '_schedule_collapse_outliner_collections') as sched:
    report = presets.apply_preset(collapse_preset, arma2, bpy.context)
    assert 'FighterPresetRoot' in report['collections_created']
    sched.assert_called_once()
bpy.context.scene.sub_collection_presets.collapse_outliner = False
assert presets._collapse_outliner_collections_now() is None

print('COLLECTION_PRESET_VISIBILITY_OK')
