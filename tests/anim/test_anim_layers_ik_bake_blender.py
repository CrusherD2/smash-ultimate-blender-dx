"""IK -> FK bake on a three-layer Animation Layers stack reproduces the combined motion.

Needs SUB_ANIM_LAYERS_PATH (the Animation_Layers folder) and the IK benchmark
baseline (.tests/benchmarks/ik_apply/out/baseline.blend); SKIPs otherwise.

The expected motion is the viewport before the bake: every layer evaluated,
IK constraints live. After baking into the base layer, the FK bones alone
(IK removed) must reproduce it, and the other layers' actions must be as they were.
"""
from pathlib import Path
import importlib
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
ROOT_DIR = Path(__file__).resolve().parents[2]
version_dir = ROOT_DIR / '.tests' / 'benchmarks' / 'ik_apply' / 'out'
if F.anim_layers_path() is None:
    print('SKIP: set SUB_ANIM_LAYERS_PATH to an Animation Layers folder to run this test')
    raise SystemExit(0)
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
major = '.'.join(map(str, bpy.app.version[:2]))
BASELINE = Path(os.environ.get('SUB_BASELINE_BLEND', version_dir / major / 'baseline.blend'))
if not BASELINE.exists():
    BASELINE = version_dir / 'baseline.blend'
if not BASELINE.exists():
    print(f'SKIP anim layers IK bake, no baseline at {BASELINE}')
    raise SystemExit(0)
F.register_anim_layers()
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
ik = importlib.import_module(MODULE + '.source.rig.ik.ik_channels')
apply_ik = importlib.import_module(MODULE + '.source.rig.ik.apply_ik_animation')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
TOLERANCE = 1e-3
FRAMES = 24

bpy.ops.wm.open_mainfile(filepath=str(BASELINE))
scene = bpy.context.scene
obj = next(o for o in scene.objects if o.type == 'ARMATURE')
bpy.context.view_layer.objects.active = obj
for other in scene.objects:
    other.select_set(other is obj)
if obj.mode != 'POSE':
    bpy.ops.object.mode_set(mode='POSE')
ik.create_controls(bpy.context, obj, 'BOTH')
bpy.ops.sub.fk_to_ik_transfer('EXEC_DEFAULT', cleanup_mode='BOTH', entire_animation=True,
                              auto_keyframe=True, clean_animation=False)
start = scene.frame_start
end = min(scene.frame_end, start + FRAMES - 1)
names = apply_ik.collect_fk_bone_names(obj, limbs='BOTH')
assert names, 'no FK bones to bake'

# Three layers: the matched motion (base), an Add offset on a leg IK target,
# and an Add offset on an arm IK target.
bpy.ops.object.mode_set(mode='OBJECT')
F.enable_layers(obj, 2)
anim = obj.animation_data
targets = {kind: target for kind, _, target, _ in ik.chains(obj)}
assert 'LEGS' in targets and 'ARMS' in targets, targets


def key_offset(index, bone_name, offset):
    with compat.paused():
        return _key_offset(index, bone_name, offset)


def _key_offset(index, bone_name, offset):
    action = bpy.data.actions.new(f'offset {bone_name}')
    tweak = anim.use_tweak_mode
    if tweak:
        anim.use_tweak_mode = False
    anim.action = action
    pb = obj.pose.bones[bone_name]
    for frame in (start, end):
        pb.location = offset
        pb.keyframe_insert('location', frame=frame)
    anim.action = None
    compat.set_layer_action(obj, index, action)
    compat.layer_strip(obj, index).blend_type = 'ADD'
    if tweak:
        anim.use_tweak_mode = True
    return action


leg = key_offset(1, targets['LEGS'], (0.0, 0.0, 0.3))
arm = key_offset(2, targets['ARMS'], (0.2, 0.0, 0.0))


def keys(action):
    return {(fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points]
            for fc in curves.get_all_action_fcurves(action, 'OBJECT')}


def viewport():
    with compat.paused():
        return _viewport()


def _viewport():
    tweak = anim.use_tweak_mode
    if tweak:
        anim.use_tweak_mode = False
    out = {}
    for frame in range(start, end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()
        out[frame] = {n: obj.pose.bones[n].matrix.copy() for n in names}
    if tweak:
        anim.use_tweak_mode = True
    return out


leg_keys, arm_keys = keys(leg), keys(arm)
expected = viewport()
# The offsets must actually move the FK chain, or the comparison proves nothing.
with compat.paused():
    anim.nla_tracks[1].mute = anim.nla_tracks[2].mute = True
    moved = _viewport()
    anim.nla_tracks[1].mute = anim.nla_tracks[2].mute = False
worst_move = max((expected[f][n].translation - moved[f][n].translation).length
                 for f in expected for n in names)
assert worst_move > 1e-2, f'layer offsets do not move the FK bones ({worst_move})'

# Make the base layer active the way AL's UI does: tweak its strip.
with compat.paused():
    anim.use_tweak_mode = False
    obj.als['layer_index'] = 0
    for n, track in enumerate(anim.nla_tracks):
        track.select = n == 0
        track.strips[0].select = n == 0
    anim.nla_tracks.active = anim.nla_tracks[0]
    obj.Anim_Layers[0]['lock'] = False
    compat.enter_tweak(anim)
bpy.context.view_layer.objects.active = obj
bpy.ops.object.mode_set(mode='POSE')
ik.bake(bpy.context, obj, list(names), start, end)
bpy.ops.object.mode_set(mode='OBJECT')

assert obj.als.turn_on and anim.use_nla, 'Animation Layers stays on'
assert keys(leg) == leg_keys and keys(arm) == arm_keys, 'other layers untouched'
result = viewport()
worst = max((expected[f][n].translation - result[f][n].translation).length
            for f in expected for n in names)
print(f'anim layers IK bake: worst FK drift {worst:.2e} over {len(names)} bones, {end - start + 1} frames')
assert worst < TOLERANCE, worst
print('anim layers IK bake: OK')
