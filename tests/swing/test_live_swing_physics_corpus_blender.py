"""Opt-in test using a real model, motion list, animation, Swing PRC and Swing Blend PRC."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

root = os.environ.get('SUB_SWING_TEST_FIGHTER')
if not root:
    print('SKIP live swing corpus: set SUB_SWING_TEST_FIGHTER to a fighter folder')
    raise SystemExit(0)

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
live = importlib.import_module(MODULE + '.source.swing.live_physics')
model = importlib.import_module(MODULE + '.source.model.import_model')
anim = importlib.import_module(MODULE + '.source.anim.import_anim')
ssbh = importlib.import_module(MODULE + '.dependencies.ssbh_data_py')
motion_list = importlib.import_module(MODULE + '.source.anim.motion_list')

folder = Path(root)
motion = folder / 'motion' / 'body' / 'c00'
path = motion / 'a00wait1.nuanmb'
reporter = SimpleNamespace(report=lambda *args: None)
skel = ssbh.skel_data.read_skel(str(folder / 'model' / 'body' / 'c00' / 'model.nusktb'))
arm = model.create_armature(reporter, skel, bpy.context)
arm.select_set(True)
assert anim.import_animation_file(bpy.context, reporter, arm, str(path), True, False, False, 1)
scene = bpy.context.scene
scene.render.fps = 30
scene.frame_set(1)
arm.sub_live_swing_enabled = True
arm.sub_live_swing_source = 'FILE'
arm.sub_live_swing_prc = str(motion / 'swing.prc')
arm.sub_live_swing_show_collisions = True
key, blend, _, _, _ = live.motion_source(scene, arm, motion / 'swing.prc')
keys = motion_list.matching_keys(motion_list.load(motion / 'motion_list.bin'), path.name)
assert len(keys) == 1 and key == motion_list.hash40(keys[0]), keys
assert blend == (motion / 'swingblend.prc').read_bytes()
with TemporaryDirectory() as folder:
    source = Path(folder) / 'swing.prc'
    source.write_bytes((motion / 'swing.prc').read_bytes())
    fallback_key, fallback, *_ = live.motion_source(scene, arm, source)
    assert (fallback_key, fallback) == (key, blend)

state = live._state(bpy.context, arm)
live._advance(bpy.context, state, command='RESET')
assert len(state.status['overrides']) >= 35, state.status
assert not state.status['warnings'], state.status
source_action = arm.animation_data.action
source_count = len(source_action.layers)
arm.sub_live_swing_wind = (1., 0., 0.)
with patch.object(live, '_playback_active', return_value=True):
    for frame in range(2, 41):
        scene.frame_set(frame)
        assert state.previous == frame and not state.error, state.error
        pose = live._animated(bpy.context, arm, state.names)
        assert np.isfinite(pose).all()
assert state.wire and len(state.wire) % 2 == 0
assert state.collider_names
name = state.collider_names[0]
assert bpy.ops.sub.live_swing_collider_visibility(collider=name) == {'FINISHED'}
assert name in state.hidden_colliders
with live.suspend(arm):
    reference = live._animated(bpy.context, arm, state.names)
assert np.max(np.abs(pose - reference)) > .001
assert arm.animation_data.action == source_action and len(source_action.layers) == source_count
count = len(state.status['overrides'])
arm.sub_live_swing_enabled = False
assert not state.targets
print(f'LIVE SWING CORPUS PASSED: 78 physics ticks, {count} active output bones and markers')
