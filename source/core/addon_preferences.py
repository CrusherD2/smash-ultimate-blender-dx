import bpy
import os
import json
from pathlib import Path
import tempfile
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatVectorProperty, IntProperty, StringProperty
from bpy.types import AddonPreferences, PropertyGroup


ADDON_MODULE_NAME = (__package__ or "").split(".")[0]


def _get_update_channel(_self):
    from ..updater import version_check
    return int(version_check.selected_update_channel() == version_check.DEV_CHANNEL)


def _set_update_channel(_self, value):
    from ..updater import version_check
    channel = version_check.DEV_CHANNEL if value == 1 else version_check.STABLE_CHANNEL
    version_check.select_update_channel(channel)


def _update_game_dump_folder(self, context):
    try:
        from . import game_files
        game_files.retry()
        if self.game_files_source == 'ARC' and game_files.arc_root(self.game_data_arc) is not None:
            # Opened now so a problem shows below the setting, not when a file is first needed.
            game_files.open_arc(self.game_data_arc)
    except Exception as error:
        print(f'Smash_ultimate_blender: {error}')
    try:
        from ..anim import anim_preview_objects
        anim_preview_objects.clear_cache()
        anim_preview_objects.sync_scene(context, force=True)
    except Exception:
        pass


class SUB_PG_param_labels_path(PropertyGroup):
    name: StringProperty(name="Label", default="", description='Display name for this additional parameter-label file')
    path: StringProperty(
        name="Path",
        description="An additional ParamLabels CSV file that receives generated hashes",
        default="",
        subtype="FILE_PATH",
    )


class SUB_PG_toolbar_button(PropertyGroup):
    label: StringProperty(name="Label", default="", description='Text shown on this Smash Toolbar button')
    idname: StringProperty(name="Operator", default="", description='Tool this button runs')
    props: StringProperty(name="Settings", default="{}", description='Button settings saved when it was added')
    icon: StringProperty(name="Icon", default="", description='Icon shown when this button is displayed as an icon')
    show_icon: BoolProperty(name="Display as Icon", default=False, description='Show this Smash Toolbar button as an icon instead of text')
    is_group: BoolProperty(name="Group", default=False, description='This entry is a group that holds other Smash Toolbar buttons')
    uid: StringProperty(name="Group ID", default="", description='Stable name buttons use to refer to this group')
    group: StringProperty(name="In Group", default="", description='Group this button belongs to; empty when it sits on the bar itself')
    color: FloatVectorProperty(name="Color", subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0,
                               default=(0.27, 0.52, 0.92), description='Color mark shown on this group')
    expanded: BoolProperty(name="Open", default=False, description="Show this group's buttons on the bar")
    prop_owner: StringProperty(name="Setting Owner", default="",
                               description='Where a setting button reads from: SCENE, OBJECT, OBJECT_DATA or WINDOW_MANAGER')
    prop_base: StringProperty(name="Setting Path", default="", description='Path from the owner to the data holding the setting')
    prop_name: StringProperty(name="Setting", default="", description='Setting shown by this button')


class SUB_PG_model_export_path(PropertyGroup):
    model_folder: StringProperty(name="Model Source Folder", subtype='DIR_PATH',
        description='Imported model folder associated with this export destination')
    export_folder: StringProperty(name="Export Folder", subtype='DIR_PATH',
        description='Destination used when exporting models imported from the associated source folder')


class SUB_PG_model_import_folder(PropertyGroup):
    name: StringProperty(
        name="Name",
        default="",
        description="Display name shown in the Model Importer Folder dropdown (falls back to the folder path if left empty)",
    )
    path: StringProperty(
        name="Folder",
        subtype='DIR_PATH',
        default="",
        description="Default folder path available in the Model Importer Folder dropdown",
    )


class SUB_OP_model_import_folder_pref(bpy.types.Operator):
    bl_description = 'Add or remove a default folder path for the Model Importer'
    bl_idname = 'sub.model_import_folder_pref'
    bl_label = 'Edit Default Model Import Folders'
    index: IntProperty(default=-1)

    def execute(self, context):
        prefs = get_addon_preferences(context)
        if prefs is None:
            return {'CANCELLED'}
        if self.index < 0:
            prefs.default_model_import_folders.add()
        elif self.index < len(prefs.default_model_import_folders):
            prefs.default_model_import_folders.remove(self.index)
        return {'FINISHED'}


