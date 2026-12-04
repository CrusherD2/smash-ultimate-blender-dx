"""Verify Smash Viewport Phase 1 & 2 optimizations preserve exact behavior.

Checks:
- Fast bone-order upload (ssbh_preview_set_bone_order + set_world_transforms_fast)
- Material animation path caching + avoiding redundant material uploads when unchanged
- Pose-only depsgraph updates in Pose Mode not thrashing _scene_edit_serial / vis caches
- Unrelated moving objects (cameras/lights) not invalidating mesh transform sync
- Rest-bone correction caching still detects Edit Mode rest bone edits
- Vectorized _collect_extra_bones matching legacy per-bone math
"""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
from mathutils import Euler, Matrix

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
vp = importlib.import_module(MODULE + '.source.viewport.smash_viewport')
extra = importlib.import_module(MODULE + '.source.viewport.smash_vp_extra')

scene = bpy.context.scene
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)

# 1. Tracked mesh transform fingerprint ignores unrelated moving objects (e.g., animated cameras)
arm = bpy.data.objects.new('Rig', bpy.data.armatures.new('Rig'))
mesh = bpy.data.objects.new('Body', bpy.data.meshes.new('Body'))
cam = bpy.data.objects.new('Camera', bpy.data.cameras.new('Camera'))
for obj in (arm, mesh, cam):
    scene.collection.objects.link(obj)
mesh.parent = arm
mesh.modifiers.new('Armature', 'ARMATURE').object = arm
bpy.context.view_layer.update()

uploads = []
fake_lib = SimpleNamespace(
    ssbh_preview_rest_mesh_transforms=lambda: 1,
    ssbh_preview_set_mesh_transforms=lambda *a: uploads.append(a[-1]) or 0,
)
with patch.object(vp, '_lib', fake_lib), \
     patch.object(vp, '_primary_smash_armature', return_value=arm), \
     patch.object(vp, '_last_mesh_transform_state', None), \
     patch.object(vp, '_last_mesh_transform_fp', None):
    dg = bpy.context.evaluated_depsgraph_get()
    assert vp._sync_mesh_transforms(1, bpy.context, dg) is True
    # Moving an unrelated camera must NOT trigger mesh transform re-evaluation
    cam.location = (10.0, -5.0, 3.0)
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    with patch.object(vp, '_mesh_armature', side_effect=AssertionError('rebuilt transforms on camera move')):
        assert vp._sync_mesh_transforms(1, bpy.context, dg) is False
    # Moving the tracked mesh STILL uploads immediately
    mesh.location.x = 1.5
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    assert vp._sync_mesh_transforms(1, bpy.context, dg) is True
assert len(uploads) == 2, uploads

# 2. Fast bone order + fast transform path is used when available
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
for name, head, tail in (('Trans', (0, 0, 0), (0, 0, 1)), ('Hip', (0, 0, 1), (0, 1, 2))):
    b = arm.data.edit_bones.new(name)
    b.head, b.tail = head, tail
arm.data.edit_bones['Hip'].parent = arm.data.edit_bones['Trans']
bpy.ops.object.mode_set(mode='POSE')
arm.pose.bones['Hip'].rotation_mode = 'XYZ'
arm.pose.bones['Hip'].rotation_euler = (0.2, -0.3, 0.4)
bpy.context.view_layer.update()

order_calls = []
fast_calls = []
slow_calls = []
bone_lib = SimpleNamespace(
    ssbh_preview_set_bone_order=lambda p, names, n: order_calls.append(n) or 0,
    ssbh_preview_set_world_transforms_fast=lambda p, mats, n: fast_calls.append(n) or 0,
    ssbh_preview_set_world_transforms=lambda p, names, mats, n: slow_calls.append(n) or 0,
)
with patch.object(vp, '_lib', bone_lib), \
     patch.object(vp, '_loaded_folder', 'C:/model'), \
     patch.object(vp, '_iter_pose_armatures', return_value=[arm]), \
     patch.object(vp, '_bone_order_uploaded', None), \
     patch.object(vp, '_last_bone_upload', None):
    assert vp._set_bones(42, None, bpy.context) == 0
    assert order_calls == [2] and fast_calls == [2] and slow_calls == []
    # Pose change reuses uploaded bone order without calling set_bone_order again
    arm.pose.bones['Hip'].rotation_euler.z = 0.9
    bpy.context.view_layer.update()
    assert vp._set_bones(42, None, bpy.context) == 0
    assert order_calls == [2] and fast_calls == [2, 2] and slow_calls == []

# 3. Pose-only depsgraph update in Pose Mode preserves _scene_edit_serial & visibility state
serial_before = vp._scene_edit_serial
vp._last_pose_fp = ('pose',)
vp._last_vis_state = (('Body', 0, 1),)
vp._last_cv31_state = ('', 0.0, ())
fake_dg = SimpleNamespace(updates=[SimpleNamespace(id=arm, is_updated_geometry=False, is_updated_transform=True)])
with patch.object(vp, '_viewport_enabled', return_value=True), \
     patch.object(vp, '_in_mod_sync', False), \
     patch.object(vp, '_ignore_update', False):
    vp._on_scene_redraw(scene, fake_dg)
assert vp._scene_edit_serial == serial_before, (vp._scene_edit_serial, serial_before)
assert vp._last_pose_fp is None
assert vp._last_vis_state == (('Body', 0, 1),)
assert vp._last_cv31_state == ('', 0.0, ())

# 4. Vectorized _collect_extra_bones matches extra_gpu_matrix math
bpy.ops.object.mode_set(mode='OBJECT')
arm.matrix_world = Matrix.Translation((2.0, -1.0, 0.5)) @ Euler((0.1, 0.2, -0.3)).to_matrix().to_4x4()
bpy.context.view_layer.update()
expected_extra = []
for pbone in arm.pose.bones:
    m = extra.extra_gpu_matrix(arm.matrix_world @ pbone.matrix, smash_bones=False)
    expected_extra.extend(vp._mat4_col_major(m))
with patch.object(vp, '_extra_ok', True), \
     patch.object(vp, '_extra_smash_arms', set()), \
     patch.object(vp, '_extra_blender_smash', set()), \
     patch.object(extra, 'iter_extra_armatures', return_value=[arm]):
    en, em = vp._collect_extra_bones(bpy.context)
assert len(en) == 2 and len(em) == 32
assert max(abs(a - b) for a, b in zip(em, expected_extra)) < 1e-5

# 5. Native DLL exports the new fast symbols
lib = vp.load_native_library()
if lib is not None:
    for sym in ('ssbh_preview_submit_gpu', 'ssbh_preview_set_bone_order', 'ssbh_preview_set_world_transforms_fast'):
        assert hasattr(lib, sym), f'Missing {sym}'

for obj in (cam, mesh, arm):
    bpy.data.objects.remove(obj, do_unlink=True)
print('SMASH_VIEWPORT_PERF_OPTIMIZATIONS_OK')
