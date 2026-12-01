"""Editing a saved VIS or bone expression preserves its identity and supports cancellation."""
import importlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
face = importlib.import_module(MODULE + '.source.rig.facial.face_picker')

bpy.ops.object.armature_add()
rig = bpy.context.object
rig.name = 'Expression Rig'
bone = rig.pose.bones[0]
bone.name = 'Jaw'
picker = face.get_picker(rig)
sap = face.get_sap(rig)
for name, visible in (('MouthA', False), ('MouthB', True), ('EyeA', True)):
    entry = sap.vis_track_entries.add()
    entry.name, entry.value = name, visible
eye = sap.vis_track_entries['EyeA']
original = picker.expressions.add()
original.expression_id = 'original'
original.name = 'Original'
face.set_expression_vis_data(original, ['MouthA'])
original.image = bpy.data.images.new('Before edit', width=8, height=8)
original.image_path = 'original.png'
image_before = original.image
other = picker.expressions.add()
other.expression_id = 'other'
other.name = 'Other'
face.set_expression_vis_data(other, ['MouthB'])
picker.active_expression_id = original.expression_id
picker.new_expression_name = 'Unfinished setup'
scene = bpy.context.scene
scene.tool_settings.use_keyframe_insert_auto = True


def selected(*names):
    for item in picker.track_choices:
        item.selected = item.name in names


def values():
    return {entry.name: entry.value for entry in sap.vis_track_entries}


untouched = values()
assert bpy.ops.sub.face_picker_begin_update() == {'FINISHED'}
assert values() == {'MouthA': True, 'MouthB': False, 'EyeA': True}
assert rig.data.animation_data is None
picker.active_expression_index = 1   # Selecting another row cannot retarget or apply it.
assert sap.vis_track_entries['MouthA'].value
selected('MouthB')
assert bpy.ops.sub.face_picker_preview() == {'FINISHED'}
assert sap.vis_track_entries['MouthB'].value
assert bpy.ops.sub.face_picker_finish_update(cancel_update=True) == {'FINISHED'}
assert picker.new_expression_name == 'Unfinished setup' and picker.active_expression_index == 0
assert original.name == 'Original' and original.image == image_before
assert values() == untouched and rig.data.animation_data is None

assert bpy.ops.sub.face_picker_begin_update() == {'FINISHED'}
picker.active_expression_index = 1
picker.active_mode = 'BONE'
picker.new_expression_name = 'Edited'
selected('MouthB')
with patch.object(face, 'capture_expression_thumbnail', side_effect=AssertionError('Capture is opt-in')):
    assert bpy.ops.sub.face_picker_finish_update() == {'FINISHED'}
assert original.expression_id == 'original' and original.name == 'Edited'
assert original.mode == 'vis' and [track.name for track in original.tracks] == ['MouthB']
assert original.image == image_before and original.image_path == 'original.png'
assert len(picker.expressions) == 2 and other.name == 'Other' and eye.value

# A second object using the same armature data can't save or cancel this draft.
assert bpy.ops.sub.face_picker_begin_update() == {'FINISHED'}
sibling = rig.copy()
scene.collection.objects.link(sibling)
bpy.context.view_layer.objects.active = sibling
assert not bpy.ops.sub.face_picker_finish_update.poll()
bpy.context.view_layer.objects.active = rig

picker.new_expression_name = 'With new thumbnail'
selected('MouthA')
picker.update_thumbnail = True
before_capture = values()


def corrupt_capture(_context, _arma, filepath, _size):
    assert values() == {'MouthA': True, 'MouthB': False, 'EyeA': True}
    filepath.write_bytes(b'invalid png')


with patch.object(face, 'capture_thumbnail', side_effect=corrupt_capture):
    try:
        bpy.ops.sub.face_picker_finish_update()
    except RuntimeError as error:
        assert 'Thumbnail update failed' in str(error), error
    else:
        raise AssertionError('A corrupt replacement should fail')
assert values() == before_capture and original.image == image_before
assert original.name == 'Edited' and original.tracks[0].name == 'MouthB'
assert picker.updating_expression_id == original.expression_id

with TemporaryDirectory() as folder:
    png = Path(folder) / 'replacement.png'
    capture = importlib.import_module(MODULE + '.source.viewport.viewport_capture')
    capture.save_png(str(png), 8, 8, bytes((255, 0, 0, 255)) * 64)

    def valid_capture(_context, _arma, filepath, _size):
        filepath.write_bytes(png.read_bytes())

    with patch.object(face, 'capture_thumbnail', side_effect=valid_capture):
        assert bpy.ops.sub.face_picker_finish_update() == {'FINISHED'}
assert original.name == 'With new thumbnail' and original.tracks[0].name == 'MouthA'
assert original.image.packed_file is not None and original.image_path == ''
assert original.image.name == face.expression_image_name(rig, original.expression_id)
assert bpy.data.images.get('Before edit') is None
assert values() == before_capture

# Bone updates load existing transforms without Auto Key and keep the pinned mode.
bone.location.x = .3
bpy.context.view_layer.update()
bone_expr = picker.expressions.add()
bone_expr.expression_id = 'jaw'
bone_expr.name = 'Jaw'
face.set_expression_bone_data(bone_expr, [bone.name], rig)
bone_pose = bone_expr.bone_pose_json
bone.location.x = .9
bone.rotation_mode = 'XYZ'
bone.rotation_euler.z = 7.2
bpy.context.view_layer.update()
picker.active_expression_id = bone_expr.expression_id
picker.active_expression_index = 2
assert bpy.ops.sub.face_picker_begin_update() == {'FINISHED'}
assert abs(bone.location.x - .3) < 1e-5 and rig.animation_data is None
assert bpy.ops.sub.face_picker_finish_update(cancel_update=True) == {'FINISHED'}
assert abs(bone.location.x - .9) < 1e-5 and bone_expr.bone_pose_json == bone_pose
assert abs(bone.rotation_euler.z - 7.2) < 1e-5
assert bpy.ops.sub.face_picker_begin_update() == {'FINISHED'}
bone.location.x = .6
bpy.context.view_layer.update()
picker.active_mode = 'VIS'
assert bpy.ops.sub.face_picker_finish_update() == {'FINISHED'}
assert bone_expr.expression_id == 'jaw' and bone_expr.mode == 'bone'
assert bone_expr.bone_pose_json != bone_pose and rig.animation_data is None

# Draft session state should not appear as an active edit when reopening a file.
assert bpy.ops.sub.face_picker_begin_update() == {'FINISHED'}
picker.new_expression_name = 'Abandoned draft'
with TemporaryDirectory() as folder:
    blend = str(Path(folder) / 'saved.blend')
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)
picker = face.get_picker(bpy.data.objects['Expression Rig'])
assert face.find_expression(picker, 'jaw').name == 'Jaw'
assert not picker.updating_expression_id
assert picker.new_expression_name == ''
picker.updating_expression_id = 'legacy pending edit'
face._discard_loaded_expression_updates(None)
assert not picker.updating_expression_id
print('Face picker in-place update tests passed')
