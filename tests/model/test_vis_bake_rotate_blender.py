"""Exercise the VIS bake and rotation operators with real action slots and export."""
import math
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

from mathutils import Matrix, Vector

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

rotate = importlib.import_module(MODULE + '.source.anim.tools.rotate_animation')
bake = importlib.import_module(MODULE + '.source.model.tools.vis_mesh_bake')
compat = importlib.import_module(MODULE + '.source.core.blender_compat')
model = importlib.import_module(MODULE + '.source.model.export_model')
ssbh = importlib.import_module(MODULE + '.dependencies.ssbh_data_py')
context = bpy.context
scene = context.scene


def make_rig(name, bones):
    bpy.ops.object.select_all(action='DESELECT')
    rig = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    scene.collection.objects.link(rig)
    context.view_layer.objects.active = rig
    rig.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    for name, parent, head in bones:
        bone = rig.data.edit_bones.new(name)
        bone.head = head
        bone.tail = (head[0], head[1] + 1, head[2])
        if parent is not None:
            bone.parent = rig.data.edit_bones[parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    return rig


def curves(action, slot):
    bag = action.layers[0].strips[0].channelbag(slot)
    return { (curve.data_path, curve.array_index): tuple(tuple(p.co) for p in curve.keyframe_points)
            for curve in bag.fcurves }


def check_rotation():
    rig = make_rig('Rotation Rig', [
        ('Trans', None, (0, 0, 0)), ('Rot', 'Trans', (0, 0, 0)),
        ('Hip', 'Rot', (0, 0, 1)), ('Waist', 'Hip', (0, 0, 1)),
        ('Hand', 'Waist', (1, 0, 2)), ('HandIK', 'Trans', (1, 0, 2)),
        ('Throw', 'Trans', (1, 1, 0)),
    ])
    hand = rig.pose.bones['Hand']
    constraint = hand.constraints.new('COPY_LOCATION')
    constraint.target, constraint.subtarget = rig, 'HandIK'
    rig.pose.bones['HandIK'].rotation_mode = 'XYZ'
    for frame in (1, 3):
        rig.pose.bones['Trans'].location.x = frame
        rig.pose.bones['Trans'].keyframe_insert('location', frame=frame)
        rig.pose.bones['Waist'].rotation_quaternion = (1, 0, 0, 0)
        rig.pose.bones['Waist'].keyframe_insert('rotation_quaternion', frame=frame)
        rig.pose.bones['HandIK'].keyframe_insert('location', frame=frame)
        rig.pose.bones['HandIK'].keyframe_insert('rotation_euler', frame=frame)
        rig.pose.bones['Throw'].keyframe_insert('location', frame=frame)
    anim = rig.animation_data
    source, slot = anim.action, anim.action_slot
    keyed_before = curves(source, slot)
    sap = rig.data.sub_anim_properties.vis_track_entries.add()
    sap.name = 'Blink'
    sap.value = True
    sap_action = bpy.data.actions.new(f'{rig.name} {source.name} SAP Data')
    compat.assign_action(rig.data.animation_data_create(), sap_action)
    rig.data.keyframe_insert(sap.path_from_id('value'), frame=1)

    # Add a separate strip. Rotate Animation copies the base clip and retains this overlay.
    overlay = source.copy()
    track = anim.nla_tracks.new()
    strip = track.strips.new('Overlay', 1, overlay)
    strip.blend_type = 'ADD'
    strip.action_slot = overlay.slots[slot.identifier]
    scene.frame_set(2, subframe=0.25)
    previous_actions = set(bpy.data.actions)
    assert bpy.ops.sub.rotate_animation(angle=math.pi / 2) == {'FINISHED'}
    new_actions = set(bpy.data.actions) - previous_actions
    output = next(action for action in new_actions if not action.name.endswith('SAP Data'))
    output_sap = bpy.data.actions[f'{rig.name} {output.name} SAP Data']
    assert output.use_fake_user and output_sap.use_fake_user and output_sap != sap_action
    assert len(new_actions) == 2
    assert anim.action == source and anim.action_slot == slot and anim.use_nla
    assert strip.action == overlay and strip.blend_type == 'ADD'
    assert rig.data.animation_data.action == sap_action
    assert (scene.frame_current, scene.frame_subframe) == (2, 0.25)
    assert curves(source, slot) == keyed_before
    rotated_slot = output.slots[slot.identifier]
    rotated_keys = curves(output, rotated_slot)
    for key in keyed_before:
        if 'Trans' in key[0] or 'Throw' in key[0]:
            assert rotated_keys[key] == keyed_before[key]

    anim.use_nla = False
    for frame in (1, 2, 3):
        anim.action, anim.action_slot = source, slot
        scene.frame_set(frame)
        original = {name: rig.pose.bones[name].matrix.copy() for name in ('Waist', 'HandIK', 'Hand', 'Throw', 'Trans')}
        center = rig.pose.bones['Hip'].head.copy()
        turn = Matrix.Translation(center) @ Matrix.Rotation(math.pi / 2, 4, 'Z') @ Matrix.Translation(-center)
        anim.action, anim.action_slot = output, rotated_slot
        scene.frame_set(frame)
        for name in ('Waist', 'HandIK', 'Hand'):
            expected = turn @ original[name]
            actual = rig.pose.bones[name].matrix
            assert (actual.translation - expected.translation).length < 1e-5, name
            assert abs(actual.to_quaternion().dot(expected.to_quaternion())) > 0.99999, name
        for name in ('Throw', 'Trans'):
            assert (rig.pose.bones[name].matrix.translation - original[name].translation).length < 1e-5, name

    anim.action, anim.action_slot = source, slot
    scene.frame_set(2)
    single, _ = rotate.rotate_clip(context, rig, math.pi / 2, scope='CURRENT')
    anim.action, anim.action_slot = single, single.slots[slot.identifier]
    assert [f for f, _ in curves(single, anim.action_slot)[('pose.bones["HandIK"].location', 0)]] == [1, 2, 3]
    for frame, expected in ((1, (2, 0, 2)), (2, (2, 1, 2)), (3, (4, 0, 2))):
        scene.frame_set(frame)
        assert (rig.pose.bones['HandIK'].head - Vector(expected)).length < 1e-5


def check_bake():
    source_rig = make_rig('Face Rig', [
        ('Head', None, (0, 0, 0)), ('JawSrc', 'Head', (0, 0, 0)), ('LipSrc', 'Head', (0, 0, 0)),
    ])
    target = make_rig('Smash Rig', [('Head', None, (0, 0, 0)), ('Jaw', 'Head', (0, 0, 0))])
    source_rig.location.x = -12
    target.location.x = 6
    mesh = bpy.data.meshes.new('Face')
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])
    uv = mesh.uv_layers.new(name='map1')
    uv.data.foreach_set('uv', (0, 0, 1, 0, 0, 1))
    mesh.normals_split_custom_set([(0, 0, 1)] * 3)
    face = bpy.data.objects.new('Face', mesh)
    scene.collection.objects.link(face)
    face.parent = source_rig
    original_mat = bpy.data.materials.new('Original Material')
    override_mat = bpy.data.materials.new('Override Material')
    mesh.materials.append(original_mat)
    face.material_slots[0].link = 'OBJECT'
    face.material_slots[0].material = override_mat
    for name, weight in (('Head', 0.25), ('JawSrc', 0.5), ('LipSrc', 0.25)):
        face.vertex_groups.new(name=name).add((0, 1, 2), weight, 'REPLACE')
    face.modifiers.new('Armature', 'ARMATURE').object = source_rig
    for frame in (1, 2):
        source_rig.pose.bones['JawSrc'].location.z = 2 * frame
        source_rig.pose.bones['JawSrc'].keyframe_insert('location', frame=frame)
    anim = source_rig.animation_data
    original, original_slot = anim.action, anim.action_slot
    alternate_slot = original.slots.new('OBJECT', 'Second Pose')
    anim.action_slot = alternate_slot
    source_rig.pose.bones['JawSrc'].location.z = 8
    source_rig.pose.bones['JawSrc'].keyframe_insert('location', frame=2)
    source_rig['slot_only'] = 7.0
    source_rig.keyframe_insert('["slot_only"]', frame=2)
    anim.action_slot = original_slot
    source_rig['slot_only'] = 0.5

    sap = target.data.sub_anim_properties.vis_track_entries.add()
    sap.name = 'Blink'
    sap.value = True
    scene.frame_set(1, subframe=0.25)
    settings = scene.sub_vis_mesh_bake
    settings.source, settings.target = face, target
    settings.remaps = 'JawSrc=Jaw'
    for name, slot_name, frame in (('Blink', original_slot.identifier, 1), ('BlinkWide', alternate_slot.identifier, 2)):
        assert bpy.ops.sub.vis_mesh_bake_row() == {'FINISHED'}
        row = settings.rows[-1]
        row.name, row.action, row.slot, row.frame = name, original, slot_name, frame
    assert bpy.ops.sub.vis_mesh_bake() == {'FINISHED'}
    assert anim.action == original and anim.action_slot == original_slot
    assert source_rig['slot_only'] == 0.5
    assert (scene.frame_current, scene.frame_subframe) == (1, 0.25)
    assert len(target.data.sub_anim_properties.vis_track_entries) == 1
    assert mesh.vertices[0].co.z == 0 and len(face.vertex_groups) == 3

    for name, expected_z in (('BlinkShape', 1), ('BlinkWideShape', 4)):
        baked = bpy.data.objects[name]
        assert baked.parent == target and baked.modifiers[0].object == target
        assert baked.data.uv_layers.get('map1') and baked.data.has_custom_normals
        assert baked.material_slots[0].material == override_mat
        assert math.isclose(baked.data.vertices[0].co.z, expected_z, abs_tol=1e-5)
        assert math.isclose(baked.matrix_world.translation.x, 6, abs_tol=1e-5)
        assert {baked.vertex_groups[g.group].name: g.weight for g in baked.data.vertices[0].groups} == {'Head': 0.5, 'Jaw': 0.5}
    assert len(bpy.data.objects['BlinkShape'].animation_data.drivers) == 2

    # Real .numshb export validates the finished mesh's attributes and weights.
    scene.sub_scene_properties.model_export_arma = target
    reports = []
    reporter = SimpleNamespace(report=lambda level, message: reports.append((level, message)))
    with tempfile.TemporaryDirectory() as out:
        model.export_model(reporter, context, out, include_numdlb=False, include_numshb=True,
                           include_numshexb=False, include_nusktb=False, include_numatb=False,
                           include_nuhlpb=False, include_nutexb=False, linked_nusktb_settings='NO_LINK',
                           optimize_mesh_weights='DISABLED', armature_position='REST',
                           apply_modifiers='APPLY_MODIFIERS', split_shape_keys='IGNORE_SHAPE_KEYS',
                           ignore_underscore_meshes='NONE')
        output = Path(out) / 'model.numshb'
        assert output.exists(), reports
        exported = ssbh.mesh_data.read_mesh(str(output))
        assert {obj.name for obj in exported.objects} == {'BlinkShape', 'BlinkWideShape'}
        for obj in exported.objects:
            assert {bone.bone_name for bone in obj.bone_influences} == {'Head', 'Jaw'}

    # Invalid later rows are preflighted before creating earlier outputs.
    before = set(bpy.data.objects), set(bpy.data.meshes)
    try:
        bake.bake_vis_meshes(context, face, target, [('Valid', original, '', 1), ('Bad', original, 'Unknown', 1)])
    except ValueError:
        pass
    else:
        raise AssertionError('An unknown slot was accepted')
    assert before == (set(bpy.data.objects), set(bpy.data.meshes))
    original_remap = bake._remapped_weights
    with patch.object(bake, '_remapped_weights', side_effect=[
        original_remap(bpy.data.objects['BlinkShape'].data, {0: 'Head', 1: 'Jaw'}, 'Head', False),
        RuntimeError('Injected later bake failure'),
    ]):
        try:
            bake.bake_vis_meshes(context, face, target, [('Valid', original, '', 1), ('Bad', original, '', 2)])
        except RuntimeError as exc:
            assert 'Injected later bake failure' in str(exc), str(exc)
        else:
            raise AssertionError('The injected failure did not propagate')
    assert before == (set(bpy.data.objects), set(bpy.data.meshes))
    assert anim.action == original and anim.action_slot == original_slot


