from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
anim_data = importlib.import_module(MODULE + '.source.anim.anim_data')

for screens, expected in (([], False), ([None], False),
                          ([SimpleNamespace(is_animation_playing=False)], False),
                          ([SimpleNamespace(is_animation_playing=False),
                            SimpleNamespace(is_animation_playing=True)], True)):
    context = SimpleNamespace(window_manager=SimpleNamespace(
        windows=[SimpleNamespace(screen=screen) for screen in screens]))
    with patch.object(anim_data, 'bpy', SimpleNamespace(context=context)):
        assert anim_data._is_playing_animation() is expected

# Edits made during playback are styled once it stops, not dropped.
with patch.object(anim_data, '_is_playing_animation', return_value=True), \
        patch.object(bpy.app.timers, 'is_registered', return_value=False), \
        patch.object(bpy.app.timers, 'register') as register, \
        patch.object(anim_data, 'apply_dopesheet_key_colors') as style:
    anim_data.dummy_update(None, bpy.context)
    register.assert_called_once_with(anim_data._style_visibility_soon, first_interval=0.05)
    assert anim_data._style_visibility_soon() == 0.25
    style.assert_not_called()

with patch.object(anim_data, '_is_playing_animation', return_value=False), \
        patch.object(bpy.app.timers, 'is_registered', return_value=False), \
        patch.object(bpy.app.timers, 'register') as register:
    anim_data.dummy_update(None, bpy.context)
    register.assert_called_once_with(anim_data._style_visibility_soon, first_interval=0.05)

with patch.object(anim_data, '_is_playing_animation', return_value=False), \
        patch.object(bpy.app.timers, 'is_registered', return_value=True), \
        patch.object(bpy.app.timers, 'register') as register:
    anim_data.dummy_update(None, bpy.context)
    register.assert_not_called()

with patch.object(anim_data, '_is_playing_animation', return_value=False), \
        patch.object(anim_data, 'apply_dopesheet_key_colors') as style:
    assert anim_data._style_visibility_soon() is None
    style.assert_called_once_with()
print('VISIBILITY PLAYBACK GUARDS PASSED')
