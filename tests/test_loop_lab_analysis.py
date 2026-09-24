"""Pure Python tests for Loop Lab seam analysis.

python -m pytest tests/test_loop_lab_analysis.py
"""
import importlib.util
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'loop_lab_analysis', ROOT / 'source' / 'anim' / 'loop_lab' / 'analysis.py')
analysis = importlib.util.module_from_spec(spec)
sys.modules['loop_lab_analysis'] = analysis
spec.loader.exec_module(analysis)

BoneSample = analysis.BoneSample
ActionSamples = analysis.ActionSamples


def quat_z(degrees):
    half = math.radians(degrees) / 2
    return (math.cos(half), 0.0, 0.0, math.sin(half))


def spin(degrees_per_frame, frames=21):
    return [BoneSample((0.0, 0.0, 0.0), quat_z(degrees_per_frame * i), (1.0, 1.0, 1.0))
            for i in range(frames)]


def still(frames=21):
    return spin(0.0, frames)


def samples(**bones):
    frames = list(range(1, len(next(iter(bones.values()))) + 1))
    return ActionSamples(frames, bones, {name: 1.0 for name in bones})


def test_matching_ends_are_good():
    report = analysis.analyze(samples(Root=still()))
    assert report.verdict == 'GOOD'
    assert report.bones[0].score == 0.0


def test_rotation_mismatch_is_visible_and_ranked_first():
    report = analysis.analyze(samples(Root=still(), Arm=spin(1.5)))
    assert report.verdict == 'VISIBLE'
    assert report.bones[0].name == 'Arm'
    assert math.isclose(report.bones[0].rot_deg, 30.0, abs_tol=1e-6)
    assert report.score_of('Root') == 0.0


def test_minor_between_thresholds():
    # 2 degrees of 5 is a 0.4 score: above minor (0.25), below visible (1.0).
    frames = still()
    frames[-1] = BoneSample((0.0, 0.0, 0.0), quat_z(2.0), (1.0, 1.0, 1.0))
    frames[-2] = BoneSample((0.0, 0.0, 0.0), quat_z(2.0), (1.0, 1.0, 1.0))
    report = analysis.analyze(samples(Arm=frames))
    assert report.verdict == 'MINOR'


def test_location_is_relative_to_bone_length():
    moved = still()
    moved[-1] = BoneSample((0.02, 0.0, 0.0), quat_z(0.0), (1.0, 1.0, 1.0))
    moved[-2] = moved[-1]
    short = samples(Finger=moved)
    short.bone_lengths['Finger'] = 0.1          # 0.02 / 0.1 = 0.2 ratio -> visible
    long = samples(Hip=moved)
    long.bone_lengths['Hip'] = 10.0             # 0.002 ratio -> good
    assert analysis.analyze(short).verdict == 'VISIBLE'
    assert analysis.analyze(long).verdict == 'GOOD'


def test_velocity_reversal_detected_when_poses_match():
    # Swing up 10 frames then back down: ends match, but motion leaves the
    # seam going up and arrives going down, so the direction reverses.
    frames = [BoneSample((0.0, 0.0, 0.0), quat_z(3.0 * min(i, 20 - i)), (1.0, 1.0, 1.0))
              for i in range(21)]
    report = analysis.analyze(samples(Arm=frames))
    result = report.bones[0]
    assert result.rot_deg < 1e-6
    assert math.isclose(result.vel_deg, 6.0, abs_tol=1e-6)
    assert report.verdict == 'VISIBLE'


def test_constant_velocity_through_seam_is_clean():
    # A continuous spin: first/last differ, but velocity matches, so only the
    # rotation term fires, not the velocity term.
    report = analysis.analyze(samples(Arm=spin(1.5)))
    assert report.bones[0].vel_deg < 1e-6


def test_scale_only_counts_when_animated():
    frames = still()
    frames[-1] = BoneSample((0.0, 0.0, 0.0), quat_z(0.0), (1.2, 1.0, 1.0))
    frames[-2] = frames[-1]
    report = analysis.analyze(samples(Arm=frames))
    assert math.isclose(report.bones[0].scale, 0.2, abs_tol=1e-9)
    assert report.verdict == 'VISIBLE'
    assert analysis.analyze(samples(Arm=still())).bones[0].scale == 0.0


def test_visibility_and_material_jumps():
    data = samples(Root=still())
    data.vis = {'EyeL': [True] * 20 + [False], 'Body': [True] * 21}
    data.mat = {
        ('mat_tracks[0].properties[0].custom_float', 0): [0.0] * 10 + [1.0] * 11,   # ends differ
        ('mat_tracks[0].properties[1].custom_float', 0): [0.0, 1.0] * 10 + [0.0],   # ends match
    }
    report = analysis.analyze(data)
    assert report.vis_jumps == ['EyeL']
    assert [key for key, _delta in report.mat_jumps] == [('mat_tracks[0].properties[0].custom_float', 0)]


def test_too_short():
    assert analysis.analyze(samples(Root=still(2))).verdict == 'TOO_SHORT'


def test_loop_names():
    assert analysis.is_loop_name('a00wait1')
    assert analysis.is_loop_name('c01Run')
    assert analysis.is_loop_name('appeal_hi_l')
    assert not analysis.is_loop_name('attack11')


def test_heat_color_ramp():
    def close(a, b):
        return all(math.isclose(p, q, abs_tol=1e-9) for p, q in zip(a, b))
    assert close(analysis.heat_color(0.0), (0.2, 0.5, 1.0, 1.0))
    assert close(analysis.heat_color(1.0), (1.0, 0.1, 0.05, 1.0))
    assert close(analysis.heat_color(5.0), analysis.heat_color(1.0))
    assert close(analysis.heat_color(0.5), (1.0, 0.85, 0.1, 1.0))


def test_ignored_location_bones_skip_offset_and_speed():
    # Root motion on a Move loop: Trans travels forward, which is intended.
    frames = [BoneSample((0.1 * i, 0.0, 0.0), quat_z(0.0), (1.0, 1.0, 1.0)) for i in range(21)]
    assert analysis.analyze(samples(Trans=frames)).verdict == 'VISIBLE'
    report = analysis.analyze(samples(Trans=frames), ignore_location={'Trans'})
    assert report.verdict == 'GOOD'
    assert report.bones[0].loc == 0.0
