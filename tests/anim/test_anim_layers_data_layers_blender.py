"""Companion data layers (material/visibility) mirrored from real Animation Layers.

Needs SUB_ANIM_LAYERS_PATH (the Animation_Layers folder); SKIPs otherwise.
"""
from pathlib import Path
import importlib
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

if F.anim_layers_path() is None:
    print('SKIP: set SUB_ANIM_LAYERS_PATH to an Animation Layers folder to run this test')
    raise SystemExit(0)
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
F.register_anim_layers()
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
layers_mod = importlib.import_module(MODULE + '.source.anim.layers.data_layers')
export = importlib.import_module(MODULE + '.source.anim.export_anim')
curves = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
scene = bpy.context.scene
folder = tempfile.TemporaryDirectory()

arma, base, sap = F.build_armature()
data_anim = arma.data.animation_data
# A user's own reference track on the data must never be touched.
reference = bpy.data.actions.new('user reference')
user_track = data_anim.nla_tracks.new()
user_track.name = 'user reference'
user_track.strips.new('user reference', 1, reference)
user_track.mute = True

F.enable_layers(arma, 1)


def export_bytes(name):
    path = Path(folder.name) / f'{name}.nuanmb'
    export.export_model_anim_fast(bpy.context, F.reporter(), arma, str(path), True, True, True, 1, 10)
    return path


before_layers = F.read_anim(export_bytes('before'))


def vis_values(anim):
    """Visibility per frame; the exporter stores a constant track as one value."""
    values = list(F.node_values(anim, 'Visibility', 'EyeL', 'Visibility'))
    return values * 10 if len(values) == 1 else values


def mains():
    return [t for t in layers_mod.tagged_tracks(arma.data) if not layers_mod.is_vis_track(t)]


def uids():
    return [item[layers_mod.UID_KEY] for item in arma.Anim_Layers]


# 4.1 creation: one tagged companion track per layer; the SAP action is the base.
layers_mod.sync(arma, force=True)
assert [layers_mod.track_uid(t) for t in mains()] == uids(), ([t.name for t in mains()], uids())
assert mains()[0].strips[0].action == sap
assert data_anim.use_nla and (data_anim.action is None or data_anim.use_tweak_mode)
assert user_track.name == 'user reference' and user_track.mute and user_track.strips[0].action == reference

# 4.2 structure and flags follow AL.
index = compat.add_layer(arma, 'tweaks')
layers_mod.sync(arma)
assert [layers_mod.track_uid(t) for t in mains()] == uids()
assert mains()[index].name.endswith(' tweaks'), mains()[index].name
arma.Anim_Layers[1].mute = True
layers_mod.sync(arma)
assert mains()[1].mute
arma.Anim_Layers[1].mute = False
layers_mod.sync(arma)
assert not mains()[1].mute
arma.Anim_Layers[index]['name'] = 'renamed'
arma.animation_data.nla_tracks[index].name = 'renamed'
layers_mod.sync(arma)
assert mains()[index].name.endswith(' renamed'), mains()[index].name
# Reorder: swap layers 1 and 2 the way AL does (items and tracks together).
obj_tracks = arma.animation_data.nla_tracks
first_uid, second_uid = uids()[1], uids()[2]
with bpy.context.temp_override(object=arma, active_object=arma):
    arma.als['layer_index'] = 2
    result = bpy.ops.anim.layer_move_down()
assert result == {"FINISHED"}, result
layers_mod.sync(arma)
assert uids()[1:3] == [second_uid, first_uid], uids()
assert [layers_mod.track_uid(t) for t in mains()] == uids(), ([t.name for t in mains()], uids())
blend = arma.animation_data.nla_tracks[1].strips[0]
blend.blend_type = 'ADD'
layers_mod.sync(arma)
assert mains()[1].strips[0].blend_type == 'ADD'
assert user_track.name == 'user reference' and user_track.mute

# 4.3 keys on a material value land in the active layer's data action.
def activate(i):
    anim = arma.animation_data
    if anim.use_tweak_mode:
        anim.use_tweak_mode = False
    arma.als['layer_index'] = i
    for n, track in enumerate(anim.nla_tracks):
        track.select = n == i
        track.strips[0].select = n == i
    anim.nla_tracks.active = anim.nla_tracks[i]
    anim.use_tweak_mode = True
    layers_mod.sync(arma)


