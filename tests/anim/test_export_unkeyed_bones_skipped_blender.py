"""Verify animation export never keyframes/exports unkeyed bones.

Run with:
blender --background --factory-startup --python-exit-code 1 --python tests/anim/test_export_unkeyed_bones_skipped_blender.py
"""
from pathlib import Path
from types import SimpleNamespace
import importlib
import tempfile

import bpy
from mathutils import Euler, Vector

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

export = importlib.import_module(MODULE + '.source.anim.export_anim')
ik = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')
fingers = importlib.import_module(MODULE + '.source.rig.finger_sliders')
rig = importlib.import_module(MODULE + '.source.rig.create_animation_rig')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
bcompat = importlib.import_module(MODULE + '.source.core.blender_compat')


def _build_character_armature():
    if bpy.context.object is not None and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    data = bpy.data.armatures.new('Fighter')
    obj = bpy.data.objects.new('Fighter', data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    eb = data.edit_bones

    def add_bone(name, head, tail, parent=None):
        bone = eb.new(name)
        bone.head, bone.tail = head, tail
        if parent is not None:
            bone.parent = eb[parent]
        return bone

    add_bone('Trans', (0, 0, 0), (0, 0, 0.5))
    add_bone('Hip', (0, 0, 4), (0, 0, 4.5), 'Trans')
    add_bone('Waist', (0, 0, 4.5), (0, 0, 5.5), 'Hip')
    add_bone('Head', (0, 0, 6), (0, 0, 7), 'Waist')
    add_bone('SwingHair', (0, 0.2, 6.5), (0, 0.5, 6.5), 'Head')
    add_bone('ShoulderL', (0.5, 0, 5.5), (1.0, 0, 5.5), 'Waist')
    add_bone('ArmL', (1.0, 0, 5.5), (2.0, 0.1, 5.5), 'ShoulderL')
    add_bone('HandL', (2.0, 0.1, 5.5), (2.5, 0.1, 5.5), 'ArmL')
    for i in range(4):
        add_bone(
            f'FingerL1{i}',
            (2.5 + i * 0.1, 0.1, 5.5),
            (2.6 + i * 0.1, 0.1, 5.5),
            'HandL' if i == 0 else f'FingerL1{i - 1}',
        )
    add_bone('LegL', (0.4, 0, 4), (0.4, -0.2, 2), 'Hip')
    add_bone('KneeL', (0.4, -0.2, 2), (0.4, 0, 0.5), 'LegL')
    add_bone('FootL', (0.4, 0, 0.5), (0.4, -0.5, 0), 'KneeL')
    add_bone('ToeL', (0.4, -0.5, 0), (0.4, -0.8, 0), 'FootL')
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.animation_data_create()
    return obj


def _export_transform_names(obj, start=1, end=3):
    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / 'test.nuanmb')
        export.export_model_anim_fast(
            bpy.context,
            SimpleNamespace(report=lambda *a, **kw: None),
            obj,
            path,
            True,
            False,
            False,
            start,
            end,
        )
        data = export.ssbh_data_py.anim_data.read_anim(path)
        return {
            node.name
            for group in data.groups
            if group.group_type == export.ssbh_data_py.anim_data.GroupType.Transform
            for node in group.nodes
        }


# 1. Plain rig (needs_bake == False): skip unkeyed bones, empty F-curves, and non-transform bone F-curves.
obj = _build_character_armature()
action = bpy.data.actions.new('PlainAction')
bcompat.assign_action(obj.animation_data, action)
head = obj.pose.bones['Head']
head.rotation_mode = 'XYZ'
for f in (1, 3):
    head.rotation_euler = Euler((0.0, 0.0, 0.2 * f), 'XYZ')
    head.keyframe_insert('rotation_euler', frame=f)
# Add an empty location F-curve on ArmL (0 keyframes) and a non-transform F-curve on ShoulderL.
curves.ensure_fcurve_for_datablock(action, obj, 'pose.bones["ArmL"].location', index=0, id_type='OBJECT')
obj.pose.bones['ShoulderL'].keyframe_insert('rotation_mode', frame=1)
names = _export_transform_names(obj)
assert names == {'Head'}, f'Plain export included unkeyed bones: {names}'
print('PASS 1: plain rig skips unkeyed bones, empty F-curves, and non-transform curves')

# 2. Animation Rig with IK + Finger Sliders: only Head keyed -> only Head exported (even with unkeyed viewport pose).
obj = _build_character_armature()
obj.data[rig.ARMATURE_FLAG] = True
ik.create_controls(bpy.context, obj, 'BOTH')
fingers.build_finger_sliders(bpy.context, obj)
action = bpy.data.actions.new('RigHeadOnly')
bcompat.assign_action(obj.animation_data, action)
head = obj.pose.bones['Head']
head.rotation_mode = 'XYZ'
for f in (1, 3):
    head.rotation_euler = Euler((0.0, 0.0, 0.15 * f), 'XYZ')
    head.keyframe_insert('rotation_euler', frame=f)
