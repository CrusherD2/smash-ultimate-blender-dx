"""End-to-end Blender test for using a data.arc in place of an extracted game dump.

blender --background --factory-startup --python-exit-code 1 --python tests/core/test_game_files_blender.py
"""
from pathlib import Path
import tempfile

# The add-on itself, and helpers that write a small model.
fixture = Path(__file__).resolve().parents[1] / "anim" / "test_anim_preview_objects_blender.py"
exec(compile(fixture.read_text(encoding="utf-8").split("context = bpy.context")[0], str(fixture), "exec"))

from arc_fixture import build_arc

game_files = importlib.import_module(MODULE + ".source.core.game_files")
import_model = importlib.import_module(MODULE + ".source.model.import_model")
raw_anim = importlib.import_module(MODULE + ".source.anim.raw_anim")
bulk = importlib.import_module(MODULE + ".source.anim.bulk.ui")

context = bpy.context
scene = context.scene
ssp = scene.sub_scene_properties
props = addon_prefs.SUB_AddonPreferences.bl_rna.properties
assert {"game_files_source", "game_data_arc", "game_dump_folder"} <= set(props.keys())
assert props["game_files_source"].default == "DUMP"

work = tempfile.TemporaryDirectory(prefix="sub_arc_test_", ignore_cleanup_errors=True)
work_dir = Path(work.name)
cache = work_dir / "cache"
game_files.cache_folder = lambda: cache

IDENTITY = Matrix.Identity(4)
source = work_dir / "source"
for slot in ("c00", "c01"):
    _write_synthetic_model(source / "fighter/mario/model/body" / slot,
                           [("Trans", IDENTITY, None), ("Throw", IDENTITY, 0), ("HaveR", IDENTITY, 0)], "MarioShape")
_write_synthetic_model(source / "item/homerunbat/model/body/c00",
                       [("Root", IDENTITY, None), ("Have", IDENTITY, 0)], "BatShape")
for folder in ("fighter/mario/motion/body/c00", "fighter/mario/motion/body/c01"):
    (source / folder).mkdir(parents=True)
    clip = ssbh_data_py.anim_data.AnimData()
    clip.final_frame_index = 0.0
    clip.save(str(source / folder / "a00wait1.nuanmb"))
files = {path.relative_to(source).as_posix(): path.read_bytes() for path in sorted(source.rglob("*")) if path.is_file()}
data, names = build_arc(files)
arc_path = work_dir / "game" / "data.arc"
arc_path.parent.mkdir()
arc_path.write_bytes(data)
(arc_path.parent / "Hashes.txt").write_text(names)

fake_prefs = SimpleNamespace(
    game_files_source="DUMP",
    game_data_arc=str(arc_path),
    game_dump_folder="",
    show_nuanmb_extension_on_import=False,
    show_rawanim_extension_on_import=True,
    toolbar_buttons=(),
)
addon_prefs.get_addon_preferences = lambda context=None: fake_prefs

# The arc is only used once it's chosen as the source.
assert game_files.active_arc(context) == ""
assert not game_files.SUB_OP_arc_model_search.poll(context)
fake_prefs.game_files_source = "ARC"
assert game_files.active_arc(context) == str(arc_path)
assert game_files.SUB_OP_arc_model_search.poll(context)
# Blender ignores an inherited `bl_property`, which leaves the search popup empty.
for operator in (game_files.SUB_OP_arc_model_search, game_files.SUB_OP_arc_animation_search):
    assert operator.__dict__["bl_property"] == "path"

# Looking at the setting doesn't open the arc or write anything.
root = game_files.arc_root(arc_path)
assert root.parent == cache and not cache.exists()
assert preview_objs.resolve_dump_roots(str(arc_path)) == [root]
assert game_files.arc_status(str(arc_path))[1] == "CHECKMARK"
assert game_files.arc_status(str(arc_path.parent / "Hashes.txt"))[1] == "ERROR"
assert game_files._opened is None and not cache.exists()

# Fighters are listed before everything else.
game_files.open_arc(arc_path)
assert [item[0] for item in game_files._model_items(None, context)] == ["fighter/mario/model/body", "item/homerunbat/model/body"]

