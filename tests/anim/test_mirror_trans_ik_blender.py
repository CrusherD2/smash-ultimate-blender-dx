"""Left / right mirror on a Sceptile-like rig.

Sceptile's Trans rest is tilted, its IK legs have different rolls and keyed
pole angles on each side, and its foot-roll controls use Euler rotations. The
mirror must keep Trans travelling the same way (the character must not turn
around), land every bone on the mirror image of its counterpart (the mesh
deformation is mirrored), keep Cycles modifiers and handle types, and give
the original keys back when applied twice. Curve mutes (the IK / FK switch
mutes the inactive side) must survive too.
"""
from pathlib import Path
import math

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
from mathutils import Matrix, Quaternion, Vector

flip = importlib.import_module(MODULE + '.source.anim.tools.anim_flip')
mirror = importlib.import_module(MODULE + '.source.anim.tools.mirror_animation')

X = Matrix.Diagonal((-1, 1, 1, 1))
D = Matrix.Diagonal((1, 1, -1, 1))
FRAMES = (1, 5, 9)


def frame_matrix(head, y_axis, z_axis):
    y = Vector(y_axis).normalized()
    z = Vector(z_axis)
    z = (z - y * z.dot(y)).normalized()
    m = Matrix((y.cross(z), y, z)).transposed().to_4x4()
    m.translation = head
    return m


def rolled(matrix, degrees):
    return matrix @ Matrix.Rotation(math.radians(degrees), 4, 'Y')


# The importer's root axes, tilted about armature X like Sceptile's Trans.
trans = (Matrix.Rotation(math.radians(90), 4, 'X') @ Matrix.Rotation(math.radians(-90), 4, 'Z')
         @ Matrix.Rotation(math.radians(26.6), 4, 'Y'))
hip = frame_matrix((0, 0, 10), (0, -1, -.3), (1, 0, 0))
leg_l = frame_matrix((2, 0, 9), (.3, -.2, -1), (.5, .8, .2))
knee_l = frame_matrix((2.5, -.5, 5), (-.1, .3, -1), (1, .2, 0))
foot_l = frame_matrix((2.3, .5, 1), (.1, -1, -.2), (0, .2, 1))
foot_ik_l = frame_matrix((2.3, .5, 1), (0, -1, 0), (0, 0, 1))
roll_ik_l = frame_matrix((2.3, -1, .2), (0, 1, 0), (0, 0, 1))
knee_ik_l = frame_matrix((2.5, -6, 5), (0, 0, 1), (1, 0, 0))
arm_l = frame_matrix((4, 0, 14), (1, 0, -.2), (0, -1, 0))
# The right side is the mirror image, but rolled differently about each
# bone's own axis (Sceptile's feet differ by about 35 degrees).
BONES = [
    ('Trans', None, trans),
    ('Hip', 'Trans', hip),
    ('LegL', 'Hip', leg_l), ('LegR', 'Hip', rolled(X @ leg_l @ D, 20)),
    ('KneeL', 'LegL', knee_l), ('KneeR', 'LegR', rolled(X @ knee_l @ D, -35)),
    ('FootL', 'KneeL', foot_l), ('FootR', 'KneeR', rolled(X @ foot_l @ D, 35)),
    ('FootIKL', None, foot_ik_l), ('FootIKR', None, X @ foot_ik_l @ D),
    ('FootRollIKL', 'FootIKL', roll_ik_l), ('FootRollIKR', 'FootIKR', rolled(X @ roll_ik_l @ D, 35)),
    ('KneeIKL', None, knee_ik_l), ('KneeIKR', None, rolled(X @ knee_ik_l @ D, 90)),
    # Venom: the arms are a few degrees off symmetric, but the IK rig's helper
    # that each arm copies is built symmetric.
    ('ArmHelperL', 'Hip', arm_l), ('ArmHelperR', 'Hip', X @ arm_l @ D),
    ('ArmL', 'Hip', arm_l), ('ArmR', 'Hip', rolled(X @ arm_l @ D, 2.2)),
]
POLE = {'L': (.3, .6, .9), 'R': (-1.0, -1.2, -1.4)}


