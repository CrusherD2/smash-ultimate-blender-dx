"""Run in factory background Blender with --python-exit-code 1.

python tests/run_blender_test.py --blender <blender.exe> tests/test_flip_prc_export_blender.py
"""
from pathlib import Path
import importlib
import tempfile
from types import SimpleNamespace

import numpy as np

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
export = importlib.import_module(MODULE + '.source.model.export_model')
flip_prc = importlib.import_module(MODULE + '.source.model.flip_prc')
pyprc = export.pyprc
ssbh_data_py = export.ssbh_data_py
export.batch_add_hash_labels = lambda labels, extra_paths=(): None  # keep the user's ParamLabels.csv untouched

H = pyprc.hash
IDENTITY = flip_prc.IDENTITY
LIST, STRUCT, HASH = 11, 12, 9
# Key fields by hash: str(hash) depends on whether labels happen to be loaded.
FIELD_NAMES = {H(name).value: name for name in ('name', 'trans', 'rot', 'lhs_name', 'rhs_name', 'scale')}


def entry(**fields):
    """Values: bool, label string, or raw hash int (an unlabelled vanilla name)."""
    items = []
    for key, value in fields.items():
        items.append((H(key), pyprc.param.bool(value) if isinstance(value, bool) else pyprc.param.hash(H(value))))
    return pyprc.param.struct(items)


def write_vanilla(path):
    root = pyprc.param.struct([
        (H(flip_prc.BASE_BONES), pyprc.param.list([entry(name='trans', trans='kyz', rot='knone')])),
        (H(flip_prc.PAIR_BONES), pyprc.param.list([
            entry(trans='kxy', rot='kxy', lhs_name='arml', rhs_name='armr', scale=True),
            entry(trans='kxy', rot='kxy', lhs_name=flip_prc.hash40('clawl'), rhs_name=flip_prc.hash40('clawr'), scale=True),
        ])),
    ])
    root.save(str(path))


def read(path_or_param):
    root = pyprc.param(str(path_or_param)) if not hasattr(path_or_param, 'type') else path_or_param
    out = {}
    for key, value in list(root):
        rows = []
        for item in list(value):
            rows.append({FIELD_NAMES[k.value]: (v.value.value if v.type == HASH else v.value) for k, v in list(item)})
        out[key.value] = rows
    return out


arm = ((0.766, -0.643, 0.0), (0.643, 0.766, 0.0), (0.0, 0.0, 1.0))
arm_r = tuple(tuple((-v[0], v[1], v[2]) if n < 2 else (v[0], -v[1], -v[2])) for n, v in enumerate(arm))
bones = [flip_prc.FlipBone('Trans', None, IDENTITY), flip_prc.FlipBone('ArmL', 0, arm),
         flip_prc.FlipBone('ArmR', 0, arm_r), flip_prc.FlipBone('ClawL', 1, arm),
         flip_prc.FlipBone('ClawR', 2, arm_r), flip_prc.FlipBone('TntL', 1, arm),
         flip_prc.FlipBone('TntR', 2, arm_r), flip_prc.FlipBone('Cape', 0, IDENTITY)]
meshes = ['fork_VIS_O_OBJShape', 'forkFLIP_VIS_O_OBJShape', 'BodyShape']
materials = ['EyeL', 'EyeR', 'Body']

