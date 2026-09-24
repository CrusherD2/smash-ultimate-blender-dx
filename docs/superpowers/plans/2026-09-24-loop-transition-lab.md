# Loop & Transition Lab Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A sidebar "Loop & Transition Lab" that scores loop seams (bone pose/velocity heatmap, visibility/material jumps), fixes them (reconcile endpoints, match tangents), and previews repeated cycles and A → B transitions.

**Architecture:** A new `source/anim/loop_lab/` package. Two pure-Python modules (`analysis.py`, `timeline.py`) hold all math and are unit tested with pytest. Four bpy modules build on them: `sampling.py` (action → samples), `fixes.py` (edit keys), `preview.py` (temporary baked preview actions with exact state restore), `heatmap.py` (GPU bone lines). `ui.py` owns properties, operators and the panel.

**Tech Stack:** Blender 4.4–5.2 Python API (`bpy`, `mathutils`, `gpu`), pytest for pure modules, headless and windowed Blender test scripts.

**Spec:** `docs/superpowers/specs/2026-09-24-loop-transition-lab-design.md`

## Global Constraints

- Supported Blender: 4.4, 4.5, 5.0, 5.1, 5.2 (`bl_info['blender'] = (4, 4, 0)`). Every Blender test must pass on 4.4 and 5.2 at minimum.
- Work happens in a git worktree with **no new branch**: `git worktree add --detach ../smash-ultimate-blender-looplab animation-workflow`. Commit there; at the end, fast-forward `animation-workflow` from the main checkout with `git merge --ff-only <final sha>` and then `git worktree remove ../smash-ultimate-blender-looplab`.
- Commit messages: plain imperative subject, **no `Co-Authored-By` trailer**.
- `analysis.py` and `timeline.py` must not import `bpy`, `mathutils`, or anything relative, so pytest can load them by file path.
- The spec's "frame 0 / frame N" means the action's first and last frame: always use `action.frame_range`, never literal 0.
- Bone and SAP actions pair by name: `f"{arma.name} {action.name} SAP Data"` (the importer's convention and what the SAP auto-sync handler looks for).
- Preview actions are named `LoopLab_Preview` and `f"{arma.name} LoopLab_Preview SAP Data"`. Preview scene markers are prefixed `LoopLab: `.
- Blender test runner on this machine: `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 4.4/blender.exe" <test>` (and `Blender 5.2`). Without `PYTHONIOENCODING` the runner crashes printing emoji and reports a false failure.
- Known pre-existing failure, not ours: `test_component_driver_constraints_blender.py`.

## Review Focus

1. **Action not starting at frame 0/1** (e.g. keys 10..30): analysis, reconcile and preview must use the action's own range. Pinned in Task 4 (reconcile on a start-10 fixture).
2. **Bones in Euler rotation mode**: reconcile must correct `rotation_euler` per channel and preview must write Euler back in the bone's own mode. Pinned in Task 4 (`Tail` bone) and Task 5 (preview reads `Tail` Euler).
3. **Bones with no keys** (driven by constraints/IK rig): reconcile must skip and report them, not crash. Pinned in Task 4 (`Idle` bone).
4. **Armature with no SAP action / no visibility entries**: sampling returns empty `vis`/`mat`, analysis and preview still work. Pinned in Task 3 and Task 5.
5. **Preview left active when the armature is deleted or the file is reopened**: exit must not raise, must remove preview actions and markers, and restore the scene range. Pinned in Task 5.

---

## File Structure

| File | Status | Responsibility |
|---|---|---|
| `source/anim/loop_lab/__init__.py` | Create | Package docstring only |
| `source/anim/loop_lab/analysis.py` | Create | Pure seam math, data classes, verdict, heat colors |
| `source/anim/loop_lab/timeline.py` | Create | Pure preview frame plans, blend weights, reconcile weights, presets |
| `source/anim/loop_lab/sampling.py` | Create | Evaluate action (+ SAP action) into `ActionSamples`; action fingerprint |
| `source/anim/loop_lab/fixes.py` | Create | Reconcile endpoints, match visibility, match tangents |
| `source/anim/loop_lab/preview.py` | Create | Preview state PropertyGroup, enter/exit, bake cycles/transition |
| `source/anim/loop_lab/heatmap.py` | Create | Viewport draw handler for bone heat lines |
| `source/anim/loop_lab/ui.py` | Create | Scene settings, operators, panel, register/unregister |
| `source/anim/fcurve_bulk.py` | Modify | Add `PoseKeyWriter.mark_quaternion(path)` |
| `source/panel_order.py` | Modify | Add panel to `PANEL_META` |
| `__init__.py` | Modify | Register/unregister `loop_lab.ui` |
| `CHANGELOG.md` | Modify | Unreleased entry |
| `tests/test_loop_lab_analysis.py` | Create | pytest for analysis |
| `tests/test_loop_lab_timeline.py` | Create | pytest for timeline |
| `tests/loop_lab_fixture.py` | Create | Blender fixture: broken-loop armature |
| `tests/test_loop_lab_sampling_blender.py` | Create | Sampling tests |
| `tests/test_loop_lab_fixes_blender.py` | Create | Fix tests |
| `tests/test_loop_lab_preview_blender.py` | Create | Preview tests |
| `tests/test_loop_lab_heatmap_blender.py` | Create | Windowed heatmap test |
| `tests/test_loop_lab_ui_blender.py` | Create | Operator end-to-end tests |

---

### Task 0: Worktree

- [ ] **Step 1: Create the detached worktree**

From the main checkout:

```bash
git worktree add --detach ../smash-ultimate-blender-looplab animation-workflow
```

All later paths are relative to `../smash-ultimate-blender-looplab`.

- [ ] **Step 2: Baseline**

Run: `python -m pytest -q tests/test_changelog.py`
Expected: 11 passed.

---

### Task 1: Seam analysis (pure)

**Files:**
- Create: `source/anim/loop_lab/__init__.py`
- Create: `source/anim/loop_lab/analysis.py`
- Test: `tests/test_loop_lab_analysis.py`

**Interfaces:**
- Produces:
  - `BoneSample(loc: tuple[3], rot: tuple[4] (w,x,y,z), scale: tuple[3])` (frozen dataclass)
  - `ActionSamples(frames: list[int], bones: dict[str, list[BoneSample]], bone_lengths: dict[str, float], basis: dict[str, list[BoneSample]] = {}, vis: dict[str, list[bool]] = {}, mat: dict[tuple[str, int], list[float]] = {})`
  - `Thresholds(rot_deg=5.0, loc_ratio=0.05, scale=0.05, vel_deg=3.0, vel_loc_ratio=0.03, minor=0.25, mat_ratio=0.1)`
  - `BoneResult(name, rot_deg, loc, scale, vel_deg, vel_loc_ratio, score)`
  - `LoopReport(verdict: str in {'GOOD','MINOR','VISIBLE','TOO_SHORT'}, bones: list[BoneResult] sorted by score desc, vis_jumps: list[str], mat_jumps: list[tuple[tuple[str,int], float]])` with `score_of(name) -> float`
  - `analyze(samples, thresholds=Thresholds()) -> LoopReport`
  - `is_loop_name(name: str) -> bool`
  - `heat_color(score: float) -> tuple[float, float, float, float]`
  - `quat_angle_deg(a, b) -> float`, `quat_mul(a, b)`, `quat_conj(q)`

- [ ] **Step 1: Write the failing tests**

`tests/test_loop_lab_analysis.py`:

```python
"""Pure Python tests for Loop Lab seam analysis.

python -m pytest tests/test_loop_lab_analysis.py
"""
import importlib.util
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'loop_lab_analysis', ROOT / 'source' / 'anim' / 'loop_lab' / 'analysis.py')
analysis = importlib.util.module_from_spec(spec)
sys.modules['loop_lab_analysis'] = analysis
spec.loader.exec_module(analysis)

BoneSample = analysis.BoneSample
ActionSamples = analysis.ActionSamples


def quat_z(degrees):
    half = math.radians(degrees) / 2
    return (math.cos(half), 0.0, 0.0, math.sin(half))


def spin(degrees_per_frame, frames=21):
    return [BoneSample((0.0, 0.0, 0.0), quat_z(degrees_per_frame * i), (1.0, 1.0, 1.0))
            for i in range(frames)]


def still(frames=21):
    return spin(0.0, frames)


def samples(**bones):
    frames = list(range(1, len(next(iter(bones.values()))) + 1))
    return ActionSamples(frames, bones, {name: 1.0 for name in bones})


def test_matching_ends_are_good():
    report = analysis.analyze(samples(Root=still()))
    assert report.verdict == 'GOOD'
    assert report.bones[0].score == 0.0


def test_rotation_mismatch_is_visible_and_ranked_first():
    report = analysis.analyze(samples(Root=still(), Arm=spin(1.5)))
    assert report.verdict == 'VISIBLE'
    assert report.bones[0].name == 'Arm'
    assert math.isclose(report.bones[0].rot_deg, 30.0, abs_tol=1e-6)
    assert report.score_of('Root') == 0.0


def test_minor_between_thresholds():
    # 2 degrees of 5 is a 0.4 score: above minor (0.25), below visible (1.0).
    frames = still()
    frames[-1] = BoneSample((0.0, 0.0, 0.0), quat_z(2.0), (1.0, 1.0, 1.0))
    frames[-2] = BoneSample((0.0, 0.0, 0.0), quat_z(2.0), (1.0, 1.0, 1.0))
    report = analysis.analyze(samples(Arm=frames))
    assert report.verdict == 'MINOR'


def test_location_is_relative_to_bone_length():
    moved = still()
    moved[-1] = BoneSample((0.02, 0.0, 0.0), quat_z(0.0), (1.0, 1.0, 1.0))
    moved[-2] = moved[-1]
    short = samples(Finger=moved)
    short.bone_lengths['Finger'] = 0.1          # 0.02 / 0.1 = 0.2 ratio -> visible
    long = samples(Hip=moved)
    long.bone_lengths['Hip'] = 10.0             # 0.002 ratio -> good
    assert analysis.analyze(short).verdict == 'VISIBLE'
    assert analysis.analyze(long).verdict == 'GOOD'


def test_velocity_reversal_detected_when_poses_match():
    # Swing up 10 frames then back down: ends match, but motion leaves the
    # seam going up and arrives going down, so the direction reverses.
    frames = [BoneSample((0.0, 0.0, 0.0), quat_z(3.0 * min(i, 20 - i)), (1.0, 1.0, 1.0))
              for i in range(21)]
    report = analysis.analyze(samples(Arm=frames))
    result = report.bones[0]
    assert result.rot_deg < 1e-6
    assert math.isclose(result.vel_deg, 6.0, abs_tol=1e-6)
    assert report.verdict == 'VISIBLE'


def test_constant_velocity_through_seam_is_clean():
    # A continuous spin: first/last differ, but velocity matches, so only the
    # rotation term fires, not the velocity term.
    report = analysis.analyze(samples(Arm=spin(1.5)))
    assert report.bones[0].vel_deg < 1e-6


def test_scale_only_counts_when_animated():
    frames = still()
    frames[-1] = BoneSample((0.0, 0.0, 0.0), quat_z(0.0), (1.2, 1.0, 1.0))
    frames[-2] = frames[-1]
    report = analysis.analyze(samples(Arm=frames))
    assert math.isclose(report.bones[0].scale, 0.2, abs_tol=1e-9)
    assert report.verdict == 'VISIBLE'
    assert analysis.analyze(samples(Arm=still())).bones[0].scale == 0.0


def test_visibility_and_material_jumps():
    data = samples(Root=still())
    data.vis = {'EyeL': [True] * 20 + [False], 'Body': [True] * 21}
    data.mat = {
        ('mat_tracks[0].properties[0].custom_float', 0): [0.0] * 10 + [1.0] * 11,   # ends differ
        ('mat_tracks[0].properties[1].custom_float', 0): [0.0, 1.0] * 10 + [0.0],   # ends match
    }
    report = analysis.analyze(data)
    assert report.vis_jumps == ['EyeL']
    assert [key for key, _delta in report.mat_jumps] == [('mat_tracks[0].properties[0].custom_float', 0)]


def test_too_short():
    assert analysis.analyze(samples(Root=still(2))).verdict == 'TOO_SHORT'


def test_loop_names():
    assert analysis.is_loop_name('a00wait1')
    assert analysis.is_loop_name('c01Run')
    assert analysis.is_loop_name('appeal_hi_l')
    assert not analysis.is_loop_name('attack11')


def test_heat_color_ramp():
    def close(a, b):
        return all(math.isclose(p, q, abs_tol=1e-9) for p, q in zip(a, b))
    assert close(analysis.heat_color(0.0), (0.2, 0.5, 1.0, 1.0))
    assert close(analysis.heat_color(1.0), (1.0, 0.1, 0.05, 1.0))
    assert close(analysis.heat_color(5.0), analysis.heat_color(1.0))
    assert close(analysis.heat_color(0.5), (1.0, 0.85, 0.1, 1.0))
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python -m pytest tests/test_loop_lab_analysis.py -q`
Expected: FAIL / error, `analysis.py` does not exist.

- [ ] **Step 3: Implement**

`source/anim/loop_lab/__init__.py`:

```python
"""Loop & Transition Lab: seam analysis, fixes and previews for Smash motions."""
```

`source/anim/loop_lab/analysis.py`:

```python
"""Loop-seam math for the Loop & Transition Lab.

Pure Python (no bpy / mathutils / relative imports) so it can be unit tested
outside Blender. Quaternions are (w, x, y, z) tuples.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import re

MIN_BONE_LENGTH = 0.01
_LOOP_NAME = re.compile(r'wait|idle|walk|run|dash|fall|swim|appeal|squat|guard', re.IGNORECASE)


@dataclass(frozen=True)
class BoneSample:
    loc: tuple
    rot: tuple
    scale: tuple


@dataclass
class ActionSamples:
    frames: list
    bones: dict
    bone_lengths: dict
    basis: dict = field(default_factory=dict)
    vis: dict = field(default_factory=dict)
    mat: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Thresholds:
    rot_deg: float = 5.0
    loc_ratio: float = 0.05
    scale: float = 0.05
    vel_deg: float = 3.0
    vel_loc_ratio: float = 0.03
    minor: float = 0.25
    mat_ratio: float = 0.1


@dataclass(frozen=True)
class BoneResult:
    name: str
    rot_deg: float
    loc: float
    scale: float
    vel_deg: float
    vel_loc_ratio: float
    score: float


@dataclass
class LoopReport:
    verdict: str
    bones: list
    vis_jumps: list
    mat_jumps: list

    def score_of(self, name):
        return next((result.score for result in self.bones if result.name == name), 0.0)


def is_loop_name(name):
    return bool(_LOOP_NAME.search(name or ''))


def quat_mul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def quat_conj(q):
    w, x, y, z = q
    return (w, -x, -y, -z)


def quat_angle_deg(a, b):
    """Angle of the rotation taking a to b, ignoring quaternion sign."""
    norm = math.sqrt(sum(p * p for p in a)) * math.sqrt(sum(q * q for q in b))
    if norm == 0.0:
        return 0.0
    dot = min(1.0, abs(sum(p * q for p, q in zip(a, b))) / norm)
    return math.degrees(2.0 * math.acos(dot))


def _delta(a, b):
    return tuple(p - q for p, q in zip(a, b))


def _scale_animated(samples):
    first = samples[0].scale
    return any(max(abs(p - q) for p, q in zip(sample.scale, first)) > 1e-6 for sample in samples)


def bone_result(name, samples, length, thresholds, scale_animated):
    first, second, before_last, last = samples[0], samples[1], samples[-2], samples[-1]
    length = max(length, MIN_BONE_LENGTH)
    rot = quat_angle_deg(first.rot, last.rot)
    loc = math.dist(first.loc, last.loc)
    scale = max(abs(p - q) for p, q in zip(first.scale, last.scale)) if scale_animated else 0.0
    spin_in = quat_mul(last.rot, quat_conj(before_last.rot))
    spin_out = quat_mul(second.rot, quat_conj(first.rot))
    vel_deg = quat_angle_deg(spin_in, spin_out)
    vel_loc = math.dist(_delta(last.loc, before_last.loc), _delta(second.loc, first.loc)) / length
    terms = (
        rot / thresholds.rot_deg,
        (loc / length) / thresholds.loc_ratio,
        scale / thresholds.scale,
        vel_deg / thresholds.vel_deg,
        vel_loc / thresholds.vel_loc_ratio,
    )
    return BoneResult(name, rot, loc, scale, vel_deg, vel_loc, min(1.0, max(terms)))


def seam_jumps(samples, thresholds):
    vis = [name for name, values in samples.vis.items() if values and values[0] != values[-1]]
    mat = []
    for key, values in samples.mat.items():
        if not values:
            continue
        delta = abs(values[-1] - values[0])
        span = max(values) - min(values)
        if delta > 1e-6 and delta > thresholds.mat_ratio * span:
            mat.append((key, delta))
    return vis, mat


def verdict(results, thresholds):
    worst = max((result.score for result in results), default=0.0)
    if worst >= 1.0:
        return 'VISIBLE'
    if worst >= thresholds.minor:
        return 'MINOR'
    return 'GOOD'


def analyze(samples, thresholds=Thresholds()):
    if len(samples.frames) < 3:
        return LoopReport('TOO_SHORT', [], [], [])
    results = [
        bone_result(name, bone_samples, samples.bone_lengths.get(name, MIN_BONE_LENGTH),
                    thresholds, _scale_animated(bone_samples))
        for name, bone_samples in samples.bones.items()
    ]
    results.sort(key=lambda result: result.score, reverse=True)
    vis, mat = seam_jumps(samples, thresholds)
    return LoopReport(verdict(results, thresholds), results, vis, mat)


_COOL = (0.2, 0.5, 1.0)
_WARM = (1.0, 0.85, 0.1)
_HOT = (1.0, 0.1, 0.05)


def heat_color(score):
    s = min(1.0, max(0.0, score))
    low, high, t = (_COOL, _WARM, s / 0.5) if s < 0.5 else (_WARM, _HOT, (s - 0.5) / 0.5)
    return (*(p + (q - p) * t for p, q in zip(low, high)), 1.0)
```

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_loop_lab_analysis.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add source/anim/loop_lab/__init__.py source/anim/loop_lab/analysis.py tests/test_loop_lab_analysis.py
git commit -m "Add Loop Lab seam analysis"
```

---

### Task 2: Preview timelines, reconcile weights, presets (pure)

**Files:**
- Create: `source/anim/loop_lab/timeline.py`
- Test: `tests/test_loop_lab_timeline.py`

**Interfaces:**
- Produces:
  - `cycle_source_frames(start: int, end: int, cycles: int) -> list[int]`
  - `cycle_seams(start: int, end: int, cycles: int) -> list[int]` (preview frames where a new cycle begins)
  - `TransitionFrame(a_frame: int | None, b_frame: int | None, weight: float)`: `b_frame None` = pure A frame; else blend `frozen A pose at a_frame` → `B pose at b_frame` by `weight` (a_frame is None when weight == 1)
  - `transition_frames(a_start, transition, b_start, b_end, blend) -> list[TransitionFrame]`
  - `blend_length(override: int, motion_blend: int | None, hard_cut: bool) -> int`
  - `reconcile_window(start, end, fraction) -> int`, `smoothstep(x)`, `reconcile_weight(frame, end, window) -> float`
  - `lerp(a, b, w) -> tuple`, `slerp(q0, q1, w) -> tuple` (normalized, shortest path)
  - `PRESETS: dict[str, tuple[tuple[str,...], tuple[str,...]]]` with keys `WAIT_WALK, WALK_DASH, DASH_RUN, FALL_LANDING, ATTACK_WAIT`
  - `PRESET_LABELS: dict[str, str]`
  - `pick_preset(action_names, preset) -> tuple[str | None, str | None]`

- [ ] **Step 1: Write the failing tests**

`tests/test_loop_lab_timeline.py`:

```python
"""Pure Python tests for Loop Lab preview timelines.

python -m pytest tests/test_loop_lab_timeline.py
"""
import importlib.util
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    'loop_lab_timeline', ROOT / 'source' / 'anim' / 'loop_lab' / 'timeline.py')
timeline = importlib.util.module_from_spec(spec)
sys.modules['loop_lab_timeline'] = timeline
spec.loader.exec_module(timeline)