activate(2)
assert data_anim.use_tweak_mode and data_anim.nla_tracks.active == mains()[2]
base_curves = len(list(curves.get_all_action_fcurves(sap, 'ARMATURE')))
layer2 = mains()[2].strips[0].action
arma.data.sub_anim_properties.mat_tracks[0].properties[0].custom_vector = (0.9, 0, 0, 0)
arma.data.keyframe_insert(F.SAP_MAT_PATH, frame=3, group='EyeL')
assert len(list(curves.get_all_action_fcurves(layer2, 'ARMATURE'))) > 0
assert len(list(curves.get_all_action_fcurves(sap, 'ARMATURE'))) == base_curves

# 4.4 a mesh keyed hidden on an Add layer at full influence is hidden.
activate(1)
assert arma.animation_data.nla_tracks[1].strips[0].blend_type == 'ADD'
entry = arma.data.sub_anim_properties.vis_track_entries[0]
for frame in F.FRAMES:
    entry.value = False
    arma.data.keyframe_insert(F.SAP_VIS_PATH, frame=frame, group='Visibility')
layers_mod.sync(arma)
vis_tracks = [t for t in layers_mod.tagged_tracks(arma.data) if layers_mod.is_vis_track(t)]
assert len(vis_tracks) == 1 and layers_mod.track_uid(vis_tracks[0]) == uids()[1], [t.name for t in vis_tracks]
assert vis_tracks[0].strips[0].blend_type == 'REPLACE'
layer1 = mains()[1].strips[0].action
assert not any(fc.data_path.startswith(layers_mod.VIS_PREFIX)
               for fc in curves.get_all_action_fcurves(layer1, 'ARMATURE'))
arma.animation_data.use_tweak_mode = False
layers_mod.sync(arma)
scene.frame_set(2)
assert entry.value is False, 'viewport: hidden by the layer'
anim = F.read_anim(export_bytes('hidden'))
assert vis_values(anim) == [False] * 10, vis_values(anim)
# Snapped influence: half influence on the layer does not override.
strip = arma.animation_data.nla_tracks[1].strips[0]
fc = strip.fcurves.find('influence')
fc.keyframe_points.insert(1, 0.4)
fc.update()
layers_mod.sync(arma)
vis_strip = [t for t in layers_mod.tagged_tracks(arma.data) if layers_mod.is_vis_track(t)][0].strips[0]
assert [tuple(k.co) for k in vis_strip.fcurves.find('influence').keyframe_points][0][1] == 0.0
anim = F.read_anim(export_bytes('half'))
assert vis_values(anim) == [f < 8 for f in F.FRAMES], vis_values(anim)
while len(fc.keyframe_points):
    fc.keyframe_points.remove(fc.keyframe_points[0])
strip.influence = 1.0
layers_mod.sync(arma)

# AL off keeps the layers but stops evaluating them; on again resumes.
arma.als.turn_on = False
layers_mod.sync(arma)
assert not data_anim.use_nla and data_anim.action == sap and layers_mod.managed(arma)

# 4.5 removing data layers restores the pre-layer export.
arma.als.turn_on = True
layers_mod.sync(arma, force=True)
assert layers_mod.remove_layers(arma)
assert not layers_mod.managed(arma)
assert data_anim.action == sap and user_track.name == 'user reference'
arma.als.turn_on = False
after = F.read_anim(export_bytes('after'))
arma.als.turn_on = True


def data_groups(anim):
    """Material/visibility values: the part data layers can change."""
    out = {}
    for group in anim.groups:
        if group.group_type.name in {'Material', 'Visibility'}:
            for node in group.nodes:
                for track in node.tracks:
                    out[(group.group_type.name, node.name, track.name)] = [
                        tuple(v) if hasattr(v, '__len__') else v for v in track.values]
    return out


assert data_groups(after) == data_groups(before_layers), (data_groups(after), data_groups(before_layers))
print('anim layers data layers: OK')
