"""Compare generated flip.prc masks with authored ones on real rigs and animations.

python tests/run_blender_test.py --blender <blender.exe> tests/check_flip_prc_corpus_blender.py
Rigs come from SUB_FLIP_CORPUS (os.pathsep-separated flip.prc paths) or the
defaults below; missing ones are skipped. Each needs model/body/cXX/model.nusktb
and .nuanmb files next to the flip.prc.
"""
from pathlib import Path
import importlib
import os
import random
import sys

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
export = importlib.import_module(MODULE + '.source.model.export_model')
flip_prc = importlib.import_module(MODULE + '.source.model.flip_prc')
sys.modules['flip_prc'] = flip_prc
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import flip_mirror_sim as sim  # noqa: E402

pyprc, ssbh = export.pyprc, export.ssbh_data_py
DEFAULTS = [
    'D:/romfs/fighter/pacman/motion/body/c40/flip.prc',
    'D:/SHY GUY GIT BACKUP (CLONE ENGINE)/romfs/fighter/shyguy/motion/body/c00/flip.prc',
    'C:/Users/notja/Documents/Coding/SSBU Modding/ult-s/romfs/fighter/murabito/motion/body/c120/flip.prc',
    'C:/Users/notja/Documents/Coding/SSBU Modding/ult-s/romfs/fighter/donkey/motion/body/c120/flip.prc',
    'C:/Users/notja/Documents/Coding/SSBU Modding/ult-s/romfs/fighter/falco/motion/body/c120/flip.prc',
    'C:/Users/notja/Downloads/Sandbag Moveset/fighter/mariod/motion/body/c64/flip.prc',
]
paths = os.environ.get('SUB_FLIP_CORPUS', '').split(os.pathsep) if os.environ.get('SUB_FLIP_CORPUS') else DEFAULTS
KEEP_AUTHORED = {'trans', 'rot', 'throw'}
MASKS = {flip_prc.hash40(m): m for m in ('knone', 'kx', 'ky', 'kz', 'kxy', 'kxz', 'kyz', 'kxyz')}


def load_rig(skel_path):
    skel = ssbh.skel_data.read_skel(skel_path)
    rest = []
    for bone in skel.bones:
        m = [[float(bone.transform[c][r]) for c in range(4)] for r in range(4)]  # to column vectors
        rest.append(sim.decompose(m))
    return sim.Rig([b.name for b in skel.bones], [b.parent_index for b in skel.bones], rest)


def authored_entries(rig, prc_path):
    by_hash = {flip_prc.hash40(n.lower()): i for i, n in enumerate(rig.names)}
    # Key fields by hash: str(hash) is only a name when ParamLabels happen to be loaded.
    names = {flip_prc.hash40(n): n for n in ('name', 'trans', 'rot', 'lhs_name', 'rhs_name', 'scale')}
    field = lambda s: {names.get(k.value, hex(k.value)): v for k, v in list(s)}
    out, extra_trans = [], {}
    for key, value in list(pyprc.param(prc_path)):
        if value.type != 11:
            continue
        for item in list(value):
            if item.type != 12:
                continue
            f = field(item)
            if 'trans' not in f:
                continue
            name = lambda k: by_hash.get(f[k].value.value)
            a = name('lhs_name') if 'lhs_name' in f else name('name')
            b = name('rhs_name') if 'rhs_name' in f else a
            if a is None or b is None:
                continue
            label = lambda k: MASKS.get(f[k].value.value, 'knone')
            if key.value == flip_prc.MIRROR_BONES:
                extra_trans[(a, b)] = label('trans')
                continue
            out.append([a, b, label('trans'), label('rot'), bool(f['scale'].value) if 'scale' in f else False])
    for e in out:  # mirror_bones supplies the translation mask for its pair
        e[2] = extra_trans.get((e[0], e[1]), e[2])
    return [tuple(e) for e in out]


def frames(rig, folder, count=20):
    anims = sorted(Path(folder).glob('*.nuanmb'))
    random.Random(1).shuffle(anims)
    index = {n.lower(): i for i, n in enumerate(rig.names)}
    for path in anims[:count]:
        anim = ssbh.anim_data.read_anim(str(path))
        nodes = [n for g in anim.groups if g.group_type.name == 'Transform' for n in g.nodes]
        last = int(anim.final_frame_index)
        for frame in sorted({0, last // 2, last}):
            pose = {}
            for node in nodes:
                i = index.get(node.name.lower())
                if i is None or not node.tracks:
                    continue
                v = node.tracks[0].values[min(frame, len(node.tracks[0].values) - 1)]
                pose[i] = (tuple(v.translation), tuple(v.rotation), tuple(v.scale))
            yield pose


def mean_error(rig, poses, entries):
    total, count = 0.0, 0
    for pose in poses:
        for pos, rot in sim.mirror_error(rig, pose, entries).values():
            total += rot + pos
            count += 1
    return total / max(count, 1)


checked = 0
for flip_path in paths:
    skel_path = flip_path.replace('/motion/body/', '/model/body/').replace('flip.prc', 'model.nusktb')
    if not (os.path.isfile(flip_path) and os.path.isfile(skel_path)):
        print(f'skip (missing): {flip_path}')
        continue
    rig = load_rig(skel_path)
    bones = rig.flip_bones()
    authored = authored_entries(rig, flip_path)
    assert len(authored) > 10, f'only {len(authored)} bone entries read from {flip_path}'
    generated = []
    for a, b, trans, rot, scale in authored:
        if rig.names[a].lower() in KEEP_AUTHORED:
            generated.append((a, b, trans, rot, scale))
        else:
            gen_trans, gen_rot, _ = flip_prc.pair_masks(bones, a, b)
            generated.append((a, b, gen_trans, gen_rot, scale))
    poses = list(frames(rig, Path(flip_path).parent))
    authored_error, generated_error = mean_error(rig, poses, authored), mean_error(rig, poses, generated)
    print(f'{flip_path}\n  authored {authored_error:.4f}  generated {generated_error:.4f}')
    assert generated_error <= authored_error * 1.02 + 1e-3, flip_path
    checked += 1
print(f'flip.prc corpus OK ({checked} rigs)')
