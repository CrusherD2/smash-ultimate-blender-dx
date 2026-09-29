# Design

## Context

- **How Animation Layers (AL) stores its data.** Stock AL v2.2.10 registers `Object.als` (settings), `Object.Anim_Layers` (the layer list) and `Scene.AL_objects`. Each layer is NLA track *i*, holding one strip. The active layer is edited in NLA tweak mode. AL only layers `obj.animation_data`, or shape keys when `als.data_type == 'KEY'`.
- **AL's update machinery.** It runs through a `depsgraph_update_pre` handler (`check_handler`), a `frame_change_post` handler, and msgbus subscriptions owned by a module global in `subscriptions.py`. It exposes `subscriptions_remove()` and `subscriptions_add(scene)`.
- **AL turns itself off when NLA is disabled.** `check_handler` sets `als.turn_on = False` whenever `use_nla` is false. That is why `animation_scroll.apply_armature_action` (which sets `use_nla = False`) silently disables AL.
- **Turning AL off keeps only one action.** `turn_on = False` exits tweak mode, disables NLA and assigns the first unmuted track's action.
- **How the Smash exporter reads animation.**
  - Bone, material and visibility export reads F-curves from the assigned action with `fcurve.evaluate`.
  - Camera export already samples with `frame_set` and reads `camera.data.angle_y`, `clip_start` and `clip_end`.
  - `temporary_rig_bake` samples the live pose per frame into a temporary action before the F-curve exporter runs. It only runs when `needs_bake()` is true, and it currently turns AL off first.
- **Where Smash keeps material and visibility data.** Material and visibility tracks live on `armature.data.sub_anim_properties` and are keyed into an "`<obj> <action> SAP Data`" action on `armature.data.animation_data`. Visibility `value` is a `BoolProperty`.
- **The existing shim is mostly dead.** `anim_layers_compat.py` calls functions that don't exist in stock AL; see the proposal.

## Goals / Non-Goals

**Goals:**
- Export results come from Blender's own NLA evaluation. We never reimplement NLA blending math for export.
- One adapter module is the only code that knows AL's internals. Everything else goes through it.
- With no AL installed, and no NLA stack on the object, behavior and file output are unchanged.

**Non-Goals:**
- Modifying, patching, monkeypatching or bundling AL.
- Replacing AL's own UI, bake or merge features.
- Layering shape keys through the Smash paths (AL already handles shape keys itself).
- Per-motion saved layer stacks. This is a possible follow-up change.

## Decisions

### D1. Flatten by frame sampling, then reuse the existing exporter
When `needs_stack_eval(obj)` is true (AL on, or more than one unmuted NLA track), export runs in two phases:

1. **Sample.** With AL handlers paused and tweak mode exited, NLA stays enabled so the whole stack evaluates. Step each frame with `frame_set` and record `pose_bone` location, rotation and scale. Record `sub_anim_properties` values the same way (Blender writes evaluated animation back to the original data on frame change).
2. **Write and export.** Write the samples into temporary per-frame actions: one on the object, one on the data. Unassign NLA, then run the **unchanged** F-curve exporter on those actions, and restore everything afterwards.

`temporary_rig_bake` gets the same treatment: sample while the stack is live, write afterwards. It stops calling `bind_driving_action_for_bake`.

- **Why:** the `.nuanmb` format is sampled per frame anyway, so sampling integer frames loses nothing. Reusing the exporter keeps the single-action path byte-identical, because it doesn't take the new branch at all.
- **Alternative:** evaluate NLA ourselves from F-curves (strip timing, repeat, extrapolation, influence, quaternion Combine). It would be faster, but it duplicates Blender's evaluator and would drift from what the viewport shows. Rejected.
- **Alternative:** use AL's Merge/Bake operator. It's destructive, depends on UI context, and "Only selected Bones" defaults to on. Rejected.

### D2. Adapter module replaces the shim
`source/extras/anim_layers_compat.py` is rewritten in place so existing imports keep working. It provides:

- **`detect()`** → package name, version, and the feature set present. The package comes from `Object.bl_rna.properties['als'].fixed_type.__module__`, which works for a legacy add-on or an extension under any name. The result is cached, keyed on whether that RNA property is still registered.
- **`paused()`** → calls `subscriptions_remove()`, and `subscriptions_add(scene)` on exit, but only if AL's `check_handler` was in `depsgraph_update_pre` beforehand.
  - If those functions are missing, fall back to removing handlers whose `__module__` belongs to the AL package. The fallback can't reach msgbus subscriptions, so it logs that.
  - It also pauses Smash's own data-layer sync handler (D3).
- **`snapshot(obj)`** → a context manager that records and restores:
  - action, slot, `use_nla` and `use_tweak_mode`
  - `als.turn_on` and `als.layer_index`
  - every strip's blend type, influence and mute state
  - `Anim_Layers[i]` mute and solo flags
  - the scene frame

  Restoring runs in `finally`. Every temporary change in D1, D5, D6 and D7 happens inside a snapshot.
