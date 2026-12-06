from pathlib import Path

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('floor = importlib.import_module')[0], str(fixture), 'exec'))
# Keep shape and chain names out of the shared ParamLabels fixture.
labels.add_hash_label = lambda *_args, **_kwargs: None
arma = bpy.data.armatures.new('PasteCollisions')
obj = bpy.data.objects.new('PasteCollisions', arma)
bpy.context.scene.collection.objects.link(obj)
bpy.context.view_layer.objects.active = obj
ssd = arma.sub_swing_data
ssd.spheres.add().name = 'Leg'
ssd.spheres.add().name = 'Other'
for name in ('Skirt', 'Hair'):
    chain = ssd.swing_bone_chains.add()
    chain.name = name
    for i in range(3):
        bone = chain.swing_bones.add()
        bone.name = f'{name}{i}'
        ref = bone.collisions.add()
        ref.collision_type, ref.collision_index = 'SPHERE', 1
chain = ssd.swing_bone_chains[0]
source = chain.swing_bones[0]
source.collisions[0].collision_index = 0
assert bpy.ops.sub.swing_bone_copy_collisions() == {'FINISHED'}
chain.active_swing_bone_index = 1
assert not chain.paste_collisions_to_chain
assert bpy.ops.sub.swing_bone_paste_collisions() == {'FINISHED'}
assert chain.swing_bones[1].collisions[0].collision_index == 0
assert chain.swing_bones[2].collisions[0].collision_index == 1
chain.paste_collisions_to_chain = True
assert bpy.ops.sub.swing_bone_paste_collisions() == {'FINISHED'}
for bone in chain.swing_bones:
    assert [(r.collision_type, r.collision_index) for r in bone.collisions] == [('SPHERE', 0)]
for bone in ssd.swing_bone_chains[1].swing_bones:
    assert bone.collisions[0].collision_index == 1
# An empty copied list clears the whole chain, matching single-bone paste.
source.collisions.clear()
chain.active_swing_bone_index = 0
assert bpy.ops.sub.swing_bone_copy_collisions() == {'FINISHED'}
assert bpy.ops.sub.swing_bone_paste_collisions() == {'FINISHED'}
assert all(not bone.collisions for bone in chain.swing_bones)
print('SWING CHAIN COLLISION PASTE PASSED')