def test_cycles_skip_duplicate_seam_frame():
    assert timeline.cycle_source_frames(1, 4, 3) == [1, 2, 3, 4, 2, 3, 4, 2, 3, 4]
    frames = timeline.cycle_source_frames(1, 21, 3)
    assert len(frames) == 20 * 3 + 1
    assert timeline.cycle_seams(1, 21, 3) == [21, 41]


def test_transition_with_blend():
    plan = timeline.transition_frames(1, 3, 1, 6, 4)
    assert [(f.a_frame, f.b_frame) for f in plan[:3]] == [(1, None), (2, None), (3, None)]
    blend = plan[3:]
    assert [f.weight for f in blend] == [0.25, 0.5, 0.75, 1.0, 1.0, 1.0]
    assert [f.b_frame for f in blend] == [1, 2, 3, 4, 5, 6]
    assert [f.a_frame for f in blend] == [3, 3, 3, None, None, None]


def test_hard_cut_has_no_frozen_frames():
    plan = timeline.transition_frames(1, 3, 1, 4, 0)
    assert [f.weight for f in plan[3:]] == [1.0] * 4
    assert all(f.a_frame is None for f in plan[3:])


def test_blend_length_priority():
    assert timeline.blend_length(0, 6, False) == 6
    assert timeline.blend_length(3, 6, False) == 3
    assert timeline.blend_length(3, 6, True) == 0
    assert timeline.blend_length(0, None, False) == 0


def test_reconcile_weights():
    assert timeline.reconcile_window(1, 21, 0.2) == 4
    assert timeline.reconcile_window(1, 3, 0.01) == 1
    assert timeline.reconcile_weight(17, 21, 4) == 0.0
    assert timeline.reconcile_weight(21, 21, 4) == 1.0
    assert timeline.reconcile_weight(19, 21, 4) == 0.5
    assert 0.0 < timeline.reconcile_weight(18, 21, 4) < 0.5


def test_slerp_midpoint_and_shortest_path():
    def quat_z(degrees):
        half = math.radians(degrees) / 2
        return (math.cos(half), 0.0, 0.0, math.sin(half))
    mid = timeline.slerp(quat_z(30), quat_z(90), 0.5)
    assert all(math.isclose(p, q, abs_tol=1e-9) for p, q in zip(mid, quat_z(60)))
    flipped = tuple(-v for v in quat_z(90))
    mid = timeline.slerp(quat_z(30), flipped, 0.5)
    angle = math.degrees(2 * math.acos(abs(mid[0])))
    assert math.isclose(angle, 60.0, abs_tol=1e-6)
    assert timeline.lerp((0.0, 2.0), (2.0, 4.0), 0.25) == (0.5, 2.5)


def test_presets_prefer_exact_motion_names():
    names = ['a00wait1', 'a00wait2', 'b00walkslow', 'c00dash', 'c01run', 'c01runbrake',
             'LoopLab_Preview', 'LabRig a00wait1 SAP Data', 'fallaerial', 'e00fall',
             'landingheavy', 'attack11']
    assert timeline.pick_preset(names, 'WAIT_WALK') == ('a00wait1', 'b00walkslow')
    assert timeline.pick_preset(names, 'DASH_RUN') == ('c00dash', 'c01run')
    assert timeline.pick_preset(names, 'FALL_LANDING') == ('e00fall', 'landingheavy')
    assert timeline.pick_preset(names, 'ATTACK_WAIT') == ('attack11', 'a00wait1')
    assert timeline.pick_preset(['a00wait1'], 'WALK_DASH') == (None, None)
    assert set(timeline.PRESET_LABELS) == set(timeline.PRESETS)
