# Loop & Transition Lab

## Problem

Smash loops (wait/idle, walk, run, dash, fall, swim, taunt) and the transitions
between independently authored motions are judged by eye today: play the
action, squint at the seam, repeat. There is no way to see which bones break a
loop, whether velocity carries through the seam, whether a visibility track
flips at the loop point, or how motion A flows into motion B as the game would
blend them.

## Goals

A sidebar tool that, for the active action on the selected armature:

- Scores the first/last pose difference per bone and shows it as a heatmap on
  the bones in the 3D viewport, plus a worst-offenders list.
- Compares velocity into and out of the seam.
- Detects visibility and material discontinuities across the seam.
- Reconciles loop endpoints and matches tangents across the seam.
- Previews N repeated cycles.
- Previews A → B transitions, game-like (frozen-pose crossfade over B's
  motion-list blend frames) or as a hard cut.

## Non-goals

- Exporting blended transitions.
- Editing motion-list data (blend frames / cancel frames are read only).
- Blending visibility (it switches; it cannot be interpolated).

## Assumptions

- In Smash loops the last frame duplicates the first: pose at frame N equals
  pose at frame 0. Reconcile makes the last frame *equal* the first.
- The game's transition blend freezes A's pose at the transition frame and
  interpolates from that frozen pose toward B while B continues to play, over
  B's blend frames.

## Design

### 1. Placement and UI

A new top-level panel `SUB_PT_loop_lab`, labeled **Loop & Transition Lab**,
added to `PANEL_META` in `source/panel_order.py` (after Animation Tools) so it
participates in ordering and panel presets. Three sub-sections:

- **Loop Check**: overall verdict (Good / Minor / Visible seam), a Heatmap
  toggle, Re-analyze, the 10 worst bones (angle in degrees, offset in units,
  velocity mismatch; clicking a name selects the bone), and a list of
  visibility / material discontinuities. An **Analyze as loop** override allows
  any action; otherwise loop detection is by name (`wait`, `idle`, `walk`,
  `run`, `dash`, `fall`, `swim`, `appeal`, and similar).
