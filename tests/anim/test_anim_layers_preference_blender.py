"""The Animation Layers integration is opt-in: preference, one-time prompt and
what still runs while it is off.

Needs SUB_ANIM_LAYERS_PATH (the Animation_Layers folder); SKIPs otherwise.
"""
from pathlib import Path
import importlib
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import anim_layers_fixture as F

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
if F.anim_layers_path() is None:
    print('SKIP: set SUB_ANIM_LAYERS_PATH to an Animation Layers folder to run this test')
    raise SystemExit(0)
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
compat = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_compat')
data_layers = importlib.import_module(MODULE + '.source.anim.layers.data_layers')
prompt = importlib.import_module(MODULE + '.source.anim.layers.anim_layers_prompt')
user_state = importlib.import_module(MODULE + '.source.core.user_state')
addon_preferences = importlib.import_module(MODULE + '.source.core.addon_preferences')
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
if bpy.app.version >= (5, 1, 0):
    # Both answers close the dialog; there is no cancel button.
    assert not prompt._cancel_button_available()
    assert [c[1][0] for c in confirm] == ['sub.anim_layers_prompt_answer'] * 2, confirm
    assert all(c[2].get('cancel_text') == '' for c in confirm), confirm
else:
    # Blender always adds a cancel button here, so it is "No Thanks".
    assert prompt._cancel_button_available()
    assert [c[1][0] for c in confirm] == ['sub.anim_layers_prompt_answer'], confirm
    assert confirm[0][2].get('cancel_text') == 'No Thanks', confirm
user_state.save_state({})
reload_setting()
assert bpy.ops.sub.anim_layers_prompt_answer(enable=False) == {'FINISHED'}
assert not compat.should_prompt() and not compat.integration_enabled()
user_state.save_state({})
reload_setting()
assert bpy.ops.sub.anim_layers_prompt_answer(enable=True) == {'FINISHED'}
assert compat.integration_enabled() and not compat.should_prompt()

# Closing the dialog without answering (Esc, clicking outside) shows it again.
gate = importlib.import_module(MODULE + '.source.core.startup_gate')
user_state.save_state({})
reload_setting()
for press in (None, ('ESC', 960, 500, 1920, 1000), ('LEFTMOUSE', 40, 40, 1920, 1000)):
    gate._state['last_press'] = press
    prompt.SUB_OP_anim_layers_prompt.cancel(SimpleNamespace(), bpy.context)
    assert bpy.app.timers.is_registered(prompt._reopen)
    bpy.app.timers.unregister(prompt._reopen)
    assert compat.should_prompt(), press
# Where "No Thanks" is the cancel button, a click on the dialog closing it is that answer.
gate._state['last_press'] = ('LEFTMOUSE', 1100, 320, 1920, 1000)
prompt.SUB_OP_anim_layers_prompt.cancel(SimpleNamespace(), bpy.context)
bpy.app.timers.unregister(prompt._reopen)
assert compat.should_prompt() is (not prompt._cancel_button_available())
gate._state['last_press'] = None
user_state.save_state({compat.PROMPTED_KEY: True, compat.STATE_KEY: True})
reload_setting()

# Splash gate: a press outside the centered splash or Esc dismisses it.
assert gate.inside_centered(('LEFTMOUSE', 960, 500, 1920, 1000), *gate.SPLASH_HALF_SIZE)
assert not gate.inside_centered(('LEFTMOUSE', 100, 100, 1920, 1000), *gate.SPLASH_HALF_SIZE)
gate._splash_drawn(None, bpy.context)
assert gate.splash_open() and gate.blocked()
gate._load_post()
assert not gate.splash_open()
assert not gate.splash_may_still_appear(), 'never waits for a splash in background'

# The updater's startup popups wait while this prompt is unanswered.
updater_prompt = importlib.import_module(MODULE + '.source.updater.prompt')
real_pending, real_blocked = prompt.pending, gate.blocked
try:
    for waiting_on in ('prompt', 'splash'):
        prompt.pending = lambda: waiting_on == 'prompt'
        gate.blocked = lambda: waiting_on == 'splash'
        updater_prompt._on_check_finished()
        assert bpy.app.timers.is_registered(updater_prompt._on_check_finished_later), waiting_on
        assert updater_prompt._on_check_finished_later() == 0.5, waiting_on
        bpy.app.timers.unregister(updater_prompt._on_check_finished_later)
    prompt.pending = lambda: False
    gate.blocked = lambda: False
    assert updater_prompt._on_check_finished_later() is None
finally:
    prompt.pending, gate.blocked = real_pending, real_blocked

print('PASS')
