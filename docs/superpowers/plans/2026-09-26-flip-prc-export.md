# flip.prc Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Model export writes a `flip.prc`: the user's vanilla flip.prc plus
generated entries for the bones, FLIP meshes and L/R materials that the model
adds.

**Architecture:**
- `source/model/flip_prc.py` is pure Python, with no bpy, pyprc or numpy. It
  derives trans/rot masks from rest world axes and pairs names for bones,
  meshes and materials.
- `export_model.py` adds these functions:
  - `make_flip_prc`: reads the vanilla file with pyprc and appends the
    generated structs.
  - `flip_bones_from_skel`: converts the exported SkelData into the
    generator's input.
  - `write_flip_prc`: collects the inputs, calls the other two and saves the
    file.
- The export panel gets a flip.prc picker next to the update.prc one.
- A pure-Python animation simulator in `tests/` proves that the generated
  masks mirror correctly.

**Tech Stack:** Python 3.11+ (Blender 4.4–5.2). Blender tests use pyprc and
ssbh_data_py. The other tests use `unittest` run with pytest.

**Spec:** `docs/superpowers/specs/2026-09-26-flip-prc-export-design.md`

## Global Constraints

- **List keys** are written as raw hash ints:
  - base_bones `0x108FF84C30`
  - flip_bones `0x10F97B6E1D`
  - single_bones `0x0C44DE13DA`
  - pair_bones `0x0A0428228F`
  - meshes `0x1133BC6DD8`
  - pair_materials `0x0ECE05AB2C`
  - mirror_bones `0x172DA065A9`
- **Entry name values** are `hash40(lowercase name)`, where
  `hash40(s) = crc32(s) | len(s) << 32`.
- **Mesh names** use the lowercase part before `_vis`
  (`forkFLIP_VIS_O_OBJShape` → `forkflip`).
- **Pair entries** are `{trans, rot, lhs_name, rhs_name, scale=True}`.
- **Single entries** are `{name, trans, rot}`.
- **Mesh and material entries** are `{lhs_name, rhs_name}`.
- **rot mask** comes from the pair's own mirror axis. **trans mask** comes
  from the parent pair's mirror axis; a missing parent uses world X, which
  gives `kyz`. The mask is the two axes other than the mirror axis.
- **Vanilla entries are never modified.** Only entries whose name hash is
  not already in any list are appended.
- **Skipped bones:**
  - `H_` bones, because the game drives them.
  - `BL_` bones, which are never exported.
- `S_` swing bones are included.
- **Skew tolerance:** 0.15 of off-diagonal mass in the mirror matrix. A bone
  above that is `exact=False` and gets a warning.
- **Output:** `flip.prc` next to `update.prc` in the export folder. If
  nothing new is found, no file is written and an INFO line is reported.
- **Commits:** no `Co-Authored-By` trailer (a user rule for this repo).
- **Changelog:** user-facing change goes under `## Unreleased` in `CHANGELOG.md`.

## Review Focus

These are the inputs most likely to break this in real use without any test
catching them, plus the test that now pins each one:

1. **Vanilla entries stored as unlabelled hashes**, e.g. `lhs_name=0x063892838f`.
   A bone whose name hashes to that value must count as already listed and
   must not be added twice. This is pinned in Task 5 by
   `test_unlabelled_vanilla_hash_counts_as_listed`.
2. **Re-exporting with a previously generated flip.prc as the vanilla file.**
   It must add nothing and return `None`, so it is idempotent. Pinned in
   Task 5 by the round-trip assertion.
3. **Case differences between exported bone names and vanilla .nusktb names**
   (`hip` vs `Hip`). These must not be treated as new bones. Pinned in
   Task 2 by `test_new_bone_names_ignore_case`.
4. **The wrong file picked as vanilla** (update.prc instead of flip.prc).
   This must give a clear ERROR and no crash, and the rest of the export
   continues. Pinned in Task 5 by `test_non_flip_prc_is_rejected`.
5. **Blender-duplicated mesh names** (`fork_VIS_O_OBJShape.001` next to
   `fork_VIS_O_OBJShape`). These must produce one pair, not duplicate
   entries. Pinned in Task 3 by `test_duplicate_mesh_names_pair_once`.

---

## File Structure

| File | Responsibility |
|---|---|
| Create `source/model/flip_prc.py` | Pure generator: hashing, mirror axis, masks, bone/mesh/material pairing |
| Create `tests/test_flip_prc.py` | Pure unit tests for the generator |
| Create `tests/flip_mirror_sim.py` | Pure-Python facing-left engine simulator (test helper) |
| Create `tests/test_flip_prc_mirror.py` | Proves generated masks mirror an animated synthetic rig |
| Modify `source/model/export_model.py` | `make_flip_prc`, `flip_bones_from_skel`, `write_flip_prc`, picker operator, panel UI, export wiring, reset |
| Modify `source/blender_property_extensions.py:312-316` | `vanilla_flip_prc` property |
| Modify `source/new_classes_to_register.py:27` | Register `SUB_OP_vanilla_flip_prc_selector` |
| Create `tests/test_flip_prc_export_blender.py` | Blender test: writer, skel conversion, picker sibling logic, property |
| Create `tests/check_flip_prc_corpus_blender.py` | Optional real-rig check (skips missing folders) |
| Modify `CHANGELOG.md` | Unreleased entry |

**Commands used throughout:**
- **Pure tests:** `python -m pytest tests/test_flip_prc.py tests/test_flip_prc_mirror.py -v`
- **Blender tests:** `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" tests/<file>`

---

### Task 1: Mask math

**Files:**
- Create: `source/model/flip_prc.py`
- Test: `tests/test_flip_prc.py`

**Interfaces:**
- Produces:
  - constants `BASE_BONES, FLIP_BONES, SINGLE_BONES, PAIR_BONES, MESHES,
    PAIR_MATERIALS, MIRROR_BONES` (ints), `KNOWN_LISTS: tuple[int, ...]` and
    `IDENTITY`
  - `hash40(text: str) -> int`
  - `FlipBone(name: str, parent: int | None, axes: tuple[tuple[float, float, float], ...])`,
    where `axes[i]` is local axis i expressed in Smash world space
  - `mirror_axis(axes_a, axes_b) -> tuple[str, bool]`, which returns
    (`'x'|'y'|'z'`, exact)
  - `mask_label(axis: str) -> str`
  - `pair_masks(bones: list[FlipBone], lhs: int, rhs: int) -> tuple[str, str, bool]`,
    which returns (trans, rot, exact)

- [ ] **Step 1: Write the failing tests**

Create `tests/test_flip_prc.py`:

