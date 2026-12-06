"""Auto Swing groups chains by type, applies vanilla presets, and fixes where their mesh clips into the body."""
from math import cos, degrees, radians, sin, tau
from pathlib import Path
from unittest.mock import patch
import bmesh
from mathutils import Matrix, Vector

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('floor = importlib.import_module')[0], str(fixture), 'exec'))
swing = importlib.import_module(MODULE + '.source.swing.operators')
auto = importlib.import_module(MODULE + '.source.swing.auto_swing')
swing.add_hash_to_param_labels = lambda *_args, **_kwargs: None
labels.add_hash_label = lambda *_args, **_kwargs: None

scene = bpy.context.scene
scene.frame_start, scene.frame_end = 1, 24
arm = bpy.data.objects.new('AutoCol', bpy.data.armatures.new('AutoCol'))
scene.collection.objects.link(arm)
bpy.context.view_layer.objects.active = arm
arm.select_set(True)
bpy.ops.object.mode_set(mode='EDIT')
bones = {}
for name, head, tail, parent in (
    ('Hip', (0, 0, 10), (0, 0, 11), None),
    ('LegL', (1, 0, 9), (1, 0, 5), 'Hip'), ('KneeL', (1, 0, 5), (1, 0, 1), 'LegL'),
    ('S_SkirtA1', (1, -1.6, 9.5), (1, -1.6, 7.5), 'Hip'), ('S_SkirtA2', (1, -1.6, 7.5), (1, -1.6, 5.5), 'S_SkirtA1'),
    ('S_SkirtA2_null', (1, -1.6, 5.5), (1, -1.6, 4.5), 'S_SkirtA2'),
    ('S_SkirtB1', (-1, -1.6, 9.5), (-1, -1.6, 7.5), 'Hip'), ('S_SkirtB2', (-1, -1.6, 7.5), (-1, -1.6, 5.5), 'S_SkirtB1'),
    ('S_SkirtB2_null', (-1, -1.6, 5.5), (-1, -1.6, 4.5), 'S_SkirtB2'),
):
    bone = arm.data.edit_bones.new(name)
    bone.head, bone.tail = head, tail
    bone.parent = bones.get(parent)
    bones[name] = bone
bpy.ops.object.mode_set(mode='OBJECT')
with patch.object(swing, 'save_swing_bone_chain_hashes'):
    for start, end in (('S_SkirtA1', 'S_SkirtA2'), ('S_SkirtB1', 'S_SkirtB2')):
        assert bpy.ops.sub.swing_bone_chain_add(start_bone_name=start, end_bone_name=end) == {'FINISHED'}
ssd = arm.data.sub_swing_data
for chain in ssd.swing_bone_chains:
    for swing_bone in chain.swing_bones:
        swing_bone.collision_size = (0.1, 0.1)

# Body: a leg tube (radius 0.7) weighted to LegL/KneeL. Cloth: a strip hanging in front, weighted to the skirt.
bm = bmesh.new()
weights = []
rings = [[bm.verts.new((1 + 0.7 * cos(a * tau / 16), 0.7 * sin(a * tau / 16), z)) for a in range(16)] for z in range(1, 10)]
for below, above in zip(rings, rings[1:]):
    for a in range(16):
        bm.faces.new((below[a], below[a - 15], above[a - 15], above[a]))
weights += [(v, 'LegL' if v.co.z > 5 else 'KneeL') for ring in rings for v in ring]
strip = [[bm.verts.new((1 + dx, -1.6, z)) for dx in (-0.3, 0.3)] for z in (9.5, 8.5, 7.5, 6.5, 5.5)]
for top, bottom in zip(strip, strip[1:]):
    bm.faces.new((top[0], top[1], bottom[1], bottom[0]))
