import hashlib
import json
import os
import struct
from pathlib import Path
from time import perf_counter

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))


def check_weights(obj, expected):
    actual_names = set(obj.vertex_groups.keys())
    assert actual_names == set(expected), (actual_names, set(expected))
    for vertex in obj.data.vertices:
        actual = {obj.vertex_groups[g.group].name: g.weight for g in vertex.groups}
        wanted = {name: weights[vertex.index] for name, weights in expected.items()
                  if vertex.index in weights}
        assert actual.keys() == wanted.keys(), (vertex.index, actual, wanted)
        for name, weight in wanted.items():
            assert abs(actual[name] - weight) < 2e-6, (name, vertex.index, actual[name], weight)


def run_case(number, method, delete_bones, mix, delete_groups):
    rig = bpy.data.objects.new(f'Rig {number}', bpy.data.armatures.new(f'Rig {number}'))
    bpy.context.collection.objects.link(rig)
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    names = ['Head', 'HandR', 'FingerR11', 'FingerR12', 'FootL', 'Hip', 'LegC', 'Neck']
    names += [f'Standard{i:03}' for i in range(72)]
    for i, name in enumerate(names):
        standard = rig.data.edit_bones.new(name)
        standard.head = (i * 2, 0, 0)
        standard.tail = (i * 2, 1, 0)
        paired = rig.data.edit_bones.new('H_Exo_' + name)
        paired.head = (i * 2, 0, 0.5)
        paired.tail = (i * 2, 1, 0.5)
        unused = rig.data.edit_bones.new('H_Exo_Unused' + name)
        unused.head = (i * 2, 1, 0.5)
        unused.tail = (i * 2, 2, 0.5)
        unused.parent = paired
    # Exercise cached descendant traversal, including the recursive Head branch.
    for name, parent in [('FingerR11', 'HandR'), ('FingerR12', 'FingerR11'), ('Standard000', 'Head'),
                         ('Standard001', 'Standard000')]:
        rig.data.edit_bones[name].parent = rig.data.edit_bones[parent]
    bpy.ops.object.mode_set(mode='OBJECT')
    for name in names:
        entry = rig.data.sub_helper_bone_data.orient_constraints.add()
        entry.source_bone_name = name
        entry.target_bone_name = 'H_Exo_' + name
    data = bpy.data.meshes.new(f'Mesh {number}')
    data.from_pydata([(i, 0, 0) for i in range(6000)], [], [])
    obj = bpy.data.objects.new(f'Mesh {number}', data)
    bpy.context.collection.objects.link(obj)
    obj.parent = rig
    expected = {}
    for i, name in enumerate(names):
        for group_name, offset in ((name, 0), ('H_Exo_' + name, 1), ('H_Exo_Unused' + name, 2)):
            group = obj.vertex_groups.new(name=group_name)
            weights = {}
            for vertex in range(i, 6000, len(names)):
                weight = (1 + ((vertex + offset) % 7)) / 16
                group.add([vertex], weight, 'REPLACE')
                weights[vertex] = weight
            expected[group_name] = weights
    # Empty and zero-weight source groups still retain the original deletion semantics.
    zero = obj.vertex_groups['H_Exo_Unused' + names[0]]
    zero.add([5999], 0.0, 'REPLACE')
    expected[zero.name][5999] = 0.0
    start = perf_counter()
    assert bpy.ops.sub.cleanup_unused_exo_bones(weight_transfer_method=method, delete_bones=delete_bones) == {'FINISHED'}
    cleanup_time = perf_counter() - start
    for name in names:
        source = expected.pop('H_Exo_Unused' + name)
        target = expected['H_Exo_' + name]
        for vertex, weight in source.items():
            if weight > 0:
                target[vertex] = min(1.0, target.get(vertex, 0) + weight)
        assert ('H_Exo_Unused' + name in rig.data.bones) == (not delete_bones)
    check_weights(obj, expected)
    start = perf_counter()
    assert bpy.ops.sub.transfer_exo_weights(mix_mode=mix, mix_factor=0.375,
                                            delete_original_groups=delete_groups) == {'FINISHED'}
    transfer_time = perf_counter() - start
    for name in names:
        for vertex, weight in expected['H_Exo_' + name].items():
            if weight > 0:
                expected[name][vertex] = expected[name].get(vertex, 0) * 0.625 + weight * 0.375 if mix else weight
        if delete_groups:
            del expected['H_Exo_' + name]
    check_weights(obj, expected)
    start = perf_counter()
    assert bpy.ops.sub.align_exo_bones(finger_chains_as_units=not mix) == {'FINISHED'}
    align_time = perf_counter() - start
    bones = [(b.name, tuple(b.head), tuple(b.tail), b.roll, b.parent.name if b.parent else '')
             for b in rig.data.edit_bones]
    bpy.ops.object.mode_set(mode='OBJECT')
    digest = hashlib.sha256()
    digest.update(json.dumps(bones).encode())
    for vertex in obj.data.vertices:
        for group in vertex.groups:
            digest.update(obj.vertex_groups[group.group].name.encode())
            digest.update(struct.pack('<If', vertex.index, group.weight))
    return {'digest': digest.hexdigest(), 'cleanup': cleanup_time, 'transfer': transfer_time, 'align': align_time}


results = [run_case(i, method, delete_bones, mix, delete_groups)
           for i, (method, delete_bones, mix, delete_groups) in enumerate((
               ('PARENT', True, False, False), ('CONSTRAINT', True, True, True),
               ('PARENT', False, True, False), ('CONSTRAINT', False, False, True)))]
output = os.environ.get('UNEXO_BENCHMARK_OUTPUT')
if output:
    Path(output).write_text(json.dumps(results, indent=2))
print('UNEXO PERFORMANCE AND WEIGHT EQUIVALENCE PASSED', json.dumps(results))
