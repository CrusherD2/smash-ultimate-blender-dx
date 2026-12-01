"""Dash -> Run switch point and root-motion carry-over in Loop Lab previews.

Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_transitions_blender.py
"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
from loop_lab_fixture import build_broken_loop

ui = importlib.import_module(MODULE + '.source.anim.loop_lab.ui')
preview = importlib.import_module(MODULE + '.source.anim.loop_lab.preview')
scene = bpy.context.scene
settings = scene.sub_loop_lab

arma, _wait, _sap = build_broken_loop()
bpy.context.view_layer.objects.active = arma
bpy.ops.object.mode_set(mode='EDIT')
trans = arma.data.edit_bones.new('Trans')
trans.head, trans.tail = (0, 0, 0), (0, 0.5, 0)
bpy.ops.object.mode_set(mode='OBJECT')


def keyed_trans(name, end, step):
    """Trans travels step per frame along Y from frame 1 to end."""
    action = bpy.data.actions.new(name)
    arma.animation_data.action = action
    bone = arma.pose.bones['Trans']
    for frame in range(1, end + 1):
        bone.location = (0.0, step * frame, 0.0)
        bone.keyframe_insert('location', frame=frame)
    return action


def trans_y(frame):
    scene.frame_set(frame)
    return arma.pose.bones['Trans'].location.y


dash = keyed_trans('c00dash', 21, 0.1)     # Trans y = 0.1 * frame
run = keyed_trans('c01run', 11, 0.05)      # Trans y = 0.05 * frame
arma.animation_data.action = dash

# --- Dash -> Run switches at the Dash To Run marker, not the cancel frame.
dash.pose_markers.new('Cancel Frame').frame = 5
dash.pose_markers.new(preview.DASH_TO_RUN_MARKER).frame = 11
preview.bake_transition(scene, arma, dash, run, preview.DASH_TO_RUN_MARKER, 0, True)
assert (scene.frame_start, scene.frame_end) == (1, 22), (scene.frame_start, scene.frame_end)

# --- Without the Move flag the next motion starts from its own root position.
assert math.isclose(trans_y(12), 0.05, abs_tol=1e-5), trans_y(12)

# --- With the Move flag, B continues from where A's Trans was at the switch.
dash.sub_motion.flag_move = True
dash.sub_motion.synced = True
preview.bake_transition(scene, arma, dash, run, preview.DASH_TO_RUN_MARKER, 0, True)
assert math.isclose(trans_y(11), 1.1, abs_tol=1e-5), trans_y(11)          # last dash frame
assert math.isclose(trans_y(12), 1.1 + 0.05, abs_tol=1e-5), trans_y(12)   # run frame 1, carried over
assert math.isclose(trans_y(22), 1.1 + 0.55, abs_tol=1e-5), trans_y(22)

# Blended transitions carry over too: halfway through a 2-frame blend from the
# frozen dash pose (1.1) toward run frame 1 shifted by 1.1 (1.15).
preview.bake_transition(scene, arma, dash, run, preview.DASH_TO_RUN_MARKER, 2, False)
assert math.isclose(trans_y(12), 1.1 + 0.5 * 0.05, abs_tol=1e-5), trans_y(12)

# --- Cycles of a Move loop keep travelling instead of snapping back each loop.
preview.bake_cycles(scene, arma, dash, 2)
assert math.isclose(trans_y(21), 2.1, abs_tol=1e-5), trans_y(21)
assert math.isclose(trans_y(22), 0.2 + 2.0, abs_tol=1e-5), trans_y(22)     # cycle 2, source frame 2
assert math.isclose(trans_y(41), 2.1 + 2.0, abs_tol=1e-5), trans_y(41)
preview.exit_preview(scene)
assert arma.animation_data.action == dash

# --- Operators: the preset picks the Dash -> Run switch point, and reading the
# ACMD places the marker (download replaced so the test never touches the network).
calls = []
def fake_resolve(motion_folder, source_folder=''):
    calls.append((motion_folder, source_folder))
    return 11.0, 'Dash.txt'
ui.acmd.resolve_dash_to_run = fake_resolve

assert bpy.ops.sub.loop_lab_preset(preset='DASH_RUN') == {'FINISHED'}
assert settings.action_a == dash and settings.action_b == run
assert settings.transition_point == 'DASH_TO_RUN'

dash.pose_markers.remove(dash.pose_markers[preview.DASH_TO_RUN_MARKER])
assert bpy.ops.sub.loop_lab_read_dash_to_run() == {'FINISHED'}
assert dash.pose_markers[preview.DASH_TO_RUN_MARKER].frame == 11      # action start 1 + index 10

# Preview Transition reads the ACMD by itself when the marker is missing.
dash.pose_markers.remove(dash.pose_markers[preview.DASH_TO_RUN_MARKER])
settings.hard_cut = True
assert bpy.ops.sub.loop_lab_preview_transition() == {'FINISHED'}
assert dash.pose_markers[preview.DASH_TO_RUN_MARKER].frame == 11
assert len(calls) == 2
assert bpy.ops.sub.loop_lab_exit_preview() == {'FINISHED'}

# Setting the marker by hand at the current frame.
arma.animation_data.action = dash
scene.frame_set(9)
assert bpy.ops.sub.loop_lab_set_dash_to_run_marker() == {'FINISHED'}
assert dash.pose_markers[preview.DASH_TO_RUN_MARKER].frame == 9

print('loop lab transitions OK')
