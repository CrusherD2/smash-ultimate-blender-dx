# Spec Delta

## Purpose

Lets the Smash add-on work with the unmodified, user-owned Animation Layers add-on, using only features that add-on actually provides, and do nothing when it is absent.

## ADDED Requirements

### Requirement: Detection works for any install type
The Smash add-on SHALL detect Animation Layers whether it is installed as a legacy add-on or as an extension, and under any package name. It SHALL report the detected version.

#### Scenario: Legacy add-on install
- **WHEN** Animation Layers is enabled from the legacy add-ons folder
- **THEN** the Smash add-on detects it and reports its version

#### Scenario: Not installed
- **WHEN** Animation Layers is not installed or not enabled
- **THEN** every Animation Layers-specific control is hidden and every Animation Layers-specific step is skipped, with no errors

### Requirement: Untested versions warn instead of failing
If the detected Animation Layers version is outside the tested range, the Smash add-on SHALL still attempt integration and SHALL show a one-time warning naming the detected and tested versions. A missing expected function or property SHALL disable only the feature that needs it.

#### Scenario: Newer version
- **WHEN** a newer, untested Animation Layers version is enabled
- **THEN** the user sees a single warning and all features whose dependencies are present keep working

### Requirement: Rig edits pause Animation Layers
Operations that rebuild armatures or constraints SHALL suspend Animation Layers' update handlers and message-bus subscriptions for their duration, and restore them afterwards only if they were active before.

#### Scenario: IK rig creation with layers on
- **WHEN** the user creates IK controls on an armature with Animation Layers on
- **THEN** the Animation Layers handlers are not registered while the rig is rebuilt, and are registered again afterwards

#### Scenario: Handlers were already off
- **WHEN** no object in the file uses Animation Layers and a rig operation runs
- **THEN** the handlers are not registered afterwards either

### Requirement: Settings the adapter changes are restored
Any Animation Layers setting or layer property the Smash add-on changes temporarily (on/off state, active layer, blend type, tweak mode, NLA enable state) SHALL be restored when the operation ends, whether it succeeds, fails or is cancelled.

#### Scenario: Blend mode survives a bake
- **WHEN** the active layer uses Add and the user runs an IK bake
- **THEN** afterwards the layer still uses Add

### Requirement: Layer panel is reachable from the Smash UI
When Animation Layers is detected, the Smash animation panel SHALL offer access to the Animation Layers layer list without the user switching sidebar tabs.

#### Scenario: Open the layer list
- **WHEN** Animation Layers is enabled and the user expands the Animation Layers entry in the Smash panel
- **THEN** the Animation Layers layer list is shown and usable
