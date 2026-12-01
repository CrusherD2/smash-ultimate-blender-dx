"""Install the add-on's bundled presets without overwriting the user's edits.

Presets used to be copied over the user's preset folder on every start, so any
change someone made to a bundled preset (a retarget mapping, swing values) was
lost the next time Blender opened. A small record beside the presets remembers
what was installed; a preset is updated only while it still matches that.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil

RECORD_NAME = '.sub_bundled_presets.json'


def _digest(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def sync_presets(bundled: list[Path], destination: Path) -> None:
    """Copy each bundled preset file into `destination`, keeping files the user changed."""
    destination.mkdir(parents=True, exist_ok=True)
    record_path = destination / RECORD_NAME
    try:
        record = json.loads(record_path.read_text(encoding='utf-8'))
        if not isinstance(record, dict):
            record = {}
    except (OSError, ValueError):
        record = {}

    for source in bundled:
        target = destination / source.name
        new = _digest(source)
        current = _digest(target)
        if current is None or current == record.get(source.name):
            # Missing, or exactly what we installed last time: safe to (re)install.
            if current != new:
                shutil.copy2(source, target)
            record[source.name] = new
        elif current == new:
            record[source.name] = new
        # Otherwise the user edited it (or it predates the record): leave it alone.

    try:
        record_path.write_text(json.dumps(record, indent=1, sort_keys=True), encoding='utf-8')
    except OSError:
        pass
