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


def locate(folder) -> tuple[str, str, Path] | None:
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


def export_path(path) -> str:
    """Where an export dialog starts: ``path``, or only its file name when that is in the cache."""
    return os.path.basename(path) if is_extracted(path) else str(path)


def folders_below(folder) -> list[Path]:
    """``folder`` and every folder in it that has files, if it's one of the arc's. Raises ``ArcError``."""
    found = locate(folder)
    if found is None:
        return []
    path, inside, root = found
    arc = open_arc(path)
    result, pending = [], [inside]
    while pending:
        inside = pending.pop()
        if inside not in arc.folders:
            continue
        if arc.folders[inside].files:
            result.append(root / inside)
        pending.extend(f'{inside}/{name}'.lstrip('/') for name in reversed(arc.folders[inside].folders))
    return result


def fetch(folder, *, recursive: bool = False) -> None:
    """Make sure the files in ``folder`` are on the disk, if it's one of the arc's.

    Raises ``ArcError``. A folder that the arc doesn't have is left missing.
    """
    if recursive:
        for below in folders_below(folder):
            fetch(below)
        return
    found = locate(folder)
    if found is None:
        return
    path, inside, root = found
    if data_arc.has_files(root / inside):
        return
    try:
        data_arc.extract_folder(open_arc(path), inside, root / inside)
    except OSError as error:
        raise ArcError(f'Could not extract {inside} from data.arc: {error}') from error


def has_file(path) -> bool:
    """Whether a file is on the disk, or in the arc without being extracted yet."""
    path = Path(path)
    if path.is_file():
        return True
    found = locate(path)
    if found is None:
        return False
    try:
        folder = open_arc(found[0]).folders.get(found[1].rpartition('/')[0])
    except ArcError:
        return False
    return folder is not None and path.name.lower() in folder.files


def fetch_model(folder) -> None:
    """``fetch`` a model's folder, and the animations and .prc files that go with it."""
    fetch(folder)
    parts = list(Path(folder).parts)
    for index in range(len(parts) - 1, -1, -1):
        if parts[index].lower() == 'model':
            parts[index] = 'motion'
            fetch(Path(*parts))
            return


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


def register():
    bpy.utils.register_class(SUB_OP_arc_clear_extracted)


def unregister():
    global _opened
    bpy.utils.unregister_class(SUB_OP_arc_clear_extracted)
    _opened = None
    _roots.clear()
