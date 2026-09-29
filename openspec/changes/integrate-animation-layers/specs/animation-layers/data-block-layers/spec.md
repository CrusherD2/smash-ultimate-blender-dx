# Spec Delta

## Purpose

Extends layering to animation stored on an object's data, which Animation Layers itself does not layer: Smash material and visibility tracks on armatures, and field of view and clip planes on cameras.

## ADDED Requirements

### Requirement: Data layers mirror the object's layer list
When Animation Layers is on for an object, the object's data SHALL have one companion layer per Animation Layers layer, kept in the same order with the same name, mute, solo, lock, influence, blend type and frame range. Adding, removing, reordering or renaming a layer SHALL update the companion layers the next time the Smash add-on syncs; this SHALL happen at least before any keyframe insert, export or save.

#### Scenario: Adding a layer
- **WHEN** the user adds a layer in Animation Layers on an armature that has material tracks
- **THEN** a matching companion layer exists on the armature data before the next keyframe is inserted

#### Scenario: Muting a layer
- **WHEN** the user mutes layer 2
- **THEN** material and visibility values from companion layer 2 stop affecting the viewport and the export

#### Scenario: Animation Layers turned off
- **WHEN** the user turns Animation Layers off for the object
- **THEN** the data layers are kept and their evaluation is disabled the same way Animation Layers disables object layers

### Requirement: Keys land in the active layer's data action
Keyframes inserted on material tracks, visibility tracks or camera lens properties while Animation Layers is on SHALL be written to the companion layer matching the active Animation Layers layer.

#### Scenario: Keying a material value on layer 2
- **WHEN** layer 2 is active and the user keys a CustomVector on a material track
- **THEN** the key is in layer 2's data action and the base data action is unchanged

### Requirement: Visibility layers override
Visibility values are on/off. A visibility value from a non-base layer SHALL override the value from the layers below whenever that layer's effective influence is at least 0.5, regardless of the layer's blend type. The UI SHALL state that visibility layers override rather than add.

#### Scenario: Hide a mesh on an Add layer
- **WHEN** the base layer shows a mesh and an Add layer at full influence keys it hidden
- **THEN** the mesh is hidden in the viewport and in the export

### Requirement: Works without patching Animation Layers
Data-block layers SHALL work with an unmodified Animation Layers install. The Smash add-on SHALL NOT edit, replace or monkeypatch Animation Layers' files or functions.

#### Scenario: Animation Layers updated
- **WHEN** the user updates Animation Layers to a new release that keeps the same layer properties
- **THEN** data-block layers keep working with no reinstall or re-patching step
