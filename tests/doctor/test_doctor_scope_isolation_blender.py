"""Each export only hears about what it writes.

A model export must not warn about animations, an animation export must not warn
about meshes, and the panel's Animation Only run checks the active action only.
Run with Blender --background --factory-startup --python-exit-code 1
--python this_file.
"""
from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

core = importlib.import_module(MODULE + '.source.doctor.core')
ui = importlib.import_module(MODULE + '.source.doctor.ui')
fcurve_compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
bpy.ops.object.armature_add()
armature = bpy.context.object
armature.name = 'ScopeArmature'

bpy.ops.mesh.primitive_cube_add()
mesh = bpy.context.object
mesh.name = 'ScopeMesh'
mesh.parent = armature
bpy.context.view_layer.objects.active = armature


def make_action(name, broken):
    action = bpy.data.actions.new(name)
    fcurve = fcurve_compat.new_fcurve(action, 'location', index=0)
    keyframe = fcurve.keyframe_points.insert(1.0, 0.0)
    if broken:
        keyframe.co[0] = float('nan')
    return action


active = make_action('ActiveAction', broken=False)
other = make_action('OtherBrokenAction', broken=True)
blender_compat = importlib.import_module(MODULE + '.source.core.blender_compat')
blender_compat.assign_action(armature.animation_data_create(), active)
assert armature.animation_data.action == active


def targets(scopes, actions=None):
    return {
        (result.target_name, result.sub_target)
        for result in core.run_checks(bpy.context, scopes, actions=actions)
    }


# Model scope: a broken animation in the file is not the model's problem.
model_targets = targets((core.SCOPE_MODEL,))
assert not any(sub == 'OtherBrokenAction' for _name, sub in model_targets), model_targets
assert core.DoctorScene(bpy.context, (core.SCOPE_MODEL,)).actions == []

# Anim scope: meshes are not collected, so no mesh can produce a finding.
mesh.location.x = float('nan')
anim_scene = core.DoctorScene(bpy.context, (core.SCOPE_ANIM,), [active])
assert anim_scene.meshes == [] and anim_scene.materials == [], anim_scene.meshes
anim_targets = targets((core.SCOPE_ANIM,), actions=[active])
assert not any(name == 'ScopeMesh' for name, _sub in anim_targets), anim_targets

# ...while the model scope still sees that mesh.
assert any(name == 'ScopeMesh' for name, _sub in targets((core.SCOPE_MODEL,))), 'mesh NaN missed'
mesh.location.x = 0.0

# The panel's Animation Only button checks the active action, not every action.
bpy.ops.sub.doctor_run(scope='ANIM')
stored = {item.sub_target for item in bpy.context.scene.sub_doctor.results}
assert 'OtherBrokenAction' not in stored, stored

# Run Checks (All) stays a whole-file audit.
bpy.ops.sub.doctor_run(scope='ALL')
stored = {item.sub_target for item in bpy.context.scene.sub_doctor.results}
assert 'OtherBrokenAction' in stored, stored

print('DOCTOR SCOPE ISOLATION PASSED')
profile.cleanup()
