from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
import_anim = importlib.import_module(MODULE + '.source.anim.import_anim')
for overlay, main_path, overlay_path, expected in (
        (True, '//motion/body', '', '//motion/body'),
        (True, '//motion/body', '//motion/face', '//motion/face'),
        (True, '', '', ''),
        (False, '//motion/body', '//motion/face', '//motion/body')):
    browser = SimpleNamespace(animation_import_folder_path=overlay_path)
    ssp = SimpleNamespace(animation_import_folder_path=main_path, data_overlay_browser=browser)
    picker = SimpleNamespace(overlay=overlay, directory='stale path')
    select = Mock()
    context = SimpleNamespace(scene=SimpleNamespace(sub_scene_properties=ssp),
                              window_manager=SimpleNamespace(fileselect_add=select))
    result = import_anim.SUB_OP_select_animation_folder.invoke(picker, context, None)
    assert result == {'RUNNING_MODAL'}
    assert picker.directory == expected, picker.directory
    select.assert_called_once_with(picker)
print('OVERLAY FOLDER DEFAULT PASSED')
