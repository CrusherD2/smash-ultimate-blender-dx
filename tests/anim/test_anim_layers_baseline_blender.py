"""Single-action exports must stay byte-identical to their expected baselines.

Set SUB_WRITE_BASELINE=1 to (re)write tests/fixtures/anim_layers_baseline/.
"""
from pathlib import Path
import importlib
import os
import sys
import tempfile

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

export = importlib.import_module(MODULE + '.source.anim.export_anim')
arma, action, sap = F.build_armature()
cam = F.build_camera()
write = os.environ.get('SUB_WRITE_BASELINE') == '1'
F.BASELINE_DIR.mkdir(parents=True, exist_ok=True)
with tempfile.TemporaryDirectory() as folder:
    outputs = {
        'armature.nuanmb': lambda path: export.export_model_anim_fast(
            bpy.context, F.reporter(), arma, path, True, True, True, 1, 10),
        'camera.nuanmb': lambda path: export.export_camera_anim(
            bpy.context, F.reporter(), cam, path, 1, 10),
    }
    for name, run in outputs.items():
        path = Path(folder) / name
        run(str(path))
        baseline = F.BASELINE_DIR / name
        if write:
            baseline.write_bytes(path.read_bytes())
            print('wrote', baseline)
        else:
            assert baseline.is_file(), f'missing baseline {baseline}; run with SUB_WRITE_BASELINE=1'
            assert path.read_bytes() == baseline.read_bytes(), f'{name} differs from baseline'
    anim = F.read_anim(Path(folder) / 'armature.nuanmb')
    root = F.node_values(anim, 'Transform', 'Root')
    assert abs(root[4].translation[0] - 0.5) < 1e-5, root[4].translation
    assert {g.group_type.name for g in anim.groups} >= {'Transform', 'Visibility', 'Material'}, [g.group_type.name for g in anim.groups]
print('anim layers baseline: OK')
