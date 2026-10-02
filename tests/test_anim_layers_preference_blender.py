"""The Animation Layers integration is opt-in: preference, one-time prompt and
what still runs while it is off.

Needs SUB_ANIM_LAYERS_PATH (the Animation_Layers folder); SKIPs otherwise.
"""
from pathlib import Path
import importlib
import sys

sys.path.insert(0, str(Path(__file__).parent))
import anim_layers_fixture as F

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
if F.anim_layers_path() is None:
    print('SKIP: set SUB_ANIM_LAYERS_PATH to an Animation Layers folder to run this test')
    raise SystemExit(0)
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
compat = importlib.import_module(MODULE + '.source.extras.anim_layers_compat')
data_layers = importlib.import_module(MODULE + '.source.extras.data_layers')
prompt = importlib.import_module(MODULE + '.source.extras.anim_layers_prompt')
user_state = importlib.import_module(MODULE + '.source.user_state')
addon_preferences = importlib.import_module(MODULE + '.source.addon_preferences')
# The shared fixture enables the add-on with default_set=False; add its
# preferences entry the way addon_utils does so the real property is used.
if bpy.context.preferences.addons.get(MODULE) is None:
    bpy.context.preferences.addons.new().module = MODULE
prefs = addon_preferences.get_addon_preferences()
assert prefs is not None


def reload_setting():
    """Forget the cached value, as a new Blender session would."""
    compat._setting['value'] = None


# Off by default, and nothing to offer without Animation Layers.
assert compat.integration_setting() is False
assert prefs.use_anim_layers_integration is False
assert not compat.should_prompt()

F.register_anim_layers(integration=False)
assert compat.available()
assert not compat.integration_enabled()
assert compat.should_prompt(), 'AL enabled and never asked: the prompt is due'
# Background sessions never open the dialog.
assert prompt.maybe_prompt() is False
assert hasattr(bpy.ops.sub, 'anim_layers_prompt') and hasattr(bpy.ops.sub, 'anim_layers_prompt_answer')

# Off: a layered object is treated as a plain one...
arma, action, sap = F.build_armature()
F.enable_layers(arma, 1)
assert arma.als.turn_on and len(arma.Anim_Layers) == 2
assert not compat.anim_layers_enabled(arma)
assert compat.draw_layers_entry(F.StubLayout(), arma) is None
assert not data_layers.SUB_PT_anim_layers_popup.poll(bpy.context)
assert data_layers.sync(arma, force=True) is False
assert not data_layers.managed(arma)
# ...but the safety parts still run: AL is paused and the stack is exported.
assert compat.needs_stack_eval(arma)
with compat.paused():
    assert compat.is_paused()
    assert not compat._al_handlers_active(compat.detect())

# Turning it on from the prompt.
compat.record_prompt_answer(True)
state = user_state.load_state()
assert state[compat.PROMPTED_KEY] is True and state[compat.STATE_KEY] is True, state
assert not compat.should_prompt()
assert compat.integration_enabled() and prefs.use_anim_layers_integration
assert compat.anim_layers_enabled(arma)
assert compat.draw_layers_entry(F.StubLayout(), arma) is not None
assert data_layers.SUB_PT_anim_layers_popup.poll(bpy.context)

# The preference reads and writes the state file, so it survives unsaved preferences.
prefs.use_anim_layers_integration = False
assert user_state.load_state()[compat.STATE_KEY] is False
reload_setting()
assert prefs.use_anim_layers_integration is False and not compat.anim_layers_enabled(arma)
prefs.use_anim_layers_integration = True
reload_setting()
assert compat.integration_setting() is True

# A choice made in Preferences before the prompt also stops it.
user_state.save_state({compat.STATE_KEY: False})
reload_setting()
assert not compat.should_prompt()
# "No Thanks" is remembered too.
user_state.save_state({})
reload_setting()
assert compat.should_prompt()
compat.record_prompt_answer(False)
assert not compat.should_prompt() and not compat.integration_enabled()

# Preferences section and the dialog draw with AL found; the dialog's button
# turns the integration on.
addon_preferences.draw_anim_layers_settings(F.StubLayout(), prefs)
from types import SimpleNamespace
log = []
prompt.SUB_OP_anim_layers_prompt.draw(SimpleNamespace(layout=F.StubLayout(log)), bpy.context)
confirm = [call for call in log if call[0] == 'template_popup_confirm']
assert confirm and confirm[0][1][0] == 'sub.anim_layers_prompt_answer', confirm
assert bpy.ops.sub.anim_layers_prompt_answer() == {'FINISHED'}
assert compat.integration_enabled() and not compat.should_prompt()

print('PASS')
