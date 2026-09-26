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