```python
"""Pure Python tests for flip.prc entry generation.

python -m pytest tests/test_flip_prc.py
"""
import importlib.util
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('flip_prc', ROOT / 'source' / 'model' / 'flip_prc.py')
flip_prc = importlib.util.module_from_spec(spec)
sys.modules['flip_prc'] = flip_prc  # dataclasses look their module up while the class is built
spec.loader.exec_module(flip_prc)

IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def rotated(axes, axis, degrees):
    """Rotate every axis vector about world 'x'/'y'/'z'."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    i, j = {'x': (1, 2), 'y': (2, 0), 'z': (0, 1)}[axis]
    out = []
    for v in axes:
        v = list(v)
        v[i], v[j] = c * v[i] - s * v[j], s * v[i] + c * v[j]
        out.append(tuple(v))
    return tuple(out)


def mirrored(axes, flip_axis):
    """Axes of the partner bone: reflect across world X, then flip one local axis."""
    k = 'xyz'.index(flip_axis)
    return tuple(tuple((-v[0] if n != k else v[0], v[1] if n != k else -v[1], v[2] if n != k else -v[2]))
                 for n, v in enumerate(axes))


class HashTest(unittest.TestCase):
    def test_hash40_matches_smash(self):
        self.assertEqual(flip_prc.hash40('kxy'), 0x0375FCC7B5)
        self.assertEqual(flip_prc.hash40('lhs_name'), 0x0812ADEE70)
        self.assertEqual(flip_prc.hash40('pair_bones'), flip_prc.PAIR_BONES)


class MirrorAxisTest(unittest.TestCase):
    def test_parentless_bone_mirrors_across_x(self):
        self.assertEqual(flip_prc.mirror_axis(IDENTITY, IDENTITY), ('x', True))

    def test_pair_mirror_axis_is_the_flipped_local_axis(self):
        arm = rotated(rotated(IDENTITY, 'y', 30), 'z', -50)
        for axis in 'xyz':
            with self.subTest(axis=axis):
                self.assertEqual(flip_prc.mirror_axis(arm, mirrored(arm, axis)), (axis, True))

    def test_hip_like_center_bone_mirrors_on_local_z(self):
        hip = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        self.assertEqual(flip_prc.mirror_axis(hip, hip), ('z', True))

    def test_asymmetric_rest_pose_is_not_exact(self):
        hair = rotated(((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)), 'y', 35)
        axis, exact = flip_prc.mirror_axis(hair, hair)
        self.assertFalse(exact)
        self.assertIn(axis, 'xyz')

    def test_unnormalized_axes_are_fine(self):
        scaled = tuple(tuple(3.0 * c for c in v) for v in IDENTITY)
        self.assertEqual(flip_prc.mirror_axis(scaled, scaled), ('x', True))


class MaskTest(unittest.TestCase):
    def test_mask_label_drops_the_mirror_axis(self):
        self.assertEqual([flip_prc.mask_label(a) for a in 'xyz'], ['kyz', 'kxz', 'kxy'])

    def test_trans_mask_comes_from_the_parent(self):
        hip = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        bones = [flip_prc.FlipBone('Trans', None, IDENTITY), flip_prc.FlipBone('Hip', 0, hip)]
        self.assertEqual(flip_prc.pair_masks(bones, 1, 1), ('kyz', 'kxy', True))
        self.assertEqual(flip_prc.pair_masks(bones, 0, 0), ('kyz', 'kyz', True))

    def test_pair_under_mirrored_parents(self):
        arm = rotated(IDENTITY, 'z', -40)
        hand = rotated(arm, 'x', 25)
        bones = [flip_prc.FlipBone('ArmL', None, arm), flip_prc.FlipBone('ArmR', None, mirrored(arm, 'z')),
                 flip_prc.FlipBone('HandL', 0, hand), flip_prc.FlipBone('HandR', 1, mirrored(hand, 'y'))]
        self.assertEqual(flip_prc.pair_masks(bones, 2, 3), ('kxy', 'kxz', True))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_flip_prc.py -v`

Expected: collection error, `FileNotFoundError` for `flip_prc.py`.

- [ ] **Step 3: Write the implementation**

Create `source/model/flip_prc.py`:

```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_flip_prc.py -v`

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add source/model/flip_prc.py tests/test_flip_prc.py
git commit -m "Add flip.prc mask math"
```

---

### Task 2: Bone pairing and bone entries

**Files:**
- Modify: `source/model/flip_prc.py`
- Test: `tests/test_flip_prc.py`

**Interfaces:**
- Consumes: `FlipBone`, `pair_masks`, `hash40`, `SINGLE_BONES`, `PAIR_BONES` (Task 1)
- Produces:
  - `BoneEntry(list_key: int, lhs: str, rhs: str | None, trans: str, rot: str, exact: bool)`
  - `swap_candidates(name: str) -> list[str]`
  - `is_left(name: str, partner: str) -> bool`
  - `new_bone_names(export_names: list[str], vanilla_names: set[str] | None, is_standard=None) -> set[str]`
  - `bone_entries(bones: list[FlipBone], new_names: set[str], listed: set[int]) -> tuple[list[BoneEntry], list[str]]`

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_flip_prc.py`:

