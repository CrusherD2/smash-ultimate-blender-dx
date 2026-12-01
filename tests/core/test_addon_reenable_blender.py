"""Disable and re-enable the add-on in one Blender session.

python tests/run_blender_test.py tests/test_addon_reenable_blender.py

Re-enabling used to fail on the custom shader nodes, and disabling left the
add-on's properties on Blender's types. Each class should also be registered
exactly once, so neither step prints "already registered" / "not registered".
"""
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import sys
import tempfile

import addon_utils
import bpy

profile = tempfile.TemporaryDirectory(prefix='sub_reenable_test_')
for variable, leaf in (('BLENDER_USER_SCRIPTS', 'scripts'), ('BLENDER_USER_CONFIG', 'config')):
    path = Path(profile.name) / leaf
    path.mkdir()
    os.environ[variable] = str(path)

ROOT = Path(__file__).resolve().parents[2]
MODULE = 'sub_reenable_test'
spec = importlib.util.spec_from_file_location(MODULE, ROOT / '__init__.py',
                                             submodule_search_locations=[str(ROOT)])
addon = importlib.util.module_from_spec(spec)
sys.modules[MODULE] = addon
spec.loader.exec_module(addon)
addon.__time__ = (ROOT / '__init__.py').stat().st_mtime

# Suppress only unrelated network/user-library I/O, as the registration test does.
importlib.import_module(MODULE + '.source.updater.version_check').check_for_newer_version = lambda: None
labels = importlib.import_module(MODULE + '.source.core.param_labels')
labels.ensure_param_labels = lambda: ROOT / 'tests' / 'fixtures' / 'ParamLabels.csv'
labels.load_param_labels = lambda: ROOT / 'tests' / 'fixtures' / 'ParamLabels.csv'
importlib.import_module(MODULE + '.dependencies.expy_kit.preset_handler').install_presets = lambda: None

TYPES = (bpy.types.Scene, bpy.types.Object, bpy.types.Armature, bpy.types.Material, bpy.types.Bone,
         bpy.types.Mesh, bpy.types.Collection, bpy.types.Image, bpy.types.Action, bpy.types.WindowManager)
HANDLERS = ('load_post', 'load_pre', 'save_pre', 'save_post', 'depsgraph_update_post', 'frame_change_pre',
            'frame_change_post', 'undo_post', 'redo_post')


def addon_properties():
    found = {}
    for owner in TYPES:
        names = [name for name in owner.bl_rna.properties.keys() if name.startswith(('sub_', 'expykit_'))]
        if names:
            found[owner.__name__] = sorted(names)
    return found


def handler_counts():
    return {name: len(getattr(bpy.app.handlers, name)) for name in HANDLERS}


def run(step):
    errors = []
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        result = step(errors)
    text = output.getvalue()
    sys.stdout.write(text)
    assert not errors, '\n'.join(errors)
    duplicates = [line for line in text.splitlines() if 'already registered' in line or 'is not registered' in line]
    assert not duplicates, duplicates
    return result


def enable(errors):
    import traceback
    return addon_utils.enable(MODULE, default_set=False, handle_error=lambda _e: errors.append(traceback.format_exc()))


def disable(errors):
    import traceback
    addon_utils.disable(MODULE, default_set=False, handle_error=lambda _e: errors.append(traceback.format_exc()))


before_properties = addon_properties()
before_handlers = handler_counts()

# A failed enable must release every completed step, even when the failing
# feature has already registered some of its own classes.
preferences = importlib.import_module(MODULE + '.source.core.addon_preferences')
original_register_class = bpy.utils.register_class
def fail_preferences(cls):
    if cls is preferences.CLASSES[1]:
        raise RuntimeError('injected preferences failure')
    original_register_class(cls)
bpy.utils.register_class = fail_preferences
try:
    errors = []
    assert enable(errors) is None
    assert len(errors) == 1 and 'injected preferences failure' in errors[0]
finally:
    bpy.utils.register_class = original_register_class
# addon_utils removes a failed module from sys.modules. Our synthetic test
# module has no installed folder to import, so restore its loader entry.
sys.modules[MODULE] = addon
assert not any(cls.is_registered for cls in preferences.CLASSES)
assert not addon._registration_steps

