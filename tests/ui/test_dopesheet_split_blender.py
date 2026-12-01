"""Split a Dope Sheet into Bones / Visibility editors in a real Blender window.

Area splitting needs a window, so this runs WITHOUT --background:
blender --factory-startup --python-exit-code 1 --python tests/test_dopesheet_split_blender.py
"""
from pathlib import Path
import os
import sys
import traceback

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
split = importlib.import_module(MODULE + '.source.ui.dopesheet_split')
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')


def keyed_armature():
    bpy.ops.object.armature_add()
    arma = bpy.context.object
    arma.data['sub_vis'] = 1.0
    arma.data['sub_mat'] = 0.0
    arma.location.x = 0.0
    arma.keyframe_insert('location', frame=1)
    # Match the importer: bones and SAP tracks live in separate actions.
    arma.data.animation_data_create().action = bpy.data.actions.new('sap')
    arma.data.keyframe_insert('["sub_vis"]', frame=1, group='Visibility')
    arma.data.keyframe_insert('["sub_mat"]', frame=1, group='Material (EyeL)')
    return arma


def selected_keys(action, id_type):
    return sum(
        1
        for fcurve in compat.get_all_action_fcurves(action, id_type=id_type)
        for key in fcurve.keyframe_points
        if key.select_control_point
    )


def select_all_in(area, arma):
    region = split._window_region(area)
    for action, id_type in ((arma.animation_data.action, 'OBJECT'), (arma.data.animation_data.action, 'ARMATURE')):
        for fcurve in compat.get_all_action_fcurves(action, id_type=id_type):
            for key in fcurve.keyframe_points:
                key.select_control_point = False
    with bpy.context.temp_override(area=area, region=region):
        bpy.ops.action.select_all(action='SELECT')
    return (
        selected_keys(arma.animation_data.action, 'OBJECT'),
        selected_keys(arma.data.animation_data.action, 'ARMATURE'),
    )


STATE = {}


def step_split():
    arma = keyed_armature()
    window = bpy.context.window_manager.windows[0]
    screen = window.screen
    area = next(a for a in screen.areas if a.type == 'VIEW_3D')
    area.ui_type = 'DOPESHEET'
    assert split._is_dopesheet(area)
    assert split.split_pair(screen, area) is None
    count = len(screen.areas)
    with bpy.context.temp_override(window=window, screen=screen, area=area):
        assert bpy.ops.sub.dopesheet_split() == {'FINISHED'}
    assert len(screen.areas) == count + 1
    STATE.update(arma=arma, window=window, screen=screen, area=area, count=count)


def step_check():
    arma, window, screen, area, count = (STATE[k] for k in ('arma', 'window', 'screen', 'area', 'count'))
    pair = split.split_pair(screen, area)
    assert pair is not None, 'split areas were not recognised as a pair'
    top, bottom = pair
    assert top == area
    assert top.y > bottom.y and top.height > bottom.height, (top.height, bottom.height)
    assert top.spaces.active.mode == 'ACTION'
    assert split.is_visibility_space(bottom.spaces.active)
    assert split.split_pair(screen, top) == (top, bottom)

    # Each half shows only its own channels.
    assert select_all_in(top, arma) == (3, 0), select_all_in(top, arma)
    assert select_all_in(bottom, arma) == (0, 2), select_all_in(bottom, arma)

    groups = {
        group.name: group.show_expanded
        for groups in compat._iter_action_groups(arma.data.animation_data.action)
        for group in groups
    }
    assert groups['Material (EyeL)'] is False and groups['Visibility'] is True, groups

    with bpy.context.temp_override(window=window, screen=screen, area=bottom):
        assert bpy.ops.sub.dopesheet_align() == {'FINISHED'}
    # Merge the way a user does: the X button in the TOP editor's header.
    header = next(r for r in top.regions if r.type == 'HEADER')
    with bpy.context.temp_override(window=window, screen=screen, area=top, region=header):
        assert bpy.ops.sub.dopesheet_merge() == {'FINISHED'}
    assert len(screen.areas) == count
    assert top.spaces.active.mode == 'DOPESHEET'
    assert top.spaces.active.dopesheet.show_transforms
    assert split.split_pair(screen, top) is None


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
        print('dopesheet split OK')
        sys.stdout.flush()
        os._exit(0)
    return tick


bpy.app.timers.register(run_steps([step_split, step_check]), first_interval=0.5)