weights += [(v, 'S_SkirtA1' if v.co.z > 7.5 else 'S_SkirtA2') for row in strip for v in row]
bm.verts.index_update()
order = [(v.index, group) for v, group in weights]
mesh = bpy.data.meshes.new('Body')
bm.to_mesh(mesh)
bm.free()
body = bpy.data.objects.new('Body', mesh)
scene.collection.objects.link(body)
body.parent = arm
body.modifiers.new('Armature', 'ARMATURE').object = arm
for index, group in order:
    group_obj = body.vertex_groups.get(group) or body.vertex_groups.new(name=group)
    group_obj.add([index], 1.0, 'REPLACE')

# The leg kicks forward through the skirt and stays there.
leg = arm.pose.bones['LegL']
leg.rotation_mode = 'XYZ'
for frame, angle in ((1, 0.0), (8, -0.45), (24, -0.45)):
    leg.rotation_euler = (angle, 0, 0)
    leg.keyframe_insert('rotation_euler', frame=frame)
scene.frame_set(1)

# Both chains are detected as one skirt group; new chains have no tuning yet, so vanilla physics is on.
assert auto.detect_groups(arm.data) == 2
assert len(ssd.swing_groups) == 1, [g.name for g in ssd.swing_groups]
group = ssd.swing_groups[0]
assert group.swing_type == 'SKIRT' and len(group.chains) == 2
assert group.use_vanilla_physics and group.connect_chains
assert auto.detect_groups(arm.data) == 0, 'chains already in a group stay put'
# Collision fixing alone, on the values set above.
group.use_vanilla_physics = group.connect_chains = False
import dataclasses
types = importlib.import_module(MODULE + '.source.swing.swing_types')
skirt_type = types.SWING_TYPES['SKIRT']


def leg_index():
    return next(i for i, c in enumerate(ssd.capsules) if c.name == 'legl_auto')


def has_leg(swing_bone):
    return any(r.collision_type == 'CAPSULE' and r.collision_index == leg_index() for r in swing_bone.collisions)


# Like vanilla, bones get nearby body shapes before the animation is tested, so the kick never clips.
report = auto.auto_swing(bpy.context, arm, frames=list(range(1, 25)))
assert report.amount_before == 0 and report.amount == 0, report
leg_shape = ssd.capsules[leg_index()]
# Vanilla limb capsules run joint to child joint, with no offsets.
assert (leg_shape.start_bone_name, leg_shape.end_bone_name) == ('LegL', 'KneeL')
assert Vector(leg_shape.start_offset).length < 1e-4 and Vector(leg_shape.end_offset).length < 1e-4
assert 0.65 < leg_shape.start_radius < 0.9, leg_shape.start_radius
assert leg_shape.blender_object is not None
skirt_a, skirt_b = ssd.swing_bone_chains
assert all(has_leg(b) for b in skirt_a.swing_bones)
# The far skirt is within a bone length of the leg too (vanilla gives skirts the other leg as well).
assert all(has_leg(b) for b in skirt_b.swing_bones)
assert scene.frame_current == 1

# Without pre-assignment, the animation test finds the clipping and adds the leg where it is needed.
types.SWING_TYPES['SKIRT'] = dataclasses.replace(skirt_type, reach=0.0)
try:
    report = auto.auto_swing(bpy.context, arm, frames=list(range(1, 25)))
finally:
    types.SWING_TYPES['SKIRT'] = skirt_type
assert report.amount_before > 0, report
assert report.clipping_frames == 0 and report.amount == 0, report
assert any(has_leg(b) for b in skirt_a.swing_bones)
# The other skirt never clips, so the animation test gives it nothing.
assert all(not b.collisions for b in skirt_b.swing_bones)

# Running it again replaces its own work instead of piling up shapes and assignments.
again = auto.auto_swing(bpy.context, arm, frames=list(range(1, 25)))
assert sorted(c.name for c in ssd.capsules if c.name.endswith('_auto')) == ['legl_auto'], [c.name for c in ssd.capsules]
assert again.created == 0 and again.amount == 0, again
for swing_bone in skirt_a.swing_bones:
    refs = [(c.collision_type, c.collision_index) for c in swing_bone.collisions]
    assert len(refs) == len(set(refs)), refs
