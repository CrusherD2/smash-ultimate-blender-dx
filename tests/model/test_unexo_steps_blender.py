from pathlib import Path
from types import SimpleNamespace

fixture = Path(__file__).with_name('test_exo_bone_cleanup_blender.py')
exec(compile(fixture.read_text(), str(fixture), 'exec'))
assert rig.data['sub_unexo_step'] == 1
assert bpy.ops.sub.transfer_exo_weights.poll()
assert bpy.ops.sub.align_exo_bones.poll()
assert bpy.ops.sub.remove_remaining_exo_bones.poll()
for obj in bpy.context.selected_objects:
    obj.select_set(False)
rig.select_set(True)
assert bpy.ops.sub.transfer_exo_weights() == {'FINISHED'}
assert rig.data['sub_unexo_step'] == 2
# Both parented and modifier-bound meshes receive transferred weights consistently.
for obj in (direct, unparented, nested, linked):
    assert abs(obj.vertex_groups['Standard'].weight(0) - 1.0) < 1e-6, obj.name
    assert abs(obj.vertex_groups['Standard'].weight(1) - 0.75) < 1e-6, obj.name
assert 'Standard' not in unrelated.vertex_groups
assert bpy.ops.sub.align_exo_bones.poll()
assert bpy.ops.sub.align_exo_bones() == {'FINISHED'}
assert rig.data['sub_unexo_step'] == 3
# Add a non-Exo orient constraint and an Exo aim constraint to verify Step 4 prunes only Exo ones.
keep_orient = rig.data.sub_helper_bone_data.orient_constraints.add()
keep_orient.source_bone_name = 'Standard'
keep_orient.target_bone_name = 'Standard'
exo_aim = rig.data.sub_helper_bone_data.aim_constraints.add()
exo_aim.aim_bone_name1 = 'H_Exo_Paired'
exo_aim.target_bone_name1 = 'Standard'
assert bpy.ops.sub.remove_remaining_exo_bones.poll()
assert bpy.ops.sub.remove_remaining_exo_bones() == {'FINISHED'}
assert rig.data['sub_unexo_step'] == 4
assert list(rig.data.bones.keys()) == ['Standard']
assert len(rig.data.sub_helper_bone_data.orient_constraints) == 1
assert rig.data.sub_helper_bone_data.orient_constraints[0].target_bone_name == 'Standard'
assert len(rig.data.sub_helper_bone_data.aim_constraints) == 0
assert abs(direct.vertex_groups['Standard'].weight(1) - 0.75) < 1e-6
# New armatures allow standalone steps (no deadlock); failed transfer does not advance progress.
other = bpy.data.objects.new('Fresh Rig', bpy.data.armatures.new('Fresh Rig'))
bpy.context.collection.objects.link(other)
bpy.context.view_layer.objects.active = other
other.select_set(True)
assert bpy.ops.sub.transfer_exo_weights.poll()
assert bpy.ops.sub.align_exo_bones.poll()
assert bpy.ops.sub.remove_remaining_exo_bones.poll()
assert bpy.ops.sub.cleanup_unused_exo_bones() == {'FINISHED'}
assert bpy.ops.sub.transfer_exo_weights() == {'CANCELLED'}
assert other.data['sub_unexo_step'] == 1
magic = importlib.import_module(MODULE + '.source.model.exo.magic_exo_skel')


class Layout:
    def __init__(self):
        self.rows = []

    def separator(self):
        pass

    def box(self):
        return self

    def label(self, **kwargs):
        pass

    def row(self, **kwargs):
        row = SimpleNamespace(enabled=True)
        row.operator = lambda operator, text, icon='NONE': self.rows.append((row.enabled, operator, text, icon))
        return row


layout = Layout()
magic.draw_unexo_steps(layout, bpy.context)
assert [row[0] for row in layout.rows] == [True, True, True, True]
assert [row[2][:2] for row in layout.rows] == ['1.', '2.', '3.', '4.']
assert [row[3] for row in layout.rows] == ['CHECKMARK', 'NONE', 'NONE', 'NONE']
print('UNEXO FOUR-STEP WORKFLOW PASSED')
