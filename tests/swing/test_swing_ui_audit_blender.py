"""Regression tests for the Swing UI & operator audit fixes."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('floor = importlib.import_module')[0], str(fixture), 'exec'))

ui = importlib.import_module(MODULE + '.source.swing.ui')
operators = importlib.import_module(MODULE + '.source.swing.operators')
live = importlib.import_module(MODULE + '.source.swing.live_physics')
preset_handler = importlib.import_module(MODULE + '.source.swing.preset_handler')

labels.add_hash_label = lambda *_a, **_kw: None
operators.add_hash_to_param_labels = lambda *_a, **_kw: None
operators.save_swing_bone_chain_hashes = lambda *_a, **_kw: None


class Recorder:
    def __init__(self, log):
        object.__setattr__(self, 'log', log)

    def __setattr__(self, key, value):
        self.log.append(('set', key, value))

    def __getattr__(self, method):
        def call(*args, **kwargs):
            self.log.append((method, args, kwargs))
            return Recorder(self.log)
        return call


# Build a test armature with a 3-bone swing chain + _null.
arma = bpy.data.armatures.new('AuditArm')
obj = bpy.data.objects.new('AuditArm', arma)
bpy.context.scene.collection.objects.link(obj)
bpy.context.view_layer.objects.active = obj
obj.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
parent = None
for name, head, tail in (
    ('Hip', (0, 0, 0), (0, 0, 1)),
    ('S_Hair1', (0, 0, 1), (0, 0, 2)),
    ('S_Hair2', (0, 0, 2), (0, 0, 3)),
    ('S_Hair3', (0, 0, 3), (0, 0, 4)),
    ('S_Hair3_null', (0, 0, 4), (0, 0, 5)),
    ('S_Cape1', (1, 0, 1), (1, 0, 2)),
    ('S_Cape1_null', (1, 0, 2), (1, 0, 3)),
):
    b = arma.edit_bones.new(name)
    b.head, b.tail, b.parent = head, tail, parent if name != 'S_Cape1' else arma.edit_bones['Hip']
    parent = b
bpy.ops.object.mode_set(mode='OBJECT')
ssd = arma.sub_swing_data

def expect_rejected(call):
    try:
        res = call()
    except RuntimeError:
        return
    assert res == {'CANCELLED'}, res


# 1. Live Swing PRC browse operator filters to *.prc and validates files.
assert bpy.ops.sub.live_swing_browse_prc.get_rna_type().properties['filter_glob'].default == '*.prc'
with TemporaryDirectory() as tmp:
    bad_ext = Path(tmp) / 'notes.txt'
    bad_ext.write_text('not a prc', encoding='utf-8')
    good_prc = Path(tmp) / 'swing.prc'
    good_prc.write_bytes(b'PARC')
    with bpy.context.temp_override(object=obj, active_object=obj):
        expect_rejected(lambda: bpy.ops.sub.live_swing_browse_prc('EXEC_DEFAULT', filepath=str(bad_ext)))
        expect_rejected(lambda: bpy.ops.sub.live_swing_browse_prc('EXEC_DEFAULT', filepath=str(Path(tmp) / 'missing.prc')))
        assert bpy.ops.sub.live_swing_browse_prc('EXEC_DEFAULT', filepath=str(good_prc)) == {'FINISHED'}
    assert obj.sub_live_swing_prc == str(good_prc)
    obj.sub_live_swing_source = 'FILE'
    obj.sub_live_swing_prc = str(bad_ext)
    try:
        live._source_file(obj)
        raise AssertionError('Expected non-.prc path to fail validation')
    except live.swing_native.SwingPhysicsError as err:
        assert '.prc' in str(err)
    obj.sub_live_swing_source = 'RIG'

# 2. Create chain (S_Hair1 -> S_Hair2), customize bone values, then expand via Edit Start/End.
with bpy.context.temp_override(object=obj, active_object=obj):
    assert bpy.ops.sub.swing_bone_chain_add(start_bone_name='S_Hair1', end_bone_name='S_Hair2') == {'FINISHED'}
    assert bpy.ops.sub.swing_data_sphere_add('EXEC_DEFAULT', sphere_name='head_s', bone_name='Hip', radius=1.5) == {'FINISHED'}
    chain = ssd.swing_bone_chains[0]
    chain.swing_bones[0].air_resistance = 0.42
    assert [b.name for b in chain.swing_bones] == ['S_Hair1', 'S_Hair2']
    assert bpy.ops.sub.swing_bone_chain_length_edit(start_bone_name='S_Hair1', end_bone_name='S_Hair3') == {'FINISHED'}
    assert [b.name for b in chain.swing_bones] == ['S_Hair1', 'S_Hair2', 'S_Hair3']
    assert abs(chain.swing_bones[0].air_resistance - 0.42) < 1e-6, 'preserved existing bone values'
    assert [(c.collision_type, c.collision_index) for c in chain.swing_bones[0].collisions] == [('SPHERE', 0)]
    assert arma.bones['S_Hair3'].sub_swing_blender_bone_data.swing_bone_index == 2

# 3. Connection add sets type='CONNECTION' and true index, rejects same-bone/missing-bone.
with bpy.context.temp_override(object=obj, active_object=obj):
    assert bpy.ops.sub.swing_data_connection_add('EXEC_DEFAULT', start_bone_name='S_Hair1', end_bone_name='S_Hair1', radius=0.5, length=1.0) == {'CANCELLED'}
    assert bpy.ops.sub.swing_data_connection_add('EXEC_DEFAULT', start_bone_name='S_Hair1', end_bone_name='NoSuchBone', radius=0.5, length=1.0) == {'CANCELLED'}
    assert bpy.ops.sub.swing_data_connection_add('EXEC_DEFAULT', start_bone_name='S_Hair1', end_bone_name='S_Cape1', radius=0.5, length=1.0) == {'FINISHED'}
    assert bpy.ops.sub.swing_data_connection_add('EXEC_DEFAULT', start_bone_name='S_Hair2', end_bone_name='S_Cape1', radius=0.5, length=1.0) == {'FINISHED'}
conn0, conn1 = ssd.connections[0], ssd.connections[1]
assert conn0.blender_object.data.sub_swing_data_linked_mesh.collision_collection_type == 'CONNECTION'
assert conn0.blender_object.data.sub_swing_data_linked_mesh.collision_collection_index == 0
assert conn1.blender_object.data.sub_swing_data_linked_mesh.collision_collection_type == 'CONNECTION'
assert conn1.blender_object.data.sub_swing_data_linked_mesh.collision_collection_index == 1

# 4. Removing shape after user deleted preview object doesn't crash, and re-indexes remaining linked meshes.
bpy.data.objects.remove(conn0.blender_object, do_unlink=True)
ssd.active_connection_index = 0
with bpy.context.temp_override(object=obj, active_object=obj):
    assert bpy.ops.sub.swing_data_connection_remove() == {'FINISHED'}
assert len(ssd.connections) == 1
assert ssd.connections[0].blender_object.data.sub_swing_data_linked_mesh.collision_collection_index == 0

# 5. Collision add poll disables when all spheres are already assigned to the active bone.
with bpy.context.temp_override(object=obj, active_object=obj):
    assert not bpy.ops.sub.swing_bone_collision_add_sphere.poll()

# 6. Editing shape name/bone from non-armature context or with invalid bone name never crashes.
sphere = ssd.spheres[0]
sphere_obj = sphere.blender_object
with bpy.context.temp_override(object=sphere_obj, active_object=sphere_obj):
    sphere.name = 'head_s_renamed'
    sphere.bone = 'NonExistentBone'
    sphere.bone = 'Hip'
assert sphere.name == 'head_s_renamed'

# 7. Panels handle unparented swing meshes and stale indices gracefully without crashing.
orphan = bpy.data.objects.new('OrphanSwingMesh', bpy.data.meshes.new('OrphanSwingMesh'))
orphan.data.sub_swing_data_linked_mesh.is_swing_mesh = True
log = []
ui.SUB_PT_active_mesh_swing_info.draw(SimpleNamespace(layout=Recorder(log)), SimpleNamespace(active_object=orphan, object=orphan))
assert any(e[0] == 'label' and 'not parented' in e[2].get('text', '') for e in log), log

# Stale collision index in UIList draws safe error label instead of crashing.
stale_ref = ssd.swing_bone_chains[0].swing_bones[0].collisions.add()
stale_ref.collision_type = 'SPHERE'
stale_ref.collision_index = 999
ul_log = []
ui.SUB_UL_swing_bone_collisions.draw_item(
    SimpleNamespace(layout_type='DEFAULT'), bpy.context, Recorder(ul_log),
    None, stale_ref, 0, None, '', 0,
)
assert any(e[0] == 'label' and 'Missing collision' in e[2].get('text', '') for e in ul_log), ul_log
# build_swing_prc skips stale out-of-bounds refs cleanly.
assert operators.build_swing_prc(arma) is not None
ssd.swing_bone_chains[0].swing_bones[0].collisions.remove(len(ssd.swing_bone_chains[0].swing_bones[0].collisions) - 1)

# 8. Paste collisions skips missing shapes on another armature instead of inserting out-of-bounds indices.
arma2 = bpy.data.armatures.new('AuditArm2')
obj2 = bpy.data.objects.new('AuditArm2', arma2)
bpy.context.scene.collection.objects.link(obj2)
c2 = arma2.sub_swing_data.swing_bone_chains.add()
c2.name = 'c2'
c2.swing_bones.add().name = 'S_Other'
with bpy.context.temp_override(object=obj, active_object=obj):
    assert bpy.ops.sub.swing_bone_copy_collisions() == {'FINISHED'}
with bpy.context.temp_override(object=obj2, active_object=obj2):
    assert bpy.ops.sub.swing_bone_paste_collisions() == {'FINISHED'}
assert len(c2.swing_bones[0].collisions) == 0

# 9. Removing last chain cleans up preview meshes and keeps active_swing_bone_chain_index >= 0.
with bpy.context.temp_override(object=obj, active_object=obj):
    assert bpy.ops.sub.swing_bone_chain_remove() == {'FINISHED'}
assert len(ssd.swing_bone_chains) == 0
assert ssd.active_swing_bone_chain_index == 0

# 10. Import rejects missing/non-.prc/corrupt files cleanly; export appends .prc when omitted.
with TemporaryDirectory() as tmp:
    bad_prc = Path(tmp) / 'corrupt.prc'
    bad_prc.write_bytes(b'not valid prc data')
    txt = Path(tmp) / 'wrong.txt'
    txt.write_text('hi', encoding='utf-8')
    with bpy.context.temp_override(object=obj, active_object=obj):
        expect_rejected(lambda: bpy.ops.sub.swing_import('EXEC_DEFAULT', filepath=str(txt)))
        expect_rejected(lambda: bpy.ops.sub.swing_import('EXEC_DEFAULT', filepath=str(bad_prc)))
        assert bpy.ops.sub.swing_bone_chain_add(start_bone_name='S_Hair1', end_bone_name='S_Hair2') == {'FINISHED'}
        no_ext = Path(tmp) / 'exported_swing'
        assert bpy.ops.sub.swing_export('EXEC_DEFAULT', filepath=str(no_ext)) == {'FINISHED'}
        assert no_ext.with_suffix('.prc').is_file()

# 11. Preset add rejects invalid/empty names cleanly.
with bpy.context.temp_override(object=obj, active_object=obj):
    expect_rejected(lambda: bpy.ops.sub.swing_preset_add('EXEC_DEFAULT', preset_name='///...'))
    expect_rejected(lambda: bpy.ops.sub.swing_chain_preset_add('EXEC_DEFAULT', preset_name='   '))

print('SWING_UI_AUDIT_OK')
