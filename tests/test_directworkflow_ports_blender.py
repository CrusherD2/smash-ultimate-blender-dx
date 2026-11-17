"""Exercise camera roundtrip, swing index remapping, and file-based VIS ports."""

import math
from pathlib import Path
from types import SimpleNamespace

fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

api = importlib.import_module(MODULE + '.dependencies.ssbh_data_py').anim_data
importer = importlib.import_module(MODULE + '.source.anim.import_anim')
exporter = importlib.import_module(MODULE + '.source.anim.export_anim')
swing = importlib.import_module(MODULE + '.source.swing.operators')
vis = importlib.import_module(MODULE + '.source.anim.visibility_port')
labels.add_hash_label = lambda *args, **kwargs: None
reports = []
reporter = SimpleNamespace(report=lambda level, message: reports.append((level, message)))
context = bpy.context
scene = context.scene


def group(animation, kind):
    existing = next((g for g in animation.groups if g.group_type.name == kind), None)
    if existing is not None:
        return existing
    new_group = api.GroupData(getattr(api.GroupType, kind))
    animation.groups.append(new_group)
    return new_group


def track(animation, kind, name, track_name, values):
    container = group(animation, kind)
    node = next((n for n in container.nodes if n.name == name), None)
    if node is None:
        node = api.NodeData(name)
        container.nodes.append(node)
    value = api.TrackData(track_name)
    value.values = values
    node.tracks.append(value)
    return value


def transform(x):
    return api.Transform([1.0, 1.0, 1.0], [0.0, 0.0, 0.0, 1.0], [float(x), 0.0, 0.0])


def named_tracks(animation, kind):
    return {node.name: {t.name: list(t.values) for t in node.tracks} for node in group(animation, kind).nodes}


def check_camera(root):
    camera_data = bpy.data.cameras.new('Imported Camera')
    camera = bpy.data.objects.new('Imported Camera', camera_data)
    context.collection.objects.link(camera)
    other = context.object
    assert other != camera

    animation = api.AnimData()
    animation.final_frame_index = 3.0
    track(animation, 'Transform', 'Camera Root', 'Transform', [transform(99)])
    track(animation, 'Transform', 'gya_camera', 'Transform', [transform(4)])
    track(animation, 'Camera', 'Other Camera', 'FieldOfView', [1.0])
    track(animation, 'Camera', 'gya_cameraShape', 'FieldOfView', [0.7])
    track(animation, 'Camera', 'gya_cameraShape', 'NearClip', [0.1])
    track(animation, 'Camera', 'gya_cameraShape', 'FarClip', [1000.0])
    path = str(root / 'camera_in.nuanmb')
    animation.save(path)
    camera_data.lens = 30
    camera_data.keyframe_insert(data_path='lens', frame=10)
    previous = camera_data.animation_data.action
    assert importer.import_animation_file(context, reporter, camera, path, True, True, True, 10)
    scene.frame_set(13)
    assert context.object == camera
    assert math.isclose(camera.location.x, 4.0, abs_tol=1e-5)
    assert math.isclose(camera_data.angle_y, 0.7, abs_tol=1e-5)
    assert camera_data.animation_data.action != previous and previous.use_fake_user
    path = str(root / 'camera_out.nuanmb')
    exporter.export_camera_anim(context, reporter, camera, path, 10, 13)
    exported = api.read_anim(path)
    assert all(math.isclose(v, 0.7, abs_tol=1e-5)
               for v in named_tracks(exported, 'Camera')['gya_cameraShape']['FieldOfView'])
    assert named_tracks(exported, 'Transform')['gya_camera']['Transform'][-1].translation[0] == 4.0

    camera_data.animation_data_clear()
    camera_data.sensor_fit = 'AUTO'
    camera_data.lens = 50.0
    camera_data.sensor_width = 36.0
    for width, height, pixel_y, vertical_sensor_span in (
        (1920, 1080, 1.0, 36.0 * 1080 / 1920),
        (1080, 1920, 1.0, 36.0),
        (1920, 1080, 2.0, 36.0),
    ):
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.render.pixel_aspect_y = pixel_y
        exporter.export_camera_anim(context, reporter, camera, path, 10, 10)
        exported = api.read_anim(path)
        fov = named_tracks(exported, 'Camera')['gya_cameraShape']['FieldOfView'][0]
        assert math.isclose(fov, 2 * math.atan(vertical_sensor_span / 100), abs_tol=1e-5), (width, height, fov)


