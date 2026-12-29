"""Stage render folder: light sets, cube map, SH grids and render_param.prc.

Needs the gitignored .tests/stage_render fixture (a copy of a stage's normal/
folder); skips cleanly without it. Run with Blender --background
--factory-startup --python-exit-code 1 --python this_file.
"""
from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

import shutil
import tempfile

import numpy as np

NORMAL = Path(__file__).resolve().parents[2] / '.tests/stage_render/normal'
if not (NORMAL / 'render/light/light00.nuanmb').is_file():
    print('STAGE RENDER FOLDER SKIPPED (fixture missing)')
    profile.cleanup()
    raise SystemExit(0)

stage = importlib.import_module(MODULE + '.source.stage')
folder_mod = stage.render_folder
lights = stage.light_nuanmb
cubemap = stage.cubemap
params = stage.render_param
ssbh = importlib.import_module(MODULE + '.dependencies.ssbh_data_py')
pyprc_mod = importlib.import_module(MODULE + '.dependencies.pyprc')
import pyprc

context = bpy.context
ssp = context.scene.sub_scene_properties
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)

# -- cube map orientation (pure math) -------------------------------------------
faces = np.zeros((6, 8, 8, 4), dtype=np.float32)
for index in range(6):
    faces[index, :, :, 0] = index / 5.0
    faces[index, :, :, 3] = 1.0
equirect = cubemap.cube_to_equirect(faces, 64)
assert equirect.shape == (32, 64, 4), equirect.shape
face_at = lambda row, col: int(round(equirect[row, col, 0] * 5))
assert face_at(31, 10) == 2, 'top of the world (Blender +Z) is Smash +Y'
assert face_at(0, 10) == 3, 'bottom is Smash -Y'
assert face_at(16, 16) == 5, 'a quarter of the way across is Blender +Y, Smash -Z'
assert face_at(16, 48) == 4, 'three quarters is Blender -Y, Smash +Z'
assert face_at(16, 32) == 0, 'Blender +X is Smash +X'

# -- fixture: render/ + lut/, with a second light set --------------------------
work = Path(tempfile.mkdtemp(prefix='sub_stage_render_'))
shutil.copytree(NORMAL / 'render', work / 'normal/render')
shutil.copytree(NORMAL / 'lut', work / 'normal/lut')
render = work / 'normal/render'
shutil.copyfile(render / 'light/light00.nuanmb', render / 'light/light01.nuanmb')
sources = {path.relative_to(render).as_posix(): path.read_bytes() for path in render.rglob('*') if path.is_file()}

# Accepts the stage folder as well as render/ itself.
report = dict(folder_mod.import_render_folder(context, work / 'normal'))
assert all(status == 'loaded' for status in report.values()), report
assert ssp.stage_render_folder == str(render)

sets = lights.light_set_collections()
assert [lights.light_set_name(c) for c in sets] == ['light00', 'light01'], [c.name for c in sets]
light00, light01 = sets
assert ssp.stage_light_active_set == light00.name
assert not light00.hide_viewport and light01.hide_viewport
assert lights.find_stage_light_collection(context) == light00

image = bpy.data.images.get(cubemap.IMAGE_NAME)
assert image is not None and image.size[0] == 2 * image.size[1], image and tuple(image.size)
assert context.scene.world.name == cubemap.WORLD_NAME
assert ssp.stage_lut_path.endswith('color_grading_lut.nutexb')
assert len(context.scene.sub_stage_render_params) > 100

# -- unchanged export: every file byte-identical ------------------------------
out = work / 'out1'
report = dict(folder_mod.export_render_folder(context, out))
assert all(status == 'copied' for status in report.values()), report
for name, data in sources.items():
    assert (out / name).read_bytes() == data, name
assert not (out / 'color_grading_lut.nutexb').exists()

# -- switching sets ------------------------------------------------------------
ssp.stage_light_set_index = bpy.data.collections.find(light01.name)
assert ssp.stage_light_active_set == light01.name
assert light00.hide_viewport and not light01.hide_viewport
assert lights.find_stage_light_collection(context) == light01
# The ambient fill stays visible: it moves into the active set.
fill = lights._find_fill_light(context)
assert fill is not None and fill.name in light01.objects, fill and fill.users_collection[:]

# -- edit light01 only -----------------------------------------------------------
light = next(obj for obj in light01.objects if obj.type == 'LIGHT' and obj.get('sub_stage_light_node') == 'LightChr')
anim = light.data.animation_data
curve = None
if anim is not None and anim.action is not None:
    curve = next((fc for fc in lights.get_fcurves(anim.action, 'LIGHT') if fc.data_path == 'energy'), None)
if curve is not None:
    for point in curve.keyframe_points:
        point.co[1] *= 2.0
        point.handle_left[1] *= 2.0
        point.handle_right[1] *= 2.0
    curve.update()
