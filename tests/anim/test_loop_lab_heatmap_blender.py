"""Heatmap draw handler in a real window. Runs WITHOUT --background:
blender --factory-startup --python-exit-code 1 --python tests/test_loop_lab_heatmap_blender.py
"""
from pathlib import Path
import os
import sys
import traceback

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
from loop_lab_fixture import build_broken_loop

heatmap = importlib.import_module(MODULE + '.source.anim.loop_lab.heatmap')
STATE = {}


def redraw():
    window = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=window):
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)


def step_enable():
    arma, _action, _sap = build_broken_loop()
    STATE['arma'] = arma
    assert not heatmap.is_enabled()
    bpy.context.scene.sub_loop_lab['show_heatmap'] = True   # drawing follows the saved toggle
    heatmap.enable()
    heatmap.enable()                       # idempotent
    assert heatmap.is_enabled()
    heatmap.set_scores(arma.name, {'Arm': 1.0, 'Tail': 0.5, 'Root': 0.0})
    redraw()


def step_check_draw():
    assert heatmap.last_draw_count() == 3, heatmap.last_draw_count()
    heatmap.clear()
    redraw()


def step_check_clear_and_disable():
    assert heatmap.last_draw_count() == 0
    heatmap.disable()
    heatmap.disable()                      # idempotent
    assert not heatmap.is_enabled()
    heatmap.enable()
    addon_utils.disable(MODULE, default_set=False)
    assert not heatmap.is_enabled(), 'unregister must remove the draw handler'


def run_steps(steps):
    def tick():
        try:
            steps.pop(0)()
        except Exception:
            traceback.print_exc()
            sys.stdout.flush()
            os._exit(1)
        if steps:
            return 0.3
        print('loop lab heatmap OK')
        sys.stdout.flush()
        os._exit(0)
    return tick


bpy.app.timers.register(run_steps([step_enable, step_check_draw, step_check_clear_and_disable]), first_interval=0.5)
