"""Export Doctor texture checks: what the .nutexb export would get wrong, found before exporting.

Run with Blender --background --factory-startup --python-exit-code 1 --python this_file.
"""
from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

import subprocess
import tempfile
from types import SimpleNamespace

core = importlib.import_module(MODULE + '.source.doctor.core')
doctor = importlib.import_module(MODULE + '.source.doctor')
nutexb_image = importlib.import_module(MODULE + '.source.model.material.texture.nutexb_image')
encoder = importlib.import_module(
    MODULE + '.source.model.material.texture.convert_nutexb_to_png').get_ultimate_tex_path()
UTEX = importlib.import_module(MODULE + '.source.model.material.texture.convert_nutexb_to_png')

work = Path(tempfile.mkdtemp(prefix='sub_doctor_textures_'))

bpy.ops.object.armature_add()
armature = bpy.context.object
bpy.ops.mesh.primitive_cube_add()
mesh = bpy.context.object
mesh.parent = armature
material = bpy.data.materials.new('mat_body')
material.sub_matl_data.shader_label = 'SFX_PBS_0100000008008269_opaque'
mesh.data.materials.append(material)
bpy.context.scene.sub_scene_properties.model_export_arma = armature
bpy.context.view_layer.objects.active = armature


def slot(param, image):
    texture = material.sub_matl_data.textures.add()
    texture.param_id_name = param
    texture.node_name = param
    texture.image = image
    # Hand back the image: collection items move in memory when the collection grows.
    return image


def packed_image(name, width, height, colorspace='sRGB'):
    image = bpy.data.images.new(name, width, height, alpha=True)
    image.colorspace_settings.name = colorspace
    image.pack()
    return image


def texture_results():
    return core.run_checks(bpy.context, (core.SCOPE_MODEL,), only_check_ids={'textures'})


def about(results, image):
    return [result for result in results if f'"{image.name}"' in result.message]


odd = slot('Texture0', packed_image('odd_col', 6, 10))
normal_srgb = slot('Texture4', packed_image('body_nor', 8, 8, 'sRGB'))
col_linear = slot('Texture0', packed_image('body2_col', 8, 8, 'Non-Color'))
unsupported = slot('Texture1', packed_image('extra_col', 8, 8, 'Linear Rec.709'))
placeholder_image = bpy.data.images.new('missing_prm', 8, 8)
placeholder_image.source = 'FILE'
placeholder_image.filepath = ''
placeholder = slot('Texture6', placeholder_image)
fine = slot('Texture6', packed_image('fine_prm', 8, 8, 'Non-Color'))

# A 6x10 .nutexb stored uncompressed copies through as-is, so its size is fine.
png = work / 'odd_emi.png'
source_image = bpy.data.images.new('odd_emi_src', 6, 10, alpha=True)
source_image.filepath_raw = str(png)
source_image.file_format = 'PNG'
source_image.save()
nutexb = work / 'odd_emi.nutexb'
subprocess.run([str(encoder), str(png), str(nutexb), '--format', UTEX.ultimate_tex_format('R8G8B8A8Srgb')], check=True, capture_output=True)
copied = slot('Texture5', nutexb_image.load_nutexb_image(nutexb))
assert nutexb_image.unchanged_source_nutexb(copied) == nutexb

# Blender only sees a cubemap as a strip of its six faces, so an edited one would
# be written back as a flat 2D texture.
cube_png = work / 'cube_ref.png'
cube_source = bpy.data.images.new('cube_ref_src', 4, 4, alpha=True)
cube_source.filepath_raw = str(cube_png)
cube_source.file_format = 'PNG'
cube_source.save()
cube_nutexb = work / 'cube_ref.nutexb'
subprocess.run([str(encoder), str(cube_png), str(cube_nutexb), '--format', UTEX.ultimate_tex_format('BC7Srgb')], check=True, capture_output=True)
cube = slot('Texture7', nutexb_image.load_nutexb_image(cube_nutexb))
cube[nutexb_image.LAYERS_KEY] = 6  # what a six-layer file's footer records
cube.pixels[0] = 0.5

