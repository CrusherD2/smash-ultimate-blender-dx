"""Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_ui_blender.py"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
from loop_lab_fixture import build_broken_loop, build_second_action

ui = importlib.import_module(MODULE + '.source.anim.loop_lab.ui')
panel_order = importlib.import_module(MODULE + '.source.core.panel_order')
assert 'SUB_PT_loop_lab' in dict(panel_order.PANEL_META)
assert hasattr(bpy.types, 'SUB_PT_loop_lab') and hasattr(bpy.types, 'SUB_PT_loop_lab_thresholds')

scene = bpy.context.scene
settings = scene.sub_loop_lab
arma, action, sap = build_broken_loop()
walk = build_second_action(arma)
bpy.context.view_layer.objects.active = arma
arma.select_set(True)

# Analyze
assert bpy.ops.sub.loop_lab_analyze() == {'FINISHED'}
report = ui.current_report(bpy.context)
assert report.verdict == 'VISIBLE' and report.bones[0].name == 'Arm'
assert not ui.is_stale(bpy.context)

# Non-loop name needs the override.
arma.animation_data.action = walk
walk.name = 'attack11'
assert bpy.ops.sub.loop_lab_analyze() == {'CANCELLED'}
settings.analyze_as_loop = True
assert bpy.ops.sub.loop_lab_analyze() == {'FINISHED'}
settings.analyze_as_loop = False
arma.animation_data.action = action

# Select bone
bpy.ops.object.mode_set(mode='POSE')
assert bpy.ops.sub.loop_lab_select_bone(bone='Arm') == {'FINISHED'}
assert arma.data.bones.active.name == 'Arm'
bpy.ops.object.mode_set(mode='OBJECT')

# Reconcile + visibility, then re-analysis happens automatically.
assert bpy.ops.sub.loop_lab_analyze() == {'FINISHED'}
settings.match_visibility = True
assert bpy.ops.sub.loop_lab_reconcile() == {'FINISHED'}
report = ui.current_report(bpy.context)
# Poses now match; speed still changes at the seam on this linear ramp, so
# check the pose term rather than the combined score.
arm = next(r for r in report.bones if r.name == 'Arm')
assert arm.rot_deg < 1e-2 and report.vis_jumps == [], report
assert bpy.ops.sub.loop_lab_match_tangents() == {'FINISHED'}

# Presets fill A and B.
assert bpy.ops.sub.loop_lab_preset(preset='ATTACK_WAIT') == {'FINISHED'}
assert settings.action_a == walk and settings.action_b == action

# Previews and exit.
settings.cycles = 2
assert bpy.ops.sub.loop_lab_preview_cycles() == {'FINISHED'}
assert settings.preview.active
assert bpy.ops.sub.loop_lab_analyze.poll() is False     # disabled while previewing
assert bpy.ops.sub.loop_lab_preview_transition() == {'FINISHED'}
assert bpy.ops.sub.loop_lab_exit_preview() == {'FINISHED'}
assert arma.animation_data.action == action and not settings.preview.active

settings.action_b = settings.action_a
try:
    bpy.ops.sub.loop_lab_preview_transition()
    raise AssertionError('same A and B must be refused')
except RuntimeError as error:          # bpy.ops raises on an ERROR report
    assert 'two different actions' in str(error)

# Heatmap toggle
settings.show_heatmap = True
assert ui.heatmap.is_enabled()
settings.show_heatmap = False
assert not ui.heatmap.is_enabled()

# Stale detection
bpy.ops.sub.loop_lab_analyze()
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
compat.get_all_action_fcurves(action)[0].keyframe_points[0].co.y += 1.0
action.update_tag()                       # what a real key edit does
bpy.context.view_layer.update()
assert ui.is_stale(bpy.context)

print('loop lab ui OK')
