# Tasks

## 1. Spikes and baselines

- [x] 1.1 Spike D4: in a headless test, key a `BoolProperty` on a Replace base strip and on an Add strip at influence 0.4 and 0.6. Record whether Blender treats the value as discrete (override at ≥ 0.5) on Blender 4.4 and 5.x. Verify: results written to `docs/dev/anim-layers-notes.md`, and D3 stays single-track or switches to the two-track fallback accordingly
- [x] 1.2 Generate baseline `.nuanmb` files for the single-action paths: armature bones plus material/visibility, and camera, on an existing test fixture. Commit them under `tests/fixtures/anim_layers_baseline/`. Verify: a re-export on the current code matches the baselines byte-for-byte
- [x] 1.3 Add AL test support: a helper that reads `SUB_ANIM_LAYERS_PATH`, adds its parent to `sys.path` and registers AL inside the isolated profile, or prints SKIP. Verify: a trivial test reports SKIP without the variable, and PASS with it pointing at the local AL 2.2.10 install

## 2. Adapter (`anim_layers_compat.py`)

- [ ] 2.1 Implement `detect()`: find the package from RNA, read the version, record which features are present, cache the result, and show a one-time warning for untested versions. Verify: an AL test reports package and version; with AL absent every feature reports absent and nothing raises
- [ ] 2.2 Implement `paused()`: `subscriptions_remove`/`subscriptions_add` restored only if the handlers were active before, plus the fallback that removes handlers by module. Verify: an AL test checks `check_handler` is absent inside the block and present after; when no AL objects exist, it stays absent after
- [ ] 2.3 Implement `snapshot(obj)`, restoring on success and on exception. Verify: a plain-NLA test and an AL test change every recorded field inside the block, raise, and confirm each field is restored
- [ ] 2.4 Implement `layers`, `active_index`, `set_layer_action`, `add_layer` and `panel_id`. Verify: an AL test sets layer 0's action, adds a layer, and confirms AL stays on with the NLA strips updated
- [ ] 2.5 Point every existing `anim_layers_paused()` caller at `paused()` (keep the old name as an alias). Remove `draw_embedded_ui`, `make_pose_additive_on_active_layer` and `prepare_absolute_keys_on_layer`, and flag their call sites for group 6. Verify: `grep` finds no reference to the removed names, and `test_addon_registration_blender.py` passes

## 3. Stack-evaluated export

- [ ] 3.1 Add `needs_stack_eval(obj)` (AL on, or more than one unmuted NLA track) and extend `needs_bake()` with it. Verify: unit cases for no animation data, a single action, one NLA track, two tracks, and AL on
- [ ] 3.2 Rework `temporary_rig_bake` to sample with the stack live (inside `paused()` and `snapshot`, tweak mode exited) and to sample `sub_anim_properties` into a temporary data action. Drop `bind_driving_action_for_bake` there. Verify: a plain-NLA fixture with base `x = frame` and Add `x = 10` exports `frame + 10` for every frame, read back with `ssbh_data_py`
- [ ] 3.3 Route bone, material and visibility export through the flattened actions when `needs_stack_eval` is true. Verify: tests for Add, Combine, muted, solo'd and animated-influence layers, including layers above an active tweaked layer, all match analytic expectations
- [ ] 3.4 Wrap camera export in `snapshot` with tweak mode exited. Verify: a layered camera transform fixture matches analytic values
- [ ] 3.5 Regression check. Verify: the baselines from 1.2 still match byte-for-byte, and the scene state after an export (including a forced error) equals the state before it

## 4. Companion data layers

- [ ] 4.1 Create and tag companion tracks (`sub_layer_uid` on both the AL layer item and the NLA track) for armature SAP data and camera lens data, created lazily. Verify: an AL test turning AL on for an armature with material tracks finds one tagged companion track per layer
- [ ] 4.2 Sync order, mute, solo, lock, influence, blend type and frame range, plus active-layer tweak routing. Trigger it from msgbus, the throttled depsgraph handler, export/import and `save_pre`. Only touch tagged tracks. Verify: an AL test adds, removes, reorders, renames and mutes layers and checks the companion tracks match after each step, with untagged tracks left alone
- [ ] 4.3 Route keys on data properties to the active layer. Verify: an AL test keys a CustomVector with layer 2 active and finds the key only in layer 2's data action
- [ ] 4.4 Visibility override, following the 1.1 outcome. Verify: a mesh keyed hidden on an Add layer at full influence is hidden in both the viewport and the export
- [ ] 4.5 Add a "Remove data layers" operator. Verify: running it deletes only tagged tracks, and a re-export matches an export with no data layers

## 5. Import, switcher, batch export, cameras

- [ ] 5.1 Add `layer_target` (`BASE`/`NEW`) to armature and camera import, used when AL is on, with SAP and lens actions going to the companion layer. Verify: AL tests for base import (other layers kept, AL still on) and new-layer import (named after the motion, placed on top)
- [ ] 5.2 Make `animation_scroll.apply_armature_action` layer-aware. Verify: an AL test scrolls to the next animation and AL is still on, layer 0 holds the new action and layer 1 is unchanged
- [ ] 5.3 Batch export: add the `anim_batch_apply_layers` option (off by default), mute the other layers per item, restore afterwards. Verify: default output equals single-action exports of each item, the opt-in output includes the extra layer, and the scene is restored
- [ ] 5.4 UI: add the AL popover and data-layer status to the armature and camera animation panels, and remove the old embedded block from `misc_panel.py`. Verify: the panels draw without errors with AL present and absent (headless draw test through `bpy.types.Panel` `draw` with a stub layout)

## 6. Layer-aware pose tools

- [ ] 6.1 Implement `write_pose_to_active_layer` (absolute keys for base/Replace; Add, Subtract and Combine offsets computed against the stack below the active layer; a warning when layers above animate the same bones). Verify: plain-NLA tests for each blend type check that the combined pose equals the target within tolerance and that the blend type is unchanged
- [ ] 6.2 Migrate `idle_pose_library`, `mirror_animation` and `reset_animation`. Verify: an idle pose on an Add layer yields the target combined pose with the layer still Add
- [ ] 6.3 Migrate the IK paths: `apply_ik_animation`, `fk_to_ik`, `bulk_ik`, `ik_channels` bake and match, `component_matching`, `component_workflow`, `rig_export`. Verify: the existing IK tests pass, and a new three-layer IK bake reproduces the combined motion with the other layers' actions unchanged
- [ ] 6.4 Remove `bind_driving_action_for_bake` once nothing calls it. Verify: `grep` finds no callers and the full `tests/run_blender_test.py` suite passes

## 7. Export Doctor

- [ ] 7.1 Add the `anim_layers_combined` (Info), `anim_layer_range` (Warning) and `anim_data_layers_sync` (Warning, with a safe sync fixer) checks. Verify: doctor tests trigger each check on a fixture, and "Fix Safe Issues" clears the sync warning

## 8. Docs and release

- [ ] 8.1 Update the README "Animation Layers" section (supported versions, data layers, override semantics, the batch option) and add CHANGELOG entries, including the behavior change for unmuted NLA tracks. Verify: `tests/test_changelog.py` passes
- [ ] 8.2 Manual check in the interactive Blender (sync the install copy first): layer a vanilla motion plus a material tweak plus a camera shake, export, and load in-game or in ssbh_editor. Verify: the result matches the viewport and notes are added to `docs/dev/anim-layers-notes.md`