- **Transition Preview**: A and B action pickers, preset buttons (Wait→Walk,
  Walk→Dash, Dash→Run, Fall→Landing, Attack→Wait) that fill the pickers by
  name matching, a Use Cancel Frame toggle, a Blend Frames override (0 = use
  B's motion-list value), a Hard Cut toggle, Cycles (default 3), and
  Preview Cycles / Preview Transition buttons.
- **Fixes**: Reconcile Endpoints (window %, default 20; threshold), Match
  Tangents, and a Match Visibility At Seam option.

While a preview is active the panel shows a banner "Previewing, edits here
are discarded" with **Exit Preview**, and the analysis and fix controls are
disabled.

Thresholds for the verdict and for which bones reconcile touches are panel
settings stored in a scene `PropertyGroup` (`scene.sub_loop_lab`).

### 2. Code layout: `source/anim/loop_lab/`

| Module | Responsibility | Depends on |
|---|---|---|
| `sampling.py` | Evaluate an action into per-frame samples: per bone local location, rotation (quaternion), scale; per visibility entry bool; per material property value. Restores the scene frame and assigned actions afterwards. | bpy, `fcurve_compat`, `blender_compat` |
| `analysis.py` | Pure functions over samples: pose difference, velocity comparison, discontinuities, per-bone 0–1 score, verdict. No bpy. | mathutils-compatible math only |
| `heatmap.py` | `SpaceView3D` POST_VIEW draw handler: each bone drawn as a line from head to tail in pose space, colored cool→hot by score. Registered only while the toggle is on. | gpu, analysis results |
| `preview.py` | Enter/exit preview state; bake cycle and transition preview actions. | sampling, `motion_list_ui` (blend frames, cancel frame) |
| `fixes.py` | Reconcile endpoints and match tangents on the real action, one undo step each. | `fcurve_compat` |
| `ui.py` | Properties, operators, panel. | all above |

Analysis results are cached per action name + frame range in module state and
invalidated by Re-analyze, by fixes, and on `depsgraph_update_post` for the
analyzed action.

### 3. Analysis

For bone *b* with first sample *P0* and last sample *PN*:

- **Rotation difference**: angle of `P0.rot.rotation_difference(PN.rot)` in
  degrees.
- **Location difference**: `|P0.loc − PN.loc|` divided by the bone's rest
  length (floored at a small minimum), so finger and hip offsets are
  comparable.
- **Scale difference**: max per-axis `|P0.scale − PN.scale|`, only counted
  when any scale key changes over the action.
- **Velocity comparison**: incoming `v_in = PN − P(N−1)` versus outgoing
  `v_out = P1 − P0`, for rotation (angular velocity as a quaternion delta
  angle and axis) and location. Mismatch is `|v_in − v_out|`, which captures
  direction reversals when poses match.
- **Score**: each term is divided by its "visible" threshold and clamped to
  0–1; the bone score is the max of the terms.
- **Verdict**: Good if every score < Minor threshold, Visible seam if any
  score ≥ 1, else Minor.
- **Discontinuities**: any visibility entry whose value differs between
  frame 0 and frame N; any material value whose change across the seam
  exceeds a threshold relative to its range over the action.

Samples come from the evaluated pose (after constraints), so results are
correct whether bones are keyed directly or driven by the animation rig.

### 4. Preview mode

**State**: on enter, `scene.sub_loop_lab.preview` stores the armature, the
object action and slot, the data action and slot, `frame_start`, `frame_end`,
and `frame_current`. A temporary action `LoopLab_Preview` (and
`LoopLab_Preview_SAP` for visibility and material) is baked and assigned. The
frame range is set to the preview range. On exit, everything is restored,
temporary actions are removed, and the state is cleared. A `load_post`
handler exits any preview found in a freshly opened file. Entering a new
preview while one is active exits the old one first.

**Cycle preview**: A's frames 0..N, followed by frames 1..N for each further
cycle (the duplicate seam frame is skipped). Timeline markers mark each loop
point.

**Transition preview**:

- The transition frame *t* is A's last frame, or A's cancel frame
  (`motion_list_ui.cancel_frame`) when Use Cancel Frame is on and a marker
  exists.
- The blend length *L* is the override if > 0, else B's
  `blend_frames` when its motion-list values are synced, else 0.
- The preview is A's frames 0..t, then B's frames 0..end. For the first *L*
  frames of B, each bone is `lerp/slerp(A_pose(t), B_pose(k), w)` with
  `w = (k + 1) / L` for B frame *k* in 0..L−1 (linear), so B is fully in
  control from its frame *L − 1* onward.
- Hard Cut forces *L* = 0.
- Visibility takes A's values through *t* and B's afterwards. Material values
  are interpolated with the same weight as bones.
- Markers: `A → B` at the transition, `blend end` at the end of the blend.

Baking writes one key per frame per channel using the bulk fcurve helpers
(`fcurve_bulk.py`) to keep it fast.

### 5. Fixes

Both operate on the real (non-preview) action and are one undo step.

**Reconcile Endpoints**: window *W* = round(window% × N), at least 1. For each
bone whose score is at or above the reconcile threshold:

- Compute the correction from last pose to first pose: a delta quaternion for
  quaternion bones, per-channel deltas for Euler rotation, location, and
  scale.
- For every existing key of that bone with frame *f* in (N − W, N], apply
  weight `s = smoothstep((f − (N − W)) / W)` of the correction. Add a key at N
  if missing, which receives the full correction so N equals frame 0.
- Keys at frames ≤ N − W, including frame 0, are never modified.
- If Match Visibility At Seam is on, set each visibility entry's value at N
  to its value at 0.

**Match Tangents**: for each fcurve with keys at both frame 0 and frame N,
compute the average of the outgoing slope at 0 and the incoming slope at N.
Set the first key's right handle and the last key's left handle to that slope
(handle type `ALIGNED`, keeping each handle's existing horizontal length).
Constant-interpolated curves such as visibility are skipped.

With the animation rig active, fixes act on whichever curves are keyed in the
action, which are the controls.

### 6. Error handling

- No armature selected, or no action: panel shows a hint and operators poll
  false.
- Action shorter than 3 frames: analysis reports "Too short to loop".
- A or B missing, or A == B for a transition: the operator reports an error
  and does nothing.
- Preview enter failures roll back to the saved state before re-raising.

## Testing

- Pure Python (`tests/test_loop_lab_analysis.py`): pose and velocity scores
  on synthetic samples, direction reversal detection, visibility and material
  discontinuities, verdict thresholds.
- Blender background (`tests/test_loop_lab_blender.py`), on a generated
  armature with a deliberately broken loop:
  - The broken bones rank highest and the verdict is Visible seam.
  - After Reconcile, the frame N pose matches frame 0 within 1e-4 and all
    keys at frames ≤ N − W are unchanged.
  - After Match Tangents, the slopes match across the seam.
  - Enter then exit preview restores actions, slots, frame range, and current
    frame exactly, and no `LoopLab_Preview*` actions remain.
  - Transition preview at blend midpoint equals the halfway slerp between the
    frozen A pose and the B pose.
  - Cycle preview spans frames 0..N × cycles (`N × cycles + 1` frames).
- Windowed (`tests/test_loop_lab_heatmap_blender.py`): the heatmap handler
  registers on toggle on and is removed on toggle off and on unregister.
- Run on Blender 4.4 and 5.2 at minimum.
