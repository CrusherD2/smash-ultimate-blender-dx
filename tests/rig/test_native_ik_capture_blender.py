"""The arithmetic pre-IK capture must equal the evaluated one, bit for bit.

ik_native.Factory.capture rebuilds the pose the capture barrier used to
evaluate, so the native solver can skip that depsgraph update. It is only a
speedup if it is exact: SUB_IK_CAPTURE_VERIFY=1 evaluates anyway and counts
every chain-frame whose arithmetic capture differs in any float.

Covers batched and unbatched matches, a re-match onto already-keyed controls,
leg targets that hang off the foot-roll chain, animated parent scale and
stretch, and a transformed object, which must decline and evaluate instead.
Finally the keyed output with the capture on must equal the output with it
verified (i.e. evaluated).

Requires the IK benchmark corpus (.tests/benchmarks/ik_apply/out/baseline.blend).
"""
from pathlib import Path
import hashlib, importlib, os, struct, sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
gate = importlib.import_module('ik_match_gate')
gate.bind(MODULE)
corpus = importlib.import_module('ik_match_corpus')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
import bpy

baseline = next((s for s in corpus.available() if s['name'] == 'baseline'), None)
assert baseline is not None, 'baseline corpus fixture missing'


def keys(obj):
    digest = hashlib.sha256()
    for fc in sorted(curves.get_all_action_fcurves(obj.animation_data.action, id_type='OBJECT'),
                     key=lambda f: (f.data_path, f.array_index)):
        co = [0.0] * (2 * len(fc.keyframe_points))
        fc.keyframe_points.foreach_get('co', co)
        digest.update(f'{fc.data_path}[{fc.array_index}]'.encode())
        digest.update(struct.pack(f'{len(co)}f', *co))
    return digest.hexdigest()


def run(scenario, limbs, batch, verify, rematch=False):
    os.environ.pop('SUB_NATIVE_IK', None)
    if verify:
        os.environ['SUB_IK_CAPTURE_VERIFY'] = '1'
    else:
        os.environ.pop('SUB_IK_CAPTURE_VERIFY', None)
    bpy.ops.wm.open_mainfile(filepath=str(baseline['blend']))
    obj = gate.active_armature()
    if bpy.context.object.mode != 'POSE':
        bpy.ops.object.mode_set(mode='POSE')
    gate.ik.create_controls(bpy.context, obj, 'BOTH')
    gate.configure(obj, scenario)
    gate.ik.match(bpy.context, obj, limbs=limbs, entire=True, key=True, _batch=batch)
    if rematch:
        gate.ik.match(bpy.context, obj, limbs=limbs, entire=True, key=True, _batch=batch)
    counts = gate.diag.record()['counts']
    assert counts.get('native_solves', 0) > 0, (scenario, 'native backend did not engage')
    return counts, keys(obj)


cases = [('normal', 'BOTH', True, False), ('normal', 'LEGS', False, False),
         ('normal', 'BOTH', True, True), ('parent_scale', 'BOTH', True, False),
         ('animated_stretch', 'BOTH', True, False), ('foot_controls', 'BOTH', False, False)]
for scenario, limbs, batch, rematch in cases:
    counts, verified_keys = run(scenario, limbs, batch, True, rematch)
    frames = counts['native_solves']
    assert counts.get('capture_mismatch', 0) == 0, (scenario, limbs, counts)
    # Every supported chain-frame takes the arithmetic route on this rig.
    assert counts.get('capture_verified', 0) == frames, (scenario, limbs, counts)
    counts, fast_keys = run(scenario, limbs, batch, False, rematch)
    assert 'capture_verified' not in counts, counts
    assert fast_keys == verified_keys, (scenario, limbs, 'keys differ from the evaluated capture')
    print('CAPTURE', scenario, limbs, 'batch' if batch else 'seq', 'rematch' if rematch else '',
          frames, 'chain-frames exact')

# A transformed object round-trips poses through object space; decline.
counts, _ = run('object_scale', 'BOTH', True, True)
assert counts.get('capture_verified', 0) == 0 and counts.get('capture_mismatch', 0) == 0, counts
print('NATIVE IK CAPTURE OK')
