"""GamemodelShape never becomes a vis track, action swaps bind the slot holding
the keys (e.g. "Legacy Slot"), and track names/values edit on a single click.

blender --background --factory-startup --python-exit-code 1 --python tests/test_vis_slot_ui_fixes_blender.py
"""
from pathlib import Path
from types import SimpleNamespace
import importlib
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
vis = importlib.import_module(MODULE + '.source.anim.visibility_tracks')
anim_data = importlib.import_module(MODULE + '.source.anim.anim_data')
scroll = importlib.import_module(MODULE + '.source.anim.tools.animation_scroll')
compat = importlib.import_module(MODULE + '.source.core.blender_compat')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')

# --- GamemodelShape is never a visibility track ---------------------------
for name in ('GamemodelShape', 'GameModelShape', 'GamemodelShape.001', 'Gamemodel', 'gamemodel'):
    assert vis.is_excluded_visibility_name(name), name
for name in ('EyeL', 'dolly_Gamemodel', 'GamemodelBall', 'Body'):
    assert not vis.is_excluded_visibility_name(name), name

arma, _action, _sap = F.build_armature(name='VisRig', action_name='a00wait1', with_sap=False)
for mesh_name in ('GamemodelShape', 'EyeLShape', 'Body_VIS_O_OBJShape'):
    mesh = bpy.data.objects.new(mesh_name, bpy.data.meshes.new(mesh_name))
    bpy.context.collection.objects.link(mesh)
    mesh.parent = arma
names = set(vis.model_visibility_names(arma).values())
assert names == {'EyeL', 'Body'}, names

node = lambda name: SimpleNamespace(name=name, tracks=[SimpleNamespace(values=[True, False])])
merged = vis.merge_imported_visibility_nodes(arma, [node('Gamemodel'), node('GamemodelShape'), node('EyeL')])
assert [name for name, _ in merged] == ['EyeL'], merged
raw = vis.merge_raw_visibility_tracks(arma, [
    {'name': 'GamemodelShape', 'keys': [{'frame': 1, 'value': True}]},
    {'name': 'EyeL', 'keys': [{'frame': 1, 'value': True}]},
])
assert [track['name'] for track in raw] == ['EyeL'], raw
assert vis.merge_exported_visibility_values(arma, [('Gamemodel', [False]), ('EyeL', [True])]) == [
    ('EyeL', [True]),
]

# Auto Fill never adds it either.
bpy.context.view_layer.objects.active = arma
sap = arma.data.sub_anim_properties
assert bpy.ops.sub.auto_fill_vis_entries() == {'FINISHED'}
assert {e.name for e in sap.vis_track_entries} == {'EyeL', 'Body'}, [e.name for e in sap.vis_track_entries]

# An entry left in an older file is hidden from the list.
old = sap.vis_track_entries.add()
old.name = 'GamemodelShape'
ui_list = SimpleNamespace(filter_name='', bitflag_filter_item=1 << 30,
                          use_filter_invert=False, use_filter_sort_alpha=False)
flags, _order = anim_data.SUB_UL_vis_track_entries.filter_items(ui_list, bpy.context, sap, 'vis_track_entries')
shown = [entry.name for entry, flag in zip(sap.vis_track_entries, flags) if flag]
assert sorted(shown) == ['Body', 'EyeL'], shown

# --- Track names and values are editable on one click ----------------------
def drawn_props(ui_class, item):
    log = []
    ui_class.draw_item(SimpleNamespace(layout_type='DEFAULT'), bpy.context, F.StubLayout(log),
                       None, item, 0, None, '', 0)
    return [(args[1], kwargs) for name, args, kwargs in log if name == 'prop']

for prop_name, kwargs in drawn_props(anim_data.SUB_UL_vis_track_entries, sap.vis_track_entries[0]):
    if prop_name == 'name':
        assert kwargs.get('emboss', True) is not False, kwargs
track = sap.mat_tracks.add()
track.name = 'alp_test'
prop = track.properties.add()
prop.name = 'CustomVector8'
for ui_class, item in ((anim_data.SUB_UL_mat_tracks, track), (anim_data.SUB_UL_mat_properties, prop)):
    props = drawn_props(ui_class, item)
    assert props and all(kwargs.get('emboss', True) is not False for _, kwargs in props), (ui_class, props)
for sub_type in ('VECTOR', 'FLOAT', 'BOOL', 'PATTERN', 'TEXTURE'):
    prop.sub_type = sub_type
    props = drawn_props(anim_data.SUB_UL_mat_property_values, prop)
    assert all(kwargs.get('emboss', True) is not False for _, kwargs in props), (sub_type, props)

# --- Action swaps bind the slot that holds the keys ------------------------
def legacy_action(name, x):
    """Keys only in a slot called "Legacy Slot", as older/converted actions have."""
    action = bpy.data.actions.new(name)
    slot = action.slots.new('OBJECT', name='Legacy Slot')
    layer = action.layers.new('Layer')
    strip = layer.strips.new(type='KEYFRAME')
    bag = strip.channelbag(slot, ensure=True)
    fc = bag.fcurves.new('pose.bones["Root"].location', index=0)
    fc.keyframe_points.insert(1, x)
    fc.keyframe_points.insert(10, x)
    return action, slot

a, a_slot = legacy_action('b_legacy', 0.25)
b, b_slot = legacy_action('c_legacy', 0.75)
# The old swap left an empty slot named after the armature on this one.
b.slots.new('OBJECT', name=arma.name)
assert not compat.slot_has_channels(b, b.slots[1]) and compat.slot_has_channels(b, b_slot)

def root_x():
    bpy.context.view_layer.update()
    return arma.evaluated_get(bpy.context.evaluated_depsgraph_get()).pose.bones['Root'].location.x

bpy.context.view_layer.objects.active = arma
scene = bpy.context.scene
for action, slot, expected in ((a, a_slot, 0.25), (b, b_slot, 0.75)):
    scroll.apply_armature_action(bpy.context, arma, action, autoplay=False)
    assert arma.animation_data.action == action
    assert arma.animation_data.action_slot == slot, (action.name, arma.animation_data.action_slot)
    assert abs(root_x() - expected) < 1e-5, (action.name, root_x())
    assert [fc.data_path for fc in curves.get_fcurves(action)] == ['pose.bones["Root"].location']
assert len(a.slots) == 1, [s.name_display for s in a.slots]  # no empty slot created

# Ctrl+Up/Down cycling goes through the same path.
order = [act.name for act in scroll.get_armature_actions(arma)]
for _ in range(len(order)):
    action = scroll.cycle_armature_action(bpy.context, 1)
    assert compat.slot_has_channels(action, arma.animation_data.action_slot), action.name

# A brand-new action still gets a slot named after the armature.
fresh = bpy.data.actions.new('d_fresh')
compat.assign_action(arma.animation_data, fresh)
assert compat.slot_display_name(arma.animation_data.action_slot) == arma.name

# Reassigning an action with two populated slots keeps the explicit selection.
other = a.slots.new('OBJECT', name='OtherRig')
other_bag = a.layers[0].strips[0].channelbag(other, ensure=True)
other_bag.fcurves.new('pose.bones["Root"].location', index=0).keyframe_points.insert(1, 9.0)
arma.animation_data.action = a
arma.animation_data.action_slot = a_slot
compat.assign_action(arma.animation_data, a)
assert arma.animation_data.action_slot == a_slot
arma.animation_data.action_slot = other
compat.assign_action(arma.animation_data, a)
assert arma.animation_data.action_slot == other
assert abs(root_x() - 9.0) < 1e-5

print('PASS test_vis_slot_ui_fixes_blender')