with tempfile.TemporaryDirectory() as folder:
    vanilla = Path(folder) / 'vanilla_flip.prc'
    write_vanilla(vanilla)
    before = read(vanilla)

    root, warnings = export.make_flip_prc(str(vanilla), bones, {'ClawL', 'ClawR', 'TntL', 'TntR', 'Cape'},
                                          meshes, materials)
    out = Path(folder) / 'flip.prc'
    root.save(str(out))
    after = read(out)

    # Vanilla entries are untouched and still first.
    assert after[flip_prc.BASE_BONES] == before[flip_prc.BASE_BONES]
    assert after[flip_prc.PAIR_BONES][:2] == before[flip_prc.PAIR_BONES]
    # test_unlabelled_vanilla_hash_counts_as_listed: ClawL/ClawR were only stored as raw hashes.
    new_pairs = after[flip_prc.PAIR_BONES][2:]
    assert [(r['lhs_name'], r['rhs_name']) for r in new_pairs] == [(flip_prc.hash40('tntl'), flip_prc.hash40('tntr'))]
    tnt = new_pairs[0]
    assert tnt['trans'] == flip_prc.hash40('kxy') and tnt['scale'] is True
    # The single and the new lists (raw hash keys) were created.
    assert after[flip_prc.SINGLE_BONES] == [{'name': flip_prc.hash40('cape'), 'trans': flip_prc.hash40('kyz'),
                                             'rot': flip_prc.hash40('kyz')}]
    assert after[flip_prc.MESHES] == [{'lhs_name': flip_prc.hash40('fork'), 'rhs_name': flip_prc.hash40('forkflip')}]
    assert after[flip_prc.PAIR_MATERIALS] == [{'lhs_name': flip_prc.hash40('eyel'), 'rhs_name': flip_prc.hash40('eyer')}]
    assert warnings == [], warnings

    # Re-exporting against the generated file adds nothing.
    again, _ = export.make_flip_prc(str(out), bones, {'ClawL', 'ClawR', 'TntL', 'TntR', 'Cape'}, meshes, materials)
    assert again is None

    # test_non_flip_prc_is_rejected: an update.prc-like file is refused with a clear error.
    update_like = Path(folder) / 'update.prc'
    pyprc.param.struct([(H('bones'), pyprc.param.list([]))]).save(str(update_like))
    try:
        export.make_flip_prc(str(update_like), bones, {'Cape'}, [], [])
    except ValueError as error:
        assert 'flip.prc' in str(error)
    else:
        raise AssertionError('update.prc was accepted as a flip.prc')

