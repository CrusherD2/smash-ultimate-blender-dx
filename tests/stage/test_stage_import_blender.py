"""Import Stage: models, looks, lighting, Fast Playback and Remove Stage.

Needs the gitignored .tests/stage_render fixture (a copy of a stage's normal/
folder); skips cleanly without it. Run with Blender --background
--factory-startup --python-exit-code 1 --python this_file.
"""
from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

import shutil
import tempfile
from unittest.mock import patch

NORMAL = Path(__file__).resolve().parents[2] / '.tests/stage_render/normal'
if not (NORMAL / 'model/s10_island').is_dir():
    print('STAGE IMPORT SKIPPED (fixture missing)')
    profile.cleanup()
    raise SystemExit(0)

importer = importlib.import_module(MODULE + '.source.stage.stage_import')
folder_mod = importer.render_folder
shpcanim = importer.shpcanim
vp = importlib.import_module(MODULE + '.source.viewport.smash_viewport')
context = bpy.context
scene = context.scene
ssp = scene.sub_scene_properties

# -- a stage with two areas, made of the fixture's files -------------------------
work = Path(tempfile.mkdtemp(prefix='sub_stage_import_'))
root = work / 'castle/normal'
render = root / 'render'
(render / 'light').mkdir(parents=True)
for area in range(2):
    shutil.copytree(NORMAL / 'model/s10_island', root / f'model/stc_s0{area}_island')
    shutil.copyfile(NORMAL / 'render/light/light00.nuanmb', render / f'light/light0{area}.nuanmb')
    for role in ('chara', 'stage'):
        shutil.copyfile(NORMAL / f'render/{role}.shpcanim', render / f'{role}_s0{area}.shpcanim')
    shutil.copyfile(NORMAL / 'render/reflection_cubemap.nutexb', render / f'reflection_cubemap_0{area}.nutexb')
shutil.copyfile(NORMAL / 'render/render_param.prc', render / 'render_param.prc')
# A clip for one of them, and a model that has no skeleton.
clip = next((NORMAL / 'motion/s10_island').glob('*.nuanmb'), None)
if clip is not None:
    (root / 'motion/stc_s00_island').mkdir(parents=True)
    shutil.copyfile(clip, root / 'motion/stc_s00_island/stc_s00_island_00.nuanmb')
shutil.copytree(NORMAL / 'model/s10_island', root / 'model/transition_temporary')
for file in (root / 'model/transition_temporary').glob('*.nusktb'):
    file.unlink()

mine = bpy.data.objects.new('Mine', None)
scene.collection.objects.link(mine)
kinds = ('objects', 'meshes', 'armatures', 'actions', 'collections', 'texts', 'lights')
before = {kind: len(getattr(bpy.data, kind)) for kind in kinds}


def shown():
    parent = importer.stage_collections(scene)[0]
    layer = importer._layer_collection(context.view_layer.layer_collection, parent)
    return {child.collection[importer.MODEL_KEY] for child in layer.children
            if not child.hide_viewport and not child.exclude}


assert bpy.ops.sub.import_stage(directory=str(work / 'castle')) == {'FINISHED'}
assert ssp.stage_root == str(root), ssp.stage_root
assert scene.render.fps == (60 if scene.frame_end > 1 else 24), 'game clips are made for 60 fps'
form = importer.imported_form(ssp)
assert form.looks == [0, 1] and [item[1] for item in importer.look_items(ssp)] == ['Area 1', 'Area 2']
assert shown() == {'stc_s00_island'}, shown()
assert len([obj for obj in scene.objects if obj.get(vp.STAGE_MODEL_KEY)]) == 3
assert Path(ssp.stage_cubemap_path).name == 'reflection_cubemap_00.nutexb'
assert {Path(grid['sub_shpc_source']).name for _role, grid in folder_mod._shpc_roots(context)} == {
    'chara_s00.shpcanim', 'stage_s00.shpcanim'}

# -- another area, and an edited grid that has to survive it ---------------------
dict(folder_mod._shpc_roots(context))['chara'].sub_shpc.intensity = 1.5
ssp.stage_look = '1'
assert shown() == {'stc_s01_island'}, shown()
assert Path(ssp.stage_cubemap_path).name == 'reflection_cubemap_01.nutexb'
assert Path(importer.light_nuanmb.find_stage_light_collection(context)['sub_stage_light_source']).name == 'light01.nuanmb'
assert {Path(grid['sub_shpc_source']).name for _role, grid in folder_mod._shpc_roots(context)} == {
    'chara_s01.shpcanim', 'stage_s01.shpcanim'}

# Export keeps the names of the files, and writes the edit of the area that isn't shown.
report = dict(folder_mod.export_render_folder(context, work / 'out'))
assert report['chara_s00.shpcanim'] == 'written' and report['chara_s01.shpcanim'] == 'copied', report
assert report['reflection_cubemap_01.nutexb'] == 'copied' and 'chara.shpcanim' not in report, report
source = render / 'chara_s01.shpcanim'
assert (work / 'out/chara_s01.shpcanim').read_bytes() == source.read_bytes()

