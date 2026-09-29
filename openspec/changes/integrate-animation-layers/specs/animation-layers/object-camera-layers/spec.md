# Spec Delta

## Purpose

Supports layered Object-mode animation, mainly cameras, through the Smash camera import, export, batch export and UI, the same way armature animation is supported.

## ADDED Requirements

### Requirement: Layered camera export
Camera `.nuanmb` export SHALL export the camera's transform, field of view, near clip and far clip as evaluated at each frame from all unmuted object layers and camera-data companion layers.

#### Scenario: Camera shake on an Add layer
- **WHEN** a camera has a base move layer and an Add layer with shake keyed in Object mode
- **THEN** the exported transform track matches the camera's viewport transform at every frame

#### Scenario: Zoom on a layer
- **WHEN** the field of view is keyed on a non-base layer
- **THEN** the exported FieldOfView track matches the combined viewport value

### Requirement: Layered camera import
Importing a camera `.nuanmb` onto a camera with Animation Layers on SHALL put the transform animation into the chosen layer, and the lens animation into that layer's companion data layer, without turning Animation Layers off.

#### Scenario: Import into base layer
- **WHEN** the user imports a camera animation with the base layer as the target
- **THEN** the base layer's action is replaced by the imported one, other layers are kept, and Animation Layers stays on

### Requirement: Layer controls for non-armatures
The Smash UI SHALL show the Animation Layers access and data-layer status for cameras, and for any other object type the Smash exporter supports, not only for armatures.

#### Scenario: Camera selected
- **WHEN** the active object is a camera and Animation Layers is enabled
- **THEN** the Smash camera animation panel shows the layer controls

### Requirement: Object-level layers on armatures are reported, not dropped silently
Keys on an armature's object-level transform, on any layer, SHALL produce the same warning the exporter already gives for a single action: they are not exported.

#### Scenario: Armature object keyed on a layer
- **WHEN** the armature object's location is keyed on an Add layer and the user exports
- **THEN** the user gets the object-transform warning and bone export is unaffected
