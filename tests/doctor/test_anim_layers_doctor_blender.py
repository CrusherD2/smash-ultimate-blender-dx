"""Export Doctor checks for layered animations.

The combined/range checks run on plain NLA; the data-layer sync check needs
SUB_ANIM_LAYERS_PATH (that part SKIPs without it).
"""
from pathlib import Path
import importlib
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

core = importlib.import_module(MODULE + '.source.doctor.core')
scene = bpy.context.scene


def results(check_id):
    return [r for r in core.run_checks(bpy.context, (core.SCOPE_ANIM,)) if r.check_id == check_id]


arma, base, _ = F.build_armature(with_sap=False)
bpy.context.view_layer.objects.active = arma
scene.frame_start, scene.frame_end = 1, 40

# Single action: nothing to report.
assert not results('anim_layers_combined') and not results('anim_layer_range')

# Plain NLA: base plus a short Add layer ending at frame 20.
anim = arma.animation_data
anim.action = None
track = anim.nla_tracks.new()
track.name = 'base'
track.strips.new('base', 1, base).extrapolation = 'HOLD'
short = bpy.data.actions.new('short')
anim.action = short
F.key_bones(arma, lambda f: 1.0, None, None, frames=range(1, 21))
anim.action = None
upper = anim.nla_tracks.new()
upper.name = 'short'
strip = upper.strips.new('short', 1, short)
strip.blend_type = 'ADD'
strip.extrapolation = 'NOTHING'
anim.use_nla = True

combined = results('anim_layers_combined')
assert len(combined) == 1 and 'base' in combined[0].message and 'short' in combined[0].message, combined
assert combined[0].severity == core.INFO
ranges = results('anim_layer_range')
messages = ' '.join(r.message for r in ranges)
assert any('short' in r.message and 'stops contributing after frame 20' in r.message for r in ranges), messages
assert all(r.severity == core.WARNING for r in ranges)
upper.mute = True
assert not any('"short"' in r.message for r in results('anim_layer_range'))
assert 'short' not in results('anim_layers_combined')[0].message
upper.mute = False
strip.extrapolation = 'HOLD_FORWARD'
assert any('holds its last pose' in r.message for r in results('anim_layer_range'))

if F.anim_layers_path() is None:
    print('SKIP (partial): set SUB_ANIM_LAYERS_PATH to test the data-layer sync check')
    print('anim layers doctor: OK')
    raise SystemExit(0)

# Data layers out of sync -> warning with a safe fix that syncs them.
F.register_anim_layers()
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
data_layers = importlib.import_module(MODULE + '.source.anim.layers.data_layers')
rig, _, _ = F.build_armature('SyncRig')
F.enable_layers(rig, 1)
bpy.context.view_layer.objects.active = rig
for other in bpy.context.view_layer.objects:
    other.select_set(other == rig)
data_layers.sync(rig, force=True)
assert not results('anim_data_layers_sync')
with compat.paused():  # keep the automatic sync from fixing it first
    compat.add_layer(rig, 'late')
    found = results('anim_data_layers_sync')
    assert len(found) == 1 and found[0].fix_is_safe and found[0].fixable, found
    ok, message = core.run_fix(bpy.context, found[0])
    assert ok, message
    assert not results('anim_data_layers_sync')
print('anim layers doctor: OK')