```

- [ ] **Step 2: Run to verify failure**

Run: `python -m pytest tests/test_loop_lab_timeline.py -q`
Expected: FAIL, module missing.

- [ ] **Step 3: Implement** `source/anim/loop_lab/timeline.py`:

```python
"""Preview frame plans, blend and reconcile weights, transition presets.

Pure Python (no bpy / mathutils / relative imports) so it can be unit tested
outside Blender. Quaternions are (w, x, y, z) tuples.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re


def cycle_source_frames(start, end, cycles):
    """Source frame for each preview frame; the duplicate seam frame is skipped."""
    frames = list(range(start, end + 1))
    for _ in range(cycles - 1):
        frames.extend(range(start + 1, end + 1))
    return frames


def cycle_seams(start, end, cycles):
    return [start + (end - start) * index for index in range(1, cycles)]


@dataclass(frozen=True)
class TransitionFrame:
    a_frame: int | None
    b_frame: int | None
    weight: float


def blend_length(override, motion_blend, hard_cut):
    if hard_cut:
        return 0
    if override > 0:
        return override
    return max(0, motion_blend or 0)


def transition_frames(a_start, transition, b_start, b_end, blend):
    plan = [TransitionFrame(frame, None, 0.0) for frame in range(a_start, transition + 1)]
    for index, frame in enumerate(range(b_start, b_end + 1)):
        weight = 1.0 if blend <= 0 or index >= blend - 1 else (index + 1) / blend
        plan.append(TransitionFrame(transition if weight < 1.0 else None, frame, weight))
    return plan


def reconcile_window(start, end, fraction):
    return max(1, round((end - start) * fraction))


def smoothstep(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3.0 - 2.0 * x)


def reconcile_weight(frame, end, window):
    return smoothstep((frame - (end - window)) / window)


def lerp(a, b, w):
    return tuple(p + (q - p) * w for p, q in zip(a, b))


def _normalized(q):
    length = math.sqrt(sum(v * v for v in q)) or 1.0
    return tuple(v / length for v in q)


def slerp(q0, q1, w):
    q0, q1 = _normalized(q0), _normalized(q1)
    dot = sum(p * q for p, q in zip(q0, q1))
    if dot < 0.0:
        q1, dot = tuple(-v for v in q1), -dot
    if dot > 0.9995:
        return _normalized(lerp(q0, q1, w))
    theta = math.acos(dot)
    sin_theta = math.sin(theta)
    a = math.sin((1.0 - w) * theta) / sin_theta
    b = math.sin(w * theta) / sin_theta
    return tuple(a * p + b * q for p, q in zip(q0, q1))


PRESETS = {
    'WAIT_WALK': (('wait1', 'wait'), ('walkslow', 'walkmiddle', 'walk')),
    'WALK_DASH': (('walkfast', 'walkmiddle', 'walk'), ('dash',)),
    'DASH_RUN': (('dash',), ('run',)),
    'FALL_LANDING': (('fall',), ('landingheavy', 'landinglight', 'landing')),
    'ATTACK_WAIT': (('attack11', 'attack'), ('wait1', 'wait')),
}
PRESET_LABELS = {
    'WAIT_WALK': 'Wait → Walk',
    'WALK_DASH': 'Walk → Dash',
    'DASH_RUN': 'Dash → Run',
    'FALL_LANDING': 'Fall → Landing',
    'ATTACK_WAIT': 'Attack → Wait',
}
_MOTION_PREFIX = re.compile(r'^[a-z]\d\d')


def _motion_stem(name):
    return _MOTION_PREFIX.sub('', name.casefold().split('.')[0])


def _usable(names):
    return sorted(
        name for name in names
        if 'looplab_preview' not in name.casefold() and not name.endswith(' SAP Data')
    )


def _pick(names, candidates):
    for candidate in candidates:
        for name in names:
            if _motion_stem(name) == candidate:
                return name
    for candidate in candidates:
        for name in names:
            if _motion_stem(name).startswith(candidate):
                return name
    return None


def pick_preset(action_names, preset):
    names = _usable(action_names)
    a_candidates, b_candidates = PRESETS[preset]
    return _pick(names, a_candidates), _pick(names, b_candidates)
```

Note: with blend 4, B frames get weights 0.25, 0.5, 0.75, 1.0 (index ≥ blend−1 is fully B), matching the spec's `w = (k + 1) / L`.

- [ ] **Step 4: Run tests**

Run: `python -m pytest tests/test_loop_lab_timeline.py tests/test_loop_lab_analysis.py -q`
Expected: all pass. If `test_presets_prefer_exact_motion_names` fails on `('attack11', 'a00wait1')`, check `_usable` sorting: `a00wait1` sorts before `a00wait2`.

- [ ] **Step 5: Commit**

```bash
git add source/anim/loop_lab/timeline.py tests/test_loop_lab_timeline.py
git commit -m "Add Loop Lab preview timelines and presets"
```

---

### Task 3: Sampling

**Files:**
- Create: `source/anim/loop_lab/sampling.py`
- Create: `tests/loop_lab_fixture.py`
- Test: `tests/test_loop_lab_sampling_blender.py`

**Interfaces:**
- Consumes: `analysis.ActionSamples`, `analysis.BoneSample`; `blender_compat.assign_action(animation_data, action)`; `fcurve_compat.get_all_action_fcurves(action, id_type)`, `is_visibility_fcurve(fc)`, `is_material_fcurve(fc)`.
- Produces:
  - `paired_sap_action(arma, action) -> Action | None`
  - `action_frames(action) -> list[int]` (inclusive, from `action.frame_range`)
  - `assign(id_data, action)` (creates animation_data if needed; `None` clears)
  - `current_actions(arma) -> tuple[Action | None, Action | None]` (object, data)
  - `sample_action(scene, arma, action, sap_action=None, frames=None) -> ActionSamples`. It restores both actions and the current frame in a `finally`. `bones` holds parent-relative evaluated matrices, and `basis` holds `matrix_basis`.
  - `action_fingerprint(action) -> tuple` (changes when any key changes)
  - Fixture: `build_broken_loop(name='LabRig', start=1, end=21, with_sap=True) -> (arma, action, sap_action | None)`, `build_second_action(arma, name='b00walkslow', start=1, end=11) -> action`.

- [ ] **Step 1: Write the fixture**

`tests/loop_lab_fixture.py`:

```python
"""Build a small armature with a deliberately broken loop for Loop Lab tests.

Bones: Root (clean sine bob), Arm (quaternion, 0 -> 30 deg: broken),
Tail (Euler XYZ, 0 -> 20 deg: broken), Idle (no keys).
"""
import math

import bpy
from mathutils import Quaternion


def _assign(id_data, action):
    if id_data.animation_data is None:
        id_data.animation_data_create()
    id_data.animation_data.action = action


def build_broken_loop(name='LabRig', start=1, end=21, with_sap=True):
    if bpy.context.object is not None and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.armature_add(enter_editmode=True)
    arma = bpy.context.object
    arma.name = name
    edit = arma.data.edit_bones
    root = edit[0]
    root.name, root.head, root.tail = 'Root', (0, 0, 0), (0, 0, 1)
    arm = edit.new('Arm')
    arm.head, arm.tail, arm.parent = (0, 0, 1), (0, 1, 1), root
    tail = edit.new('Tail')
    tail.head, tail.tail, tail.parent = (0, 0, 0), (0, -1, 0), root
    idle = edit.new('Idle')
    idle.head, idle.tail, idle.parent = (0, 0, 1), (1, 0, 1), root
    bpy.ops.object.mode_set(mode='POSE')
    arma.pose.bones['Tail'].rotation_mode = 'XYZ'

    action = bpy.data.actions.new('a00wait1')
    _assign(arma, action)
    span = end - start
    for frame in range(start, end + 1):
        t = (frame - start) / span
        bones = arma.pose.bones
        bones['Arm'].rotation_quaternion = Quaternion((0, 0, 1), math.radians(30 * t))
        bones['Arm'].keyframe_insert('rotation_quaternion', frame=frame)
        bones['Root'].location = (0, 0, 0.1 * math.sin(2 * math.pi * t))
        bones['Root'].keyframe_insert('location', frame=frame)
        bones['Tail'].rotation_euler = (0, 0, math.radians(20 * t))
        bones['Tail'].keyframe_insert('rotation_euler', frame=frame)
    bpy.ops.object.mode_set(mode='OBJECT')

    sap_action = None
    if with_sap:
        entry = arma.data.sub_anim_properties.vis_track_entries.add()
        entry.name = 'EyeL'
        sap_action = bpy.data.actions.new(f'{arma.name} {action.name} SAP Data')
        _assign(arma.data, sap_action)
        path = 'sub_anim_properties.vis_track_entries[0].value'
        for frame in range(start, end + 1):
            entry.value = frame < end          # visible, then off on the seam frame
            arma.data.keyframe_insert(path, frame=frame, group='Visibility')
    return arma, action, sap_action


def build_second_action(arma, name='b00walkslow', start=1, end=11):
    """Arm held at 90 deg, everything else at rest."""
    previous = arma.animation_data.action
    action = bpy.data.actions.new(name)
    _assign(arma, action)
    bones = arma.pose.bones
    for frame in range(start, end + 1):
        bones['Arm'].rotation_quaternion = Quaternion((0, 0, 1), math.radians(90))
        bones['Arm'].keyframe_insert('rotation_quaternion', frame=frame)
        bones['Root'].location = (0, 0, 0)
        bones['Root'].keyframe_insert('location', frame=frame)
        bones['Tail'].rotation_euler = (0, 0, 0)
        bones['Tail'].keyframe_insert('rotation_euler', frame=frame)
    _assign(arma, previous)
    return action
```

- [ ] **Step 2: Write the failing test**

`tests/test_loop_lab_sampling_blender.py`:

```python
"""Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_sampling_blender.py"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).parent))
from loop_lab_fixture import build_broken_loop

sampling = importlib.import_module(MODULE + '.source.anim.loop_lab.sampling')
analysis = importlib.import_module(MODULE + '.source.anim.loop_lab.analysis')
scene = bpy.context.scene

arma, action, sap = build_broken_loop()
assert sampling.paired_sap_action(arma, action) == sap
assert sampling.action_frames(action) == list(range(1, 22))

other = bpy.data.actions.new('unrelated')
arma.animation_data.action = other
scene.frame_set(5)
samples = sampling.sample_action(scene, arma, action, sap)

# State restored.
assert arma.animation_data.action == other
assert arma.data.animation_data.action == sap
assert scene.frame_current == 5

assert samples.frames == list(range(1, 22))
assert set(samples.bones) == {'Root', 'Arm', 'Tail', 'Idle'}
assert len(samples.bones['Arm']) == 21 and len(samples.basis['Arm']) == 21
assert math.isclose(analysis.quat_angle_deg(samples.bones['Arm'][0].rot, samples.bones['Arm'][-1].rot), 30.0, abs_tol=1e-3)
assert math.isclose(analysis.quat_angle_deg(samples.basis['Arm'][0].rot, samples.basis['Arm'][-1].rot), 30.0, abs_tol=1e-3)
assert samples.vis == {'EyeL': [True] * 20 + [False]}
assert math.isclose(samples.bone_lengths['Arm'], 1.0, abs_tol=1e-6)

report = analysis.analyze(samples)
assert report.verdict == 'VISIBLE'
assert [r.name for r in report.bones[:2]] == ['Arm', 'Tail']
assert report.score_of('Root') < 0.25
assert report.vis_jumps == ['EyeL']

# Review focus 4: no SAP action at all.
bare, bare_action, _ = build_broken_loop(name='BareRig', with_sap=False)
bare_samples = sampling.sample_action(scene, bare, bare_action, sampling.paired_sap_action(bare, bare_action))
assert bare_samples.vis == {} and bare_samples.mat == {}
assert analysis.analyze(bare_samples).verdict == 'VISIBLE'

# Fingerprint changes when a key moves.
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
before = sampling.action_fingerprint(action)
fcurve = next(fc for fc in compat.get_all_action_fcurves(action) if fc.data_path.endswith('location'))
fcurve.keyframe_points[0].co.y += 0.5
assert sampling.action_fingerprint(action) != before

print('loop lab sampling OK')
```

- [ ] **Step 3: Run to verify failure**

Run: `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 4.4/blender.exe" tests/test_loop_lab_sampling_blender.py`
Expected: non-zero exit, `ModuleNotFoundError ... loop_lab.sampling`.

- [ ] **Step 4: Implement** `source/anim/loop_lab/sampling.py`:

