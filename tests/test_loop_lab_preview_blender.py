"""Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_preview_blender.py"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).parent))
from loop_lab_fixture import build_broken_loop, build_second_action

preview = importlib.import_module(MODULE + '.source.anim.loop_lab.preview')
if not hasattr(bpy.types.Scene, 'sub_loop_lab'):
    class _TempSettings(bpy.types.PropertyGroup):
        preview: bpy.props.PointerProperty(type=preview.SUB_PG_loop_lab_preview)
    bpy.utils.register_class(preview.SUB_PG_loop_lab_preview)
    bpy.utils.register_class(_TempSettings)
    bpy.types.Scene.sub_loop_lab = bpy.props.PointerProperty(type=_TempSettings)
scene = bpy.context.scene
state = scene.sub_loop_lab.preview


def leftovers():
    actions = [a.name for a in bpy.data.actions if preview.PREVIEW_NAME in a.name]
    markers = [m.name for m in scene.timeline_markers if m.name.startswith(preview.MARKER_PREFIX)]
    return actions, markers


def arm_angle(frame):
    scene.frame_set(frame)
    return math.degrees(arma.pose.bones['Arm'].rotation_quaternion.angle)


arma, action, sap = build_broken_loop()
walk = build_second_action(arma)
scene.frame_start, scene.frame_end, scene.frame_current = 5, 50, 7

# Cycles
preview.bake_cycles(scene, arma, action, 3)
assert state.active
assert arma.animation_data.action.name == preview.PREVIEW_NAME
assert (scene.frame_start, scene.frame_end) == (1, 61)
assert preview.source_action(scene, arma) == action
assert sorted(m.frame for m in scene.timeline_markers if m.name.startswith(preview.MARKER_PREFIX)) == [21, 41]
assert math.isclose(arm_angle(21), 30.0, abs_tol=0.1)
assert math.isclose(arm_angle(22), 1.5, abs_tol=0.1)      # second cycle frame 2
assert math.isclose(math.degrees(arma.pose.bones['Tail'].rotation_euler.z), 1.0, abs_tol=0.1)  # Review focus 2
scene.frame_set(20)
assert arma.data.sub_anim_properties.vis_track_entries[0].value is True

preview.exit_preview(scene)
assert not state.active
assert arma.animation_data.action == action
assert arma.data.animation_data.action == sap
assert (scene.frame_start, scene.frame_end, scene.frame_current) == (5, 50, 7)
assert leftovers() == ([], [])

# Transition: A ends at 30 deg, B holds 90 deg, blend 4 -> midpoint (weight .5) at B frame 2.
used = preview.bake_transition(scene, arma, action, walk, False, 4, False)
assert used == 4
assert (scene.frame_start, scene.frame_end) == (1, 32)
assert math.isclose(arm_angle(21), 30.0, abs_tol=0.1)       # last A frame
assert math.isclose(arm_angle(23), 60.0, abs_tol=0.1)       # weight 0.5
assert math.isclose(arm_angle(25), 90.0, abs_tol=0.1)       # fully B
markers = {m.name: m.frame for m in scene.timeline_markers if m.name.startswith(preview.MARKER_PREFIX)}
assert markers == {'LoopLab: a00wait1 → b00walkslow': 22, 'LoopLab: blend end': 25}, markers

# Motion-list blend frames and hard cut
walk.sub_motion.blend_frames = 6
walk.sub_motion.synced = True
assert preview.bake_transition(scene, arma, action, walk, False, 0, False) == 6
assert preview.bake_transition(scene, arma, action, walk, False, 0, True) == 0
assert math.isclose(arm_angle(22), 90.0, abs_tol=0.1)

# Cancel frame moves the transition.
action.pose_markers.new('Cancel Frame').frame = 11
preview.bake_transition(scene, arma, action, walk, True, 0, True)
assert (scene.frame_start, scene.frame_end) == (1, 22)
preview.exit_preview(scene)
assert arma.animation_data.action == action and leftovers() == ([], [])

# Review focus 4: armature without SAP data previews fine.
bare, bare_action, _ = build_broken_loop(name='BareRig', with_sap=False)
preview.bake_cycles(scene, bare, bare_action, 2)
preview.exit_preview(scene)
assert bare.animation_data.action == bare_action and leftovers() == ([], [])

# Review focus 5: armature deleted mid-preview, then a file load.
preview.bake_cycles(scene, bare, bare_action, 2)
bpy.data.objects.remove(bare)
preview.exit_stale_previews(None)
assert not state.active
assert (scene.frame_start, scene.frame_end, scene.frame_current) == (5, 50, 7)
assert leftovers() == ([], [])

print('loop lab preview OK')