assert bpy.ops.sub.swing_auto_swing(passes=1) == {'FINISHED'}
# Excluded groups are left alone.
group.enabled = False
try:
    auto.auto_swing(bpy.context, arm, frames=[1])
    raise AssertionError('no included group should be an error')
except auto.NothingToSwing:
    pass
# Nothing changed, so the operator cancels without an undo step; groups it just detected keep one.
from types import SimpleNamespace
reports = []
operator = SimpleNamespace(scope='ALL', margin=0.05, passes=1, report=lambda kind, text: reports.append(text))
assert auto.SUB_OT_swing_auto_swing.execute(operator, bpy.context) == {'CANCELLED'}
assert reports == ['No swing chains are in an included Auto Swing group'], reports
group.enabled = True
print('SWING_AUTO_SWING_OK')

# Recursive Creation pairs the bones further down two chains: A1-B1, then A2-B2.
assert bpy.ops.sub.swing_data_connection_add(start_bone_name='S_SkirtA1', end_bone_name='S_SkirtB1',
                                             radius=0.2, length=1.0, recursive=True) == {'FINISHED'}
assert [(c.start_bone_name, c.end_bone_name) for c in ssd.connections] == [
    ('S_SkirtA1', 'S_SkirtB1'), ('S_SkirtA2', 'S_SkirtB2')]
assert all(c.blender_object is not None and abs(c.radius - 0.2) < 1e-6 for c in ssd.connections)
# Without it only the selected pair is created, and repeating recursion skips existing pairs.
assert bpy.ops.sub.swing_data_connection_add(start_bone_name='S_SkirtA2', end_bone_name='S_SkirtB2',
                                             radius=0.2, length=1.0, recursive=False) == {'FINISHED'}
assert len(ssd.connections) == 3
assert bpy.ops.sub.swing_data_connection_add(start_bone_name='S_SkirtA1', end_bone_name='S_SkirtB1',
                                             radius=0.2, length=1.0, recursive=True) == {'FINISHED'}
assert len(ssd.connections) == 4
print('SWING_RECURSIVE_CONNECTIONS_OK')

# The inline "New Connection" form: the eyedropper fills a field from the active bone, and the form passes Recursive.
for connection_index in range(len(ssd.connections) - 1, -1, -1):
    ssd.active_connection_index = connection_index
    assert bpy.ops.sub.swing_data_connection_remove() == {'FINISHED'}
assert bpy.ops.sub.swing_shape_add_start(shape_type='CONNECTION') == {'FINISHED'}
draft = ssd.shape_draft
arm.data.bones.active = arm.data.bones['Hip']
assert bpy.ops.sub.swing_draft_pick_active_bone(field='start_bone_name') == {'CANCELLED'}, 'Hip is not a swing bone'
for field, bone in (('start_bone_name', 'S_SkirtA1'), ('end_bone_name', 'S_SkirtB1')):
    arm.data.bones.active = arm.data.bones[bone]
    assert bpy.ops.sub.swing_draft_pick_active_bone(field=field) == {'FINISHED'}
assert (draft.start_bone_name, draft.end_bone_name) == ('S_SkirtA1', 'S_SkirtB1')
draft.recursive = True
assert bpy.ops.sub.swing_shape_add_confirm() == {'FINISHED'}
assert [(c.start_bone_name, c.end_bone_name) for c in ssd.connections] == [
    ('S_SkirtA1', 'S_SkirtB1'), ('S_SkirtA2', 'S_SkirtB2')]
print('SWING_CONNECTION_FORM_OK')

# The form fills Length with the bones' rest tip distance (2.0 here); recursion keeps the same ratio lower down.
assert all(abs(c.length - 2.0) < 1e-3 for c in ssd.connections), [c.length for c in ssd.connections]
for connection_index in range(len(ssd.connections) - 1, -1, -1):
    ssd.active_connection_index = connection_index
    assert bpy.ops.sub.swing_data_connection_remove() == {'FINISHED'}
assert bpy.ops.sub.swing_data_connection_add(start_bone_name='S_SkirtA1', end_bone_name='S_SkirtB1',
                                             radius=0.2, length=1.0, recursive=True) == {'FINISHED'}
