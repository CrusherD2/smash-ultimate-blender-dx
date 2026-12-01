"""Model export leaves the scene as it found it and never writes a mismatched mesh set.

python tests/run_blender_test.py tests/test_model_export_state_blender.py
"""
from pathlib import Path
import importlib
import tempfile

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

export_model = importlib.import_module(MODULE + '.source.model.export_model')


class Reporter:
    def __init__(self):
        self.lines = []

    def report(self, level, message):
        self.lines.append((sorted(level)[0], message))


def build_model():
    bpy.ops.object.armature_add()
    armature = bpy.context.object
    meshes = []
    for name in ('BodyShape', 'HiddenShape'):
        bpy.ops.mesh.primitive_cube_add()
        mesh = bpy.context.object
        mesh.name = name
        mesh.parent = armature
        mesh.data.uv_layers[0].name = 'map1'
        mesh.vertex_groups.new(name='Bone').add(range(len(mesh.data.vertices)), 1.0, 'REPLACE')
        mesh.modifiers.new('Armature', 'ARMATURE').object = armature
        material = bpy.data.materials.new(name + 'Mat')
        material.use_nodes = True
        mesh.data.materials.append(material)
        bpy.context.view_layer.objects.active = mesh
        bpy.ops.sub.convert_blender_material_no_textures()
        meshes.append(mesh)
    bpy.context.scene.sub_scene_properties.model_export_arma = armature
    return armature, meshes


def export(folder, operator, **overrides):
    options = dict(include_numdlb=True, include_numshb=True, include_numshexb=True, include_nusktb=False,
                   include_numatb=True, include_nuhlpb=False, include_nutexb=False,
                   linked_nusktb_settings='NO_LINK', optimize_mesh_weights='DISABLED', armature_position='REST',
                   apply_modifiers='APPLY_MODIFIERS', split_shape_keys='IGNORE_SHAPE_KEYS',
                   ignore_underscore_meshes='NONE')
    options.update(overrides)
    export_model.export_model(operator, bpy.context, str(folder), **options)


def scene_state(armature, meshes):
    return {
        'pose_position': armature.data.pose_position,
        'hidden': [(mesh.hide_viewport, mesh.hide_render, mesh.hide_get()) for mesh in meshes],
        'selected': sorted(obj.name for obj in bpy.context.selected_objects),
        'active': bpy.context.view_layer.objects.active.name,
    }


armature, meshes = build_model()
body, hidden = meshes


def arrange():
    """The user's scene: posed, one mesh hidden, the body selected and active."""
    armature.data.pose_position = 'POSE'
    hidden.hide_viewport = True
    hidden.hide_render = True
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    body.select_set(True)
    bpy.context.view_layer.objects.active = body
    return scene_state(armature, meshes)


with tempfile.TemporaryDirectory() as folder:
    folder = Path(folder)

    # 1. A successful export writes the mesh set and restores everything.
    expected = arrange()
    operator = Reporter()
    export(folder, operator)
    for name in ('model.numshb', 'model.numdlb', 'model.numatb', 'model.numshexb'):
        assert (folder / name).is_file(), (name, operator.lines)
    assert scene_state(armature, meshes) == expected, ('after success', expected, scene_state(armature, meshes))
    assert not [p.name for p in folder.iterdir() if p.name.startswith('.')], list(folder.iterdir())

    # 2. An exception escaping the export still restores the scene.
    expected = arrange()
    original = export_model.get_processed_meshes
    export_model.get_processed_meshes = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom'))
    try:
        export(folder, Reporter())
        raise AssertionError('expected the export to raise')
    except RuntimeError as error:
        assert str(error) == 'boom', error
    finally:
        export_model.get_processed_meshes = original
    assert scene_state(armature, meshes) == expected, ('after failure', expected, scene_state(armature, meshes))

    # 3. If one file of the mesh set can't be built, the previous set is kept whole.
    before = {name: (folder / name).read_bytes() for name in ('model.numshb', 'model.numdlb', 'model.numatb', 'model.numshexb')}
    original = export_model.make_ssbh_modl_data
    export_model.make_ssbh_modl_data = lambda *a, **k: (_ for _ in ()).throw(ValueError('no modl'))
    operator = Reporter()
    body.data.vertices[0].co.x += 5  # so a written .numshb would differ
    try:
        export(folder, operator)
    finally:
        export_model.make_ssbh_modl_data = original
    after = {name: (folder / name).read_bytes() for name in before}
    assert after == before, 'a partial mesh set was written'
    assert any(level == 'ERROR' and 'kept' in message.lower() for level, message in operator.lines), operator.lines
    assert not [p.name for p in folder.iterdir() if p.name.startswith('.')], list(folder.iterdir())

    # 4. If saving one file fails, none of the set is replaced either.
    original_save = export_model._save_file
    def failing_save(save, path):
        if 'model.numatb' in Path(path).name:
            raise OSError('disk full')
        return original_save(save, path)
    export_model._save_file = failing_save
    operator = Reporter()
    try:
        export(folder, operator)
    finally:
        export_model._save_file = original_save
    assert {name: (folder / name).read_bytes() for name in before} == before, 'a partial mesh set was saved'
    assert not [p.name for p in folder.iterdir() if p.name.startswith('.')], list(folder.iterdir())

    # 5. Meshes that share a name keep their numshb order as subindices, run after run.
    ssbh = export_model.ssbh_data_py
    group = []
    for order in range(5):
        bpy.ops.mesh.primitive_plane_add()
        mesh = bpy.context.object
        mesh.name = 'PartShape'  # PartShape.001, .002, ...: one group once the suffix is trimmed
        mesh.parent = armature
        mesh.data.uv_layers[0].name = 'map1'
        mesh.vertex_groups.new(name='Bone').add(range(len(mesh.data.vertices)), 1.0, 'REPLACE')
        material = bpy.data.materials.new(f'Part{order}Mat')
        material.use_nodes = True
        mesh.data.materials.append(material)
        bpy.context.view_layer.objects.active = mesh
        bpy.ops.sub.convert_blender_material_no_textures()
        mesh['numshb order'] = 100 - order  # the reverse of creation order
        group.append(mesh)
    # Each mesh has its own material, so the .numdlb shows which mesh got which subindex.
    expected = [mesh.data.materials[0].name for mesh in sorted(group, key=lambda m: m['numshb order'])]
    for attempt in range(3):
        export(folder, Reporter())
        entries = [e for e in ssbh.modl_data.read_modl(str(folder / 'model.numdlb')).entries
                   if e.mesh_object_name == 'PartShape']
        written = [e.material_label for e in sorted(entries, key=lambda e: e.mesh_object_subindex)]
        assert written == expected, (attempt, written, expected)

print('MODEL EXPORT STATE TEST PASSED')
