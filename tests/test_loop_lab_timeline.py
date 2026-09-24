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


def test_reconcile_weights():
    assert timeline.reconcile_window(1, 21, 0.2) == 4
    assert timeline.reconcile_window(1, 3, 0.01) == 1
    assert timeline.reconcile_weight(17, 21, 4) == 0.0
    assert timeline.reconcile_weight(21, 21, 4) == 1.0
    assert timeline.reconcile_weight(19, 21, 4) == 0.5
    assert 0.0 < timeline.reconcile_weight(18, 21, 4) < 0.5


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