def build():
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete(use_global=False)
    for act in list(bpy.data.actions):
        bpy.data.actions.remove(act)
    bpy.ops.object.armature_add()
    obj = bpy.context.object
    bpy.ops.object.mode_set(mode='EDIT')
    obj.data.edit_bones.remove(obj.data.edit_bones[0])
    for name, parent, matrix in BONES:
        bone = obj.data.edit_bones.new(name)
        bone.head, bone.tail = (0, 0, 0), (0, 1.5, 0)
        bone.matrix = matrix
        if parent:
            bone.parent = obj.data.edit_bones[parent]
    bpy.ops.object.mode_set(mode='POSE')
    # IK mode: in FK mode the add-on mutes the IK controls' curves.
    obj.data.sub_use_ik_legs = 1
    for side in 'LR':
        ik = obj.pose.bones['Knee' + side].constraints.new('IK')
        ik.name = 'IK'
        ik.target, ik.subtarget = obj, 'FootRollIK' + side
        ik.pole_target, ik.pole_subtarget = obj, 'KneeIK' + side
        ik.chain_count = 2
        obj.pose.bones['FootRollIK' + side].rotation_mode = 'XYZ'
        copy = obj.pose.bones['Arm' + side].constraints.new('COPY_TRANSFORMS')
        copy.target, copy.subtarget = obj, 'ArmHelper' + side
    for k, frame in enumerate(FRAMES):
        for i, (name, *_rest) in enumerate(BONES):
            bone = obj.pose.bones[name]
            if bone.rotation_mode == 'QUATERNION':
                bone.rotation_quaternion = Quaternion((1, .05 * k - .03 * i, .02 * i, .04 * k)).normalized()
            else:
                # Past 180 degrees: sampled Euler keys must stay continuous.
                bone.rotation_euler = (.1 * k, -.2 * k, math.radians(170) * k)
            bone.location = (.03 * i - .02 * k, .04 * k, .01 * i)
            flip.keyframe_pose_bones([bone], frame)
        # Trans carries the travel: forward (armature -Y) and up.
        obj.pose.bones['Trans'].location = (0, 0, 0)
        obj.pose.bones['Trans'].matrix = Matrix.Translation((0, -4 * k, 1.5 * k)) @ obj.pose.bones['Trans'].matrix
        flip.keyframe_pose_bones([obj.pose.bones['Trans']], frame)
        for side in 'LR':
            con = obj.pose.bones['Knee' + side].constraints['IK']
            con.pole_angle = POLE[side][k]
            con.keyframe_insert('pole_angle', frame=frame)
    action = obj.animation_data.action
    for fc in mirror.get_fcurves(action):
        if fc.data_path == 'pose.bones["Hip"].scale':
            fc.mute = True
        if fc.data_path == 'pose.bones["Trans"].location':
            fc.modifiers.new('CYCLES')
            for key in fc.keyframe_points:
                key.handle_left_type = key.handle_right_type = 'VECTOR'
    return obj


def worlds(obj):
    out = {}
    for frame in FRAMES:
        bpy.context.scene.frame_set(frame)
        bpy.context.view_layer.update()
        out[frame] = {p.name: p.matrix.copy() for p in obj.pose.bones}
    return out


def keys(action):
    return {(fc.data_path, fc.array_index): [tuple(k.co) for k in fc.keyframe_points]
            for fc in mirror.get_fcurves(action)}


def error(a, b):
    return max((a.translation - b.translation).length,
               max(abs(a[r][c] - b[r][c]) for r in range(3) for c in range(3)))


obj = build()
action = obj.animation_data.action
before = worlds(obj)
original = keys(action)
assert mirror.apply_mirror_to_action(bpy.context, obj, action, 'Y', include_fingers=True)

