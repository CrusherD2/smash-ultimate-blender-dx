"""Copy-through survives moving the project: source .nutexb paths are also kept relative to the .blend.

Run with Blender --background --factory-startup --python-exit-code 1
--python this_file.
"""
from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

import shutil
import subprocess
import tempfile

nutexb_image = importlib.import_module(MODULE + '.source.model.material.texture.nutexb_image')
encoder = importlib.import_module(
    MODULE + '.source.model.material.texture.convert_nutexb_to_png').get_ultimate_tex_path()
UTEX = importlib.import_module(MODULE + '.source.model.material.texture.convert_nutexb_to_png')

root = Path(tempfile.mkdtemp(prefix='sub_nutexb_paths_'))
project = root / 'project'
(project / 'model').mkdir(parents=True)
png = root / 'moved_col.png'
source_image = bpy.data.images.new('moved_col_src', 4, 4, alpha=True)
source_image.filepath_raw = str(png)
source_image.file_format = 'PNG'
source_image.save()
bpy.data.images.remove(source_image)
nutexb = project / 'model' / 'moved_col.nutexb'
subprocess.run([str(encoder), str(png), str(nutexb), '--format', UTEX.ultimate_tex_format('BC7Srgb')], check=True, capture_output=True)

# Loaded before the .blend has ever been saved, so only saving can record a relative path.
image = nutexb_image.load_nutexb_image(nutexb)
image.use_fake_user = True
bpy.ops.wm.save_as_mainfile(filepath=str(project / 'scene.blend'))

moved = root / 'moved_project'
shutil.move(str(project), str(moved))
bpy.ops.wm.open_mainfile(filepath=str(moved / 'scene.blend'))
image = bpy.data.images['moved_col']
assert not (project / 'model' / 'moved_col.nutexb').exists()
assert nutexb_image.unchanged_source_nutexb(image) == moved / 'model' / 'moved_col.nutexb', dict(image.items())

# With both the old and the relative location gone, the image re-encodes.
shutil.rmtree(moved / 'model')
assert nutexb_image.unchanged_source_nutexb(image) is None

print('NUTEXB SOURCE PATHS PASSED')
profile.cleanup()