# Dirty an unkeyed bone's pose in viewport to simulate stale pose / unkeyed tweak.
obj.pose.bones['SwingHair'].location = Vector((0.3, 0.2, 0.1))
names = _export_transform_names(obj)
assert names == {'Head'}, f'Rig export included unkeyed bones: {names}'
# Original viewport pose on SwingHair must be restored after export.
assert (obj.pose.bones['SwingHair'].location - Vector((0.3, 0.2, 0.1))).length < 1e-6
print('PASS 2: IK + finger rig skips all untouched bones and stale unkeyed poses')

# 3. Keying FootIKL (even at rest) and BL_Curl_L exports their driven bones, still skipping untouched Arm/Hair.
obj.pose.bones['SwingHair'].location = Vector((0.0, 0.0, 0.0))
action2 = bpy.data.actions.new('RigIKAndFingers')
bcompat.assign_action(obj.animation_data, action2)
foot_ik = obj.pose.bones['FootIKL']
foot_ik.keyframe_insert('location', frame=1)
curl_l = obj.pose.bones['BL_Curl_L']
for f in (1, 3):
    curl_l.location.y = 0.04 * f
    curl_l.keyframe_insert('location', frame=f)
names = _export_transform_names(obj)
assert {'LegL', 'KneeL', 'FootL'}.issubset(names), names
assert {'FingerL11', 'FingerL12', 'FingerL13'}.issubset(names), names
assert not ({'ShoulderL', 'ArmL', 'HandL', 'Head', 'SwingHair'} & names), names
print('PASS 3: keyed IK control (even at rest) and finger slider export only their driven bones')

# 4. Moving Hip downward with Leg IK active bends legs -> Hip + LegL/KneeL/FootL exported, Arm/Hair/Fingers skipped.
action3 = bpy.data.actions.new('RigHipCrouch')
bcompat.assign_action(obj.animation_data, action3)
hip = obj.pose.bones['Hip']
for f in (1, 3):
    hip.location = Vector((0.0, 0.0, -0.4 * (f - 1)))
    hip.keyframe_insert('location', frame=f)
names = _export_transform_names(obj)
assert {'Hip', 'LegL', 'KneeL', 'FootL'}.issubset(names), names
assert not ({'SwingHair', 'Head', 'FingerL11', 'FingerL12', 'FingerL13'} & names), names
print('PASS 4: IK-pinned legs driven by Hip motion export while untouched bones stay skipped')

# 5. Explicitly keyframing a bone at rest pose keeps it in the export.
action4 = bpy.data.actions.new('RigKeyedAtRest')
bcompat.assign_action(obj.animation_data, action4)
obj.pose.bones['SwingHair'].location = Vector((0.0, 0.0, 0.0))
obj.pose.bones['SwingHair'].keyframe_insert('location', frame=1)
names = _export_transform_names(obj)
assert names == {'SwingHair'}, f'Explicitly rest-keyed bone missing or extra bones present: {names}'
print('PASS 5: explicitly rest-keyed bone is preserved while unkeyed bones stay skipped')

# 6. Vanilla Smash model with .nuhlpb helper-bone constraints (no IK / no Animation Rig):
#    needs_bake() must be False, H_* helper bones must not be baked, and re-import stays sparse.
rig_export = importlib.import_module(MODULE + '.source.rig.rig_export')
importer = importlib.import_module(MODULE + '.source.anim.import_anim')
import_model = importlib.import_module(MODULE + '.source.model.import_model')

obj = _build_character_armature()
bpy.ops.object.mode_set(mode='EDIT')
for hname, parent in (('H_ElbowL', 'ArmL'), ('H_AimL', 'ShoulderL')):
    hb = obj.data.edit_bones.new(hname)
    hb.head, hb.tail = (1.2, 0.0, 5.5), (1.5, 0.0, 5.5)
    hb.parent = obj.data.edit_bones[parent]
bpy.ops.object.mode_set(mode='OBJECT')
shbd = obj.data.sub_helper_bone_data
orient = shbd.orient_constraints.add()
orient.name = 'hlpb_elbow_l'
orient.source_bone_name = 'ArmL'
orient.target_bone_name = 'H_ElbowL'
orient.constraint_axes = (0.5, 0.5, 0.5)
aim = shbd.aim_constraints.add()
aim.name = 'hlpb_aim_l'
aim.aim_bone_name1 = 'ArmL'
aim.target_bone_name1 = 'H_AimL'
import_model.setup_helper_bone_constraints(obj)
bpy.ops.object.mode_set(mode='OBJECT')

