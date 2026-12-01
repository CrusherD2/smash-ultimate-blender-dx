"""Native material and visibility overlays with Animation Layers unavailable."""
import importlib
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

export = importlib.import_module(MODULE + '.source.anim.export_anim')
data_overlay = importlib.import_module(MODULE + '.source.anim.data_overlay')
anim_data = importlib.import_module(MODULE + '.source.anim.anim_data')
compat = importlib.import_module(MODULE + '.source.core.blender_compat')

assert not hasattr(bpy.types.Object, 'Anim_Layers')
source, _, _ = F.build_armature('EffectSource', 'Effects')
F.key_sap(source, lambda frame: False, lambda frame: .42)
rig, motion, sap_action = F.build_armature('OverlayTarget', 'Original')
data_anim = rig.data.animation_data
scene = bpy.context.scene


def sample(frame):
    scene.frame_set(frame)
    evaluated = rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
    sap = evaluated.data.sub_anim_properties
    return sap.vis_track_entries[0].value, round(sap.mat_tracks[0].properties[0].custom_vector[0], 4)


def export_data(obj, path, start, end):
    export.export_model_anim_fast(bpy.context, F.reporter(), obj, str(path), False, True, True, start, end)


with TemporaryDirectory() as temp:
    root = Path(temp)
    effect_path = root / 'effects.nuanmb'
    export_data(source, effect_path, 1, 10)
    ssp = scene.sub_scene_properties
    main_folder = ssp.animation_import_folder_path
    assert bpy.ops.sub.ssbh_animation_folder_selector(directory=str(root), overlay=True) == {'FINISHED'}
    assert ssp.animation_import_folder_path == main_folder
    browser = ssp.data_overlay_browser
    assert len(browser.animation_import_files) == 1
    bpy.ops.sub.toggle_animation_import_selection(index=0, overlay=True)
    assert browser.animation_import_files[0].selected
    browser.start_frame = 3
    ui_log = F.draw_panel('SUB_PT_data_overlays')
    assert any(call[0] == 'template_list' and 'data_overlays' in call[1] for call in ui_log)
    original_range = scene.frame_start, scene.frame_end
    assert bpy.ops.sub.import_selected_data_overlays() == {'FINISHED'}
    assert rig.animation_data.action == motion
    assert not rig.animation_data.nla_tracks
    assert (scene.frame_start, scene.frame_end) == original_range
    assert data_overlay.base_action(data_anim) == sap_action
    track, = data_overlay.overlay_tracks(data_anim)
    assert track.strips[0].frame_start == 3
    assert sample(2) == (True, .2)
    assert sample(3) == (False, .42)
    assert sample(12) == (False, .42)
    assert sample(13) == (False, 1.0)
    track.mute = True
    assert sample(3) == (True, .3)
    track.mute = False

    output = root / 'export.nuanmb'
    export_data(rig, output, 2, 4)
    exported = F.read_anim(output)
    assert F.node_values(exported, 'Visibility', 'EyeL') == [True, False, False]
    values = F.node_values(exported, 'Material', 'EyeL', 'CustomVector31')
    assert [round(v[0], 4) for v in values] == [.2, .42, .42]

    other = motion.copy()
    other_sap = sap_action.copy()
    other_sap.name = f'{rig.name} {other.name} SAP Data'
    compat.assign_action(rig.animation_data, other)
    anim_data.sync_sap_action_handler(scene)
    assert data_overlay.base_action(data_anim) == other_sap
    assert sample(3) == (False, .42)

    ssp.action_export_list.clear()
    entry = ssp.action_export_list.add()
    entry.name, entry.action, entry.export = motion.name, motion, True
    for apply_layers, expected in ((False, .3), (True, .42)):
        ssp.anim_batch_apply_layers = apply_layers
        batch = root / f'batch_{apply_layers}'
        batch.mkdir()
        assert bpy.ops.sub.batch_export_anim(directory=str(batch), first_blender_frame=3, use_auto_range=False) == {'FINISHED'}
        values = F.node_values(F.read_anim(next(batch.glob('*.nuanmb'))), 'Material', 'EyeL', 'CustomVector31')
        assert round(values[0][0], 4) == expected
        assert rig.animation_data.action == other
        assert data_overlay.base_action(data_anim) == other_sap
        assert sample(3) == (False, .42)

    # Single-file entry point and applying layers in stack order.
    assert bpy.ops.sub.import_animation_data_layer(filepath=str(effect_path), start_frame=5) == {'FINISHED'}
    first, second = data_overlay.overlay_tracks(data_anim)
    assert first == track and second.strips[0].frame_start == 5
    assert bpy.ops.sub.remove_data_overlay(track_name=second.name) == {'FINISHED'}
    assert bpy.ops.sub.remove_data_overlay(track_name=track.name) == {'FINISHED'}
    assert data_anim.action == other_sap and not data_anim.nla_tracks
    assert sample(3) == (True, .3)

    # A single-frame clip on a rig with no active SAP action lasts one frame.
    single = root / 'one_frame.nuanmb'
    export_data(source, single, 1, 1)
    original_track = data_anim.nla_tracks.new()
    original_track.strips.new(other_sap.name, 1, other_sap)
    data_anim.action = None
    data_anim.use_nla = False
    sap = rig.data.sub_anim_properties
    sap.vis_track_entries[0].value = True
    sap.mat_tracks[0].properties[0].custom_vector[0] = .75
    assert bpy.ops.sub.import_animation_data_layer(filepath=str(single), start_frame=3) == {'FINISHED'}
    assert original_track.mute
    assert sample(3) == (False, .42)
    track, = data_overlay.overlay_tracks(data_anim)
    outside = sample(4)
    assert outside == (True, .75), (outside, track.strips[0].frame_end, tuple(track.strips[0].action.frame_range))
    assert bpy.ops.sub.remove_data_overlay(track_name=track.name) == {'FINISHED'}
    assert not data_anim.use_nla and not original_track.mute and data_anim.action is None

    # Native tracks and the browser survive saving and reopening the project.
    assert bpy.ops.sub.import_animation_data_layer(filepath=str(single), start_frame=3) == {'FINISHED'}
    outside = sample(4)
    assert outside == (True, .75), outside
    blend_path = str(root / 'overlay.blend')
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    bpy.ops.wm.open_mainfile(filepath=blend_path)
    scene = bpy.context.scene
    rig = bpy.data.objects['OverlayTarget']
    assert scene.sub_scene_properties.data_overlay_browser.animation_import_folder_path == str(root)
    assert sample(3) == (False, .42)
    outside = sample(4)
    assert outside == (True, .75), outside

print('native material and visibility overlays: OK')
