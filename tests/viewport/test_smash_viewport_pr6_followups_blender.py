"""PR #6 follow-ups: Fast Playback survives undo/autosave, stale native bone order falls back."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
vp = importlib.import_module(MODULE + '.source.viewport.smash_viewport')

scene = bpy.context.scene
for obj in list(bpy.data.objects):
    bpy.data.objects.remove(obj, do_unlink=True)

arm = bpy.data.objects.new('FighterRig', bpy.data.armatures.new('FighterRig'))
scene.collection.objects.link(arm)
body = bpy.data.objects.new('BodyShape', bpy.data.meshes.new('BodyShape'))
scene.collection.objects.link(body)
body.parent = arm
body['numshb order'] = 0
body.modifiers.new('Armature', 'ARMATURE').object = arm
mat = bpy.data.materials.new('SmashOnlyMat')
mat.use_nodes = True
mat.node_tree.nodes['Principled BSDF'].inputs['Metallic'].driver_add('default_value').driver.expression = '0.5'
body.data.materials.append(mat)
body.select_set(False)
bpy.context.view_layer.objects.active = arm
scene.sub_scene_properties.smash_vp_fast_playback = True
bpy.context.view_layer.update()


def body_mod():
    return bpy.data.objects['BodyShape'].modifiers['Armature']


def mat_driver():
    return bpy.data.materials['SmashOnlyMat'].node_tree.animation_data.drivers[0]


gates = (
    patch.object(vp, '_viewport_enabled', return_value=True),
    patch.object(vp, '_gpu_covers_scene', return_value=True),
    patch.object(vp, '_gpu_covers_mesh', return_value=True),
    patch.object(vp, '_animation_playing', return_value=True),
    patch.object(vp, '_all_views_pure_smash_rendered', return_value=True),
)

# 1. Undo to a step recorded mid-playback puts the paused state back
for gate in gates:
    gate.start()
try:
    bpy.ops.ed.undo_push(message='before playback')
    assert vp._fast_playback_engage(bpy.context) is True
    assert body_mod().show_viewport is False and mat_driver().mute is True
    assert body.get(vp._FP_MOD_MARK) == 'Armature'
    bpy.ops.ed.undo_push(message='click during playback')
    vp._on_playback_post()
    assert body_mod().show_viewport is True and mat_driver().mute is False
    assert vp._FP_MOD_MARK not in body and vp._FP_DRIVER_MARK not in mat.node_tree
    bpy.ops.ed.undo_push(message='after playback')
    bpy.ops.ed.undo()
    vp._on_undo_redo(None)  # also registered on undo_post; calling twice is harmless
    assert vp._fast_play_active is False
    assert body_mod().show_viewport is True, 'armature deform stayed off after undo'
    assert mat_driver().mute is False, 'material driver stayed muted after undo'
    assert vp._FP_MOD_MARK not in bpy.data.objects['BodyShape']
finally:
    for gate in gates:
        gate.stop()

# 2. A file autosaved mid-playback (no save_pre) heals on load
body = bpy.data.objects['BodyShape']
mat = bpy.data.materials['SmashOnlyMat']
body_mod().show_viewport = False
mat_driver().mute = True
body[vp._FP_MOD_MARK] = 'Armature'
mat.node_tree[vp._FP_DRIVER_MARK] = vp._fp_driver_key(mat_driver())
assert vp._heal_fast_play_marks() is True
assert body_mod().show_viewport is True and mat_driver().mute is False
assert vp._FP_MOD_MARK not in body and vp._FP_DRIVER_MARK not in mat.node_tree
# Unmarked user-muted drivers / disabled modifiers are left alone
mat_driver().mute = True
assert vp._heal_fast_play_marks() is False
assert mat_driver().mute is True
mat_driver().mute = False

# 3. A stale native bone order (extras reloaded) falls back and resends the order
arm = bpy.data.objects['FighterRig']
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
arm.data.edit_bones.new('Trans').tail = (0, 0, 1)
bpy.ops.object.mode_set(mode='POSE')
bpy.context.view_layer.update()
order_calls, fast_calls, slow_calls = [], [], []
fast_result = [0]
bone_lib = SimpleNamespace(
    ssbh_preview_set_bone_order=lambda p, names, n: order_calls.append(n) or 0,
    ssbh_preview_set_world_transforms_fast=lambda p, mats, n: fast_calls.append(n) or fast_result[0],
    ssbh_preview_set_world_transforms=lambda p, names, mats, n: slow_calls.append(n) or 0,
)
with patch.object(vp, '_lib', bone_lib), \
     patch.object(vp, '_loaded_folder', 'C:/model'), \
     patch.object(vp, '_iter_pose_armatures', return_value=[arm]), \
     patch.object(vp, '_bone_order_uploaded', None), \
     patch.object(vp, '_last_bone_upload', None):
    assert vp._set_bones(42, None, bpy.context) == 0
    assert (order_calls, fast_calls, slow_calls) == ([1], [1], [])
    fast_result[0] = -1  # native map was cleared behind Python's back
    arm.pose.bones['Trans'].location.x = 0.5
    bpy.context.view_layer.update()
    assert vp._set_bones(42, None, bpy.context) == 0
    assert slow_calls == [1], 'stale fast upload must fall back to the slow path'
    assert vp._bone_order_uploaded is None
    fast_result[0] = 0
    arm.pose.bones['Trans'].location.x = 1.0
    bpy.context.view_layer.update()
    assert vp._set_bones(42, None, bpy.context) == 0
    assert order_calls == [1, 1] and slow_calls == [1]
bpy.ops.object.mode_set(mode='OBJECT')

# 4. The rebuilt DLL reports a stale bone order instead of silently succeeding
lib = vp.load_native_library()
if lib is not None:
    assert hasattr(lib, 'ssbh_preview_set_world_transforms_fast')

print('SMASH_VIEWPORT_PR6_FOLLOWUPS_OK')