extras = importlib.import_module(MODULE + '.source.core.feature_registration')
original_timeline_register = extras.timeline_fps.register
def fail_timeline():
    original_timeline_register()
    raise RuntimeError('injected extras failure')
extras.timeline_fps.register = fail_timeline
try:
    errors = []
    assert enable(errors) is None
    assert len(errors) == 1 and 'injected extras failure' in errors[0], errors
finally:
    extras.timeline_fps.register = original_timeline_register
sys.modules[MODULE] = addon
assert addon_properties() == before_properties
assert handler_counts() == before_handlers
assert not extras._registration_modules

doctor = importlib.import_module(MODULE + '.source.doctor')
original_doctor_register = doctor.register
def fail_doctor():
    original_doctor_register()
    raise RuntimeError('injected late registration failure')
doctor.register = fail_doctor
try:
    errors = []
    assert enable(errors) is None
    assert len(errors) == 1 and 'injected late registration failure' in errors[0], errors
finally:
    doctor.register = original_doctor_register
sys.modules[MODULE] = addon
assert addon_properties() == before_properties
assert handler_counts() == before_handlers
assert not any(cls.is_registered for cls in preferences.CLASSES)

assert run(enable) is addon
first_handlers = handler_counts()
assert addon_properties(), 'expected the add-on to add properties'
# Direct repeated calls are harmless too.
addon.register()
assert handler_counts() == first_handlers

run(disable)
leftover = {owner: [name for name in names if name not in before_properties.get(owner, [])]
            for owner, names in addon_properties().items()}
leftover = {owner: names for owner, names in leftover.items() if names}
assert not leftover, ('Properties left after disable', leftover)
assert handler_counts() == before_handlers, ('Handlers left after disable', before_handlers, handler_counts())

assert run(enable) is addon, 'Re-enabling failed'
assert handler_counts() == first_handlers, ('Handlers differ after re-enable', first_handlers, handler_counts())

# The rebuilt shader node classes still work in a material.
material = bpy.data.materials.new('reenable')
material.use_nodes = True
for idname in ('SUB_CSN_ultimate_sampler', 'SUB_CSN_ultimate_uv_transform', 'SUB_CSN_ultimate_sprite_sheet_params'):
    node = material.node_tree.nodes.new(idname)
    assert node.bl_idname == idname

run(disable)

# Installing a differently named archive must replace the active instance,
# rather than colliding on the first shared PropertyGroup class.
assert run(enable) is addon
SECOND = 'sub_reenable_other_copy'
other_spec = importlib.util.spec_from_file_location(SECOND, ROOT / '__init__.py',
                                                   submodule_search_locations=[str(ROOT)])
other = importlib.util.module_from_spec(other_spec)
sys.modules[SECOND] = other
other_spec.loader.exec_module(other)
other.__time__ = (ROOT / '__init__.py').stat().st_mtime
importlib.import_module(SECOND + '.source.updater.version_check').check_for_newer_version = lambda: None
other_labels = importlib.import_module(SECOND + '.source.core.param_labels')
other_labels.ensure_param_labels = lambda: ROOT / 'tests' / 'fixtures' / 'ParamLabels.csv'
other_labels.load_param_labels = lambda: ROOT / 'tests' / 'fixtures' / 'ParamLabels.csv'
importlib.import_module(SECOND + '.dependencies.expy_kit.preset_handler').install_presets = lambda: None
errors = []
assert addon_utils.enable(SECOND, default_set=False, handle_error=errors.append) is other, errors
assert not addon.__addon_enabled__
assert not addon._registration_steps
assert bpy.types.PropertyGroup.bl_rna_get_subclass_py('SUB_PG_param_labels_path').__module__.startswith(SECOND + '.')
addon_utils.disable(SECOND, default_set=False, handle_error=errors.append)
assert not errors, errors
assert handler_counts() == before_handlers
assert addon_properties() == before_properties
other.unregister()
assert handler_counts() == before_handlers
print('ADDON RE-ENABLE TEST PASSED')
profile.cleanup()
