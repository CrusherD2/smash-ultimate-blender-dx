from pathlib import Path
from types import SimpleNamespace

fixture = Path(__file__).with_name('test_exo_bone_cleanup_blender.py')
exec(compile(fixture.read_text(), str(fixture), 'exec'))
cleanup = importlib.import_module(MODULE + '.source.model.exo.exo_bone_cleanup')
reports = []
operator = SimpleNamespace(
    weight_transfer_method='PARENT', delete_bones=True, show_report=True,
    report=lambda levels, message: reports.append((levels, message)))
# Four meshes still contain the same orphan group; report it only once.
assert cleanup.SUB_OP_cleanup_unused_exo_bones.execute(operator, bpy.context) == {'FINISHED'}
warnings = [message for levels, message in reports if 'WARNING' in levels]
assert len(warnings) == 1, warnings
assert warnings[0].count('H_Exo_Orphan') == 1
assert 'Kept 1 Exo bones' in warnings[0]
assert 'H_Exo_Orphan' in rig.data.bones
for obj in (direct, unparented, nested, linked):
    assert abs(obj.vertex_groups['H_Exo_Orphan'].weight(1) - 0.25) < 1e-6
print('CLEANUP WARNING DEDUPLICATION AND ORPHAN WEIGHTS PASSED')
