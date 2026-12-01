"""Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_sampling_blender.py"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
from loop_lab_fixture import build_broken_loop

sampling = importlib.import_module(MODULE + '.source.anim.loop_lab.sampling')
analysis = importlib.import_module(MODULE + '.source.anim.loop_lab.analysis')
scene = bpy.context.scene

arma, action, sap = build_broken_loop()
assert sampling.paired_sap_action(arma, action) == sap
assert sampling.action_frames(action) == list(range(1, 22))

other = bpy.data.actions.new('unrelated')
arma.animation_data.action = other
scene.frame_set(5)
samples = sampling.sample_action(scene, arma, action, sap)

# State restored.
assert arma.animation_data.action == other
assert arma.data.animation_data.action == sap
assert scene.frame_current == 5

assert samples.frames == list(range(1, 22))
assert set(samples.bones) == {'Root', 'Arm', 'Tail', 'Idle'}
assert len(samples.bones['Arm']) == 21 and len(samples.basis['Arm']) == 21
assert math.isclose(analysis.quat_angle_deg(samples.bones['Arm'][0].rot, samples.bones['Arm'][-1].rot), 30.0, abs_tol=1e-3)
assert math.isclose(analysis.quat_angle_deg(samples.basis['Arm'][0].rot, samples.basis['Arm'][-1].rot), 30.0, abs_tol=1e-3)
assert samples.vis == {'EyeL': [True] * 20 + [False]}
assert math.isclose(samples.bone_lengths['Arm'], 1.0, abs_tol=1e-6)

report = analysis.analyze(samples)
assert report.verdict == 'VISIBLE'
assert [r.name for r in report.bones[:2]] == ['Arm', 'Tail']
assert report.score_of('Root') < 0.25
assert report.vis_jumps == ['EyeL']

# Review focus 4: no SAP action at all.
bare, bare_action, _ = build_broken_loop(name='BareRig', with_sap=False)
bare_samples = sampling.sample_action(scene, bare, bare_action, sampling.paired_sap_action(bare, bare_action))
assert bare_samples.vis == {} and bare_samples.mat == {}
assert analysis.analyze(bare_samples).verdict == 'VISIBLE'

# Fingerprint changes when a key moves.
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
before = sampling.action_fingerprint(action)
fcurve = next(fc for fc in compat.get_all_action_fcurves(action) if fc.data_path.endswith('location'))
fcurve.keyframe_points[0].co.y += 0.5
assert sampling.action_fingerprint(action) != before

print('loop lab sampling OK')