```python
"""Evaluate actions into ActionSamples for the Loop & Transition Lab."""
import re

import bpy

from ...blender_compat import assign_action
from ..fcurve_compat import get_all_action_fcurves, is_material_fcurve, is_visibility_fcurve
from .analysis import ActionSamples, BoneSample

_VIS_INDEX = re.compile(r'vis_track_entries\[(\d+)\]')


def paired_sap_action(arma, action):
    if arma is None or action is None:
        return None
    return bpy.data.actions.get(f'{arma.name} {action.name} SAP Data')


def action_frames(action):
    start, end = action.frame_range
    return list(range(int(round(start)), int(round(end)) + 1))


def assign(id_data, action):
    if id_data.animation_data is None:
        if action is None:
            return
        id_data.animation_data_create()
    assign_action(id_data.animation_data, action)


def current_actions(arma):
    obj = arma.animation_data.action if arma.animation_data else None
    data = arma.data.animation_data.action if arma.data.animation_data else None
    return obj, data


def _sample(matrix):
    loc, rot, scale = matrix.decompose()
    rot.normalize()
    return BoneSample(tuple(loc), tuple(rot), tuple(scale))


def sample_action(scene, arma, action, sap_action=None, frames=None):
    """Evaluate action frame by frame; restores actions and frame afterwards.

    The SAP auto-sync handler may swap the data action on frame change, so
    both actions are always restored.
    """
    frames = frames or action_frames(action)
    saved_frame = scene.frame_current
    saved_object, saved_data = current_actions(arma)
    names = [pose_bone.name for pose_bone in arma.pose.bones]
    bones = {name: [] for name in names}
    basis = {name: [] for name in names}
    try:
        assign(arma, action)
        if sap_action is not None:
            assign(arma.data, sap_action)
        for frame in frames:
            scene.frame_set(frame)
            for pose_bone in arma.pose.bones:
                matrix = pose_bone.matrix
                if pose_bone.parent is not None:
                    matrix = pose_bone.parent.matrix.inverted_safe() @ matrix
                bones[pose_bone.name].append(_sample(matrix))
                basis[pose_bone.name].append(_sample(pose_bone.matrix_basis))
    finally:
        assign(arma, saved_object)
        assign(arma.data, saved_data)
        scene.frame_set(saved_frame)
    vis, mat = _sap_values(arma, sap_action, frames)
    lengths = {bone.name: bone.length for bone in arma.data.bones}
    return ActionSamples(frames, bones, lengths, basis, vis, mat)


def _sap_values(arma, sap_action, frames):
    vis, mat = {}, {}
    if sap_action is None:
        return vis, mat
    entries = arma.data.sub_anim_properties.vis_track_entries
    for fcurve in get_all_action_fcurves(sap_action, id_type='ARMATURE'):
        if is_visibility_fcurve(fcurve):
            index = int(_VIS_INDEX.search(fcurve.data_path).group(1))
            if index < len(entries):
                vis[entries[index].name] = [fcurve.evaluate(frame) >= 0.5 for frame in frames]
        elif is_material_fcurve(fcurve):
            mat[(fcurve.data_path, fcurve.array_index)] = [fcurve.evaluate(frame) for frame in frames]
    return vis, mat


def action_fingerprint(action):
    """Cheap signature that changes whenever a key is added, removed or moved."""
    if action is None:
        return ()
    signature = []
    for fcurve in get_all_action_fcurves(action):
        points = fcurve.keyframe_points
        coordinates = [0.0] * (len(points) * 2)
        if points:
            points.foreach_get('co', coordinates)
        signature.append((fcurve.data_path, fcurve.array_index, len(points), round(sum(coordinates), 6)))
    return tuple(signature)
```

- [ ] **Step 5: Run on 4.4 and 5.2**

Run the Step 3 command with `Blender 4.4` and `Blender 5.2`.
Expected: exit 0, prints `loop lab sampling OK`.

If `entry.name = 'EyeL'` raises inside the add-on's name-update callback, set the name before assigning the SAP action; the callback only renames matching meshes.

- [ ] **Step 6: Commit**

```bash
git add source/anim/loop_lab/sampling.py tests/loop_lab_fixture.py tests/test_loop_lab_sampling_blender.py
git commit -m "Add Loop Lab action sampling"
```

---

### Task 4: Fixes

**Files:**
- Create: `source/anim/loop_lab/fixes.py`
- Test: `tests/test_loop_lab_fixes_blender.py`

**Interfaces:**
- Consumes: `timeline.reconcile_window`, `timeline.reconcile_weight`; `fcurve_compat.get_all_action_fcurves`, `is_visibility_fcurve`.
- Produces:
  - `reconcile_endpoints(action, bone_names, start, end, window_fraction) -> tuple[list[str], list[str]]`: (changed, skipped-without-keys)
  - `match_visibility(sap_action, start, end) -> int`: number of visibility curves changed
  - `match_tangents(action, start, end, id_type='OBJECT') -> int`: number of curves changed

- [ ] **Step 1: Write the failing test**

`tests/test_loop_lab_fixes_blender.py`:

```python
"""Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_fixes_blender.py"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).parent))
from loop_lab_fixture import build_broken_loop

fixes = importlib.import_module(MODULE + '.source.anim.loop_lab.fixes')
sampling = importlib.import_module(MODULE + '.source.anim.loop_lab.sampling')
analysis = importlib.import_module(MODULE + '.source.anim.loop_lab.analysis')
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
scene = bpy.context.scene


def keys(action):
    return {
        (fc.data_path, fc.array_index, round(kp.co.x, 3)): kp.co.y
        for fc in compat.get_all_action_fcurves(action)
        for kp in fc.keyframe_points
    }


# Review focus 1: the action starts at frame 10, not 0/1.
START, END = 10, 30
arma, action, sap = build_broken_loop(start=START, end=END)
before = keys(action)
window = 4   # round(20 * 0.2)

changed, skipped = fixes.reconcile_endpoints(action, ['Arm', 'Tail', 'Idle'], START, END, 0.2)
assert changed == ['Arm', 'Tail'] and skipped == ['Idle'], (changed, skipped)   # Review focus 3

after = keys(action)
for key, value in before.items():
    if key[2] <= END - window:
        assert math.isclose(after[key], value, abs_tol=1e-9), key

samples = sampling.sample_action(scene, arma, action, sap)
report = analysis.analyze(samples)
assert analysis.quat_angle_deg(samples.bones['Arm'][0].rot, samples.bones['Arm'][-1].rot) < 1e-2
assert analysis.quat_angle_deg(samples.bones['Tail'][0].rot, samples.bones['Tail'][-1].rot) < 1e-2   # Review focus 2 (Euler)

# Visibility
assert fixes.match_visibility(sap, START, END) == 1
vis_fc = next(fc for fc in compat.get_all_action_fcurves(sap, id_type='ARMATURE') if compat.is_visibility_fcurve(fc))
assert vis_fc.evaluate(END) >= 0.5

# Tangents: a curve keyed only at both ends with mismatched Bezier slopes.
curve_action = bpy.data.actions.new('tangent_test')
arma.animation_data.action = curve_action
bone = arma.pose.bones['Root']
# Asymmetric on purpose: steep climb out of the first key, gentle arrival at the last.
for frame, z in ((START, 0.0), (START + 2, 1.0), (END - 5, -1.0), (END, 0.0)):
    bone.location = (0, 0, z)
    bone.keyframe_insert('location', index=2, frame=frame)
fcurve = next(fc for fc in compat.get_all_action_fcurves(curve_action) if fc.array_index == 2)
step = 0.01
def slopes():
    out_slope = (fcurve.evaluate(START + step) - fcurve.evaluate(START)) / step
    in_slope = (fcurve.evaluate(END) - fcurve.evaluate(END - step)) / step
    return out_slope, in_slope
first_out, first_in = slopes()
assert abs(first_out - first_in) > 0.05
assert fixes.match_tangents(curve_action, START, END) >= 1
out_slope, in_slope = slopes()
assert math.isclose(out_slope, in_slope, abs_tol=0.02), (out_slope, in_slope)
assert math.isclose(fcurve.evaluate(START), 0.0, abs_tol=1e-6)
assert math.isclose(fcurve.evaluate(END), 0.0, abs_tol=1e-6)

print('loop lab fixes OK')
```

- [ ] **Step 2: Run to verify failure**

Run: `PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 4.4/blender.exe" tests/test_loop_lab_fixes_blender.py`
Expected: non-zero exit, `fixes` module missing.

- [ ] **Step 3: Implement** `source/anim/loop_lab/fixes.py`:

```python
"""Endpoint reconcile, seam visibility and tangent matching for the Loop Lab."""
import re

from mathutils import Quaternion

from ..fcurve_compat import get_all_action_fcurves, is_visibility_fcurve
from .timeline import reconcile_weight, reconcile_window

_BONE_PATH = re.compile(
    r'^pose\.bones\["(.+)"\]\.(location|rotation_quaternion|rotation_euler|scale)$')
FRAME_EPSILON = 1e-3
SLOPE_STEP = 0.01


def _bone_channels(action):
    """(bone, property) -> {array_index: fcurve}."""
    channels = {}
    for fcurve in get_all_action_fcurves(action, id_type='OBJECT'):
        match = _BONE_PATH.match(fcurve.data_path)
        if match:
            channels.setdefault((match.group(1), match.group(2)), {})[fcurve.array_index] = fcurve
    return channels


def _window_frames(curves, end, window):
    frames = {float(end)}
    for fcurve in curves:
        for point in fcurve.keyframe_points:
            if end - window + FRAME_EPSILON < point.co.x <= end + FRAME_EPSILON:
                frames.add(round(point.co.x, 4))
    return sorted(frames)


def _write(fcurve, frame, value):
    fcurve.keyframe_points.insert(frame, value, options={'REPLACE'})


def _reconcile_scalar(fcurve, start, end, window):
    delta = fcurve.evaluate(start) - fcurve.evaluate(end)
    if abs(delta) < 1e-7:
        return
    targets = [(frame, fcurve.evaluate(frame) + reconcile_weight(frame, end, window) * delta)
               for frame in _window_frames([fcurve], end, window)]
    for frame, value in targets:
        _write(fcurve, frame, value)


def _reconcile_quaternion(curves, start, end, window):
    def quat(frame):
        return Quaternion([fcurve.evaluate(frame) for fcurve in curves])

    first, last = quat(start).normalized(), quat(end).normalized()
    if first.dot(last) < 0.0:
        last.negate()
    delta = first @ last.inverted()
    if delta.angle < 1e-6:
        return
    identity = Quaternion()
    targets = [
        (frame, identity.slerp(delta, reconcile_weight(frame, end, window)) @ quat(frame))
        for frame in _window_frames(curves, end, window)
    ]
    for frame, value in targets:
        for fcurve, component in zip(curves, value):
            _write(fcurve, frame, component)


def reconcile_endpoints(action, bone_names, start, end, window_fraction):
    """Fade each bone's last-frame error back over the end of the action.

    Keys at or before end - window are never touched, so the first frame and
    everything leading into the fade stay as authored.
    """
    window = reconcile_window(start, end, window_fraction)
    channels = _bone_channels(action)
    changed, skipped = [], []
    for name in bone_names:
        props = {prop: curves for (bone, prop), curves in channels.items() if bone == name}
        if not props:
            skipped.append(name)
            continue
        for prop, curves in props.items():
            if prop == 'rotation_quaternion':
                if len(curves) == 4:
                    _reconcile_quaternion([curves[index] for index in range(4)], start, end, window)
            else:
                for fcurve in curves.values():
                    _reconcile_scalar(fcurve, start, end, window)
        changed.append(name)
    for curves in channels.values():
        for fcurve in curves.values():
            fcurve.update()
    return changed, skipped


def match_visibility(sap_action, start, end):
    if sap_action is None:
        return 0
    count = 0
    for fcurve in get_all_action_fcurves(sap_action, id_type='ARMATURE'):
        if not is_visibility_fcurve(fcurve):
            continue
        value = fcurve.evaluate(start)
        if abs(fcurve.evaluate(end) - value) < 0.5:
            continue
        point = fcurve.keyframe_points.insert(end, value, options={'REPLACE'})
        point.interpolation = 'CONSTANT'
        fcurve.update()
        count += 1
    return count


def match_tangents(action, start, end, id_type='OBJECT'):
    """Give each Bezier curve the same slope leaving the first key and entering the last."""
    count = 0
    for fcurve in get_all_action_fcurves(action, id_type=id_type):
        if is_visibility_fcurve(fcurve) or len(fcurve.keyframe_points) < 2:
            continue
        points = sorted(fcurve.keyframe_points, key=lambda point: point.co.x)
        first, last = points[0], points[-1]
        if abs(first.co.x - start) > FRAME_EPSILON or abs(last.co.x - end) > FRAME_EPSILON:
            continue
        if first.interpolation != 'BEZIER' or points[-2].interpolation != 'BEZIER':
            continue
        out_slope = (fcurve.evaluate(start + SLOPE_STEP) - fcurve.evaluate(start)) / SLOPE_STEP
        in_slope = (fcurve.evaluate(end) - fcurve.evaluate(end - SLOPE_STEP)) / SLOPE_STEP
        slope = (out_slope + in_slope) / 2.0
        _set_slope(first, slope, (points[1].co.x - first.co.x) / 3.0)
        _set_slope(last, slope, (last.co.x - points[-2].co.x) / 3.0)
        fcurve.update()
        count += 1
    return count


def _set_slope(point, slope, fallback_length):
    """Aligned handles along slope, keeping each side's horizontal length."""
    x, y = point.co
    right = max(point.handle_right.x - x, fallback_length)
    left = max(x - point.handle_left.x, fallback_length)
    point.handle_left_type = 'ALIGNED'
    point.handle_right_type = 'ALIGNED'
    point.handle_right = (x + right, y + slope * right)
    point.handle_left = (x - left, y - slope * left)
```

