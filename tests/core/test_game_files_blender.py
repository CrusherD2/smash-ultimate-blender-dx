"""End-to-end Blender test for using a data.arc in place of an extracted game dump.

blender --background --factory-startup --python-exit-code 1 --python tests/core/test_game_files_blender.py
"""
from pathlib import Path
import tempfile

# The add-on itself, and helpers that write a small model.
fixture = Path(__file__).resolve().parents[1] / "anim" / "test_anim_preview_objects_blender.py"
exec(compile(fixture.read_text(encoding="utf-8").split("context = bpy.context")[0], str(fixture), "exec"))

from arc_fixture import build_arc

arc_picker = importlib.import_module(MODULE + ".source.core.arc_picker")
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
_write_synthetic_model(source / "fighter/mario/model/cappy/c00", [("Trans", IDENTITY, None)], "CappyShape")
_write_synthetic_model(source / "fighter/luigi/model/body/c00", [("Trans", IDENTITY, None)], "LuigiShape")
_write_synthetic_model(source / "fighter/koopa/model/body/c00", [("Trans", IDENTITY, None)], "BowserShape")
_write_synthetic_model(source / "item/homerunbat/model/body/c00",
                       [("Root", IDENTITY, None), ("Have", IDENTITY, 0)], "BatShape")
for form in ("normal", "battle"):
    _write_synthetic_model(source / "stage/streetpass" / form / "model/street_set", [("Trans", IDENTITY, None)], "FloorShape")
_write_synthetic_model(source / "stage/battlefield/battle/model/ground", [("Trans", IDENTITY, None)], "GroundShape")
(source / "stage/common/shared/param").mkdir(parents=True)
(source / "stage/common/shared/param/common.bin").write_bytes(b"param")
for folder in ("fighter/mario/motion/body/c00", "fighter/mario/motion/body/c01", "fighter/mario/motion/mantle/c00",
               "fighter/luigi/motion/body/c00", "fighter/koopa/motion/body/c00"):
    (source / folder).mkdir(parents=True)
    clip = ssbh_data_py.anim_data.AnimData()
    clip.final_frame_index = 0.0
    clip.save(str(source / folder / "a00wait1.nuanmb"))
    if folder == "fighter/mario/motion/body/c00":
        clip.save(str(source / folder / "a00defaulteyelid.nuanmb"))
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
assert arc_picker.arc_folder(context) == "" and not arc_picker.SUB_OP_arc_animations.poll(context)
fake_prefs.game_files_source = "ARC"
assert game_files.active_arc(context) == str(arc_path)
assert arc_picker.SUB_OP_arc_animations.poll(context)

# Looking at the setting doesn't open the arc or write anything.
root = game_files.arc_root(arc_path)
assert root.parent == cache and not cache.exists()
assert preview_objs.resolve_dump_roots(str(arc_path)) == [root]
assert game_files.arc_status(str(arc_path))[1] == "CHECKMARK"
assert game_files.arc_status(str(arc_path.parent / "Hashes.txt"))[1] == "ERROR"
assert game_files._opened is None and not cache.exists()



class Layout:
    """Records what a panel or menu draws."""

    def __init__(self):
        self.drawn = []

    def __getattr__(self, kind):
        def draw(*args, **settings):
            if kind in {"row", "column", "box"}:
                return self
            self.drawn.append((kind, args, settings))
            return SimpleNamespace()
        return draw

    def texts(self, kind):
        return [settings.get("text") for drawn, _args, settings in self.drawn if drawn == kind]

    def props(self):
        return [args[1] for drawn, args, _settings in self.drawn if drawn == "prop"]


def draw(cls):
    layout = Layout()
    cls.draw(SimpleNamespace(layout=layout), context)
    return layout


# Model I/O: Data.arc is one of the folders, and lists the fighters by name.
assert "Folder: Select a folder..." in draw(import_model.SUB_PT_import_model).texts("menu")
assert draw(import_model.SUB_MT_model_import_folders).texts("operator") == ["Data.arc"]
assert bpy.ops.sub.switch_model_import_folder(folder=arc_picker.arc_folder(context)) == {"FINISHED"}
assert [item.name for item in ssp.model_import_models] == ["Bowser", "Luigi", "Mario"]
assert [item.internal_name for item in ssp.model_import_models] == ["koopa", "luigi", "mario"]
assert ssp.model_import_models[0].tooltip == "Internal name: koopa"
panel = draw(import_model.SUB_PT_import_model)
assert [settings["item_dyntip_propname"] for kind, _args, settings in panel.drawn if kind == "template_list"] == ["tooltip"]
assert "Folder: Data.arc" in panel.texts("menu") and "arc_model_part" in panel.props()
assert draw(import_model.SUB_MT_model_import_folders).texts("operator") == ["Data.arc"]

# The list can be searched by either name.
def found(text):
    search = SimpleNamespace(filter_name=text, bitflag_filter_item=1, use_filter_sort_alpha=False)
    flags, order = import_model.SUB_UL_model_import_list.filter_items(search, context, ssp, "model_import_models")
    assert order == []
    return [item.internal_name for item, flag in zip(ssp.model_import_models, flags) if flag]


assert found("bows") == found("koop") == ["koopa"] and found("nobody") == []