class SUB_OP_model_export_path(bpy.types.Operator):
    bl_description = 'Choose the destination folders used by the model exporter'
    bl_idname = 'sub.model_export_path'
    bl_label = 'Edit Model Export Folders'
    index: IntProperty(default=-1)

    def execute(self, context):
        prefs = get_addon_preferences(context)
        if prefs is None:
            return {'CANCELLED'}
        if self.index < 0:
            item = prefs.model_export_paths.add()
            obj = context.scene.sub_scene_properties.model_export_arma
            if obj is not None:
                item.model_folder = model_source_folder(obj)
        elif self.index < len(prefs.model_export_paths):
            prefs.model_export_paths.remove(self.index)
        return {'FINISHED'}


class SUB_AddonPreferences(AddonPreferences):
    bl_idname = ADDON_MODULE_NAME

    default_vanilla_nusktb_folder: StringProperty(name="Default Vanilla .nusktb Folder", subtype='DIR_PATH',
        description='Initial folder when browsing for an original game skeleton reference')
    default_model_export_folder: StringProperty(name="Default Model Export Folder", subtype='DIR_PATH',
        description='Initial model export destination when no per-model folder is configured')
    game_files_source: EnumProperty(
        name="Vanilla Game Files",
        description="Where vanilla game files are read from",
        items=(
            ('DUMP', "Game Dump", "A folder extracted from the game with ArcExplorer"),
            ('ARC', "data.arc", "The game's data.arc itself, without extracting all of it"),
        ),
        default='DUMP',
        update=_update_game_dump_folder,
    )
    game_data_arc: StringProperty(
        name="data.arc",
        subtype='FILE_PATH',
        default="",
        description="Your Smash Ultimate data.arc. Files are extracted from it to Blender's cache as they are needed",
        update=_update_game_dump_folder,
    )
    game_dump_folder: StringProperty(
        name="Game Dump Folder",
        subtype='DIR_PATH',
        default="",
        description="Root folder of your Smash Ultimate game dump (containing item/ and fighter/ folders) used to auto-load animation objects",
        update=_update_game_dump_folder,
    )
    model_export_paths: CollectionProperty(type=SUB_PG_model_export_path)
    default_model_import_folders: CollectionProperty(type=SUB_PG_model_import_folder)
    toolbar_buttons: CollectionProperty(type=SUB_PG_toolbar_button)

    param_labels_paths: CollectionProperty(type=SUB_PG_param_labels_path)
    param_labels_paths_index: IntProperty(default=0)

    show_timeline_fps_shortcuts: BoolProperty(
        name="Show Timeline FPS Shortcuts",
        description="Show the configurable FPS buttons in the Timeline header",
        default=True,
    )
    fps_preset_1: IntProperty(name="FPS 1", default=5, min=1, max=1000, description='Playback frame rate assigned to the first timeline shortcut')
    fps_preset_2: IntProperty(name="FPS 2", default=15, min=1, max=1000, description='Playback frame rate assigned to the second timeline shortcut')
    fps_preset_3: IntProperty(name="FPS 3", default=30, min=1, max=1000, description='Playback frame rate assigned to the third timeline shortcut')
    fps_preset_4: IntProperty(name="FPS 4", default=60, min=1, max=1000, description='Playback frame rate assigned to the fourth timeline shortcut')

    show_nuanmb_extension_on_import: BoolProperty(
        name=".nuanmb",
        description="Keep the .nuanmb extension in imported Blender action names",
        default=False,
    )
    show_rawanim_extension_on_import: BoolProperty(
        name=".rawanim",
        description="Keep the .rawanim extension in imported Blender action names",
        default=True,
    )

    show_panel_help_buttons: BoolProperty(
        name="Show Panel Help Buttons",
        description="Show the '?' documentation link in the header of the Ultimate sidebar panels",
        default=True,
    )

    auto_enable_smash_viewport: BoolProperty(
        name="Enable Smash Viewport Engine Automatically",
        description="When Blender starts and whenever a file is opened, turn on the Smash Viewport "
                    "Engine (Misc panel) so Rendered viewport shading uses it. Needs the Smash "
                    "Viewport plugin; you can still turn it off per file",
        default=False,
        update=lambda self, context: _auto_enable_smash_viewport_now(),
    )

    use_anim_layers_integration: BoolProperty(
        name="Animation Layers Integration",
        description="Work with the Animation Layers add-on: show its layers in the Smash panels, "
                    "import into a layer, export the combined layers, key pose and IK/FK tools "
                    "into the active layer, and keep material/visibility animation layered too. "
                    "Needs Animation Layers to be installed and enabled",
        get=lambda self: _anim_layers_setting(),
        set=lambda self, value: _set_anim_layers_setting(value),
    )

    auto_switch_control_tool: BoolProperty(
        name="Auto-Switch Tool for Rig Controls",
        description="In Pose Mode, change the active tool when an Animation Rig control is "
                    "selected: Transform for IK targets, Move with Local orientation for poles, "
                    "sliders and the eye control, and Select Box when nothing is selected. "
                    "Off keeps whatever tool and orientation you chose",
        default=False,
    )

    show_progress_badge: BoolProperty(
        name="Show Progress Badge",
        description="During long operations, show the percentage, the count out of the total "
                    "and the current item beside the cursor. Adds a few redraws per second",
        default=True,
    )

    update_channel: EnumProperty(
        name="Update Channel",
        description="Choose which branch the updater checks",
        items=(
            ("main", "Stable (main)", "Get reviewed releases when their version increases", 0),
            ("dev", "Development (dev)", "Get experimental builds as commits land on dev", 1),
        ),
        get=_get_update_channel,
        set=_set_update_channel,
    )
    show_update_popup: BoolProperty(
        name="Show Update Popup",
        description="When Blender starts and a newer compatible version of the plugin is "
                    "published, show a popup with its patch notes. Updates stay available in "
                    "the Ultimate sidebar either way",
        default=True,
    )

    collection_preset_directory: StringProperty(
        name="Custom Collection Preset Directory",
        description="Directory used when the Collection Presets panel library is set to Custom",
        default="",
        subtype="DIR_PATH",
    )

    def draw(self, _context):
        layout = self.layout

        box = layout.box()
        box.label(text="Default Model Import Folders")
        box.label(text="Named folders shown in the Model Importer's Folder dropdown.")
        box.operator('sub.model_import_folder_pref', text='Add Default Folder', icon='ADD')
        for index, item in enumerate(self.default_model_import_folders):
            entry = box.box()
            header = entry.row(align=True)
            header.prop(item, 'name', text='Name')
            header.operator('sub.model_import_folder_pref', text='', icon='X').index = index
            entry.prop(item, 'path', text='Path')

        box = layout.box()
        box.label(text="Vanilla Game Files")
        from .game_files import draw_source
        draw_source(box, self)
        if self.game_files_source == 'ARC':
            box.operator('sub.arc_clear_extracted', icon='TRASH')

        box = layout.box()
        box.label(text="Model Workflow Folders")
        box.prop(self, 'default_vanilla_nusktb_folder')
        box.prop(self, 'default_model_export_folder')
        box.label(text="Match the imported model's source folder to its export folder.")
        box.operator('sub.model_export_path', text='Add Model Folder', icon='ADD')
        for index, item in enumerate(self.model_export_paths):
            entry = box.box()
            entry.prop(item, 'model_folder')
            row = entry.row()
            row.prop(item, 'export_folder')
            row.operator('sub.model_export_path', text='', icon='X').index = index

        box = layout.box()
        box.label(text="Timeline FPS Shortcuts")
        box.prop(self, "show_timeline_fps_shortcuts")
        row = box.row(align=True)
        row.prop(self, "fps_preset_1")
        row.prop(self, "fps_preset_2")
        row.prop(self, "fps_preset_3")
        row.prop(self, "fps_preset_4")

        box = layout.box()
        box.label(text="Show Animation File Extension")
        box.prop(self, "show_nuanmb_extension_on_import")
        box.prop(self, "show_rawanim_extension_on_import")

        draw_anim_layers_settings(layout.box(), self)

        box = layout.box()
        box.label(text="Armature Collection Presets")
        box.prop(self, "collection_preset_directory")

        box = layout.box()
        box.label(text="Plugin Updates")
        from ..updater import version_check
        from ..updater.prompt import skipped_update_label
        row = box.row()
        row.enabled = version_check.UPDATE_STATUS not in {"downloading", "installing", "ready_to_restart"}
        row.prop(self, "update_channel")
        box.prop(self, "show_update_popup")
        skipped = skipped_update_label()
        if skipped:
            row = box.row()
            row.label(text=skipped, icon='CANCEL')
            row.operator("sub.update_clear_skipped", text="Clear", icon='X')
        if version_check.update_is_available():
            row = box.row()
            row.enabled = version_check.UPDATE_STATUS == "idle" and version_check.UPDATE_BLENDER_COMPATIBLE
            text = "Install Stable" if version_check.RETURNING_TO_STABLE else "Download & Install Update"
            row.operator("sub.download_update", text=text, icon='IMPORT')
        row = box.row(align=True)
        row.operator("sub.check_for_updates", text="Check for Updates", icon='FILE_REFRESH')
        row.operator("sub.update_whats_new", text="What's New in This Version", icon='TEXT')

        box = layout.box()
        box.label(text="Smash Viewport")
        box.prop(self, "auto_enable_smash_viewport")

        box = layout.box()
        box.label(text="Interface")
        box.prop(self, "show_panel_help_buttons")
        box.prop(self, "show_progress_badge")
        box.prop(self, "auto_switch_control_tool")

        box = layout.box()
        box.label(text="Additional ParamLabels Files")
        controls = box.row(align=True)
        controls.operator("sub.add_param_labels_path", text="Add", icon="ADD")
        controls.operator("sub.remove_param_labels_path", text="Remove", icon="REMOVE")
        for item in self.param_labels_paths:
            box.prop(item, "path", text="")
        if not self.param_labels_paths:
            box.label(text="No additional files configured.", icon="INFO")


