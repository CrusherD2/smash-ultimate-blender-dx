"""Generate flip.prc entries for the bones, meshes and materials a model adds.

Blender-free and pyprc-free so it can be unit tested in plain Python. The
mask rule is explained in docs/superpowers/specs/2026-09-26-flip-prc-export-design.md:
a bone's rot mask comes from the local axis the left/right mirror reverses on
it, and its trans mask from the same axis on its parent (translation lives in
parent space). The mask names the two axes that are not the mirror axis.
"""
from __future__ import annotations

from dataclasses import dataclass
import zlib

# flip.prc list keys. The bundled ParamLabels.csv does not reproduce these, so
# they are always written as raw hashes.
BASE_BONES = 0x108FF84C30
FLIP_BONES = 0x10F97B6E1D
SINGLE_BONES = 0x0C44DE13DA
PAIR_BONES = 0x0A0428228F
MESHES = 0x1133BC6DD8
PAIR_MATERIALS = 0x0ECE05AB2C
MIRROR_BONES = 0x172DA065A9
KNOWN_LISTS = (BASE_BONES, FLIP_BONES, SINGLE_BONES, PAIR_BONES, MESHES, PAIR_MATERIALS, MIRROR_BONES)

# Off-diagonal mass above this means the rest pose isn't left/right symmetric.
SKEW_TOLERANCE = 0.15
IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def hash40(text: str) -> int:
    data = text.encode('utf-8')
    return zlib.crc32(data) | (len(data) << 32)


@dataclass(frozen=True)
class FlipBone:
    name: str
    parent: int | None
    axes: tuple  # axes[i] = local axis i in Smash world space


def _unit(vector):
    length = sum(c * c for c in vector) ** 0.5 or 1.0
    return tuple(c / length for c in vector)


def mirror_axis(axes_a, axes_b) -> tuple[str, bool]:
    """Local axis of bone a that the character's X mirror reverses onto bone b."""
    a = [_unit(v) for v in axes_a]
    b = [_unit(v) for v in axes_b]
    sign = (-1.0, 1.0, 1.0)
    q = [[sum(a[i][k] * sign[k] * b[j][k] for k in range(3)) for j in range(3)] for i in range(3)]
    diagonal = [q[i][i] for i in range(3)]
    off_diagonal = sum(abs(q[i][j]) for i in range(3) for j in range(3) if i != j)
    axis = min(range(3), key=lambda i: diagonal[i])
    exact = off_diagonal <= SKEW_TOLERANCE and sum(d < 0 for d in diagonal) == 1
    return 'xyz'[axis], exact


def mask_label(axis: str) -> str:
    return 'k' + ''.join(c for c in 'xyz' if c != axis)


def _axes(bones, index):
    return bones[index].axes if index is not None else IDENTITY


def pair_masks(bones: list[FlipBone], lhs: int, rhs: int) -> tuple[str, str, bool]:
    rot_axis, rot_exact = mirror_axis(bones[lhs].axes, bones[rhs].axes)
    trans_axis, trans_exact = mirror_axis(_axes(bones, bones[lhs].parent), _axes(bones, bones[rhs].parent))
    return mask_label(trans_axis), mask_label(rot_axis), rot_exact and trans_exact


@dataclass(frozen=True)
class BoneEntry:
    list_key: int      # PAIR_BONES or SINGLE_BONES
    lhs: str
    rhs: str | None
    trans: str
    rot: str
    exact: bool        # False when the rest pose isn't left/right symmetric


_FLIP_SEPARATORS = '_-.'


def _flip_bases(name: str, at: int) -> list[str]:
    """Name with the 'flip' at index `at` removed, also dropping a separator before it
    (TntFLIP -> Tnt, balloon_root_red_flip -> balloon_root_red)."""
    base = name[:at] + name[at + 4:]
    out = [base]
    if at > 1 and name[at - 1] in _FLIP_SEPARATORS:
        out.insert(0, name[:at - 1] + name[at + 4:])
    return out


_SIDE_SWAP = {'L': 'R', 'R': 'L', 'l': 'r', 'r': 'l'}
_SIDE_WORDS = (('left', 'right'), ('Left', 'Right'), ('LEFT', 'RIGHT'))


def swap_candidates(name: str) -> list[str]:
    """Possible counterpart names, most specific first. Callers keep only ones that exist."""
    if name.lower().endswith('flip'):
        out = _flip_bases(name, len(name) - 4)
    else:
        out = [name + 'FLIP', name + '_flip']
    for left, right in _SIDE_WORDS:
        if left in name:
            out.append(name.replace(left, right, 1))
        if right in name:
            out.append(name.replace(right, left, 1))
    for i in range(len(name) - 1, -1, -1):
        if name[i] in _SIDE_SWAP:
            out.append(name[:i] + _SIDE_SWAP[name[i]] + name[i + 1:])
    return out


def find_partner(name: str, names_by_lower: dict[str, str]) -> str | None:
    for candidate in swap_candidates(name):
        found = names_by_lower.get(candidate.lower())
        if found is not None and found != name:
            return found
    return None


def is_left(name: str, partner: str) -> bool:
    """True when name is the lhs of the pair: the L side, or the non-FLIP side."""
    name_flip, partner_flip = name.lower().endswith('flip'), partner.lower().endswith('flip')
    if name_flip != partner_flip:
        return partner_flip
    for a, b in zip(name.lower(), partner.lower()):
        if a != b:
            return a == 'l'
    return True


def looks_sided(name: str) -> bool:
    lower = name.lower()
    return (lower.endswith('flip') or 'left' in lower or 'right' in lower
            or name.rstrip('0123456789')[-1:] in ('L', 'R'))


