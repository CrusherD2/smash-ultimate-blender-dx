"""Studio Hub panels draw in every mode, and every prop/operator they reference exists."""
from pathlib import Path
import importlib
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F


def check(log, where):
    for name, args, kwargs in log:
        if name in {'prop', 'prop_search'} and len(args) >= 2:
            assert hasattr(args[0], args[1]), (where, args[1])
        elif name == 'operator' and args:
            category, _, op_name = args[0].partition('.')
            assert hasattr(getattr(bpy.ops, category), op_name), (where, args[0])


rig = F.build_limb_armature()[0]
bpy.context.view_layer.objects.active = rig
ssp = bpy.context.scene.sub_scene_properties
hub = importlib.import_module(MODULE + '.source.ui.studio_hub')

for mode in ('RIG', 'IK'):
    ssp.rig_panel_mode = mode
    log = F.draw_panel('SUB_PT_rig_tools')
    check(log, ('rig', mode))
ik_ops = {c[1][0] for c in log if c[0] == 'operator' and c[1]}
assert {'sub.create_ik_bones', 'sub.create_arm_ik', 'sub.create_foot_ik',
        'sub.apply_ik_animation', 'sub.toggle_ik_influence'} <= ik_ops, ik_ops
sections = {c[1][0] for c in log if c[0] == 'panel'}
assert {'sub_rig_custom_ik', 'sub_rig_pin', 'sub_rig_bulk_ik'} <= sections, sections

for mode in ('IDLE', 'USER'):
    ssp.pose_panel_mode = mode
    log = F.draw_panel('SUB_PT_animation_tools')
    check(log, ('poses', mode))
ops = [c[1][0] for c in log if c[0] == 'operator' and c[1]]
assert ops.count('sub.mirror_action') == 1, 'Mirror Animation should appear once'

ssp.material_reimport_arma = rig
for mode in ('REIMPORT', 'COPY', 'RENAME'):
    ssp.materials_panel_mode = mode
    log = F.draw_panel('SUB_PT_reimport_materials')
    check(log, ('materials', mode))
    assert any(c[0] == 'operator' and c[1] and 'smash_materials' in c[1][0] for c in log), mode

for step in ('SETUP', 'BONES', 'AIM', 'BAKE'):
    ssp.eye_look_step = step
    log = F.draw_panel('SUB_PT_eye_look')
    check(log, ('eye look', step))
    assert sum(1 for c in log if c[0] == 'prop_enum' and c[1][1] == 'eye_look_step') >= 4, step

# Model Tools follows the active object's type until a tab is picked by hand.
misc = importlib.import_module(MODULE + '.source.ui.misc_panel')
ssp.model_tools_tab_object = ''
assert misc.model_tools_tab(bpy.context) == 'ARMATURE'
for tab in ('MESH', 'ARMATURE'):
    assert bpy.ops.sub.model_tools_tab(tab=tab) == {'FINISHED'}
    assert misc.model_tools_tab(bpy.context) == tab
    log = F.draw_panel('SUB_PT_model_tools')
    check(log, ('model tools', tab))
    has_exo = any(c[0] == 'panel' and c[1][0] == 'sub_model_exo_skel' for c in log)
    assert has_exo == (tab == 'ARMATURE'), tab
ssp.model_tools_tab_object = ''

# Every hub tab owns at least one registered panel.
for tab in ('MODEL', 'ANIM', 'RIG', 'PREP', 'STAGE'):
    owned = [pid for pid, owner in hub.PANEL_TAB_MAP.items() if owner == tab]
    assert any(bpy.types.Panel.bl_rna_get_subclass_py(pid) for pid in owned), tab
# Narrow sidebars show icon-only tabs plus the active tab's name; wide ones
# show the full names.
from types import SimpleNamespace
for scale in (1.0, 2.0):
    prefs = SimpleNamespace(system=SimpleNamespace(ui_scale=scale))
    for width, compact in ((int(250 * scale), True), (int(400 * scale), False)):
        ctx = SimpleNamespace(scene=bpy.context.scene, preferences=prefs,
                              region=SimpleNamespace(width=width))
        assert hub.hub_tabs_compact(ctx) == compact, (scale, width)
        ssp.ui_hub_tab = 'RIG'
        log = F.draw_panel(hub.HUB_PANEL_ID, ctx)
        icon_tabs = [c for c in log if c[0] == 'prop_enum' and c[1][1] == 'ui_hub_tab']
        expanded = [c for c in log if c[0] == 'prop' and c[1][1] == 'ui_hub_tab']
        labels = [c[2].get('text') for c in log if c[0] == 'label']
        if compact:
            assert len(icon_tabs) == len(hub.HUB_TABS) and not expanded, log
            assert all(c[2].get('text') == '' and c[2].get('icon') for c in icon_tabs)
            assert 'Rig' in labels, labels
        else:
            assert expanded and not icon_tabs, log
assert not hub.hub_tabs_compact(SimpleNamespace(region=None))
ssp.ui_hub_tab = 'MODEL'
print('STUDIO HUB PANELS PASSED')
