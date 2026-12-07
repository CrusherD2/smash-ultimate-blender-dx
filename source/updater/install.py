"""Install a downloaded update over the add-on folder, all or nothing.

No Blender API here, so it runs off the main thread and under plain pytest.

The folder can't be swapped whole: on Windows a folder holding loaded DLLs
can't be renamed. So each file is copied in beside its destination first
(nothing has changed if that fails), then old files are renamed aside and new
ones into place (renaming a loaded DLL is allowed, overwriting it isn't). If
any rename fails, every rename is undone.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import tempfile
import zipfile

NEW_SUFFIX = '.sub-update-new'
OLD_SUFFIX = '.sub-update-old'

# Left alone in the installed folder, and never installed from the archive.
PROTECTED_NAMES = {'.git', '.venv', '__pycache__', '.current_commit', '.current_update_channel', '.DS_Store', 'Thumbs.db'}
_BINARY_SUFFIXES = ('.pyd', '.so', '.dll', '.dylib')


class InstallError(Exception):
    """The update was not installed; the add-on folder is as it was."""


def _fs_path(path: Path) -> Path:
    """Return an extended-length path on Windows so >260-char paths don't fail with WinError 3."""
    if os.name != 'nt':
        return Path(path)
    text = os.path.abspath(os.fspath(path))
    if text.startswith('\\\\?\\'):
        return Path(text)
    if text.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + text[2:])
    return Path('\\\\?\\' + text)


def _protected(relative: Path) -> bool:
    return any(part in PROTECTED_NAMES for part in relative.parts) or relative.suffix == '.pyc'


def _files(folder: Path) -> set[Path]:
    folder = _fs_path(folder)
    found = set()
    for root, dirs, files in os.walk(folder):
        root_path = Path(root)
        dirs[:] = [name for name in dirs if name not in PROTECTED_NAMES]
        for name in files:
            relative = (root_path / name).relative_to(folder)
            if not _protected(relative) and not name.endswith((NEW_SUFFIX, OLD_SUFFIX)):
                found.add(relative)
    return found


def _with_suffix(path: Path, suffix: str) -> Path:
    return path.with_name(path.name + suffix)


def _extracted_root(extract_dir: Path) -> Path:
    extract_dir = _fs_path(extract_dir)
    entries = list(extract_dir.iterdir())
    if len(entries) != 1 or not entries[0].is_dir():
        raise InstallError('Unexpected archive structure: expected a single top-level folder')
    root = entries[0]
    init = root / '__init__.py'
    if not init.is_file() or 'bl_info' not in init.read_text(encoding='utf-8', errors='replace'):
        raise InstallError('The download is not this add-on (no __init__.py with bl_info)')
    return root


def install_archive(archive: Path, addon_dir: Path) -> tuple[int, int]:
    """Install the add-on in `archive` (a GitHub source zip) over `addon_dir`.

    Returns (files installed, files removed). Raises InstallError, with the
    folder unchanged, if anything goes wrong.
    """
    archive, addon_dir = _fs_path(Path(archive)), _fs_path(Path(addon_dir))
    with tempfile.TemporaryDirectory(prefix='.sub-update-', dir=addon_dir.parent) as extract:
        extract_dir = _fs_path(Path(extract))
        try:
            with zipfile.ZipFile(archive) as zipped:
                zipped.extractall(extract_dir)
        except (OSError, zipfile.BadZipFile) as error:
            raise InstallError(f'Could not open the download: {error}') from error
        root = _extracted_root(extract_dir)

        incoming = _files(root)
        removed = _files(addon_dir) - incoming

        # 1. Copy every new file in beside its destination. The old files are untouched.
        staged: list[Path] = []
        try:
            for relative in sorted(incoming):
                destination = _fs_path(addon_dir / relative)
                destination.parent.mkdir(parents=True, exist_ok=True)
                staged_path = _with_suffix(destination, NEW_SUFFIX)
                staged.append(staged_path)
                shutil.copy2(_fs_path(root / relative), staged_path)
        except OSError as error:
            for path in staged:
                path.unlink(missing_ok=True)
            raise InstallError(f'Could not copy the update into place: {error}') from error

        # 2. Rename old files aside and new ones in, undoing it all if any rename fails.
        done: list[tuple[str, Path]] = []
        try:
            for relative in sorted(incoming):
                destination = _fs_path(addon_dir / relative)
                if destination.exists():
                    os.replace(destination, _with_suffix(destination, OLD_SUFFIX))
                    done.append(('aside', destination))
                os.replace(_with_suffix(destination, NEW_SUFFIX), destination)
                done.append(('placed', destination))
            for relative in sorted(removed):
                destination = _fs_path(addon_dir / relative)
                os.replace(destination, _with_suffix(destination, OLD_SUFFIX))
                done.append(('aside', destination))
        except OSError as error:
            for action, destination in reversed(done):
                try:
                    if action == 'placed':
                        os.replace(destination, _with_suffix(destination, NEW_SUFFIX))
                    else:
                        os.replace(_with_suffix(destination, OLD_SUFFIX), destination)
                except OSError:
                    pass
            for path in staged:
                path.unlink(missing_ok=True)
            raise InstallError(f'Could not replace the add-on files, so none were changed: {error}') from error

    # 3. The old files can go now; a DLL Blender still has loaded goes on the next start.
    remove_leftovers(addon_dir)
    _remove_empty_folders(addon_dir)
    return len(incoming), len(removed)


def remove_leftovers(addon_dir: Path) -> None:
    """Delete old files set aside by an update, including the old updater's `*.dll.old` backups."""
    addon_dir = _fs_path(Path(addon_dir))
    for root, dirs, files in os.walk(addon_dir):
        dirs[:] = [name for name in dirs if name not in ('.git', '.venv')]
        for name in files:
            legacy = name.endswith('.old') and name[:-4].endswith(_BINARY_SUFFIXES)
            if name.endswith((OLD_SUFFIX, NEW_SUFFIX)) or legacy:
                try:
                    os.remove(os.path.join(root, name))
                except OSError:
                    pass


def _remove_empty_folders(addon_dir: Path) -> None:
    addon_dir = _fs_path(Path(addon_dir))
    for root, dirs, files in os.walk(addon_dir, topdown=False):
        path = Path(root)
        if path != addon_dir and not any(path.iterdir()) and not _protected(path.relative_to(addon_dir)):
            try:
                path.rmdir()
            except OSError:
                pass
