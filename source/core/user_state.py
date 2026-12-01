"""Small JSON state that must outlive add-on updates and unsaved preferences.

The add-on folder is replaced on install, and add-on preferences only persist
when Blender's preferences are saved, so answers the user should only have to
give once (skipped update version, the Animation Layers prompt) live in a
file in Blender's user config folder instead.
"""
import json
import os

import bpy

# Named for its first user, the updater; kept so existing installs keep their state.
_STATE_FILE = "updater_state.json"


def _state_path():
    folder = bpy.utils.user_resource('CONFIG', path="smash_ultimate_blender", create=True)
    return os.path.join(folder, _STATE_FILE)


def load_state():
    try:
        with open(_state_path(), encoding="utf-8") as f:
            state = json.load(f)
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state):
    try:
        with open(_state_path(), "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2)
    except OSError as e:
        print(f"Smash_ultimate_blender: Could not save add-on state: {e}")


def update_state(**values):
    """Set keys in the state file (a value of None removes the key)."""
    state = load_state()
    for key, value in values.items():
        if value is None:
            state.pop(key, None)
        else:
            state[key] = value
    save_state(state)