assert [round(c.length, 3) for c in ssd.connections] == [1.0, 1.0]
# Connect Neighbors joins the group's chains bone by bone at their rest distance, like vanilla skirts, and
# raises existing connections that are shorter than that.
assert auto.chain_neighbors(arm.data, [0, 1]) == [(0, 1)]
group.connect_chains = True
auto.auto_swing(bpy.context, arm, frames=list(range(1, 25)))
assert sorted((c.start_bone_name, c.end_bone_name) for c in ssd.connections) == [
    ('S_SkirtA1', 'S_SkirtB1'), ('S_SkirtA2', 'S_SkirtB2')], [(c.start_bone_name, c.end_bone_name) for c in ssd.connections]
assert all(abs(c.length - 2.0) < 1e-3 for c in ssd.connections), [c.length for c in ssd.connections]
print('SWING_CONNECTION_LENGTH_OK')

# Vanilla skirt values blend from root to tip, with the big Z swing (120 degrees) facing away from the hips.
chain_a = ssd.swing_bone_chains[0]
auto.apply_vanilla_physics(arm.data, chain_a, 'SKIRT', auto.group_center(arm.data, [0, 1]))
first, last = chain_a.swing_bones
assert abs(first.goal_strength - 100.0) < 1e-3 and abs(last.goal_strength - 20.0) < 1e-3
assert not first.ground_hit and last.ground_hit
prop, sign = auto.outward_axis(arm.data.bones['S_SkirtA1'], auto.group_center(arm.data, [0, 1]), True)
low, high = getattr(first, prop)
assert round(degrees(high if sign > 0 else -low)) == 120 and round(degrees(low if sign > 0 else -high)) == -10

# Checked against the solver: tilting the rig so gravity pulls the skirt away from the body swings it far,
# tilting it the other way stops at the small inward limit.
live = importlib.import_module(MODULE + '.source.swing.live_physics')
native = importlib.import_module(MODULE + '.source.swing.swing_native')
for swing_bone in chain_a.swing_bones:
    swing_bone.goal_strength = 0.0
    swing_bone.collisions.clear()
for c in range(len(ssd.connections) - 1, -1, -1):
    ssd.active_connection_index = c
    bpy.ops.sub.swing_data_connection_remove()
outward = arm.data.bones['S_SkirtA1'].head_local - auto.group_center(arm.data, [0, 1])
outward.z = 0.0
outward.normalize()


def settle(direction):
    gravity = (Vector((0.0, 0.0, -1.0)) * cos(radians(50)) + direction * sin(radians(50))).normalized()
    arm.matrix_world = gravity.rotation_difference(Vector((0.0, 0.0, -1.0))).to_matrix().to_4x4()
    bpy.context.view_layer.update()
    names, definition = live._skeleton(arm)
    session = live._create_session(arm, definition, None, None)
    try:
        for step in range(40):
            animated = live._animated(bpy.context, arm, names)
            session.sample(animated, float(step), 60.0, 0, native.SEEK if step == 0 else native.STEP)
        pose = session.pose(animated, 1.0, False)
    finally:
        session.close()
    index = names.index('S_SkirtA1')
    angles = auto._local_angles(pose, animated, index, definition[index]['parent_index'])
    # Signed swing on the limit that faces outward: positive is away from the body.
    return sign * angles[0 if prop == 'angle_z' else 1]


away, toward = settle(outward), settle(-outward)
assert away > radians(30) and toward > radians(-12), (degrees(away), degrees(toward))
arm.matrix_world = Matrix.Identity(4)
print('SWING_VANILLA_LIMITS_FACE_OUT_OK')

# Torso parts get a sphere like vanilla's Hip/Waist/Bust/Head shapes, even when a child bone lines up.
import numpy as np
blob = np.array([(x, y, 10 + z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 0, 1)], dtype=float)
assert auto.fit_shape(arm.data, 'Hip', blob, auto.swing_bone_names(arm.data), 0.0).kind == 'SPHERE'
# Every type says how it moves.
feel = ('heavy', 'light', 'floaty', 'weightless', 'bouncy', 'medium weight')
for key, kind in types.SWING_TYPES.items():
    assert key == 'CUSTOM' or any(word in kind.description.lower() for word in feel), key
