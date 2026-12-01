"""Importing onto a rig that already has IK, with Animation Layers on.

Needs SUB_ANIM_LAYERS_PATH (the Animation_Layers folder); SKIPs otherwise.
"""
from pathlib import Path
import importlib
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

if F.anim_layers_path() is None:
    print('SKIP: set SUB_ANIM_LAYERS_PATH to an Animation Layers folder to run this test')
    raise SystemExit(0)
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
F.register_anim_layers()
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
export = importlib.import_module(MODULE + '.source.anim.export_anim')
importer = importlib.import_module(MODULE + '.source.anim.import_anim')
ik = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')
rig = importlib.import_module(MODULE + '.source.rig.create_animation_rig')
doctor = importlib.import_module(MODULE + '.source.doctor')
doctor.preflight = lambda *args, **kwargs: True
scene = bpy.context.scene
ssp = scene.sub_scene_properties
folder = tempfile.TemporaryDirectory()

source, _ = F.build_limb_armature('Source', 'b00walk')
walk = Path(folder.name) / 'b00walk.nuanmb'
export.export_model_anim_fast(bpy.context, F.reporter(), source, str(walk), True, False, False, 1, 10)

arma, base = F.build_limb_armature()
for other in bpy.context.view_layer.objects:
    other.select_set(other == arma)
bpy.context.view_layer.objects.active = arma
bpy.ops.object.mode_set(mode='POSE')
assert ik.create_controls(bpy.context, arma, 'BOTH') == 2
bpy.ops.object.mode_set(mode='OBJECT')
assert rig.armature_has_ik(arma)
F.enable_layers(arma, 1)
anim = arma.animation_data
layer1 = compat.layer_strip(arma, 1).action

ssp.anim_import_layer_target = 'BASE'
assert importer.import_animation_file(bpy.context, F.reporter(), arma, str(walk), True, False, False, 1)
imported = compat.layer_strip(arma, 0).action
assert imported is not None and 'b00walk' in imported.name, imported
assert arma.als.turn_on and anim.use_nla and len(arma.Anim_Layers) == 2
assert compat.layer_strip(arma, 1).action == layer1
# The refreshed IK controls are keyed in the imported (base) action, not a layer.
names = {fc.data_path for fc in imported.fcurves} if hasattr(imported, 'fcurves') else set()
target = next(t for kind, _, t, _ in ik.chains(arma) if kind == 'ARMS')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
paths = {fc.data_path for fc in curves.get_all_action_fcurves(imported, 'OBJECT')}
assert any(target in p for p in paths), sorted(paths)[:10]
assert not any(target in fc.data_path for fc in curves.get_all_action_fcurves(layer1, 'OBJECT')), 'layer 1 untouched'

ssp.anim_import_layer_target = 'NEW'
assert importer.import_animation_file(bpy.context, F.reporter(), arma, str(walk), True, False, False, 1)
assert len(arma.Anim_Layers) == 3, [l.name for l in arma.Anim_Layers]
top = compat.layer_strip(arma, 2)
assert top.action is not None and 'b00walk' in top.action.name, top.action
assert compat.layer_strip(arma, 0).action == imported
assert arma.als.turn_on and anim.use_nla
print('anim layers IK import: OK')
