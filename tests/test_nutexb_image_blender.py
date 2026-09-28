"""Open and replace images straight from .nutexb, and copy them through on export.

Run with Blender --background --factory-startup --python-exit-code 1
--python this_file.
"""
from pathlib import Path
fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

import subprocess
import tempfile
from types import SimpleNamespace

nutexb_image = importlib.import_module(MODULE + '.source.model.material.texture.nutexb_image')
export_nutexb = importlib.import_module(MODULE + '.source.model.material.texture.export_nutexb')
encoder = importlib.import_module(
    MODULE + '.source.model.material.texture.convert_nutexb_to_png').get_ultimate_tex_path()

work = Path(tempfile.mkdtemp(prefix='sub_nutexb_test_'))


def make_nutexb(name, rgba):
    image = bpy.data.images.new(name + '_src', 4, 4, alpha=True)
    image.pixels[:] = list(rgba) * 16
    png = work / (name + '.png')
    image.filepath_raw = str(png)
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)
    path = work / (name + '.nutexb')
    subprocess.run([str(encoder), str(png), str(path), '--format', 'R8G8B8A8Srgb'],
                   check=True, capture_output=True)
    return path


red = make_nutexb('red_col', (1.0, 0.0, 0.0, 1.0))
blue = make_nutexb('blue_nor', (0.0, 0.0, 1.0, 1.0))

# Open: a packed, decoded image that remembers its source file.
image = nutexb_image.load_nutexb_image(red)
assert image.name == 'red_col', image.name
assert image.packed_file is not None
assert tuple(image.size) == (4, 4), tuple(image.size)
assert abs(image.pixels[0] - 1.0) < 0.02 and abs(image.pixels[2]) < 0.02, image.pixels[:4]
assert Path(image[nutexb_image.SOURCE_KEY]) == red
assert nutexb_image.unchanged_source_nutexb(image) == red
assert image.colorspace_settings.name == 'sRGB'

# Normal / PRM style names open as non-color data.
assert nutexb_image.load_nutexb_image(blue).colorspace_settings.name == 'Non-Color'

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

# Operators: open into the file, replace a named image.
before = set(bpy.data.images)
assert bpy.ops.sub.open_nutexb_image(filepath=str(blue)) == {'FINISHED'}
opened = [img for img in bpy.data.images if img not in before]
assert len(opened) == 1 and opened[0].name.startswith('blue_nor'), opened
assert bpy.ops.sub.replace_image_nutexb(filepath=str(blue), image_name='slot_texture') == {'FINISHED'}
assert Path(bpy.data.images['slot_texture'][nutexb_image.SOURCE_KEY]) == blue

print('NUTEXB IMAGE PASSED')
profile.cleanup()
