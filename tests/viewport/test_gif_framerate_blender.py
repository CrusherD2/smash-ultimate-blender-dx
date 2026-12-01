from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import importlib

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
capture = importlib.import_module(MODULE + '.source.viewport.viewport_capture')
for fps, step, count, delay in ((24, 2.5, 25, 42), (30, 2, 31, 33), (60, 1, 61, 17)):
    operator = SimpleNamespace(gif_fps=str(fps), _gif_status=lambda *args: None)
    wm = SimpleNamespace(progress_begin=lambda *args: None,
                         event_timer_add=lambda *args, **kwargs: object(),
                         modal_handler_add=lambda *args: None)
    context = SimpleNamespace(scene=SimpleNamespace(frame_start=1, frame_end=61, frame_current=7, frame_subframe=0.25),
                              window_manager=wm, window=None)
    with patch.object(capture, '_new_temp_path', return_value='unused.gif'), \
         patch.object(capture, '_new_gif_encoder', return_value=object()) as encoder:
        assert capture.SUB_OP_gif_or_photo._begin_gif(operator, context) == {'RUNNING_MODAL'}
        encoder.assert_called_once_with('unused.gif', delay_ms=delay)
        assert operator._gif_step == step
        assert operator._gif_total == count
        assert operator._gif_original == (7, 0.25)
    with patch.object(capture, 'NativeGifEncoder') as encoder:
        capture._new_gif_encoder('unused.gif', delay_ms=delay)
        encoder.assert_called_once_with('unused.gif', delay_ms=delay)
    with patch.object(capture, 'NativeGifEncoder', side_effect=RuntimeError('unavailable')), \
         patch.object(capture, 'PillowGifEncoder') as encoder:
        capture._new_gif_encoder('unused.gif', delay_ms=delay)
        encoder.assert_called_once_with('unused.gif', delay_ms=delay)

# GIF recording advances live swing physics even though timeline playback is stopped,
# and matches a normal 60 Hz live playback trajectory at 30 FPS GIF capture.
live = importlib.import_module(MODULE + '.source.swing.live_physics')
swing_ops = importlib.import_module(MODULE + '.source.swing.operators')
labels = importlib.import_module(MODULE + '.source.core.param_labels')

scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 21
scene.render.fps = 60
scene.frame_set(1)
arm_data = bpy.data.armatures.new('GifSwingArm')
arm = bpy.data.objects.new('GifSwingArm', arm_data)
bpy.context.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
arm.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
parent = None
for name, head, tail in (
    ('Hip', (0, 0, 0), (0, 0, 2)),
    ('S_Ribbon1', (0, 0, 2), (1, 0, 2)),
    ('S_Ribbon1_null', (1, 0, 2), (2, 0, 2)),
):
    b = arm_data.edit_bones.new(name)
    b.head, b.tail, b.parent = head, tail, parent
    parent = b
bpy.ops.object.mode_set(mode='POSE')
with patch.object(labels, 'add_hash_label'), patch.object(swing_ops, 'save_swing_bone_chain_hashes'):
    assert bpy.ops.sub.swing_bone_chain_add(start_bone_name='S_Ribbon1', end_bone_name='S_Ribbon1') == {'FINISHED'}

arm.sub_live_swing_enabled = True
arm.sub_live_swing_wind = (0.0, 150.0, 0.0)
original_tip = arm.pose.bones['S_Ribbon1_null'].head.copy()

# Reference trajectory from normal 60 Hz playback (frames 1..21).
state = live._state(bpy.context, arm)
scene.frame_set(1)
live._advance(bpy.context, state, command='RESET')
with patch.object(live, '_playback_active', return_value=True):
    for f in range(2, 22):
        scene.frame_set(f)
ref_end_tip = arm.pose.bones['S_Ribbon1_null'].head.copy()
assert (ref_end_tip - original_tip).length > 0.05

# Record a 30 FPS GIF (step = 2.0 frames) with timeline playback stopped (is_animation_playing=False).
scene.frame_set(10)
captured_tips = []


class DummyEncoder:
    def add_frame(self, _w, _h, _rgba):
        captured_tips.append(arm.pose.bones['S_Ribbon1_null'].head.copy())

    def finish(self):
        pass

    def cancel(self):
        pass


class DummyOp:
    gif_fps = '30'
    report = lambda self, *_a, **_kw: None
    _gif_status = capture.SUB_OP_gif_or_photo._gif_status
    _gif_progress = capture.SUB_OP_gif_or_photo._gif_progress
    _stop_gif_timer = capture.SUB_OP_gif_or_photo._stop_gif_timer
    _restore_after_gif = capture.SUB_OP_gif_or_photo._restore_after_gif
    _release_gif_gl = capture.SUB_OP_gif_or_photo._release_gif_gl
    _finish_gif = capture.SUB_OP_gif_or_photo._finish_gif
    _cancel_gif = capture.SUB_OP_gif_or_photo._cancel_gif
    _tick_gif = capture.SUB_OP_gif_or_photo._tick_gif


op = DummyOp()
wm = SimpleNamespace(
    windows=(),
    progress_begin=lambda *a: None,
    progress_update=lambda *a: None,
    progress_end=lambda *a: None,
    event_timer_add=lambda *a, **kw: object(),
    event_timer_remove=lambda *a: None,
    modal_handler_add=lambda *a: None,
)
ctx = SimpleNamespace(
    scene=scene,
    view_layer=bpy.context.view_layer,
    window_manager=wm,
    window=None,
    screen=SimpleNamespace(is_animation_playing=False, areas=()),
    workspace=None,
)
with patch.object(capture, '_new_temp_path', return_value='unused.gif'), \
     patch.object(capture, '_new_gif_encoder', return_value=DummyEncoder()), \
     patch.object(capture, 'capture_rgba', return_value=(2, 2, b'\x00' * 16)), \
     patch.object(capture, 'copy_to_clipboard', return_value=True), \
     patch.object(capture.os.path, 'isfile', return_value=True):
    assert capture.SUB_OP_gif_or_photo._begin_gif(op, ctx) == {'RUNNING_MODAL'}
    assert live._capture_playing is True
    res = {'RUNNING_MODAL'}
    while res == {'RUNNING_MODAL'}:
        res = op._tick_gif(ctx)
    assert res == {'FINISHED'}
    assert live._capture_playing is False

assert len(captured_tips) == 11, len(captured_tips)
assert (captured_tips[-1] - captured_tips[0]).length > 0.05, 'GIF must capture live swing motion'
assert (captured_tips[-1] - ref_end_tip).length < 1e-4, (captured_tips[-1], ref_end_tip)

# Cancelling a GIF mid-way must also clear _capture_playing cleanly.
op2 = DummyOp()
with patch.object(capture, '_new_temp_path', return_value='unused2.gif'), \
     patch.object(capture, '_new_gif_encoder', return_value=DummyEncoder()):
    assert capture.SUB_OP_gif_or_photo._begin_gif(op2, ctx) == {'RUNNING_MODAL'}
    assert live._capture_playing is True
    assert op2._cancel_gif(ctx) == {'CANCELLED'}
    assert live._capture_playing is False

arm.sub_live_swing_enabled = False
print('GIF framerate selection, encoder, and live swing physics capture tests passed (24/30/60)')
