"""Selecting a rig control only changes the active tool when the user opts in.

blender --background --factory-startup --python-exit-code 1 --python tests/test_pose_tool_switch_blender.py
"""
from pathlib import Path
from types import SimpleNamespace
import importlib

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

rig = importlib.import_module(MODULE + '.source.rig.create_animation_rig')
prefs_module = importlib.import_module(MODULE + '.source.core.addon_preferences')

assert prefs_module.SUB_AddonPreferences.bl_rna.properties['auto_switch_control_tool'].default is False

calls = []
fake_prefs = SimpleNamespace(auto_switch_control_tool=False)
armature = SimpleNamespace(as_pointer=lambda: 1)
knee = SimpleNamespace(name='KneeIKR', bone={}, id_data=armature)
context = SimpleNamespace(mode='POSE', window=None, window_manager=None, active_operator=None,
                          active_pose_bone=knee, object=None, scene=SimpleNamespace(objects=[]))

original_prefs, original_set = prefs_module.get_addon_preferences, rig._set_view3d_tool
prefs_module.get_addon_preferences = lambda context=None: fake_prefs
rig._set_view3d_tool = lambda context, tool_id: calls.append(tool_id) or True
try:
    rig._last_pose_tool_bone = None
    rig._apply_pose_tool(context)
    context.active_pose_bone = None
    rig._apply_pose_tool(context)
    assert calls == [], f'tool changed while auto-switch is off: {calls}'

    fake_prefs.auto_switch_control_tool = True
    context.active_pose_bone = knee
    rig._apply_pose_tool(context)
    context.active_pose_bone = None
    rig._apply_pose_tool(context)
    assert calls == ['builtin.transform', 'builtin.select_box'], calls
finally:
    prefs_module.get_addon_preferences = original_prefs
    rig._set_view3d_tool = original_set
    rig._last_pose_tool_bone = None

print('PASS pose tool switch')