def armature(name, bone_names):
    obj = bpy.data.objects.new(name, bpy.data.armatures.new(name))
    context.collection.objects.link(obj)
    context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.mode_set(mode='EDIT')
    for index, name in enumerate(bone_names):
        bone = obj.data.edit_bones.new(name)
        bone.head = (index, 0, 0)
        bone.tail = (index, 1, 0)
    bpy.ops.object.mode_set(mode='OBJECT')
    obj.select_set(False)
    return obj


def check_swing():
    source = armature('Source Rig', ['Body', 'Hip', 'Missing'])
    origin = source.data.sub_swing_data
    chain = origin.swing_bone_chains.add()
    chain.name = 'source_chain'
    bone = chain.swing_bones.add()
    bone.name = 'S_Flap'
    for name, bone_name in (('body_shape', 'Body'), ('missing_bone', 'Missing'), ('existing', 'Hip')):
        shape = origin.spheres.add()
        shape.name, shape.bone, shape.radius = name, bone_name, 1.0
        shape.offset = (1.0, 2.0, 3.0)
    for index in (0, 1, 2, 99):
        bone.collisions.add().collision_index = index

    target = armature('Destination Rig', ['body', 'Hip'])
    dest = target.data.sub_swing_data
    dest_chain = dest.swing_bone_chains.add()
    dest_chain.name = 'destination_chain'
    dest_bone = dest_chain.swing_bones.add()
    dest_bone.name = 's_flap'
    existing = dest.spheres.add()
    existing.name, existing.bone, existing.radius = 'existing', 'Hip', 8.0
    dest_bone.collisions.add().collision_index = 0

    assert bpy.ops.sub.swing_transfer_collisions(source_armature=source.name) == {'FINISHED'}
    assert len(dest.spheres) == 2 and dest.spheres[0].radius == 8.0
    transferred = dest.spheres[1]
    assert transferred.bone == 'body' and tuple(transferred.offset) == (1.0, 2.0, 3.0)
    assert transferred.blender_object.parent == target
    assert transferred.blender_object.data.sub_swing_data_linked_mesh.collision_collection_index == 1
    assert [r.collision_index for r in dest_bone.collisions] == [0, 1]
    assert [r.collision_index for r in bone.collisions] == [0, 1, 2, 99]
    added, assignments, skipped = swing.transfer_swing_collisions(context, source, target, 'MATCH_BONES')
    assert (added, assignments, len(skipped)) == (0, 0, 3)

    dest_bone.name = 'S_Different'
    dest_bone.collisions.clear()
    assert bpy.ops.sub.swing_transfer_collisions(
        source_armature=source.name, mode='CHAIN', source_chain=chain.name,
    ) == {'FINISHED'}
    assert [r.collision_index for r in dest_bone.collisions] == [1]

    for kind, (attr, bones, _) in swing._COLLISION_FIELDS.items():
        if kind == 'SPHERE':
            continue
        src_shapes = getattr(origin, attr)
        shape = src_shapes.add()
        shape.name = f'new_{kind.lower()}'
        for field, name in zip(bones, ('Body', 'Hip')):
            setattr(shape, field, name)
        if kind == 'PLANE':
            shape.ny = 1.0

    assert bpy.ops.sub.swing_transfer_collisions(source_armature=source.name, mode='SHAPES') == {'FINISHED'}
    for kind, (attr, _, _) in swing._COLLISION_FIELDS.items():
        if kind == 'SPHERE':
            continue
        shape = getattr(dest, attr)[0]
        assert shape.blender_object.parent == target
        assert shape.blender_object.data.sub_swing_data_linked_mesh.collision_collection_type == kind
    assert [r.collision_index for r in dest_bone.collisions] == [1]


