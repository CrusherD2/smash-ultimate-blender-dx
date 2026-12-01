"""User-level ParamLabels.csv used for smash hash40 read/write.

The live file lives in a per-user folder outside the addon install so updates
cannot overwrite custom labels:

    Windows: %APPDATA%/Smash Ultimate Labels/ParamLabels.csv
    Other:   $XDG_CONFIG_HOME/Smash Ultimate Labels/ParamLabels.csv
             (falls back to ~/.config/Smash Ultimate Labels)

If the file is missing it is downloaded from CrusherD2/param-labels (patch-1).
The bundled copy shipped with the addon is only used as a fallback, and any
extra hashes already written there are merged in on first setup.
"""

from __future__ import annotations

import contextlib
import contextvars
import csv
import os
import re
import shutil
import tempfile
import urllib.request
from pathlib import Path
from collections.abc import Iterable

LABELS_DIR_NAME = "Smash Ultimate Labels"
LABELS_FILENAME = "ParamLabels.csv"
DOWNLOAD_URL = (
    "https://raw.githubusercontent.com/CrusherD2/param-labels/refs/heads/patch-1/ParamLabels.csv"
)
_MIN_FILE_BYTES = 1024

_known_hashes: set[str] | None = None


def labels_directory() -> Path:
    if os.name == "nt":
        roaming = os.environ.get("APPDATA")
        if roaming:
            return Path(roaming) / LABELS_DIR_NAME
        return Path.home() / "AppData" / "Roaming" / LABELS_DIR_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    if xdg:
        return Path(xdg) / LABELS_DIR_NAME
    return Path.home() / ".config" / LABELS_DIR_NAME


def labels_path() -> Path:
    return labels_directory() / LABELS_FILENAME


def bundled_labels_path() -> Path:
    return Path(__file__).resolve().parent.parent / "dependencies" / "pyprc" / LABELS_FILENAME


def _is_usable_labels_file(path: Path) -> bool:
    try:
        return path.is_file() and path.stat().st_size >= _MIN_FILE_BYTES
    except OSError:
        return False


def _label_to_hex(label: str) -> str:
    from ..dependencies import pyprc

    hash_obj = pyprc.hash(label)
    if hasattr(hash_obj, "value"):
        hash_int = hash_obj.value
    elif hasattr(hash_obj, "__int__"):
        hash_int = hash_obj.__int__()
    else:
        text = str(hash_obj)
        hash_int = int(text, 16) if text.startswith("0x") else int(text)
    return f"0x{hash_int:010x}"


def _looks_like_hash40(value: object) -> bool:
    if not isinstance(value, str):
        return False
    if len(value) != 12:
        return False
    return value.startswith("0x") and all(c in "0123456789abcdefABCDEF" for c in value[2:])


# pyprc's loader panics on any line that isn't ``0x<hex>,<label>`` (a blank
# line is enough), and the panic poisons its label lock until Blender restarts.
_VALID_LINE = re.compile(rb"0x[0-9a-fA-F]{1,16},")
_UTF8_BOM = b"\xef\xbb\xbf"
_repaired: dict[Path, tuple[int, int]] = {}