- [ ] **Step 4: Run on 4.4 and 5.2**

Expected: exit 0, prints `loop lab fixes OK`.
If the tangent assertion fails because `fcurve.update()` recalculates ALIGNED handles, switch `_set_slope` to handle type `'FREE'` (both sides are set collinear explicitly, so the curve looks the same) and rerun.

- [ ] **Step 5: Commit**

```bash
git add source/anim/loop_lab/fixes.py tests/test_loop_lab_fixes_blender.py
git commit -m "Add Loop Lab endpoint reconcile and tangent matching"
```

---

### Task 5: Preview mode

**Files:**
- Modify: `source/anim/fcurve_bulk.py` (add `mark_quaternion` to `PoseKeyWriter`, next to `stash_vector`)
- Create: `source/anim/loop_lab/preview.py`
- Test: `tests/test_loop_lab_preview_blender.py`

**Interfaces:**
- Consumes: `sampling.sample_action`, `sampling.paired_sap_action`, `sampling.assign`, `sampling.current_actions`; `timeline.*`; `fcurve_bulk.PoseKeyWriter(id_data, interpolation)` with `stash_channel`, `stash_vector`, `flush(action)`; `motion_list_ui.cancel_frame(action)`; `Action.sub_motion.blend_frames` / `.synced`.
- Produces:
  - `SUB_PG_loop_lab_preview` PropertyGroup (registered by `ui.py`, attached as `scene.sub_loop_lab.preview`)
  - `PREVIEW_NAME = 'LoopLab_Preview'`, `MARKER_PREFIX = 'LoopLab: '`
  - `source_action(scene, arma) -> Action | None` (the real action even while previewing)
  - `bake_cycles(scene, arma, action, cycles) -> None`
  - `bake_transition(scene, arma, action_a, action_b, use_cancel_frame, blend_override, hard_cut) -> int` (blend length used)
  - `exit_preview(scene) -> None`
  - `exit_stale_previews(_=None) -> None` (`load_post` handler, `@persistent`)

- [ ] **Step 1: Add `mark_quaternion` to `PoseKeyWriter`**

In `source/anim/fcurve_bulk.py`, directly after `stash_vector`:

```python
    def mark_quaternion(self, data_path):
        """Hemisphere-align this 4-channel path on flush, like stash_pose_bone does."""
        self._quaternion_paths.add(data_path)
```

- [ ] **Step 2: Write the failing test**

`tests/test_loop_lab_preview_blender.py`:

```python
"""Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_preview_blender.py"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).parent))
from loop_lab_fixture import build_broken_loop, build_second_action

preview = importlib.import_module(MODULE + '.source.anim.loop_lab.preview')
scene = bpy.context.scene
state = scene.sub_loop_lab.preview


def leftovers():
    actions = [a.name for a in bpy.data.actions if preview.PREVIEW_NAME in a.name]
    markers = [m.name for m in scene.timeline_markers if m.name.startswith(preview.MARKER_PREFIX)]
    return actions, markers


def arm_angle(frame):
    scene.frame_set(frame)
    return math.degrees(arma.pose.bones['Arm'].rotation_quaternion.angle)


arma, action, sap = build_broken_loop()
walk = build_second_action(arma)
scene.frame_start, scene.frame_end, scene.frame_current = 5, 50, 7

# Cycles
preview.bake_cycles(scene, arma, action, 3)
assert state.active
assert arma.animation_data.action.name == preview.PREVIEW_NAME
assert (scene.frame_start, scene.frame_end) == (1, 61)
assert preview.source_action(scene, arma) == action
assert sorted(m.frame for m in scene.timeline_markers if m.name.startswith(preview.MARKER_PREFIX)) == [21, 41]
assert math.isclose(arm_angle(21), 30.0, abs_tol=0.1)
assert math.isclose(arm_angle(22), 1.5, abs_tol=0.1)      # second cycle frame 2
assert math.isclose(math.degrees(arma.pose.bones['Tail'].rotation_euler.z), 1.0, abs_tol=0.1)  # Review focus 2
scene.frame_set(20)
assert arma.data.sub_anim_properties.vis_track_entries[0].value is True

preview.exit_preview(scene)
assert not state.active
assert arma.animation_data.action == action
assert arma.data.animation_data.action == sap
assert (scene.frame_start, scene.frame_end, scene.frame_current) == (5, 50, 7)
assert leftovers() == ([], [])

# Transition: A ends at 30 deg, B holds 90 deg, blend 4 -> midpoint (weight .5) at B frame 2.
used = preview.bake_transition(scene, arma, action, walk, False, 4, False)
assert used == 4
assert (scene.frame_start, scene.frame_end) == (1, 32)
assert math.isclose(arm_angle(21), 30.0, abs_tol=0.1)       # last A frame
assert math.isclose(arm_angle(23), 60.0, abs_tol=0.1)       # weight 0.5
assert math.isclose(arm_angle(25), 90.0, abs_tol=0.1)       # fully B
markers = {m.name: m.frame for m in scene.timeline_markers if m.name.startswith(preview.MARKER_PREFIX)}
assert markers == {'LoopLab: a00wait1 → b00walkslow': 22, 'LoopLab: blend end': 25}, markers

# Motion-list blend frames and hard cut
walk.sub_motion.blend_frames = 6
walk.sub_motion.synced = True
assert preview.bake_transition(scene, arma, action, walk, False, 0, False) == 6
assert preview.bake_transition(scene, arma, action, walk, False, 0, True) == 0
assert math.isclose(arm_angle(22), 90.0, abs_tol=0.1)

# Cancel frame moves the transition.
action.pose_markers.new('Cancel Frame').frame = 11
preview.bake_transition(scene, arma, action, walk, True, 0, True)
assert (scene.frame_start, scene.frame_end) == (1, 22)
preview.exit_preview(scene)
assert arma.animation_data.action == action and leftovers() == ([], [])

# Review focus 4: armature without SAP data previews fine.
bare, bare_action, _ = build_broken_loop(name='BareRig', with_sap=False)
preview.bake_cycles(scene, bare, bare_action, 2)
preview.exit_preview(scene)
assert bare.animation_data.action == bare_action and leftovers() == ([], [])

# Review focus 5: armature deleted mid-preview, then a file load.
preview.bake_cycles(scene, bare, bare_action, 2)
bpy.data.objects.remove(bare)
preview.exit_stale_previews(None)
assert not state.active
assert (scene.frame_start, scene.frame_end, scene.frame_current) == (5, 50, 7)
assert leftovers() == ([], [])

print('loop lab preview OK')
```

- [ ] **Step 3: Run to verify failure**

Expected: non-zero exit, `preview` module missing.

- [ ] **Step 4: Implement** `source/anim/loop_lab/preview.py`:

