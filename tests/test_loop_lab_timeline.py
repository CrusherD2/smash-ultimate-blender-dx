"""Pure Python tests for Loop Lab preview timelines.

python -m pytest tests/test_loop_lab_timeline.py
"""
import importlib.util
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'loop_lab_timeline', ROOT / 'source' / 'anim' / 'loop_lab' / 'timeline.py')
timeline = importlib.util.module_from_spec(spec)
sys.modules['loop_lab_timeline'] = timeline
spec.loader.exec_module(timeline)


def test_cycles_skip_duplicate_seam_frame():
    assert timeline.cycle_source_frames(1, 4, 3) == [1, 2, 3, 4, 2, 3, 4, 2, 3, 4]
    frames = timeline.cycle_source_frames(1, 21, 3)
    assert len(frames) == 20 * 3 + 1
    assert timeline.cycle_seams(1, 21, 3) == [21, 41]


def test_transition_with_blend():
    plan = timeline.transition_frames(1, 3, 1, 6, 4)
    assert [(f.a_frame, f.b_frame) for f in plan[:3]] == [(1, None), (2, None), (3, None)]
    blend = plan[3:]
    assert [f.weight for f in blend] == [0.25, 0.5, 0.75, 1.0, 1.0, 1.0]
    assert [f.b_frame for f in blend] == [1, 2, 3, 4, 5, 6]
    assert [f.a_frame for f in blend] == [3, 3, 3, None, None, None]


def test_hard_cut_has_no_frozen_frames():
    plan = timeline.transition_frames(1, 3, 1, 4, 0)
    assert [f.weight for f in plan[3:]] == [1.0] * 4
    assert all(f.a_frame is None for f in plan[3:])


def test_blend_length_priority():
    assert timeline.blend_length(0, 6, False) == 6
    assert timeline.blend_length(3, 6, False) == 3
    assert timeline.blend_length(3, 6, True) == 0
    assert timeline.blend_length(0, None, False) == 0


def test_reconcile_window():
    assert timeline.reconcile_window(1, 21, 0.2) == 4
    assert timeline.reconcile_window(1, 3, 0.01) == 1
    assert timeline.window_position(17, 21, 4) == 0.0
    assert timeline.window_position(19, 21, 4) == 0.5
    assert timeline.window_position(21, 21, 4) == 1.0


def test_seam_correction_hits_pose_and_speed():
    # Correct by -30 at the last frame while making the frame before it land
    # at -28.5 (so speed into the seam matches speed out of it).
    delta, before_end, window = -30.0, -28.5, 4
    slope = timeline.seam_slope_term(delta, before_end, window)
    assert timeline.seam_correction(delta, slope, 0.0) == 0.0
    assert math.isclose(timeline.seam_correction(delta, slope, 1.0), delta)
    assert math.isclose(timeline.seam_correction(delta, slope, 0.75), before_end)
    # Starts flat, so nothing lurches where the fade begins.
    step = 1e-6
    assert abs(timeline.seam_correction(delta, slope, step) / step) < 1e-2


def test_seam_correction_with_one_frame_window_is_plain_offset():
    slope = timeline.seam_slope_term(5.0, 123.0, 1)
    assert slope == 0.0
    assert timeline.seam_correction(5.0, slope, 1.0) == 5.0


def test_slerp_midpoint_and_shortest_path():
    def quat_z(degrees):
        half = math.radians(degrees) / 2
        return (math.cos(half), 0.0, 0.0, math.sin(half))
    mid = timeline.slerp(quat_z(30), quat_z(90), 0.5)
    assert all(math.isclose(p, q, abs_tol=1e-9) for p, q in zip(mid, quat_z(60)))
    flipped = tuple(-v for v in quat_z(90))
    mid = timeline.slerp(quat_z(30), flipped, 0.5)
    angle = math.degrees(2 * math.acos(abs(mid[0])))
    assert math.isclose(angle, 60.0, abs_tol=1e-6)
    assert timeline.lerp((0.0, 2.0), (2.0, 4.0), 0.25) == (0.5, 2.5)


def test_presets_prefer_exact_motion_names():
    names = ['a00wait1', 'a00wait2', 'b00walkslow', 'c00dash', 'c01run', 'c01runbrake',
             'LoopLab_Preview', 'LabRig a00wait1 SAP Data', 'fallaerial', 'e00fall',
             'landingheavy', 'attack11']
    assert timeline.pick_preset(names, 'WAIT_WALK') == ('a00wait1', 'b00walkslow')
    assert timeline.pick_preset(names, 'DASH_RUN') == ('c00dash', 'c01run')
    assert timeline.pick_preset(names, 'FALL_LANDING') == ('e00fall', 'landingheavy')
    assert timeline.pick_preset(names, 'ATTACK_WAIT') == ('attack11', 'a00wait1')
    assert timeline.pick_preset(['a00wait1'], 'WALK_DASH') == (None, None)
    assert set(timeline.PRESET_LABELS) == set(timeline.PRESETS)


def test_cycle_index_counts_completed_loops():
    # Frames 1..5 repeated 3 times: preview offsets 0..12.
    assert [timeline.cycle_index(offset, 1, 5) for offset in (0, 4, 5, 8, 9, 12)] == [0, 0, 1, 1, 2, 2]


def test_aerial_fall_preset():
    names = ['c05attackairf', 'c05attackairn', 'c05attackairlw', 'e00fall', 'e01fallaerial', 'a00wait1']
    assert timeline.pick_preset(names, 'AERIAL_FALL') == ('c05attackairn', 'e00fall')
    # Any aerial will do when there is no neutral air; fall_aerial when plain fall is missing.
    assert timeline.pick_preset(['c05attackairlw', 'e01fallaerial'], 'AERIAL_FALL') == ('c05attackairlw', 'e01fallaerial')
    assert timeline.PRESET_LABELS['AERIAL_FALL'] == 'Aerial → Fall'
