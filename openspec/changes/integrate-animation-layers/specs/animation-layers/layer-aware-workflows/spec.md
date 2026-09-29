# Spec Delta

## Purpose

Makes the Smash add-on's day-to-day animation workflows (import, switching animations, pose tools, batch export and Export Doctor) respect Animation Layers instead of disabling or overwriting it.

## ADDED Requirements

### Requirement: Import targets a layer
When Animation Layers is on for the target armature, importing a `.nuanmb` SHALL let the user choose between replacing the base layer's animation and adding the import as a new layer. Material and visibility data SHALL go to the matching companion data layer. The import SHALL NOT turn Animation Layers off.

#### Scenario: Import vanilla motion as base, then tweak
- **WHEN** the user imports a motion into the base layer, adds an Add layer and keys an offset
- **THEN** the base layer still holds the unmodified imported motion, and exporting produces the imported motion plus the offset

#### Scenario: Import as a new layer
- **WHEN** the user imports with "new layer" selected
- **THEN** a new Replace layer named after the motion is created above the existing layers and contains the imported animation

### Requirement: Switching animations keeps layers on
With Animation Layers on, the Smash animation switcher SHALL change the base layer's action. It SHALL NOT disable NLA evaluation or turn Animation Layers off.

#### Scenario: Scroll to the next animation
- **WHEN** the user scrolls to the next animation on an armature with two layers
- **THEN** the base layer shows the new animation, the other layers are kept, and Animation Layers is still on

### Requirement: Pose-computing tools respect the active layer
Tools that compute absolute poses (IK bake and match, FK→IK, Bulk IK, component matching, idle poses) SHALL do one of the following:
- write absolute keys when the active layer is the base or a Replace layer, or
- when the active layer is Add, Subtract or Combine, write offsets such that the layers up to and including the active one combine to the computed pose.

They SHALL NOT change the active layer's blend type. If unmuted layers above the active one animate the same bones, the tool SHALL warn that the final viewport pose will differ.

Tools that transform whole actions (Mirror All, Reset Bone Locations) SHALL transform each action in place and SHALL leave Animation Layers on, with the layer stack, blend types and tweak state as they were.

#### Scenario: Mirror all with layers
- **WHEN** the user runs Mirror All Loaded Animations on an armature with Animation Layers on
- **THEN** afterwards Animation Layers is still on and every layer keeps its action, blend type and mute state

#### Scenario: Idle pose on an Add layer
- **WHEN** the user applies an idle pose while an Add layer is active and no layers above it animate the posed bones
- **THEN** the combined viewport pose equals the idle pose, and the layer still uses Add

#### Scenario: Layer above overrides
- **WHEN** the user applies an idle pose on layer 1 while an unmuted Replace layer 2 animates the same bones
- **THEN** layer 1 receives the offsets and the user is warned that layer 2 overrides them

#### Scenario: IK bake with layers
- **WHEN** the user bakes IK to FK with three layers present
- **THEN** the baked FK motion reproduces the combined viewport motion, and the other layers' actions are unchanged

### Requirement: Batch export handles layered animations
Batch export of multiple actions from an object with Animation Layers on SHALL export each selected action as the base layer, with the other layers applied only if the user opts in. By default, each selected action exports alone. The scene's layers SHALL be restored afterwards.

#### Scenario: Default batch export
- **WHEN** the user batch-exports three actions from an armature with an extra Add layer, with the default options
- **THEN** each file contains only its own action, and afterwards the Add layer and the base action are as before

#### Scenario: Opt-in stacking
- **WHEN** the user enables "apply other layers" and batch-exports
- **THEN** each file contains that action combined with the other unmuted layers

### Requirement: Export Doctor reports layer issues
Export Doctor SHALL report, for each exported object:
- **Info:** when more than one layer will be combined on export, listing the layers.
- **Warning:** when an unmuted layer's frame range does not cover the export range.
- **Warning:** when data-block layers are out of sync with the object's layer list.

The out-of-sync warning SHALL come with a safe fix that syncs them.

#### Scenario: Short layer
- **WHEN** an Add layer's strip ends at frame 20 and the export range is 1–40
- **THEN** Export Doctor warns that the layer stops contributing after frame 20

#### Scenario: Out-of-sync data layers
- **WHEN** a layer was added in Animation Layers and data layers have not synced
- **THEN** Export Doctor warns, and "Fix Safe Issues" syncs them
