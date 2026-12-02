from pathlib import Path
import importlib

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
transfer = importlib.import_module(MODULE + '.source.anim.retargeting.sap_transfer')
compat = importlib.import_module(MODULE + '.source.core.blender_compat')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
rigs = []
for name in ('Source', 'Target'):
    rig = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    bpy.context.collection.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    rig.select_set(True)
    sap = rig.data.sub_anim_properties
    if name == 'Target':
        sap.vis_track_entries.add().name = 'Existing'
        track = sap.mat_tracks.add()
        track.name = 'ExistingMaterial'
    sap.vis_track_entries.add().name = 'Body'
    track = sap.mat_tracks.add()
    track.name = 'BodyMaterial'
    if name == 'Target':
        track.properties.add().name = 'CustomVector0'
    prop = track.properties.add()
    prop.name = 'CustomVector31'
    prop.sub_type = 'VECTOR'
    prop.custom_vector = (0.2, 0.4, 0.6, 1)
    rigs.append(rig)
source, target = rigs
bpy.context.view_layer.objects.active = source
source.data.animation_data_create()
source_sap = bpy.data.actions.new('Source Walk SAP Data')
compat.assign_action(source.data.animation_data, source_sap)
source.data.sub_anim_properties.vis_track_entries[0].value = True
source.data.keyframe_insert(data_path='sub_anim_properties.vis_track_entries[0].value', frame=1)
source.data.keyframe_insert(data_path='sub_anim_properties.mat_tracks[0].properties[0].custom_vector', frame=1)
source.data.sub_anim_properties.vis_track_entries[0].value = False
source.data.sub_anim_properties.mat_tracks[0].properties[0].custom_vector = (0.8, 0.7, 0.6, 1)
source.data.keyframe_insert(data_path='sub_anim_properties.vis_track_entries[0].value', frame=2)
source.data.keyframe_insert(data_path='sub_anim_properties.mat_tracks[0].properties[0].custom_vector', frame=2)
target.animation_data_create()
compat.assign_action(target.animation_data, bpy.data.actions.new('Walk'))
collision = bpy.data.actions.new('Target Walk SAP Data')
mesh = bpy.data.objects.new('Body', bpy.data.meshes.new('Body'))
bpy.context.collection.objects.link(mesh)
mesh.parent = target
material = bpy.data.materials.new('BodyMaterial')
material.use_nodes = True
for axis in 'XYZW':
    node = material.node_tree.nodes.new('ShaderNodeValue')
    node.name = 'CustomVector31_' + axis
mesh.data.materials.append(material)
mesh.data.materials.append(None)
assert transfer.move_sap_actions(source, target) == 1
assert source_sap.name == 'Target Walk SAP Data'
assert collision.name != source_sap.name and collision.use_fake_user
assert source.data.animation_data.action is None
assert target.data.animation_data.action == source_sap
paths = {fc.data_path for fc in curves.get_all_action_fcurves(source_sap)}
assert 'sub_anim_properties.vis_track_entries[1].value' in paths, paths
assert 'sub_anim_properties.mat_tracks[1].properties[1].custom_vector' in paths, paths
assert target.data.animation_data.action_slot.name_display == target.data.name
assert len(target.data.sub_anim_properties.mat_tracks[1].properties) == 2
bpy.context.scene.frame_set(1)
bpy.context.view_layer.update()
assert target.data.sub_anim_properties.vis_track_entries[1].value
assert not mesh.hide_render
for driver in mesh.animation_data.drivers:
    assert driver.driver.variables[0].targets[0].id == target.data

assert len(material.node_tree.animation_data.drivers) == 4
for driver in material.node_tree.animation_data.drivers:
    assert driver.driver.variables[0].targets[0].id == target.data
    assert '.mat_tracks[1].properties[1].' in driver.driver.variables[0].targets[0].data_path
assert abs(material.node_tree.nodes['CustomVector31_X'].outputs[0].default_value - 0.2) < 1e-5
bpy.context.scene.frame_set(2)
bpy.context.view_layer.update()
assert not target.data.sub_anim_properties.vis_track_entries[1].value
assert mesh.hide_render
assert abs(material.node_tree.nodes['CustomVector31_X'].outputs[0].default_value - 0.8) < 1e-5
assert transfer.move_sap_actions(source, target) == 0
assert transfer.move_sap_actions(None, target) == 0
assert transfer.move_sap_actions(source, mesh) == 0
print('SAP TRANSFER PASSED: rename, collisions, indices, nested properties, action slot, visibility and material drivers')
addon_utils.disable(MODULE, default_set=False)