def check_visibility(root):
    source, destination, output = (root / leaf for leaf in ('src', 'dest', 'out'))
    source.mkdir()
    destination.mkdir()
    src = api.AnimData()
    src.final_frame_index = 1.0
    track(src, 'Visibility', 'OldEyes', 'Visibility', [False, True])
    track(src, 'Visibility', 'oldEYES', 'Visibility', [False])
    track(src, 'Visibility', 'Accessory', 'Visibility', [True])
    track(src, 'Visibility', 'Gamemodel', 'Visibility', [True])
    src.save(str(source / 'Walk.nuanmb'))
    src.save(str(source / 'unmatched.nuanmb'))
    dst = api.AnimData()
    dst.final_frame_index = 3.0
    track(dst, 'Visibility', 'NewEyes', 'Visibility', [True])
    track(dst, 'Visibility', 'Keep', 'Visibility', [True])
    track(dst, 'Material', 'TestMaterial', 'CustomFloat0', [0.75])
    track(dst, 'Transform', 'Root', 'Transform', [transform(8)])
    dst_path = destination / 'walk.nuanmb'
    dst.save(str(dst_path))
    dst.save(str(destination / 'untouched.nuanmb'))
    originals = {p: p.read_bytes() for p in (*source.iterdir(), *destination.iterdir())}

    pairing = root / 'pairings.txt'
    kwargs = dict(source_folder=str(source), pairing_file=str(pairing), target_folder=str(destination))
    assert bpy.ops.sub.port_visibility_animation(operation='TEMPLATE', **kwargs) == {'FINISHED'}
    template = pairing.read_text()
    assert 'OldEyes |' in template and 'Accessory |' in template and 'Gamemodel' not in template
    pairing.write_text('oldeyes | neweyes\nAccessory | NewAccessory\n', encoding='utf-8')
    pairs = vis.read_visibility_pairings(pairing)
    changed, skipped, src_unmatched, dst_unmatched = vis.port_visibility_folder(source, destination, pairs)
    assert not changed and 'duration differs' in skipped['walk.nuanmb']
    assert (src_unmatched, dst_unmatched) == (1, 1)
    assert bpy.ops.sub.port_visibility_animation(operation='PREVIEW', adjust_length=True, **kwargs) == {'FINISHED'}
    assert not output.exists()
    assert bpy.ops.sub.port_visibility_animation(
        operation='PORT', adjust_length=True, output_folder=str(output), **kwargs,
    ) == {'FINISHED'}
    assert [p.name for p in output.iterdir()] == ['walk.nuanmb']
    exported = api.read_anim(str(output / 'walk.nuanmb'))
    assert exported.final_frame_index == 3.0
    nodes = named_tracks(exported, 'Visibility')
    assert nodes['NewEyes']['Visibility'] == [False, True, True, True]
    assert all(nodes['NewAccessory']['Visibility']) and all(nodes['Keep']['Visibility'])
    assert named_tracks(exported, 'Material')['TestMaterial']['CustomFloat0'] == [0.75]
    assert named_tracks(exported, 'Transform')['Root']['Transform'][0].translation[0] == 8.0
    assert all(path.read_bytes() == before for path, before in originals.items())
    for folder, error in ((output, FileExistsError), (destination, ValueError)):
        try:
            vis.port_visibility_folder(source, destination, pairs, output=folder, adjust_length=True)
        except error:
            pass
        else:
            raise AssertionError('An existing animation could be overwritten')


with tempfile.TemporaryDirectory() as temp:
    check_camera(Path(temp))
    check_swing()
    check_visibility(Path(temp))
print('DIRECTWORKFLOW PORTS TEST PASSED')
