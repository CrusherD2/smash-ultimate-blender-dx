"""Keeps the add-on's startup dialogs off the splash screen.

Blender does not tell add-ons whether the splash screen is open, so this
works it out:

- The splash is drawn by two Python menus (``WM_MT_splash`` and, on a first
  run, ``WM_MT_splash_quick_setup``). A draw hook on them marks it open.
- A pass-through input watcher sees each Esc and mouse press before any popup
  does. Esc, or a press outside the splash, dismisses it; so does opening a
  file from it (``load_post``).

The watcher also remembers the last press, so a dialog can tell how it was
closed (see ``anim_layers_prompt``). Its events are always passed on. A
handler added later sees events first, so a dialog that needs the presses
made on it restarts the watcher once it is open (``hold``).
"""

import time

import bpy
from bpy.types import Operator

SPLASH_MENUS = ('WM_MT_splash', 'WM_MT_splash_quick_setup')
# Half the splash screen's size at UI scale 1, measured from screenshots
# (4.5 and 5.2, first-run and regular); it is centered in the window.
SPLASH_HALF_SIZE = (248, 230)
# How long to wait for the splash to be drawn before deciding there is none.
SPLASH_GRACE = 3.0
MOUSE_BUTTONS = {'LEFTMOUSE', 'RIGHTMOUSE', 'MIDDLEMOUSE'}

_state = {
    'splash': False,       # splash drawn and not yet dismissed
    'registered_at': 0.0,
    'watching': False,
    'generation': 0,       # bumped to retire older watchers
    'holds': set(),        # names of dialogs that need the watcher
    'last_press': None,    # (event type, x, y, window width, window height)
}


def splash_open():
    return _state['splash']


def splash_may_still_appear():
    """True shortly after startup when Blender will show a splash that has
    not been drawn yet (no file opened, splash enabled in Preferences)."""
    if bpy.app.background or _state['splash']:
        return False
    if time.monotonic() - _state['registered_at'] > SPLASH_GRACE:
        return False
    return bpy.context.preferences.view.show_splash and not bpy.data.filepath


def blocked():
    """True while startup dialogs should wait for the splash screen."""
    return splash_open() or splash_may_still_appear()


def last_press():
    return _state['last_press']


def forget_last_press():
    _state['last_press'] = None


def ui_scale():
    """The effective UI scale (0 in background mode, so fall back there)."""
    prefs = bpy.context.preferences
    return prefs.system.ui_scale or prefs.view.ui_scale or 1.0


def inside_centered(press, half_width, half_height):
    """True when a press landed in a rectangle centered in its window.

    Sizes are at UI scale 1 and scaled here."""
    if press is None:
        return False
    _type, x, y, width, height = press
    scale = ui_scale()
    return (abs(x - width / 2) <= half_width * scale
            and abs(y - height / 2) <= half_height * scale)


def hold(name):
    """Keep a watcher running in front of a just-opened dialog until
    ``release(name)``."""
    _state['holds'].add(name)
    _ensure_watch_soon(restart=True)


def release(name):
    _state['holds'].discard(name)


def _needed():
    return _state['splash'] or bool(_state['holds'])


class SUB_OT_watch_input(Operator):
    """Note Esc and mouse presses for the add-on's startup dialogs"""
    bl_idname = 'sub.watch_input'
    bl_label = 'Watch Input'
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        self.generation = _state['generation']
        context.window_manager.modal_handler_add(self)
        _state['watching'] = True
        return {'RUNNING_MODAL'}

    def modal(self, context, event):
        if self.generation != _state['generation']:
            return {'FINISHED', 'PASS_THROUGH'}  # replaced by a newer watcher
        if event.value == 'PRESS' and (event.type == 'ESC' or event.type in MOUSE_BUTTONS):
            window = context.window
            press = (event.type, event.mouse_x, event.mouse_y, window.width, window.height)
            _state['last_press'] = press
            if _state['splash'] and (event.type == 'ESC'
                                     or not inside_centered(press, *SPLASH_HALF_SIZE)):
                _state['splash'] = False
        if not _needed():
            _state['watching'] = False
            return {'FINISHED', 'PASS_THROUGH'}
        return {'PASS_THROUGH'}

    def cancel(self, context):
        if self.generation == _state['generation']:
            _state['watching'] = False


_restart = {'pending': False}


def _start_watch():
    if not _needed() or (_state['watching'] and not _restart['pending']):
        return None
    wm = bpy.context.window_manager
    if wm is None or not wm.windows:
        return 0.5
    _restart['pending'] = False
    _state['generation'] += 1
    window = wm.windows[0]
    with bpy.context.temp_override(window=window, screen=window.screen):
        bpy.ops.sub.watch_input('INVOKE_DEFAULT')
    return None


def _ensure_watch_soon(restart=False):
    if restart:
        _restart['pending'] = True
    if not bpy.app.background and not bpy.app.timers.is_registered(_start_watch):
        bpy.app.timers.register(_start_watch, first_interval=0.0)


def _splash_drawn(_menu, _context):
    # Drawing must not start operators; the watcher starts from a timer.
    if not _state['splash']:
        _state['splash'] = True
        _ensure_watch_soon()


@bpy.app.handlers.persistent
def _load_post(*_args):
    # Opening a file closes the splash, and frees the watcher's handler.
    _state['splash'] = False
    _state['watching'] = False
    if _needed():
        _ensure_watch_soon()


def register():
    _state['registered_at'] = time.monotonic()
    bpy.utils.register_class(SUB_OT_watch_input)
    for name in SPLASH_MENUS:
        menu = getattr(bpy.types, name, None)
        if menu is not None:
            menu.append(_splash_drawn)
    if _load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_load_post)


def unregister():
    if bpy.app.timers.is_registered(_start_watch):
        bpy.app.timers.unregister(_start_watch)
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
    for name in SPLASH_MENUS:
        menu = getattr(bpy.types, name, None)
        if menu is not None:
            menu.remove(_splash_drawn)
    _state.update(splash=False, watching=False, last_press=None)
    _state['generation'] += 1
    _restart['pending'] = False
    _state['holds'].clear()
    bpy.utils.unregister_class(SUB_OT_watch_input)
