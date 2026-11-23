from . import attribute_renamer
from . import clipboard_image
from . import create_animation_rig
from . import create_meshes
from . import eye_rig
from . import smash_viewport
from . import finger_sliders
from . import face_picker
from . import misc_panel
from . import set_linear_vertex_color
from . import create_ik_arms
from . import create_ik_armsandlegs
from . import create_ik_legs
from . import bone_removal
from . import bone_chain
from . import apply_ik_animation
from . import hip_animation_transfer
from . import idle_pose_library
from . import ik_influence_toggle
from . import ik_fk_switch
from . import ik_pole_alignment
from . import limit_weights
from . import unstack_uvs
from . import rename_utils
from . import fk_to_ik
from . import bulk_ik
from . import anim_layers_compat
from . import data_layers
from . import startup_gate
from . import anim_layers_prompt
from . import anim_rig_extras
from . import user_poses

# Import reset_animation module and ensure it's properly registered
from . import reset_animation
from . import mirror_animation
from . import rotate_animation
from . import vis_mesh_bake
from . import roll_copy
from . import stage_tools

# Import animation_scroll module
from . import animation_scroll
from . import viewport_capture
from . import timeline_fps
from . import dopesheet_split
from . import refresh_bone_drawing
from . import collection_presets
from . import ik_floor_contact
from . import ik_pin
from . import ik_rig_upgrade
from . import custom_ik
from . import custom_components
from . import mirror_bone
from . import performance_probe
from . import smash_toolbar

# Track attempts as well as successful modules so a half-registered feature
# is cleaned up without trying to unregister features we have not reached.
_registration_modules = globals().get('_registration_modules', [])


def _register_module(module):
    _registration_modules.append(module)
    module.register()


def _unregister_module(module):
    if module not in _registration_modules:
        return
    _registration_modules.remove(module)
    try:
        module.unregister()
    except Exception:
        import traceback
        traceback.print_exc()


# Explicit registration function for the package
def register():
    _register_module(clipboard_image)
    # Register reset_animation first to ensure it's available for the panel
    _register_module(reset_animation)
    
    # Register mirror_animation
    _register_module(mirror_animation)
    _register_module(mirror_bone)

    _register_module(roll_copy)
    _register_module(stage_tools)
    
    # Register rename_utils
    _register_module(rename_utils)
    
    # Register animation_scroll
    _register_module(animation_scroll)
    _register_module(timeline_fps)
    _register_module(dopesheet_split)
    _register_module(refresh_bone_drawing)
    _register_module(collection_presets)
    _register_module(ik_floor_contact)
    _register_module(ik_pin)
    _register_module(data_layers)
    _register_module(startup_gate)
    _register_module(anim_layers_prompt)
    _register_module(custom_ik)
    _register_module(custom_components)
    _register_module(viewport_capture)
    _register_module(face_picker)
    _register_module(eye_rig)
    _register_module(smash_viewport)
    _register_module(performance_probe)
    _register_module(smash_toolbar)
    _register_module(create_animation_rig)
    _register_module(ik_rig_upgrade)
    
    # Register misc_panel first since IK panel depends on it
    _register_module(misc_panel)
    _register_module(vis_mesh_bake)
    # Ensure user_poses module is imported so class references are available
    # (classes are registered via new_classes_to_register)
    
    # Register FK/IK modules
    _register_module(fk_to_ik)
    _register_module(bulk_ik)
    _register_module(create_ik_arms)
    _register_module(create_ik_legs)
    _register_module(create_ik_armsandlegs)
    _register_module(ik_fk_switch)
    _register_module(ik_pole_alignment)
    
def unregister():
    _unregister_module(smash_toolbar)
    _unregister_module(performance_probe)
    _unregister_module(clipboard_image)
    _unregister_module(custom_components)
    _unregister_module(custom_ik)
    _unregister_module(face_picker)
    _unregister_module(smash_viewport)
    _unregister_module(eye_rig)
    _unregister_module(ik_rig_upgrade)
    _unregister_module(create_animation_rig)
    _unregister_module(viewport_capture)
    _unregister_module(ik_pin)
    _unregister_module(ik_floor_contact)
    _unregister_module(anim_layers_prompt)
    _unregister_module(startup_gate)
    _unregister_module(data_layers)
    _unregister_module(collection_presets)
    _unregister_module(refresh_bone_drawing)
    _unregister_module(dopesheet_split)
    _unregister_module(timeline_fps)
    # Unregister animation_scroll
    _unregister_module(animation_scroll)
    
    # Unregister rename_utils
    _unregister_module(rename_utils)
    
    # Unregister reset_animation
    _unregister_module(reset_animation)
    
    _unregister_module(roll_copy)
    _unregister_module(stage_tools)

    # Unregister mirror_animation
    _unregister_module(mirror_animation)
    _unregister_module(mirror_bone)
    
    # Unregister FK/IK modules (reverse order)
    _unregister_module(ik_pole_alignment)
    _unregister_module(create_ik_armsandlegs)
    _unregister_module(create_ik_legs)
    _unregister_module(create_ik_arms)
    _unregister_module(ik_fk_switch)
    _unregister_module(fk_to_ik)
    _unregister_module(bulk_ik)
    
    # Unregister misc_panel last
    _unregister_module(vis_mesh_bake)
    _unregister_module(misc_panel)
