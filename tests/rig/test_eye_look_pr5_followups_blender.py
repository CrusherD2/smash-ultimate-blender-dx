"""Follow-up fixes to the 3-bone Eye Look rig from PR #5.

- Rig export keeps an unkeyed Invert X toggle (it is a setting, not animation).
- BL_EyeLookL/R are placed on their own eye's side even when EyeL sits on -X.
- The CustomVector31 modal refuses to run while eye look bones drive the eyes.
- Auto Keying propagates to L/R only after a Pose Mode transform of BL_EyeLook,
  never after a scripted key edit on the same frame.

Run with:
blender --background --factory-startup --python-exit-code 1 --python tests/rig/test_eye_look_pr5_followups_blender.py
"""
from pathlib import Path
import importlib

import bpy
from mathutils import Vector

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

eye = importlib.import_module(MODULE + '.source.rig.facial.eye_rig')
rig_export = importlib.import_module(MODULE + '.source.rig.rig_export')
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
bcompat = importlib.import_module(MODULE + '.source.core.blender_compat')


def make_mat(name):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    for axis, default in (('X', 1.0), ('Y', 1.0), ('Z', 0.0), ('W', 0.0)):
        node = mat.node_tree.nodes.new('ShaderNodeValue')
        node.name = f'{eye.CV31}_{axis}'
        node.outputs[0].default_value = default
    return mat


def build(name, left_x):
    data = bpy.data.armatures.new(name)
    arma = bpy.data.objects.new(name, data)
    bpy.context.scene.collection.objects.link(arma)
    for other in bpy.context.selected_objects:
        other.select_set(False)
    bpy.context.view_layer.objects.active = arma
    arma.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    trans = data.edit_bones.new('Trans')
    trans.head, trans.tail = (0, 0, 0), (0, 0, 0.5)
    hip = data.edit_bones.new('Hip')
    hip.head, hip.tail, hip.parent = (0, 0, 1), (0, 0, 1.5), trans
    head = data.edit_bones.new('Head')
    head.head, head.tail, head.parent = (0, 0, 2), (0, 0, 3), hip
    bpy.ops.object.mode_set(mode='OBJECT')
    for side, x in (('EyeL', left_x), ('EyeR', -left_x)):
        me = bpy.data.meshes.new(f'{name}_{side}')
        me.from_pydata([(x - .1, -.5, 2.4), (x + .1, -.5, 2.4), (x + .1, -.5, 2.6), (x - .1, -.5, 2.6)],
                       [], [(0, 1, 2, 3)])
        me.uv_layers.new(name='uvSet')
        me.materials.append(make_mat(side))
        ob = bpy.data.objects.new(f'{name}_{side}', me)
        bpy.context.scene.collection.objects.link(ob)
        ob.parent = arma
    bpy.context.view_layer.objects.active = arma
    arma.select_set(True)
    assert bpy.ops.sub.setup_eye_cv31('EXEC_DEFAULT') == {'FINISHED'}
    return arma


scene = bpy.context.scene
ssp = scene.sub_scene_properties
ssp.eye_look_mode = 'OFFSET'
ssp.eye_look_sensitivity = ssp.eye_look_sensitivity_y = 0.2
ssp.eye_look_invert_x = ssp.eye_look_invert_y = False
ssp.eye_look_pupil_from_scale = False

# 1. Mirrored model: EyeL sits on -X, so BL_EyeLookL must go to -X too.
mirrored = build('Mirrored', -0.35)
ok, msg = eye.add_eye_look_control_bone(mirrored, distance=2.0, material_anim='REPLACE')
assert ok, msg
centre_x = mirrored.data.bones[eye.EYE_CTRL_BONE].head_local.x
assert mirrored.data.bones[eye.EYE_CTRL_L].head_local.x < centre_x - 0.1
assert mirrored.data.bones[eye.EYE_CTRL_R].head_local.x > centre_x + 0.1
bpy.ops.object.mode_set(mode='OBJECT')
bpy.data.objects.remove(mirrored)

arma = build('EyeFollowups', 0.35)
ok, msg = eye.add_eye_look_control_bone(arma, distance=2.0, include_invert_sliders=True,
                                        material_anim='REPLACE')
