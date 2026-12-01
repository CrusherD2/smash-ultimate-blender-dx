# Automatic flip.prc generation on model export

## Goal

When a model is exported, also write a `flip.prc` that makes the fighter's
custom bones, FLIP meshes and L/R materials mirror correctly when the fighter
faces left. It works like the existing `update.prc` support: the user picks
the base character's vanilla `flip.prc`, and export writes an extended copy.

Success means a modder adds custom bones, meshes or materials in Blender,
exports, drops the new `flip.prc` into `fighter/<char>/motion/body/cXX/`, and
the fighter looks like a true mirror image when facing left, with no hand
editing in a PRC editor.

## Background: how flip.prc works (verified)

The research was done against 15 real rigs, each with its matching
`model.nusktb`, and each rig's own `.nuanmb` animations:

- **Vanilla:** Pac-Man c40.
- **ult-s mods:** DK, Sephiroth, Falco, Isabelle, Pac-Man, Pikmin.
- **Custom mods:** Shy Guy (clone engine and Pac-Man slot), Paragoomba,
  Sandbag, Senator Armstrong, Amy (Corrin and Samus slots), Sceptile.

### File layout

The root struct holds lists keyed by these hashes. The keys must be written
as raw hashes. The bundled `ParamLabels.csv` labels some of them differently,
and hashing the English words does not reproduce the key.

| Key | Name used here | Entry shape |
|---|---|---|
| `0x108FF84C30` | base_bones | `{name, trans, rot}` |
| `0x10F97B6E1D` | flip_bones (CSV: mirrored_bones) | `{trans, rot, lhs_name, rhs_name, scale}` |
| `0x0C44DE13DA` | single_bones | `{name, trans, rot}` |
| `0x0A0428228F` | pair_bones | `{trans, rot, lhs_name, rhs_name, scale}` |
| `0x1133BC6DD8` | meshes (CSV: vis_meshes) | `{lhs_name, rhs_name}` |
| `0x0ECE05AB2C` | pair_materials | `{lhs_name, rhs_name}` |
| `0x172DA065A9` | mirror_bones | pair struct; only ever HaveL/HaveR |

- **`trans` and `rot` values:** hashes of `knone`, `kx`, `ky`, `kz`, `kxy`,
  `kxz`, `kyz` or `kxyz`.
- **Names:** stored as `hash40(lowercase name)`.
- **Mesh names:** the lowercase part before `_VIS`, so
  `forkFLIP_VIS_O_OBJShape` becomes `forkflip`.

### What the engine does facing left

This follows the prc-editor's flip preview model. With vanilla masks, the
simulator mirrors core body bones to within 0.001°.

- **Only listed bones are affected.** Their animation is taken from the
  partner bone (themselves, for singles), relative to rest.
- **Translation:** every delta axis is negated, then the axes named in the
  `trans` mask are negated again. The net effect negates only the axes *not*
  in the mask.
- **Rotation:** the rest-relative quaternion's x/y/z components named in the
  `rot` mask are negated.

Together these amount to a reflection across the plane whose normal is the
one axis a two-letter mask leaves out.

### The mask rule

For a bone pair (L, R), or a single bone paired with itself:

- **Mirror axis of the pair:** the local axis of L that the character's
  left/right mirror (Smash-space world X) reverses onto R. It is computed
  from rest world matrices as `Q = R_L^T · diag(-1,1,1) · R_R`. `Q` is
  diagonal with exactly one `-1`, and that entry's axis is the mirror axis.
- **`rot` mask:** the two axes other than the pair's own mirror axis.
- **`trans` mask:** the two axes other than the parent pair's mirror axis,
  because translation lives in parent space. A parentless bone uses X, which
  gives `kyz`.

### Validation

The validation ran 30 animations per rig, about 170 frames each, and compared
each bone against a perfect mirror.

- **Match with authored files:** the rule matched or beat the hand-authored
  file on every rig.
- **Fixes the rule would make:**
  - Isabelle's FingerR52T went from 65° error to 0.05°.
  - DK's S_Hair1 went from 1.8% position error to 0%.
  - Pac-Man's HammerHandle went from 1.1% to 0.64%.
- **Hip and Have are explained by the rule:**
  - Hip: trans `kyz` / rot `kxy`.
  - Have: trans `kxy` (supplied through the `0x172DA065A9` list) / rot `kyz`.
