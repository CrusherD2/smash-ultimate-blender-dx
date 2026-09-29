# Animation Layers integration notes

Working notes for `openspec/changes/integrate-animation-layers`.

## How Blender's NLA blends bools (task 1.1)

Measured by `tests/test_nla_discrete_bool_blender.py` on Blender 4.4.3 and 5.2.1. Base strip `flag=True, amount=1.0`; upper strip `flag=False, amount=10.0`:

| Upper blend | infl 0.4 | infl 0.6 | infl 1.0 |
|---|---|---|---|
| Replace | False, 4.6 | False, 6.4 | False, 10 |
| Add | True, 5 | True, 7 | True, 11 |
| Subtract | True, -3 | True, -5 | True, -9 |
| Combine | True, 5 | True, 7 | True, 11 |

Bools are blended as numbers and truncated. They are not discrete. Consequences:

- **Visibility on Add, Subtract or Combine layers does nothing.**
- **Replace at partial influence lets `False` win.**

Companion visibility tracks are therefore always Replace, with influence snapped to 0 or 1 at 0.5 by a simple-expression driver. `1.0 if x >= 0.5 else 0.0` counts as a simple expression, so it evaluates even under `--factory-startup` (checked on 4.4).

## Stock Animation Layers facts relied on (v2.2.10)

- **Registered data:** `Object.als` (settings), `Object.Anim_Layers` (layer items with name, mute, lock, solo, influence and action), `Scene.AL_objects`.
- **Layers are NLA tracks:** layer *i* is `nla_tracks[i]`, and its one strip is `strips[0]`. The active layer is edited in tweak mode.
- **`subscriptions.subscriptions_remove()` / `subscriptions_add(scene)`** remove and add the `check_handler` (`depsgraph_update_pre`) and `animlayers_frame` (`frame_change_post`) handlers, plus the msgbus subscriptions.
- **`check_handler` turns AL off whenever `use_nla` is false.**
- **`als.turn_on = False`** exits tweak mode, disables NLA and assigns the first unmuted track's action.
- **Assigning `Anim_Layers[i].action`** runs AL's `load_action` update, which points the strip at the new action.

## Stack-evaluated export (group 3)

- **When the stack path runs:** it triggers on any unmuted NLA track with NLA enabled, or when AL is on. That is slightly broader than the spec's "more than one": a single strip with no assigned action already differs from reading `animation_data.action`.
- **How export samples the stack:** it samples inside `snapshot` + `stack_live` (tweak mode exited, AL paused), writes temporary actions, and runs the unchanged F-curve exporter.
- **Unanimated bones reset to rest first.** Before sampling, the stack path resets export bones to rest. NLA evaluation only writes channels that a contributing layer animates; anything else keeps its last evaluated value. The single-action exporter treats unanimated bones as rest, so the stack path does too.
- **Contributing layers only for SAP.** Material and visibility channels are sampled only from contributing strips (unmuted, solo-aware), for the same reason.
- **Strip offset preserved.** `set_layer_action` keeps AL's convention that strip start equals action start plus layer offset. Without it, exports shifted by one frame.
- **Raw-animation export** (`export_raw_animation_for_object`) still reads the assigned action. It is out of scope for this change.

## Pre-existing test failures (not caused by this change)

These fail identically on the original commit `8813339`, with the same benchmark `.blend` present. They need native-IK support that isn't built here:

- `test_ik_correction_channel_blender.py`
- `test_ik_diag_blender.py`
- `test_ik_match_fast_blender.py`
- `test_ik_single_chain_fast_blender.py`
- `test_native_ik_backend_blender.py`
- `test_native_ik_residual_blender.py`