CLASSES = (
    SUB_PG_param_labels_path,
    SUB_PG_model_export_path,
    SUB_PG_model_import_folder,
    SUB_PG_toolbar_button,
    SUB_OP_model_export_path,
    SUB_OP_model_import_folder_pref,
    SUB_AddonPreferences,
)


def _anim_layers_setting():
    from ..anim.layers.anim_layers_compat import integration_setting
    return integration_setting()


def _set_anim_layers_setting(value):
    from ..anim.layers.anim_layers_compat import set_integration_setting
    set_integration_setting(value)


def draw_anim_layers_settings(box, prefs):
    """Preferences section for the Animation Layers integration."""
    from ..anim.layers import anim_layers_compat as layers
    box.label(text="Animation Layers")
    box.prop(prefs, "use_anim_layers_integration")
    info = layers.detect()
    col = box.column(align=True)
    if info is None:
        col.label(text="Animation Layers is not installed or not enabled.", icon='INFO')
    else:
        version = '.'.join(map(str, info.version)) if info.version else 'unknown version'
        col.label(text=f"Animation Layers {version} found.", icon='CHECKMARK')
        if not info.tested:
            col.label(text="This version has not been tested with the Smash add-on.", icon='ERROR')
    if not prefs.use_anim_layers_integration:
        col.label(text="While off, layered objects are treated as single-action objects.")