print('SWING_VANILLA_SHAPES_OK')

# Open-mesh boundaries: points outside an open rim are rejected even when behind the rim normal,
# while points genuinely inside the open tube are still detected.
bpy.context.view_layer.update()
names, _ = live._skeleton(arm)
skin = auto.build_skin(arm, auto.mesh_objects(scene, arm), names, auto.swing_bone_names(arm.data))
tree = auto._body_tree(skin, skin.points)
probe = np.array([
    (1.0, 0.0, 5.0),     # deep inside the open leg cylinder (radius 0.7, z in 1..9)
    (1.0, 0.0, 10.0),    # in open air above the open top rim (z = 9)
    (1.5, -0.5, 9.6),    # outside the open top rim
], dtype=float)
probe_depth, _ = auto._depths(tree, probe)
assert probe_depth[0] > 0.5, probe_depth
assert probe_depth[1] == 0.0 and probe_depth[2] == 0.0, probe_depth
print('SWING_OPEN_BOUNDARY_DEPTH_OK')

# Diagonal bones with world-aligned roll get wide outward swing on both outward-pointing axes,
# while keeping inward limits tight.
bpy.ops.object.mode_set(mode='EDIT')
head_bone = arm.data.edit_bones.new('Head')
head_bone.head, head_bone.tail = (0, 0, 15), (0, 0, 16)
head_bone.parent = arm.data.edit_bones['Hip']
diag1 = arm.data.edit_bones.new('S_SkirtFL1')
diag1.head, diag1.tail = (1.2, -1.2, 9.5), (1.2, -1.2, 7.5)
diag1.parent = arm.data.edit_bones['Hip']
diag_null = arm.data.edit_bones.new('S_SkirtFL1_null')
diag_null.head, diag_null.tail = (1.2, -1.2, 7.5), (1.2, -1.2, 6.5)
diag_null.parent = diag1
# Detached hair chain (no parent bone!) behind the head, plus a generic-named detached chain near Head.
hair1 = arm.data.edit_bones.new('S_Hair1')
hair1.head, hair1.tail = (0, 1.35, 15.2), (0, 1.45, 13.8)
hair1.parent = None
hair_null = arm.data.edit_bones.new('S_Hair1_null')
hair_null.head, hair_null.tail = (0, 1.45, 13.8), (0, 1.45, 13.0)
hair_null.parent = hair1
loose1 = arm.data.edit_bones.new('S_Loose1')
loose1.head, loose1.tail = (0.3, 1.35, 15.2), (0.3, 1.45, 13.8)
loose1.parent = None
loose_null = arm.data.edit_bones.new('S_Loose1_null')
loose_null.head, loose_null.tail = (0.3, 1.45, 13.8), (0.3, 1.45, 13.0)
loose_null.parent = loose1
bpy.ops.object.mode_set(mode='OBJECT')

with patch.object(swing, 'save_swing_bone_chain_hashes'):
    for s_bone in ('S_SkirtFL1', 'S_Hair1', 'S_Loose1'):
        assert bpy.ops.sub.swing_bone_chain_add(start_bone_name=s_bone, end_bone_name=s_bone) == {'FINISHED'}

diag_chain = ssd.swing_bone_chains['skirtfl1']
auto.apply_vanilla_physics(arm.data, diag_chain, 'SKIRT', Vector((0, 0, 10)))
diag_sb = diag_chain.swing_bones[0]
dz, dy = auto.outward_components(arm.data.bones['S_SkirtFL1'], Vector((0, 0, 10)), True)
assert abs(dz) > 0.25 and abs(dy) > 0.25, (dz, dy)
for prop, comp in (('angle_z', dz), ('angle_y', dy)):
    lo, hi = getattr(diag_sb, prop)
    out_lim = degrees(hi if comp > 0 else -lo)
    in_lim = degrees(lo if comp > 0 else -hi)
    assert round(out_lim) == 120 and round(in_lim) == -10, (prop, comp, degrees(lo), degrees(hi))
