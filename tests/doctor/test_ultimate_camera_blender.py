from pathlib import Path
from types import SimpleNamespace

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

core = importlib.import_module(MODULE + '.source.doctor.core')
ui = importlib.import_module(MODULE + '.source.doctor.ui')

camera_data = bpy.data.cameras.new('Doctor camera')
camera = bpy.data.objects.new('Doctor camera', camera_data)
bpy.context.scene.collection.objects.link(camera)
bpy.context.view_layer.objects.active = camera
render = bpy.context.scene.render
render.resolution_x = 1920
render.resolution_y = 1080
render.pixel_aspect_x = 1.0
render.pixel_aspect_y = 1.0


def findings(scope=core.SCOPE_ANIM):
    return core.run_checks(bpy.context, (scope,), only_check_ids={'camera_framing'})


# Any sensor width / sensor fit on a 16:9 perspective camera exports accurately with no warnings.
for sensor_fit in ('AUTO', 'HORIZONTAL', 'VERTICAL'):
    for sensor_width in (36.0, 45.0, 50.0):
        camera_data.sensor_fit = sensor_fit
        camera_data.sensor_width = sensor_width
        assert not findings(), (sensor_fit, sensor_width, findings())

# Non-16:9 render aspect ratio warns (non-blocking) and can be fixed to 1920x1080.
render.resolution_x = 1024
render.resolution_y = 1024
results = findings()
assert len(results) == 1 and results[0].severity == core.WARNING and not results[0].blocking, results
assert results[0].fix_id == 'set_scene_aspect_16_9'
assert not findings(core.SCOPE_MODEL)
state = bpy.context.scene.sub_doctor
state.run_before_export = True
state.block_on_errors = True
reporter = SimpleNamespace(report=lambda level, message: None)
assert ui.preflight(bpy.context, reporter, 'ANIM', actions=[])
ok, message = core.run_fix(bpy.context, results[0])
assert ok and render.resolution_x == 1920 and render.resolution_y == 1080, message
assert not findings()

# Non-perspective projection warns and can be switched to Perspective.
camera_data.type = 'ORTHO'
results = findings()
assert len(results) == 1 and results[0].severity == core.WARNING and not results[0].blocking, results
assert results[0].fix_id == 'set_camera_perspective'
ok, message = core.run_fix(bpy.context, results[0])
assert ok and camera_data.type == 'PERSP', message
assert not findings()

# Non-zero lens shift warns and can be reset to (0, 0).
camera_data.shift_x = 0.15
camera_data.shift_y = -0.05
results = findings()
assert len(results) == 1 and results[0].severity == core.WARNING and not results[0].blocking, results
assert results[0].fix_id == 'reset_camera_shift'
shift_result = results[0]
ok, message = core.run_fix(bpy.context, shift_result)
assert ok and camera_data.shift_x == 0.0 and camera_data.shift_y == 0.0, message
assert not findings()

# An armature export or empty selection does not inspect an unrelated camera.
camera_data.type = 'ORTHO'
bpy.ops.object.armature_add()
assert not findings(), 'An armature export must not inspect another camera'
bpy.context.view_layer.objects.active = None
assert not findings()

# Fixer reports cleanly when the camera has been deleted.
bpy.context.view_layer.objects.active = camera
bpy.data.objects.remove(camera, do_unlink=True)
ok, message = core.run_fix(bpy.context, shift_result)
assert not ok and 'no longer' in message
print('DOCTOR CAMERA FRAMING PASSED')
profile.cleanup()
