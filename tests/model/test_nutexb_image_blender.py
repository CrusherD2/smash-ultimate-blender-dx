"""Open and replace images straight from .nutexb, and copy them through on export.

Run with Blender --background --factory-startup --python-exit-code 1
--python this_file.
"""
from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

import shutil
import subprocess
import tempfile
from types import SimpleNamespace

nutexb_image = importlib.import_module(MODULE + '.source.model.material.texture.nutexb_image')
export_nutexb = importlib.import_module(MODULE + '.source.model.material.texture.export_nutexb')
create_matl = importlib.import_module(MODULE + '.source.model.material.create_blender_materials_from_matl')
matl_data = importlib.import_module(MODULE + '.dependencies').ssbh_data_py.matl_data
encoder = importlib.import_module(
    MODULE + '.source.model.material.texture.convert_nutexb_to_png').get_ultimate_tex_path()
UTEX = importlib.import_module(MODULE + '.source.model.material.texture.convert_nutexb_to_png')

work = Path(tempfile.mkdtemp(prefix='sub_nutexb_test_'))


def make_nutexb(name, rgba, format='R8G8B8A8Srgb', *extra):
    image = bpy.data.images.new(name + '_src', 4, 4, alpha=True)
    image.pixels[:] = list(rgba) * 16
    png = work / (name + '.png')
    image.filepath_raw = str(png)
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)
    path = work / (name + '.nutexb')
    subprocess.run([str(encoder), str(png), str(path), '--format', UTEX.ultimate_tex_format(format), *extra],
                   check=True, capture_output=True)
    return path


def footer(path):
    """(format id, mipmap count) from a .nutexb footer."""
    data = Path(path).read_bytes()[-112:]
    return int.from_bytes(data[80:84], 'little'), int.from_bytes(data[88:92], 'little')


red = make_nutexb('red_col', (1.0, 0.0, 0.0, 1.0))
blue = make_nutexb('blue_nor', (0.0, 0.0, 1.0, 1.0), 'R8G8B8A8Unorm')
# Some shipped normal maps are stored as sRGB, and the game reads them that way.
srgb_normal = make_nutexb('srgb_nor', (0.5, 0.5, 1.0, 1.0), 'R8G8B8A8Srgb')

# Open: a packed, decoded image that remembers its source file.
image = nutexb_image.load_nutexb_image(red)
assert image.name == 'red_col', image.name
assert image.packed_file is not None
assert tuple(image.size) == (4, 4), tuple(image.size)
assert abs(image.pixels[0] - 1.0) < 0.02 and abs(image.pixels[2]) < 0.02, image.pixels[:4]
assert Path(image[nutexb_image.SOURCE_KEY]) == red
assert nutexb_image.unchanged_source_nutexb(image) == red
assert image.colorspace_settings.name == 'sRGB'

# The file's own format decides the color space, not its name.
assert nutexb_image.load_nutexb_image(blue).colorspace_settings.name == 'Non-Color'
assert nutexb_image.load_nutexb_image(srgb_normal).colorspace_settings.name == 'sRGB'

# Replace keeps the image datablock (and so every user of it) and its name.
target = bpy.data.images.new('slot_texture', 8, 8)
target.colorspace_settings.name = 'Non-Color'
replaced = nutexb_image.load_nutexb_image(red, target)
assert replaced == target and replaced.name == 'slot_texture'
assert tuple(replaced.size) == (4, 4)
assert replaced.colorspace_settings.name == 'Non-Color'
assert nutexb_image.unchanged_source_nutexb(replaced) == red

# Painting over the image breaks the link to the source file.
replaced.pixels[0] = 0.25
assert nutexb_image.unchanged_source_nutexb(replaced) is None

# A missing source file also falls back to re-encoding.
image[nutexb_image.SOURCE_KEY] = str(work / 'gone.nutexb')
assert nutexb_image.unchanged_source_nutexb(image) is None
image[nutexb_image.SOURCE_KEY] = str(red)

# Export copies the untouched source byte-for-byte.
material = bpy.data.materials.new('CopyThrough')
material.sub_matl_data.shader_label = 'SFX_PBS_0100000008008269_opaque'
texture = material.sub_matl_data.textures.add()
texture.param_id_name = 'Texture0'
texture.image = image
out = work / 'export'
out.mkdir()
reports = []
reporter = SimpleNamespace(report=lambda level, message: reports.append((level, message)))
export_nutexb.export_nutexb_from_blender_materials(reporter, {material}, out)
assert (out / 'red_col.nutexb').read_bytes() == red.read_bytes(), reports
assert any('copied' in message.lower() for _level, message in reports), reports

# Changing the color space means the source file no longer matches what the user wants.
fresh = nutexb_image.load_nutexb_image(red)
fresh.colorspace_settings.name = 'Non-Color'
assert nutexb_image.unchanged_source_nutexb(fresh) is None
fresh.colorspace_settings.name = 'sRGB'
assert nutexb_image.unchanged_source_nutexb(fresh) == red