assert ok, msg
assert arma.data.bones[eye.EYE_CTRL_L].head_local.x > arma.data.bones[eye.EYE_CTRL_BONE].head_local.x

# 2. The CV31 modal steps aside while the eye look bones exist.
bpy.context.view_layer.objects.active = arma
assert not bpy.ops.sub.eye_material_custom_vector_31_modal.poll()

# 3. Rig export keeps an unkeyed Invert X toggle.
ctrl = arma.pose.bones[eye.EYE_CTRL_BONE]
inv = ctrl.bone.matrix_local.to_3x3().inverted()
arma.animation_data_create()
for frame, x in ((1, 0.0), (3, 0.5)):
    ctrl.location = inv @ Vector((x, 0.0, 0.0))
    ctrl.keyframe_insert('location', frame=frame)
arma.pose.bones[eye.EYE_OPT_INVERT_X].location.y = eye._eye_toggle_travel(arma)
# Any live constraint routes export through the rig bake.
arma.pose.bones['Hip'].constraints.new('COPY_ROTATION')
assert rig_export.needs_bake(arma)
scene.frame_set(3)
bpy.context.view_layer.update()
viewport = eye.compute_eyes_cv31(arma, ssp)
assert abs(viewport['EyeL'][0] + 0.1) < 1e-6, viewport  # inverted
with rig_export.temporary_rig_bake(bpy.context, arma, 1, 3):
    sap = arma.data.animation_data.action
    tracks = arma.data.sub_anim_properties.mat_tracks
    exported = {}
    for fc in compat.get_all_action_fcurves(sap, id_type='ARMATURE'):
        if fc.data_path.endswith('custom_vector') and fc.array_index == 2:
            index = int(fc.data_path.split('mat_tracks[', 1)[1].split(']', 1)[0])
            exported[tracks[index].name] = fc.evaluate(3)
assert abs(exported['EyeL'] - viewport['EyeL'][0]) < 1e-6, (exported, viewport)
assert abs(exported['EyeR'] - viewport['EyeR'][0]) < 1e-6, (exported, viewport)
assert arma.pose.bones[eye.EYE_OPT_INVERT_X].location.y > 0.0

# 4. Auto Keying: a transform propagates, a later scripted key edit does not.
bpy.ops.object.mode_set(mode='POSE')
action = arma.animation_data.action


def has_key(bone, prop, frame):
    fc = compat.find_fcurve(action, f'pose.bones["{bone}"].{prop}', index=0, id_type='OBJECT')
    return eye._key_value_at_frame(fc, frame) is not None


scene.tool_settings.use_keyframe_insert_auto = True
for pb in arma.pose.bones:
    bcompat.set_pose_bone_select(pb, False)
bcompat.set_pose_bone_select(ctrl, True)
arma.data.bones.active = ctrl.bone
scene.frame_set(5)
bpy.context.view_layer.update()
bpy.ops.transform.translate(value=(0.3, 0.0, 0.0))
bpy.context.view_layer.update()
assert has_key(eye.EYE_CTRL_BONE, 'location', 5)
assert has_key(eye.EYE_CTRL_L, 'location', 5) and has_key(eye.EYE_CTRL_R, 'location', 5)

# A tool that rewrites BL_EyeLook keys while it is not selected (Mirror, Clean,
# a script) must not add keys to the L/R controls.
scene.frame_set(7)
bpy.context.view_layer.update()
bcompat.set_pose_bone_select(ctrl, False)
ctrl.location.x += 0.2
ctrl.keyframe_insert('location', frame=7)
bpy.context.view_layer.update()
assert has_key(eye.EYE_CTRL_BONE, 'location', 7)
assert not has_key(eye.EYE_CTRL_L, 'location', 7), 'unselected key edit must not key BL_EyeLookL'
assert not has_key(eye.EYE_CTRL_R, 'location', 7), 'unselected key edit must not key BL_EyeLookR'
scene.tool_settings.use_keyframe_insert_auto = False
bpy.ops.object.mode_set(mode='OBJECT')

print('EYE LOOK PR5 FOLLOW-UPS PASSED')