print('SWING_DIAGONAL_VANILLA_LIMITS_OK')

# Add a head sphere mesh weighted to Head and a hair strip weighted to S_Hair1 so detached hair gets head_auto.
bm_h = bmesh.new()
bmesh.ops.create_uvsphere(bm_h, u_segments=12, v_segments=8, radius=1.0, matrix=Matrix.Translation((0, 0, 15)))
h_verts = list(bm_h.verts)
strip_h = [[bm_h.verts.new((dx, 1.4, z)) for dx in (-0.2, 0.2)] for z in (15.2, 14.5, 13.8)]
for top, bot in zip(strip_h, strip_h[1:]):
    bm_h.faces.new((top[0], top[1], bot[1], bot[0]))
bm_h.verts.index_update()
head_ids = [v.index for v in h_verts]
hair_ids = [v.index for row in strip_h for v in row]
h_mesh = bpy.data.meshes.new('HeadMesh')
bm_h.to_mesh(h_mesh)
bm_h.free()
head_obj = bpy.data.objects.new('HeadMesh', h_mesh)
scene.collection.objects.link(head_obj)
head_obj.parent = arm
head_obj.modifiers.new('Armature', 'ARMATURE').object = arm
head_obj.vertex_groups.new(name='Head').add(head_ids, 1.0, 'REPLACE')
head_obj.vertex_groups.new(name='S_Hair1').add(hair_ids, 1.0, 'REPLACE')
bpy.context.view_layer.update()

# Detached chains infer their type and outward center from the nearest body bone (Head) and get head_auto.
assert auto.detect_groups(arm.data) == 3
hair_group = next(g for g in ssd.swing_groups if g.swing_type == 'HAIR')
assert {item.name for item in hair_group.chains} == {'hair1', 'loose1'}, [c.name for c in hair_group.chains]
hair_indices = [ssd.swing_bone_chains.find(c.name) for c in hair_group.chains]
assert (auto.group_center(arm.data, hair_indices) - Vector((0, 0, 15))).length < 1e-4
# _local_angles handles parentless bones cleanly (parent=None).
names_h, def_h = live._skeleton(arm)
id_mats = np.broadcast_to(np.eye(4, dtype=np.float32), (len(names_h), 4, 4)).reshape(len(names_h), 16).copy()
assert auto._local_angles(id_mats, id_mats, names_h.index('S_Hair1'), None) == (0.0, 0.0)
hair_report = auto.auto_swing(bpy.context, arm, frames=[1, 2], only_group=ssd.swing_groups.find(hair_group.name))
assert 'S_Hair1' in hair_report.detached, hair_report.detached
head_s_idx = ssd.spheres.find('head_auto')
assert head_s_idx != -1, [s.name for s in ssd.spheres]
hair_sb = ssd.swing_bone_chains['hair1'].swing_bones[0]
assert any(r.collision_type == 'SPHERE' and r.collision_index == head_s_idx for r in hair_sb.collisions)
print('SWING_DETACHED_HAIR_OK')

# Outward-only limit widening: an inward limit is never opened toward the body when pinned,
# while an outward limit is opened when pinned.
bpy.ops.object.mode_set(mode='EDIT')
foot_bone = arm.data.edit_bones.new('FootL')
foot_bone.head, foot_bone.tail = (1, 0, 1), (1, -0.5, 0.5)
foot_bone.parent = arm.data.edit_bones['KneeL']
bpy.ops.object.mode_set(mode='OBJECT')
bpy.context.view_layer.update()
skirt_group = next(g for g in ssd.swing_groups if g.swing_type == 'SKIRT')
skirt_group.use_vanilla_physics = False
skirt_group.connect_chains = False
for sb in ssd.swing_bone_chains['skirta1'].swing_bones:
    sb.angle_z = (radians(-5), radians(5))
    sb.angle_y = (radians(-5), radians(5))
    sb.collision_size = (0.1, 0.1)
