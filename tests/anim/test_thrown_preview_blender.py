"""Paired imports use the existing action pipeline and keep the link out of exports."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

anim = importlib.import_module(MODULE + '.source.anim.import_anim')
export = importlib.import_module(MODULE + '.source.anim.export_anim')
preview = importlib.import_module(MODULE + '.source.anim.throw_preview')
raw_rig = importlib.import_module(MODULE + '.source.anim.raw_rig')


def make_armature(name):
    bpy.ops.object.armature_add()
    obj = bpy.context.object
    obj.name = name
    bpy.ops.object.mode_set(mode='EDIT')
    obj.data.edit_bones[0].name = 'Rot'
    throw = obj.data.edit_bones.new('Throw')
    throw.head, throw.tail = (0, 0, 2), (0, 1, 2)
    bpy.ops.object.mode_set(mode='OBJECT')
    return obj


def key(bone, frames):
    for frame, position in frames:
        bone.location = position
        bone.keyframe_insert('location', frame=frame)
        bone.keyframe_insert('rotation_quaternion', frame=frame)


attacker = make_armature('Attacker')
victim = make_armature('Victim')
attacker.location = (3, 4, 5)
victim.location = (-2, 1, 0)
key(attacker.pose.bones['Throw'], [(1, (1, 2, 3)), (4, (5, 6, 7))])
key(victim.pose.bones['Rot'], [(1, (1, 0, 0)), (3, (2, 0, 0))])
reports = []
operator = SimpleNamespace(report=lambda level, message: reports.append((level, message)))
context = bpy.context


def write(armature, path, last):
    export.export_model_anim_fast(context, operator, armature, str(path), True, False, False, 1, last)


with TemporaryDirectory() as folder:
    throw = Path(folder, 'a00throwhi.nuanmb')
    thrown = Path(folder, 'a00thrownhi.nuanmb')
    write(attacker, throw, 4)
    write(victim, thrown, 3)
    victim.sub_make_thrown = True
    victim.sub_thrown_attacker = attacker
    link = victim.pose.bones['Rot'].constraints[preview.CONSTRAINT_NAME]
    assert link.subtarget == 'Throw' and link.target == attacker
    assert not preview.poll_attacker(attacker, victim)
    assert not preview.poll_attacker(victim, victim)
    context.scene.frame_set(3)
    graph = context.evaluated_depsgraph_get()
    a, v = (obj.evaluated_get(graph) for obj in (attacker, victim))
    actual = v.matrix_world @ v.pose.bones['Rot'].matrix
    expected = a.matrix_world @ a.pose.bones['Throw'].matrix
    assert (actual.translation - expected.translation).length < 1e-5
    comparison = Path(folder, 'linked_export.nuanmb')
    write(victim, comparison, 3)
    assert comparison.read_bytes() == thrown.read_bytes()
    assert not link.mute
    snapshot = raw_rig.capture(victim)
    assert 'sub_make_thrown' not in snapshot['object_props']
    assert 'sub_make_thrown' not in snapshot['object_addon']
    assert all(record['name'] != preview.CONSTRAINT_NAME
               for bone in snapshot['bones'] for record in bone['constraints'])

    attacker[anim.ANIM_FOLDER_KEY] = folder
    before = [obj.animation_data.action for obj in (attacker, victim)]
    assert anim.import_animation_file(context, operator, attacker, str(throw), True, False, False, 1)
    assert context.object == victim and context.mode == 'OBJECT'
    assert context.scene.frame_end == 4
    assert all(obj.animation_data.action != action for obj, action in zip((attacker, victim), before))
    before = [obj.animation_data.action for obj in (attacker, victim)]
    assert anim.import_animation_file(context, operator, victim, str(thrown), True, False, False, 1)
    assert all(obj.animation_data.action != action for obj, action in zip((attacker, victim), before))
    assert not victim.pose.bones['Rot'].constraints[preview.CONSTRAINT_NAME].mute

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
    import anim_layers_fixture as layers_fixture
    if layers_fixture.anim_layers_path() is not None:
        layers_fixture.register_anim_layers()
        layers = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
        for obj in (attacker, victim):
            layers_fixture.enable_layers(obj, 1)
        bases = [layers.layer_strip(obj, 0).action for obj in (attacker, victim)]
        context.scene.sub_scene_properties.anim_import_layer_target = 'NEW'
        assert anim.import_animation_file(context, operator, attacker, str(throw), True, False, False, 1)
        for obj, base, expected_name in zip((attacker, victim), bases, (throw.stem, thrown.stem)):
            assert obj.als.turn_on and len(obj.Anim_Layers) == 3
            assert layers.layer_strip(obj, 0).action == base
            assert expected_name in layers.layer_strip(obj, 2).action.name
        print('PAIRED THROW IMPORT INTO ANIMATION LAYERS PASSED')

victim.sub_make_thrown = False
assert not victim.pose.bones['Rot'].constraints
print('PAIRED THROW PREVIEW AND EXPORT PASSED')
