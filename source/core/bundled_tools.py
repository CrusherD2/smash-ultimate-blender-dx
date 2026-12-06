"""Make bundled command-line tools runnable on Linux and macOS.

Blender's add-on installer and the built-in updater extract with Python's
zipfile, which drops Unix permission bits, and macOS quarantines files that were
unpacked by Finder from a downloaded zip. Either one stops a bundled tool such
as ultimate_tex_cli from launching.
"""
import os
import platform
import stat
import subprocess
import sys
from pathlib import Path

_ready: set[str] = set()


def macos_arch_folder() -> str:
    """'arm64' or 'x86' for the running macOS Python (Rosetta reports x86)."""
    machine = platform.machine().lower()
    if machine in {"arm64", "aarch64"}:
        return "arm64"
    if machine in {"x86_64", "i386", "amd64"}:
        return "x86"
    raise RuntimeError(f"Unsupported macOS architecture `{platform.machine()}`")


def ensure_runnable(path: Path) -> Path:
    """Restore the execute bit (and drop macOS quarantine) once per tool per session."""
    path = Path(path)
    key = str(path)
    if key in _ready or sys.platform.startswith("win"):
        return path
    if not path.is_file():
        raise FileNotFoundError(f"Bundled tool is missing: {path}")
    try:
        mode = path.stat().st_mode
        wanted = mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
        if mode != wanted:
            os.chmod(path, wanted)
    except OSError as error:
        if not os.access(path, os.X_OK):
            raise PermissionError(
                f"{path.name} is not executable and its permissions could not be fixed "
                f"({error}). Run: chmod +x \"{path}\""
            ) from error
    if sys.platform == "darwin":
        try:
            subprocess.run(
                ["xattr", "-d", "com.apple.quarantine", str(path)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            pass
    _ready.add(key)
    return path
