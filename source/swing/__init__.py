from . import operators
from . import sub_swing_data
from . import ui
from . import preset_handler
from . import live_physics

# Install presets on import
preset_handler.install_presets()

def register():
    preset_handler.register()
    live_physics.register()

def unregister():
    live_physics.unregister()
    preset_handler.unregister()
