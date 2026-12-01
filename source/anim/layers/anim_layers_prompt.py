"""One-time offer to turn on the Animation Layers integration.

Shown at startup, or when a file is opened, the first time the Animation
Layers add-on is found enabled and the user has never chosen. The dialog
opens centered in the window and needs an answer: closing it any other way
(Esc, clicking outside) opens it again. The answer is remembered
(``anim_layers_compat.record_prompt_answer``) and stays changeable in the
add-on preferences.

It waits until the splash screen is gone (``startup_gate``), and the
updater's startup popups wait while this one is due (``pending``), so no two
compete for the same clicks.

Blender 5.1+ can draw confirm buttons without a cancel button, so both answers
close the dialog and anything else means "not answered". Blender 5.0 and older
always add one, so there "No Thanks" is that cancel button, and the input watcher's
last press tells it apart from Esc or a click outside the dialog.
"""

import bpy
from bpy.props import BoolProperty
from bpy.types import Operator

from . import anim_layers_compat as layers
from ...core import startup_gate

_HEADLINE = "Use Animation Layers with Smash Ultimate Blender Deluxe?"
_INTRO = (
    "The Animation Layers add-on is installed. Smash Ultimate Blender Deluxe can work "
    "with it, so you can animate in layers and still export normal Smash animations."
)
_FEATURES = (
    ("NLA", "Layer list and settings in the Smash animation panels"),
    ("IMPORT", "Import animations into the base layer or a new layer"),
    ("EXPORT", "Exports bake all layers together, exactly as the viewport shows them"),
    ("POSE_HLT", "Pose, IK/FK and idle pose tools key into the active layer "
                 "(as offsets on Add layers)"),
    ("MATERIAL", "Material, visibility and camera lens animation follow your layers"),
)
_OFF_NOTE = ("If you choose No Thanks, Animation Layers keeps working on its own and Smash tools "
             "treat layered objects as single-action objects.")
_OUTRO = "You can change this any time in Preferences > Add-ons > Smash Ultimate Blender Deluxe."

DIALOG_WIDTH = 560
# Blender opens a dialog with the cursor near its top, left of its middle.
# Where this dialog's center lands relative to the cursor, at UI scale 1
# (measured from screenshots); scaled by the UI scale when used.
DIALOG_CENTER_FROM_CURSOR = (55, -153)
WRAP_CHARS = 84  # fits DIALOG_WIDTH; both scale with the UI, so this holds at any scale
# Half the dialog's size at UI scale 1 (measured), for telling a click on it
# from a click outside it on Blender 5.0 and older.
DIALOG_HALF_SIZE = (290, 205)
REOPEN_DELAY = 0.1
# The splash or another popup may close on the press that dismisses it; open a
# moment later so that press does not land on this dialog.
AFTER_SPLASH_DELAY = 0.3
HOLD = 'anim_layers_prompt'


def _cancel_button_available():
    """Blender 5.0 and older cannot hide a confirm button's cancel button
    (an empty ``cancel_text`` still draws "Cancel")."""
    return bpy.app.version < (5, 1, 0)


_open = False


def pending():
    """True while the prompt is due or open and still unanswered."""
    return not bpy.app.background and layers.should_prompt()


def _wrapped(layout, text, muted=False):
    from textwrap import wrap
    col = layout.column(align=True)
    col.active = not muted
    for line in wrap(text, WRAP_CHARS):
        col.label(text=line)


