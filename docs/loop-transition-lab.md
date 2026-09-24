# Loop & Transition Lab

Open **Ultimate → Loop & Transition Lab** in the 3D Viewport sidebar with an
armature selected. It works on the armature's active action.

## Loop Check

**Analyze** compares the action's first and last frames for every bone:

- **Rotation** difference in degrees.
- **Offset**, measured against the bone's length so fingers and the hip are
  judged fairly.
- **Scale**, only when the action animates scale.
- **Spin / speed change**: how fast each bone moves into the loop point versus
  out of it. This catches a bone that matches its pose but reverses direction.

Each bone gets a 0–1 seam score, and the action gets a verdict: **Good loop**,
**Minor seam** or **Visible seam**. The ten worst bones are listed; click a
name to select the bone. Visibility tracks that flip at the loop point, and
material values that jump across it, are listed below.

Turn on **Heatmap** to draw every bone in the viewport from blue (clean) to red
(visible seam). Loops are recognized by name (wait, walk, run, dash, fall,
swim, appeal and similar); tick **Analyze as Loop** for anything else. If you
edit keys after analyzing, the panel says **Keys changed since analysis**.
The thresholds behind each verdict are under **Thresholds**.

## Fixes

- **Reconcile Endpoints** makes the last frame match the first. The correction
  fades in over the final **Fade Window** (20% of the action by default), and
  only bones scoring at least **Fix Bones Above** are touched. The first frame
  and everything before the window are never changed. **Match Visibility at
  Seam** also sets each visibility track's last frame to its first. Bones with
  no keys of their own (driven by constraints) are skipped and named in the
  report.
- **Match Tangents** gives each Bezier curve the same slope leaving its first
  key and entering its last, so motion carries through the loop point.

On actions whose motion-list **Move** flag is set, `Trans` travel is intended
root motion: it is left out of the seam score and Reconcile never moves it.

Reconcile also matches speed: the last frame arrives moving the way the first
frame leaves, so the loop point neither jumps nor lurches. A large correction
squeezed into a small Fade Window happens quickly inside the window; widen it
for a gentler fix.

## Previews

Previews play a temporary action on the armature. A red banner shows while one
is active: edits made during a preview are discarded. **Exit Preview**
restores your actions, frame range and current frame.

- **Preview Cycles** repeats the action **Cycles** times. The repeated first
  frame is skipped, since in Smash loops the last frame already equals the
  first. `LoopLab: loop` markers show each loop point.
- **Preview Transition** plays **A**, then **B**. The preset buttons fill A
  and B from actions in the file by name. By default the game's blend is
  imitated: A's pose at the switch is frozen and faded into B while B keeps
  playing, over B's motion-list **blend frames** (or **Blend Frames**, if set).
  **Use Cancel Frame** switches at A's cancel frame marker instead of its last
  frame, and **Hard Cut** switches with no blending. Visibility switches to
  B's at the transition; material values are blended.

Previews also carry the animation rig's IK/FK switches and other animated
properties, switching them to B's at the transition.

Nothing here is exported: previews exist only to judge how motions flow.
