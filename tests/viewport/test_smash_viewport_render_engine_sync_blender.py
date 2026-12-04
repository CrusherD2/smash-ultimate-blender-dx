"""Selecting Smash Viewport in Render Properties syncs the toggle both ways."""
from pathlib import Path
from unittest.mock import patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
vp = importlib.import_module(MODULE + '.source.viewport.smash_viewport')

scene = bpy.context.scene
ssp = scene.sub_scene_properties

with patch.object(vp, 'load_native_library'), patch.object(vp, '_ensure_preview'):
    # Start cleanly off in EEVEE
    ssp.smash_viewport = False
    initial_engine = scene.render.engine
    assert initial_engine != vp.ENGINE_ID
    assert not ssp.smash_viewport
    assert not vp._viewport_enabled(scene)

    # 1. Selecting Smash Viewport from the Render Properties dropdown turns it on
    scene.render.engine = vp.ENGINE_ID
    vp._on_engine_changed()
    assert ssp.smash_viewport is True, 'Render Engine -> SMASH_VIEWPORT must turn on ssp.smash_viewport'
    assert vp._viewport_enabled(scene) is True
    assert vp._timer_running is True

    # 2. Switching to another engine (Workbench) turns Smash Viewport off
    scene.render.engine = 'BLENDER_WORKBENCH'
    vp._on_engine_changed()
    assert ssp.smash_viewport is False, 'Render Engine -> Workbench must turn off ssp.smash_viewport'
    assert vp._viewport_enabled(scene) is False
    assert vp._timer_running is False

    # 3. Switching Cycles -> Smash Viewport -> Misc checkbox OFF restores Cycles
    scene.render.engine = 'CYCLES'
    vp._on_engine_changed()
    scene.render.engine = vp.ENGINE_ID
    vp._on_engine_changed()
    assert ssp.smash_viewport is True
    ssp.smash_viewport = False
    assert scene.render.engine == 'CYCLES', f'Expected CYCLES restored, got {scene.render.engine}'
    assert vp._timer_running is False

    # 4. File-load safety: a saved file with smash_viewport=False and leftover SMASH_VIEWPORT
    # engine still reverts to EEVEE/previous on _resume_if_enabled instead of auto-enabling.
    vp._ignore_update = True
    try:
        ssp.smash_viewport = False
        scene.render.engine = vp.ENGINE_ID
    finally:
        vp._ignore_update = False
    vp._resume_if_enabled()
    assert ssp.smash_viewport is False
    assert scene.render.engine != vp.ENGINE_ID

    # Restore clean initial engine
    scene.render.engine = initial_engine
    vp._on_engine_changed()

print('SMASH_VIEWPORT_RENDER_ENGINE_SYNC_OK')
