from pathlib import Path

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0].replace('default_set=False', 'default_set=True'), str(fixture), 'exec'))
prefs_module = importlib.import_module(MODULE + '.source.core.addon_preferences')
prefs = prefs_module.get_addon_preferences()
assert prefs is not None
entry = prefs.toolbar_buttons.add()
entry.label = 'My group'
entry.is_group = True
entry.uid = 'group-1'
entry.expanded = True
entry.color = (.1, .2, .3)
entry = prefs.toolbar_buttons.add()
entry.idname = 'sub.set_fps_preset'
entry.props = '{"fps": 24}'
entry.group = 'group-1'
entry.icon = 'TIME'
entry.show_icon = True
fields = prefs_module.SUB_PG_toolbar_button.__annotations__
def snapshot():
    return [{name: tuple(item.color) if name == 'color' else getattr(item, name)
             for name in fields} for item in prefs_module.get_addon_preferences().toolbar_buttons]
expected = snapshot()
addon_utils.disable(MODULE, default_set=True, handle_error=on_error)
assert not errors, errors
assert prefs_module._toolbar_settings_path().is_file()
addon_utils.enable(MODULE, default_set=True, handle_error=on_error)
assert not errors, errors
prefs_module._restore_toolbar_settings()
assert snapshot() == expected, snapshot()
prefs_module._restore_toolbar_settings()
assert snapshot() == expected
prefs_module.get_addon_preferences().toolbar_buttons.clear()
addon_utils.disable(MODULE, default_set=True, handle_error=on_error)
addon_utils.enable(MODULE, default_set=True, handle_error=on_error)
assert not errors, errors
prefs_module._restore_toolbar_settings()
assert snapshot() == []
print('TOOLBAR DISABLE / ENABLE PERSISTENCE PASSED')
