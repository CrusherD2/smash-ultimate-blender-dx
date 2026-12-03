from . import operators
from . import sub_swing_data
from . import ui
from . import preset_handler
from . import live_physics
from . import auto_swing

# Install presets on import
preset_handler.install_presets()

def register():
    preset_handler.register()
    live_physics.register()
    import bpy
    if not bpy.app.timers.is_registered(operators.follow_active_bone_timer):
        bpy.app.timers.register(operators.follow_active_bone_timer, first_interval=0.5, persistent=True)

def unregister():
    import bpy
    if bpy.app.timers.is_registered(operators.follow_active_bone_timer):
        bpy.app.timers.unregister(operators.follow_active_bone_timer)
    live_physics.unregister()
    preset_handler.unregister()