- **Layer operations.** `layers(obj)`, `active_index(obj)`, `set_layer_action(obj, i, action)` (assigns `Anim_Layers[i].action`, so AL's own `load_action` callback fixes the strip), and `add_layer(obj, name)` (runs `anim.add_anim_layer` under `context.temp_override(object=obj, active_object=obj)`).
- **`panel_id()`** → the registered `ANIMLAYERS_PT_VIEW_3D_List` class name, if present. The UI draws it with `layout.popover(panel=...)`.
- **Removed:** `make_pose_additive_on_active_layer`, `prepare_absolute_keys_on_layer`, and the `draw_embedded_ui` lookup.
- **`bind_driving_action_for_bake` is replaced** by D7's write-target helper. Its callers are migrated one by one.

- **Why:** everything goes through RNA properties AL registers plus two module functions. That is the smallest surface that can break, and each piece is feature-detected.
- **Alternative:** vendor a patched AL. Rejected: it's a paid product and updates would wipe the patch.

### D3. Companion data layers on `obj.data` (Smash-owned, AL untouched)
For each AL layer *i*, Smash keeps companion NLA track *i* on `obj.data.animation_data`:
- on armatures, it holds the layer's SAP action (material and visibility);
- on cameras, it holds the lens action.

Companion tracks are named `SUB <layer name>` and tagged with a custom property (`sub_layer_uid`) that is also stored on the AL layer item. That way matching survives renames and reorders.

**Sync (object → data):** order, mute, solo, influence (static and animated), blend type and frame range are mirrored. The active AL layer's companion strip is put into tweak mode, so keys inserted on data properties land in that layer's data action. Sync is triggered by:
- a `depsgraph_update_post` handler that compares a signature of the layer state and skips unchanged objects;
- explicit calls before export, before import, and in `save_pre`.

*(Implementation notes:)*
- No msgbus subscription was needed; the signature check makes the handler cheap.
- AL rebuilds its layer items when it moves a layer, which drops the stored uid. Companions are therefore re-matched by stored uid, then by layer name (AL keeps names unique), then by order.
- AL keeps all of its NLA tracks locked and expresses a locked layer by leaving tweak mode, so companion tracks stay unlocked and routing follows AL's tweak state.

- **Why:** the user chose this over patching AL. It survives AL updates, it's code we own and can test, and the same mechanism covers armature material/visibility data and camera lens data.
- **Alternative:** patch AL to add a third data type. Rejected: AL assumes "not object means shape keys" in many places, and every update would wipe the patch.
- **Known gap:** AL's "View all keyframes" won't show data channels. This is documented in the UI tooltip.

### D4. Visibility override semantics
Visibility entries are `BoolProperty`.

**Spike result (task 1.1, pinned by `tests/test_nla_discrete_bool_blender.py` on 4.4.3 and 5.2.1):** Blender does *not* treat bools as discrete in the NLA. It blends them as numbers and truncates:
- Add, Subtract and Combine strips never change a bool.
- A Replace strip at any partial influence lets `False` win.

So the fallback is used:
- **Base layer:** visibility stays in the layer's SAP action.
- **Every non-base layer** also gets a `SUB <layer> [vis]` companion track. It always uses Replace. Its strip influence is the layer's influence sampled per integer frame and snapped to 0 or 1 at 0.5, stored as CONSTANT keys. *(Implementation note: a driver was planned, but a driver on NLA strip influence is evaluated after the NLA stack has already used the value.)*
- **Keying routing:** Blender can only tweak one strip per animation-data block. Keys are inserted into the layer's SAP action as usual, and sync then moves any `vis_track_entries` F-curves on a non-base layer into that layer's `[vis]` action.

### D5. Import, switcher and batch export go through layer targets
- **Import.** When AL is on:
  - New operator properties: `layer_target: {'BASE', 'NEW'}`, defaulting to `BASE`.
  - Bone, SAP and camera actions are assigned with `set_layer_action`, or with `add_layer` followed by `set_layer_action`. The data side is assigned through the D3 companion track.
  - Direct `assign_action` stays for the AL-off path.
- **`animation_scroll.apply_armature_action`.** When AL is on, it calls `set_layer_action(obj, 0, action)` and does not touch `use_nla`.
- **Batch export (user-chosen default: the action alone).** For each item:
  - inside `snapshot`, set the base layer's action;
  - mute all other layers unless the new `anim_batch_apply_layers` option is on;
  - flatten (D1) and export.

  With plain NLA and no AL, "action alone" means `use_nla = False` during each item. That matches today's output.

### D6. Camera and Object mode
- AL already layers `obj.animation_data` in Object mode for any object type, so no AL-side work is needed.
- Camera export already samples with `frame_set`, so once D1's snapshot and tweak-exit wrap it, layered transforms are correct. Lens values come through D3.
- The camera import site uses D5.
- UI: the AL popover and the data-layer status are drawn in the camera animation panel as well as the armature panel.

### D7. Pose tools: absolute pose → layer keys
- **`write_pose_to_active_layer(context, obj, frame_values)`** keys absolute values into the active AL layer so that the layers up to and including it combine to exactly those values.
  - It puts the active layer in tweak mode (unlocking AL's item for the block) and inserts keys with `keyframe_insert`.
  - Blender's NLA keyframe remapping then solves the key: Replace layers get the value as it is; Add, Subtract and Combine layers get the offset (Combine solves quaternions as a whole).
  - We never reimplement the blend math, and the blend type is never changed.
  - Unmuted layers above the active one that animate the same channels are returned and reported.
- **`layer_edit_session(obj, context)`** replaces `bind_driving_action_for_bake` for every single-action tool (IK bake/match, FK→IK, bulk IK, component matching and workflow, rig tools).
  - Without layers, it behaves exactly like the old binding.
  - With AL on, it flattens the evaluated stack into a temporary plain action (NLA off, AL paused), the environment the tools and their fast paths expect. The tool runs unchanged.
  - Every channel the tool changed is then written back into the active layer with `write_pose_to_active_layer`, on every frame it is keyed; an offset layer keyed only on the changed frames would extrapolate. The temporary action is deleted.
- **Mirror-all and reset** transform whole actions in place, so they run in `plain_action_mode` (AL paused, NLA off, active layer's action bound, everything restored).
- **Idle pose** writes through `write_pose_to_active_layer` and pauses AL while posing (AL's handler otherwise re-evaluates the animation over the pose being set).

*(Implementation note: the design first planned computing offsets ourselves from the stack evaluated below the active layer. Blender's own remapping does this exactly and handles every blend type, so it is used instead.)*

### D8. Export Doctor checks
- New `SCOPE_ANIM` checks in `doctor/checks.py`: `anim_layers_combined` (Info), `anim_layer_range` (Warning) and `anim_data_layers_sync` (Warning).
- The last one registers a safe fixer that runs the D3 sync.

### D9. Testing
- **Plain NLA fixtures (no AL needed).** They run under `tests/run_blender_test.py` and build NLA tracks directly. Expected values are **analytic**: for example, the base keys `x = frame` and an Add layer keys `x = 10`, so the expected result is `frame + 10`. We don't compare against our own sampling, because that would let the test oracle do the work.
- **Round trip.** The exported `.nuanmb` is read back with `ssbh_data_py` and compared.
- **Byte-identical regression.** A single-action export is compared against a baseline file generated before the change.
- **AL-dependent tests.** These read `SUB_ANIM_LAYERS_PATH` (the AL folder), add its parent to `sys.path` and call `register()` inside the isolated profile. They skip with a message when the variable is unset.

## Risks / Trade-offs

- **[Frame-stepping is slow on long clips or heavy rigs]** → Only used when `needs_stack_eval` is true. `ik_match_fast.suspend_viewport_handlers()` and the existing `Progress` cancel stay in place, and sampling reuses the rig-bake loop so there is one frame pass, not two.
- **[AL renames `subscriptions_remove`/`add` or its RNA properties]** → Features are detected individually, only the affected feature turns off, and a one-time version warning appears. The adapter is the only file to update.
- **[Our sync handler fights AL's handler, or the user's manual NLA edits on `obj.data`]** → Sync only touches tracks tagged `sub_layer_uid`, never untagged tracks. It is throttled, and it is paused inside `paused()`.
- **[Exiting and re-entering tweak mode loses the user's NLA editor selection or the tweaked strip]** → `snapshot` records strip selection and the tweaked track, and restores them in the same order AL uses.
- **[Behavior change: unmuted non-AL NLA tracks now get exported]** → Doctor's `anim_layers_combined` Info lists the tracks before export. A CHANGELOG entry covers it.
- **[Discrete-channel assumption (D4) is wrong]** → The spike runs first, and the fallback is already designed.
- **[Slotted actions (Blender 4.4+)]** → Temporary and companion actions get slots through the existing `ensure_action_slot`, and `snapshot` restores slots.

## Migration Plan

- The change is additive and there is no data migration. Existing `.blend` files without AL or NLA stacks behave the same.
- Companion data tracks are created lazily, the first time AL is on for an object that has data animation.
- Rollback: revert the change. Leftover `SUB <layer>` tracks are ordinary NLA tracks and can be deleted by hand, or with a "Remove data layers" operator added in this change.

## Open Questions

- Which AL versions go in the tested range beyond 2.2.10? This depends on which releases are available to test, and only changes the version constant.
