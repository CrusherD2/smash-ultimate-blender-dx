"""Esc during a batch stops after the current item and keeps what finished.

Run with Blender --background --factory-startup --python-exit-code 1
--python this_file.
"""
from pathlib import Path
fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

progress = importlib.import_module(MODULE + '.source.core.progress')
mirror = importlib.import_module(MODULE + '.source.anim.tools.mirror_animation')
fcurve_compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.object.armature_add()
armature = bpy.context.object
armature.animation_data_create()
for name in ('a00wait1', 'a00wait2', 'a00wait3'):
    action = bpy.data.actions.new(name)
    fcurve_compat.new_fcurve(action, 'pose.bones["Bone"].location', index=0).keyframe_points.insert(1, 0.0)

mirrored = []


def fake_mirror(context, armature, action, *args, **kwargs):
    mirrored.append(action.name)
    return True, False


mirror.apply_mirror_to_action = fake_mirror

# Poll 1 clears stale presses on entry; poll 2 guards the first action;
# Esc is down by poll 3, before the second action.
polls = []
progress.escape_pressed = lambda: len(polls.append(None) or polls) >= 3

result = bpy.ops.sub.mirror_all_actions('EXEC_DEFAULT')
assert result == {'CANCELLED'}, result
assert len(mirrored) == 1, mirrored
assert progress._stack == [], progress._stack

# Without Esc the whole batch runs.
mirrored.clear()
progress.escape_pressed = lambda: False
assert bpy.ops.sub.mirror_all_actions('EXEC_DEFAULT') == {'FINISHED'}
assert len(mirrored) == 3, mirrored

print('PROGRESS CANCEL PASSED')
profile.cleanup()
