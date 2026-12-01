"""Check split_duplicate_loop_attributes (upstream #271 merged onto the owned-BMesh path).

blender --background --factory-startup --python-exit-code 1 --python tests/test_split_loop_attributes_blender.py
"""
import importlib
import importlib.util
import math
from pathlib import Path
import sys

import bmesh
import bpy

ROOT = Path(__file__).resolve().parents[2]
MODULE = 'sub_split_loop_test'
spec = importlib.util.spec_from_file_location(MODULE, ROOT / '__init__.py',
                                             submodule_search_locations=[str(ROOT)])
addon = importlib.util.module_from_spec(spec)
sys.modules[MODULE] = addon
spec.loader.exec_module(addon)
export_model = importlib.import_module(MODULE + '.source.model.export_model')

NORMALS = '_smush_blender_custom_normals'


def make_mesh(name, flat_normals, extra_uv=False, extra_color=False):
    bpy.ops.mesh.primitive_cube_add()
    obj = bpy.context.active_object
    obj.name = name
    me = obj.data
    # Compute everything first, then write with foreach_set: an attribute
    # reference cached across other mesh reads can go stale (implicit sharing).
    normals = [0.0] * (len(me.loops) * 4)
    for poly in me.polygons:
        for li in poly.loop_indices:
            v = me.loops[li].vertex_index
            n = poly.normal if flat_normals else me.vertices[v].co.normalized()
            normals[li * 4:li * 4 + 4] = (n.x, n.y, n.z, 0.0)
    me.color_attributes.new(NORMALS, 'FLOAT_COLOR', 'CORNER')
    me.color_attributes[NORMALS].data.foreach_set('color', normals)
    if extra_uv:
        # Active map is seamless (projected from positions); a second map
        # has its only island break on face 0.
        seamless = [c for loop in me.loops for c in me.vertices[loop.vertex_index].co.xy]
        broken = list(seamless)
        for li in me.polygons[0].loop_indices:
            broken[li * 2:li * 2 + 2] = (5.0 + li, 5.0)
        me.uv_layers[0].data.foreach_set('uv', seamless)
        me.uv_layers.new(name='bake1')
        me.uv_layers['bake1'].data.foreach_set('uv', broken)
        me.uv_layers.active = me.uv_layers[0]
    if extra_color:
        colors = [0.0] * (len(me.loops) * 4)
        for li in me.polygons[1].loop_indices:
            colors[li * 4:li * 4 + 4] = (1.0, 0.0, 0.0, 1.0)
        me.color_attributes.new('colorSet1', 'BYTE_COLOR', 'CORNER')
        me.color_attributes['colorSet1'].data.foreach_set('color', colors)
    bpy.ops.object.select_all(action='DESELECT')
    return obj


def upstream_reference(obj):
    """Upstream's Edit-Mode implementation, for comparison."""
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.uv.select_all(action='SELECT')
    bpy.ops.uv.seams_from_islands(mark_seams=True, mark_sharp=False)
    me = obj.data
    bm = bmesh.from_edit_mesh(me)
    edges = [e for e in bm.edges if e.seam]
    if edges:
        bmesh.ops.split_edges(bm, edges=edges)
    normal_layer = bm.loops.layers.float_color.get(NORMALS)
    for vert in list(bm.verts):
        loops = list(vert.link_loops)
        for loop in loops[1:]:
            if export_model.should_separate_loop(bm, loops[0], loop, normal_layer):
                bmesh.utils.loop_separate(loop)
    bmesh.update_edit_mesh(me)
    bm.free()
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = None


def assert_per_vertex_unique(obj):
    me = obj.data
    by_vert = {}
    for loop in me.loops:
        by_vert.setdefault(loop.vertex_index, []).append(loop.index)
    for v, loops in by_vert.items():
        ref = loops[0]
        for li in loops[1:]:
            for uv in me.uv_layers:
                assert tuple(uv.data[ref].uv) == tuple(uv.data[li].uv), (obj.name, v, uv.name)
            for col in me.color_attributes:
                a, b = col.data[ref].color, col.data[li].color
                if col.name == NORMALS:
                    dot = sum(a[i] * b[i] for i in range(3))
                    assert math.isclose(dot, 1.0, abs_tol=0.001, rel_tol=0.001), (obj.name, v)
                else:
                    assert tuple(a) == tuple(b), (obj.name, v, col.name)


def check(name, **kwargs):
    ours = make_mesh(name + '_ours', **kwargs)
    ref = make_mesh(name + '_ref', **kwargs)
    changed = export_model.split_duplicate_loop_attributes(ours)
    upstream_reference(ref)
    assert ours.mode == 'OBJECT' and bpy.context.mode == 'OBJECT'
    assert_per_vertex_unique(ours)
    n_ours, n_ref = len(ours.data.vertices), len(ref.data.vertices)
    print(f'{name}: changed={changed} ours={n_ours} upstream={n_ref}')
    return changed, n_ours, n_ref


bpy.ops.wm.read_factory_settings(use_empty=True)

# Single UV map: must match upstream exactly.
changed, ours, ref = check('smooth', flat_normals=False)
assert changed and ours == ref, (ours, ref)
changed, ours, ref = check('flat', flat_normals=True)
assert changed and ours == ref == 24, (ours, ref)
changed, ours, ref = check('color', flat_normals=False, extra_color=True)
assert changed and ours == ref, (ours, ref)

# Second UV map: upstream only looks at the active map; ours must also split
# for the inactive one so every vertex has a single UV per map.
changed, ours, ref = check('multi_uv', flat_normals=False, extra_uv=True)
assert changed and ours > ref == 8, (ours, ref)

# Nothing to split on a mesh without UVs and with smooth per-vertex attributes.
plain = make_mesh('plain', flat_normals=False)
plain.data.uv_layers.remove(plain.data.uv_layers[0])
before = len(plain.data.vertices)
assert export_model.split_duplicate_loop_attributes(plain) is False
assert len(plain.data.vertices) == before

print('PASS test_split_loop_attributes_blender')
