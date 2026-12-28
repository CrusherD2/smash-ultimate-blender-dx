"""Vanilla game files, from an extracted game dump or straight from the game's ``data.arc``.

Importers and external tools need files on the disk, so with a ``data.arc`` the game dump is a
folder in Blender's cache that starts out empty: ``fetch`` extracts a folder of it the first time
it's needed, and does nothing for any other path. Extracted folders are kept, because .blend files
remember them, and are never written over.
"""
from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from zlib import crc32

import bpy
from bpy.props import BoolProperty, EnumProperty
from bpy.types import Operator

from . import data_arc
from .data_arc import ArcError

# By arc path: ((size, modified), the folder its files are extracted to or None if it isn't an arc).
_roots: dict[str, tuple[tuple, Path | None]] = {}
# The last arc opened: ((path, size, modified), GameArc or the ArcError it failed with).
_opened: tuple[tuple, data_arc.GameArc | ArcError] | None = None


def cache_folder() -> Path:
    base = getattr(bpy.app, 'cachedir', '') or tempfile.gettempdir()
    return Path(base) / 'smash_ultimate_blender' / 'data_arc'


def _absolute(path) -> str:
    return os.path.normpath(os.path.expanduser(bpy.path.abspath(str(path).strip()))) if path else ''


def game_dump_path(context=None) -> str:
    """The game dump folder or ``data.arc`` chosen in the add-on preferences, or ''."""
    from .addon_preferences import get_addon_preferences
    prefs = get_addon_preferences(context)
    if prefs is None:
        return ''
    if getattr(prefs, 'game_files_source', 'DUMP') == 'ARC':
        return getattr(prefs, 'game_data_arc', '') or ''
    return getattr(prefs, 'game_dump_folder', '') or ''


def _stamp(path: str) -> tuple | None:
    try:
        info = os.stat(path)
    except OSError:
        return None
    return info.st_size, info.st_mtime_ns


def arc_root(path) -> Path | None:
    """The folder the files of the ``data.arc`` at ``path`` are extracted to, or None if ``path``
    isn't one. Cheap enough to call while drawing."""
    path = _absolute(path)
    stamp = _stamp(path) if path else None
    if stamp is None:
        return None
    known = _roots.get(path)
    if known is None or known[0] != stamp:
        header = data_arc.read_header(path)
        # Another version of the game has another size, or tables in another place.
        root = cache_folder() / f'{stamp[0]:x}-{crc32(header):08x}' if header else None
        known = _roots[path] = (stamp, root)
    return known[1]


def active_arc(context=None) -> str:
    """The ``data.arc`` in use as the game dump, or ''."""
    path = game_dump_path(context)
    return _absolute(path) if arc_root(path) is not None else ''


def open_arc(path) -> data_arc.GameArc:
    """Open the arc, or return it if it's open already. Raises ``ArcError``."""
    global _opened
    path = _absolute(path)
    key = (path, _stamp(path))
    if _opened is None or _opened[0] != key:
        _opened = None
        try:
            names = data_arc.load_names(path, cache_folder(), getattr(bpy.app, 'online_access', True))
            opened = data_arc.GameArc(path, names)
        except ArcError as error:
            # Remembered, so drawing and frame changes don't try over and over.
            opened = error
        _opened = key, opened
    if isinstance(_opened[1], ArcError):
        raise _opened[1]
    return _opened[1]


def retry():
    """Let an arc that couldn't be opened be tried again."""
    global _opened
    if _opened is not None and isinstance(_opened[1], ArcError):
        _opened = None


def arc_status(path) -> tuple[str, str]:
    """What to show below the arc's setting: (text, icon). Doesn't open it."""
    if not path:
        return "Choose the game's data.arc.", 'INFO'
    if arc_root(path) is None:
        return 'This file is not a Smash Ultimate data.arc.', 'ERROR'
    path = _absolute(path)
    if _opened is not None and _opened[0] == (path, _stamp(path)):
        if isinstance(_opened[1], ArcError):
            return str(_opened[1]), 'ERROR'
        return 'data.arc is open. Files are extracted as they are needed.', 'CHECKMARK'
    return 'Files are extracted from data.arc as they are needed.', 'CHECKMARK'


