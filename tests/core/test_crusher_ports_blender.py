"""Small fixes ported from the CrusherD2 fork: update.prc folder, missing texture image, _RET reset.

blender --background --factory-startup --python-exit-code 1 --python tests/test_crusher_ports_blender.py
"""
import importlib
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys

import bpy

ROOT = Path(__file__).resolve().parents[2]
MODULE = 'sub_crusher_ports_test'
spec = importlib.util.spec_from_file_location(MODULE, ROOT / '__init__.py',
                                             submodule_search_locations=[str(ROOT)])
addon = importlib.util.module_from_spec(spec)
sys.modules[MODULE] = addon
spec.loader.exec_module(addon)
export_model = importlib.import_module(MODULE + '.source.model.export_model')
matl = importlib.import_module(MODULE + '.source.model.material.create_matl_from_blender_materials')
fast_bake = importlib.import_module(MODULE + '.source.anim.retargeting.fast_bake')

# update.prc goes to the motion folder that matches the model folder.
folder = export_model.update_prc_export_folder
assert folder(Path('C:/mod/fighter/mario/model/body/c03')) == Path('C:/mod/fighter/mario/motion/body/c03')
assert folder(Path('C:/model/fighter/mario/Model/body/c03')) == Path('C:/model/fighter/mario/motion/body/c03')
assert folder(Path('C:/exports/mario')) == Path('C:/exports/mario')
assert folder(Path('C:/exports/model/sculpt')) == Path('C:/exports/model/sculpt')
with TemporaryDirectory() as directory:
    costume = Path(directory) / 'fighter/mario/model/body/c03'
    costume.mkdir(parents=True)
    reports = []
    operator = SimpleNamespace(report=lambda *message: reports.append(message))
    motion = export_model._prepare_prc_export_folder(operator, costume)
    assert motion == folder(costume) and motion.is_dir()
    motion.rmdir()
    motion.touch()
    assert export_model._prepare_prc_export_folder(operator, costume) == costume
    assert reports[-1][0] == {'WARNING'}

# A texture slot without an image names the material and slot instead of crashing.
texture = SimpleNamespace(image=None, param_id_name='Texture0', ui_name='Col Map')
try:
    matl.get_texture(texture, 'alp_mario_001')
except RuntimeError as error:
    assert 'alp_mario_001' in str(error) and 'Texture0' in str(error), error
else:
    raise AssertionError('missing texture image was accepted')

# Resetting before each baked clip keeps manual _RET helper offsets.
data = bpy.data.armatures.new('ret')
arm = bpy.data.objects.new('ret', data)
bpy.context.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
for name in ('Hip', 'Hip_RET'):
    bone = data.edit_bones.new(name)
    bone.head, bone.tail = (0, 0, 0), (0, 1, 0)
bpy.ops.object.mode_set(mode='POSE')
for name in ('Hip', 'Hip_RET'):
    arm.pose.bones[name].location = (1, 2, 3)
fast_bake._reset_pose(arm)
assert tuple(arm.pose.bones['Hip'].location) == (0, 0, 0)
assert tuple(arm.pose.bones['Hip_RET'].location) == (1, 2, 3)

print('PASS test_crusher_ports_blender')
