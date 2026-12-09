"""Verify Default Model Import Folders in preferences and the Model Importer dropdown."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import importlib

import bpy

fixture = Path(__file__).resolve().parents[1] / "core" / "test_addon_registration_blender.py"
exec(compile(fixture.read_text().split("addon_utils.disable(MODULE")[0], str(fixture), "exec"))

prefs_mod = importlib.import_module(MODULE + ".source.core.addon_preferences")
import_model = importlib.import_module(MODULE + ".source.model.import_model")


class _StubLayout:
    def __init__(self):
        self.menus = []
        self.ops = []
        self.labels = []
        self.props = []
        self.use_property_decorate = False
        self.use_property_split = False

    def row(self, align=False):
        return self

    def column(self, align=False):
        return self

    def box(self):
        return self

    def menu(self, idname, text=""):
        self.menus.append((idname, text))

    def operator(self, idname, text="", icon="NONE"):
        op = SimpleNamespace(idname=idname, text=text, icon=icon, folder="", index=-1)
        self.ops.append(op)
        return op

    def label(self, text="", icon="NONE"):
        self.labels.append(text)

    def prop(self, *args, **kwargs):
        self.props.append((args, kwargs))

    def template_list(self, *args, **kwargs):
        pass

    def separator(self):
        pass


def _touch_model(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("model.numdlb", "model.numshb", "model.nusktb", "model.numatb"):
        (folder / name).write_bytes(b"")


assert "default_model_import_folders" in prefs_mod.SUB_AddonPreferences.bl_rna.properties
bpy.ops.sub.model_import_folder_pref.get_rna_type()
bpy.ops.sub.switch_model_import_folder.get_rna_type()
assert bpy.types.Menu.bl_rna_get_subclass_py("SUB_MT_model_import_folders") is not None
assert "draw_filter" not in import_model.SUB_UL_model_import_list.__dict__

context = bpy.context
ssp = context.scene.sub_scene_properties

with TemporaryDirectory() as tmp:
    root = Path(tmp)
    mods_dir = root / "Mods"
    _touch_model(mods_dir / "AllMight/fighter/dolly/model/body/c00")
    dump_dir = root / "GameDump"
    _touch_model(dump_dir / "fighter/mario/model/body/c00")
    other_dir = root / "OtherModel"
    _touch_model(other_dir)

    fake_entries = [
        SimpleNamespace(name="My Mods", path=str(mods_dir)),
        SimpleNamespace(name="", path=str(dump_dir)),
        SimpleNamespace(name="Duplicate Ignored", path=str(mods_dir)),
    ]
    fake_prefs = SimpleNamespace(default_model_import_folders=fake_entries, toolbar_buttons=())
    original_get_prefs = prefs_mod.get_addon_preferences
    prefs_mod.get_addon_preferences = lambda _ctx=None: fake_prefs
    try:
        resolved = prefs_mod.default_model_import_folders(context)
        assert resolved == [
            ("My Mods", str(mods_dir)),
            (str(dump_dir), str(dump_dir)),
        ], resolved
        assert prefs_mod.label_for_model_import_folder(str(mods_dir), context) == "My Mods"
        assert prefs_mod.label_for_model_import_folder(str(dump_dir), context) == str(dump_dir)
        assert prefs_mod.label_for_model_import_folder(str(other_dir), context) == str(other_dir)

        # Panel shows Folder dropdown even before any folder is selected.
        ssp.model_import_folder_path = ""
        ssp.last_model_folder = ""
        stub = _StubLayout()
        panel = SimpleNamespace(layout=stub)
        import_model.SUB_PT_import_model.draw(panel, context)
        assert ("SUB_MT_model_import_folders", "Folder: Select a folder...") in stub.menus
        assert any(op.idname == import_model.SUB_OP_select_model_import_folder.bl_idname for op in stub.ops)

        # Switch to named default folder -> loads models and displays custom Name in Folder dropdown.
        assert bpy.ops.sub.switch_model_import_folder(folder=str(mods_dir)) == {"FINISHED"}
        assert ssp.model_import_folder_path == str(mods_dir)
        assert len(ssp.model_import_models) == 1

        stub2 = _StubLayout()
        import_model.SUB_PT_import_model.draw(SimpleNamespace(layout=stub2), context)
        assert ("SUB_MT_model_import_folders", "Folder: My Mods") in stub2.menus

        # Menu lists both default entries with checkmark on active one.
        menu_stub = _StubLayout()
        import_model.SUB_MT_model_import_folders.draw(SimpleNamespace(layout=menu_stub), context)
        assert [(op.text, op.icon) for op in menu_stub.ops] == [
            ("My Mods", "CHECKMARK"),
            (str(dump_dir), "FILE_FOLDER"),
        ]

        # Switch to a browsed folder outside defaults -> menu includes it as checked at the bottom.
        assert bpy.ops.sub.switch_model_import_folder(folder=str(other_dir)) == {"FINISHED"}
        assert len(ssp.model_import_models) == 1
        menu_stub2 = _StubLayout()
        import_model.SUB_MT_model_import_folders.draw(SimpleNamespace(layout=menu_stub2), context)
        assert [(op.text, op.icon) for op in menu_stub2.ops] == [
            ("My Mods", "FILE_FOLDER"),
            (str(dump_dir), "FILE_FOLDER"),
            (str(other_dir), "CHECKMARK"),
        ]

        # Non-existent folder cancels cleanly.
        assert bpy.ops.sub.switch_model_import_folder(folder=str(root / "Missing")) == {"CANCELLED"}
    finally:
        prefs_mod.get_addon_preferences = original_get_prefs

print("DEFAULT MODEL IMPORT FOLDERS TEST PASSED")