mirror_map = flip.create_mirror_map(obj.pose.bones.keys())
# A bone another bone copies mirrors by the rest it lands on.
custom = importlib.import_module(MODULE + '.source.anim.tools.mirror_custom_bones')
rests = custom.effective_rests(obj)
assert rests['ArmHelperL'] == obj.data.bones['ArmL'].matrix_local
for frame in FRAMES:
    bpy.context.scene.frame_set(frame)
    for dst in obj.pose.bones.keys():
        src = mirror_map[dst]
        expected = X @ before[frame][src] @ rests[src].inverted() @ X @ rests[dst]
        got = obj.pose.bones[dst].matrix
        # The IK solver iterates, so its chain lands within its own tolerance.
        tolerance = 5e-3 if dst[:-1] in ('Leg', 'Knee', 'Foot') else 1e-4
        assert error(got, expected) < tolerance, (frame, src, dst, error(got, expected))
    # The character keeps travelling forward: Trans only reflects across X.
    travel = obj.pose.bones['Trans'].matrix.translation
    assert (travel - X.to_3x3() @ before[frame]['Trans'].translation).length < 1e-4, (frame, travel)
    assert travel.y < 1e-4 - 3.9 * FRAMES.index(frame), travel

curves = {(fc.data_path, fc.array_index): fc for fc in mirror.get_fcurves(action)}
travel = curves[('pose.bones["Trans"].location', 1)]
assert any(m.type == 'CYCLES' for m in travel.modifiers), 'Cycles modifier dropped'
assert all(k.handle_left_type == 'VECTOR' for k in travel.keyframe_points), 'handle types dropped'
assert all(fc.mute == (fc.data_path == 'pose.bones["Hip"].scale') for fc in curves.values()), 'mute lost'
for index in range(3):
    values = [k.co.y for k in curves[('pose.bones["FootRollIKR"].rotation_euler', index)].keyframe_points]
    assert all(abs(a - b) < math.pi for a, b in zip(values, values[1:])), ('euler jump', index, values)

# Mirroring twice gives back the original animation, key for key.
assert mirror.apply_mirror_to_action(bpy.context, obj, action, 'Y', include_fingers=True)
again = keys(action)
assert again.keys() == original.keys(), set(again) ^ set(original)
drift = max((abs(a - b), path) for path in again for k, o in zip(again[path], original[path])
            for a, b in zip(k, o))
assert drift[0] < 1e-4, drift

# Only Active Frame mirrors the pose on that frame and leaves the others.
obj = build()
action = obj.animation_data.action
before = worlds(obj)
bpy.context.scene.frame_set(5)
assert mirror.apply_mirror_to_action(bpy.context, obj, action, 'Y', only_active_frame=True)
after = worlds(obj)
for dst in obj.pose.bones.keys():
    src = mirror_map[dst]
    expected = X @ before[5][src] @ rests[src].inverted() @ X @ rests[dst]
    tolerance = 5e-3 if dst[:-1] in ('Leg', 'Knee', 'Foot') else 1e-4
    assert error(after[5][dst], expected) < tolerance, ('active frame', dst, error(after[5][dst], expected))
    assert error(after[1][dst], before[1][dst]) < 1e-5, ('other frame', dst)

# Selected Bones Only mirrors Trans's own motion in place: forward travel stays.
obj = build()
action = obj.animation_data.action
before = worlds(obj)
untouched = {path: k for path, k in keys(action).items() if '"Trans"' not in path[0]}
assert mirror.apply_mirror_to_action(bpy.context, obj, action, 'Y', selected_bones_only=True,
                                     selected_bone_names={'Trans'})
for frame in FRAMES:
    bpy.context.scene.frame_set(frame)
    expected = X @ before[frame]['Trans'] @ obj.data.bones['Trans'].matrix_local.inverted() @ X @ (
        obj.data.bones['Trans'].matrix_local)
    assert error(obj.pose.bones['Trans'].matrix, expected) < 1e-4, ('selected', frame)
assert {path: k for path, k in keys(action).items() if '"Trans"' not in path[0]} == untouched
print('MIRROR TRANS IK TEST PASSED')
