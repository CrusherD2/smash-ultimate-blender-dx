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

ROOT = Path(__file__).resolve().parents[1]
MODULE = 'sub_reenable_test'
spec = importlib.util.spec_from_file_location(MODULE, ROOT / '__init__.py',
                                             submodule_search_locations=[str(ROOT)])
addon = importlib.util.module_from_spec(spec)
sys.modules[MODULE] = addon
spec.loader.exec_module(addon)
addon.__time__ = (ROOT / '__init__.py').stat().st_mtime

# Suppress only unrelated network/user-library I/O, as the registration test does.
importlib.import_module(MODULE + '.source.updater.version_check').check_for_newer_version = lambda: None
labels = importlib.import_module(MODULE + '.source.param_labels')
labels.ensure_param_labels = lambda: ROOT / 'ParamLabels.csv'
labels.load_param_labels = lambda: ROOT / 'ParamLabels.csv'
importlib.import_module(MODULE + '.expy_kit.preset_handler').install_presets = lambda: None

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

assert run(enable) is addon
first_handlers = handler_counts()
assert addon_properties(), 'expected the add-on to add properties'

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
print('ADDON RE-ENABLE TEST PASSED')
profile.cleanup()
