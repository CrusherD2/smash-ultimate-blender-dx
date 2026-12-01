"""Import a real swing.prc onto its model, export it again, and compare the files.

Game files can't be committed, so this runs only on the model folders named in
SUB_TEST_MODEL_DIRS (separated by os.pathsep), each with a swing.prc at the
matching motion path (fighter/x/model/body/c00 -> fighter/x/motion/body/c00),
and prints SKIPPED otherwise:

    python tests/run_blender_test.py tests/test_swing_roundtrip_blender.py

The comparison walks both param trees: every struct key, list length, value
type and value must match (floats to 1e-4, since the importer converts axes).
Files with chains for bones the model lacks are skipped (the importer drops
those chains), and extra root entries no swing bone uses are reported.
"""
from pathlib import Path
import importlib
import math
import os
import sys
import tempfile

pairs = []
for text in os.environ.get('SUB_TEST_MODEL_DIRS', '').split(os.pathsep):
    if text.strip():
        model = Path(text.strip())
        swing = Path(str(model).replace(os.sep + 'model' + os.sep, os.sep + 'motion' + os.sep)) / 'swing.prc'
        if swing.is_file():
            pairs.append((model, swing))
if not pairs:
    print('SWING ROUND TRIP TEST SKIPPED: set SUB_TEST_MODEL_DIRS to model folders that have a swing.prc')
    sys.exit(0)

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

pyprc = importlib.import_module(MODULE + '.dependencies.pyprc')
drag_drop = importlib.import_module(MODULE + '.source.core.drag_drop')
swing_ops = importlib.import_module(MODULE + '.source.swing.operators')

# Swing import loads (and may add to) ParamLabels.csv: use a copy of the bundled one.
import shutil
labels_copy = Path(profile.name) / 'ParamLabels.csv'
shutil.copyfile(ROOT / 'dependencies' / 'pyprc' / 'ParamLabels.csv', labels_copy)
labels.ensure_param_labels = lambda: labels_copy


class Reporter:
    def __init__(self):
        self.lines = []

    def report(self, level, message):
        self.lines.append((sorted(level)[0], message))


# The lists the swing exporter writes from Blender's swing data.
OWNED = {'swingbones', 'spheres', 'ovals', 'ellipsoids', 'capsules', 'planes', 'connections'}

# param.type is the prc format's type code.
LIST, STRUCT = 11, 12


def differences(a, b, path='root', found=None, limit=10):
    """Where two pyprc params differ, as readable paths (at most `limit`)."""
    found = [] if found is None else found
    if len(found) >= limit:
        return found
    if str(a.type) != str(b.type):
        found.append(f'{path}: type {a.type} != {b.type}')
    elif a.type == STRUCT:
        a_items = {str(k): v for k, v in dict(a).items()}
        b_items = {str(k): v for k, v in dict(b).items()}
        if list(a_items) != list(b_items):
            missing = [k for k in a_items if k not in b_items]
            extra = [k for k in b_items if k not in a_items]
            found.append(f'{path}: keys missing {missing}, extra {extra}' if missing or extra else f'{path}: key order differs')
        for key in a_items.keys() & b_items.keys():
            differences(a_items[key], b_items[key], f'{path}.{key}', found, limit)
    elif a.type == LIST:
        a_list, b_list = list(a), list(b)
        if len(a_list) != len(b_list):
            found.append(f'{path}: {len(a_list)} items != {len(b_list)}')
        for index, (a_value, b_value) in enumerate(zip(a_list, b_list)):
            differences(a_value, b_value, f'{path}[{index}]', found, limit)
    else:
        a_value, b_value = a.value, b.value
        if isinstance(a_value, float) and isinstance(b_value, float):
            same = math.isclose(a_value, b_value, rel_tol=1e-4, abs_tol=1e-4)
        else:
            same = str(a_value) == str(b_value)
        if not same:
            found.append(f'{path}: {a_value} != {b_value}')
    return found


failures = []
skipped = 0
for model, swing in pairs:
    bpy.ops.wm.read_homefile(use_empty=True)
    operator = Reporter()
    armature = drag_drop._import_model_folder(operator, bpy.context, str(model))
    assert armature is not None, (model, operator.lines)
    bpy.context.view_layer.objects.active = armature
    # What the import operator's execute does, with its warnings captured.
    importer = Reporter()
    swing_ops.swing_prc_import(importer, bpy.context, str(swing))
    swing_ops.setup_bone_meshes(importer, bpy.context, swing_ops.get_swing_mesh_master_collection(bpy.context, armature))
    unmatched = [message for _, message in importer.lines if 'Could not match bones' in message]
    if unmatched:
        # Chains for bones this model doesn't have are skipped on import, so they can't round-trip.
        print(f'{swing}: SKIPPED, {len(unmatched)} chain(s) name bones the model lacks')
        skipped += 1
        continue
    with tempfile.TemporaryDirectory() as out:
        exported = Path(out) / 'swing.prc'
        bpy.ops.sub.swing_export(filepath=str(exported))
        original, written = pyprc.param(str(swing)), pyprc.param(str(exported))
        original_root = {str(k): v for k, v in dict(original).items()}
        written_root = {str(k): v for k, v in dict(written).items()}
        found = []
        for key, value in original_root.items():
            if key in written_root:
                differences(value, written_root[key], key, found)
            elif key in OWNED:
                found.append(f'{key}: not written')
            else:
                # Root entries no swing bone uses (leftovers some mods carry): report, don't fail.
                print(f'{swing}: NOTE the exporter does not write the extra root entry {key!r}')
        found += [f'{key}: written but not in the original' for key in written_root if key not in original_root]
    if found:
        failures.append(f'{swing}:\n  ' + '\n  '.join(found))
    print(f'{swing}: compared')

assert not failures, '\n'.join(failures)
assert skipped < len(pairs), 'every swing.prc was skipped, so nothing was compared'
print(f'SWING ROUND TRIP TEST PASSED: {len(pairs) - skipped} file(s) compared, {skipped} skipped')