- **Taking the trans mask from the bone's own axis fails:** it gave 5–27%
  position error.
- **Bones with no exact mask:** some single bones aren't symmetric at rest,
  such as an off-centre hair strand. `Q` is not diagonal for these, so no
  mask mirrors them exactly.

## Scope

### In scope

- A vanilla flip.prc picker in the model export panel.
- On export, appending generated entries for new bones, meshes and materials
  to the vanilla file, and writing `flip.prc`.
- Warnings in the export report for bones that can't be mirrored exactly and
  for FLIP meshes that couldn't be paired.

### Out of scope

- Rewriting or "fixing" existing vanilla entries.
- Generating a flip.prc without a vanilla one.
- Editing flip.prc inside Blender.
- Changing the addon's Mirror Animation feature.

## Design

### 1. UI and properties

- **New property:** `SubSceneProperties.vanilla_flip_prc`, a `StringProperty`
  that sits next to `vanilla_update_prc`.
- **New picker:** operator `sub.vanilla_flip_prc_selector`, filter `*.prc`.
  - It starts in the folder of the selected vanilla update.prc when there is
    one, because both files live in `motion/body/cXX`.
  - Selecting a vanilla update.prc also fills `vanilla_flip_prc` if a
    sibling `flip.prc` exists, and selecting the flip.prc does the reverse.
    This follows the existing `vanilla_reference_sibling` pattern.
- **Export panel:** below the update.prc block, show the selected flip.prc
  and a note that it goes in the motion folder, e.g.
  `fighter/<char>/motion/body/cXX/flip.prc`. If none is selected, show a
  button to select one.
- **Reset:** clear `vanilla_flip_prc` wherever the vanilla references are
  cleared today.

### 2. Generator module: `source/model/flip_prc.py`

This is Blender-free and pyprc-free. It works on plain data:

```python
@dataclass
class FlipBone:            # one exported bone, Smash space
    name: str
    parent: int | None
    world: Matrix4         # rest world transform (4x4, row-major)

@dataclass
class BoneEntry:
    list_key: int          # PAIR_BONES / SINGLE_BONES
    lhs: str
    rhs: str | None
    trans: str             # 'kxy', ...
    rot: str
    exact: bool            # False if the rest pose isn't symmetric

def mirror_axis(a: FlipBone, b: FlipBone) -> tuple[str, bool]
def bone_entries(bones, new_names, already_listed) -> list[BoneEntry]
def mesh_pairs(mesh_names, already_listed) -> list[tuple[str, str]]
def material_pairs(material_labels, already_listed) -> list[tuple[str, str]]
```

**Choosing new bones:**

- A bone is new if it is exported and its name is not in the vanilla
  .nusktb (compared case-insensitively).
- If no vanilla .nusktb is selected, a bone is new if it is not
  `is_standard_smash_bone`.
- These are always skipped:
  - Bones whose hash already appears in any vanilla flip.prc list.
  - `H_` helper bones, because the game drives them.
  - `BL_` control bones, which are never exported.
- `S_` swing bones are included, as vanilla does.

**Pairing bones:**

- Pairs are found with `anim_flip.create_mirror_map`: L/R suffixes with
  digits, `Left`/`Right`, and `l`/`r` differences.
- In addition, `X` ↔ `XFLIP` (case-insensitive suffix) is recognised,
  e.g. `Tnt` ↔ `TntFLIP`.
- A pair is emitted when at least one side is new and neither side is
  already listed in vanilla. If the counterpart is already listed, or is
  missing, the new bone becomes a single entry and a warning is reported.

**Lists and entry fields:**

- Pairs go in `pair_bones` with `scale=True`.
- Singles go in `single_bones` as `{name, trans, rot}`.
- `lhs` is the L / non-FLIP side.

**Masks:**

- Masks come from the rule above, using the rest world matrices of the
  exported skeleton, i.e. the SkelData built during export in Smash space.
- When `Q` isn't a clean single-flip diagonal (off-diagonal mass above 0.15,
  or the number of `-1` entries isn't one):
  - The mirror axis is the one with the smallest diagonal value.
  - The entry is marked `exact=False` and reported as a warning.

**Meshes:**

- The key is the lowercase name before `_vis`, for mesh names containing
  `_VIS`.
