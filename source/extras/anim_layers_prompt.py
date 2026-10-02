"""One-time offer to turn on the Animation Layers integration.

Shown once, at startup or when a file is opened, the first time the
Animation Layers add-on is found enabled and the user has never chosen.
Either answer is remembered (``anim_layers_compat.record_prompt_answer``);
the setting stays available in the add-on preferences.
"""

import bpy
from bpy.types import Operator

from . import anim_layers_compat as layers

_INTRO = (
    "The Animation Layers add-on is installed. Smash Ultimate Blender Tools can work "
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
_OUTRO = "You can change this any time in Preferences > Add-ons > Smash Ultimate Blender Tools."

_shown_this_session = False


def _wrapped(layout, text, width=78):
    from textwrap import wrap
    col = layout.column(align=True)
    for line in wrap(text, width):
        col.label(text=line)


class SUB_OP_anim_layers_prompt(Operator):
    """Offer to turn on the Animation Layers integration"""
    bl_idname = "sub.anim_layers_prompt"
    bl_label = "Animation Layers Detected"
    bl_description = "Explain the Animation Layers integration and offer to turn it on"

    def execute(self, context):
        return {'FINISHED'}

    def invoke(self, context, event):
        # A dialog, not invoke_popup: popups vanish as soon as the mouse moves.
        return context.window_manager.invoke_props_dialog(
            self, width=520, title="Animation Layers detected")

    def draw(self, context):
        layout = self.layout
        _wrapped(layout, _INTRO)
        layout.separator()
        col = layout.column(align=True)
        col.label(text="With the integration on:")
        for icon, text in _FEATURES:
            col.label(text=text, icon=icon)
        layout.separator()
        _wrapped(layout, "Off (the default): Animation Layers keeps working on its own, and "
                         "Smash tools treat layered objects as single-action objects.")
        _wrapped(layout, _OUTRO)
        row = layout.row()
        row.scale_y = 1.3
        # template_popup_confirm buttons close the dialog (and replace its OK/Cancel).
        row.template_popup_confirm("sub.anim_layers_prompt_answer", text="Turn On Integration",
                                   icon='CHECKMARK', cancel_text="No Thanks")

    def cancel(self, context):
        # "No Thanks", Esc or clicking away all count as "no"; the prompt is not shown again.
        if not layers.integration_setting():
            layers.record_prompt_answer(False)


class SUB_OP_anim_layers_prompt_answer(Operator):
    """Turn on the Animation Layers integration"""
    bl_idname = "sub.anim_layers_prompt_answer"
    bl_label = "Turn On Animation Layers Integration"
    bl_description = "Turn on the Animation Layers integration (changeable in Preferences)"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        layers.record_prompt_answer(True)
        for window in context.window_manager.windows:
            for area in window.screen.areas:
                area.tag_redraw()
        self.report({'INFO'}, "Animation Layers integration turned on")
        return {'FINISHED'}


def maybe_prompt():
    """Show the dialog if it is due; returns True when it was shown."""
    global _shown_this_session
    if _shown_this_session or bpy.app.background or not layers.should_prompt():
        return False
    wm = bpy.context.window_manager
    if wm is None or not wm.windows:
        return False
    _shown_this_session = True
    window = wm.windows[0]
    with bpy.context.temp_override(window=window, screen=window.screen):
        bpy.ops.sub.anim_layers_prompt('INVOKE_DEFAULT')
    return True


_attempts = 0


def _startup_timer():
    global _attempts
    # Windows (and add-ons enabled after this one) are not ready right away.
    if bpy.context.window_manager is None or not bpy.context.window_manager.windows:
        _attempts += 1
        return 1.0 if _attempts < 30 else None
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
        # A little after the updater's popup so the two do not open together.
        bpy.app.timers.register(_startup_timer, first_interval=2.0, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_startup_timer):
        bpy.app.timers.unregister(_startup_timer)
    if _load_post in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_load_post)
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
