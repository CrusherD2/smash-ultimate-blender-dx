"""Final-review fixes for the Loop & Transition Lab.

Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_review_fixes_blender.py
"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
from loop_lab_fixture import build_broken_loop

ui = importlib.import_module(MODULE + '.source.anim.loop_lab.ui')
preview = importlib.import_module(MODULE + '.source.anim.loop_lab.preview')
fixes = importlib.import_module(MODULE + '.source.anim.loop_lab.fixes')
heatmap = importlib.import_module(MODULE + '.source.anim.loop_lab.heatmap')
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
scene = bpy.context.scene
settings = scene.sub_loop_lab

arma, action, sap = build_broken_loop()
bpy.context.view_layer.objects.active = arma

# --- Fix 1: previews carry non-bone curves (IK/FK switch on the data action,
# custom properties on the object action).
arma.data.animation_data.action = sap
arma['sub_test_switch'] = 0.0
for frame in range(1, 22):
    arma.data.sub_use_ik_arms = 0.0 if frame <= 10 else 1.0
    arma.data.keyframe_insert('sub_use_ik_arms', frame=frame)
    arma['sub_test_switch'] = 0.0 if frame <= 10 else 1.0
    arma.keyframe_insert('["sub_test_switch"]', frame=frame)
preview.bake_cycles(scene, arma, action, 2)
for frame, expected in ((5, 0.0), (15, 1.0), (25, 0.0), (35, 1.0)):
    scene.frame_set(frame)
    assert math.isclose(arma.data.sub_use_ik_arms, expected, abs_tol=1e-6), ('ik', frame, arma.data.sub_use_ik_arms)
    assert math.isclose(arma['sub_test_switch'], expected, abs_tol=1e-6), ('prop', frame, arma['sub_test_switch'])
preview.exit_preview(scene)

# --- Fix 5: a failed bake rolls back instead of leaving a half-made preview.
original_write = preview._write_frames
def broken_write(*args, **kwargs):
    raise RuntimeError('bake failed')
preview._write_frames = broken_write
try:
    preview.bake_cycles(scene, arma, action, 2)
    raise AssertionError('bake should have raised')
except RuntimeError as error:
    assert 'bake failed' in str(error)
finally:
    preview._write_frames = original_write
assert not settings.preview.active
assert arma.animation_data.action == action
assert not [a for a in bpy.data.actions if preview.PREVIEW_NAME in a.name]

# --- Fix 2: the stale check does not re-fingerprint the action on every redraw.
assert bpy.ops.sub.loop_lab_analyze() == {'FINISHED'}
calls = []
original_fingerprint = ui.action_fingerprint
def counting(action_arg):
    calls.append(action_arg)
    return original_fingerprint(action_arg)
ui.action_fingerprint = counting
try:
    for _ in range(5):
        assert not ui.is_stale(bpy.context)
    assert len(calls) <= 1, len(calls)
    # A real edit tags the action and triggers a depsgraph update.
    compat.get_all_action_fcurves(action)[0].keyframe_points[0].co.y += 1.0
    action.update_tag()
    bpy.context.view_layer.update()
    assert ui.is_stale(bpy.context)
finally:
    ui.action_fingerprint = original_fingerprint

# --- Fix 3: file load resyncs the heatmap with the saved toggle.
assert ui.on_load_post in bpy.app.handlers.load_post
settings.show_heatmap = True
heatmap.set_scores(arma.name, {'Arm': 1.0})
ui.on_load_post(None)
assert heatmap.is_enabled() and heatmap._scores == {} and ui._reports == {}
settings['show_heatmap'] = False          # e.g. undo reverted it without the update callback
ui.on_load_post(None)
assert not heatmap.is_enabled()

# --- Fix 4: Trans location is left alone on Move loops.
root_action = bpy.data.actions.new('c00dash')
arma.animation_data.action = root_action
bpy.ops.object.mode_set(mode='EDIT')
trans = arma.data.edit_bones.new('Trans')
trans.head, trans.tail = (0, 0, 0), (0, 0.5, 0)
bpy.ops.object.mode_set(mode='OBJECT')
bone = arma.pose.bones['Trans']
for frame in range(1, 22):
    bone.location = (0.0, 0.1 * frame, 0.0)
    bone.keyframe_insert('location', frame=frame)
root_action.sub_motion.flag_move = True
root_action.sub_motion.synced = True
assert ui.root_motion_bones(root_action) == {'Trans'}
settings.analyze_as_loop = True
assert bpy.ops.sub.loop_lab_analyze() == {'FINISHED'}
assert ui.current_report(bpy.context).score_of('Trans') == 0.0
before = {kp.co.x: kp.co.y for fc in compat.get_all_action_fcurves(root_action) for kp in fc.keyframe_points if fc.array_index == 1}
changed, _skipped = fixes.reconcile_endpoints(root_action, ['Trans'], 1, 21, 0.2, skip_location={'Trans'})
after = {kp.co.x: kp.co.y for fc in compat.get_all_action_fcurves(root_action) for kp in fc.keyframe_points if fc.array_index == 1}
assert before == after
root_action.sub_motion.flag_move = False
assert ui.root_motion_bones(root_action) == set()

print('loop lab review fixes OK')
