"""Pose tools write into the active Animation Layer without changing its blend.

Needs SUB_ANIM_LAYERS_PATH (the Animation_Layers folder); SKIPs otherwise.
Base: Root x = f/10, Arm z-rot = f deg (fixture). Targets are absolute.
"""
from pathlib import Path
import importlib
import json
import math
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

if F.anim_layers_path() is None:
    print('SKIP: set SUB_ANIM_LAYERS_PATH to an Animation Layers folder to run this test')
    raise SystemExit(0)
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
F.register_anim_layers()
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
idle = importlib.import_module(MODULE + '.source.anim.tools.idle_pose_library')
flip = importlib.import_module(MODULE + '.source.anim.tools.anim_flip')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
from mathutils import Quaternion
scene = bpy.context.scene

arma, base, _ = F.build_armature(with_sap=False)
F.enable_layers(arma, 1)
bpy.context.view_layer.objects.active = arma
anim = arma.animation_data
bones = arma.pose.bones
base_keys = {(fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points]
             for fc in curves.get_all_action_fcurves(base, 'OBJECT')}


def activate(index):
    if anim.use_tweak_mode:
        anim.use_tweak_mode = False
    arma.als['layer_index'] = index


def combined(frame):
    """Viewport pose with every layer evaluated (tweak mode off)."""
    tweak = anim.use_tweak_mode
    if tweak:
        anim.use_tweak_mode = False
    scene.frame_set(frame)
    root_x = bones['Root'].location.x
    arm = bones['Arm'].rotation_quaternion.copy()
    if tweak:
        anim.use_tweak_mode = True
    return root_x, arm


target_q = Quaternion((0, 0, 1), math.radians(45))
targets = {f: {'pose.bones["Root"].location': {0: 3.0, 1: 0.0, 2: 0.0},
               'pose.bones["Arm"].rotation_quaternion': dict(enumerate(target_q))}
           for f in (2, 5)}

# 6.1 each blend type: the layers up to the active one combine to the target.
for blend in ('REPLACE', 'ADD', 'SUBTRACT', 'COMBINE'):
    layer = compat.layer_strip(arma, 1)
    fresh = bpy.data.actions.new(f'edit {blend}')
    compat.set_layer_action(arma, 1, fresh)
    layer.blend_type = blend
    activate(1)
    conflicts = compat.write_pose_to_active_layer(bpy.context, arma, targets)
    assert conflicts == [], conflicts
    assert compat.layer_strip(arma, 1).blend_type == blend, 'blend type unchanged'
    for frame in (2, 5):
        root_x, arm = combined(frame)
        assert abs(root_x - 3.0) < 1e-4, (blend, frame, root_x)
        assert abs(abs(arm.dot(target_q)) - 1) < 1e-4, (blend, frame, arm, target_q)
    assert len(list(curves.get_all_action_fcurves(fresh, 'OBJECT'))) > 0, 'keys went to the layer'
now = {(fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points]
       for fc in curves.get_all_action_fcurves(base, 'OBJECT')}
assert now == base_keys, 'base layer untouched'

# A layer above animating the same bones is reported.
compat.layer_strip(arma, 1).blend_type = 'ADD'
top_index = compat.add_layer(arma, 'override')
top_action = bpy.data.actions.new('override')
compat.set_layer_action(arma, top_index, top_action, rename=False)
activate(top_index)
compat.write_pose_to_active_layer(bpy.context, arma, {3: {'pose.bones["Root"].location': {0: 9.0, 1: 0.0, 2: 0.0}}})
compat.layer_strip(arma, top_index).blend_type = 'REPLACE'
activate(1)
conflicts = compat.write_pose_to_active_layer(bpy.context, arma, {3: {'pose.bones["Root"].location': {0: 1.0, 1: 0.0, 2: 0.0}}})
assert conflicts == ['override'], conflicts
arma.Anim_Layers[top_index].mute = True

# 6.2 idle pose on an Add layer: the combined pose equals the stored pose.
scene.frame_set(4)
bones['Root'].location = (2.5, 0, 0)
bones['Arm'].rotation_quaternion = Quaternion((0, 0, 1), math.radians(30))
pose = json.dumps(flip.smash_pose_data_from_armature(arma))
activate(1)
compat.set_layer_action(arma, 1, bpy.data.actions.new('idle edit'))
compat.layer_strip(arma, 1).blend_type = 'ADD'
anim.nla_tracks.active = anim.nla_tracks[1]
for n, track in enumerate(anim.nla_tracks):
    track.select = n == 1
    track.strips[0].select = n == 1
anim.use_tweak_mode = True
scene.frame_set(4)
status, message = idle.apply_pose_with_options(bpy.context, pose, include_trans=True)
assert 'CANCELLED' not in status, message
combined(4)
bpy.context.view_layer.update()
stored = json.loads(pose)
result = flip.smash_pose_data_from_armature(arma)
for name in ('Root', 'Arm'):
    for key in ('translation', 'rotation', 'scale'):
        got, want = result[name][key], stored[name][key]
        if key == 'rotation' and sum(a * b for a, b in zip(got, want)) < 0:
            got = [-v for v in got]
        assert all(abs(a - b) < 1e-3 for a, b in zip(got, want)), (name, key, got, want)
assert compat.layer_strip(arma, 1).blend_type == 'ADD'

# 6.3 a single-action tool run through layer_edit_session edits the active
# layer so the combined motion becomes what the tool keyed.
activate(1)
edit = bpy.data.actions.new('session edit')
compat.set_layer_action(arma, 1, edit)
compat.layer_strip(arma, 1).blend_type = 'ADD'
with compat.layer_edit_session(arma, bpy.context, frame_range=(1, 10)) as flat:
    assert flat is not None and anim.action == flat and not anim.use_nla
    fc = next(c for c in curves.get_all_action_fcurves(flat, 'OBJECT')
              if c.data_path == 'pose.bones["Root"].location' and c.array_index == 0)
    # The flattened curve already holds the combined motion (base + offset layer).
    assert abs(fc.evaluate(6) - 0.6) < 1e-4, fc.evaluate(6)
    for point in fc.keyframe_points:
        if point.co[0] in (6.0, 7.0):
            point.co.y = 4.0
assert arma.als.turn_on and anim.use_nla
assert not any(a.name.endswith('Layer Edit') for a in bpy.data.actions), 'temporary action removed'
for frame, expected in ((5, 0.5), (6, 4.0), (7, 4.0), (8, 0.8)):
    root_x, _ = combined(frame)
    assert abs(root_x - expected) < 1e-4, (frame, root_x, expected)
assert compat.layer_strip(arma, 1).blend_type == 'ADD'
now = {(fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points]
       for fc in curves.get_all_action_fcurves(base, 'OBJECT')}
assert now == base_keys, 'base layer untouched by the session'

# Mirror All transforms actions in place and leaves the layers as they were.
def layer_state():
    return (arma.als.turn_on, anim.use_nla, anim.use_tweak_mode,
            [(t.name, t.mute, t.strips[0].action, t.strips[0].blend_type) for t in anim.nla_tracks])


# Drop this test's leftover offset actions that are on no layer (Mirror All
# walks every matching action, and offsets with zero scale can't be posed).
for action in list(bpy.data.actions):
    if action.users == 0:
        bpy.data.actions.remove(action)
before = layer_state()
bpy.ops.object.mode_set(mode='POSE')
result = bpy.ops.sub.mirror_all_actions()
bpy.ops.object.mode_set(mode='OBJECT')
assert result in ({'FINISHED'}, {'CANCELLED'}), result
assert layer_state() == before, (layer_state(), before)
print('anim layers pose tools: OK')
