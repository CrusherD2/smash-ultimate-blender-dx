"""Collada (.dae) import in factory background Blender.

python tests/run_blender_test.py --blender <blender.exe> tests/test_collada_import_blender.py
"""
from pathlib import Path
import importlib
import tempfile

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
collada = importlib.import_module(MODULE + '.source.model.collada_import')

import math
import sys
import types

from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
menu = bpy.types.TOPBAR_MT_file_import._dyn_ui_initialize()
handler = bpy.types.FileHandler.bl_rna_get_subclass_py('IMPORT_SCENE_FH_collada')

# Only Blender 5.0+ gets the importer; older versions keep their own.
if bpy.app.version < (5, 0, 0):
    assert not collada.supported() and handler is None
    assert collada.menu_func_import not in menu
    assert not hasattr(bpy.types, 'IMPORT_SCENE_OT_collada')
    addon_utils.disable(MODULE)
    print('collada import test passed (not enabled before Blender 5.0)')
    raise SystemExit(0)

assert collada.supported()
assert handler.bl_import_operator == 'import_scene.collada'
assert collada.menu_func_import in menu


class Recorder:
    """A menu layout that records which operators were drawn."""

    def __init__(self):
        self.drawn = []

    def operator(self, idname, **_kwargs):
        self.drawn.append(idname)
        return types.SimpleNamespace()

    def __getattr__(self, _name):
        # Other add-ons' entries may call menu(), separator(), etc.
        return lambda *_args, **_kwargs: types.SimpleNamespace()


def drawn_import_operators():
    # Blender's own draw loop over every entry added to File > Import.
    menu_self = types.SimpleNamespace(layout=Recorder())
    bpy.types.TOPBAR_MT_file_import.draw(menu_self, bpy.context)
    return menu_self.layout.drawn


# A stand-in for the BrawlBox add-on, enabled after this one. Its single menu
# function draws both its .anim and .dae importers.
brawlbox = types.ModuleType('fake_brawlbox_addon')
sys.modules[brawlbox.__name__] = brawlbox
exec(compile("""
import bpy
class OBJECT_OT_brawlbox_collada_import(bpy.types.Operator):
    bl_idname = 'brawlbox.collada_import'
    bl_label = 'Brawlbox Collada Import'
    def execute(self, context):
        return {'FINISHED'}
class POSE_OT_brawlbox_anim_import(bpy.types.Operator):
    bl_idname = 'brawlbox.anim_import'
    bl_label = 'BrawlBox .Anim Import'
    def execute(self, context):
        return {'FINISHED'}
class OBJECT_FH_brawlbox_collada_import(bpy.types.FileHandler):
    bl_idname = 'OBJECT_FH_brawlbox_collada_import'
    bl_label = 'BrawlBox Model (.dae)'
    bl_import_operator = 'brawlbox.collada_import'
    bl_file_extensions = '.dae'
    @classmethod
    def poll_drop(cls, context):
        return True
def menu_func_import(self, context):
    self.layout.operator(POSE_OT_brawlbox_anim_import.bl_idname, text='Brawlbox Animation (.anim)')
    self.layout.operator(OBJECT_OT_brawlbox_collada_import.bl_idname, text='Brawlbox Model (.dae)')
classes = (OBJECT_OT_brawlbox_collada_import, POSE_OT_brawlbox_anim_import, OBJECT_FH_brawlbox_collada_import)
def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.TOPBAR_MT_file_import.append(menu_func_import)
def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_func_import)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
""", 'fake_brawlbox_addon', 'exec'), brawlbox.__dict__)
brawlbox.register()

# BrawlBox's .dae importer works differently from this one, so both stay
# available: in File > Import and as drop handlers.
drawn = drawn_import_operators()
assert {'brawlbox.anim_import', 'brawlbox.collada_import', 'import_scene.collada'} <= set(drawn), drawn
assert brawlbox.OBJECT_FH_brawlbox_collada_import.poll_drop(bpy.context) is True
brawlbox.unregister()
assert 'brawlbox.collada_import' not in drawn_import_operators()


def clear():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    for material in list(bpy.data.materials):
        bpy.data.materials.remove(material)


def close(a, b, tolerance=1e-4):
    return (Vector(a) - Vector(b)).length < tolerance


