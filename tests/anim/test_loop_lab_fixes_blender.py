"""Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_fixes_blender.py"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
from loop_lab_fixture import build_broken_loop

fixes = importlib.import_module(MODULE + '.source.anim.loop_lab.fixes')
sampling = importlib.import_module(MODULE + '.source.anim.loop_lab.sampling')
analysis = importlib.import_module(MODULE + '.source.anim.loop_lab.analysis')
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
scene = bpy.context.scene


def keys(action):
    return {
        (fc.data_path, fc.array_index, round(kp.co.x, 3)): kp.co.y
        for fc in compat.get_all_action_fcurves(action)
        for kp in fc.keyframe_points
    }


# Review focus 1: the action starts at frame 10, not 0/1.
START, END = 10, 30
arma, action, sap = build_broken_loop(start=START, end=END)
before = keys(action)
window = 4   # round(20 * 0.2)

changed, skipped = fixes.reconcile_endpoints(action, ['Arm', 'Tail', 'Idle'], START, END, 0.2)
assert changed == ['Arm', 'Tail'] and skipped == ['Idle'], (changed, skipped)   # Review focus 3

after = keys(action)
for key, value in before.items():
    if key[2] <= END - window:
        assert math.isclose(after[key], value, abs_tol=1e-9), key

samples = sampling.sample_action(scene, arma, action, sap)
report = analysis.analyze(samples)
assert analysis.quat_angle_deg(samples.bones['Arm'][0].rot, samples.bones['Arm'][-1].rot) < 1e-2
assert analysis.quat_angle_deg(samples.bones['Tail'][0].rot, samples.bones['Tail'][-1].rot) < 1e-2   # Review focus 2 (Euler)
# Speed carries through the seam too (both ramps move 1.5 / 1 deg per frame on
# the way out of frame START), so the fixed loop no longer lurches.
for name in ('Arm', 'Tail'):
    result = next(r for r in report.bones if r.name == name)
    assert result.vel_deg < 0.1, (name, result.vel_deg)
    assert result.score < 0.25, (name, result.score)

# Visibility
assert fixes.match_visibility(sap, START, END) == 1
vis_fc = next(fc for fc in compat.get_all_action_fcurves(sap, id_type='ARMATURE') if compat.is_visibility_fcurve(fc))
assert vis_fc.evaluate(END) >= 0.5

# Tangents: a curve keyed only at both ends with mismatched Bezier slopes.
curve_action = bpy.data.actions.new('tangent_test')
arma.animation_data.action = curve_action
bone = arma.pose.bones['Root']
# Asymmetric on purpose: steep climb out of the first key, gentle arrival at the last.
for frame, z in ((START, 0.0), (START + 2, 1.0), (END - 5, -1.0), (END, 0.0)):
    bone.location = (0, 0, z)
    bone.keyframe_insert('location', index=2, frame=frame)
fcurve = next(fc for fc in compat.get_all_action_fcurves(curve_action) if fc.array_index == 2)
# Auto-clamped end handles are flat on both sides, so steepen the first one by hand.
first_key = min(fcurve.keyframe_points, key=lambda point: point.co.x)
first_key.handle_right_type = 'FREE'
first_key.handle_right = (START + 1.0, 2.0)
fcurve.update()
step = 0.01
def slopes():
    out_slope = (fcurve.evaluate(START + step) - fcurve.evaluate(START)) / step
    in_slope = (fcurve.evaluate(END) - fcurve.evaluate(END - step)) / step
    return out_slope, in_slope
first_out, first_in = slopes()
assert abs(first_out - first_in) > 0.05
assert fixes.match_tangents(curve_action, START, END) >= 1
out_slope, in_slope = slopes()
assert math.isclose(out_slope, in_slope, abs_tol=0.02), (out_slope, in_slope)
assert math.isclose(fcurve.evaluate(START), 0.0, abs_tol=1e-6)
assert math.isclose(fcurve.evaluate(END), 0.0, abs_tol=1e-6)

print('loop lab fixes OK')