# The part belongs to the selected fighter, and is its body when it has nothing else chosen.
part_items = lambda: [item[0] for item in arc_picker._enum(arc_picker.model_parts(ssp))]
assert ssp.arc_model_part == "body" and part_items() == ["body"]
assert not ssp.auto_import_default_eyelid
ssp.model_import_models_index = 2
assert ssp.arc_model_part == "body" and part_items() == ["body", "cappy"]
assert ssp.auto_import_default_eyelid
alts = lambda: [(alt.name, Path(alt.path)) for alt in ssp.model_import_models[2].alts]
assert alts() == [(slot, root / "fighter/mario/model/body" / slot) for slot in ("c00", "c01")]
ssp.arc_model_part = "cappy"
assert ssp.arc_model_part == "cappy" and alts() == [("c00", root / "fighter/mario/model/cappy/c00")]
assert not ssp.auto_import_default_eyelid
ssp.model_import_models_index = 0
assert ssp.arc_model_part == "body"
ssp.model_import_models_index = 2
ssp.arc_model_part = "body"
assert bpy.ops.sub.refresh_model_import_list() == {"FINISHED"}
assert ssp.model_import_models_index == 2 and len(alts()) == 2

# Only the imported costume is extracted, and the list of fighters stays.
assert not (root / "fighter").exists()
ssp.auto_import_default_eyelid = False
assert bpy.ops.sub.import_selected_model(color="c01") == {"FINISHED"}
assert Path(ssp.model_import_folder_path) == root and len(ssp.model_import_models) == 3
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

# Animation I/O: the imported model's animations are shown as Data.arc, with dropdowns.
context.view_layer.objects.active = mario
mario.select_set(True)
choice = lambda browser: (browser.arc_animation_fighter, browser.arc_animation_part, browser.arc_animation_costume)
assert choice(ssp) == ("mario", "body", "c01")
ssp.related_animations_expanded = True
panel = draw(anim.SUB_PT_import_anim)
assert "Folder: Data.arc" in panel.texts("menu")
assert {"arc_animation_fighter", "arc_animation_part", "arc_animation_costume"} <= set(panel.props())
anim.remember_animation_folder(ssp, work_dir)
assert draw(anim.SUB_MT_animation_folders).texts("operator") == ["Data.arc", str(work_dir)]

# Fighters go by their real name there too, with the internal one as the tooltip.
assert arc_picker._enum(arc_picker._animation_names(ssp, 0), fighters=True) == [
    ("koopa", "Bowser", "Internal name: koopa"), ("luigi", "Luigi", "Internal name: luigi"),
    ("mario", "Mario", "Internal name: mario")]
ssp.arc_animation_part = "mantle"
assert choice(ssp) == ("mario", "mantle", "c00")
assert Path(ssp.animation_import_folder_path) == root / "fighter/mario/motion/mantle/c00"
assert Path(mario["sub_anim_import_folder"]) == root / "fighter/mario/motion/mantle/c00"
ssp.arc_animation_fighter = "luigi"
assert choice(ssp) == ("luigi", "body", "c00") and len(ssp.animation_import_files) == 1
assert draw(anim.SUB_MT_animation_folders).texts("operator") == ["Data.arc", str(work_dir)]

# Choosing the folder again starts from the active model. The layer browser has a choice of its own.
assert bpy.ops.sub.arc_animations() == {"FINISHED"}
assert choice(ssp) == ("mario", "body", "c01")
assert bpy.ops.sub.arc_animations(overlay=True) == {"FINISHED"}
ssp.data_overlay_browser.arc_animation_fighter = "luigi"
assert choice(ssp.data_overlay_browser) == ("luigi", "body", "c00")
assert choice(ssp) == ("mario", "body", "c01")

# The default eyelid comes from c00 when the costume has none.
assert import_model.find_default_eyelid(c01) == root / "fighter/mario/motion/body/c00/a00defaulteyelid.nuanmb"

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

# Import Stage lists the stages in the arc, and extracts only the one that is imported.
stage_import = importlib.import_module(MODULE + ".source.stage.stage_import")
render_folder = importlib.import_module(MODULE + ".source.stage.render_folder")
listed = lambda: [item[0] for item in stage_import.game_stage_items(ssp, context)]
stages = stage_import.game_stages_dir(context)
assert stages == root / "stage" and not stages.exists()
assert ssp.stage_form == "normal" and listed() == ["NONE", "streetpass"]
ssp.stage_form = "battle"
assert sorted(listed()) == ["NONE", "battlefield", "streetpass"]
ssp.stage_form = "normal"
ssp.stage_game = "streetpass"
assert bpy.ops.sub.import_stage(directory=str(stages / "streetpass"), form="normal", lighting=False) == {"FINISHED"}
assert Path(ssp.stage_root) == stages / "streetpass/normal" and len(stage_import.stage_collections(scene)) == 1
assert [path.name for path in stages.iterdir()] == ["streetpass"]
assert [path.name for path in (stages / "streetpass").iterdir()] == ["normal"]

# The render folder in the cache is offered for importing, not for exporting.
ssp.stage_render_folder = str(stages / "streetpass/normal/render")
picker = SimpleNamespace(scene=scene, window_manager=SimpleNamespace(fileselect_add=lambda _operator: None))
for is_export, suggested in ((False, ssp.stage_render_folder), (True, "")):
    operator = SimpleNamespace(is_export=is_export, directory="")
    render_folder._FolderPicker.invoke(operator, picker, None)
    assert operator.directory == suggested
assert game_files.export_path(stages / "streetpass/normal/render/light/light00.nuanmb") == "light00.nuanmb"
assert game_files.export_path(str(work_dir / "light00.nuanmb")) == str(work_dir / "light00.nuanmb")
ssp.stage_render_folder = ""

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
assert stage_import.game_stages_dir(context) is None and listed() == ["NONE"] and len(attempts) == 1
(arc_path.parent / "elsewhere.txt").rename(arc_path.parent / "Hashes.txt")
preview_objs.clear_cache()
assert preview_objs.get_status_note() == ""
assert preview_objs.resolve_fighter_body(str(arc_path), "mario") is not None

work.cleanup()
print("data.arc game files test passed")
