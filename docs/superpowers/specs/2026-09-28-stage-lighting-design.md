# Stage Lighting Tools — Design

Date: 2026-09-28. Status: approved in chat.

## Goal

Edit a stage's whole lighting setup in Blender the way SSBH Editor shows it:
every numbered light set, the reflection cubemap, both ambient SH grids and
`render_param.prc`, loaded from and written back to a stage's `render/` folder.

## What exists

- `stage_tools/light_nuanmb.py`: one `.nuanmb` → a collection
  `Ultimate Stage Lights (<stem>)` of SUN lights / empties, keyed per frame, with
  a JSON cache of the original tracks; export samples the lights back.
  Live-syncs a temp `.nuanmb` into Smash Viewport.
- `stage_tools/shpcanim.py`: `.shpcanim` import/export and SH preview.
- Smash Viewport: native `ssbh_wgpu` renderer (`native/ssbh_blender_preview`),
  already loads a lighting `.nuanmb`.
- `pyprc` and ParamLabels are bundled.

## Render folder layout (from SSBH Editor and the streetpass sample)

```
<stage>/normal/render/
  light/light00.nuanmb (light01.nuanmb, …)
  reflection_cubemap.nutexb      64×64 cube; decodes to a 64×384 strip
  chara.shpcanim, stage.shpcanim
  render_param.prc
<stage>/normal/lut/color_grading_lut.nutexb   (preview only)
```

## Components

### 1. `stage_tools/render_folder.py` — folder import/export

- `import_render_folder(context, folder)`: imports every `light/light*.nuanmb`
  as a light set, the cubemap, both SH grids, `render_param.prc`, and finds the
  LUT at `../lut/color_grading_lut.nutexb`. Missing files are skipped and
  listed. Records the folder on the scene (`stage_render_folder`).
- `export_render_folder(context, folder)`: writes every file. Each file is
  copied byte-for-byte from its source when unchanged, else rewritten. The LUT
  is never written. Uses `Progress` (count = files).
- Change detection:
  - light sets: hash of the sampled export values taken right after import vs.
    at export;
  - SH grids: the existing exporter always rewrites (it is cheap and exact);
    copy through when the grid has no edits flag;
  - cubemap: source path unchanged → copy;
  - prc: tree hash vs. import hash.

### 2. Light sets (in `light_nuanmb.py`)

- A light set = one `Ultimate Stage Lights (<stem>)` collection (already
  created per import). `scene.sub_scene_properties.stage_light_active_set`
  names the active one.
- `set_active_light_set(context, name)`: hides other sets (collection
  `hide_viewport`/`hide_render`), makes `find_stage_light_collection` prefer it,
  reapplies the preview and pushes it to Smash Viewport.
- Add Set (duplicate active, next free `lightNN`) / Remove Set.
- After import, `sub_stage_light_baseline` = hash of the sampled values.

### 3. Cubemap and LUT (`stage_tools/cubemap.py`)

- Import: decode with `ultimate_tex_cli` to a vertical 6-face strip, build an
  equirect image with numpy (faces +X −X +Y −Y +Z −Z, converted from Smash
  Y-up to Blender Z-up), and use it as the world's environment in a
  `Ultimate Stage Reflection` world (toggle "Use as world reflection").
  Stores the source path (`stage_cubemap_path`).
- Replace with .nutexb: swaps the source path and rebuilds the preview.
- No pixel editing; export copies the chosen file.
- LUT: path only (`stage_lut_path`), used by Smash Viewport.

### 4. Smash Viewport

New optional native calls, wrapping existing `ssbh_wgpu` API:

- `ssbh_preview_load_stage_cube_map(ptr, path)`: `SharedRenderData::update_stage_cube_map`,
  then `recreate_materials` for every loaded model.
- `ssbh_preview_clear_stage_cube_map(ptr)`: `reset_stage_cube_map`, then the same recreate.
- `ssbh_preview_load_color_lut(ptr, path)` / `ssbh_preview_clear_color_lut(ptr)`:
  `update_color_lut` / `reset_color_lut`.

Python binds them as optional symbols (old DLLs keep working) and applies
the scene's cubemap/LUT paths the same way it applies the light path.
Windows DLL rebuilt here; Linux/macOS by CI.

### 5. `render_param.prc` (`stage_tools/render_param.py`)

- Read with `pyprc` into a flat list of editable rows stored on the scene
  (`stage_render_params`): path (e.g. `fog/start`), label (ParamLabels name,
  or hex hash), type (bool/int/float/string/hash), value. Structs and lists are
  flattened by path; list indices appear as `[i]`.
- Export: reload the source with `pyprc`, apply every row's value by path,
  save. Structure, order and types are preserved because the source file is
  the template.

### 6. UI (Stage Tools panel)

Order: Stage Render Folder (Import/Export Folder, file checklist) → Light
Sets (list, add/remove, existing per-light controls, single-file buttons kept)
→ Reflection & Color Grading → Ambient SH → Render Params (collapsible tree)
→ Battlefield Reference.

## Out of scope

Editing cubemap pixels; giving `render_param` fields a preview effect;
writing the LUT.

## Testing

Fixture: a copy of `Stage Files/streetpass (HDR)/normal/render/` in the
gitignored `.tests/stage_render/` (the test skips cleanly without it) plus a
synthetic `light01` made by copying `light00`.

- Folder round trip with no edits: every exported file is byte-identical.
- Edit a light's energy in `light01`: only `light01.nuanmb` is rewritten, and
  its parsed CustomFloat0 changed; `light00` stays identical.
- Switching sets hides the other collection and changes the active set.
- Cubemap: preview world exists and its image is 2:1; Replace swaps the path
  and export copies the new file.
- prc: edit one float, export, re-read with `pyprc`: only that value changed.
- Native: `test_viewport.py` loads a cubemap and LUT through the new calls.
