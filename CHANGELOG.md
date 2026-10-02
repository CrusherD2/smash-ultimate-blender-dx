# Changelog

Patch notes shown by the plugin's updater. When you bump `bl_info['version']` in
`__init__.py`, add a section for that version at the top:

    ## 4.8.1 - 2026-10-01
    - One short, user-facing line per change

The updater shows every section newer than the user's installed version, and
the "What's New" popup shows them once after the update installs. Sections
that aren't headed by a version number (like "Unreleased") are never shown.

## Unreleased
- The Model Export folder picker shows all its options again (which files to export, bone linkage, mesh weights, armature position, modifiers, shape keys, ignored meshes), alongside Convert Non-Smash Materials
- New preference: Enable Smash Viewport Engine Automatically (off by default) turns the Smash Viewport engine on when Blender starts and when you open a file. Also available in the Misc panel's Smash Viewport section
- Animations imported with Import Selected Animations are deselected afterwards; any that failed stay selected so you can retry
- Auto-import Default Eyelid is checked as soon as you browse to a model whose motion folder has a00defaulteyelid, without clicking the model first
- IK Tools always creates plain IK controls, even on an armature that once had an Animation Rig; only Create Animation Rig and Add IK apply rig widgets
- Importing onto a rig that already has IK works with Animation Layers on (it used to import nothing)
- The Animation Layers integration is opt-in: turn it on in Preferences > Add-ons (off by default). The first time Blender finds Animation Layers enabled, a popup explains the integration and asks whether to turn it on. It opens centered once the splash screen is closed, and stays until you choose. While it's off, crash protection and exporting what the viewport shows still apply
- Works with the Animation Layers add-on (if you own it): exported animations combine every unmuted layer, so the file matches the viewport, including material, visibility and camera animation
- Layered animation no longer exports just the layer you're editing, and IK/rig edits are protected from the Animation Layers crash again (the old integration relied on functions the released add-on doesn't have)
- Material/visibility tracks and camera lens values get layers that follow Animation Layers; visibility on an upper layer overrides the layers below
- Importing an animation with layers on replaces the base layer or adds a new layer, instead of switching Animation Layers off; scrolling through animations keeps your layers
- Batch export with layers on exports each action on its own, or combined with your other layers when "Apply Other Layers" is ticked
- Idle poses, IK bakes/matches, Bulk IK and component matching key the active layer so the result shows through Add/Combine layers; the layer's blend mode is no longer switched to Replace
- Export Doctor lists the layers being combined, warns about layers that don't cover the exported frames, and can re-sync material/visibility layers
- Behavior change: animation export now includes unmuted NLA tracks, since that's what the viewport shows. Mute reference tracks you don't want exported
- Model export can now write a flip.prc: select the vanilla flip.prc (next to update.prc) and custom bones, FLIP meshes and left/right materials are added with the right flip axes, so the fighter mirrors properly when facing left. Swing bones are only included when "Include Swing Bones" is ticked
- Startup popups (update available, What's New) wait until the splash screen is closed instead of opening on top of it
- New Loop & Transition Lab panel: rates how well a loop joins up, colors the worst bones in the viewport, flags visibility and material jumps at the loop point, and can fix the ends and match tangents
- Preview a loop repeated several times, or an A → B transition blended the way the game does it (or as a hard cut); exiting the preview restores your animation
- Dash → Run previews switch where `game_dash` enables Dash → Run. **Read from ACMD** finds that frame in the moveset's scripts, or in the base fighter's dumped scripts when the moveset doesn't override it
- New Aerial → Fall transition preset
- Previews of motions with the Move flag carry the fighter's position into the next motion (and into each repeat of a loop) instead of snapping back to the origin
- New "Split Bones / Vis" button in the Dope Sheet header: splits it into a Bones editor on top and a Visibility / Material editor below, with Align and Merge buttons. Material tracks start collapsed so Visibility stays in focus
- Export Doctor only reports on what you're exporting: animation exports check just the exported animations (no mesh warnings), model exports no longer warn about animations, and Animation Only checks the active action
- Open .nutexb / Replace with .nutexb: load Smash textures straight into an image (Image Editor > Image menu, the image node's sidebar, or the refresh button in Ultimate Material Data > Textures). Model export copies the original .nutexb through untouched unless you paint over it
- Textures imported with a model are copied through untouched on export too, so re-exporting a model no longer re-compresses every texture (much faster, and no quality loss). Changing an image's color space, or editing the .nutexb on disk, makes it re-encode
- Textures you paint over are re-exported in their original format (BC1, BC3, uncompressed...) and with the same mipmaps, instead of always BC7
- Imported and opened .nutexb textures get the color space the game actually reads them with (from the file's format), rather than one guessed from the texture's name or slot
- Copy-through keeps working after you move or copy the project folder: the source .nutexb is also found relative to the .blend, and a file with a new timestamp but the same contents still counts as unchanged
- .nutexb files that won't open in Blender (some mods ship files with impossible mipmap counts that the game still loads) are kept and copied through on export instead of being dropped
- Export Doctor checks textures: images with no pixel data, sizes that aren't multiples of 4 (these can't be compressed and were silently skipped), normal and PRM maps set to sRGB, color maps set to Non-Color, and unsupported color spaces. It also says how many textures will be copied through and how many re-encoded
- Long operations show a badge beside the cursor with the percentage, the count (e.g. 12 / 40), a progress bar and the current item. Turn it off with Show Progress Badge in the add-on preferences
- Press Esc to stop a batch (animation export and import, Mirror All, Bulk IK, retarget bakes) after the current item. Everything already finished is kept
- Stage Tools: Import / Export Render Folder loads a stage's whole render/ folder (light sets, reflection cube map, both SH grids, render_param.prc, color grading LUT). Export copies files you didn't change byte-for-byte
- Stage Tools: switch between light sets (light00, light01...), add or remove sets, and edit render_param.prc values in a searchable list
- Smash Viewport shows the stage's reflection cube map and color grading LUT, as SSBH Editor does
- Model export is about 15% faster: it no longer profiles itself unless "Print debug timing stats" is on
- Creating swing chains and collision shapes no longer freezes Blender for seconds while it saves their names to ParamLabels.csv
- The add-on can be disabled and enabled again without restarting Blender
- Model export puts your scene back as it was: hidden meshes stay hidden, Pose Position and the selection are restored, even if the export fails partway
- Model export never leaves a mix of new and old .numshb / .numdlb / .numatb files: if one can't be made or saved, the previous set is kept and the error says why
- Updates install the exact version the update check found, and an update that fails partway (a locked file, a full disk) leaves the add-on as it was instead of half-replaced
- Retargeting and swing presets you edit are no longer overwritten every time Blender starts; presets you haven't touched still update with the add-on
- The Retargeting panel warns when the separate Expy Kit add-on is also enabled, since the two conflict
- Ctrl+Z now undoes just the last step for 72 more tools (material conversion, swing shapes and chains, helper bone constraints, visibility and material tracks, bone override lists, cancel markers, face picker matching and more) instead of also undoing the step before it
- Meshes that share a name (like several "_VIS_O_OBJShape" pieces) keep their original order when exported, instead of being shuffled into a different order each time. Exporting the same scene twice now writes identical files
- IK matching when importing onto an animation rig and when matching custom components is up to about 3x faster (it now uses the native IK accelerator). FK → IK matching is about 10–15% faster. Results are unchanged
- Collada (.dae) import is back on File > Import (and drag and drop) in Blender 5.0 and newer: meshes, UVs, vertex colors, materials with textures, object transforms, and armatures with skin weights.

## 4.8.0 - 2026-09-23
- Drag and drop Smash files onto the 3D Viewport or Outliner to import them: model files, animations (.nuanmb/.rawanim), swing.prc, stage lighting and .shpcanim. A single drop can mix types, and animations and swing.prc go onto the model that was just imported. Also under File > Import > Smash Ultimate
- Mirror Animation: IK controls now move to the other side with the body, and keyed IK pole angles are swapped and flipped
- Mirror Animation: custom bones (including ones with unusual rest orientations) mirror correctly and follow their parents' mirrored pose, so meshes line up even on rigs with slightly uneven left/right bones
- Mirror Animation: swing bones now move to the other side with the body instead of staying put
- Mirror Animation: the whole face rig is left alone (including Teeth and names like Downlip), and unrelated bones that just contain face-like letters (e.g. "flip") are no longer skipped
- Mirror Animation: expression sliders and eye pads mirror correctly
- New update popup with patch notes and Update Now / Remind Me Later / Skip This Version. You can turn it off in Preferences > Add-ons > Plugin Updates
- Updates that need a newer Blender are shown in the sidebar but can't be installed until you update Blender
- A "What's New" popup appears once after the plugin updates, and you can reopen it from Preferences
- The update check runs in the background, so it no longer slows down Blender startup
- Update Now offers to save unsaved changes before Blender restarts

## 4.7.1 - 2026-09-22
- Much faster animation rig creation and finger matching with a native solver on Windows (e.g. a 55-frame Machamp animation: finger matching went from about 1 minute to about 1 second)
- New Add > Image > From Clipboard in the 3D Viewport: paste a copied image (or a copied image path) as a reference image
- Model export has a "Convert Non-Smash Materials" option (on by default), and the Export Doctor has a matching default in its settings
- The Export Doctor now checks only the animations you are exporting, not every action in the file
- Fixes for applying IK animation, bulk IK and material conversion

## 4.7.0 - 2026-09-16
- Custom Components moved into the Animation Tools sidebar, with a new Match Animation button
- Custom Components gained face poses, a bake/remove workflow, appearance presets, and Make Custom Components (work in progress)
- Importing onto an Animation Rig now matches IK, finger sliders and custom components
- Keyframable Expression dropdown for mouth and eyelid poses, with a Strength control
- Match Finger Controls to Animation, a "Both" finger display mode, and faster finger and component matching
- The native IK accelerator is on by default and makes whole-animation IK matching much faster, with an off switch in Preferences
- IK viewport buttons sit on the widget face (they can be turned off), and connected chain tips extend correctly
- Hide Off-Mode Bones hides FK bones on limbs posed in IK, and IK controls on limbs posed in FK
- Raw anims store the animation rig and match isolated foot roll/toe handles
- Mirror Animation handles custom bones in rest space
- Raw animation export runs the Export Doctor checks first
- Preference to hide the "?" help buttons on Ultimate panels

## 4.6.0 - 2026-09-11
- IK Floor Contact places foot IK controls on the floor and locks their contact
- New FootRollIK, improved reverse foot IK, and a "Stretch Chain" option for stretch IK
- Custom IK: build IK on any bone chain and save or load it as a preset
- Ultimate Motion List integration: load blend frames and flags from the motion list onto an action, and place cancel markers
- Copy Materials From Armature copies materials from another armature onto meshes with the same names
- Panels reorganized, and every Ultimate panel has a "?" button that opens its documentation
- Faster IK matching, baking and import-with-IK, and faster visual bakes using parallel Blender workers
- Finger sliders fixed on Blender 4.x, and their bake is faster
- Bulk channel edits keep the interpolation of keyframes they don't touch
- Removed the "Bake and Exit" checkbox from the bake dialogs
- Fixed animation export

## 4.5.0 - 2026-09-08
- New Export Doctor: checks models and animations before export, fixes safe issues in one click, and can block invalid exports
- Stage Tools: import a Battlefield stage, scaled to your fighter's in-game size, as a size reference
- Optimize Textures previews and halves texture sizes for the active material
- Faster model export, and faster model and animation loading
- Animation Folders: keep several animation folders and switch between them
- Per-model export folders (in Preferences) match each imported model folder to its export destination
- Armature Collection Presets can be linked to a model folder so they apply automatically on import
- Toggle and Key IK Stretch
- Move panels and reset the panel order from Panel Presets
- IK fixes

## 4.4.0 - 2026-09-05
- Panel Presets: built-in All / Animate / Modeling layouts that control which Ultimate panels are shown and in what order
- Armature Collection Presets: save, apply, import and export bone collection setups, with a match report before applying
- Timeline FPS shortcut buttons, plus Play Animation Sequence and next/previous action buttons
- Import a whole animation folder or only selected animations, and purge unused visibility tracks
- Refresh Bone Drawing, and extra ParamLabels files that receive newly generated hashes
- Add or remove IK, Eye Look and Finger Sliders in one click, optionally baking them first
- IK/FK switches ease smoothly, and bakes key into the Animation Layers strip
- Raw Animations have their own panel and can import a single .rawanim file
- Retargeting Guided Mode walks through presets, animations, binding and baking step by step
- Relink Smash Model Folder and Reload Smash Model for Smash Viewport
- Smash Viewport fixes: no black ghost mesh, hair material animations follow the right animation, and Rendered shading no longer restarts sampling endlessly
- Trans exports round-trip correctly, animation saves retry when Windows locks the file, and raw anims import into Blender 5 action slots