# The bundled Battlefield export (IONET, Y up by default, polylist-free triangles).
clear()
assert bpy.ops.import_scene.collada(filepath=str(ROOT / 'source/stage/assets/BF.dae')) == {'FINISHED'}
meshes = [obj for obj in bpy.data.objects if obj.type == 'MESH']
assert len(meshes) == 2
points = [obj.matrix_world @ v.co for obj in meshes for v in obj.data.vertices]
assert len(points) == 3893
low = Vector([min(p[i] for p in points) for i in range(3)])
high = Vector([max(p[i] for p in points) for i in range(3)])
assert close(low, (-86.92, -45.14, -75.69), 0.01) and close(high, (80.32, 116.73, 47.0), 0.01), (low, high)
assert all(len(obj.data.uv_layers) == 2 for obj in meshes)

# A Y-up skinned quad plus triangle. Joints are named by sid, which differs from
# their id and name, and the weights live in a polylist + triangles mix.
DAE = """<?xml version="1.0" encoding="utf-8"?>
<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">
  <asset><unit name="centimeter" meter="0.01"/><up_axis>Y_UP</up_axis></asset>
  <library_images><image id="tex"><init_from>file:///does/not/exist/body_col.png</init_from></image></library_images>
  <library_effects><effect id="fx"><profile_COMMON>
    <newparam sid="surf"><surface type="2D"><init_from>tex</init_from></surface></newparam>
    <newparam sid="samp"><sampler2D><source>surf</source></sampler2D></newparam>
    <technique sid="common"><phong><diffuse><texture texture="samp" texcoord="UV0"/></diffuse>
      <shininess><float>20</float></shininess></phong></technique>
  </profile_COMMON></effect></library_effects>
  <library_materials><material id="mat" name="Body"><instance_effect url="#fx"/></material></library_materials>
  <library_geometries><geometry id="geo" name="BodyShape"><mesh>
    <source id="pos"><float_array id="pos-a" count="15">-1 0 0  1 0 0  1 2 0  -1 2 0  0 3 0</float_array>
      <technique_common><accessor source="#pos-a" count="5" stride="3"/></technique_common></source>
    <source id="nrm"><float_array id="nrm-a" count="3">0 0 1</float_array>
      <technique_common><accessor source="#nrm-a" count="1" stride="3"/></technique_common></source>
    <source id="uv"><float_array id="uv-a" count="10">0 0 1 0 1 1 0 1 0.5 1</float_array>
      <technique_common><accessor source="#uv-a" count="5" stride="2"/></technique_common></source>
    <vertices id="verts"><input semantic="POSITION" source="#pos"/></vertices>
    <polylist material="body" count="1"><input semantic="VERTEX" source="#verts" offset="0"/>
      <input semantic="NORMAL" source="#nrm" offset="1"/><input semantic="TEXCOORD" source="#uv" offset="2" set="0"/>
      <vcount>4</vcount><p>0 0 0 1 0 1 2 0 2 3 0 3</p></polylist>
    <triangles material="body" count="1"><input semantic="VERTEX" source="#verts" offset="0"/>
      <input semantic="NORMAL" source="#nrm" offset="1"/><input semantic="TEXCOORD" source="#uv" offset="2" set="0"/>
      <p>3 0 3 2 0 2 4 0 4</p></triangles>
  </mesh></geometry></library_geometries>
  <library_controllers><controller id="skin"><skin source="#geo">
    <bind_shape_matrix>1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1</bind_shape_matrix>
    <source id="joints"><Name_array id="joints-a" count="2">j_root j_top</Name_array>
      <technique_common><accessor source="#joints-a" count="2" stride="1"/></technique_common></source>
    <source id="binds"><float_array id="binds-a" count="32">1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1  1 0 0 0 0 1 0 -2 0 0 1 0 0 0 0 1</float_array>
      <technique_common><accessor source="#binds-a" count="2" stride="16"/></technique_common></source>
    <source id="weights"><float_array id="weights-a" count="1">1</float_array>
      <technique_common><accessor source="#weights-a" count="1" stride="1"/></technique_common></source>
    <joints><input semantic="JOINT" source="#joints"/><input semantic="INV_BIND_MATRIX" source="#binds"/></joints>
    <vertex_weights count="5"><input semantic="JOINT" source="#joints" offset="0"/>
      <input semantic="WEIGHT" source="#weights" offset="1"/>
      <vcount>1 1 1 1 1</vcount><v>0 0 0 0 1 0 1 0 1 0</v></vertex_weights>
  </skin></controller></library_controllers>
  <library_visual_scenes><visual_scene id="scene">
    <node id="Rig" name="Rig">
      <node id="Rig_Root" sid="j_root" name="Root" type="JOINT">
        <node id="Rig_Top" sid="j_top" name="Top" type="JOINT"><translate>0 2 0</translate></node>
      </node>
    </node>
    <node id="BodyNode" name="Body">
      <instance_controller url="#skin"><skeleton>#Rig_Root</skeleton>
        <bind_material><technique_common><instance_material symbol="body" target="#mat"/></technique_common></bind_material>
      </instance_controller>
    </node>
  </visual_scene></library_visual_scenes>
  <scene><instance_visual_scene url="#scene"/></scene>
</COLLADA>
"""

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / 'skinned.dae'
    path.write_text(DAE, encoding='utf-8')
    # The <image> points nowhere; the importer should find the file next to the .dae.
    image = bpy.data.images.new('body_col', 4, 4)
    image.filepath_raw = str(Path(folder) / 'body_col.png')
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)

    for orientation in ('CHILD', 'JOINT'):
        clear()
        assert bpy.ops.import_scene.collada(filepath=str(path), bone_orientation=orientation) == {'FINISHED'}
        armature = bpy.data.objects['Rig']
        body = bpy.data.objects['Body']
        assert armature.type == 'ARMATURE' and body.parent == armature
        assert [bone.name for bone in armature.data.bones] == ['Root', 'Top']
        assert armature.data.bones['Top'].parent.name == 'Root'
        # Y up becomes Z up.
        assert close(armature.data.bones['Root'].head_local, (0, 0, 0))
        assert close(armature.data.bones['Top'].head_local, (0, 0, 2))
        mesh = body.data
        assert len(mesh.vertices) == 5 and len(mesh.polygons) == 2
        assert sorted(len(p.vertices) for p in mesh.polygons) == [3, 4], 'polylist quads stay quads'
        assert close(mesh.vertices[2].co, (1, 0, 2)) and close(mesh.vertices[4].co, (0, 0, 3))
        assert mesh.uv_layers.active is not None and len(mesh.uv_layers) == 1
        # Normals turn with the up axis: file +Z faces Blender -Y.
        assert all(close(n.vector, (0, -1, 0)) for n in mesh.corner_normals)
        groups = {group.index: group.name for group in body.vertex_groups}
        assert [groups[v.groups[0].group] for v in mesh.vertices] == ['Root', 'Root', 'Top', 'Top', 'Top']
        assert [m.name for m in mesh.materials] == ['Body']
        textures = [n for n in mesh.materials[0].node_tree.nodes if n.type == 'TEX_IMAGE']
        assert [n.image.name for n in textures] == ['body_col.png']

        # The skin deforms: raising Top lifts only the vertices weighted to it.
        top = armature.pose.bones['Top']
        top.matrix = Matrix.Translation((0, 0, 1)) @ top.matrix
        bpy.context.view_layer.update()
        evaluated = body.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
        assert close(evaluated.vertices[0].co, (-1, 0, 0)) and close(evaluated.vertices[4].co, (0, 0, 4))
        body.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh_clear()

    # Import Units applies the file's centimeters.
    clear()
    assert bpy.ops.import_scene.collada(filepath=str(path), import_units=True) == {'FINISHED'}
    assert close(bpy.data.objects['Rig'].data.bones['Top'].head_local, (0, 0, 0.02))
    assert close(bpy.data.objects['Body'].data.vertices[4].co, (0, 0, 0.03))

    # BrawlBox exports give each mesh node the same id as its geometry.
    brawl = path.with_name('brawl.dae')
    brawl.write_text(DAE.replace('id="geo"', 'id="body"').replace('#geo', '#body')
                     .replace('id="BodyNode"', 'id="body"'), encoding='utf-8')
    clear()
    assert bpy.ops.import_scene.collada(filepath=str(brawl)) == {'FINISHED'}
    assert len(bpy.data.objects['Body'].data.vertices) == 5

    # Stand-in for Blender's removed wm.collada_import, which BrawlBox calls:
    # data stays in file space, the up axis goes on the top-level objects and
    # import_units sets the scene's unit instead of scaling.
    clear()
    assert bpy.ops.wm.collada_import(filepath=str(brawl), find_chains=False, import_units=True) == {'FINISHED'}
    armature = bpy.data.objects['Rig']
    assert close(armature.matrix_world.to_euler(), (math.pi / 2, 0, 0))
    assert close(armature.data.bones['Top'].head_local, (0, 2, 0))
    assert bpy.data.objects['Body'].parent == armature
    assert close(bpy.data.objects['Body'].data.vertices[4].co, (0, 3, 0))
    assert set(bpy.context.selected_objects) == {armature, bpy.data.objects['Body']}
    assert abs(bpy.context.scene.unit_settings.scale_length - 0.01) < 1e-6
    bpy.context.scene.unit_settings.scale_length = 1.0

addon_utils.disable(MODULE)
assert 'import_scene.collada' not in drawn_import_operators()
assert not hasattr(bpy.types, 'WM_OT_collada_import')
print('collada import test passed')
