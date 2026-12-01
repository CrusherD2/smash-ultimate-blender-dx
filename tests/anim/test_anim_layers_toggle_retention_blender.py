"""Turning off Animation Layers preserves every companion action and key."""
import importlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

if F.anim_layers_path() is None:
    print('SKIP: set SUB_ANIM_LAYERS_PATH to an Animation Layers folder to run this test')
    raise SystemExit(0)
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
F.register_anim_layers()
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
layers = importlib.import_module(MODULE + '.source.anim.layers.data_layers')
overlay = importlib.import_module(MODULE + '.source.anim.data_overlay')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
rig, _, base = F.build_armature()
F.enable_layers(rig, 2)


def add_data_action(name, offset, target):
    action = bpy.data.actions.new(name)
    for path, value in ((F.SAP_VIS_PATH, offset % 2), (F.SAP_MAT_PATH, offset / 10)):
        curve = curves.new_fcurve(action, path, id_type='ARMATURE')
        curve.keyframe_points.insert(1, value)
        curve.keyframe_points.insert(5, 1 - value)
        curve.update_autoflags(rig.data)
    if target is not None:
        layers.set_layer_data_action(rig, target, action)
    return action


add_data_action('Upper Data One', 1, 1)
add_data_action('Upper Data Two', 2, 2)
edited_slot = base.slots.new('ARMATURE', name='EditedSAP')
bag = base.layers[0].strips[0].channelbag(edited_slot, ensure=True)
for path, value in ((F.SAP_VIS_PATH, 0), (F.SAP_MAT_PATH, .77)):
    curve = bag.fcurves.new(path)
    curve.keyframe_points.insert(1, value)
    curve.keyframe_points.insert(6, value)
    curve.update_autoflags(rig.data)
layers.tagged_tracks(rig.data)[0].strips[0].action_slot = edited_slot


def curve_keys(fc):
    return fc.data_path, fc.array_index, tuple(tuple(key.co) for key in fc.keyframe_points)


def action_keys(action):
    if not action.slots:
        return {'legacy': sorted(curve_keys(fc) for fc in curves.get_all_action_fcurves(action, 'ARMATURE'))}
    by_slot = {}
    for slot in action.slots:
        channelbags = (strip.channelbag(slot) for layer in action.layers for strip in layer.strips)
        by_slot[slot.identifier] = sorted(curve_keys(fc) for bag in channelbags if bag is not None for fc in bag.fcurves)
    return by_slot


def key_state():
    return {
        (layers.track_uid(track), layers.is_vis_track(track)): [
            (strip.action.name, getattr(getattr(strip, 'action_slot', None), 'identifier', None),
             action_keys(strip.action))
            for strip in track.strips
        ]
        for track in layers.tagged_tracks(rig.data)
    }


expected = key_state()
assert len(expected) == 5 and all(any(entries[0][2].values()) for entries in expected.values())

with TemporaryDirectory() as temp:
    root = Path(temp)

    def reopen(name):
        global rig
        path = str(root / f'{name}.blend')
        bpy.ops.wm.save_as_mainfile(filepath=path)
        bpy.ops.wm.open_mainfile(filepath=path)
        rig = bpy.data.objects['LayerRig']

    compat.set_integration_setting(False)
    bpy.context.scene.frame_set(2)
    assert key_state() == expected
    reopen('integration-disabled')
    assert key_state() == expected
    compat.set_integration_setting(True)
    layers.sync(rig, force=True)
    assert key_state() == expected

    for with_overlay in (False, True):
        if with_overlay:
            overlay.install(rig.data, add_data_action('Independent overlay', 9, None), 3)
        rig.als.turn_on = False
        layers.sync(rig, force=True)
        assert key_state() == expected
        reopen(f'rig-disabled-{with_overlay}')
        assert not rig.als.turn_on
        assert key_state() == expected
        if with_overlay:
            assert rig.data.animation_data.use_nla
            assert len(overlay.overlay_tracks(rig.data.animation_data)) == 1
        else:
            assert not rig.data.animation_data.use_nla
            assert rig.data.animation_data.action.name == 'LayerRig a00wait1 SAP Data'
            assert rig.data.animation_data.action_slot.identifier.endswith('EditedSAP')
            bpy.context.scene.frame_set(2)
            evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
            sap = evaluated.data.sub_anim_properties
            assert not sap.vis_track_entries[0].value
            assert abs(sap.mat_tracks[0].properties[0].custom_vector[0] - .77) < 1e-5
        rig.als.turn_on = True
        layers.sync(rig, force=True)
        assert key_state() == expected

    native, = overlay.overlay_tracks(rig.data.animation_data)
    overlay.remove(rig.data, native.name)
    rig.als.turn_on = False
    layers.sync(rig, force=True)
    replacement = add_data_action('Edited with Animation Layers off', 4, None)
    rig.data.animation_data.action = replacement
    rig.als.turn_on = True
    layers.sync(rig, force=True)
    restored = key_state()
    base_track = layers.tagged_tracks(rig.data)[0]
    base_key = (layers.track_uid(base_track), False)
    assert base_track.strips[0].action == replacement
    assert {key: state for key, state in restored.items() if key != base_key} == {
        key: state for key, state in expected.items() if key != base_key
    }
    reopen('re-enabled-after-edit')
    assert key_state() == restored
    assert bpy.data.actions['LayerRig a00wait1 SAP Data'].use_fake_user

print('Animation Layers toggle retained all material and visibility keys')
