# Proposal

## Why

Animation Layers (a paid third-party add-on) stores each layer as an NLA track and edits the active one in NLA tweak mode. The Smash add-on assumes a single action per animation. The `.nuanmb` exporter reads F-curves straight from `animation_data.action`, so a layered animation exports only its active layer. The rig bake turns Animation Layers off before sampling, which collapses the stack.

The existing shim, `source/extras/anim_layers_compat.py`, calls three functions: `pause_subscriptions`, `draw_embedded_ui` and `convert_pose_to_additive_offsets`. None of them exist in the stock add-on (v2.2.10). The rig-rebuild crash guard, the embedded panel and the additive pose convert therefore all silently do nothing.

Users who own Animation Layers currently get broken exports and no crash protection, even though the viewport looks correct.

## What Changes

- **Export the evaluated stack.** Bone, material, visibility and camera tracks are exported from the NLA stack as it is evaluated (all unmuted layers, with their blend modes and influence), not from one action. This applies with or without Animation Layers installed.
- **Replace the shim with an adapter for the stock add-on.**
  - Detect the add-on from its registered RNA types, so it is found whether installed as a legacy add-on or an extension, and gate on tested versions.
  - Pause and resume through its real `subscriptions_remove` / `subscriptions_add`.
  - Load actions into layers through `Anim_Layers[i].action`.
  - Show its own panel as a popover.
  - Restore every layer setting the adapter changes.
  - Remove the calls to functions that don't exist.
- **Add companion data-block layers.** Data on `obj.data` gets layers that mirror the Animation Layers layer list: Smash material and visibility tracks (`armature.data`) and camera field of view and clip planes (`camera.data`). Animation Layers itself only layers object animation and shape keys.
- **Support Object mode and cameras.**
  - Layered object-level animation (cameras, or any object) works with the Smash import, export and batch-export paths.
  - The Smash layer controls appear for cameras as well as armatures.
- **Make workflows layer-aware.**
  - Importing a `.nuanmb` can target the base layer or a new layer.
  - The animation switcher no longer disables Animation Layers as a side effect.
  - Tools that compute absolute poses (IK bake, FK→IK, idle poses, mirror) write to the base layer or as offsets relative to the layers below. They no longer switch the user's Add layer to Replace.
  - Batch export handles layered animations.
  - New Export Doctor checks cover layered animations.
- **Behavior change:** exporting an armature whose NLA stack has more than one unmuted track now exports the combined result instead of the single assigned action. This matches what the viewport shows. Unmuted NLA tracks that were only kept for reference (not meant for export) will now be included.

## Capabilities

### New Capabilities
- `animation-layers/stack-evaluated-export`: Export of bone, material, visibility and camera tracks from the evaluated NLA stack.
- `animation-layers/addon-adapter`: Detection of the stock Animation Layers add-on, handler pause/resume, layer action loading, UI embedding and restoring settings the adapter changes.
- `animation-layers/data-block-layers`: Companion NLA layers on `obj.data` (material/visibility tracks, camera lens data) mirrored from the Animation Layers layer list.
- `animation-layers/object-camera-layers`: Layered object-level and camera animation through the Smash import, export, batch-export and UI paths.
- `animation-layers/layer-aware-workflows`: Layer targeting for import, the animation switcher, pose-computing tools and batch export, plus Doctor checks.

### Modified Capabilities
None. The project has no existing specs.

## Impact

- **Code:**
  - `source/extras/anim_layers_compat.py`: rewritten as the adapter.
  - `source/anim/export_anim.py`: bone, material/visibility and camera export, plus batch export.
  - `source/extras/rig_export.py`: `needs_bake`, `temporary_rig_bake`.
  - `source/anim/import_anim.py`: action assignment at the bone, SAP and camera import sites.
  - `source/extras/animation_scroll.py`
  - `source/extras/apply_ik_animation.py`, `fk_to_ik.py`, `bulk_ik.py`, `idle_pose_library.py`, `mirror_animation.py`, `reset_animation.py`
  - `source/extras/misc_panel.py`
  - `source/doctor/checks.py`
  - `source/blender_property_extensions.py`: new properties.
- **Dependencies:** Animation Layers stays optional and is never bundled or modified. With the add-on absent, the NLA-evaluation behavior still applies and every add-on-specific feature is inert.
- **Tests:**
  - New headless tests built from plain NLA tracks through `tests/run_blender_test.py`.
  - Adapter tests that run only when a local Animation Layers install is found, and skip otherwise.
- **Docs:** README "Animation Layers" section, CHANGELOG.
