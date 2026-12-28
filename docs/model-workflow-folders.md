# Model workflow folders

In Blender Preferences, expand Smash Ultimate Blender Deluxe and find **Model Workflow Folders**.

- **Default Vanilla .nusktb Folder** sets the initial folder for the vanilla skeleton selector when no reference is selected. An existing selected reference takes priority.
- **Default Model Export Folder** sets the fallback destination for the model export browser.
- **Add Model Folder** adds a source-folder/export-folder pair. The source folder is filled from the selected export armature when available. Set it to the folder from which the model was imported (for example, its `model/body/c00` folder), then choose the corresponding export folder.

Model-specific destinations take priority over the global default. Matching uses the source folder recorded on the imported armature or its data, so renaming the armature does not break the mapping. Blank destinations fall back to the global default. The export browser opens at the resolved destination and still lets you choose another folder before exporting. Save Preferences if Blender's automatic preference saving is disabled.

The Idle Pose Library lists predefined poses available in its own folder, which follows the active animation folder until you pick another from its **Folder** menu (remembered per armature). Changing that folder refreshes the entries immediately. Applying a predefined pose reads its first frame from that folder each time; it does not reuse data cached from a previous model or folder. Explicitly stored custom poses remain available across folder changes.

Animation folder lists belong to each model's armature and are saved in the `.blend`. Importing `model/body/c80` discovers only the matching `motion/body/c80`; it does not silently substitute another costume. Adding or selecting an animation folder updates the active model's list. Selecting another armature—or one of its skinned meshes—restores that model's folders and selected folder. Missing folders remain recorded so temporarily unavailable paths are not lost.

## Using data.arc instead of a game dump

The game's `data.arc` can stand in for a folder extracted with ArcExplorer. In Blender Preferences, expand Smash Ultimate Blender Deluxe, set **Vanilla Game Files** to **data.arc**, and choose the file. The same setting is in the **Animation Objects** section of the Ultimate sidebar.

- **Animation Objects** finds held items and grab/throw victims in it, the same as in a game dump.
- **Model I/O** has a **Data.arc** folder in its **Folder** menu that lists the fighters by name; hover over one for the internal name its files use, such as `koopa` for Bowser. The list can be searched by either name. **Part** chooses between the body and the fighter's other models, such as weapons and projectiles, and the costume is picked when you import. The model's animations and `.prc` files come with it.
- **Animation I/O** has the same **Data.arc** folder, with dropdowns for the fighter, part, and costume. It starts with the fighter of the active model.

Only the folders you use are extracted, to Blender's cache folder, and they are kept for next time. They are your vanilla copies, so exporters don't suggest them as a destination and Bulk Animation Files won't edit them in place. **Delete Extracted Files** in the preferences frees the space; the files are extracted again when they are needed, but a `.blend` that uses their paths won't find them until then.

`data.arc` names its files only by hash. The [list of names](https://github.com/ultimate-research/archive-hashes) (5 MB) is downloaded once, which needs **Allow Online Access** in Preferences → System. To stay offline, put ArcExplorer's `Hashes.txt` beside `data.arc`. Files that differ by region are the US English ones.

Validation: run `blender --background --factory-startup --python-exit-code 1 --python tests/workflow_settings.py` for Preferences registration, folder matching/fallback, idle folder changes, stepped stretch playback, and arms/legs/both IK creation. The IK creation fixture uses the real solver and matching code with isolated UI/state helpers. Run `tests/ik_stretch.py` with the same Blender flags for endpoint solver regression coverage.