# A copied or cloned project gets new timestamps but the same bytes: still unchanged.
stat = red.stat()
os.utime(red, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
assert nutexb_image.unchanged_source_nutexb(fresh) == red

# A source file rewritten on disk since loading is no longer what Blender shows.
original = red.read_bytes()
rewritten = bytearray(original)
rewritten[0] ^= 0xFF
red.write_bytes(rewritten)
assert nutexb_image.unchanged_source_nutexb(fresh) is None
red.write_bytes(original)
os.utime(red, ns=(stat.st_atime_ns, stat.st_mtime_ns))
assert nutexb_image.unchanged_source_nutexb(fresh) == red

# Textures imported with a model copy through too, including the normal map
# the importer switches to Non-Color after loading it.
model_dir = work / 'model'
model_dir.mkdir()
shutil.copyfile(red, model_dir / 'red_col.nutexb')
shutil.copyfile(blue, model_dir / 'blue_nor.nutexb')
shutil.copyfile(srgb_normal, model_dir / 'srgb_nor.nutexb')
# Some shipped mods have bad footers (Amy's c120 claims 11 mipmaps on a 512x512
# texture). Older decoders rejected them; the game loads them, so whether or not
# the decoder manages a preview, they must survive a round trip byte for byte.
bad = bytearray(red.read_bytes())
bad[len(bad) - 112 + 88:len(bad) - 112 + 92] = (5).to_bytes(4, 'little')
(model_dir / 'bad_emi.nutexb').write_bytes(bad)
matl = matl_data.MatlData()
matl.entries = [matl_data.MatlEntryData('imported', 'SFX_PBS_0100000008008269_opaque', textures=[
    matl_data.TextureParam(matl_data.ParamId.Texture0, 'red_col'),
    matl_data.TextureParam(matl_data.ParamId.Texture4, 'blue_nor'),
    matl_data.TextureParam(matl_data.ParamId.Texture5, 'bad_emi'),
    matl_data.TextureParam(matl_data.ParamId.Texture6, 'srgb_nor'),
], samplers=[
    matl_data.SamplerParam(matl_data.ParamId.Sampler0, matl_data.SamplerData()),
    matl_data.SamplerParam(matl_data.ParamId.Sampler4, matl_data.SamplerData()),
    matl_data.SamplerParam(matl_data.ParamId.Sampler5, matl_data.SamplerData()),
    matl_data.SamplerParam(matl_data.ParamId.Sampler6, matl_data.SamplerData()),
])]
imported = create_matl.create_blender_materials_from_matl(reporter, matl, str(model_dir))['imported']
slots = {texture.param_id_name: texture.image for texture in imported.sub_matl_data.textures}
assert slots['Texture4'].colorspace_settings.name == 'Non-Color'
# A data slot whose file is sRGB shows as the game reads it, and still copies through.
assert slots['Texture6'].colorspace_settings.name == 'sRGB'
assert nutexb_image.unchanged_source_nutexb(slots['Texture6']) == model_dir / 'srgb_nor.nutexb'
assert nutexb_image.unchanged_source_nutexb(slots['Texture0']) == model_dir / 'red_col.nutexb'
assert nutexb_image.unchanged_source_nutexb(slots['Texture4']) == model_dir / 'blue_nor.nutexb'
assert nutexb_image.unchanged_source_nutexb(slots['Texture5']) == model_dir / 'bad_emi.nutexb'
imported_out = work / 'export_imported'
imported_out.mkdir()
reports.clear()
export_nutexb.export_nutexb_from_blender_materials(reporter, {imported}, imported_out)
for name in ('red_col', 'blue_nor', 'bad_emi', 'srgb_nor'):
    assert (imported_out / f'{name}.nutexb').read_bytes() == (model_dir / f'{name}.nutexb').read_bytes(), (name, reports)

# A painted texture is re-encoded in its source's format, not always BC7, with the
# same mipmapping; the color space picks the sRGB or linear variant.
BC1_UNORM, BC1_SRGB, BC7_SRGB = 0x0480, 0x0485, 0x04e5
painted_sources = {
    'bc1_col': make_nutexb('bc1_col', (0.2, 0.6, 0.9, 1.0), 'BC1Srgb'),
    'bc1lin_col': make_nutexb('bc1lin_col', (0.2, 0.6, 0.9, 1.0), 'BC1Srgb'),
    'flat_col': make_nutexb('flat_col', (0.2, 0.6, 0.9, 1.0), 'BC7Srgb', '--no-mipmaps'),
}
painted_material = bpy.data.materials.new('Painted')
painted_material.sub_matl_data.shader_label = 'SFX_PBS_0100000008008269_opaque'
for name, path in painted_sources.items():
    painted = nutexb_image.load_nutexb_image(path)
    painted.pixels[0] = 0.0
    if name == 'bc1lin_col':
        painted.colorspace_settings.name = 'Non-Color'
    slot = painted_material.sub_matl_data.textures.add()
    slot.param_id_name = slot.node_name = 'Texture0'
    slot.image = painted
painted_out = work / 'export_painted'
painted_out.mkdir()
reports.clear()
export_nutexb.export_nutexb_from_blender_materials(reporter, {painted_material}, painted_out)
assert footer(painted_out / 'bc1_col.nutexb') == footer(painted_sources['bc1_col']), reports
assert footer(painted_out / 'bc1_col.nutexb')[0] == BC1_SRGB
assert footer(painted_out / 'bc1lin_col.nutexb')[0] == BC1_UNORM, reports
assert footer(painted_out / 'flat_col.nutexb') == (BC7_SRGB, 1), footer(painted_out / 'flat_col.nutexb')

# Operators: open into the file, replace a named image.
before = set(bpy.data.images)
assert bpy.ops.sub.open_nutexb_image(filepath=str(blue)) == {'FINISHED'}
opened = [img for img in bpy.data.images if img not in before]
assert len(opened) == 1 and opened[0].name.startswith('blue_nor'), opened
assert bpy.ops.sub.replace_image_nutexb(filepath=str(blue), image_name='slot_texture') == {'FINISHED'}
assert Path(bpy.data.images['slot_texture'][nutexb_image.SOURCE_KEY]) == blue

print('NUTEXB IMAGE PASSED')
profile.cleanup()
