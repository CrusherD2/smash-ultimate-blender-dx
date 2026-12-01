"""Exercise the native swing physics solver through the Swing panel's Blender runtime."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from mathutils import Matrix

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
live = importlib.import_module(MODULE + '.source.swing.live_physics')
swing = importlib.import_module(MODULE + '.source.swing.operators')

scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 30
scene.render.fps = 30
scene.frame_set(1)
arm = bpy.data.objects.new('Swing preview test', bpy.data.armatures.new('Swing preview test'))
bpy.context.collection.objects.link(arm)
bpy.ops.object.select_all(action='DESELECT')
arm.select_set(True)
bpy.context.view_layer.objects.active = arm
bpy.ops.object.mode_set(mode='EDIT')
parent = None
for name, head, tail in (
    ('Hip', (0, 0, 0), (0, 0, 2)),
    ('S_Ribbon1', (0, 0, 2), (1, 0, 2)),
    ('S_Ribbon1_null', (1, 0, 2), (2, 0, 2)),
):
    bone = arm.data.edit_bones.new(name)
    bone.head, bone.tail, bone.parent = head, tail, parent
    parent = bone
bpy.ops.object.mode_set(mode='POSE')
with patch.object(labels, 'add_hash_label'), patch.object(swing, 'save_swing_bone_chain_hashes'):
    assert bpy.ops.sub.swing_bone_chain_add(start_bone_name='S_Ribbon1', end_bone_name='S_Ribbon1') == {'FINISHED'}

pb = arm.pose.bones['S_Ribbon1']
original_basis = pb.matrix_basis.copy()
original_tip = arm.pose.bones['S_Ribbon1_null'].head.copy()
arm.sub_live_swing_enabled = True
state = live._state(bpy.context, arm)
live._advance(bpy.context, state, command='RESET')
assert sorted(state.status['overrides']) == [1, 2], state.status
# A directly solved matrix can contain shear from a nonuniformly scaled rig.
# Verify Blender's evaluated result, since assigning an Empty's matrix_world
# would decompose it and quietly change the pose.
vp = importlib.import_module(MODULE + '.source.viewport.smash_viewport')
output = live._animated(bpy.context, arm, state.names).copy()
sheared = Matrix(((1., .6, 0., 0.), (0., 1., 0., 0.), (0., 0., 1., 2.), (0., 0., 0., 1.)))
output[1] = live._flatten(vp._Z_UP_TO_Y_UP @ sheared @ vp._Y_MAJOR_TO_X_MAJOR)
state.apply(bpy.context, output)
assert max(abs(a - b) for left, right in zip(pb.matrix, sheared) for a, b in zip(left, right)) < 1e-5
assert bpy.ops.sub.live_swing_command(command='STEP') == {'FINISHED'}
for _ in range(12):
    live._advance(bpy.context, state, command='STEP')
tip = arm.pose.bones['S_Ribbon1_null'].head.copy()
assert (tip - original_tip).length > .02, (tip, original_tip)
assert pb.matrix_basis == original_basis
assert arm.animation_data is None or arm.animation_data.action is None

# A paused repaint cannot advance dynamics. Exports see the original pose,
# and saving a .blend removes the entire temporary constraint graph.
arm.sub_live_swing_paused = True
live._advance(bpy.context, state)
assert (arm.pose.bones['S_Ribbon1_null'].head - tip).length < 1e-5
with live.suspend(arm):
    assert not pb.constraints
    assert (arm.pose.bones['S_Ribbon1_null'].head - original_tip).length < 1e-5
live._advance(bpy.context, state)
assert (arm.pose.bones['S_Ribbon1_null'].head - tip).length < 1e-5
live._save_pre(None)
assert not pb.constraints
assert not any(obj.get(live._TAG) is not None for obj in bpy.data.objects)
live._advance(bpy.context, state)
assert state.targets

# A standalone PRC can be attached without replacing editable swing data.
# If its next revision is invalid, the previous binding remains usable.
with TemporaryDirectory() as directory:
    source = Path(directory) / 'swing.prc'
    # Unassigned shapes belong in the overlay but must stay out of solver masks.
    with patch.object(labels, 'add_hash_label'):
        sphere = arm.data.sub_swing_data.spheres.add()
        sphere.name, sphere.bone, sphere.radius = 'unassigned_preview', 'Hip', .5
    swing.build_swing_prc(arm.data).save(str(source))
    arm.sub_live_swing_source = 'FILE'
    arm.sub_live_swing_prc = str(source)
    arm.sub_live_swing_show_collisions = True
    live._advance(bpy.context, state, command='RESET')
    assert len(state.collider_names) == 1 and state.wire
    assert bpy.ops.sub.live_swing_collider_visibility(collider=state.collider_names[0]) == {'FINISHED'}
    live._advance(bpy.context, state)
    assert not state.wire
    session = state.session
    source.write_bytes(b'invalid revised swing')
    live._advance(bpy.context, state, command='RESET')
    assert state.binding_error and state.session is session and state.targets
    assert len(arm.data.sub_swing_data.swing_bone_chains) == 1
    arm.sub_live_swing_source = 'RIG'
    live._advance(bpy.context, state, command='RESET')
    assert not state.binding_error

# Clock sampling is in physical time. A forward loop continues dynamics and
# an explicit seek or ordinary backwards edit reinitializes them.
times, alpha, reset = live._clock(scene, 1., 2., True, 0.)
assert times == [1.5, 2.] and alpha == 0. and not reset
times, alpha, reset = live._clock(scene, 30., 1., True, 0.)
assert times == [30.5, 1.] and alpha == 0. and not reset
assert live._clock(scene, 12., 6., True, 0.)[2]
assert live._clock(scene, 1., 2., False, 0.)[2]

# Blender emits no new frame number when the preview range is a single pose.
# Test wind on that pose against an otherwise identical no-wind run.
scene.use_preview_range = True
scene.frame_preview_start = scene.frame_preview_end = 1
scene.frame_set(1)
arm.sub_live_swing_paused = False
arm.sub_live_swing_whole_frames = True


def held_pose(wind):
    arm.sub_live_swing_wind = wind
    with patch.object(live, 'monotonic', return_value=0.) as clock:
        live._advance(bpy.context, state, command='RESET')
        with patch.object(live, '_playback_active', return_value=True):
            live._timer()
            tips = []
            for tick in range(1, 13):
                clock.return_value = tick / 60.
                live._timer()
                assert scene.frame_current == 1 and not state.error, state.error
                tips.append(arm.pose.bones['S_Ribbon1_null'].head.copy())
            arm.sub_live_swing_paused = True
            clock.return_value += .1
            live._timer()
            assert (arm.pose.bones['S_Ribbon1_null'].head - tips[-1]).length < 1e-5
            arm.sub_live_swing_paused = False
        live._timer()
        clock.return_value += .1
        live._timer()
        assert (arm.pose.bones['S_Ribbon1_null'].head - tips[-1]).length < 1e-5
    return tips


calm = held_pose((0., 0., 0.))
windy = held_pose((0., 200., 0.))
assert (windy[-1] - calm[-1]).length > .02
assert ((windy[-1] - calm[-1]) - (windy[0] - calm[0])).length > .02
arm.sub_live_swing_wind_axes = 'GAME'
game_wind = held_pose((0., 0., -200.))
assert all((game - blender).length < 1e-5 for game, blender in zip(game_wind, windy))

arm.sub_live_swing_enabled = False
assert not any(bone.constraints for bone in arm.pose.bones)
assert not any(obj.get(live._TAG) is not None for obj in bpy.data.objects)
assert not live._STATES
print('LIVE SWING STEP, PAUSE, SAVE/EXPORT CLEANUP, CLOCK AND HELD WIND PASSED')