def _locate(folder) -> tuple[str, str, Path] | None:
    """The arc ``folder`` is extracted from: (arc path, path in the arc, its root)."""
    folder = _absolute(folder)
    if not folder:
        return None
    # An arc given to `arc_root` directly counts too, not only the one in the preferences.
    active_arc()
    for path, (_stamp_of, root) in reversed(_roots.items()):
        if root is None:
            continue
        try:
            inside = os.path.relpath(folder, root)
        except ValueError:
            # On another drive.
            continue
        if inside == '.' or not inside.startswith('..'):
            return path, '' if inside == '.' else inside.replace(os.sep, '/').lower(), root
    return None


def is_extracted(folder) -> bool:
    """Whether ``folder`` is in the cache, where the user's own files shouldn't be saved."""
    folder = os.path.normcase(_absolute(folder))
    return bool(folder) and folder.startswith(os.path.join(os.path.normcase(str(cache_folder())), ''))


def fetch(folder, *, recursive: bool = False) -> None:
    """Make sure the files in ``folder`` are on the disk, if it's one of the arc's.

    Raises ``ArcError``. A folder that the arc doesn't have is left missing.
    """
    found = _locate(folder)
    if found is None:
        return
    path, inside, root = found
    if not recursive and data_arc.has_files(root / inside):
        return
    arc = open_arc(path)
    pending = [inside]
    while pending:
        inside = pending.pop()
        try:
            data_arc.extract_folder(arc, inside, root / inside)
        except OSError as error:
            raise ArcError(f'Could not extract {inside} from data.arc: {error}') from error
        if recursive and inside in arc.folders:
            pending.extend(f'{inside}/{name}' for name in arc.folders[inside].folders)


def fetch_model(folder) -> None:
    """``fetch`` a model's folder, and the animations and .prc files that go with it."""
    fetch(folder)
    parts = list(Path(folder).parts)
    for index in range(len(parts) - 1, -1, -1):
        if parts[index].lower() == 'model':
            parts[index] = 'motion'
            fetch(Path(*parts))
            return


def model_costumes(folder) -> list[tuple[str, str, list[str]]] | None:
    """The costumes of a model in the arc, extracted or not: ``[(name, folder, file names)]``.
    None when ``folder`` isn't one of the arc's models. Raises ``ArcError``."""
    found = _locate(folder)
    if found is None or not found[1]:
        return None
    path, inside, root = found
    arc = open_arc(path)
    costumes = arc.model_groups().get(inside)
    if costumes is None:
        return None
    paths = [f'{inside}/{name}' for name in costumes] or [inside]
    return [(item.rpartition('/')[2], str(root / item), list(arc.folders[item].files)) for item in paths]


# Blender doesn't keep the strings of an enum's items, so these have to stay alive.
_enum_items: dict[str, tuple[object, list]] = {}


def _listed(kind, describe):
    path = active_arc()
    try:
        arc = open_arc(path) if path else None
    except ArcError:
        arc = None
    if arc is None:
        return []
    known = _enum_items.get(kind)
    if known is None or known[0] is not arc:
        known = _enum_items[kind] = (arc, describe(arc))
    return known[1]


# Listed before the rest, which is mostly the parts of stages.
_LISTED_FIRST = ('fighter/', 'item/', 'assist/', 'pokemon/', 'boss/', 'enemy/')


def _listing_order(entry):
    path = entry[0]
    return next((index for index, top in enumerate(_LISTED_FIRST) if path.startswith(top)), len(_LISTED_FIRST)), path


def _model_items(_self, _context):
    return _listed('MODELS', lambda arc: [
        (path, path, f'{len(costumes)} costumes' if costumes else 'One model')
        for path, costumes in sorted(arc.model_groups().items(), key=_listing_order)])