```python
def bone(name, parent=None, axes=IDENTITY):
    return flip_prc.FlipBone(name, parent, axes)


def arm_rig(*extra):
    arm = rotated(IDENTITY, 'z', -40)
    bones = [bone('Trans'), bone('ArmL', 0, arm), bone('ArmR', 0, mirrored(arm, 'z'))]
    for name, parent, axes in extra:
        bones.append(bone(name, parent, axes))
    return bones


class PairNameTest(unittest.TestCase):
    def test_swap_candidates_cover_smash_naming(self):
        self.assertIn('FingerR11', flip_prc.swap_candidates('FingerL11'))
        self.assertIn('TntFLIP', flip_prc.swap_candidates('Tnt'))
        self.assertIn('Tnt', flip_prc.swap_candidates('TntFLIP'))
        self.assertIn('right_upper_eyelid', flip_prc.swap_candidates('left_upper_eyelid'))
        self.assertIn('flagL_cloth_bone1', flip_prc.swap_candidates('flagR_cloth_bone1'))
        self.assertIn('spear_handler', flip_prc.swap_candidates('spear_handlel'))

    def test_left_side_is_lhs(self):
        self.assertTrue(flip_prc.is_left('ArmL', 'ArmR'))
        self.assertFalse(flip_prc.is_left('flagR_root', 'flagL_root'))
        self.assertTrue(flip_prc.is_left('Tnt', 'TntFLIP'))
        self.assertFalse(flip_prc.is_left('TntFLIP', 'Tnt'))
        self.assertTrue(flip_prc.is_left('left_eyelid', 'right_eyelid'))

    def test_new_bone_names_ignore_case(self):
        names = ['Trans', 'hip', 'TntL', 'TntR']
        self.assertEqual(flip_prc.new_bone_names(names, {'trans', 'hip'}), {'TntL', 'TntR'})

    def test_new_bone_names_fall_back_to_standard_check(self):
        standard = lambda name: name in ('Trans', 'Hip')
        self.assertEqual(flip_prc.new_bone_names(['Trans', 'Hip', 'Cape'], None, standard), {'Cape'})


class BoneEntryTest(unittest.TestCase):
    def test_new_pair_becomes_one_pair_entry(self):
        bones = arm_rig()
        entries, warnings = flip_prc.bone_entries(bones, {'ArmL', 'ArmR'}, set())
        self.assertEqual(entries, [flip_prc.BoneEntry(flip_prc.PAIR_BONES, 'ArmL', 'ArmR', 'kyz', 'kxy', True)])
        self.assertEqual(warnings, [])

    def test_pair_is_emitted_when_only_one_side_is_new(self):
        entries, _ = flip_prc.bone_entries(arm_rig(), {'ArmR'}, set())
        self.assertEqual([(e.lhs, e.rhs) for e in entries], [('ArmL', 'ArmR')])

    def test_center_bone_becomes_single(self):
        hip = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        entries, _ = flip_prc.bone_entries(arm_rig(('Cape', 0, hip)), {'Cape'}, set())
        self.assertEqual(entries, [flip_prc.BoneEntry(flip_prc.SINGLE_BONES, 'Cape', None, 'kyz', 'kxy', True)])

    def test_helpers_and_controls_are_skipped_swing_bones_are_not(self):
        extra = (('H_Elbow', 0, IDENTITY), ('BL_Look', 0, IDENTITY), ('S_Cape1', 0, IDENTITY))
        entries, _ = flip_prc.bone_entries(arm_rig(*extra), {'H_Elbow', 'BL_Look', 'S_Cape1'}, set())
        self.assertEqual([e.lhs for e in entries], ['S_Cape1'])

    def test_already_listed_bones_are_skipped(self):
        listed = {flip_prc.hash40('arml')}
        entries, warnings = flip_prc.bone_entries(arm_rig(), {'ArmL', 'ArmR'}, listed)
        self.assertEqual([(e.list_key, e.lhs) for e in entries], [(flip_prc.SINGLE_BONES, 'ArmR')])
        self.assertTrue(any('ArmL' in w and 'already' in w for w in warnings))

    def test_sided_bone_without_partner_warns(self):
        entries, warnings = flip_prc.bone_entries(arm_rig(('GloveL', 1, IDENTITY)), {'GloveL'}, set())
        self.assertEqual(entries[0].list_key, flip_prc.SINGLE_BONES)
        self.assertTrue(any('GloveL' in w and 'counterpart' in w for w in warnings))

    def test_asymmetric_bone_warns(self):
        hair = rotated(((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)), 'y', 35)
        entries, warnings = flip_prc.bone_entries(arm_rig(('Hair1', 0, hair)), {'Hair1'}, set())
        self.assertFalse(entries[0].exact)
        self.assertTrue(any('Hair1' in w and 'symmetric' in w for w in warnings))
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_flip_prc.py -v`

Expected: the new tests fail with `AttributeError: module 'flip_prc' has no attribute 'swap_candidates'` (and likewise for the other new names).

- [ ] **Step 3: Write the implementation**

Append to `source/model/flip_prc.py`:

```python
@dataclass(frozen=True)
class BoneEntry:
    list_key: int      # PAIR_BONES or SINGLE_BONES
    lhs: str
    rhs: str | None
    trans: str
    rot: str
    exact: bool        # False when the rest pose isn't left/right symmetric


_SIDE_SWAP = {'L': 'R', 'R': 'L', 'l': 'r', 'r': 'l'}
_SIDE_WORDS = (('left', 'right'), ('Left', 'Right'), ('LEFT', 'RIGHT'))


def swap_candidates(name: str) -> list[str]:
    """Possible counterpart names, most specific first. Callers keep only ones that exist."""
    out = [name[:-4]] if name.lower().endswith('flip') else [name + 'FLIP']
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


def _flippable(name: str) -> bool:
    return not name.startswith(('H_', 'BL_'))


def new_bone_names(export_names: list[str], vanilla_names: set[str] | None, is_standard=None) -> set[str]:
    """Bones the model adds: not in the vanilla .nusktb, or non-standard when there is none."""
    if vanilla_names is None:
        return {name for name in export_names if not is_standard(name)}
    vanilla_lower = {name.lower() for name in vanilla_names}
    return {name for name in export_names if name.lower() not in vanilla_lower}


def bone_entries(bones: list[FlipBone], new_names: set[str], listed: set[int]) -> tuple[list[BoneEntry], list[str]]:
    names_by_lower = {b.name.lower(): b.name for b in bones}
    index = {b.name: i for i, b in enumerate(bones)}
    entries: list[BoneEntry] = []
    warnings: list[str] = []
    done: set[str] = set()
    for b in bones:
        name = b.name
        if name in done or name not in new_names or not _flippable(name) or hash40(name.lower()) in listed:
            continue
        partner = find_partner(name, names_by_lower)
        if partner is not None and not _flippable(partner):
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_flip_prc.py -v`

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add source/model/flip_prc.py tests/test_flip_prc.py
git commit -m "Pair custom bones into flip.prc entries"
```

---

### Task 3: Mesh and material pairs

**Files:**
- Modify: `source/model/flip_prc.py`
- Test: `tests/test_flip_prc.py`

**Interfaces:**
- Consumes: `hash40`, `swap_candidates`, `is_left` (Tasks 1–2)
- Produces:
  - `mesh_key(name: str) -> str | None`
  - `mesh_pairs(mesh_names: list[str], listed: set[int]) -> tuple[list[tuple[str, str]], list[str]]`,
    where the pairs are lowercase keys ordered (normal/L, FLIP/R)
  - `material_pairs(labels: list[str], listed: set[int]) -> tuple[list[tuple[str, str]], list[str]]`,
    where the pairs keep the original label case and are ordered (L, R)

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_flip_prc.py`:

