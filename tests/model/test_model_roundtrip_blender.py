"""Import real fighter models, export them with the model exporter, and compare.

Game files can't be committed, so this runs only on the model folders named in
SUB_TEST_MODEL_DIRS (separated by os.pathsep), and prints SKIPPED otherwise:

    set SUB_TEST_MODEL_DIRS=C:\\...\\fighter\\mario\\model\\body\\c00
    python tests/run_blender_test.py tests/test_model_roundtrip_blender.py

Each model is exported through the real operator (Export Doctor preflight
included) with its own .nusktb as the vanilla skeleton, then the written files
are compared with the originals: the same mesh objects with the same vertex
counts and attributes, the same materials and shaders, and the same bones.

Export dissolves degenerate geometry (edges shorter than 0.0001), so a model
with near-coincident vertices can come back with a vertex or two fewer on that
mesh: seen on a Doomslayer ganon model, 9724 -> 9723 vertices on one piece.
"""
from pathlib import Path
import importlib
import os
import sys
import tempfile

folders = [Path(p) for p in os.environ.get('SUB_TEST_MODEL_DIRS', '').split(os.pathsep) if p.strip()]
if not folders:
    print('MODEL ROUND TRIP TEST SKIPPED: set SUB_TEST_MODEL_DIRS to model folders')
    sys.exit(0)

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

ssbh = importlib.import_module(MODULE + '.dependencies.ssbh_data_py')
drag_drop = importlib.import_module(MODULE + '.source.core.drag_drop')


class Reporter:
    def __init__(self):
        self.lines = []

    def report(self, level, message):
        self.lines.append((sorted(level)[0], message))


def meshes(path):
    return sorted((o.name, o.subindex, len(o.positions[0].data) if o.positions else 0,
                   tuple(sorted(a.name for a in o.texture_coordinates)),
                   tuple(sorted(a.name for a in o.color_sets)))
                  for o in ssbh.mesh_data.read_mesh(str(path)).objects)


def model_entries(path):
    return sorted((e.mesh_object_name, e.mesh_object_subindex, e.material_label)
                  for e in ssbh.modl_data.read_modl(str(path)).entries)


def materials(path):
    return sorted((e.material_label, e.shader_label, tuple(sorted(t.param_id.name for t in e.textures)))
                  for e in ssbh.matl_data.read_matl(str(path)).entries)


def bones(path):
    return [bone.name for bone in ssbh.skel_data.read_skel(str(path)).bones]


failures = []
for folder in folders:
    bpy.ops.wm.read_homefile(use_empty=True)
    operator = Reporter()
    armature = drag_drop._import_model_folder(operator, bpy.context, str(folder))
    assert armature is not None, (folder, operator.lines)
    ssp = bpy.context.scene.sub_scene_properties
    ssp.model_export_arma = armature
    ssp.vanilla_nusktb = str(folder / 'model.nusktb')

    with tempfile.TemporaryDirectory() as out:
        out = Path(out)
        try:
            bpy.ops.sub.model_exporter(directory=str(out) + os.sep, include_nutexb=False)
        except RuntimeError as error:
            # Errors reported by the operator raise here; the file comparison decides.
            print('Reported:', str(error)[:500])
        checks = (('model.numshb', meshes), ('model.numdlb', model_entries),
                  ('model.numatb', materials), ('model.nusktb', bones))
        for name, read in checks:
            if not (out / name).is_file():
                failures.append(f'{folder}: {name} was not written')
                continue
            original, exported = read(folder / name), read(out / name)
            if original != exported:
                missing = [x for x in original if x not in exported][:5]
                extra = [x for x in exported if x not in original][:5]
                failures.append(f'{folder}: {name} differs\n  only in original: {missing}\n  only in export: {extra}')
    print(f'{folder}: compared')

assert not failures, '\n'.join(failures)
print(f'MODEL ROUND TRIP TEST PASSED: {len(folders)} model(s)')