def _animation_items(_self, _context):
    return _listed('ANIMATIONS', lambda arc: [
        (path, path, f'{count} animations')
        for path, count in sorted(arc.animation_folders().items(), key=_listing_order)])


class _ArcSearch:
    """Shared by the operators that pick something from the arc by name."""
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        if active_arc(context):
            return True
        cls.poll_message_set('Choose a data.arc in the add-on preferences first')
        return False

    def invoke(self, context, _event):
        try:
            open_arc(active_arc(context))
        except ArcError as error:
            self.report({'ERROR'}, str(error))
            retry()
            return {'CANCELLED'}
        context.window_manager.invoke_search_popup(self)
        return {'FINISHED'}


class SUB_OP_arc_model_search(_ArcSearch, Operator):
    bl_idname = 'sub.arc_model_search'
    bl_label = 'Choose Model from data.arc'
    bl_description = "Search the game's data.arc for a model to import, such as mario or beamsword"
    # Blender only looks for this in the class itself, not in the shared one.
    bl_property = 'path'

    path: EnumProperty(name='Model', items=_model_items)

    def execute(self, context):
        from ..model.import_model import refresh_model_import_list
        folder = arc_root(active_arc(context)) / self.path
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.report({'ERROR'}, f'Could not use the cache folder: {error}')
            return {'CANCELLED'}
        ssp = context.scene.sub_scene_properties
        ssp.model_import_folder_path = str(folder)
        refresh_model_import_list(ssp, str(folder))
        if context.area is not None:
            context.area.tag_redraw()
        return {'FINISHED'}


class SUB_OP_arc_animation_search(_ArcSearch, Operator):
    bl_idname = 'sub.arc_animation_search'
    bl_label = 'Choose Animation Folder from data.arc'
    bl_description = "Search the game's data.arc for a folder of animations to import from"
    bl_property = 'path'

    path: EnumProperty(name='Animation Folder', items=_animation_items)
    overlay: BoolProperty(options={'HIDDEN'})

    def execute(self, context):
        from ..anim.import_anim import add_animation_folder
        folder = arc_root(active_arc(context)) / self.path
        try:
            fetch(folder)
        except ArcError as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        result = add_animation_folder(self, context, str(folder), self.overlay)
        if context.area is not None:
            context.area.tag_redraw()
        return result


class SUB_OP_arc_clear_extracted(Operator):
    bl_idname = 'sub.arc_clear_extracted'
    bl_label = 'Delete Extracted Files'
    bl_description = ("Delete the files that were extracted from data.arc. They are extracted again when "
                      "needed, but changes you made to them are lost")

    @classmethod
    def poll(cls, _context):
        return cache_folder().is_dir()

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title='Delete Extracted Files?',
            message='Files extracted from data.arc will be deleted, including any you changed or saved there.',
            confirm_text='Delete', icon='WARNING')

    def execute(self, _context):
        failed = 0
        for folder in cache_folder().iterdir():
            # The list of file names is kept.
            if folder.is_dir():
                shutil.rmtree(folder, ignore_errors=True)
                failed += folder.exists()
        if failed:
            self.report({'WARNING'}, 'Some files are in use and were not deleted')
            return {'FINISHED'}
        self.report({'INFO'}, 'Deleted the files extracted from data.arc')
        return {'FINISHED'}


def draw_source(layout, prefs):
    """The setting for where game files come from."""
    row = layout.row(align=True)
    row.prop(prefs, 'game_files_source', expand=True)
    if prefs.game_files_source == 'ARC':
        layout.prop(prefs, 'game_data_arc', text='')
        text, icon = arc_status(prefs.game_data_arc)
        if icon != 'CHECKMARK':
            layout.label(text=text, icon=icon)
    else:
        layout.prop(prefs, 'game_dump_folder', text='')


CLASSES = (SUB_OP_arc_model_search, SUB_OP_arc_animation_search, SUB_OP_arc_clear_extracted)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    global _opened
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    _opened = None
    _roots.clear()
    _enum_items.clear()
