"""Standard knees bend toward the pole after matching a sideways or straight pose."""
from pathlib import Path
from mathutils import Vector

fixture = Path(__file__).with_name('test_ik_control_orientation_blender.py')
exec(compile(fixture.read_text().split('scene = bpy.context.scene')[0], str(fixture), 'exec'))

data = bpy.data.armatures.new('Knee poles')
arm = bpy.data.objects.new(data.name, data)
bpy.context.scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
arm.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
hip = data.edit_bones.new('Hip')
hip.head, hip.tail = (0, 0, 0), (0, 0, 1)
cases = {'L': (-.01, 0.0), 'R': (.01, .7), 'L2': (-.7, 1.4), 'R2': (.7, -1.2),
         'L.001': (0.0, 2.7), 'R.001': (0.0, -2.4), 'L3': (-.05, .3)}
for suffix, (offset, roll) in cases.items():
    x = 2 if suffix.startswith('L') else -2
    root, knee, foot = (x, 0, 10), (x + offset, 0, 5), (x, 0, 1)
    toe = (x, -1, 1)
    if suffix == 'L3':
        knee, foot, toe = (x + offset, -5, 10), (x, -9, 10), (x, -10, 10)
    parent = hip if suffix in ('L2', 'R2') else None
    for part, head, tail, twist in (
        ('Leg', root, knee, roll), ('Knee', knee, foot, -roll), ('Foot', foot, toe, 0),
    ):
        bone = data.edit_bones.new(part + suffix)
        bone.head, bone.tail, bone.roll, bone.parent = head, tail, twist, parent
        parent = bone
bpy.ops.object.mode_set(mode='POSE')
hip = arm.pose.bones['Hip']
hip.rotation_mode = 'XYZ'
hip.rotation_euler.y = .4
bpy.context.view_layer.update()
forward = Vector((0, -1, 0))
rotated_forward = ((hip.matrix @ hip.bone.matrix_local.inverted_safe()).to_3x3() @ forward).normalized()
names = [part + suffix for suffix in cases for part in ('Leg', 'Knee', 'Foot')]
before = {name: arm.pose.bones[name].matrix.copy() for name in names}
assert ikc.create_controls(bpy.context, arm, 'LEGS') == len(cases)
for name in names:
    actual = arm.pose.bones[name].matrix
    assert max(abs(a-b) for row, ref in zip(actual, before[name]) for a, b in zip(row, ref)) < 2e-4, name
for suffix in cases:
    pole = arm.pose.bones['KneeIK' + suffix]
    offset = pole.head - arm.pose.bones['Knee' + suffix].head
    if suffix in ('L2', 'R2'):
        # Strong lateral rest bends (~7.7% of limb length) align the pole along the real bend.
        bend_dir = Vector((-1, 0, 0)) if suffix == 'L2' else Vector((1, 0, 0))
        expected = ((hip.matrix @ hip.bone.matrix_local.inverted_safe()).to_3x3() @ bend_dir).normalized()
    elif suffix == 'L3':
        expected = Vector((-1, 0, 0))
    else:
        expected = forward
    assert offset.normalized().dot(expected) > .999, (suffix, offset)
    control = arm.pose.bones['FootIK' + suffix]
    matrix = control.matrix.copy()
    matrix.translation += Vector((0, 5, 0) if suffix == 'L3' else (0, 0, 5))
    control.matrix = matrix
arm.update_tag()
bpy.context.view_layer.update()
evaluated = arm.evaluated_get(bpy.context.evaluated_depsgraph_get())
for suffix in cases:
    pole = evaluated.pose.bones['KneeIK' + suffix].head
    for prefix in ('', ikc.PREFIX):
        root, knee, foot = (evaluated.pose.bones[prefix + part + suffix].head for part in ('Leg', 'Knee', 'Foot'))
        axis = (foot - root).normalized()
        bend = knee - root - axis * (knee - root).dot(axis)
        toward = pole - root - axis * (pole - root).dot(axis)
        assert bend.length > .5, (suffix, prefix, bend)
        # The deform pose also retains the authored lateral offset from the match.
        alignment = bend.normalized().dot(toward.normalized())
        assert alignment > (.99 if prefix else .95), (suffix, prefix, alignment)
print('KNEE POLE DIRECTION AND MATCHED POSE FIDELITY PASSED')
