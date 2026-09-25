"""Read transition frames from ACMD game scripts.

Looks in the moveset's own Rust (smashline) source first, then falls back to
the base fighter's dumped scripts. Both share the layout

    unsafe extern "C" fn game_dash(agent: &mut L2CAgentBase) {
        frame(agent.lua_state_agent, 11.0);
        if macros::is_excute(agent) {
            WorkModule::enable_transition_term(..., *FIGHTER_STATUS_TRANSITION_TERM_ID_DASH_TO_RUN);
        }
    }

Pure Python (no bpy / relative imports) so it can be unit tested outside Blender.
"""
from __future__ import annotations

from pathlib import Path
import re
import urllib.request

DASH_TO_RUN = 'FIGHTER_STATUS_TRANSITION_TERM_ID_DASH_TO_RUN'
DUMP_ROOT = 'https://raw.githubusercontent.com/WuBoytH/SSBU-Dumped-Scripts/main/smashline'
FETCH_TIMEOUT = 10

_SCRIPT_START = re.compile(r'fn\s+(\w+)\s*\(')
_FRAME = re.compile(r'(?<![\w:.])frame\s*\(\s*[^,()]+,\s*([0-9]+(?:\.[0-9]*)?)\s*\)')
_WAIT = re.compile(r'(?<![\w:.])wait\s*\(\s*[^,()]+,\s*([0-9]+(?:\.[0-9]*)?)\s*\)')
_FIGHTER = re.compile(r'[\\/]fighter[\\/]([^\\/]+)(?:[\\/]|$)', re.IGNORECASE)
_SKIPPED_DIRS = {'target', 'node_modules'}


def transition_frame(text, script='game_dash', term=DASH_TO_RUN):
    """ACMD frame (counting from 1) at which script enables term, or None."""
    current = None
    for line in text.splitlines():
        start = _SCRIPT_START.search(line)
        if start:
            current = 1.0 if start.group(1) == script else None
            continue
        if current is None:
            continue
        match = _FRAME.search(line)
        if match:
            current = float(match.group(1))
        match = _WAIT.search(line)
        if match:
            current += float(match.group(1))
        if term in line:
            return current
    return None


def frame_index(acmd_frame):
    """Animation frame index for an ACMD frame: ACMD frames count from 1."""
    return int(round(acmd_frame)) - 1


def fighter_from_path(path):
    match = _FIGHTER.search(str(path or ''))
    return match.group(1).casefold() if match else None


def find_moveset_root(path):
    """Nearest folder at or above path holding a Cargo.toml (the Rust plugin workspace)."""
    if not path:
        return None
    folder = Path(path)
    for candidate in (folder, *folder.parents):
        if (candidate / 'Cargo.toml').is_file():
            return candidate
    return None


def _source_files(root):
    for path in sorted(Path(root).rglob('*.rs')):
        parts = path.relative_to(root).parts[:-1]
        if any(part.startswith('.') or part in _SKIPPED_DIRS for part in parts):
            continue
        yield path


def find_override(root, script='game_dash', term=DASH_TO_RUN, fighter=None):
    """(frame, file) from the moveset's own source, preferring files under the fighter's folder."""
    found = []
    for path in _source_files(root):
        try:
            text = path.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        frame = transition_frame(text, script, term)
        if frame is not None:
            found.append((frame, path))
    if fighter:
        for frame, path in found:
            if fighter in (part.casefold() for part in path.parts):
                return frame, path
    return found[0] if found else None


def dump_url(fighter, motion_file='Dash'):
    return f'{DUMP_ROOT}/lua2cpp_{fighter}/{fighter}/{motion_file}.txt'


def _fetch(url):
    with urllib.request.urlopen(url, timeout=FETCH_TIMEOUT) as response:
        return response.read().decode('utf-8', errors='replace')


def resolve_dash_to_run(motion_folder, source_folder='', fetch=_fetch):
    """(ACMD frame, where it came from) for Dash -> Run.

    Order: an explicit source folder, the moveset's Rust source (found by
    walking up from the motion folder to Cargo.toml), then the base fighter's
    dumped Dash script. Raises LookupError with a readable reason.
    """
    fighter = fighter_from_path(motion_folder)
    for root in (source_folder, find_moveset_root(motion_folder)):
        if root and Path(root).is_dir():
            override = find_override(root, fighter=fighter)
            if override is not None:
                frame, path = override
                return frame, str(path)
    if not fighter:
        raise LookupError(
            "Couldn't tell which fighter this is: import the animation from a "
            "fighter/<name>/motion folder, or choose an ACMD source folder")
    url = dump_url(fighter, 'Dash')
    try:
        text = fetch(url)
    except Exception as error:  # network, HTTP 404, timeouts
        raise LookupError(f"Couldn't download {fighter}'s Dash script: {error}") from error
    frame = transition_frame(text)
    if frame is None:
        raise LookupError(f"{fighter}'s Dash script never enables Dash -> Run")
    return frame, url
