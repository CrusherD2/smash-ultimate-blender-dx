"""The AL test helper registers stock Animation Layers, or reports SKIP."""
from pathlib import Path
import sys

import bpy

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

module = F.register_anim_layers()
print('AL version', module.bl_info['version'])
arma, action, _ = F.build_armature(with_sap=False)
layers = F.enable_layers(arma, 1)
assert arma.als.turn_on
assert len(layers) == 2, len(layers)
assert len(arma.animation_data.nla_tracks) == 2
assert arma.animation_data.nla_tracks[0].strips[0].action == action
print('anim layers fixture: OK')