```python
class MeshPairTest(unittest.TestCase):
    def test_mesh_key_is_lowercase_name_before_vis(self):
        self.assertEqual(flip_prc.mesh_key('ForkFLIP_VIS_O_OBJShape'), 'forkflip')
        self.assertIsNone(flip_prc.mesh_key('BodyShape'))

    def test_flip_suffix_and_mid_name_flip_pair(self):
        names = ['forkFLIP_VIS_O_OBJShape', 'fork_VIS_O_OBJShape',
                 'Amy_Brow4_VIS_O_OBJShape', 'Amy_Brow4FLIPLid_VIS_O_OBJShape', 'Amy_Brow4Lid_VIS_O_OBJShape',
                 'BodyShape']
        pairs, warnings = flip_prc.mesh_pairs(names, set())
        self.assertEqual(sorted(pairs), [('amy_brow4lid', 'amy_brow4fliplid'), ('fork', 'forkflip')])
        self.assertEqual(warnings, [])

    def test_left_right_meshes_pair(self):
        pairs, _ = flip_prc.mesh_pairs(['flagR_cloth_VIS_O_OBJShape', 'flagL_cloth_VIS_O_OBJShape'], set())
        self.assertEqual(pairs, [('flagl_cloth', 'flagr_cloth')])

    def test_duplicate_mesh_names_pair_once(self):
        names = ['fork_VIS_O_OBJShape', 'fork_VIS_O_OBJShape.001', 'forkFLIP_VIS_O_OBJShape']
        self.assertEqual(flip_prc.mesh_pairs(names, set())[0], [('fork', 'forkflip')])

    def test_listed_and_unpaired_meshes(self):
        names = ['fork_VIS_O_OBJShape', 'forkFLIP_VIS_O_OBJShape', 'spoonFLIP_VIS_O_OBJShape']
        pairs, warnings = flip_prc.mesh_pairs(names, {flip_prc.hash40('fork')})
        self.assertEqual(pairs, [])
        self.assertTrue(any('spoonflip' in w for w in warnings))


class MaterialPairTest(unittest.TestCase):
    def test_eye_materials_pair(self):
        pairs, _ = flip_prc.material_pairs(['EyeR', 'EyeL', 'eyel1', 'eyer1', 'EyeL2', 'EyeR2', 'Body'], set())
        self.assertEqual(sorted(pairs), [('EyeL', 'EyeR'), ('EyeL2', 'EyeR2'), ('eyel1', 'eyer1')])

    def test_listed_materials_are_skipped(self):
        pairs, _ = flip_prc.material_pairs(['EyeL', 'EyeR'], {flip_prc.hash40('eyel')})
        self.assertEqual(pairs, [])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest tests/test_flip_prc.py -v`

Expected: the new tests fail with `AttributeError ... 'mesh_key'`.

- [ ] **Step 3: Write the implementation**

Append to `source/model/flip_prc.py`:

```python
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


def mesh_pairs(mesh_names: list[str], listed: set[int]) -> tuple[list[tuple[str, str]], list[str]]:
    keys = _unique(mesh_key(name) for name in mesh_names)
    by_lower = {k: k for k in keys}
    flip_of = {k.replace('flip', '', 1): k for k in keys if 'flip' in k}
    pairs: list[tuple[str, str]] = []
    warnings: list[str] = []
    done: set[str] = set()
    for key in keys:
        if key in done:
            continue
        if 'flip' in key:
            base = key.replace('flip', '', 1)
            pair = (base, key) if base in by_lower else None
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
        pairs.append(pair)
    return pairs, warnings


def material_pairs(labels: list[str], listed: set[int]) -> tuple[list[tuple[str, str]], list[str]]:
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
        pairs.append(pair)
    return pairs, []
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m pytest tests/test_flip_prc.py -v`

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add source/model/flip_prc.py tests/test_flip_prc.py
git commit -m "Pair FLIP meshes and L/R materials for flip.prc"
```

---

### Task 4: Animation mirror simulation

This task checks that the rule actually works, not just that it computes
something. A synthetic rig is animated, the facing-left engine behaviour is
applied using the generated masks, and every bone must land on the true
mirror image. A second test swaps in the wrong trans rule (the bone's own
axis) and checks that the simulator notices, which shows the test can catch
the mistake.

**Files:**
- Create: `tests/flip_mirror_sim.py`
- Test: `tests/test_flip_prc_mirror.py`

**Interfaces:**
- Consumes: `flip_prc.FlipBone`, `flip_prc.bone_entries`, `flip_prc.BoneEntry` (Tasks 1–2)
- Produces (used again in Task 7):
  - `Rig(names: list[str], parents: list[int | None], rest: list[tuple[t, q, s]])`
    with `.world(local: dict[int, tuple]) -> list[Mat4]`, `.rest_world` and
    `.flip_bones() -> list[FlipBone]`. Here `t` is a 3-tuple, `q` an xyzw
    4-tuple and `s` a 3-tuple.
  - `flip_pose(rig, current: dict[int, tuple], entries: list[tuple[int, int, str, str, bool]]) -> dict[int, tuple]`
  - `mirror_error(rig, current, entries) -> dict[int, tuple[float, float]]`,
    which returns (position error, rotation error in degrees) per listed bone
  - `entry_tuples(rig, entries: list[BoneEntry]) -> list[tuple[int, int, str, str, bool]]`

- [ ] **Step 1: Write the simulator helper**

Create `tests/flip_mirror_sim.py`:

```python
"""Pure-Python model of Smash's facing-left flip, for tests.

Matches the prc-editor preview (flip_apply.rs), which reproduces vanilla
flip.prc files to 0.001 degrees: for a listed bone the engine takes its
partner's rest-relative motion, negates every translation delta and then the
axes named in `trans` again, and negates the quaternion x/y/z named in `rot`.
Matrices are 4x4 lists, column vectors (translation in the last column).
"""
import math