```python
"""Temporary preview actions (repeated cycles, A → B transitions).

Entering a preview saves the armature's actions, slots and the scene range on
scene.sub_loop_lab.preview; exiting restores them exactly and deletes every
preview action and marker.
"""
import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, IntProperty, PointerProperty, StringProperty
from mathutils import Quaternion

from ..fcurve_bulk import PoseKeyWriter
from ..motion_list_ui import cancel_frame
from .sampling import assign, current_actions, paired_sap_action, sample_action
from .timeline import (
    blend_length, cycle_seams, cycle_source_frames, lerp, slerp, transition_frames,
)

PREVIEW_NAME = 'LoopLab_Preview'
MARKER_PREFIX = 'LoopLab: '
_CONSTANT_MATERIAL = ('custom_bool', 'pattern_index')


class SUB_PG_loop_lab_preview(bpy.types.PropertyGroup):
    active: BoolProperty()
    armature: PointerProperty(type=bpy.types.Object)
    object_action: PointerProperty(type=bpy.types.Action)
    object_slot: StringProperty()
    data_action: PointerProperty(type=bpy.types.Action)
    data_slot: StringProperty()
    frame_start: IntProperty()
    frame_end: IntProperty()
    frame_current: IntProperty()


def _state(scene):
    return scene.sub_loop_lab.preview


def _slot_identifier(id_data):
    anim = id_data.animation_data
    slot = getattr(anim, 'action_slot', None) if anim is not None else None
    return getattr(slot, 'identifier', '') if slot is not None else ''


def _restore(id_data, action, identifier):
    assign(id_data, action)
    if action is None or not identifier or not hasattr(action, 'slots'):
        return
    slot = next((slot for slot in action.slots if slot.identifier == identifier), None)
    if slot is not None:
        try:
            id_data.animation_data.action_slot = slot
        except (AttributeError, TypeError, RuntimeError):
            pass


def source_action(scene, arma):
    state = _state(scene)
    if state.active and state.armature == arma:
        return state.object_action
    return current_actions(arma)[0] if arma is not None else None


def _remove_preview_data(scene):
    for action in [action for action in bpy.data.actions if PREVIEW_NAME in action.name]:
        bpy.data.actions.remove(action)
    for marker in [marker for marker in scene.timeline_markers if marker.name.startswith(MARKER_PREFIX)]:
        scene.timeline_markers.remove(marker)


def exit_preview(scene):
    state = _state(scene)
    if not state.active:
        return
    arma = state.armature
    if arma is not None:
        _restore(arma, state.object_action, state.object_slot)
        _restore(arma.data, state.data_action, state.data_slot)
    scene.frame_start, scene.frame_end = state.frame_start, state.frame_end
    scene.frame_set(state.frame_current)
    _remove_preview_data(scene)
    state.active = False
    state.armature = None
    state.object_action = None
    state.data_action = None
    state.object_slot = state.data_slot = ''


@persistent
def exit_stale_previews(_=None):
    for scene in bpy.data.scenes:
        if scene.sub_loop_lab.preview.active:
            exit_preview(scene)


def _enter(scene, arma):
    """Save state (exiting any active preview first) and return fresh preview actions."""
    exit_preview(scene)
    state = _state(scene)
    state.armature = arma
    state.object_action, state.data_action = current_actions(arma)
    state.object_slot = _slot_identifier(arma)
    state.data_slot = _slot_identifier(arma.data)
    state.frame_start, state.frame_end = scene.frame_start, scene.frame_end
    state.frame_current = scene.frame_current
    state.active = True
    _remove_preview_data(scene)
    bone_preview = bpy.data.actions.new(PREVIEW_NAME)
    sap_preview = bpy.data.actions.new(f'{arma.name} {PREVIEW_NAME} SAP Data')
    assign(arma, bone_preview)
    assign(arma.data, sap_preview)
    return bone_preview, sap_preview


def _write_frames(arma, bone_preview, sap_preview, frames):
    """frames: list of (frame, {bone: (loc, rot, scale)}, {vis name: bool}, {(path, index): value})."""
    bones_writer = PoseKeyWriter(arma, interpolation='LINEAR')
    constant_writer = PoseKeyWriter(arma.data, interpolation='CONSTANT')
    linear_writer = PoseKeyWriter(arma.data, interpolation='LINEAR')
    entries = {entry.name: index for index, entry in enumerate(arma.data.sub_anim_properties.vis_track_entries)}
    previous_euler = {}
    for frame, poses, vis, mat in frames:
        for name, (loc, rot, scale) in poses.items():
            pose_bone = arma.pose.bones.get(name)
            if pose_bone is None:
                continue
            base = pose_bone.path_from_id()
            bones_writer.stash_vector(f'{base}.location', frame, loc, name)
            bones_writer.stash_vector(f'{base}.scale', frame, scale, name)
            quaternion = Quaternion(rot)
            mode = pose_bone.rotation_mode
            if mode == 'QUATERNION':
                path = f'{base}.rotation_quaternion'
                bones_writer.stash_vector(path, frame, quaternion, name)
                bones_writer.mark_quaternion(path)
            elif mode == 'AXIS_ANGLE':
                axis, angle = quaternion.to_axis_angle()
                bones_writer.stash_vector(f'{base}.rotation_axis_angle', frame, (angle, *axis), name)
            else:
                euler = quaternion.to_euler(mode, previous_euler[name]) if name in previous_euler else quaternion.to_euler(mode)
                previous_euler[name] = euler
                bones_writer.stash_vector(f'{base}.rotation_euler', frame, euler, name)
        for vis_name, visible in vis.items():
            index = entries.get(vis_name)
            if index is not None:
                constant_writer.stash_channel(
                    f'sub_anim_properties.vis_track_entries[{index}].value', 0, frame, float(visible), 'Visibility')
        for (path, index), value in mat.items():
            writer = constant_writer if path.endswith(_CONSTANT_MATERIAL) else linear_writer
            writer.stash_channel(path, index, frame, value, 'Material Preview')
    bones_writer.flush(bone_preview)
    constant_writer.flush(sap_preview)
    linear_writer.flush(sap_preview)


def _pose_at(samples, index):
    return {name: (values[index].loc, values[index].rot, values[index].scale)
            for name, values in samples.basis.items()}


def _vis_at(samples, index):
    return {name: values[index] for name, values in samples.vis.items()}


def _mat_at(samples, index):
    return {key: values[index] for key, values in samples.mat.items()}


def _finish(scene, first, last, markers):
    scene.frame_start, scene.frame_end = first, last
    for name, frame in markers:
        scene.timeline_markers.new(MARKER_PREFIX + name, frame=frame)
    scene.frame_set(first)


def bake_cycles(scene, arma, action, cycles):
    samples = sample_action(scene, arma, action, paired_sap_action(arma, action))
    start, end = samples.frames[0], samples.frames[-1]
    index_of = {frame: index for index, frame in enumerate(samples.frames)}
    bone_preview, sap_preview = _enter(scene, arma)
    frames = []
    for offset, source in enumerate(cycle_source_frames(start, end, cycles)):
        index = index_of[source]
        frames.append((start + offset, _pose_at(samples, index), _vis_at(samples, index), _mat_at(samples, index)))
    _write_frames(arma, bone_preview, sap_preview, frames)
    _finish(scene, start, frames[-1][0], [('loop', seam) for seam in cycle_seams(start, end, cycles)])


def _blend_pose(frozen, target, weight):
    blended = {}
    for name, (loc, rot, scale) in target.items():
        if name not in frozen:
            blended[name] = (loc, rot, scale)
            continue
        a_loc, a_rot, a_scale = frozen[name]
        blended[name] = (lerp(a_loc, loc, weight), slerp(a_rot, rot, weight), lerp(a_scale, scale, weight))
    return blended


def _blend_values(frozen, target, weight):
    merged = dict(frozen)
    for key, value in target.items():
        merged[key] = lerp((frozen[key],), (value,), weight)[0] if key in frozen else value
    return merged


def bake_transition(scene, arma, action_a, action_b, use_cancel_frame, blend_override, hard_cut):
    a = sample_action(scene, arma, action_a, paired_sap_action(arma, action_a))
    b = sample_action(scene, arma, action_b, paired_sap_action(arma, action_b))
    a_index = {frame: index for index, frame in enumerate(a.frames)}
    b_index = {frame: index for index, frame in enumerate(b.frames)}
    transition = a.frames[-1]
    if use_cancel_frame:
        cancel = cancel_frame(action_a)
        if cancel is not None and a.frames[0] <= cancel <= transition:
            transition = cancel
    motion = getattr(action_b, 'sub_motion', None)
    motion_blend = motion.blend_frames if motion is not None and motion.synced else None
    blend = blend_length(blend_override, motion_blend, hard_cut)
    plan = transition_frames(a.frames[0], transition, b.frames[0], b.frames[-1], blend)

    bone_preview, sap_preview = _enter(scene, arma)
    frozen = a_index[transition]
    frames = []
    first_b = blend_end = None
    for offset, step in enumerate(plan):
        frame = a.frames[0] + offset
        if step.b_frame is None:
            index = a_index[step.a_frame]
            frames.append((frame, _pose_at(a, index), _vis_at(a, index), _mat_at(a, index)))
            continue
        first_b = frame if first_b is None else first_b
        index = b_index[step.b_frame]
        pose, mat = _pose_at(b, index), _mat_at(b, index)
        if step.weight < 1.0:
            pose = _blend_pose(_pose_at(a, frozen), pose, step.weight)
            mat = _blend_values(_mat_at(a, frozen), mat, step.weight)
        elif blend > 0 and blend_end is None:
            blend_end = frame
        frames.append((frame, pose, _vis_at(b, index), mat))
    _write_frames(arma, bone_preview, sap_preview, frames)
    markers = [(f'{action_a.name} → {action_b.name}', first_b)]
    if blend_end is not None:
        markers.append(('blend end', blend_end))
    _finish(scene, a.frames[0], frames[-1][0], markers)
    return blend
```

Check the marker frames against the test: A is frames 1..21 (preview 1..21), B frame 1 lands on preview 22 (`first_b`), blend 4 gives weights .25/.5/.75/1.0 on preview 22..25, so `blend end` is 25 and weight .5 is preview 23.

Also check the cancel-frame case: the transition at 11 gives A frames 1..11 (11 frames) plus B's 11 frames, so the range is 1..22.

- [ ] **Step 5: Temporarily register the PropertyGroup for this test**

`scene.sub_loop_lab` is registered by `ui.py` in Task 7. Until then, the test registers it itself. Add this right after `preview = importlib.import_module(...)` in the test:

```python
if not hasattr(bpy.types.Scene, 'sub_loop_lab'):
    class _TempSettings(bpy.types.PropertyGroup):
        preview: bpy.props.PointerProperty(type=preview.SUB_PG_loop_lab_preview)
    bpy.utils.register_class(preview.SUB_PG_loop_lab_preview)
    bpy.utils.register_class(_TempSettings)
    bpy.types.Scene.sub_loop_lab = bpy.props.PointerProperty(type=_TempSettings)
```

After Task 7 registers the real settings, `hasattr` is true and this block is skipped, so it can stay.

- [ ] **Step 6: Run on 4.4 and 5.2**

Expected: exit 0, prints `loop lab preview OK`.

If the angle checks are off by exactly the sign convention, note that `Quaternion.angle` is always in 0..360; for 30/60/90 degrees it is unambiguous.

If `exit_stale_previews` raises `ReferenceError` after the armature is removed, `state.armature` is already `None` (Blender clears ID pointers on removal), so check that the removal happened before calling.

- [ ] **Step 7: Commit**

```bash
git add source/anim/fcurve_bulk.py source/anim/loop_lab/preview.py tests/test_loop_lab_preview_blender.py
git commit -m "Add Loop Lab cycle and transition previews"
```

---

### Task 6: Heatmap draw handler

**Files:**
- Create: `source/anim/loop_lab/heatmap.py`
- Test: `tests/test_loop_lab_heatmap_blender.py` (windowed, no `--background`)

**Interfaces:**
- Consumes: `analysis.heat_color(score)`.
- Produces: `enable()`, `disable()`, `is_enabled() -> bool`, `set_scores(arma_name: str, scores: dict[str, float])`, `clear()`, `last_draw_count() -> int` (bones drawn in the most recent draw, for tests).

- [ ] **Step 1: Write the failing test**

`tests/test_loop_lab_heatmap_blender.py`:

```python
"""Heatmap draw handler in a real window. Runs WITHOUT --background:
blender --factory-startup --python-exit-code 1 --python tests/test_loop_lab_heatmap_blender.py
"""
from pathlib import Path
import os
import sys
import traceback

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).parent))
from loop_lab_fixture import build_broken_loop

heatmap = importlib.import_module(MODULE + '.source.anim.loop_lab.heatmap')
STATE = {}


def redraw():
    window = bpy.context.window_manager.windows[0]
    with bpy.context.temp_override(window=window):
        bpy.ops.wm.redraw_timer(type='DRAW_WIN_SWAP', iterations=1)


def step_enable():
    arma, _action, _sap = build_broken_loop()
    STATE['arma'] = arma
    assert not heatmap.is_enabled()
    heatmap.enable()
    heatmap.enable()                       # idempotent
    assert heatmap.is_enabled()
    heatmap.set_scores(arma.name, {'Arm': 1.0, 'Tail': 0.5, 'Root': 0.0})
    redraw()


def step_check_draw():
    assert heatmap.last_draw_count() == 3, heatmap.last_draw_count()
    heatmap.clear()
    redraw()


def step_check_clear_and_disable():
    assert heatmap.last_draw_count() == 0
    heatmap.disable()
    heatmap.disable()                      # idempotent
    assert not heatmap.is_enabled()
    heatmap.enable()
    addon_utils.disable(MODULE, default_set=False)
    assert not heatmap.is_enabled(), 'unregister must remove the draw handler'


def run_steps(steps):
    def tick():
        try:
            steps.pop(0)()
        except Exception:
            traceback.print_exc()
            sys.stdout.flush()
            os._exit(1)
        if steps:
            return 0.3
        print('loop lab heatmap OK')
        sys.stdout.flush()
        os._exit(0)
    return tick


bpy.app.timers.register(run_steps([step_enable, step_check_draw, step_check_clear_and_disable]), first_interval=0.5)
```

The last step depends on Task 7's `ui.unregister()` calling `heatmap.disable()`. Until Task 7 lands, run this test and expect only that final assertion to fail. Task 7 Step 6 re-runs it.

- [ ] **Step 2: Run to verify failure**

Run: `"C:/Program Files/Blender Foundation/Blender 4.4/blender.exe" --factory-startup --python-exit-code 1 --python tests/test_loop_lab_heatmap_blender.py`
Expected: non-zero exit, `heatmap` module missing.

- [ ] **Step 3: Implement** `source/anim/loop_lab/heatmap.py`:

```python
"""Viewport heatmap: each scored bone drawn as a line colored by seam score."""
import bpy

from .analysis import heat_color

LINE_WIDTH = 4.0

_handle = None
_scores = {}
_last_draw_count = 0


def is_enabled():
    return _handle is not None


def enable():
    global _handle
    if _handle is None:
        _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')
    _redraw()


def disable():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    _redraw()


def set_scores(arma_name, scores):
    _scores.clear()
    _scores[arma_name] = dict(scores)
    _redraw()


def clear():
    _scores.clear()
    _redraw()


def last_draw_count():
    return _last_draw_count


def _redraw():
    window_manager = getattr(bpy.context, 'window_manager', None)
    if window_manager is None:
        return
    for window in window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _draw():
    global _last_draw_count
    import gpu
    from gpu_extras.batch import batch_for_shader

    coords, colors = [], []
    for arma_name, scores in _scores.items():
        arma = bpy.data.objects.get(arma_name)
        if arma is None or arma.type != 'ARMATURE':
            continue
        world = arma.matrix_world
        for pose_bone in arma.pose.bones:
            score = scores.get(pose_bone.name)
            if score is None:
                continue
            color = heat_color(score)
            coords += [tuple(world @ pose_bone.head), tuple(world @ pose_bone.tail)]
            colors += [color, color]
    _last_draw_count = len(coords) // 2
    if not coords:
        return
    region = bpy.context.region
    shader = gpu.shader.from_builtin('POLYLINE_SMOOTH_COLOR')
    shader.uniform_float('viewportSize', (region.width, region.height))
    shader.uniform_float('lineWidth', LINE_WIDTH)
    batch = batch_for_shader(shader, 'LINES', {'pos': coords, 'color': colors})
    gpu.state.depth_test_set('NONE')
    gpu.state.blend_set('ALPHA')
    batch.draw(shader)
    gpu.state.blend_set('NONE')
```

- [ ] **Step 4: Run on 4.4 and 5.2**

Expected: `step_enable` and `step_check_draw` pass. The final assertion fails until Task 7 wires `unregister`.
If `last_draw_count()` is 0 after the redraw, the factory layout's 3D view may not have drawn yet. Add a second `redraw()` before the check.

- [ ] **Step 5: Commit**