ssp.stage_look = '0'
assert shown() == {'stc_s00_island'}, shown()
assert abs(dict(folder_mod._shpc_roots(context))['chara'].sub_shpc.intensity - 1.5) < 1e-6

# -- Fast Playback pauses curves, and removing the stage while it runs is safe ----
arm = next(obj for obj in scene.objects if obj.name.startswith('stc_s00_island') and obj.type == 'ARMATURE')
action = getattr(arm.data.animation_data, 'action', None)
groups = vp._material_groups(action) if action is not None else []
drivers = list(vp._constant_visibility_drivers(arm))
with patch.object(vp, '_fast_playback_can_engage', return_value=True), \
        patch.object(vp, '_file_plays_materials', side_effect=lambda _context, obj: obj == arm and bool(groups)):
    vp._fast_playback_engage(context)
    assert all(group.mute for group in groups)
    assert all(curve.mute for _mesh, curve in drivers)
    vp._fast_playback_restore(context)
    assert not any(group.mute for group in groups)
    assert not any(curve.mute for _mesh, curve in drivers)
    vp._fast_playback_engage(context)
    assert bpy.ops.sub.remove_stage() == {'FINISHED'}
    assert not vp._fast_play_active and not vp._fast_play_saved_drivers and not vp._fast_play_saved_groups

after = {kind: len(getattr(bpy.data, kind)) for kind in kinds}
assert after == before, (before, after)
assert mine.name in scene.collection.objects
assert not (ssp.stage_root or ssp.stage_cubemap_path or ssp.stage_param_path or ssp.stage_render_folder)

# -- replacing keeps one stage; objects the user put in it stay --------------------
assert bpy.ops.sub.import_stage(directory=str(root), motion=False, lighting=False) == {'FINISHED'}
parent = importer.stage_collections(scene)[0]
parent.objects.link(mine)
assert bpy.ops.sub.import_stage(directory=str(root), motion=False, lighting=False) == {'FINISHED'}
assert len(importer.stage_collections(scene)) == 1
assert mine.name in scene.collection.objects

# -- stopping takes everything away again -------------------------------------------
assert bpy.ops.sub.remove_stage() == {'FINISHED'}
from importlib import import_module
progress = import_module(MODULE + '.source.core.progress')
scene.frame_start, scene.frame_end = frames = (3, 77)
scene.render.fps = 30
steps = importer.import_steps(context, root)
for _ in range(3):
    next(steps)
progress._stack[0].request_cancel()
assert progress.finish_steps(steps) is None
assert {kind: len(getattr(bpy.data, kind)) for kind in kinds} == before
assert not vp._loading_held and not ssp.stage_root
assert (scene.frame_start, scene.frame_end) == frames, (scene.frame_start, scene.frame_end)
assert scene.render.fps == 30

# -- a stage from the game dump, picked by name ---------------------------------------
if context.preferences.addons.get(MODULE) is None:
    context.preferences.addons.new().module = MODULE
prefs = importlib.import_module(MODULE + '.source.core.addon_preferences').get_addon_preferences(context)
prefs.game_dump_folder = ''
assert ssp.stage_game == 'NONE' and importer.game_stages_dir(context) is None
shutil.copytree(root, work / 'dump/stage/fe_siege/normal')
for form_name in ('normal', 'battle'):
    (work / 'dump/stage/end' / form_name / 'model').mkdir(parents=True)
prefs.game_dump_folder = str(work / 'dump')
assert [item[:2] for item in importer.game_stage_items(ssp, context)] == [
    ('NONE', 'Choose a Stage'), ('fe_siege', 'Castle Siege'), ('end', 'Final Destination')]
ssp.stage_game = 'fe_siege'
assert bpy.ops.sub.import_stage(
    'INVOKE_DEFAULT', directory=str(importer.game_stages_dir(context) / ssp.stage_game), browse=False) == {'FINISHED'}
assert Path(ssp.stage_root) == work / 'dump/stage/fe_siege/normal', ssp.stage_root
assert scene.render.fps == 30, 'the rate was picked by the user'
assert bpy.ops.sub.remove_stage() == {'FINISHED'}
# The list gets shorter, but the pick must never turn into another stage.
ssp.stage_form = 'battle'
assert [item[0] for item in importer.game_stage_items(ssp, context)] == ['NONE', 'end'] and ssp.stage_game == 'NONE'
ssp.stage_form = 'normal'
assert ssp.stage_game == 'fe_siege'

# -- a folder without a stage says so ------------------------------------------------
try:
    bpy.ops.sub.import_stage(directory=str(work / 'out/light'))
    raise AssertionError('expected an error')
except RuntimeError as error:
    assert 'No stage in' in str(error), error

shutil.rmtree(work, ignore_errors=True)
addon_utils.disable(MODULE, default_set=True)
print('STAGE IMPORT PASSED')
profile.cleanup()
