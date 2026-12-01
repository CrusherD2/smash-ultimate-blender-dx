# Animation Layers integration notes

Technical reference for how Deluxe integrates with Blender's NLA stack and the stock Animation Layers add-on.

## How Blender's NLA blends bools (task 1.1)

Measured by `tests/anim/test_nla_discrete_bool_blender.py` on Blender 4.4.3 and 5.2.1. Base strip `flag=True, amount=1.0`; upper strip `flag=False, amount=10.0`:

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
- `test_native_ik_residual_matrix_blender.py`
- `test_native_ik_search_blender.py`

## Companion data layers (group 4)

- **Where the uid lives, and why that isn't enough.** The uid is stored on the AL layer item and in the track name (`SUB[uid] name`), because NLA tracks can't hold ID properties. AL's move up/down rebuilds `Anim_Layers` items and drops custom properties, so companions are re-matched by stored uid, then by layer name, then by order.
- **AL locks every object NLA track.** Mirroring `track.lock` blocked data tweak mode, so companions stay unlocked and tweak routing follows AL's own tweak state.
- **AL strips use animated influence with an empty F-curve.** An empty curve falls back to the static `influence`, but sampling it with `evaluate()` returns 0. Both cases are handled, or keys can't be inserted ("Due to the NLA stack setup") and visibility never overrides.
- **Data tweak mode is entered through RNA,** which does not set NLA upper-stack evaluation. While you edit a lower layer, the viewport doesn't show material/visibility from the data layers above it. Export always evaluates the full stack.
- **The exporter writes a constant visibility track as a single value.** Tests expand it before comparing.

## Import, switcher, batch export, UI (group 5)

- **The import target is a scene setting.** `sub_scene_properties.anim_import_layer_target` is used by every import operator, rather than a property on each operator. `import_animation_file` is the single choke point, wrapped in `data_layers.layered_import`.
- **AL's frame range.** AL fits non-custom layers to `0 … scene end + 10` and writes `strip.frame_end` directly. Changing a strip's range makes AL's handler open a "custom frame range" dialog (which errors headless). So `set_layer_action` keeps the layer's existing timing, including `frame_end`, and only fits to the action range for custom-range or non-AL strips.
- **AL renames layers and tracks after their actions** (auto-rename), so `snapshot` restores tracks by position when the stack kept its shape, and restores AL item names and actions too.
- **The switcher's rest-pose reset timer skips layered armatures.** With NLA on, bones animated only by other layers would otherwise snap to rest.

## Pose tools (group 6)

- **Offsets come from Blender's NLA keyframe remapping,** not our own math. In tweak mode, `keyframe_insert` on an Add/Subtract/Combine strip is solved so that the combined value equals the property value. That requires tweak mode on the active layer.
- **AL ties item `lock` to tweak mode.** Its handler exits tweak mode while the active item is locked, and locks items when not tweaking. Entering tweak mode ourselves means unlocking the active item for the duration.
- **Entering tweak mode through RNA leaves `animation_data.action_slot` on the previous action's slot.** AL's handler copies it onto the strip, and Blender rejects it with "This slot does not belong to the assigned Action". `enter_tweak()` syncs the slot from the tweaked strip.
- **`layer_edit_session` writes back every keyed frame of a changed channel.** Writing only the frames the tool changed leaves an Add layer with sparse keys, which extrapolates the offset over untouched frames.
- **Three-layer IK→FK bake on the benchmark rig** (`test_anim_layers_ik_bake_blender.py`): worst FK drift is 5.7e-05 over 16 bones and 24 frames, on both 4.4 and 5.2.
- **Upper-layer actions are excluded from Mirror All and the animation switcher** (`upper_layer_actions`). They hold offsets, not poses: an Add layer's scale offset is 0, which Mirror All cannot invert.
- **Pre-existing, not layer-specific:** Mirror All walks every action in the file that matches the armature, so any stray action with zero-scale keys still makes it fail.
- **Export warns about object-mode transform keys on upper layers,** the same way it already did for the assigned action.

## Fixes after first use

- **Import onto an IK rig placed nothing.** `layered_import` runs the importer in plain mode (AL paused, NLA off, the new action assigned), but AL was still "on". The IK refresh inside the import (`ik_channels.match` → `layer_edit_session`) therefore treated the rig as layered and wrote back through `write_pose_to_active_layer`. That entered tweak mode on an AL layer and cleared the imported action, so the import found no action to place, for both Base and New Layer. `plain_scope(obj)` now makes `anim_layers_enabled()` false for an object while `layered_import`, `plain_action_mode` or the flattened part of `layer_edit_session` holds it, and data-layer sync skips it too. Covered by `test_anim_layers_ik_import_blender.py`.
- **IK Tools made rig-widget controls** (not AL-specific). `create_controls` styled the controls with Animation Rig widgets whenever the armature carried `sub_animation_rig`. That flag stays on a rig that once had the Animation Rig, and the IK/FK sync handler sets it on any IK rig that isn't yet marked independent, a window `create_controls` left open.
  - `create_controls` now pauses that handler while it builds, never styles, and marks its controls `sub_ik_plain`.
  - `style_ik_controls` skips plain controls unless `include_plain`, which only Create Animation Rig and Add IK pass, clearing the mark.
  - Covered by `test_ik_tools_plain_controls_blender.py`.

## Opt-in setting

- **Off by default.** `anim_layers_compat.integration_setting()` gates the layer features. While it is off, `anim_layers_enabled()` is False, so tools, import and export treat layered objects as plain ones. The layer panel, popup and data-layer sync are hidden too, and `data_layers.sync()` leaves companion tracks untouched; export calls it, and it would otherwise strip them.
- **What stays on regardless.** Pausing AL (`paused`, `maybe_paused`, `snapshot`) and stack-evaluated export (`needs_stack_eval`) depend only on AL being present, because AL's own tracks are unmuted NLA tracks either way.
- **Where the value lives.** The choice is stored in the add-on's JSON state file (`source/core/user_state.py`, shared with the updater), not in add-on preferences, which persist only when Blender's preferences are saved. The preference property reads and writes it through get/set.
- **One-time prompt.** `anim_layers_prompt.py` shows it at startup or on file load when AL is enabled and neither `anim_layers_prompted` nor a stored setting exists.
  - **It waits for the splash.** Blender doesn't expose whether the splash is open. `startup_gate.py` marks it open from a draw hook on `WM_MT_splash` / `WM_MT_splash_quick_setup` (which only fires when the splash is built). It marks it closed on Esc, on a mouse press outside the centered splash rectangle, or on `load_post`. A pass-through modal watcher sees those presses before any popup. The updater's startup popups wait on the same gate, and on the prompt.
  - **Centering.** Dialogs open at the cursor, so `invoke` warps the cursor (offset measured from screenshots, scaled by the UI scale), opens the dialog and warps it back. `system.ui_scale` is 0 in background mode, so `startup_gate.ui_scale()` falls back.
  - **An answer is required.** Esc or a click outside reopens it. On Blender 5.1+ both answers are `template_popup_confirm` buttons with `cancel_text=""`, so there is no cancel button. Blender 5.0 and older still draw "Cancel" for an empty `cancel_text`, so there "No Thanks" is the cancel button. A watcher restarted after the dialog opens (handlers added later see events first) records the last press, and `cancel()` treats a press on the dialog as "No Thanks".
  - **Blender calls `cancel()` after confirm buttons too.** So the reopen timer re-checks whether an answer was recorded before showing it again.
- **Tests.** `F.register_anim_layers()` turns the integration on; pass `integration=False` to test the off state (`test_anim_layers_preference_blender.py`).