```bash
git add source/anim/loop_lab/heatmap.py tests/test_loop_lab_heatmap_blender.py
git commit -m "Add Loop Lab bone heatmap"
```

---

### Task 7: Panel, operators and registration

**Files:**
- Create: `source/anim/loop_lab/ui.py`
- Modify: `__init__.py` (register after `motion_list_ui.register()`, unregister before `motion_list_ui.unregister()`)
- Modify: `source/panel_order.py` (`PANEL_META`: add `("SUB_PT_loop_lab", "Loop & Transition Lab")` right after `("SUB_PT_animation_tools", "Animation Tools")`)
- Modify: `CHANGELOG.md` (under `## Unreleased`)
- Test: `tests/test_loop_lab_ui_blender.py`

**Interfaces:**
- Consumes: everything above.
- Produces: operators `sub.loop_lab_analyze`, `sub.loop_lab_select_bone(bone)`, `sub.loop_lab_reconcile`, `sub.loop_lab_match_tangents`, `sub.loop_lab_preview_cycles`, `sub.loop_lab_preview_transition`, `sub.loop_lab_exit_preview`, `sub.loop_lab_preset(preset)`. Panels `SUB_PT_loop_lab`, `SUB_PT_loop_lab_thresholds`. Scene property `sub_loop_lab`. Functions `current_report(context)`, `run_analysis(context)`, `register()`, `unregister()`.

- [ ] **Step 1: Write the failing test**

`tests/test_loop_lab_ui_blender.py`:

```python
"""Run: PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender <blender> tests/test_loop_lab_ui_blender.py"""
from pathlib import Path
import math
import sys

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
sys.path.insert(0, str(Path(__file__).parent))
from loop_lab_fixture import build_broken_loop, build_second_action

ui = importlib.import_module(MODULE + '.source.anim.loop_lab.ui')
panel_order = importlib.import_module(MODULE + '.source.panel_order')
assert 'SUB_PT_loop_lab' in dict(panel_order.PANEL_META)
assert hasattr(bpy.types, 'SUB_PT_loop_lab') and hasattr(bpy.types, 'SUB_PT_loop_lab_thresholds')

scene = bpy.context.scene
settings = scene.sub_loop_lab
arma, action, sap = build_broken_loop()
walk = build_second_action(arma)
bpy.context.view_layer.objects.active = arma
arma.select_set(True)

# Analyze
assert bpy.ops.sub.loop_lab_analyze() == {'FINISHED'}
report = ui.current_report(bpy.context)
assert report.verdict == 'VISIBLE' and report.bones[0].name == 'Arm'
assert not ui.is_stale(bpy.context)

# Non-loop name needs the override.
arma.animation_data.action = walk
walk.name = 'attack11'
assert bpy.ops.sub.loop_lab_analyze() == {'CANCELLED'}
settings.analyze_as_loop = True
assert bpy.ops.sub.loop_lab_analyze() == {'FINISHED'}
settings.analyze_as_loop = False
arma.animation_data.action = action

# Select bone
bpy.ops.object.mode_set(mode='POSE')
assert bpy.ops.sub.loop_lab_select_bone(bone='Arm') == {'FINISHED'}
assert arma.data.bones.active.name == 'Arm'
bpy.ops.object.mode_set(mode='OBJECT')

# Reconcile + visibility, then re-analysis happens automatically.
assert bpy.ops.sub.loop_lab_analyze() == {'FINISHED'}
settings.match_visibility = True
assert bpy.ops.sub.loop_lab_reconcile() == {'FINISHED'}
report = ui.current_report(bpy.context)
# Poses now match; speed still changes at the seam on this linear ramp, so
# check the pose term rather than the combined score.
arm = next(r for r in report.bones if r.name == 'Arm')
assert arm.rot_deg < 1e-2 and report.vis_jumps == [], report
assert bpy.ops.sub.loop_lab_match_tangents() == {'FINISHED'}

# Presets fill A and B.
assert bpy.ops.sub.loop_lab_preset(preset='ATTACK_WAIT') == {'FINISHED'}
assert settings.action_a == walk and settings.action_b == action

# Previews and exit.
settings.cycles = 2
assert bpy.ops.sub.loop_lab_preview_cycles() == {'FINISHED'}
assert settings.preview.active
assert bpy.ops.sub.loop_lab_analyze.poll() is False     # disabled while previewing
assert bpy.ops.sub.loop_lab_preview_transition() == {'FINISHED'}
assert bpy.ops.sub.loop_lab_exit_preview() == {'FINISHED'}
assert arma.animation_data.action == action and not settings.preview.active

settings.action_b = settings.action_a
assert bpy.ops.sub.loop_lab_preview_transition() == {'CANCELLED'}

# Heatmap toggle
settings.show_heatmap = True
assert ui.heatmap.is_enabled()
settings.show_heatmap = False
assert not ui.heatmap.is_enabled()

# Stale detection
bpy.ops.sub.loop_lab_analyze()
compat = importlib.import_module(MODULE + '.source.anim.fcurve_compat')
compat.get_all_action_fcurves(action)[0].keyframe_points[0].co.y += 1.0
assert ui.is_stale(bpy.context)

print('loop lab ui OK')
```

- [ ] **Step 2: Run to verify failure**

Expected: non-zero exit, `ui` module missing.

- [ ] **Step 3: Implement** `source/anim/loop_lab/ui.py`:

