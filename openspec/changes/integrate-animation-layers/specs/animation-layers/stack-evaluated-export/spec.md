# Spec Delta

## Purpose

Makes every `.nuanmb` export contain the animation Blender actually shows: the combined result of all unmuted NLA layers, not just one assigned action.

## ADDED Requirements

### Requirement: Bone transforms export from the evaluated stack
When an armature has NLA enabled with at least one unmuted NLA track, or Animation Layers is on for it, the exporter SHALL export bone transforms as evaluated by Blender at each exported frame. That includes every unmuted track with its blend mode, influence (including animated influence), strip timing and repeat. The exporter SHALL NOT export only the F-curves of the currently assigned action.

#### Scenario: Additive layer on top of a base
- **WHEN** an armature has a Replace base layer and an unmuted Add layer offsetting one bone, and the user exports
- **THEN** the exported bone values at each frame equal the viewport pose at that frame, within float tolerance

#### Scenario: Active layer is not the base
- **WHEN** the active (tweaked) layer is an Add layer and the user exports
- **THEN** the export contains the combined pose, not the Add layer's offsets exported as absolute values

#### Scenario: Muted and solo layers
- **WHEN** a layer is muted, or another layer is soloed
- **THEN** the export excludes exactly the layers Blender excludes from evaluation

#### Scenario: Layers above the active one
- **WHEN** the user is editing a lower layer in tweak mode and higher layers are unmuted
- **THEN** the higher layers are included in the export

### Requirement: Material and visibility tracks export from the evaluated stack
Material track values and visibility track states on the armature data SHALL be exported as evaluated at each frame, including any companion data-block layers.

#### Scenario: Material value layered
- **WHEN** a material CustomVector is animated on the base data layer and offset on an Add data layer
- **THEN** the exported material track values equal the combined values shown in the viewport

#### Scenario: No layers
- **WHEN** the armature data has a single action and no NLA tracks
- **THEN** material and visibility export output is identical to the output before this change

### Requirement: Single-action exports are unchanged
When an object has no unmuted NLA tracks and Animation Layers is not on for it, export output SHALL be byte-identical to the output before this change.

#### Scenario: Plain action export
- **WHEN** an armature with one assigned action and no NLA tracks is exported
- **THEN** the `.nuanmb` file matches the file the previous version produced

### Requirement: Export leaves the scene unchanged
After an export finishes, fails or is cancelled, the object's assigned action, action slot, NLA enable state, tweak-mode state, Animation Layers on/off state, active layer, layer blend modes and current frame SHALL be the same as before the export.

#### Scenario: Export restores tweak mode
- **WHEN** the user exports while editing layer 2 in tweak mode
- **THEN** afterwards layer 2 is still the active layer, tweak mode is still on, and the timeline is on the same frame

#### Scenario: Export error
- **WHEN** an export raises an error partway through
- **THEN** the scene state is restored the same way as after a successful export
