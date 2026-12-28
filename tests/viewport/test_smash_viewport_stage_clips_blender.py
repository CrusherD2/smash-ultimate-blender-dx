"""Fast Playback hands unedited stage models to the renderer, and takes them back.

Run with Blender --background --factory-startup --python-exit-code 1 --python this_file.
"""
from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('floor = importlib.import_module')[0], str(fixture), 'exec'))

from types import SimpleNamespace
from unittest.mock import patch

vp = importlib.import_module(MODULE + '.source.viewport.smash_viewport')
play = importlib.import_module(MODULE + '.source.viewport.smash_vp_stage_play')
importer = importlib.import_module(MODULE + '.source.stage.stage_import')
context = bpy.context
scene = context.scene


def stage_model(name):
    collection = bpy.data.collections.new(name)
    collection[importer.MODEL_KEY] = name
    scene.collection.children.link(collection)
    arm = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    arm[vp.STAGE_MODEL_KEY] = True
    mesh = bpy.data.objects.new(name + 'Shape', bpy.data.meshes.new(name))
    mesh.parent = arm
    for obj in (arm, mesh):
        collection.objects.link(obj)
    context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    arm.data.edit_bones.new('Trans').tail = (0, 0, 1)
    bpy.ops.object.mode_set(mode='OBJECT')
    bone = arm.pose.bones['Trans']
    for frame, x in ((1, 0.0), (50, 5.0)):
        bone.location.x = x
        bone.keyframe_insert('location', frame=frame)
    action = arm.animation_data.action
    action[play.CLIP_WHOLE_KEY] = play.clip_digest(action)
    return arm, mesh, collection


arm, mesh, collection = stage_model('castle')
other, other_mesh, other_collection = stage_model('flag')
context.view_layer.objects.active = None
for obj in list(context.selected_objects):
    obj.select_set(False)
arm.hide_set(True)
other.hide_set(True)
context.view_layer.update()

started, stopped = [], []
answers = {0: 1, 1: 1}


def start(_preview, index, path, prefix, _root, frame):
    started.append((index, path, prefix, frame))
    return answers[index]


lib = SimpleNamespace(ssbh_preview_start_model_clip=start,
                      ssbh_preview_stop_model_clips=lambda preview: stopped.append(preview) or 0)
clock = [100.0]


def frame():
    """What a played frame does, some time after the one before."""
    clock[0] += 1
    vp._last_pose_fp = 'drawn'
    vp._vis_cache['mesh'] = ('key', ([0, 1], ['castleShape', 'flagShape'], [0, 0], [1, 0]))
    play.update(context)


def edited(change):
    change()
    context.view_layer.update()
    vp._scene_edit_serial += 1


with patch.object(vp, '_lib', lib), patch.object(vp, '_preview', 7), \
        patch.object(vp, '_fast_play_active', True), \
        patch.object(vp, '_material_anim_path', side_effect=lambda _c, obj, **_k: obj.name + '.nuanmb'), \
        patch.object(play, '_candidates', lambda _vp, _scene: [(0, arm, ''), (1, other, 'flag:')]), \
        patch.object(play.time, 'monotonic', lambda: clock[0]):
    # -- both are handed over, and still count as visible ---------------------------
    frame()
    frame()
    assert play.active() and collection.hide_viewport and other_collection.hide_viewport
    assert [(index, path, prefix) for index, path, prefix, _frame in started] == [
        (0, b'castle.nuanmb', b''), (1, b'flag.nuanmb', b'flag:')], started
    assert play.plays(vp._id_key(arm)) and vp._visible_in_view_layer_safe(mesh, context.view_layer)
    assert not vp._mesh_hidden_now(mesh, context.view_layer), 'the model would not be drawn'
    # What the hidden collection says about the meshes is replaced with how they were.
    assert play.mesh_visibility(([0, 1], ['castleShape', 'flagShape'], [0, 0], [0, 1]))[3] == [1, 0]
    # Hiding the collections counts as an edit, which must not end it.
    vp._scene_edit_serial += 1
    frame()
    assert play.active() and not stopped

    # -- an edit gives them back at once, and one that changes a clip keeps that model ----
    curve = next(iter(importlib.import_module(MODULE + '.source.anim.fcurve_compat').get_all_action_fcurves(
        arm.animation_data.action)))
    original = curve.keyframe_points[1].co[1]
    edited(lambda: setattr(curve.keyframe_points[1], 'co', (50, 9.0)))
    frame()
    assert not play.active() and stopped == [7]
    assert not collection.hide_viewport and play.HIDDEN_KEY not in collection
    frame()
    assert not play.plays(vp._id_key(arm)) and play.plays(vp._id_key(other))
    assert not collection.hide_viewport and other_collection.hide_viewport
    assert play.release(context) and not play.active()
    edited(lambda: setattr(curve.keyframe_points[1], 'co', (50, original)))

    # -- what only Blender can pose stays there --------------------------------------------
    def plan(change, undo):
        change()
        vp._scene_edit_serial += 1
        result = play._cached_plan(vp, arm)
        undo()
        vp._scene_edit_serial += 1
        return result

    assert play._cached_plan(vp, arm) is not None
    assert plan(lambda: arm.constraints.new('COPY_LOCATION'), lambda: arm.constraints.clear()) is None
    assert plan(lambda: arm.animation_data.nla_tracks.new(),
                lambda: arm.animation_data.nla_tracks.remove(arm.animation_data.nla_tracks[0])) is None
    assert plan(lambda: mesh.modifiers.new('x', 'SUBSURF'), lambda: mesh.modifiers.clear()) is None
    assert play._cached_plan(vp, arm) is not None

    # -- a clip that doesn't give Blender's pose is refused, a selected model is left alone --
    answers[0] = 0
    frame()
    frame()
    assert not collection.hide_viewport and other_collection.hide_viewport
    play.release(context)
    answers[0] = 1
    edited(lambda: other_mesh.select_set(True))
    frame()
    frame()
    assert collection.hide_viewport and not other_collection.hide_viewport

    # -- an undo step or a saved file can hold the hidden state ------------------------------
    play.forget()
    assert not play.active() and collection.hide_viewport
    assert play.heal() and not collection.hide_viewport and not play.heal()

    # -- stopping -------------------------------------------------------------------------------
    with patch.object(vp, '_fast_play_active', False):
        edited(lambda: other_mesh.select_set(False))
        frame()
        frame()
        assert not play.active()

print('SMASH VIEWPORT STAGE CLIPS PASSED')
sys.stdout.flush()
profile.cleanup()