```python
"""Loop & Transition Lab: scene settings, operators and sidebar panel."""
import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty

from ...blender_compat import set_pose_bone_select
from . import heatmap, preview
from .analysis import Thresholds, analyze, is_loop_name
from .fixes import match_tangents, match_visibility, reconcile_endpoints
from .sampling import action_fingerprint, action_frames, current_actions, paired_sap_action, sample_action
from .timeline import PRESET_LABELS, pick_preset

MAX_LISTED_BONES = 10
# (armature name, action name) -> (fingerprint, LoopReport)
_reports = {}

VERDICTS = {
    'GOOD': ('Good loop', 'CHECKMARK'),
    'MINOR': ('Minor seam', 'INFO'),
    'VISIBLE': ('Visible seam', 'ERROR'),
    'TOO_SHORT': ('Too short to loop', 'ERROR'),
}


def _armature(context):
    obj = context.active_object
    return obj if obj is not None and obj.type == 'ARMATURE' else None


def _action(context):
    arma = _armature(context)
    return current_actions(arma)[0] if arma is not None else None


def _previewing(context):
    return context.scene.sub_loop_lab.preview.active


def current_report(context):
    arma, action = _armature(context), _action(context)
    if action is None:
        return None
    entry = _reports.get((arma.name, action.name))
    return entry[1] if entry else None


def is_stale(context):
    arma, action = _armature(context), _action(context)
    entry = _reports.get((arma.name, action.name)) if action is not None else None
    return entry is not None and entry[0] != action_fingerprint(action)


def _push_heatmap(context):
    arma, report = _armature(context), current_report(context)
    if arma is not None and report is not None:
        heatmap.set_scores(arma.name, {result.name: result.score for result in report.bones})
    else:
        heatmap.clear()


def run_analysis(context):
    arma, action = _armature(context), _action(context)
    settings = context.scene.sub_loop_lab
    samples = sample_action(context.scene, arma, action, paired_sap_action(arma, action))
    report = analyze(samples, settings.thresholds())
    _reports[(arma.name, action.name)] = (action_fingerprint(action), report)
    _push_heatmap(context)
    return report


def _toggle_heatmap(self, context):
    if self.show_heatmap:
        heatmap.enable()
        _push_heatmap(context)
    else:
        heatmap.disable()


def _bone_action_poll(_self, action):
    return preview.PREVIEW_NAME not in action.name and not action.name.endswith(' SAP Data')


class SUB_PG_loop_lab(bpy.types.PropertyGroup):
    rot_deg: FloatProperty(name='Rotation', default=5.0, min=0.1, soft_max=45.0,
        description='Rotation difference across the seam, in degrees, that counts as a visible seam')
    loc_ratio: FloatProperty(name='Offset', default=0.05, min=0.001, soft_max=1.0,
        description='Offset across the seam, as a fraction of bone length, that counts as a visible seam')
    scale: FloatProperty(name='Scale', default=0.05, min=0.001, soft_max=1.0,
        description='Scale difference across the seam that counts as a visible seam')
    vel_deg: FloatProperty(name='Spin Change', default=3.0, min=0.1, soft_max=45.0,
        description='Change in rotation speed across the seam, in degrees per frame, that counts as visible')
    vel_loc_ratio: FloatProperty(name='Speed Change', default=0.03, min=0.001, soft_max=1.0,
        description='Change in movement speed across the seam, as a fraction of bone length per frame, that counts as visible')
    minor: FloatProperty(name='Minor Seam', default=0.25, min=0.01, max=1.0,
        description='Seam score (0-1) at which a seam counts as minor')
    mat_ratio: FloatProperty(name='Material Jump', default=0.1, min=0.001, max=1.0,
        description='Material value change across the seam, as a fraction of its range, that counts as a jump')
    analyze_as_loop: BoolProperty(name='Analyze as Loop',
        description="Analyze this action even though its name doesn't look like a loop")
    show_heatmap: BoolProperty(name='Heatmap', update=_toggle_heatmap,
        description='Color bones in the viewport by how badly they break the loop')
    window_percent: IntProperty(name='Fade Window', default=20, min=1, max=50, subtype='PERCENTAGE',
        description='Share of the animation, at its end, that the correction fades across')
    reconcile_threshold: FloatProperty(name='Fix Bones Above', default=0.25, min=0.0, max=1.0,
        description='Only bones whose seam score is at least this are reconciled')
    match_visibility: BoolProperty(name='Match Visibility at Seam', default=True,
        description="Set the last frame's visibility to the first frame's")
    action_a: PointerProperty(type=bpy.types.Action, name='A', poll=_bone_action_poll,
        description='Motion that plays first')
    action_b: PointerProperty(type=bpy.types.Action, name='B', poll=_bone_action_poll,
        description='Motion that plays second')
    use_cancel_frame: BoolProperty(name='Use Cancel Frame',
        description="Switch to B at A's cancel frame instead of its last frame")
    blend_override: IntProperty(name='Blend Frames', default=0, min=0, max=255,
        description="Crossfade length; 0 uses B's motion-list blend frames")
    hard_cut: BoolProperty(name='Hard Cut', description='Switch straight to B with no crossfade')
    cycles: IntProperty(name='Cycles', default=3, min=2, max=10, description='How many times to repeat the loop')
    preview: PointerProperty(type=preview.SUB_PG_loop_lab_preview)

    def thresholds(self):
        return Thresholds(self.rot_deg, self.loc_ratio, self.scale, self.vel_deg,
                          self.vel_loc_ratio, self.minor, self.mat_ratio)


class _EditsAction:
    @classmethod
    def poll(cls, context):
        return _action(context) is not None and not _previewing(context)


class SUB_OT_loop_lab_analyze(_EditsAction, bpy.types.Operator):
    bl_idname = 'sub.loop_lab_analyze'
    bl_label = 'Analyze'
    bl_description = 'Measure how well the active action loops'

    def execute(self, context):
        action = _action(context)
        if not context.scene.sub_loop_lab.analyze_as_loop and not is_loop_name(action.name):
            self.report({'WARNING'}, f"'{action.name}' doesn't look like a loop; enable Analyze as Loop")
            return {'CANCELLED'}
        report = run_analysis(context)
        self.report({'INFO'}, VERDICTS[report.verdict][0])
        return {'FINISHED'}


class SUB_OT_loop_lab_select_bone(bpy.types.Operator):
    bl_idname = 'sub.loop_lab_select_bone'
    bl_label = 'Select Bone'
    bl_description = 'Select this bone'
    bl_options = {'REGISTER', 'UNDO'}

    bone: StringProperty()

    @classmethod
    def poll(cls, context):
        return _armature(context) is not None

    def execute(self, context):
        arma = _armature(context)
        if self.bone not in arma.data.bones:
            return {'CANCELLED'}
        for pose_bone in arma.pose.bones:
            set_pose_bone_select(pose_bone, pose_bone.name == self.bone)
        arma.data.bones.active = arma.data.bones[self.bone]
        return {'FINISHED'}


def _report_for_fix(context):
    report = current_report(context)
    if report is None or is_stale(context):
        report = run_analysis(context)
    return report


class SUB_OT_loop_lab_reconcile(_EditsAction, bpy.types.Operator):
    bl_idname = 'sub.loop_lab_reconcile'
    bl_label = 'Reconcile Endpoints'
    bl_description = 'Make the last frame match the first, fading the correction over the end of the action'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        settings = context.scene.sub_loop_lab
        arma, action = _armature(context), _action(context)
        report = _report_for_fix(context)
        frames = action_frames(action)
        names = [result.name for result in report.bones if result.score >= settings.reconcile_threshold]
        changed, skipped = reconcile_endpoints(action, names, frames[0], frames[-1], settings.window_percent / 100.0)
        flipped = 0
        if settings.match_visibility:
            sap = paired_sap_action(arma, action) or current_actions(arma)[1]
            flipped = match_visibility(sap, frames[0], frames[-1])
        run_analysis(context)
        message = f'Reconciled {len(changed)} bones'
        if flipped:
            message += f', {flipped} visibility tracks'
        if skipped:
            message += f'; skipped unkeyed: {", ".join(skipped)}'
        self.report({'INFO'}, message)
        return {'FINISHED'}


class SUB_OT_loop_lab_match_tangents(_EditsAction, bpy.types.Operator):
    bl_idname = 'sub.loop_lab_match_tangents'
    bl_label = 'Match Tangents'
    bl_description = 'Give each curve the same slope leaving the first key and entering the last'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        action = _action(context)
        frames = action_frames(action)
        count = match_tangents(action, frames[0], frames[-1])
        run_analysis(context)
        self.report({'INFO'}, f'Matched tangents on {count} curves')
        return {'FINISHED'}


class SUB_OT_loop_lab_preview_cycles(bpy.types.Operator):
    bl_idname = 'sub.loop_lab_preview_cycles'
    bl_label = 'Preview Cycles'
    bl_description = 'Play the loop several times in a row; exit the preview to restore your animation'

    @classmethod
    def poll(cls, context):
        arma = _armature(context)
        return arma is not None and preview.source_action(context.scene, arma) is not None

    def execute(self, context):
        scene, arma = context.scene, _armature(context)
        action = preview.source_action(scene, arma)
        preview.bake_cycles(scene, arma, action, scene.sub_loop_lab.cycles)
        return {'FINISHED'}


class SUB_OT_loop_lab_preview_transition(bpy.types.Operator):
    bl_idname = 'sub.loop_lab_preview_transition'
    bl_label = 'Preview Transition'
    bl_description = 'Play A then B the way the game blends them; exit the preview to restore your animation'

    @classmethod
    def poll(cls, context):
        return _armature(context) is not None

    def execute(self, context):
        settings, arma = context.scene.sub_loop_lab, _armature(context)
        a, b = settings.action_a, settings.action_b
        if a is None or b is None or a == b:
            self.report({'ERROR'}, 'Choose two different actions for A and B')
            return {'CANCELLED'}
        blend = preview.bake_transition(context.scene, arma, a, b, settings.use_cancel_frame,
                                        settings.blend_override, settings.hard_cut)
        self.report({'INFO'}, f'Blending over {blend} frames' if blend else 'Hard cut')
        return {'FINISHED'}


class SUB_OT_loop_lab_exit_preview(bpy.types.Operator):
    bl_idname = 'sub.loop_lab_exit_preview'
    bl_label = 'Exit Preview'
    bl_description = 'Restore your animation and frame range'

    @classmethod
    def poll(cls, context):
        return _previewing(context)

    def execute(self, context):
        preview.exit_preview(context.scene)
        return {'FINISHED'}


class SUB_OT_loop_lab_preset(bpy.types.Operator):
    bl_idname = 'sub.loop_lab_preset'
    bl_label = 'Transition Preset'
    bl_description = 'Fill A and B with matching actions from this file'

    preset: EnumProperty(items=[(key, label, '') for key, label in PRESET_LABELS.items()])

    def execute(self, context):
        settings = context.scene.sub_loop_lab
        a_name, b_name = pick_preset([action.name for action in bpy.data.actions], self.preset)
        if a_name is None or b_name is None:
            self.report({'WARNING'}, f'No matching actions for {PRESET_LABELS[self.preset]}')
            return {'CANCELLED'}
        settings.action_a = bpy.data.actions[a_name]
        settings.action_b = bpy.data.actions[b_name]
        return {'FINISHED'}


class SUB_PT_loop_lab(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Ultimate'
    bl_label = 'Loop & Transition Lab'
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return context.mode in {'POSE', 'OBJECT'}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.sub_loop_lab
        if settings.preview.active:
            box = layout.box()
            box.alert = True
            box.label(text='Previewing, edits here are discarded', icon='ERROR')
            box.operator(SUB_OT_loop_lab_exit_preview.bl_idname, icon='LOOP_BACK')
        if _action(context) is None:
            layout.label(text='Select an armature with an action', icon='INFO')
            return
        self._draw_loop_check(context, layout.box(), settings)
        self._draw_transition(layout.box(), settings)
        self._draw_fixes(context, layout.box(), settings)

    def _draw_loop_check(self, context, box, settings):
        box.label(text='Loop Check', icon='FILE_REFRESH')
        column = box.column()
        column.enabled = not settings.preview.active
        action = _action(context)
        if not is_loop_name(action.name):
            column.label(text="Name doesn't look like a loop", icon='INFO')
            column.prop(settings, 'analyze_as_loop')
        report = current_report(context)
        row = column.row(align=True)
        row.operator(SUB_OT_loop_lab_analyze.bl_idname, text='Re-analyze' if report else 'Analyze')
        row.prop(settings, 'show_heatmap', toggle=True, icon='COLOR')
        if report is None:
            return
        text, icon = VERDICTS[report.verdict]
        column.label(text=text, icon=icon)
        if is_stale(context):
            column.label(text='Keys changed since analysis', icon='TIME')
        for result in [r for r in report.bones if r.score > 0.0][:MAX_LISTED_BONES]:
            row = column.row(align=True)
            row.operator(SUB_OT_loop_lab_select_bone.bl_idname, text=result.name, emboss=False).bone = result.name
            row.label(text=f'{result.rot_deg:.1f}°  {result.loc:.3f}  spin Δ{result.vel_deg:.1f}°')
        for name in report.vis_jumps:
            column.label(text=f'Visibility flips at seam: {name}', icon='HIDE_OFF')
        for (path, index), delta in report.mat_jumps:
            column.label(text=f'Material jump: {path}[{index}] Δ{delta:.3f}', icon='MATERIAL')

    def _draw_transition(self, box, settings):
        box.label(text='Transition Preview', icon='PLAY')
        grid = box.grid_flow(columns=2, align=True)
        for key, label in PRESET_LABELS.items():
            grid.operator(SUB_OT_loop_lab_preset.bl_idname, text=label).preset = key
        box.prop(settings, 'action_a')
        box.prop(settings, 'action_b')
        row = box.row(align=True)
        row.prop(settings, 'use_cancel_frame')
        row.prop(settings, 'hard_cut')
        sub = box.row()
        sub.enabled = not settings.hard_cut
        sub.prop(settings, 'blend_override')
        box.operator(SUB_OT_loop_lab_preview_transition.bl_idname, icon='PLAY')
        row = box.row(align=True)
        row.prop(settings, 'cycles')
        row.operator(SUB_OT_loop_lab_preview_cycles.bl_idname, icon='FILE_REFRESH')

    def _draw_fixes(self, context, box, settings):
        box.label(text='Fixes', icon='MODIFIER')
        column = box.column()
        column.enabled = not settings.preview.active
        column.prop(settings, 'window_percent')
        column.prop(settings, 'reconcile_threshold')
        column.prop(settings, 'match_visibility')
        column.operator(SUB_OT_loop_lab_reconcile.bl_idname, icon='CON_FOLLOWPATH')
        column.operator(SUB_OT_loop_lab_match_tangents.bl_idname, icon='IPO_BEZIER')


class SUB_PT_loop_lab_thresholds(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Ultimate'
    bl_label = 'Thresholds'
    bl_parent_id = 'SUB_PT_loop_lab'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        settings = context.scene.sub_loop_lab
        column = self.layout.column()
        for name in ('rot_deg', 'loc_ratio', 'scale', 'vel_deg', 'vel_loc_ratio', 'minor', 'mat_ratio'):
            column.prop(settings, name)


classes = (
    preview.SUB_PG_loop_lab_preview,
    SUB_PG_loop_lab,
    SUB_OT_loop_lab_analyze,
    SUB_OT_loop_lab_select_bone,
    SUB_OT_loop_lab_reconcile,
    SUB_OT_loop_lab_match_tangents,
    SUB_OT_loop_lab_preview_cycles,
    SUB_OT_loop_lab_preview_transition,
    SUB_OT_loop_lab_exit_preview,
    SUB_OT_loop_lab_preset,
    SUB_PT_loop_lab,
    SUB_PT_loop_lab_thresholds,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.sub_loop_lab = PointerProperty(type=SUB_PG_loop_lab)
    if preview.exit_stale_previews not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(preview.exit_stale_previews)


def unregister():
    heatmap.disable()
    _reports.clear()
    if preview.exit_stale_previews in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(preview.exit_stale_previews)
    del bpy.types.Scene.sub_loop_lab
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
```

Deviation from spec, deliberate: cache invalidation uses `action_fingerprint` (checked on draw and before fixes) instead of a `depsgraph_update_post` handler. The handler would also fire on the action swaps that sampling performs, and clear the report it just produced. Stale results are flagged as "Keys changed since analysis".

- [ ] **Step 4: Wire registration and panel order**

`__init__.py`, in `register()` right after `motion_list_ui.register()`:

```python
    from .source.anim.loop_lab import ui as loop_lab_ui
    loop_lab_ui.register()
```

In `unregister()` right before `from .source.anim import motion_list_ui` / `motion_list_ui.unregister()`:

```python
    from .source.anim.loop_lab import ui as loop_lab_ui
    loop_lab_ui.unregister()
```

`source/panel_order.py`, `PANEL_META`: insert after the Animation Tools row:

```python
    ("SUB_PT_loop_lab", "Loop & Transition Lab"),
```

Remove the temporary PropertyGroup registration from `tests/test_loop_lab_preview_blender.py` (Task 5, Step 5). It is skipped once `ui` registers, but it is dead code.

- [ ] **Step 5: CHANGELOG**

Under the existing `## Unreleased` heading in `CHANGELOG.md`, add:

```markdown
- New Loop & Transition Lab panel: rates how well a loop joins up, colors the worst bones in the viewport, flags visibility and material jumps at the loop point, and can fix the ends and match tangents
- Preview a loop repeated several times, or an A → B transition blended the way the game does it (or as a hard cut); exiting the preview restores your animation
```

- [ ] **Step 6: Run everything on 4.4 and 5.2**

```bash
python -m pytest -q tests/test_loop_lab_analysis.py tests/test_loop_lab_timeline.py tests/test_changelog.py
```

For each of `test_loop_lab_sampling_blender.py`, `test_loop_lab_fixes_blender.py`, `test_loop_lab_preview_blender.py`, `test_loop_lab_ui_blender.py`, `test_addon_registration_blender.py`, `test_animation_workflow_blender.py`, `test_motion_list_blender.py`:

```bash
PYTHONIOENCODING=utf-8 python tests/run_blender_test.py --blender "C:/Program Files/Blender Foundation/Blender 4.4/blender.exe" tests/<test>
```

and again with `Blender 5.2`. Windowed tests, run directly:

```bash
"C:/Program Files/Blender Foundation/Blender 4.4/blender.exe" --factory-startup --python-exit-code 1 --python tests/test_loop_lab_heatmap_blender.py
```

(and 5.2; also `tests/test_dopesheet_split_blender.py` to confirm nothing regressed).
Expected: all exit 0; the heatmap test now passes its final unregister assertion.

- [ ] **Step 7: Commit**

```bash
git add source/anim/loop_lab/ui.py __init__.py source/panel_order.py CHANGELOG.md tests/test_loop_lab_ui_blender.py tests/test_loop_lab_preview_blender.py
git commit -m "Add Loop & Transition Lab panel"
```

---

### Task 8: Land the worktree

- [ ] **Step 1: From the main checkout, fast-forward and clean up**

```bash
git -C ../smash-ultimate-blender-looplab log --oneline -1
git merge --ff-only <that sha>
git worktree remove ../smash-ultimate-blender-looplab
```

Expected: `animation-workflow` now contains the Task 1–7 commits; `git worktree list` shows only the main checkout.