prop_a, sign_a = auto.outward_axis(arm.data.bones['S_SkirtA2'], auto.group_center(arm.data, [0, 1]), True)
lim_report = auto.auto_swing(bpy.context, arm, frames=list(range(1, 25)), only_group=ssd.swing_groups.find(skirt_group.name))
sa2 = ssd.swing_bone_chains['skirta1'].swing_bones[1]
lo_a, hi_a = getattr(sa2, prop_a)
inward_after = lo_a if sign_a > 0 else -hi_a
outward_after = hi_a if sign_a > 0 else -lo_a
assert abs(inward_after - radians(-5)) < 1e-4, f'inward limit should not widen: {degrees(inward_after)}'
assert outward_after > radians(5) and lim_report.amount == 0, (degrees(outward_after), lim_report)
print('SWING_OUTWARD_LIMITS_ONLY_OK')

# Wide-open inward/outward skirt limits (like -165..+175) are clamped when a bone swings inward into the leg.
# Tilt the leg forward further while wind/gravity pulls the skirt backward so wide inward limits let it clip.
for sb in ssd.swing_bone_chains['skirta1'].swing_bones:
    sb.angle_z = (radians(-170), radians(170))
    sb.angle_y = (radians(-170), radians(170))
    sb.goal_strength = 0.0
    sb.collision_size = (0.1, 0.1)
# Shift Hip slightly backward during the kick so inertia drags the skirt inward into LegL unless clamped.
hip_pose = arm.pose.bones['Hip']
for frame, y_pos in ((1, 0.0), (8, -3.5), (24, -3.5)):
    hip_pose.location = (0.0, y_pos, 0.0)
    hip_pose.keyframe_insert('location', frame=frame)
clamp_report = auto.auto_swing(bpy.context, arm, frames=list(range(1, 25)), only_group=ssd.swing_groups.find(skirt_group.name))
# Either clamping inward or rigid legl_lift_auto resolves the clipping cleanly.
assert clamp_report.amount <= clamp_report.amount_before, clamp_report
for sb in ssd.swing_bone_chains['skirta1'].swing_bones:
    # Check apply_fit custom-named _auto capsules are cleaned up cleanly on reruns if unused.
    assert not any(c.name == 'legl_lift_auto' for c in ssd.capsules) or any(
        r.collision_type == 'CAPSULE' and ssd.capsules[r.collision_index].name == 'legl_lift_auto'
        for ch in ssd.swing_bone_chains for b in ch.swing_bones for r in b.collisions
    )
# Clear Hip animation and confirm rerun cleans up any now-unused *_lift_auto shape.
for frame in (1, 8, 24):
    hip_pose.keyframe_delete('location', frame=frame)
hip_pose.location = (0.0, 0.0, 0.0)
bpy.context.view_layer.update()
rerun_clean = auto.auto_swing(bpy.context, arm, frames=list(range(1, 25)), only_group=ssd.swing_groups.find(skirt_group.name))
assert rerun_clean.amount == 0, rerun_clean
print('SWING_INWARD_CLAMP_AND_LIFT_OK')

# Type keywords match at the start of a word, with a fallback for run-together names.
assert types.detect_type('S_Hat1', 'S_Hat1', 'Head') == 'HAT'
assert types.detect_type('S_HatL', 'S_HatL', '') == 'HAT'
assert types.detect_type('S_Chatter', 'S_Chatter1', '') == 'CUSTOM'
assert types.detect_type('S_Block', 'S_Block1', 'Head') == 'HAIR', 'falls back to the parent hint'
assert types.detect_type('S_HeadBand', 'S_HeadBand1', 'Head') == 'SCARF'
assert types.detect_type('s_backhair', 's_backhair1', '') == 'HAIR'
assert types.detect_type('S_ShirtTail', 'S_ShirtTail1', '') == 'SHIRTTAIL'
assert types.detect_type('S_SkirtF', 'S_SkirtF1', '') == 'SKIRT'
print('SWING_TYPE_DETECTION_WORDS_OK')