# Painted over, the 6x10 uncompressed .nutexb re-encodes as R8G8B8A8 again, which has no block size.
painted_png = work / 'odd_uncompressed_col.png'
painted_source = bpy.data.images.new('odd_uncompressed_src', 6, 10, alpha=True)
painted_source.filepath_raw = str(painted_png)
painted_source.file_format = 'PNG'
painted_source.save()
painted_nutexb = work / 'odd_uncompressed_col.nutexb'
subprocess.run([str(encoder), str(painted_png), str(painted_nutexb), '--format', UTEX.ultimate_tex_format('R8G8B8A8Srgb')],
               check=True, capture_output=True)
uncompressed = slot('Texture0', nutexb_image.load_nutexb_image(painted_nutexb))
uncompressed.pixels[0] = 0.5

results = texture_results()
assert not about(results, uncompressed), about(results, uncompressed)

[result] = about(results, cube)
assert result.severity == core.ERROR and 'cubemap' in result.message, result
assert result.fix_id == 'reload_source_nutexb' and not result.fix_is_safe, result
ok, message = core.run_fix(bpy.context, result)
assert ok, message
assert nutexb_image.unchanged_source_nutexb(cube) == cube_nutexb

# Sides that aren't multiples of 4 still encode, but get padded BC7 edge blocks.
[result] = about(results, odd)
assert result.severity == core.WARNING and not result.blocking, result
assert '6x10' in result.message and result.fix_id == 'resize_texture', result
assert result.target_type == core.TARGET_MATERIAL and result.target_name == mesh.name, result
assert result.sub_target == material.name, result
ok, message = core.run_fix(bpy.context, result)
assert ok, message
assert tuple(odd.size) == (8, 12), tuple(odd.size)

# Normal and PRM maps hold data: exporting them as sRGB shifts every value.
[result] = about(results, normal_srgb)
assert result.severity == core.WARNING and result.fix_id == 'set_texture_colorspace', result
assert result.fix_is_safe, result
ok, message = core.run_fix(bpy.context, result)
assert ok, message
assert normal_srgb.colorspace_settings.name == 'Non-Color'

# A color map as Non-Color exports as linear BC7 and looks washed out in game.
[result] = about(results, col_linear)
assert result.severity == core.WARNING and result.fix_id == 'set_texture_colorspace', result
assert not result.fix_is_safe, result
assert result.payload['colorspace'] == 'sRGB', result.payload

# Other color spaces fall back to linear BC7; saying so up front is safe to fix.
[result] = about(results, unsupported)
assert result.severity == core.WARNING and result.payload['colorspace'] == 'Non-Color', result
assert result.fix_is_safe, result

# An image with no pixels is skipped by the exporter, leaving the material without its texture.
[result] = about(results, placeholder)
assert result.severity == core.ERROR and 'no pixel data' in result.message, result

# Clean images, and images that copy through untouched, raise nothing of their own.
assert not about(results, fine), about(results, fine)
assert not about(results, copied), about(results, copied)

# One summary line says how many textures copy through and how many get re-encoded.
[summary] = [result for result in results if result.severity == core.INFO]
assert '1 copied' in summary.message and '7 re-encoded' in summary.message, summary.message

# After the fixes, the resized image and the normal map are clean.
results = texture_results()
assert not about(results, odd) and not about(results, normal_srgb), results

# A model export that doesn't write textures never hears about them.
bpy.context.scene.sub_doctor.run_before_export = True
reports = []
reporter = SimpleNamespace(include_numatb=True, include_nutexb=False,
                           report=lambda level, message: reports.append(message))
doctor.preflight(bpy.context, reporter, 'MODEL')
assert not [entry for entry in bpy.context.scene.sub_doctor.results if entry.check_id == 'textures'], reports
reporter.include_nutexb = True
doctor.preflight(bpy.context, reporter, 'MODEL')
assert [entry for entry in bpy.context.scene.sub_doctor.results if entry.check_id == 'textures'], reports

print('DOCTOR TEXTURES PASSED')
profile.cleanup()