# flip_bones_from_skel: axes are the rows of the world transform (translation in the last row).
skel = ssbh_data_py.skel_data.SkelData()
# BoneData only accepts float32 arrays.
root_matrix = np.eye(4, dtype=np.float32)
hip_matrix = np.array([[0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [1.0, 0.0, 0.0, 0.0], [0.0, 9.0, 0.0, 1.0]],
                      dtype=np.float32)
skel.bones.append(ssbh_data_py.skel_data.BoneData('Trans', root_matrix, None))
skel.bones.append(ssbh_data_py.skel_data.BoneData('Hip', hip_matrix, 0))
converted = export.flip_bones_from_skel(skel)
assert [(b.name, b.parent) for b in converted] == [('Trans', None), ('Hip', 0)]
assert flip_prc.pair_masks(converted, 1, 1) == ('kyz', 'kxy', True)

# Picker plumbing: the property exists, siblings are found, arma change resets it.
ssp = bpy.context.scene.sub_scene_properties
assert hasattr(ssp, 'vanilla_flip_prc')
bpy.ops.sub.vanilla_flip_prc_selector.get_rna_type()  # raises if the operator isn't registered
with tempfile.TemporaryDirectory() as folder:
    motion = Path(folder) / 'fighter/test/motion/body/c00'
    model_dir = Path(folder) / 'fighter/test/model/body/c00'
    motion.mkdir(parents=True)
    model_dir.mkdir(parents=True)
    assert Path(export.flip_prc_sibling(str(motion / 'update.prc'))) == motion / 'flip.prc'
    assert Path(export.flip_prc_sibling(str(model_dir / 'model.nusktb'))) == motion / 'flip.prc'
    ssp.vanilla_flip_prc = str(motion / 'flip.prc')
    export.model_export_arma_update(ssp, bpy.context)
    assert ssp.vanilla_flip_prc == ''

# write_flip_prc end to end on a real armature and exported skel.
reports = []
operator = SimpleNamespace(report=lambda kind, message: reports.append((next(iter(kind)), message)))
bpy.ops.object.armature_add()
arma = bpy.context.object
with tempfile.TemporaryDirectory() as folder:
    vanilla = Path(folder) / 'vanilla_flip.prc'
    write_vanilla(vanilla)
    ssp.vanilla_flip_prc = str(vanilla)
    ssp.vanilla_nusktb = ''
    skel = ssbh_data_py.skel_data.SkelData()
    skel.bones.append(ssbh_data_py.skel_data.BoneData('Trans', root_matrix, None))
    skel.bones.append(ssbh_data_py.skel_data.BoneData('Cape', root_matrix, 0))
    export.write_flip_prc(operator, bpy.context, Path(folder), skel, arma)
    written = read(Path(folder) / 'flip.prc')
    assert written[flip_prc.SINGLE_BONES][0]['name'] == flip_prc.hash40('cape'), reports

    # Nothing new -> INFO and no file.
    (Path(folder) / 'flip.prc').unlink()
    skel.bones.pop()
    export.write_flip_prc(operator, bpy.context, Path(folder), skel, arma)
    assert not (Path(folder) / 'flip.prc').exists()
    assert any(kind == 'INFO' and 'flip.prc' in message for kind, message in reports), reports

    # Wrong file -> ERROR, no exception.
    ssp.vanilla_flip_prc = str(Path(folder) / 'missing.prc')
    export.write_flip_prc(operator, bpy.context, Path(folder), skel, arma)
    assert any(kind == 'ERROR' and 'flip.prc' in message for kind, message in reports), reports
ssp.vanilla_flip_prc = ''

# write_flip_prc with real meshes: every material slot counts, and pairs the base
# model (vanilla model.numdlb beside the vanilla .nusktb) already had are left alone.
def mesh_child(name, materials):
    mesh = bpy.data.meshes.new(name)
    for material in materials:
        mesh.materials.append(bpy.data.materials.get(material) or bpy.data.materials.new(material))
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.parent = arma
    return obj


mesh_child('tonguel_VIS_O_OBJShape', ['Skin'])
mesh_child('tonguer_VIS_O_OBJShape', ['Skin'])
mesh_child('face_VIS_O_OBJShape', ['Skin', 'EyeL', 'EyeR'])
with tempfile.TemporaryDirectory() as folder:
    base = Path(folder) / 'fighter/test/model/body/c00'
    base.mkdir(parents=True)
    vanilla_skel = ssbh_data_py.skel_data.SkelData()
    vanilla_skel.bones.append(ssbh_data_py.skel_data.BoneData('Trans', root_matrix, None))
    vanilla_skel.save(str(base / 'model.nusktb'))
    modl = ssbh_data_py.modl_data.ModlData()
    for mesh_name in ('tonguel_VIS_O_OBJShape', 'tonguer_VIS_O_OBJShape'):
        modl.entries.append(ssbh_data_py.modl_data.ModlEntryData(mesh_name, 0, 'Skin'))
    modl.save(str(base / 'model.numdlb'))
    vanilla = Path(folder) / 'vanilla_flip.prc'
    write_vanilla(vanilla)
    ssp.vanilla_flip_prc = str(vanilla)
    ssp.vanilla_nusktb = str(base / 'model.nusktb')
    export.write_flip_prc(operator, bpy.context, Path(folder), vanilla_skel, arma)
    written = read(Path(folder) / 'flip.prc')
    assert written[flip_prc.PAIR_MATERIALS] == [{'lhs_name': flip_prc.hash40('eyel'),
                                                 'rhs_name': flip_prc.hash40('eyer')}], (written, reports)
    assert flip_prc.MESHES not in written, written
ssp.vanilla_flip_prc = ''
ssp.vanilla_nusktb = ''

# Swing bones are only written when the export toggle asks for them.
with tempfile.TemporaryDirectory() as folder:
    vanilla = Path(folder) / 'vanilla_flip.prc'
    write_vanilla(vanilla)
    ssp.vanilla_flip_prc = str(vanilla)
    base_skel = ssbh_data_py.skel_data.SkelData()
    base_skel.bones.append(ssbh_data_py.skel_data.BoneData('Trans', root_matrix, None))
    base_skel.save(str(Path(folder) / 'model.nusktb'))
    ssp.vanilla_nusktb = str(Path(folder) / 'model.nusktb')
    swing_skel = ssbh_data_py.skel_data.SkelData()
    swing_skel.bones.append(ssbh_data_py.skel_data.BoneData('Trans', root_matrix, None))
    swing_skel.bones.append(ssbh_data_py.skel_data.BoneData('S_Tail1', root_matrix, 0))
    ssp.flip_prc_include_swing_bones = False
    export.write_flip_prc(operator, bpy.context, Path(folder), swing_skel, arma)
    written = read(Path(folder) / 'flip.prc') if (Path(folder) / 'flip.prc').exists() else {}
    assert flip_prc.SINGLE_BONES not in written, written
    ssp.flip_prc_include_swing_bones = True
    export.write_flip_prc(operator, bpy.context, Path(folder), swing_skel, arma)
    written = read(Path(folder) / 'flip.prc')
    assert written[flip_prc.SINGLE_BONES][0]['name'] == flip_prc.hash40('s_tail1'), written
ssp.vanilla_flip_prc = ''
ssp.vanilla_nusktb = ''

print('flip.prc writer OK')