class SUB_OP_anim_layers_prompt(Operator):
    """Offer to turn on the Animation Layers integration"""
    bl_idname = "sub.anim_layers_prompt"
    bl_label = "Animation Layers Detected"
    bl_description = "Explain the Animation Layers integration and offer to turn it on"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        return {'FINISHED'}

    def invoke(self, context, event):
        global _open
        # Dialogs open at the cursor: move it so the dialog lands in the middle
        # of the window, then put it back where the user left it.
        window = context.window
        home = (event.mouse_x, event.mouse_y)
        scale = startup_gate.ui_scale()
        dx, dy = DIALOG_CENTER_FROM_CURSOR
        window.cursor_warp(round(window.width / 2 - dx * scale),
                           round(window.height / 2 - dy * scale))
        # A dialog, not invoke_popup: popups vanish as soon as the mouse moves.
        result = context.window_manager.invoke_props_dialog(
            self, width=DIALOG_WIDTH, title="Animation Layers detected")
        window.cursor_warp(*home)
        _open = True
        if _cancel_button_available():
            # Only presses made while the dialog is open can explain its closing.
            startup_gate.forget_last_press()
            startup_gate.hold(HOLD)
        return result

    def draw(self, context):
        layout = self.layout

        header = layout.row()
        header.scale_y = 1.5
        header.label(text=_HEADLINE, icon='NLA')
        _wrapped(layout, _INTRO)

        box = layout.box()
        col = box.column()
        col.label(text="With the integration on:")
        for icon, text in _FEATURES:
            col.label(text=text, icon=icon)

        _wrapped(layout, _OFF_NOTE, muted=True)
        _wrapped(layout, _OUTRO, muted=True)

        row = layout.row()
        row.scale_y = 1.4
        if _cancel_button_available():
            # Blender 5.0 and older: "No Thanks" is the cancel button (see cancel()).
            turn_on = row.template_popup_confirm(SUB_OP_anim_layers_prompt_answer.bl_idname,
                                                 text="Turn On Integration", icon='CHECKMARK',
                                                 cancel_text="No Thanks")
            turn_on.enable = True
            return
        # Both answers are confirm buttons: each closes the dialog. There is no
        # cancel button, so any other way of closing it means "not answered".
        turn_on = row.template_popup_confirm(SUB_OP_anim_layers_prompt_answer.bl_idname,
                                             text="Turn On Integration", icon='CHECKMARK',
                                             cancel_text="")
        turn_on.enable = True
        no_thanks = row.template_popup_confirm(SUB_OP_anim_layers_prompt_answer.bl_idname,
                                               text="No Thanks", icon='X', cancel_text="")
        no_thanks.enable = False

    def cancel(self, context):
        # Blender calls this whenever the dialog closes, answer buttons included.
        global _open
        _open = False
        if _cancel_button_available() and layers.should_prompt():
            press = startup_gate.last_press()
            on_dialog = (press is not None and press[0] in startup_gate.MOUSE_BUTTONS
                         and startup_gate.inside_centered(press, *DIALOG_HALF_SIZE))
            if on_dialog:
                # The only button that closes the dialog without answering
                # through the operator is "No Thanks".
                layers.record_prompt_answer(False)
        # Esc or a click outside: an answer is required, so show it again. The
        # timer re-checks first, which also covers a button that closes the
        # dialog before its operator runs.
        if not bpy.app.timers.is_registered(_reopen):
            bpy.app.timers.register(_reopen, first_interval=REOPEN_DELAY)


class SUB_OP_anim_layers_prompt_answer(Operator):
    """Answer the Animation Layers prompt"""
    bl_idname = "sub.anim_layers_prompt_answer"
    bl_label = "Animation Layers Integration"
    bl_description = "Choose whether to use the Animation Layers integration (changeable in Preferences)"
    bl_options = {'INTERNAL'}

    enable: BoolProperty(name="Enable", default=False, options={'SKIP_SAVE'})

    def execute(self, context):
        global _open
        _open = False
        startup_gate.release(HOLD)
        layers.record_prompt_answer(self.enable)
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                area.tag_redraw()
        if self.enable:
            self.report({'INFO'}, "Animation Layers integration turned on")
        return {'FINISHED'}


def _show():
    wm = bpy.context.window_manager
    if wm is None or not wm.windows:
        return False
    window = wm.windows[0]
    with bpy.context.temp_override(window=window, screen=window.screen):
        bpy.ops.sub.anim_layers_prompt('INVOKE_DEFAULT')
    return True


def maybe_prompt():
    """Show the dialog if it is due and not already open; True when it was shown."""
    if _open or not pending():
        if not _open:
            startup_gate.release(HOLD)
        return False
    return _show()


def _reopen():
    maybe_prompt()
    return None


def _after_splash():
    # Opened a moment after the splash closes, never on top of it.
    if startup_gate.blocked():
        return 0.25
    if not bpy.app.timers.is_registered(_reopen):
        bpy.app.timers.register(_reopen, first_interval=AFTER_SPLASH_DELAY)
    return None


_attempts = 0


def _startup_timer():
    global _attempts
    # Windows (and add-ons enabled after this one) are not ready right away.
    if bpy.context.window_manager is None or not bpy.context.window_manager.windows:
        _attempts += 1
        return 1.0 if _attempts < 30 else None
    if pending() and startup_gate.blocked():
        if not bpy.app.timers.is_registered(_after_splash):
            bpy.app.timers.register(_after_splash, first_interval=0.25)
        return None
    maybe_prompt()
    return None


@bpy.app.handlers.persistent
def _load_post(*_args):
    if not bpy.app.background and not bpy.app.timers.is_registered(_startup_timer):
        bpy.app.timers.register(_startup_timer, first_interval=1.0)


CLASSES = (SUB_OP_anim_layers_prompt, SUB_OP_anim_layers_prompt_answer)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    if _load_post not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_load_post)
    if not bpy.app.background and not bpy.app.timers.is_registered(_startup_timer):
        bpy.app.timers.register(_startup_timer, first_interval=1.0, persistent=True)


def unregister():
    global _open
    startup_gate.release(HOLD)
    for timer in (_startup_timer, _reopen, _after_splash):
        if bpy.app.timers.is_registered(timer):
            bpy.app.timers.unregister(timer)
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    _open = False