def _auto_enable_smash_viewport_now():
    try:
        from ..viewport.smash_viewport import auto_enable_if_requested
        auto_enable_if_requested()
    except Exception:
        pass


def get_addon_preferences(context=None):
    context = context or bpy.context
    preferences = getattr(context, "preferences", None) or bpy.context.preferences
    addon = preferences.addons.get(ADDON_MODULE_NAME)
    return addon.preferences if addon is not None else None


def _normalize_folder_key(path: str) -> str:
    if not path:
        return ""
    return os.path.normcase(os.path.normpath(os.path.expanduser(bpy.path.abspath(str(path)).strip())))


def default_model_import_folders(context=None) -> list[tuple[str, str]]:
    """Return ``[(display_label, normalized_path), ...]`` configured in Add-on Preferences."""
    prefs = get_addon_preferences(context)
    if prefs is None:
        return []
    entries = getattr(prefs, "default_model_import_folders", ()) or ()
    result = []
    seen = set()
    for item in entries:
        raw_path = (getattr(item, "path", "") or "").strip()
        if not raw_path:
            continue
        resolved = os.path.normpath(os.path.expanduser(bpy.path.abspath(raw_path)))
        key = os.path.normcase(resolved)
        if key in seen:
            continue
        seen.add(key)
        custom_name = (getattr(item, "name", "") or "").strip()
        label = custom_name if custom_name else resolved
        result.append((label, resolved))
    return result


def label_for_model_import_folder(folder_path: str, context=None) -> str:
    """Return the custom Name for ``folder_path`` if configured in Preferences, else ``folder_path``."""
    if not folder_path:
        return ""
    target_key = _normalize_folder_key(folder_path)
    for label, resolved in default_model_import_folders(context):
        if os.path.normcase(resolved) == target_key:
            return label
    return folder_path


def model_source_folder(obj):
    if obj is None:
        return ''
    return obj.get('sub_smash_model_folder', '') or obj.data.get('sub_smash_model_folder', '')


def configured_model_export_folder(obj, context=None):
    """Return an explicitly configured per-model export folder, or '' if none matches."""
    prefs = get_addon_preferences(context)
    if prefs is None:
        return ''
    def normalized(path):
        return os.path.normcase(os.path.normpath(bpy.path.abspath(path)))
    source = model_source_folder(obj)
    if source:
        for item in prefs.model_export_paths:
            if item.model_folder and item.export_folder and normalized(item.model_folder) == normalized(source):
                return bpy.path.abspath(item.export_folder)
    return ''