assert not rig_export.needs_bake(obj), 'Vanilla .nuhlpb constraints must not trigger rig bake'
action_v = bpy.data.actions.new('VanillaArmOnly')
bcompat.assign_action(obj.animation_data, action_v)
arm_l = obj.pose.bones['ArmL']
arm_l.rotation_mode = 'XYZ'
for f in (1, 3):
    arm_l.rotation_euler = Euler((0.0, 0.25 * f, 0.0), 'XYZ')
    arm_l.keyframe_insert('rotation_euler', frame=f)

with tempfile.TemporaryDirectory() as folder:
    vpath = str(Path(folder) / 'vanilla.nuanmb')
    export.export_model_anim_fast(
        bpy.context, SimpleNamespace(report=lambda *a, **kw: None),
        obj, vpath, True, False, False, 1, 3,
    )
    vdata = export.ssbh_data_py.anim_data.read_anim(vpath)
    vnames = {
        n.name
        for g in vdata.groups
        if g.group_type == export.ssbh_data_py.anim_data.GroupType.Transform
        for n in g.nodes
    }
    assert vnames == {'ArmL'}, f'Vanilla export leaked helper/unkeyed bones: {vnames}'

    # Re-import onto vanilla armature: only ArmL has keyframes.
    importer.import_model_anim(bpy.context, vpath, True, False, False, 1, obj)
    imp_bones = {
        fc.data_path.split('pose.bones["', 1)[1].split('"]', 1)[0]
        for fc in curves.get_all_action_fcurves(obj.animation_data.action, id_type='OBJECT')
        if fc.data_path.startswith('pose.bones["')
    }
    assert imp_bones == {'ArmL'}, f'Vanilla import created extra bone curves: {imp_bones}'
    print('PASS 6: vanilla model with .nuhlpb helper constraints exports & re-imports only keyed bones')

    # 7. Importing sparse .nuanmb onto an Animation Rig (IK + Finger Sliders + .nuhlpb):
    #    only matched controls for present bones get keyed; untouched limbs/fingers stay unkeyed.
    obj.data[rig.ARMATURE_FLAG] = True
    ik.create_controls(bpy.context, obj, 'BOTH')
    fingers.build_finger_sliders(bpy.context, obj)

    # First: Head-only .nuanmb imported onto Animation Rig -> ZERO IK or finger controls keyed.
    action_h = bpy.data.actions.new('HeadOnlySrc')
    bcompat.assign_action(obj.animation_data, action_h)
    head = obj.pose.bones['Head']
    head.rotation_mode = 'XYZ'
    for f in (1, 3):
        head.rotation_euler = Euler((0.0, 0.0, 0.2 * f), 'XYZ')
        head.keyframe_insert('rotation_euler', frame=f)
    hpath = str(Path(folder) / 'head_only.nuanmb')
    export.export_model_anim_fast(
        bpy.context, SimpleNamespace(report=lambda *a, **kw: None),
        obj, hpath, True, False, False, 1, 3,
    )
    importer.import_model_anim(bpy.context, hpath, True, False, False, 1, obj)
    head_imp_bones = {
        fc.data_path.split('pose.bones["', 1)[1].split('"]', 1)[0]
        for fc in curves.get_all_action_fcurves(obj.animation_data.action, id_type='OBJECT')
        if fc.data_path.startswith('pose.bones["')
    }
    assert head_imp_bones == {'Head'}, f'Animation-rig import keyed untouched controls: {head_imp_bones}'

    # Second: ArmL-only .nuanmb imported onto Animation Rig -> Arm IK matched, Leg IK & fingers untouched.
    importer.import_model_anim(bpy.context, vpath, True, False, False, 1, obj)
    arm_imp_bones = {
        fc.data_path.split('pose.bones["', 1)[1].split('"]', 1)[0]
        for fc in curves.get_all_action_fcurves(obj.animation_data.action, id_type='OBJECT')
        if fc.data_path.startswith('pose.bones["')
    }
    assert 'ArmL' in arm_imp_bones and 'HandIKL' in arm_imp_bones, arm_imp_bones
    assert not ({'FootIKL', 'KneeIKL', 'LegL', 'KneeL', 'FootL', 'BL_Curl_L', 'FingerL11', 'SwingHair', 'H_ElbowL'} & arm_imp_bones), arm_imp_bones
    print('PASS 7: Animation-rig import matches only limbs/components present in the .nuanmb')

print('ALL UNKEYED BONE EXPORT TESTS PASSED')