- `k` pairs with `kflip` when a `FLIP` suffix sits at the end of the key or
  directly before `_VIS`. `FLIP` in the middle of a name, such as
  `Amy_Brow4FLIPLid`, is also handled: the pair is found by removing `flip`
  and matching the remaining key.
- L/R-named keys also pair, e.g. `flagr_x` ↔ `flagl_x`.
- The order is normal first, FLIP second. For L/R pairs, L is first.
- Keys already listed in vanilla are skipped.
- A FLIP-named key with no partner produces a warning.

**Materials:**

- Material labels pair by L/R swap using the same suffix rules, e.g.
  `EyeL` ↔ `EyeR`, `eyel1` ↔ `eyer1`, `EyeL2` ↔ `EyeR2`.
- L is first. Labels already listed are skipped.

### 3. PRC writing: `make_flip_prc` in `export_model.py`

1. Read the vanilla file with `pyprc.param(ssp.vanilla_flip_prc)`.
2. Collect every hash already referenced by any list, from `name`,
   `lhs_name` and `rhs_name`.
3. Build the new entries using the generator. Append each one to its list,
   found by raw hash key. If the list is missing, create it.
4. Build each new entry by cloning a vanilla entry from the same list as a
   template, so field order and types match, then setting its fields. If the
   list is empty, use a struct built with the field order shown in the table.
5. Register labels for new names with `add_hash_label`, as update.prc does.
   Values are written as `hash40(lowercase)`.
6. If nothing was appended, return `None`: no file is written, and an INFO
   line reports that vanilla flip.prc is sufficient.

**Where it's called:**

- It runs from `export_model` after the skeleton is built, because it needs
  the SkelData, the exported mesh names and the material labels.
- The result is saved as `flip.prc` next to `update.prc`, reusing the same
  error-reporting pattern.
- Warnings are reported through `operator.report({'WARNING'}, ...)` with the
  affected bone and mesh names.

### 4. Error handling

- **Vanilla file isn't a flip.prc:** the vanilla file is missing, unreadable,
  or has none of the known list keys. The ERROR report is "Selected flip.prc
  doesn't look like a flip.prc", and export continues without it.
- **Hash with no label:** comparisons are done on hash values, never on label
  strings, so unlabelled vanilla entries still count as "already listed".
- **Export without a skeleton:** if export runs without .nusktb, no flip.prc
  is generated, because the masks need the skeleton.

## Testing

- **Unit tests** in `tests/model/test_flip_prc.py`, which need no Blender and run
  on synthetic skeletons:
  - Mirror-axis detection for Z-flip, X-flip and Y-flip pairs.
  - Parent-space trans masks (e.g. a Hip-like bone under a Trans-like bone
    gets trans `kyz` / rot `kxy`).
  - Parentless bones.
  - Skewed singles are marked `exact=False`.
  - Name pairing for bones (L/R, digits, FLIP), meshes (suffix FLIP,
    mid-name FLIP, L/R) and materials.
  - Already-listed filtering.
- **Mirror-simulation test:** port the research simulator into a test helper.
  - Build a small asymmetric-pose rig, generate entries, animate a few
    frames, and assert every generated bone's flipped world pose matches the
    true mirror within 1e-4.
  - Also assert that the `trans`-from-self variant fails, so the test is
    known to be able to catch the error.
- **Blender round-trip test**
  (`tests/model/test_flip_prc_export_blender.py`):
  - Use an armature with a custom pair (`TntL`/`TntR`), a single, a FLIP
    mesh pair and an L/R material pair.
  - Export with a small vanilla flip.prc fixture, read the result back with
    pyprc, and assert that the vanilla entries are unchanged, the new entries
    are present with the expected masks, and list keys are raw hashes.
- **Optional corpus test:**
  - For the local rigs listed above, strip the entries for bones that aren't
    in vanilla, regenerate them, and assert the simulated mirror error is no
    worse than the authored file's.
  - Skipped when the folders are absent, like
    `benchmark_native_corpus_blender.py`.

## Risks

- The simulator follows the prc-editor's preview model, not the game
  itself. The strong agreement with vanilla (0.001°) suggests it is right,
  but a final in-game check on one custom rig is still worthwhile.
- Mesh pair order may matter in game. Normal-then-FLIP is the majority
  pattern in vanilla and mod files.