MX = [[-1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def inverse(m):
    """Inverse of an orthonormal-rotation matrix with translation (det may be -1)."""
    r = [[m[j][i] for j in range(3)] for i in range(3)]
    t = [-sum(r[i][k] * m[k][3] for k in range(3)) for i in range(3)]
    return [r[0] + [t[0]], r[1] + [t[1]], r[2] + [t[2]], [0.0, 0.0, 0.0, 1.0]]


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def qinv(q):
    return (-q[0], -q[1], -q[2], q[3])


def qnorm(q):
    n = math.sqrt(sum(c * c for c in q))
    return tuple(c / n for c in q)


def q_axis_angle(axis, degrees):
    h = math.radians(degrees) / 2
    x, y, z = axis
    n = math.sqrt(x * x + y * y + z * z)
    return (x / n * math.sin(h), y / n * math.sin(h), z / n * math.sin(h), math.cos(h))


def q2m(q):
    x, y, z, w = qnorm(q)
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def m2q(m):
    t = m[0][0] + m[1][1] + m[2][2]
    if t > 0:
        s = math.sqrt(t + 1) * 2
        return ((m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, s / 4)
    i = max(range(3), key=lambda n: m[n][n])
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(1 + m[i][i] - m[j][j] - m[k][k]) * 2
    q = [0.0, 0.0, 0.0, 0.0]
    q[i], q[j], q[k], q[3] = s / 4, (m[j][i] + m[i][j]) / s, (m[k][i] + m[i][k]) / s, (m[k][j] - m[j][k]) / s
    return tuple(q)


def trs(t, q, s):
    r = q2m(q)
    return [[r[i][0] * s[0], r[i][1] * s[1], r[i][2] * s[2], t[i]] for i in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def decompose(m):
    s = [math.sqrt(sum(m[r][c] ** 2 for r in range(3))) for c in range(3)]
    r = [[m[i][j] / s[j] for j in range(3)] for i in range(3)]
    return (m[0][3], m[1][3], m[2][3]), m2q(r), tuple(s)


class Rig:
    def __init__(self, names, parents, rest):
        self.names, self.parents, self.rest = list(names), list(parents), list(rest)
        self.rest_world = self.world({})

    def world(self, local):
        out = [None] * len(self.names)

        def get(i):
            if out[i] is None:
                m = trs(*local.get(i, self.rest[i]))
                p = self.parents[i]
                out[i] = matmul(get(p), m) if p is not None else m
            return out[i]
        for i in range(len(self.names)):
            get(i)
        return out

    def flip_bones(self):
        from importlib import import_module
        flip_prc = import_module('flip_prc')
        return [flip_prc.FlipBone(n, p, tuple(tuple(w[r][c] for r in range(3)) for c in range(3)))
                for n, p, w in zip(self.names, self.parents, self.rest_world)]


def _mask(label):
    return set() if label == 'knone' else set(label[1:])


def flip_pose(rig, current, entries):
    out = dict(current)

    def apply(dst, src, trans, rot, scale):
        rest_t, rest_q, _ = rig.rest[dst]
        src_t, src_q, _ = rig.rest[src]
        cur_t, cur_q, cur_s = current.get(src, rig.rest[src])
        delta = [-(cur_t[i] - src_t[i]) for i in range(3)]
        delta = [-d if 'xyz'[i] in _mask(trans) else d for i, d in enumerate(delta)]
        dq = qmul(qinv(src_q), cur_q)
        dq = tuple(-c if i < 3 and 'xyz'[i] in _mask(rot) else c for i, c in enumerate(dq))
        own_s = current.get(dst, rig.rest[dst])[2]
        out[dst] = (tuple(rest_t[i] + delta[i] for i in range(3)), qmul(rest_q, qnorm(dq)), cur_s if scale else own_s)

    for a, b, trans, rot, scale in entries:
        apply(a, b, trans, rot, scale)
        if a != b:
            apply(b, a, trans, rot, scale)
    return out


def mirror_error(rig, current, entries):
    """Per listed bone: (position error, rotation error in degrees) against a true mirror."""
    partner = {}
    for a, b, *_ in entries:
        partner[a], partner[b] = b, a
    posed, flipped = rig.world(current), rig.world(flip_pose(rig, current, entries))
    errors = {}
    for bone, other in partner.items():
        fix = matmul(matmul(inverse(rig.rest_world[other]), MX), rig.rest_world[bone])
        target = matmul(matmul(MX, posed[other]), fix)
        got = flipped[bone]
        position = math.sqrt(sum((got[i][3] - target[i][3]) ** 2 for i in range(3)))
        trace = sum(got[r][c] * target[r][c] for r in range(3) for c in range(3))
        angle = math.degrees(math.acos(max(-1.0, min(1.0, (trace - 1) / 2))))
        errors[bone] = (position, angle)
    return errors


def entry_tuples(rig, entries):
    index = {n: i for i, n in enumerate(rig.names)}
    return [(index[e.lhs], index[e.rhs or e.lhs], e.trans, e.rot, e.rhs is not None) for e in entries]
```

- [ ] **Step 2: Write the failing tests**

Create `tests/test_flip_prc_mirror.py`:

```python
"""Animated proof that generated flip.prc masks mirror a rig when facing left.

python -m pytest tests/test_flip_prc_mirror.py
"""
import dataclasses
import importlib.util
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('flip_prc', ROOT / 'source' / 'model' / 'flip_prc.py')
flip_prc = importlib.util.module_from_spec(spec)
sys.modules['flip_prc'] = flip_prc
spec.loader.exec_module(flip_prc)
sys.path.insert(0, str(Path(__file__).parent))
import flip_mirror_sim as sim  # noqa: E402

ONE = (1.0, 1.0, 1.0)


def build_rig():
    """Smash-like rig: Trans root, Hip rotated so its local Z is world X, mirrored limbs,
    a Y-flip prop pair and a tilted centre tail. R sides are built as exact mirrors."""
    names, parents, rest = [], [], []

    def add(name, parent, t, q):
        names.append(name); parents.append(parent); rest.append((t, q, ONE))
        return len(names) - 1

    trans = add('Trans', None, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))
    hip_q = sim.m2q([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    hip = add('Hip', trans, (0.0, 9.0, 0.2), hip_q)
    # On the centre line (no hip-local Z offset) and tilted only about Hip's mirror axis,
    # so it is left/right symmetric with itself.
    add('Tail', hip, (0.5, -0.3, 0.0), sim.q_axis_angle((0.0, 0.0, 1.0), 40))
    left = [('LegL', hip, (-1.0, 0.2, 1.1), sim.q_axis_angle((0.3, 0.2, 1.0), 70)),
            ('KneeL', 'LegL', (0.0, 4.0, 0.3), sim.q_axis_angle((1.0, 0.1, 0.0), -20)),
            ('ArmL', hip, (4.0, 0.5, 2.0), sim.q_axis_angle((0.0, 1.0, 0.4), 55)),
            ('HandL', 'ArmL', (3.0, 0.0, 0.0), sim.q_axis_angle((0.5, 0.5, 0.2), 30)),
            ('TntL', 'HandL', (0.7, 0.1, 0.0), sim.q_axis_angle((0.1, 0.9, 0.3), 25))]
    flips = {'LegL': 'z', 'KneeL': 'z', 'ArmL': 'z', 'HandL': 'z', 'TntL': 'y'}
    for name, parent, t, q in left:
        add(name, names.index(parent) if isinstance(parent, str) else parent, t, q)
    world = sim.Rig(names, parents, rest).rest_world
    for name, _, _, _ in left:
        i = names.index(name)
        k = 'xyz'.index(flips[name])
        s = [[1.0 if (r == c and r != k) else (-1.0 if r == c else 0.0) for c in range(4)] for r in range(4)]
        s[3][3] = 1.0
        target = sim.matmul(sim.matmul(sim.MX, world[i]), s)
        parent = parents[i]
        parent_name = names[parent]
        r_parent = names.index(parent_name[:-1] + 'R') if parent_name.endswith('L') else parent
        local = sim.matmul(sim.inverse(world[r_parent]), target)
        t, q, _ = sim.decompose(local)
        names.append(name[:-1] + 'R'); parents.append(r_parent); rest.append((t, q, ONE))
        world = sim.Rig(names, parents, rest).rest_world
    return sim.Rig(names, parents, rest)


def random_frames(rig, count=12, seed=7):
    rng = random.Random(seed)
    frames = []
    for _ in range(count):
        pose = {}
        for i, (t, q, s) in enumerate(rig.rest):
            axis = (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))
            dq = sim.q_axis_angle(axis, rng.uniform(-45, 45))
            dt = tuple(t[k] + rng.uniform(-0.5, 0.5) for k in range(3))
            pose[i] = (dt, sim.qmul(q, dq), s)
        frames.append(pose)
    return frames


class GeneratedMasksMirror(unittest.TestCase):
    def setUp(self):
        self.rig = build_rig()
        bones = self.rig.flip_bones()
        self.entries, self.warnings = flip_prc.bone_entries(bones, set(self.rig.names), set())

    def worst(self, entries):
        tuples = sim.entry_tuples(self.rig, entries)
        worst_pos = worst_rot = 0.0
        for pose in random_frames(self.rig):
            for pos, rot in sim.mirror_error(self.rig, pose, tuples).values():
                worst_pos, worst_rot = max(worst_pos, pos), max(worst_rot, rot)
        return worst_pos, worst_rot

    def test_rig_is_classified_as_expected(self):
        by_lhs = {e.lhs: e for e in self.entries}
        self.assertEqual((by_lhs['Hip'].trans, by_lhs['Hip'].rot), ('kyz', 'kxy'))
        self.assertEqual((by_lhs['LegL'].rhs, by_lhs['LegL'].rot), ('LegR', 'kxy'))
        self.assertEqual(by_lhs['TntL'].rot, 'kxz')
        self.assertEqual(self.warnings, [])

    def test_every_generated_bone_lands_on_the_true_mirror(self):
        pos, rot = self.worst(self.entries)
        self.assertLess(pos, 1e-4)
        self.assertLess(rot, 1e-3)

    def test_trans_from_the_bone_itself_is_caught(self):
        wrong = [dataclasses.replace(e, trans=e.rot) for e in self.entries]
        pos, _ = self.worst(wrong)
        self.assertGreater(pos, 1e-2)
```

- [ ] **Step 3: Run the tests**

Run: `python -m pytest tests/test_flip_prc_mirror.py -v`

Expected: all three pass, because Tasks 1–2 already implement the rule.

If `test_every_generated_bone_lands_on_the_true_mirror` fails, print
`sim.mirror_error` per bone name. First check `build_rig`: an R bone's rest
must equal `MX · world(L) · S`. Only change `flip_prc.py` if the rig is right
and the generator is not. `test_trans_from_the_bone_itself_is_caught` must
fail if `pair_masks` is changed to take trans from the bone's own axis;
confirm that once by temporarily editing `pair_masks`, then revert.

- [ ] **Step 4: Commit**

```bash
git add tests/flip_mirror_sim.py tests/test_flip_prc_mirror.py
git commit -m "Prove generated flip.prc masks mirror an animated rig"
```

---

### Task 5: flip.prc writer

**Files:**
- Modify: `source/model/export_model.py`
  - Import `flip_prc` and `batch_add_hash_labels` near line 26.
  - Add the writer functions after `make_update_prc`, around line 1673.
- Test: `tests/test_flip_prc_export_blender.py`

**Interfaces:**
- Consumes: `flip_prc.bone_entries`, `mesh_pairs`, `material_pairs`,
  `KNOWN_LISTS` and the list constants (Tasks 1–3)
- Produces:
  - `make_flip_prc(vanilla_flip_prc: str, bones: list[FlipBone], new_bone_names: set[str], mesh_names: list[str], material_labels: list[str]) -> tuple[pyprc.param | None, list[str]]`.
    It raises `ValueError` for a file with no known flip.prc list.
  - `flip_bones_from_skel(skel: SkelData) -> list[FlipBone]`

- [ ] **Step 1: Write the failing Blender test**

Create `tests/test_flip_prc_export_blender.py`:

```python
"""Run in factory background Blender with --python-exit-code 1.

python tests/run_blender_test.py --blender <blender.exe> tests/test_flip_prc_export_blender.py
"""
from pathlib import Path
import importlib
import tempfile

import numpy as np

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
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

print('flip.prc writer OK')
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" tests/test_flip_prc_export_blender.py`

Expected: non-zero exit with `AttributeError: module ... has no attribute 'make_flip_prc'`.

- [ ] **Step 3: Write the implementation**

In `source/model/export_model.py`, change the import at line 26 to:

```python
from ..param_labels import add_hash_label, batch_add_hash_labels
from . import flip_prc
```

Add after `make_update_prc` (after line 1673):

```python
# pyprc param type ids.
_PRC_HASH, _PRC_LIST, _PRC_STRUCT = 9, 11, 12
_FLIP_NAME_FIELDS = ('name', 'lhs_name', 'rhs_name')


def _flip_struct(fields: list[tuple[str, str | bool]], labels: list[str]):
    items = []
    for key, value in fields:
        if isinstance(value, bool):
            items.append((pyprc.hash(key), pyprc.param.bool(value)))
        else:
            labels.append(value)
            items.append((pyprc.hash(key), pyprc.param.hash(pyprc.hash(value))))
    return pyprc.param.struct(items)


def flip_bones_from_skel(skel: ssbh_data_py.skel_data.SkelData) -> list[flip_prc.FlipBone]:
    """Rest world axes per bone. SkelData matrices keep translation in the last row,
    so row i holds local axis i in Smash world space."""
    out = []
    for bone in skel.bones:
        m = skel.calculate_world_transform(bone)
        axes = tuple(tuple(float(m[i][k]) for k in range(3)) for i in range(3))
        out.append(flip_prc.FlipBone(bone.name, bone.parent_index, axes))
    return out


def make_flip_prc(vanilla_flip_prc: str, bones: list[flip_prc.FlipBone], new_bone_names: set[str],
                  mesh_names: list[str], material_labels: list[str]):
    """The vanilla flip.prc plus entries for what the model adds, or None if nothing is new."""
    root = pyprc.param(vanilla_flip_prc)
    lists = {key.value: value for key, value in list(root)}
    if not any(key in lists for key in flip_prc.KNOWN_LISTS):
        raise ValueError(f'"{vanilla_flip_prc}" does not look like a flip.prc (none of its lists were found)')

    name_fields = {pyprc.hash(name).value for name in _FLIP_NAME_FIELDS}
    listed: set[int] = set()
    for value in lists.values():
        if value.type != _PRC_LIST:
            continue
        for item in list(value):
            if item.type != _PRC_STRUCT:
                continue
            for field, field_value in list(item):
                if field.value in name_fields and field_value.type == _PRC_HASH:
                    listed.add(field_value.value.value)

    bone_entries, warnings = flip_prc.bone_entries(bones, new_bone_names, listed)
    meshes, mesh_warnings = flip_prc.mesh_pairs(mesh_names, listed)
    materials, material_warnings = flip_prc.material_pairs(material_labels, listed)
    warnings = warnings + mesh_warnings + material_warnings

    labels: list[str] = []
    additions: dict[int, list] = {}
    for entry in bone_entries:
        if entry.list_key == flip_prc.PAIR_BONES:
            fields = [('trans', entry.trans), ('rot', entry.rot), ('lhs_name', entry.lhs.lower()),
                      ('rhs_name', entry.rhs.lower()), ('scale', True)]
        else:
            fields = [('name', entry.lhs.lower()), ('trans', entry.trans), ('rot', entry.rot)]
        additions.setdefault(entry.list_key, []).append(_flip_struct(fields, labels))
    for lhs, rhs in meshes:
        additions.setdefault(flip_prc.MESHES, []).append(
            _flip_struct([('lhs_name', lhs), ('rhs_name', rhs)], labels))
    for lhs, rhs in materials:
        additions.setdefault(flip_prc.PAIR_MATERIALS, []).append(
            _flip_struct([('lhs_name', lhs.lower()), ('rhs_name', rhs.lower())], labels))
    if not additions:
        return None, warnings

    root_fields = list(root)
    new_lists = False
    for key, structs in additions.items():
        existing = lists.get(key)
        if existing is not None and existing.type == _PRC_LIST:
            existing.set_list(list(existing) + structs)
        else:
            root_fields.append((pyprc.hash(key), pyprc.param.list(structs)))
            new_lists = True
    if new_lists:
        root.set_struct(root_fields)
    batch_add_hash_labels(sorted(set(labels)))
    return root, warnings
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" tests/test_flip_prc_export_blender.py`

Expected: exit 0 and `flip.prc writer OK`. The static constructors
`pyprc.param.struct`, `hash`, `bool` and `list` were already confirmed to
work while this plan was written.

- [ ] **Step 5: Commit**

```bash
git add source/model/export_model.py tests/test_flip_prc_export_blender.py
git commit -m "Write flip.prc from the vanilla file plus generated entries"
```

---

### Task 6: Picker, panel, export wiring, changelog

**Files:**
- Modify: `source/blender_property_extensions.py:312-316`
- Modify: `source/model/export_model.py`, in these places:
  - panel `draw`, lines 105-116
  - `vanilla_reference_sibling`, line 124
  - the selector operators, lines 138-191
  - `export_model`, lines 595-607
  - `model_export_arma_update`, line 379
- Modify: `source/new_classes_to_register.py:27`
- Modify: `CHANGELOG.md`
- Test: `tests/test_flip_prc_export_blender.py`

**Interfaces:**
- Consumes: `make_flip_prc`, `flip_bones_from_skel` (Task 5) and
  `flip_prc.new_bone_names` (Task 2)
- Produces:
  - `SubSceneProperties.vanilla_flip_prc: StringProperty`
  - operator `sub.vanilla_flip_prc_selector`
  - `flip_prc_sibling(filepath: str) -> str`
  - `write_flip_prc(operator, context, folder: Path, ssbh_skel_data, arma) -> None`

- [ ] **Step 1: Extend the failing Blender test**

Append to `tests/test_flip_prc_export_blender.py`, before the final `print`:

```python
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
```

Also add `from types import SimpleNamespace` to the imports at the top.

- [ ] **Step 2: Run the test to verify it fails**

Run: `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" tests/test_flip_prc_export_blender.py`

Expected: failure at `assert hasattr(ssp, 'vanilla_flip_prc')`.

- [ ] **Step 3: Add the property**

In `source/blender_property_extensions.py`, after `vanilla_update_prc` (line 316):

```python
    vanilla_flip_prc: StringProperty(
        name='Vanilla flip.prc file path',
        description='The path to the vanilla flip.prc file the exported flip.prc extends',
        default='',
    )
```

- [ ] **Step 4: Add the sibling helper and selector**

In `source/model/export_model.py`, after `vanilla_reference_sibling` (line 135):

```python
def flip_prc_sibling(filepath: str) -> str:
    """flip.prc lives beside update.prc in motion/body/cXX."""
    path = Path(bpy.path.abspath(filepath))
    if path.parent.parent.name.lower() == 'body' and path.parent.parent.parent.name.lower() == 'motion':
        return str(path.with_name('flip.prc'))
    update = vanilla_reference_sibling(filepath, 'prc')
    return str(Path(update).with_name('flip.prc')) if update else ''
```

After `SUB_OP_vanilla_update_prc_selector`, add:

```python
class SUB_OP_vanilla_flip_prc_selector(Operator, ImportHelper):
    bl_idname = 'sub.vanilla_flip_prc_selector'
    bl_label = 'Vanilla flip.prc Selector'
    bl_description = 'Choose the vanilla flip.prc that the exported flip.prc extends'

    filter_glob: StringProperty(
        default='*.prc',
        options={'HIDDEN'}
    )
    def invoke(self, context, event):
        ssp = context.scene.sub_scene_properties
        start = ssp.vanilla_update_prc or ssp.vanilla_nusktb
        self.filepath = ssp.vanilla_flip_prc or (flip_prc_sibling(start) if start else '')
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        context.scene.sub_scene_properties.vanilla_flip_prc = self.filepath
        return {'FINISHED'}
```

In both `SUB_OP_vanilla_update_prc_selector.execute` and
`SUB_OP_vanilla_nusktb_selector.execute`, add this before `return {'FINISHED'}`:

```python
        flip = flip_prc_sibling(self.filepath)
        if flip and os.path.isfile(flip):
            ssp.vanilla_flip_prc = flip
```

In `model_export_arma_update`, add `ssp.vanilla_flip_prc = ''`.

In `source/new_classes_to_register.py`, after line 27, add:

```python
    source.model.export_model.SUB_OP_vanilla_flip_prc_selector,
```

- [ ] **Step 5: Add the panel section**

In `SUB_PT_export_model.draw`, add this immediately before
`layout.row().label(text='Selected reference .nusktb: ' + ssp.vanilla_nusktb)`
(line 115):

```python
        layout.row().label(text='flip.prc makes custom bones, FLIP meshes and L/R materials mirror when facing left.')
        layout.row().label(text='The new "flip.prc" goes in the motion folder, next to update.prc.')
        if '' == ssp.vanilla_flip_prc:
            layout.row().label(text='Select the vanilla "flip.prc" to generate a new one.')
            layout.row().operator('sub.vanilla_flip_prc_selector', icon='FILE', text='Select Vanilla flip.prc')
        else:
            layout.row().label(text=f'Selected reference flip.prc: {ssp.vanilla_flip_prc}')
            layout.row().operator('sub.vanilla_flip_prc_selector', icon='FILE', text='Re-Select Vanilla flip.prc')
```

- [ ] **Step 6: Add `write_flip_prc` and wire it into export**

Add after `make_flip_prc`:

```python
def write_flip_prc(operator, context, folder: Path, ssbh_skel_data, arma) -> None:
    ssp: SubSceneProperties = context.scene.sub_scene_properties
    if not ssp.vanilla_flip_prc:
        return
    vanilla_names = None
    if ssp.vanilla_nusktb and os.path.isfile(ssp.vanilla_nusktb):
        try:
            vanilla_names = {bone.name for bone in ssbh_data_py.skel_data.read_skel(ssp.vanilla_nusktb).bones}
        except Exception:
            vanilla_names = None
    from ..extras.anim_flip import is_standard_smash_bone
    new_names = flip_prc.new_bone_names([bone.name for bone in ssbh_skel_data.bones], vanilla_names,
                                        is_standard_smash_bone)
    meshes = [child for child in arma.children if child.type == 'MESH']
    mesh_names = [trim_name(mesh.name) for mesh in meshes]
    material_labels = [trim_name(mesh.material_slots[0].material.name) for mesh in meshes
                       if mesh.material_slots and mesh.material_slots[0].material]
    try:
        prc, warnings = make_flip_prc(ssp.vanilla_flip_prc, flip_bones_from_skel(ssbh_skel_data), new_names,
                                      mesh_names, material_labels)
    except Exception as e:
        operator.report({'ERROR'}, f'Failed to make flip.prc from "{ssp.vanilla_flip_prc}", Error="{e}"')
        return
    for warning in warnings:
        operator.report({'WARNING'}, f'flip.prc: {warning}')
    if prc is None:
        operator.report({'INFO'}, 'flip.prc: nothing new to add, the vanilla flip.prc already covers this model')
        return
    path = str(folder.joinpath('flip.prc'))
    try:
        prc.save(path)
    except Exception as e:
        operator.report({'ERROR'}, f'Failed to save flip.prc, Error="{e}" ; Traceback=\n{traceback.format_exc()}')
```

In `export_model`, inside `if include_nusktb:` right after the update.prc
save block (after line 607):

```python
        if ssbh_skel_data is not None:
            write_flip_prc(operator, context, folder, ssbh_skel_data, arma)
```

- [ ] **Step 7: Add the changelog entry**

In `CHANGELOG.md`, add a line under `## Unreleased`:

```markdown
- Model export can now write a flip.prc: select the vanilla flip.prc (next to update.prc) and custom bones, FLIP meshes and left/right materials are added with the right flip axes, so the fighter mirrors properly when facing left
```

- [ ] **Step 8: Run the tests to verify they pass**

Run:

- `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" tests/test_flip_prc_export_blender.py`
- `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" tests/test_addon_registration_blender.py`
- `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" tests/test_export_scope_custom_mirror_blender.py`
- `python -m pytest tests/test_flip_prc.py tests/test_flip_prc_mirror.py tests/test_changelog.py -v`

Expected: all exit 0, pass.

- [ ] **Step 9: Commit**

```bash
git add source/blender_property_extensions.py source/model/export_model.py source/new_classes_to_register.py tests/test_flip_prc_export_blender.py CHANGELOG.md
git commit -m "Add vanilla flip.prc picker and write flip.prc on model export"
```

---

### Task 7: Optional real-rig corpus check

This reruns the research check on real rigs. For every bone entry except the
core body bones (Trans, Rot, Throw), it swaps the authored masks for the
generated ones and checks that the simulated mirror error is no worse than
the authored file's. Rigs that aren't on disk are skipped.

**Files:**
- Create: `tests/check_flip_prc_corpus_blender.py`

**Interfaces:**
- Consumes: `tests/flip_mirror_sim.py` (`Rig`, `decompose`, `mirror_error`)
  and `flip_prc.pair_masks` (Task 1)

- [ ] **Step 1: Write the check**

Create `tests/check_flip_prc_corpus_blender.py`:

```python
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

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
export = importlib.import_module(MODULE + '.source.model.export_model')
flip_prc = importlib.import_module(MODULE + '.source.model.flip_prc')
sys.modules['flip_prc'] = flip_prc
sys.path.insert(0, str(Path(__file__).parent))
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


def load_rig(skel_path):
    skel = ssbh.skel_data.read_skel(skel_path)
    rest = []
    for bone in skel.bones:
        m = [[float(bone.transform[c][r]) for c in range(4)] for r in range(4)]  # to column vectors
        rest.append(sim.decompose(m))
    return sim.Rig([b.name for b in skel.bones], [b.parent_index for b in skel.bones], rest)


def authored_entries(rig, prc_path):
    by_hash = {flip_prc.hash40(n.lower()): i for i, n in enumerate(rig.names)}
    field = lambda s: {str(k): v for k, v in list(s)}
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
            label = lambda k: str(f[k].value)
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
```

- [ ] **Step 2: Run it**

Run: `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" tests/check_flip_prc_corpus_blender.py`

Expected: exit 0 and `flip.prc corpus OK (N rigs)`, with N = 6 on this
machine. The generated error is at or below the authored error on every rig;
Isabelle (murabito) should drop noticeably.

If a rig fails, compare per-bone errors before touching `flip_prc.py`. The
research run found the rule never worse than the authored file, so a failure
most likely means the SkelData matrix transposition in `load_rig` or the anim
node matching is wrong.

- [ ] **Step 3: Commit**

```bash
git add tests/check_flip_prc_corpus_blender.py
git commit -m "Add real-rig flip.prc corpus check"
```

---

### Task 8: Full verification

- [ ] **Step 1: Run the full pure test set**

Run: `python -m pytest tests/test_flip_prc.py tests/test_flip_prc_mirror.py tests/test_drop_plan.py tests/test_changelog.py tests/test_panel_help.py tests/test_motion_list.py -v`

Expected: all pass.

- [ ] **Step 2: Run the Blender tests touched by this change**

Run each with the Blender 5.2 runner command:
- `tests/test_flip_prc_export_blender.py`
- `tests/test_addon_registration_blender.py`
- `tests/test_export_scope_custom_mirror_blender.py`
- `tests/test_doctor_anim_scope_blender.py`

Expected: all exit 0. The Doctor already watches `vanilla_flip_prc`, and the
property now exists.

- [ ] **Step 3: Manual check (report to the user; do not claim in-game behaviour)**

Export a model that has a custom `TntL`/`TntR` pair and a `forkFLIP` mesh,
with a vanilla flip.prc selected. Open the output in prc-editor-rust's flip
preview: the new entries should appear under pair_bones, meshes and
pair_materials, and the model should look mirrored when facing left.
In-game confirmation is left to the user.