# Model I/O: a model is listed with its costumes, and only the imported one is extracted.
assert bpy.ops.sub.arc_model_search(path="fighter/mario/model/body") == {"FINISHED"}
assert [item.name for item in ssp.model_import_models] == ["mario"]
assert [alt.name for alt in ssp.model_import_models[0].alts] == ["c00", "c01"]
assert not (root / "fighter/mario/model/body/c01").exists()
assert bpy.ops.sub.refresh_model_import_list() == {"FINISHED"}
assert len(ssp.model_import_models[0].alts) == 2
assert bpy.ops.sub.import_selected_model(color="c01") == {"FINISHED"}
mario = next(obj for obj in scene.objects if obj.type == "ARMATURE")
c01 = root / "fighter/mario/model/body/c01"
assert Path(mario["sub_smash_model_folder"]) == c01
assert not (root / "fighter/mario/model/body/c00").exists()
for path in c01.iterdir():
    assert path.read_bytes() == files[path.relative_to(root).as_posix()], path

# Its animations came along, but nothing is exported into the cache by default.
motion = root / "fighter/mario/motion/body/c01"
assert Path(ssp.animation_import_folder_path) == motion
assert [item.name for item in ssp.animation_import_files] == ["a00wait1"]
assert game_files.is_extracted(motion)
assert not game_files.is_extracted(work_dir)
assert export.effective_anim_export_folder(ssp) == ""
assert export.available_anim_export_folders(ssp) == []
assert raw_anim.get_suggested_raw_anim_directory(ssp) is None
ssp.animation_export_folder_path = str(work_dir)
assert export.effective_anim_export_folder(ssp) == str(work_dir)
job = SimpleNamespace(action="REMOVE", names=(), needs_skeleton=False, channels=())
original_folder = bulk.current_folder
bulk.current_folder = lambda _context, _state: str(motion)
assert "data.arc" in bulk.find_problem(context, SimpleNamespace(save_to="SAME"), job)[0]
bulk.current_folder = original_folder

# Animation I/O: a folder found by name.
context.view_layer.objects.active = mario
mario.select_set(True)
assert bpy.ops.sub.arc_animation_search(path="fighter/mario/motion/body/c00") == {"FINISHED"}
assert Path(ssp.animation_import_folder_path) == root / "fighter/mario/motion/body/c00"
assert len(ssp.animation_import_files) == 1

# Animation Objects: a held item is found, extracted, and imported.
fighter = _make_fighter_armature("Fighter")
context.view_layer.objects.active = fighter
_set_action(fighter, _make_action("h06swing4bat"))
ssp.anim_preview_load_items = True
ssp.auto_load_anim_objects = True
preview_objs.sync_scene(context, force=True)
assert preview_objs._find_cached_preview_armature(scene, "item", "homerunbat", fighter.name) is not None, \
    preview_objs.get_status_note()

# Extracted files are used without opening the arc, and edits to them survive.
model = root / "item/homerunbat/model/body/c00/model.numdlb"
model.write_bytes(b"edited")
game_files._opened = None
game_files.fetch(model.parent)
assert game_files._opened is None and model.read_bytes() == b"edited"

# Deleting them keeps the list of file names, and they can be extracted again.
(cache / "Hashes.txt").write_text(names)
assert bpy.ops.sub.arc_clear_extracted("EXEC_DEFAULT") == {"FINISHED"}
assert [path.name for path in cache.iterdir()] == ["Hashes.txt"]
game_files.fetch(model.parent)
assert model.read_bytes() == files["item/homerunbat/model/body/c00/model.numdlb"]

# An arc that can't be opened is reported once, and tried again on Refresh.
(cache / "Hashes.txt").unlink()
(arc_path.parent / "Hashes.txt").rename(arc_path.parent / "elsewhere.txt")
game_files._opened = None
data_arc = game_files.data_arc
attempts = []
original_load = data_arc.load_names
data_arc.load_names = lambda *args: attempts.append(1) or original_load(args[0], args[1], False)
preview_objs.clear_cache()
for _ in range(3):
    assert preview_objs.resolve_fighter_body(str(arc_path), "mario") is None
assert len(attempts) == 1 and "Hashes.txt" in preview_objs.get_status_note()
assert game_files.arc_status(str(arc_path))[1] == "ERROR"
(arc_path.parent / "elsewhere.txt").rename(arc_path.parent / "Hashes.txt")
preview_objs.clear_cache()
assert preview_objs.get_status_note() == ""
assert preview_objs.resolve_fighter_body(str(arc_path), "mario") is not None

work.cleanup()
print("data.arc game files test passed")