def _flippable(name: str, include_swing: bool = True) -> bool:
    """H_ helpers are driven by the game and BL_ controls never export. S_ swing bones are
    mostly physics driven, so whether they are flipped is the user's call."""
    if not include_swing and name.startswith('S_'):
        return False
    return not name.startswith(('H_', 'BL_'))


def new_bone_names(export_names: list[str], vanilla_names: set[str] | None, is_standard=None) -> set[str]:
    """Bones the model adds: not in the vanilla .nusktb, or non-standard when there is none."""
    if vanilla_names is None:
        return {name for name in export_names if not is_standard(name)}
    vanilla_lower = {name.lower() for name in vanilla_names}
    return {name for name in export_names if name.lower() not in vanilla_lower}


def bone_entries(bones: list[FlipBone], new_names: set[str], listed: set[int],
                 include_swing: bool = True) -> tuple[list[BoneEntry], list[str]]:
    names_by_lower = {b.name.lower(): b.name for b in bones}
    index = {b.name: i for i, b in enumerate(bones)}
    entries: list[BoneEntry] = []
    warnings: list[str] = []
    done: set[str] = set()
    for b in bones:
        name = b.name
        if name in done or name not in new_names or not _flippable(name, include_swing) or hash40(name.lower()) in listed:
            continue
        partner = find_partner(name, names_by_lower)
        if partner is not None and not _flippable(partner, include_swing):
            partner = None
        if partner is not None and hash40(partner.lower()) in listed:
            warnings.append(f'{name}: its counterpart {partner} is already in the vanilla flip.prc, '
                            f'so {name} was added as a single bone')
            partner = None
        elif partner is None and looks_sided(name):
            warnings.append(f'{name}: no left/right or FLIP counterpart was found, so it was added as a single bone')
        if partner is None:
            trans, rot, exact = pair_masks(bones, index[name], index[name])
            entry = BoneEntry(SINGLE_BONES, name, None, trans, rot, exact)
        else:
            lhs, rhs = (name, partner) if is_left(name, partner) else (partner, name)
            trans, rot, exact = pair_masks(bones, index[lhs], index[rhs])
            entry = BoneEntry(PAIR_BONES, lhs, rhs, trans, rot, exact)
        entries.append(entry)
        done.update(n for n in (entry.lhs, entry.rhs) if n)
        if not entry.exact:
            warnings.append(f'{entry.lhs}: rest pose is not left/right symmetric, so it will only mirror '
                            f'approximately (trans {entry.trans}, rot {entry.rot})')
    return entries, warnings


def mesh_key(name: str) -> str | None:
    """flip.prc names a VIS mesh by the lowercase part before '_vis' (PanM_VIS_O_OBJShape -> panm)."""
    lower = name.lower()
    cut = lower.find('_vis')
    return lower[:cut] if cut > 0 else None


def _unique(values):
    seen, out = set(), []
    for value in values:
        if value is not None and value not in seen:
            seen.add(value)
            out.append(value)
    return out


def _side_pair(name: str, names_by_lower: dict[str, str]) -> tuple[str, str] | None:
    """(L, R) for a name whose L/R-swapped counterpart exists."""
    for candidate in swap_candidates(name):
        if candidate.lower().endswith('flip') != name.lower().endswith('flip'):
            continue  # FLIP pairs are handled separately for meshes, and never apply to materials
        found = names_by_lower.get(candidate.lower())
        if found is not None and found != name:
            return (name, found) if is_left(name, found) else (found, name)
    return None


def mesh_pairs(mesh_names: list[str], listed: set[int],
               vanilla_keys: set[str] | None = None) -> tuple[list[tuple[str, str]], list[str]]:
    """vanilla_keys: mesh keys of the base model; a pair it already had is left alone."""
    keys = _unique(mesh_key(name) for name in mesh_names)
    by_lower = {k: k for k in keys}
    flip_of = {base: k for k in keys if 'flip' in k for base in _flip_bases(k, k.find('flip'))}
    pairs: list[tuple[str, str]] = []
    warnings: list[str] = []
    done: set[str] = set()
    for key in keys:
        if key in done:
            continue
        if 'flip' in key:
            base = next((b for b in _flip_bases(key, key.find('flip')) if b in by_lower), None)
            pair = (base, key) if base is not None else None
        elif key in flip_of:
            pair = (key, flip_of[key])
        else:
            pair = _side_pair(key, by_lower)
        if pair is None:
            if 'flip' in key and hash40(key) not in listed:
                warnings.append(f'mesh {key}: named FLIP but no matching normal mesh was found, so it was not added')
            continue
        done.update(pair)
        if hash40(pair[0]) in listed or hash40(pair[1]) in listed:
            continue
        if vanilla_keys is not None and pair[0] in vanilla_keys and pair[1] in vanilla_keys:
            continue
        pairs.append(pair)
    return pairs, warnings


def material_pairs(labels: list[str], listed: set[int],
                   vanilla_labels: set[str] | None = None) -> tuple[list[tuple[str, str]], list[str]]:
    """vanilla_labels: lowercase material labels of the base model; a pair it already had is left alone."""
    labels = _unique(labels)
    by_lower = {label.lower(): label for label in labels}
    pairs: list[tuple[str, str]] = []
    done: set[str] = set()
    for label in labels:
        if label in done:
            continue
        pair = _side_pair(label, by_lower)
        if pair is None:
            continue
        done.update(pair)
        if hash40(pair[0].lower()) in listed or hash40(pair[1].lower()) in listed:
            continue
        if vanilla_labels is not None and pair[0].lower() in vanilla_labels and pair[1].lower() in vanilla_labels:
            continue
        pairs.append(pair)
    return pairs, []