def check_animation_layers():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
    import anim_layers_fixture as F
    if F.anim_layers_path() is None:
        return
    F.register_anim_layers()
    rig, base, sap = F.build_armature('Layered Rig', 'Base Motion')
    F.enable_layers(rig, 1)
    rotate.data_layers.sync(rig, force=True)

    def state():
        return tuple((anim.action, anim.action_slot, anim.use_nla, anim.use_tweak_mode,
                      [(track.name, track.mute, [
                          (strip.action, strip.action_slot, strip.blend_type)
                          for strip in track.strips
                      ]) for track in anim.nla_tracks])
                     for anim in (rig.animation_data, rig.data.animation_data))

    before = state()
    assert rotate._base_clip(rig)[0] == base
    data_base = rotate._base_data_clip(rig, base)
    output, _ = rotate.rotate_clip(context, rig, math.pi / 2, pivot='Root', locked=('Root',))
    assert output.name.startswith('Base Motion')
    assert state() == before
    assert data_base is not None
    output_sap = bpy.data.actions[f'{rig.name} {output.name} SAP Data']
    assert curves(output_sap, output_sap.slots[0]) == curves(data_base, data_base.slots[0])


check_rotation()
check_bake()
check_animation_layers()
print('VIS MESH BAKE AND ROTATE ANIMATION PASSED')