def model_export_folder(obj, context=None):
    per_model = configured_model_export_folder(obj, context)
    if per_model:
        return per_model
    prefs = get_addon_preferences(context)
    if prefs is None:
        return ''
    return bpy.path.abspath(prefs.default_model_export_folder) if prefs.default_model_export_folder else ''


def fps_presets(context=None):
    prefs = get_addon_preferences(context)
    if prefs is None:
        return (5, 15, 30, 60)
    values = (
        prefs.fps_preset_1,
        prefs.fps_preset_2,
        prefs.fps_preset_3,
        prefs.fps_preset_4,
    )
    # Avoid duplicate buttons while preserving the configured order.
    return tuple(dict.fromkeys(int(value) for value in values))


def show_animation_extension_on_import(extension, context=None):
    """Return the configured import-name behavior, including safe defaults."""
    extension = extension.lower()
    prefs = get_addon_preferences(context)
    if extension == ".rawanim":
        return True if prefs is None else prefs.show_rawanim_extension_on_import
    if extension == ".nuanmb":
        return False if prefs is None else prefs.show_nuanmb_extension_on_import
    return False


def format_animation_name_on_import(stem, extension, context=None):
    """Format an imported action name using the per-format extension setting."""
    return stem + extension if show_animation_extension_on_import(extension, context) else stem


def show_panel_help_buttons(context=None):
    """Default to showing the help link when preferences are unavailable."""
    prefs = get_addon_preferences(context)
    return True if prefs is None else prefs.show_panel_help_buttons


def auto_switch_control_tool(context=None):
    """Default to leaving the user's tool alone when preferences are unavailable."""
    prefs = get_addon_preferences(context)
    return False if prefs is None else prefs.auto_switch_control_tool


def _toolbar_settings_path():
    return Path(bpy.utils.user_resource('CONFIG')) / 'smash_ultimate_toolbar.json'


def _save_toolbar_settings():
    prefs = get_addon_preferences()
    if prefs is None:
        return
    fields = SUB_PG_toolbar_button.__annotations__
    entries = [{name: list(entry.color) if name == 'color' else getattr(entry, name)
                for name in fields} for entry in prefs.toolbar_buttons]
    path = _toolbar_settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    output = tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent,
                                         prefix=path.name, suffix='.tmp', delete=False)
    try:
        with output:
            json.dump(entries, output, indent=2)
            output.flush()
            os.fsync(output.fileno())
        os.replace(output.name, path)
    except BaseException:
        Path(output.name).unlink(missing_ok=True)
        raise


def _valid_toolbar_value(name, value):
    if name in {'show_icon', 'is_group', 'expanded'}:
        return isinstance(value, bool)
    if name == 'color':
        return (isinstance(value, list) and len(value) == 3
                and all(type(axis) in (int, float) and 0 <= axis <= 1 for axis in value))
    return isinstance(value, str)


def _restore_toolbar_settings():
    prefs = get_addon_preferences()
    if prefs is None or prefs.toolbar_buttons:
        return
    try:
        entries = json.loads(_toolbar_settings_path().read_text(encoding='utf-8'))
    except FileNotFoundError:
        return
    except (OSError, ValueError) as error:
        print(f'[Smash Toolbar] Could not restore settings: {error}')
        return
    fields = SUB_PG_toolbar_button.__annotations__
    if not isinstance(entries, list) or not all(isinstance(entry, dict) for entry in entries):
        print('[Smash Toolbar] Invalid saved settings; file left unchanged')
        return
    # Fields renamed or removed in a later version are skipped instead of discarding every button.
    entries = [{name: value for name, value in entry.items() if name in fields} for entry in entries]
    if not all(_valid_toolbar_value(name, value) for entry in entries for name, value in entry.items()):
        print('[Smash Toolbar] Invalid saved settings; file left unchanged')
        return
    for values in entries:
        entry = prefs.toolbar_buttons.add()
        for name, value in values.items():
            setattr(entry, name, value)


def register():
    for cls in CLASSES:
        if not cls.is_registered:
            bpy.utils.register_class(cls)
    bpy.app.timers.register(_restore_toolbar_settings, first_interval=0.0)


def unregister():
    if bpy.app.timers.is_registered(_restore_toolbar_settings):
        bpy.app.timers.unregister(_restore_toolbar_settings)
    # A failed save (read-only or full config folder) must not stop the add-on from unregistering.
    try:
        _save_toolbar_settings()
    except OSError as error:
        print(f'[Smash Toolbar] Could not save settings: {error}')
    for cls in reversed(CLASSES):
        if cls.is_registered:
            bpy.utils.unregister_class(cls)