else:
    light.data.energy *= 2.0
assert lights.light_set_changed(context, light01)
assert not lights.light_set_changed(context, light00)

# ...and one render param, and the chara SH intensity.
row = next(r for r in context.scene.sub_stage_render_params if r.name == 'ssao_param/threshold')
row.float_value = 0.5
chara = dict(folder_mod._shpc_roots(context))['chara']
chara.sub_shpc.intensity = 1.5

out = work / 'out2'
report = dict(folder_mod.export_render_folder(context, out))
assert report['light/light01.nuanmb'] == 'written', report
assert report['light/light00.nuanmb'] == 'copied', report
assert report['render_param.prc'] == 'written', report
assert report['chara.shpcanim'] == 'written' and report['stage.shpcanim'] == 'copied', report
assert (out / 'light/light00.nuanmb').read_bytes() == sources['light/light00.nuanmb']
assert (out / 'stage.shpcanim').read_bytes() == sources['stage.shpcanim']


def custom_float(path):
    anim = ssbh.anim_data.read_anim(str(path))
    for group in anim.groups:
        for node in group.nodes:
            if node.name == 'LightChr':
                track = next(t for t in node.tracks if t.name == 'CustomFloat0')
                return list(track.values)


before, after = custom_float(render / 'light/light01.nuanmb'), custom_float(out / 'light/light01.nuanmb')
assert abs(after[0] - 2.0 * before[0]) < 1e-3 * max(1.0, abs(before[0])), (before[:3], after[:3])

pyprc.hash.load_labels(str(Path(pyprc_mod.__file__).with_name('ParamLabels.csv')))


def leaves(path):
    return {key: value for key, _label, _kind, value in params._walk(pyprc.param(str(path)), [], [])}


old, new = leaves(render / 'render_param.prc'), leaves(out / 'render_param.prc')
changed = [key for key in old if str(old[key]) != str(new[key])]
assert len(changed) == 1 and abs(new[changed[0]] - 0.5) < 1e-6, changed

# A written set becomes the new unedited baseline.
assert not lights.light_set_changed(context, light01)

# -- add / remove sets ------------------------------------------------------------
assert bpy.ops.sub.stage_light_set_add() == {'FINISHED'}
names = [lights.light_set_name(c) for c in lights.light_set_collections()]
assert names == ['light00', 'light01', 'light02'], names
assert lights.light_set_name(lights.find_stage_light_collection(context)) == 'light02'
report = dict(folder_mod.export_render_folder(context, work / 'out3'))
assert report['light/light02.nuanmb'] == 'written', report
assert custom_float(work / 'out3/light/light02.nuanmb') == custom_float(out / 'light/light01.nuanmb')
assert bpy.ops.sub.stage_light_set_remove() == {'FINISHED'}
assert [lights.light_set_name(c) for c in lights.light_set_collections()] == ['light00', 'light01']
assert ssp.stage_light_active_set in {c.name for c in lights.light_set_collections()}

# -- world toggle restores the previous world ------------------------------------
ssp.stage_cubemap_use_world = False
assert context.scene.world is None or context.scene.world.name != cubemap.WORLD_NAME
ssp.stage_cubemap_use_world = True
assert context.scene.world.name == cubemap.WORLD_NAME

# -- the panel draws: every prop, operator and list it names exists ------------------
class Layout:
    """Stands in for UILayout headlessly and checks what the panel refers to."""

    def __getattr__(self, name):
        return lambda *args, **kwargs: Layout()

    def prop(self, data, name, **kwargs):
        if name.startswith('["'):
            assert name[2:-2] in data.keys(), name
        else:
            assert hasattr(data, name), (data, name)

    def operator(self, idname, **kwargs):
        category, name = idname.split('.')
        getattr(getattr(bpy.ops, category), name).get_rna_type()
        return Layout()

    def template_list(self, list_type, _id, data, prop, active_data, active_prop, **kwargs):
        assert hasattr(bpy.types, list_type), list_type
        assert hasattr(data, prop) and hasattr(active_data, active_prop), (prop, active_prop)


panel = stage.panel.SUB_PT_stage_tools
for flag in ('stage_folder_expanded', 'stage_light_expanded', 'stage_reflection_expanded',
             'stage_shpc_expanded', 'stage_params_expanded', 'stage_bf_ref_expanded'):
    setattr(ssp, flag, True)
context.view_layer.objects.active = next(obj for obj in light01.objects if obj.type == 'LIGHT')
methods = {name: value for name, value in vars(panel).items() if name == 'draw' or name.startswith('_draw')}
panel.draw(type('Draw', (), {**methods, 'layout': Layout()})(), context)

print('STAGE RENDER FOLDER PASSED')
profile.cleanup()
