"""Adapter against the real, unmodified Animation Layers add-on.

Needs SUB_ANIM_LAYERS_PATH (the Animation_Layers folder); SKIPs otherwise.
"""
from pathlib import Path
import importlib
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
if F.anim_layers_path() is None:
    print('SKIP: set SUB_ANIM_LAYERS_PATH to an Animation Layers folder to run this test')
    raise SystemExit(0)
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
al = F.register_anim_layers()
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')

# 2.1 detection
info = compat.detect()
assert info is not None
assert info.package == F.anim_layers_path().name, info
assert info.version == tuple(al.bl_info['version']), info
assert info.has('pause') and info.has('panel') and info.has('add_layer'), info.features
assert compat.panel_id() == 'ANIMLAYERS_PT_VIEW_3D_List'
check_handler = info.subscriptions.check_handler
handlers = bpy.app.handlers.depsgraph_update_pre

# 2.2 pause: nothing registered before -> nothing registered after
assert check_handler not in handlers
with compat.paused():
    pass
assert check_handler not in handlers

arma, base, sap = F.build_armature()
F.enable_layers(arma, 1)
assert check_handler in handlers, 'turning AL on should register its handler'
with compat.paused():
    assert check_handler not in handlers
    with compat.paused():  # nested
        assert check_handler not in handlers
    assert check_handler not in handlers
assert check_handler in handlers

# 2.3 snapshot restores AL settings and NLA state
anim = arma.animation_data
def state():
    return (arma.als.turn_on, arma.als.layer_index, [l.name for l in arma.Anim_Layers],
            [(l.mute, l.solo, l.lock) for l in arma.Anim_Layers],
            anim.use_nla, anim.use_tweak_mode, anim.action,
            [(t.name, t.mute, t.strips[0].action, t.strips[0].blend_type) for t in anim.nla_tracks])
before = state()
try:
    with compat.snapshot(arma):
        anim.use_tweak_mode = False
        anim.use_nla = False
        arma.als['layer_index'] = 0
        arma.Anim_Layers[1]['mute'] = True
        anim.nla_tracks[1].mute = True
        anim.nla_tracks[1].strips[0].blend_type = 'SUBTRACT'
        raise RuntimeError('boom')
except RuntimeError:
    pass
assert state() == before, (state(), before)
assert check_handler in handlers

# 2.4 layer operations keep AL on
other = bpy.data.actions.new('b00walk')
compat.set_layer_action(arma, 0, other)
assert arma.als.turn_on
assert anim.nla_tracks[0].strips[0].action == other
assert arma.Anim_Layers[0].action == other
assert anim.nla_tracks[1].strips[0].action == before[-1][1][2]
index = compat.add_layer(arma, 'tweaks')
assert index == len(arma.Anim_Layers) - 1 == 2, index
assert arma.Anim_Layers[index].name == 'tweaks'
assert arma.als.turn_on and anim.use_nla
assert compat.layers(arma)[index].name == 'tweaks'

# 3.1 / 3.3 with real AL: an Add layer set through the adapter exports combined.
import tempfile
export = importlib.import_module(MODULE + '.source.anim.export_anim')
assert compat.needs_stack_eval(arma)
compat.set_layer_action(arma, 0, base)
offset = bpy.data.actions.new('offset')
previous = anim.action if not anim.use_tweak_mode else None
tweak = anim.use_tweak_mode
anim.use_tweak_mode = False
anim.action = offset
F.key_bones(arma, lambda f: 1.0, None, None)
anim.action = None
if tweak:
    anim.use_tweak_mode = True
compat.set_layer_action(arma, 1, offset)
compat.layer_strip(arma, 1).blend_type = 'ADD'
with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'al.nuanmb'
    export.export_model_anim_fast(bpy.context, F.reporter(), arma, str(path), True, False, False, 1, 10)
    xs = [v.translation[0] for v in F.node_values(F.read_anim(path), 'Transform', 'Root')]
assert all(abs(x - (f / 10 + 1)) < 1e-4 for x, f in zip(xs, F.FRAMES)), xs
assert arma.als.turn_on and check_handler in handlers
print('anim layers adapter: OK')
