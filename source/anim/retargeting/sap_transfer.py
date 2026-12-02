import re

import bpy

from ..fcurve_compat import get_all_action_fcurves
from ..import_anim import setup_material_drivers, setup_visibility_drivers
from ...core.blender_compat import assign_action, slot_id_type


def move_sap_actions(source: bpy.types.Object, target: bpy.types.Object) -> int:
    if (source is None or target is None or source == target
            or source.type != 'ARMATURE' or target.type != 'ARMATURE'
            or not hasattr(source.data, 'sub_anim_properties')
            or not hasattr(target.data, 'sub_anim_properties')):
        return 0
    prefix = source.name + " "
    actions = sorted((action for action in bpy.data.actions
                      if action.name.startswith(prefix) and action.name.endswith(" SAP Data")),
                     key=lambda action: action.name)
    if not actions:
        return 0
    src = source.data.sub_anim_properties
    dst = target.data.sub_anim_properties
    paths = {}
    # Merge by name, preserving existing target indices and remapping moved curves.
    with bpy.context.temp_override(object=target, active_object=target):
        for i, entry in enumerate(src.vis_track_entries):
            index = dst.vis_track_entries.find(entry.name)
            if index < 0:
                new = dst.vis_track_entries.add()
                new.name = entry.name
                index = len(dst.vis_track_entries) - 1
            dst.vis_track_entries[index].value = entry.value
            paths[f'sub_anim_properties.vis_track_entries[{i}]'] = f'sub_anim_properties.vis_track_entries[{index}]'
        for i, track in enumerate(src.mat_tracks):
            index = dst.mat_tracks.find(track.name)
            if index < 0:
                new = dst.mat_tracks.add()
                new.name = track.name
                index = len(dst.mat_tracks) - 1
            dest = dst.mat_tracks[index]
            for j, prop in enumerate(track.properties):
                prop_index = dest.properties.find(prop.name)
                if prop_index < 0:
                    new = dest.properties.add()
                    new.name = prop.name
                    prop_index = len(dest.properties) - 1
                dest_prop = dest.properties[prop_index]
                for attr in ('sub_type', 'custom_vector', 'custom_bool', 'custom_float',
                             'pattern_index', 'texture_transform'):
                    setattr(dest_prop, attr, getattr(prop, attr))
                paths[f'sub_anim_properties.mat_tracks[{i}].properties[{j}]'] = f'sub_anim_properties.mat_tracks[{index}].properties[{prop_index}]'
    for action in actions:
        name = target.name + " " + action.name[len(prefix):]
        collision = bpy.data.actions.get(name)
        if collision is not None and collision != action:
            collision.use_fake_user = True
            collision.name = name + " (before SAP transfer)"
        for curve in get_all_action_fcurves(action, id_type='ARMATURE'):
            match = re.match(r'^(sub_anim_properties\.(?:vis_track_entries\[\d+\]|mat_tracks\[\d+\]\.properties\[\d+\]))(?=\.)', curve.data_path)
            if match and match[1] in paths:
                curve.data_path = paths[match[1]] + curve.data_path[len(match[1]):]
        for slot in getattr(action, 'slots', ()):
            if slot_id_type(slot) == 'ARMATURE':
                slot.name_display = target.data.name
        action.name = name
        action.use_fake_user = True
    if source.data != target.data and source.data.animation_data and source.data.animation_data.action in actions:
        source.data.animation_data.action = None
    setup_visibility_drivers(target)
    setup_material_drivers(target)
    if target.animation_data and target.animation_data.action:
        sap = bpy.data.actions.get(f'{target.name} {target.animation_data.action.name} SAP Data')
        if sap is not None:
            target.data.animation_data_create()
            assign_action(target.data.animation_data, sap)
    return len(actions)