def _is_valid_line(line: bytes) -> bool:
    if not _VALID_LINE.match(line):
        return False
    try:
        line.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def repair_labels_file(path: str | os.PathLike) -> int:
    """Drop lines pyprc can't parse, keeping a ``.bak`` of the original.

    Returns how many lines were removed.
    """
    path = Path(path)
    stat_key = _stat_key(path)
    if stat_key is None or _repaired.get(path) == stat_key:
        return 0
    data = path.read_bytes()
    body = data[len(_UTF8_BOM):] if data.startswith(_UTF8_BOM) else data
    lines = body.split(b"\n")
    ends_with_newline = lines[-1] == b""
    if ends_with_newline:
        lines.pop()
    kept = [line for line in lines if _is_valid_line(line.rstrip(b"\r"))]
    removed = len(lines) - len(kept)
    if removed or body is not data:
        shutil.copyfile(path, path.with_name(path.name + ".bak"))
        tail = b"\n" if ends_with_newline and kept else b""
        _atomic_write_bytes(path, b"\n".join(kept) + tail)
    stat_key = _stat_key(path)
    if stat_key is not None:
        _repaired[path] = stat_key
    return removed


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    fd, tmp_name = tempfile.mkstemp(prefix="ParamLabels_", suffix=".csv", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        raise


def _needs_leading_newline(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    with open(path, "rb") as handle:
        handle.seek(-1, os.SEEK_END)
        return handle.read(1) not in (b"\n", b"\r")


def _read_hash_set(path: Path) -> set[str]:
    hashes: set[str] = set()
    if not path.is_file():
        return hashes
    with open(path, "r", encoding="utf-8", errors="replace") as handle:
        for row in csv.reader(handle):
            if row:
                hashes.add(row[0].strip())
    return hashes


def _deduplicate_csv(path: Path) -> None:
    """Remove duplicate CSV rows while preserving their original order."""
    if not path.is_file():
        return
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as handle:
        rows = list(csv.reader(handle))
    seen = set()
    unique = []
    for row in rows:
        key = tuple(row)
        if key not in seen:
            seen.add(key)
            unique.append(row)
    if len(unique) != len(rows):
        # Write beside it and swap, so a crash mid-write can't lose the user's labels.
        fd, tmp_name = tempfile.mkstemp(prefix="ParamLabels_", suffix=".csv", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
                csv.writer(handle).writerows(unique)
            os.replace(tmp_name, path)
        except Exception:
            try:
                os.remove(tmp_name)
            except OSError:
                pass
            raise


# Hashes already in each file we appended to, keyed by the file's (size, mtime)
# when we last read or wrote it. Swing and export add labels one at a time, and
# re-reading a 90k-line file for each one cost about 120 ms per label.
_file_hashes: dict[Path, tuple[tuple[int, int], set[str]]] = {}


def _stat_key(path: Path) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return stat.st_size, stat.st_mtime_ns


def _existing_hashes(path: Path) -> set[str]:
    cached = _file_hashes.get(path)
    if cached is not None and cached[0] == _stat_key(path):
        return cached[1]
    # New to us, or changed by someone else since: tidy it and read it once.
    _deduplicate_csv(path)
    return _read_hash_set(path)


def _append_entries(path: Path, entries: list[tuple[str, str]]) -> tuple[int, int]:
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = _existing_hashes(path)
    new_entries = []
    for hash_hex, label in entries:
        # A line break inside a label would split it into lines pyprc rejects.
        if "\n" in label or "\r" in label:
            continue
        if hash_hex not in existing:
            new_entries.append((hash_hex, label))
            existing.add(hash_hex)
    if new_entries:
        needs_newline = _needs_leading_newline(path)
        with open(path, "a", encoding="utf-8", newline="") as handle:
            if needs_newline:
                handle.write("\n")
            csv.writer(handle).writerows(new_entries)
    stat_key = _stat_key(path)
    if stat_key is not None:
        _file_hashes[path] = (stat_key, existing)
    return len(new_entries), len(entries) - len(new_entries)


def _reset_hash_cache() -> None:
    global _known_hashes
    _known_hashes = None


def _ensure_known_hashes(path: Path) -> set[str]:
    global _known_hashes
    if _known_hashes is None:
        _known_hashes = _read_hash_set(path)
    return _known_hashes


def _download_official(dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(
        DOWNLOAD_URL,
        headers={"User-Agent": "SmashUltimateBlenderDeluxe"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read()
    if len(data) < _MIN_FILE_BYTES:
        raise RuntimeError(f"Downloaded ParamLabels.csv is too small ({len(data)} bytes)")
    fd, tmp_name = tempfile.mkstemp(
        prefix="ParamLabels_",
        suffix=".csv",
        dir=str(dest.parent),
    )
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(data)
        os.replace(tmp_name, dest)
    except Exception:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        raise


def _copy_bundled(dest: Path) -> None:
    bundled = bundled_labels_path()
    if not _is_usable_labels_file(bundled):
        raise FileNotFoundError(
            f"Bundled ParamLabels.csv is missing or empty: {bundled}"
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(bundled, dest)


def _merge_extra_labels(src: Path, dest: Path) -> int:
    if not src.is_file() or src.resolve() == dest.resolve():
        return 0
    dest_hashes = _read_hash_set(dest)
    extras: list[list[str]] = []
    with open(src, "r", encoding="utf-8", errors="replace") as handle:
        for row in csv.reader(handle):
            if not row:
                continue
            hash_hex = row[0].strip()
            if len(row) < 2 or not _is_valid_line(f"{hash_hex},".encode("utf-8")):
                continue
            if hash_hex not in dest_hashes:
                extras.append(row)
                dest_hashes.add(hash_hex)
    if not extras:
        return 0
    needs_newline = _needs_leading_newline(dest)
    with open(dest, "a", encoding="utf-8", newline="") as handle:
        if needs_newline:
            handle.write("\n")
        writer = csv.writer(handle)
        writer.writerows(extras)
    return len(extras)


def ensure_param_labels() -> Path:
    """Return the user ParamLabels.csv path, creating it if needed."""
    dest = labels_path()
    if _is_usable_labels_file(dest):
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []
    try:
        _download_official(dest)
        print(f"Downloaded ParamLabels.csv to {dest}")
    except Exception as exc:
        errors.append(f"download failed: {exc}")
        try:
            _copy_bundled(dest)
            print(f"Copied bundled ParamLabels.csv to {dest}")
        except Exception as copy_exc:
            errors.append(f"bundled copy failed: {copy_exc}")
            raise RuntimeError(
                "Could not create ParamLabels.csv at "
                f"{dest} ({'; '.join(errors)})"
            ) from copy_exc

    bundled = bundled_labels_path()
    try:
        merged = _merge_extra_labels(bundled, dest)
        if merged:
            print(f"Merged {merged} extra hash label(s) from {bundled}")
    except Exception as exc:
        print(f"Warning: Could not merge bundled ParamLabels.csv extras: {exc}")

    _reset_hash_cache()
    return dest


def load_labels_file(path: str | os.PathLike) -> None:
    """Repair ``path`` if needed and load it into pyprc.

    pyprc reports bad input as a Rust panic, which derives from BaseException
    and slips past ``except Exception``; it is re-raised here as RuntimeError.
    """
    from ..dependencies import pyprc

    try:
        removed = repair_labels_file(path)
        if removed:
            print(f"Removed {removed} malformed line(s) from {path} (original kept as .bak)")
    except OSError as exc:
        print(f"Warning: Could not check {path} for malformed lines: {exc}")
    try:
        pyprc.hash.load_labels(str(path))
    except (KeyboardInterrupt, SystemExit):
        raise
    except BaseException as exc:
        if "PoisonError" in str(exc):
            raise RuntimeError(
                "pyprc's label table is locked by an earlier failed load; restart Blender"
            ) from None
        raise RuntimeError(f"pyprc could not load {path}: {exc}") from None


def load_param_labels() -> Path:
    """Ensure the user labels file exists and load it into pyprc."""
    path = ensure_param_labels()
    load_labels_file(path)
    return path


# Labels queued by deferred_hash_labels(); None when writes go straight to the CSV.
_deferred_labels: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar('_deferred_labels', default=None)


@contextlib.contextmanager
def deferred_hash_labels():
    """Queue add_hash_label() calls and write them in one batch on exit.

    Every single write re-reads the whole ~90k-row CSV, so bulk operations
    (swing import) that name hundreds of things wrap themselves in this.
    """
    if _deferred_labels.get() is not None:
        yield
        return
    queued: list[str] = []
    token = _deferred_labels.set(queued)
    try:
        yield
    finally:
        _deferred_labels.reset(token)
        if queued:
            _added, _skipped, _files, error = batch_add_hash_labels(queued)
            if error:
                print(f"Error adding hashes to ParamLabels.csv: {error}")


def add_hash_label(
    label: str | None,
    *,
    reload: bool = False,
    extra_paths: Iterable[str | os.PathLike] = (),
) -> bool:
    """Append hash40(label) to the user ParamLabels.csv if it is not already present."""
    if not label or not isinstance(label, str):
        return False
    if _looks_like_hash40(label):
        return True
    queued = _deferred_labels.get()
    if queued is not None and not extra_paths and not reload:
        queued.append(label)
        return True

    try:
        path = ensure_param_labels()
        hash_hex = _label_to_hex(label)
        destinations = [path]
        for extra_path in extra_paths:
            resolved = Path(extra_path).expanduser().resolve()
            if resolved not in destinations:
                destinations.append(resolved)
        for destination in destinations:
            added, _skipped = _append_entries(destination, [(hash_hex, label)])
            if added:
                print(f"Added hash to {destination}: {hash_hex},{label}")
        _reset_hash_cache()
        if reload:
            load_param_labels()
        return True
    except Exception as exc:
        print(f"Error adding hash to ParamLabels.csv: {exc}")
        return False


def add_hash_labels(*labels: str, reload: bool = False) -> None:
    for label in labels:
        add_hash_label(label, reload=False)
    if reload:
        try:
            load_param_labels()
        except Exception as exc:
            print(f"Warning: Could not reload ParamLabels.csv: {exc}")


def batch_add_hash_labels(
    labels: Iterable[str],
    extra_paths: Iterable[str | os.PathLike] = (),
) -> tuple[int, int, int, str | None]:
    """Hash labels once and batch append them to the user and configured CSVs.

    This function performs no Blender API calls and can safely run in a worker
    thread. Returns ``(added, skipped, file_count, error_message)``.
    """
    try:
        primary = ensure_param_labels()
        destinations = [primary]
        for extra_path in extra_paths:
            if not extra_path:
                continue
            resolved = Path(extra_path).expanduser().resolve()
            if resolved not in destinations:
                destinations.append(resolved)

        entries = []
        seen_labels = set()
        for label in labels:
            if not label or label in seen_labels or _looks_like_hash40(label):
                continue
            seen_labels.add(label)
            entries.append((_label_to_hex(label), label))

        total_added = 0
        total_skipped = 0
        for destination in destinations:
            added, skipped = _append_entries(destination, entries)
            total_added += added
            total_skipped += skipped
        _reset_hash_cache()
        return total_added, total_skipped, len(destinations), None
    except Exception as exc:
        return 0, 0, 0, str(exc)
