"""Collada (.dae) import for Blender 5.0+, which dropped its built-in importer.

Only registered on Blender 5.0+ (older versions keep their own importer). It
adds File > Import > Collada (.dae) and .dae drag and drop, and hides the
BrawlBox add-on's "Brawlbox Model (.dae)" importer, which needs the removed
native importer and so no longer works there.

Imports meshes (positions, normals, every UV and color set, materials and
textures), the scene's node transforms, and armatures with skin weights.
Animations are not imported.
"""
import math
import os
import sys
from urllib.parse import unquote
import xml.etree.ElementTree as ET

import bpy
from bpy.props import BoolProperty, EnumProperty, StringProperty
from bpy.types import FileHandler, Operator
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix, Vector

IMAGE_EXTENSIONS = ('.png', '.dds', '.tga', '.jpg', '.jpeg', '.bmp', '.tif', '.tiff')
NORMAL_HINTS = ('_nrm', '_nor', '_normal', '_norm', 'normal_map')
AO_HINTS = ('_ao', '_ambient_occlusion', '_occlusion')
SPECULAR_HINTS = ('_spm', '_spec', '_specular', '_rgh', '_roughness')
ALBEDO_HINTS = ('_alb', '_albedo', '_diffuse', '_col', '_color', '_base')


MIN_BLENDER = (5, 0, 0)
# Registration rewrites a class's bl_idname to the C form, so match both.
BRAWLBOX_COLLADA_OPERATOR = ('brawlbox.collada_import', 'BRAWLBOX_OT_collada_import')
BRAWLBOX_COLLADA_FILE_HANDLER = 'OBJECT_FH_brawlbox_collada_import'


def supported():
    """True on the Blender versions this importer is enabled for."""
    return bpy.app.version >= MIN_BLENDER


def native_collada_available():
    """True when this Blender build still ships its own Collada importer."""
    try:
        bpy.ops.wm.collada_import.get_rna_type()
        return True
    except (KeyError, AttributeError):
        return False


# ---------------------------------------------------------------- XML reading

def _floats(text):
    if not text:
        return []
    values = text.split()
    try:
        return [float(value) for value in values]
    except ValueError:
        # Some exporters write NaN as "1.#QNAN" or similar.
        out = []
        for value in values:
            try:
                out.append(float(value))
            except ValueError:
                out.append(0.0)
        return out


def _ints(text):
    return [int(value) for value in text.split()] if text else []


def _matrix(values):
    if len(values) != 16:
        return Matrix.Identity(4)
    return Matrix((values[0:4], values[4:8], values[8:12], values[12:16]))


def _ref(url):
    return url[1:] if url and url.startswith('#') else (url or '')


class _Document:
    """A parsed .dae with namespace-free lookups by tag and id."""

    def __init__(self, filepath):
        self.filepath = filepath
        self.folder = os.path.dirname(os.path.abspath(filepath))
        self.root = ET.parse(filepath).getroot()
        tag = self.root.tag
        self.ns = tag[:tag.index('}') + 1] if tag.startswith('{') else ''
        self.ids = {el.get('id'): el for el in self.root.iter() if el.get('id')}
        self.parents = {child: parent for parent in self.root.iter() for child in parent}

    def q(self, tag):
        return self.ns + tag

    def find(self, el, path):
        return el.find('/'.join(self.q(part) for part in path.split('/')))

    def findall(self, el, path):
        return el.findall('/'.join(self.q(part) for part in path.split('/')))

    def iter(self, el, tag):
        return el.iter(self.q(tag))

    def local(self, el):
        return el.tag[len(self.ns):] if el.tag.startswith(self.ns) else el.tag

    def text(self, el, path):
        found = self.find(el, path)
        return found.text.strip() if found is not None and found.text else ''

    def by_url(self, url):
        return self.ids.get(_ref(url))

    def source(self, source_el):
        """Return a <source> as a list of tuples (numbers) or a list of names."""
        accessor = self.find(source_el, 'technique_common/accessor')
        stride = int(accessor.get('stride', '1')) if accessor is not None else 1
        offset = int(accessor.get('offset', '0')) if accessor is not None else 0
        count = int(accessor.get('count', '-1')) if accessor is not None else -1
        array = None
        if accessor is not None and accessor.get('source'):
            array = self.by_url(accessor.get('source'))
        if array is None:
            for tag in ('float_array', 'Name_array', 'IDREF_array', 'int_array', 'bool_array'):
                array = self.find(source_el, tag)
                if array is not None:
                    break
        if array is None:
            return []
        kind = self.local(array)
        if kind in ('Name_array', 'IDREF_array'):
            return (array.text or '').split()
        values = _floats(array.text) if kind == 'float_array' else _ints(array.text)
        stride = max(stride, 1)
        values = values[offset:]
        total = len(values) // stride if count < 0 else min(count, len(values) // stride)
        return [tuple(values[i * stride:(i + 1) * stride]) for i in range(total)]

    def up_axis_matrix(self):
        axis = self.text(self.root, 'asset/up_axis').upper() or 'Y_UP'
        if axis == 'Z_UP':
            return Matrix.Identity(4)
        if axis == 'X_UP':
            # X up, Y left: rotate so file X becomes Blender Z and file Y becomes -X.
            return Matrix(((0, -1, 0, 0), (0, 0, 1, 0), (1, 0, 0, 0), (0, 0, 0, 1)))
        return Matrix.Rotation(math.pi / 2.0, 4, 'X')

    def unit_scale(self):
        unit = self.find(self.root, 'asset/unit')
        try:
            meter = float(unit.get('meter', '1')) if unit is not None else 1.0
        except ValueError:
            meter = 1.0
        return meter if meter > 0 else 1.0

    def node_local_matrix(self, node):
        matrix = Matrix.Identity(4)
        for child in node:
            kind = self.local(child)
            values = _floats(child.text)
            if kind == 'matrix':
                matrix = matrix @ _matrix(values)
            elif kind == 'translate' and len(values) >= 3:
                matrix = matrix @ Matrix.Translation(values[:3])
            elif kind == 'rotate' and len(values) >= 4:
                axis = Vector(values[:3])
                if axis.length > 1e-12:
                    matrix = matrix @ Matrix.Rotation(math.radians(values[3]), 4, axis.normalized())
            elif kind == 'scale' and len(values) >= 3:
                matrix = matrix @ Matrix.Diagonal((values[0], values[1], values[2], 1.0))
        return matrix


# ---------------------------------------------------------------- Geometry

class _MeshData:
    def __init__(self, name):
        self.name = name
        self.positions = []
        self.polygons = []
        self.polygon_symbols = []
        # Corner attributes keyed by ('NORMAL'|'TEXCOORD'|'COLOR', set name).
        self.corners = {}
        self.corner_count = 0

    def add_corner_values(self, key, values, default):
        column = self.corners.get(key)
        if column is None:
            column = self.corners[key] = [default] * self.corner_count
        column.extend(values)

    def pad(self, default_for):
        for key, column in self.corners.items():
            missing = self.corner_count - len(column)
            if missing > 0:
                column.extend([default_for(key)] * missing)


def _default_for(key):
    return {'NORMAL': (0.0, 0.0, 1.0), 'TEXCOORD': (0.0, 0.0), 'COLOR': (1.0, 1.0, 1.0, 1.0)}[key[0]]


def _strip_polygon(indices):
    """Drop repeated vertices so Blender gets a valid polygon, or None if too few remain."""
    seen = set()
    keep = []
    for position, vertex in indices:
        if vertex not in seen:
            seen.add(vertex)
            keep.append(position)
    return keep if len(keep) >= 3 else None


def _read_geometry(doc, geometry):
    mesh_el = doc.find(geometry, 'mesh')
    if mesh_el is None:
        return None
    data = _MeshData(geometry.get('name') or geometry.get('id') or 'Collada Mesh')

    sources = {}
    for source in doc.findall(mesh_el, 'source'):
        if source.get('id'):
            sources[source.get('id')] = doc.source(source)

    # Inputs on <vertices> are indexed by the vertex index itself.
    vertices_id = ''
    vertex_inputs = []
    vertices = doc.find(mesh_el, 'vertices')
    if vertices is not None:
        vertices_id = vertices.get('id', '')
        for inp in doc.findall(vertices, 'input'):
            semantic = inp.get('semantic')
            values = sources.get(_ref(inp.get('source')), [])
            if semantic == 'POSITION':
                data.positions = [tuple(v[:3]) + (0.0,) * (3 - len(v[:3])) for v in values]
            elif semantic in ('NORMAL', 'TEXCOORD', 'COLOR'):
                vertex_inputs.append((semantic, inp.get('set', '0'), values))
    if not data.positions:
        return None
    vertex_total = len(data.positions)

    for prim in mesh_el:
        kind = doc.local(prim)
        if kind not in ('triangles', 'polylist', 'polygons', 'trifans', 'tristrips'):
            continue
        inputs = []
        stride = 0
        vertex_offset = None
        for inp in doc.findall(prim, 'input'):
            offset = int(inp.get('offset', '0'))
            stride = max(stride, offset + 1)
            semantic = inp.get('semantic')
            if semantic == 'VERTEX' and _ref(inp.get('source')) == vertices_id:
                vertex_offset = offset
            elif semantic in ('NORMAL', 'TEXCOORD', 'COLOR'):
                inputs.append((semantic, inp.get('set', '0'), offset, sources.get(_ref(inp.get('source')), [])))
        if vertex_offset is None or stride == 0:
            continue

        # Each polygon is a list of corner start positions in its index stream.
        streams = []
        if kind == 'polylist':
            stream = _ints(doc.text(prim, 'p'))
            starts, cursor = [], 0
            for count in _ints(doc.text(prim, 'vcount')):
                starts.append([cursor + i * stride for i in range(count)])
                cursor += count * stride
            streams.append((stream, starts))
        elif kind == 'triangles':
            stream = _ints(doc.text(prim, 'p'))
            corners = len(stream) // stride
            streams.append((stream, [[(c + i) * stride for i in range(3)] for c in range(0, corners - 2, 3)]))
        else:
            p_elements = list(doc.findall(prim, 'p')) + [doc.find(ph, 'p') for ph in doc.findall(prim, 'ph')]
            for p_el in p_elements:
                if p_el is None:
                    continue
                stream = _ints(p_el.text)
                corners = len(stream) // stride
                if kind == 'polygons':
                    streams.append((stream, [[i * stride for i in range(corners)]]))
                elif kind == 'trifans':
                    streams.append((stream, [[0, i * stride, (i + 1) * stride] for i in range(1, corners - 1)]))
                else:
                    tris = []
                    for i in range(corners - 2):
                        order = (i, i + 1, i + 2) if i % 2 == 0 else (i + 1, i, i + 2)
                        tris.append([j * stride for j in order])
                    streams.append((stream, tris))

        symbol = prim.get('material')
        for stream, polygons in streams:
            for starts in polygons:
                if starts and starts[-1] + stride > len(stream):
                    continue
                vertex_ids = [stream[s + vertex_offset] for s in starts]
                if any(v < 0 or v >= vertex_total for v in vertex_ids):
                    continue
                keep = _strip_polygon(list(zip(range(len(starts)), vertex_ids)))
                if keep is None:
                    continue
                starts = [starts[i] for i in keep]
                vertex_ids = [vertex_ids[i] for i in keep]
                data.polygons.append(vertex_ids)
                data.polygon_symbols.append(symbol)
                for semantic, set_name, offset, values in inputs:
                    corner_values = []
                    for s in starts:
                        index = stream[s + offset]
                        corner_values.append(values[index] if 0 <= index < len(values) else _default_for((semantic,)))
                    data.add_corner_values((semantic, set_name), corner_values, _default_for((semantic,)))
                for semantic, set_name, values in vertex_inputs:
                    corner_values = [values[v] if v < len(values) else _default_for((semantic,)) for v in vertex_ids]
                    data.add_corner_values((semantic, 'v' + set_name), corner_values, _default_for((semantic,)))
                data.corner_count += len(vertex_ids)
                data.pad(_default_for)
    return data if data.polygons else None


def _build_mesh(data, position_matrix, material_slots):
    """Create a Blender mesh from _MeshData, transforming positions and normals."""
    normal_matrix = position_matrix.to_3x3().inverted_safe().transposed()
    positions = [position_matrix @ Vector(p) for p in data.positions]

    mesh = bpy.data.meshes.new(data.name)
    mesh.from_pydata(positions, [], data.polygons)

    uv_keys = sorted((k for k in data.corners if k[0] == 'TEXCOORD'), key=lambda k: (k[1].startswith('v'), k[1]))
    for number, key in enumerate(uv_keys):
        layer = mesh.uv_layers.new(name='UVMap' if number == 0 else f'UVMap{number}')
        flat = [c for uv in data.corners[key] for c in (uv[0], uv[1] if len(uv) > 1 else 0.0)]
        layer.data.foreach_set('uv', flat)

    color_keys = sorted((k for k in data.corners if k[0] == 'COLOR'), key=lambda k: (k[1].startswith('v'), k[1]))
    for number, key in enumerate(color_keys):
        attribute = mesh.color_attributes.new(
            name='Col' if number == 0 else f'Col{number}', type='FLOAT_COLOR', domain='CORNER')
        flat = []
        for color in data.corners[key]:
            rgba = tuple(color[:4]) + (1.0, 1.0, 1.0, 1.0)[len(color[:4]):]
            flat.extend(rgba)
        attribute.data.foreach_set('color', flat)

    normal_key = next((k for k in data.corners if k[0] == 'NORMAL' and not k[1].startswith('v')), None)
    normal_key = normal_key or next((k for k in data.corners if k[0] == 'NORMAL'), None)
    if normal_key is not None:
        # Kept in an attribute so the normals survive validate() removing bad faces.
        normals = mesh.attributes.new('_collada_normal', 'FLOAT_VECTOR', 'CORNER')
        flat = []
        for normal in data.corners[normal_key]:
            vector = normal_matrix @ Vector(normal[:3])
            if vector.length_squared > 1e-20:
                vector.normalize()
            flat.extend(vector)
        normals.data.foreach_set('vector', flat)

    if material_slots:
        index_for = {symbol: index for index, symbol in enumerate(material_slots)}
        mesh.polygons.foreach_set('material_index', [index_for.get(s, 0) for s in data.polygon_symbols])

    mesh.validate(clean_customdata=False)

    normals = mesh.attributes.get('_collada_normal')
    if normals is not None:
        flat = [0.0] * (len(mesh.loops) * 3)
        normals.data.foreach_get('vector', flat)
        mesh.attributes.remove(normals)
        mesh.shade_smooth()
        mesh.normals_split_custom_set([flat[i:i + 3] for i in range(0, len(flat), 3)])
    mesh.update()
    return mesh


# ---------------------------------------------------------------- Materials

class _Materials:
    def __init__(self, doc):
        self.doc = doc
        self.cache = {}
        self.images = {}

    def image_path(self, image_id):
        if image_id in self.images:
            return self.images[image_id]
        doc = self.doc
        image = doc.ids.get(image_id)
        # A dangling reference is usually the texture's file name without an <image> entry.
        raw = image_id
        if image is not None:
            raw = doc.text(image, 'init_from') or doc.text(image, 'init_from/ref')
        self.images[image_id] = self._resolve_file(raw) if raw else None
        return self.images[image_id]

    def _resolve_file(self, raw):
        path = unquote(raw)
        if path.lower().startswith('file://'):
            path = path[7:]
            if len(path) > 2 and path[0] == '/' and path[2] == ':':
                path = path[1:]  # file:///C:/...
        folder = self.doc.folder
        base = os.path.basename(path.replace('\\', '/'))
        candidates = [path, os.path.join(folder, path), os.path.join(folder, base)]
        stem = os.path.splitext(base)[0]
        candidates += [os.path.join(folder, stem + ext) for ext in IMAGE_EXTENSIONS]
        for candidate in candidates:
            candidate = os.path.normpath(candidate)
            if os.path.isfile(candidate):
                return candidate
        return None

    def get(self, material_id):
        if material_id in self.cache:
            return self.cache[material_id]
        doc = self.doc
        element = doc.ids.get(material_id)
        name = (element.get('name') if element is not None else None) or material_id or 'Collada Material'
        effect = None
        if element is not None:
            instance = doc.find(element, 'instance_effect')
            effect = doc.by_url(instance.get('url')) if instance is not None else None
        material = bpy.data.materials.new(name)
        _build_material(material, self._read_effect(effect) if effect is not None else {})
        self.cache[material_id] = material
        return material

    def _read_effect(self, effect):
        doc = self.doc
        surface_image = {}
        sampler_surface = {}
        for param in doc.iter(effect, 'newparam'):
            sid = param.get('sid', '')
            surface = doc.find(param, 'surface')
            if surface is not None:
                surface_image[sid] = doc.text(surface, 'init_from')
            sampler = doc.find(param, 'sampler2D')
            if sampler is not None:
                source = doc.text(sampler, 'source')
                if source:
                    sampler_surface[sid] = source
                else:
                    instance = doc.find(sampler, 'instance_image')  # Collada 1.5
                    if instance is not None:
                        surface_image[sid] = _ref(instance.get('url'))
                        sampler_surface[sid] = sid

        def texture_path(texture_el):
            ref = texture_el.get('texture', '')
            image_id = surface_image.get(sampler_surface.get(ref, ref), ref)
            return self.image_path(image_id)

        channels = {}
        shininess = None
        technique = doc.find(effect, 'profile_COMMON/technique')
        if technique is not None:
            for shader in technique:
                if doc.local(shader) not in ('phong', 'lambert', 'blinn', 'constant'):
                    continue
                for channel in shader:
                    name = doc.local(channel)
                    texture = doc.find(channel, 'texture')
                    color = _floats(doc.text(channel, 'color'))
                    value = _floats(doc.text(channel, 'float'))
                    if texture is not None:
                        path = texture_path(texture)
                        key = {'diffuse': 'diffuse', 'bump': 'normal', 'normal': 'normal',
                               'transparent': 'alpha', 'specular': 'specular'}.get(name)
                        if key and path:
                            channels.setdefault(key, path)
                    if name == 'diffuse' and len(color) >= 3:
                        channels['diffuse_color'] = tuple(color[:3])
                    elif name == 'emission' and len(color) >= 3:
                        channels['emission_color'] = tuple(color[:3])
                    elif name == 'specular' and len(color) >= 3:
                        channels['specular_color'] = tuple(color[:3])
                    elif name == 'shininess' and value:
                        shininess = value[0]

        # Max/FCollada put bump and specular maps in un-namespaced <extra> techniques.
        for tech in list(doc.iter(effect, 'technique')) + list(effect.iter('technique')):
            if tech.get('profile', '') not in ('FCOLLADA', 'OpenCOLLADA3dsMax', 'MAX3D', 'MAYA'):
                continue
            for tag, key in (('bump', 'normal'), ('specularLevel', 'specular')):
                for child in tech.iter():
                    if child.tag.split('}')[-1] != tag:
                        continue
                    texture = next((t for t in child.iter() if t.tag.split('}')[-1] == 'texture'), None)
                    path = texture_path(texture) if texture is not None else None
                    if path:
                        channels.setdefault(key, path)

        # File-name hints catch textures the effect did not label.
        textures = [texture_path(t) for t in effect.iter() if t.tag.split('}')[-1] == 'texture']
        textures = [t for t in textures if t]
        for path in textures:
            base = os.path.basename(path).lower()
            for hints, key in ((NORMAL_HINTS, 'normal'), (AO_HINTS, 'ao'),
                               (SPECULAR_HINTS, 'specular'), (ALBEDO_HINTS, 'diffuse')):
                if any(hint in base for hint in hints):
                    channels.setdefault(key, path)
                    break
        if 'diffuse' not in channels and textures:
            channels['diffuse'] = textures[0]

        # A bad export sometimes names the AO/normal map as diffuse; prefer its _alb sibling.
        diffuse = channels.get('diffuse')
        if diffuse:
            base = os.path.basename(diffuse).lower()
            for hint in ('_ao', '_nrm', '_normal', '_spm', '_spec', '_bump'):
                if hint in base:
                    stem, ext = os.path.splitext(os.path.basename(diffuse))
                    index = stem.lower().rfind(hint)
                    sibling = os.path.join(os.path.dirname(diffuse), stem[:index] + '_alb' + stem[index + len(hint):] + ext)
                    if os.path.isfile(sibling):
                        channels['diffuse'] = sibling
                    break

        if shininess is not None:
            # Phong exponent to roughness: 1 is matte, ~128 is glossy.
            channels['roughness'] = max(0.2, min(0.95, 1.0 - (max(shininess, 0.0) / 128.0) ** 0.5))
        return channels


def _load_image(path, non_color):
    try:
        image = bpy.data.images.load(path, check_existing=True)
    except (RuntimeError, OSError) as error:
        print(f'Collada import: could not load texture {path}: {error}')
        return None
    if non_color:
        try:
            image.colorspace_settings.name = 'Non-Color'
        except TypeError:
            pass
    return image


def _build_material(material, channels):
    material.use_nodes = True
    tree = material.node_tree
    nodes, links = tree.nodes, tree.links
    nodes.clear()
    output = nodes.new('ShaderNodeOutputMaterial')
    output.location = (400, 0)
    bsdf = nodes.new('ShaderNodeBsdfPrincipled')
    bsdf.location = (0, 0)
    links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])

    color = channels.get('diffuse_color')
    if color:
        bsdf.inputs['Base Color'].default_value = (*color, 1.0)
        material.diffuse_color = (*color, 1.0)
    bsdf.inputs['Roughness'].default_value = channels.get('roughness', 0.8)
    specular = channels.get('specular_color')
    level = min(1.0, sum(specular) / 3.0) if specular else 0.05
    for name in ('Specular IOR Level', 'Specular'):
        if name in bsdf.inputs:
            bsdf.inputs[name].default_value = level
            break

    x = -700
    base_color_socket = None
    alpha_socket = None
    diffuse = channels.get('diffuse')
    image = _load_image(diffuse, False) if diffuse else None
    if image is not None:
        node = nodes.new('ShaderNodeTexImage')
        node.image, node.label, node.location = image, 'diffuse', (x, 250)
        base_color_socket = node.outputs['Color']
        if image.depth in (32, 64, 128) or channels.get('alpha') == diffuse:
            alpha_socket = node.outputs['Alpha']

    ao = channels.get('ao')
    ao_image = _load_image(ao, True) if ao and base_color_socket is not None else None
    if ao_image is not None:
        ao_node = nodes.new('ShaderNodeTexImage')
        ao_node.image, ao_node.label, ao_node.location = ao_image, 'ao', (x, 550)
        mix = nodes.new('ShaderNodeMix')
        mix.data_type, mix.blend_type, mix.location = 'RGBA', 'MULTIPLY', (-250, 400)
        mix.inputs['Factor'].default_value = 1.0
        links.new(base_color_socket, mix.inputs[6])
        links.new(ao_node.outputs['Color'], mix.inputs[7])
        base_color_socket = mix.outputs[2]

    if base_color_socket is not None:
        links.new(base_color_socket, bsdf.inputs['Base Color'])
    if alpha_socket is not None:
        links.new(alpha_socket, bsdf.inputs['Alpha'])
        if hasattr(material, 'surface_render_method'):
            material.surface_render_method = 'DITHERED'
        else:
            material.blend_method = 'HASHED'

    normal = channels.get('normal')
    normal_image = _load_image(normal, True) if normal else None
    if normal_image is not None:
        node = nodes.new('ShaderNodeTexImage')
        node.image, node.label, node.location = normal_image, 'normal', (x, -250)
        normal_map = nodes.new('ShaderNodeNormalMap')
        normal_map.location = (-250, -250)
        links.new(node.outputs['Color'], normal_map.inputs['Color'])
        links.new(normal_map.outputs['Normal'], bsdf.inputs['Normal'])

    # Specular/roughness packing differs between exporters, so it is loaded but left for the user to wire.
    specular_path = channels.get('specular')
    specular_image = _load_image(specular_path, True) if specular_path else None
    if specular_image is not None:
        node = nodes.new('ShaderNodeTexImage')
        node.image, node.label, node.location = specular_image, 'specular', (x, -550)


# ---------------------------------------------------------------- Skinning

class _Skin:
    def __init__(self, doc, controller):
        skin = doc.find(controller, 'skin')
        self.geometry = doc.by_url(skin.get('source'))
        # A morph controller can sit between the skin and the geometry.
        if self.geometry is not None and doc.local(self.geometry) == 'controller':
            morph = doc.find(self.geometry, 'morph')
            self.geometry = doc.by_url(morph.get('source')) if morph is not None else None
        self.bind_shape = _matrix(_floats(doc.text(skin, 'bind_shape_matrix'))) \
            if doc.find(skin, 'bind_shape_matrix') is not None else Matrix.Identity(4)
        sources = {s.get('id'): s for s in doc.findall(skin, 'source')}

        self.joint_names, self.joints_are_ids, inverse_binds = [], False, []
        joints = doc.find(skin, 'joints')
        for inp in doc.findall(joints, 'input') if joints is not None else []:
            source = sources.get(_ref(inp.get('source')))
            if source is None:
                continue
            if inp.get('semantic') == 'JOINT':
                self.joint_names = doc.source(source)
                self.joints_are_ids = doc.find(source, 'IDREF_array') is not None
            elif inp.get('semantic') == 'INV_BIND_MATRIX':
                inverse_binds = [_matrix(list(m)) for m in doc.source(source)]
        self.inverse_binds = inverse_binds

        self.weights = []
        vertex_weights = doc.find(skin, 'vertex_weights')
        if vertex_weights is None:
            return
        joint_offset, weight_offset, stride, weight_values = 0, 1, 1, []
        for inp in doc.findall(vertex_weights, 'input'):
            offset = int(inp.get('offset', '0'))
            stride = max(stride, offset + 1)
            if inp.get('semantic') == 'JOINT':
                joint_offset = offset
            elif inp.get('semantic') == 'WEIGHT':
                weight_offset = offset
                source = sources.get(_ref(inp.get('source')))
                weight_values = [w[0] for w in doc.source(source)] if source is not None else []
        counts = _ints(doc.text(vertex_weights, 'vcount'))
        stream = _ints(doc.text(vertex_weights, 'v'))
        cursor = 0
        for count in counts:
            pairs = []
            for _ in range(count):
                if cursor + stride > len(stream):
                    break
                joint = stream[cursor + joint_offset]
                weight_index = stream[cursor + weight_offset]
                weight = weight_values[weight_index] if 0 <= weight_index < len(weight_values) else 0.0
                pairs.append((joint, weight))
                cursor += stride
            self.weights.append(pairs)


# ---------------------------------------------------------------- Import

class _Importer:
    def __init__(self, filepath, context, import_rig, import_units, bone_orientation):
        self.doc = _Document(filepath)
        self.context = context
        self.import_rig = import_rig
        self.bone_orientation = bone_orientation
        self.name = os.path.splitext(os.path.basename(filepath))[0]
        correction = self.doc.up_axis_matrix()
        if import_units:
            correction = correction @ Matrix.Scale(self.doc.unit_scale(), 4)
        self.correction = correction
        self.correction_inverse = correction.inverted_safe()
        self.materials = _Materials(self.doc)
        self.collection = context.view_layer.active_layer_collection.collection
        self.objects = []
        self.armature = None
        self.bone_names = {}  # node element -> bone name
        self.meshes = {}
        self.warnings = []

    # Scene graph

    def visual_scene(self):
        doc = self.doc
        instance = doc.find(doc.root, 'scene/instance_visual_scene')
        scene = doc.by_url(instance.get('url')) if instance is not None else None
        if scene is None:
            scene = next(doc.iter(doc.root, 'visual_scene'), None)
        return scene

    def walk(self, scene):
        """Yield (node, parent node, world matrix) for every node in the visual scene."""
        doc = self.doc
        stack = [(node, None, Matrix.Identity(4)) for node in reversed(doc.findall(scene, 'node'))]
        while stack:
            node, parent, parent_world = stack.pop()
            world = parent_world @ self.doc.node_local_matrix(node)
            yield node, parent, world
            for child in reversed(doc.findall(node, 'node')):
                stack.append((child, node, world))
            for instance in doc.findall(node, 'instance_node'):
                target = doc.by_url(instance.get('url'))
                if target is not None:
                    stack.append((target, node, world))

    # Armature

    def resolve_joints(self, skin, skeleton_roots, sid_nodes, id_nodes, name_nodes):
        resolved = []
        for joint in skin.joint_names:
            node = None
            if skin.joints_are_ids:
                node = id_nodes.get(joint)
            else:
                for root in skeleton_roots:
                    node = next((n for n in root.iter(self.doc.q('node')) if n.get('sid') == joint), None)
                    if node is not None:
                        break
                node = node or sid_nodes.get(joint) or id_nodes.get(joint) or name_nodes.get(joint)
            resolved.append(node)
        return resolved

    def build_armature(self, nodes, skins):
        doc = self.doc
        world_of = {node: world for node, _parent, world in nodes}
        parent_of = {node: parent for node, parent, _world in nodes}
        sid_nodes, id_nodes, name_nodes = {}, {}, {}
        for node, _parent, _world in nodes:
            if node.get('sid'):
                sid_nodes.setdefault(node.get('sid'), node)
            if node.get('id'):
                id_nodes.setdefault(node.get('id'), node)
            if node.get('name'):
                name_nodes.setdefault(node.get('name'), node)

        bind_world = {}
        for skin, roots in skins:
            skin.joint_nodes = self.resolve_joints(skin, roots, sid_nodes, id_nodes, name_nodes)
            for node, inverse_bind in zip(skin.joint_nodes, skin.inverse_binds):
                if node is not None and node not in bind_world:
                    bind_world[node] = inverse_bind.inverted_safe()

        bone_nodes = [n for n, _p, _w in nodes if n.get('type', '').upper() == 'JOINT' or n in bind_world]
        if not bone_nodes:
            return
        bone_set = set(bone_nodes)

        def bone_parent(node):
            parent = parent_of.get(node)
            while parent is not None and parent not in bone_set:
                parent = parent_of.get(parent)
            return parent

        # Bind pose world for joints without an inverse bind: parent's bind pose times local.
        rest = {}
        for node in bone_nodes:
            if node in bind_world:
                rest[node] = bind_world[node]
            else:
                parent = parent_of.get(node)
                if parent in rest:
                    rest[node] = rest[parent] @ doc.node_local_matrix(node)
                else:
                    rest[node] = world_of[node]
        rest = {node: self.correction @ matrix for node, matrix in rest.items()}

        # Name the armature after the node holding the skeleton (e.g. "Armature"), if there is one.
        holders = {parent_of.get(node) for node in bone_nodes if bone_parent(node) is None}
        holder = holders.pop() if len(holders) == 1 else None
        name = (holder.get('name') or holder.get('id')) if holder is not None else None
        data = bpy.data.armatures.new(name or self.name)
        data.display_type = 'OCTAHEDRAL'
        armature = bpy.data.objects.new(name or self.name, data)
        self.collection.objects.link(armature)
        self.armature = armature
        self.objects.append(armature)

        view_layer = self.context.view_layer
        view_layer.objects.active = armature
        bpy.ops.object.mode_set(mode='EDIT')
        edit_bones = data.edit_bones
        children = {node: [] for node in bone_nodes}
        parents = {node: bone_parent(node) for node in bone_nodes}
        for node in bone_nodes:
            if parents[node] is not None:
                children[parents[node]].append(node)

        sizes = [(rest[n].to_translation() - rest[p].to_translation()).length
                 for n, p in parents.items() if p is not None]
        sizes = [s for s in sizes if s > 1e-5]
        fallback_length = (sum(sizes) / len(sizes) * 0.5) if sizes else 0.1

        created = {}
        for node in bone_nodes:
            matrix = rest[node]
            head = matrix.to_translation()
            axes = matrix.to_3x3().normalized()
            edit_bone = edit_bones.new(node.get('name') or node.get('id') or node.get('sid') or 'Bone')
            kids = [rest[c].to_translation() for c in children[node]]
            kids = [k for k in kids if (k - head).length > 1e-5]
            length = (sum(kids, Vector()) / len(kids) - head).length if kids else 0.0
            if length < 1e-5:
                parent = parents[node]
                length = created[parent].length * 0.5 if parent in created else fallback_length
            parent = parents[node]
            if self.bone_orientation == 'CHILD' and (kids or parent in created):
                # Leaf bones carry on in their parent's direction.
                direction = (sum(kids, Vector()) / len(kids) - head) if kids else created[parent].vector
                edit_bone.head = head
                edit_bone.tail = head + direction.normalized() * length
                edit_bone.align_roll(axes.col[2])
            else:
                edit_bone.head = head
                edit_bone.tail = head + Vector((0.0, max(length, 1e-3), 0.0))
                bone_matrix = axes.to_4x4()
                bone_matrix.translation = head
                edit_bone.matrix = bone_matrix
            created[node] = edit_bone
            self.bone_names[node] = edit_bone.name
        for node, edit_bone in created.items():
            parent = parents[node]
            if parent in created:
                edit_bone.parent = created[parent]
        bpy.ops.object.mode_set(mode='OBJECT')

    # Objects

    def material_slots(self, data, bindings):
        symbols = []
        for symbol in data.polygon_symbols:
            if symbol not in symbols:
                symbols.append(symbol)
        materials = []
        for symbol in symbols:
            target = bindings.get(symbol)
            element = self.doc.ids.get(symbol) if target is None and symbol else None
            if element is not None and self.doc.local(element) == 'material':
                target = symbol
            materials.append(self.materials.get(target) if target else None)
        return symbols, materials

    def bindings(self, instance):
        doc = self.doc
        return {m.get('symbol'): _ref(m.get('target'))
                for m in doc.findall(instance, 'bind_material/technique_common/instance_material')}

    def add_object(self, name, mesh, materials):
        obj = bpy.data.objects.new(name, mesh)
        for material in materials:
            obj.data.materials.append(material)
        self.collection.objects.link(obj)
        self.objects.append(obj)
        return obj

    def static_mesh(self, geometry, bindings):
        key = (geometry.get('id'), tuple(sorted(bindings.items())))
        if key not in self.meshes:
            data = _read_geometry(self.doc, geometry)
            if data is None:
                self.meshes[key] = (None, [])
            else:
                symbols, materials = self.material_slots(data, bindings)
                self.meshes[key] = (_build_mesh(data, self.correction, symbols), materials)
        return self.meshes[key]

    def add_static(self, node, world, geometry, bindings):
        mesh, materials = self.static_mesh(geometry, bindings)
        if mesh is None:
            return
        name = (node.get('name') or node.get('id') or mesh.name) if node is not None else mesh.name
        obj = self.add_object(name, mesh, materials if mesh.users == 0 else [])
        obj.matrix_world = self.correction @ world @ self.correction_inverse
        return obj

    def add_skinned(self, skin, bindings, node, world):
        data = _read_geometry(self.doc, skin.geometry)
        if data is None:
            return
        symbols, materials = self.material_slots(data, bindings)
        # Like Blender's and Assimp's importers, the controller's node places the bind shape.
        mesh = _build_mesh(data, self.correction @ world @ skin.bind_shape, symbols)
        obj = self.add_object(node.get('name') or node.get('id') or data.name, mesh, materials)
        if self.armature is None:
            return
        groups = {}
        for index, node in enumerate(getattr(skin, 'joint_nodes', [])):
            name = self.bone_names.get(node) or (skin.joint_names[index] if index < len(skin.joint_names) else None)
            if name and name not in groups:
                groups[name] = obj.vertex_groups.get(name) or obj.vertex_groups.new(name=name)
        joint_groups = []
        for index, node in enumerate(getattr(skin, 'joint_nodes', [])):
            name = self.bone_names.get(node) or (skin.joint_names[index] if index < len(skin.joint_names) else None)
            joint_groups.append(groups.get(name))
        buckets = {}
        for vertex, pairs in enumerate(skin.weights[:len(mesh.vertices)]):
            for joint, weight in pairs:
                if 0 <= joint < len(joint_groups) and joint_groups[joint] is not None and weight > 0.0:
                    buckets.setdefault((joint, weight), []).append(vertex)
        for (joint, weight), vertices in buckets.items():
            joint_groups[joint].add(vertices, weight, 'ADD')
        obj.parent = self.armature
        modifier = obj.modifiers.new(name='Armature', type='ARMATURE')
        modifier.object = self.armature

    def run(self):
        doc = self.doc
        scene = self.visual_scene()
        nodes = list(self.walk(scene)) if scene is not None else []

        skinned = []  # (skin, instance_controller element, node, world, skeleton roots)
        for node, _parent, world in nodes:
            for instance in doc.findall(node, 'instance_controller'):
                controller = doc.by_url(instance.get('url'))
                if controller is None or doc.find(controller, 'skin') is None:
                    continue
                skin = _Skin(doc, controller)
                if skin.geometry is None:
                    continue
                roots = [doc.by_url(s.text.strip()) for s in doc.findall(instance, 'skeleton') if s.text]
                skinned.append((skin, instance, node, world, [r for r in roots if r is not None]))

        if self.import_rig and nodes:
            self.build_armature(nodes, [(skin, roots) for skin, _i, _n, _w, roots in skinned])

        for skin, instance, node, world, _roots in skinned:
            bindings = self.bindings(instance)
            # Without an armature this is just the mesh in its bind pose.
            self.add_skinned(skin, bindings, node, world)

        for node, parent, world in nodes:
            for instance in doc.findall(node, 'instance_geometry'):
                geometry = doc.by_url(instance.get('url'))
                if geometry is None:
                    continue
                obj = self.add_static(node, world, geometry, self.bindings(instance))
                if obj is not None:
                    self.attach_to_bone(obj, node)

        if not nodes:
            # No scene graph: bring in every geometry where it was modeled.
            for geometry in doc.iter(doc.root, 'geometry'):
                self.add_static(None, Matrix.Identity(4), geometry, {})

        self.select_result()
        return self.objects

    def attach_to_bone(self, obj, node):
        """Keep props that live under a joint (e.g. a held item) following that bone."""
        if self.armature is None:
            return
        parent = self.doc.parents.get(node)
        while parent is not None and parent not in self.bone_names:
            parent = self.doc.parents.get(parent)
        if parent is None:
            return
        world = obj.matrix_world.copy()
        obj.parent = self.armature
        obj.parent_type = 'BONE'
        obj.parent_bone = self.bone_names[parent]
        self.context.view_layer.update()
        obj.matrix_world = world

    def select_result(self):
        view_layer = self.context.view_layer
        for obj in view_layer.objects:
            obj.select_set(False)
        for obj in self.objects:
            try:
                obj.select_set(True)
            except RuntimeError:
                pass
        if self.armature is not None:
            view_layer.objects.active = self.armature
        elif self.objects:
            view_layer.objects.active = self.objects[0]


class IMPORT_SCENE_OT_collada(Operator, ImportHelper):
    """Import a Collada (.dae) file"""
    bl_idname = 'import_scene.collada'
    bl_label = 'Import Collada (.dae)'
    bl_options = {'REGISTER', 'UNDO'}

    filename_ext = '.dae'
    filter_glob: StringProperty(default='*.dae', options={'HIDDEN'})
    files: bpy.props.CollectionProperty(type=bpy.types.OperatorFileListElement, options={'HIDDEN', 'SKIP_SAVE'})
    directory: StringProperty(subtype='DIR_PATH', options={'HIDDEN', 'SKIP_SAVE'})

    import_rig: BoolProperty(
        name='Import Armature',
        description='Build an armature and skin weights from the file\'s joints and skin controllers',
        default=True,
    )
    bone_orientation: EnumProperty(
        name='Bone Orientation',
        description='How to point bones, which have no direction in Collada',
        items=(
            ('CHILD', 'Point at Children', 'Point each bone at its children, keeping the joint\'s twist as roll'),
            ('JOINT', 'Keep File Axes', 'Use each joint\'s exact rest orientation (bones point along its Y axis)'),
        ),
        default='CHILD',
    )
    import_units: BoolProperty(
        name='Import Units',
        description='Scale the scene by the file\'s unit (e.g. centimeters) instead of treating one unit as one meter',
        default=False,
    )

    def draw(self, _context):
        layout = self.layout
        layout.use_property_split = True
        layout.prop(self, 'import_rig')
        row = layout.row()
        row.enabled = self.import_rig
        row.prop(self, 'bone_orientation')
        layout.prop(self, 'import_units')

    def execute(self, context):
        paths = [os.path.join(self.directory, f.name) for f in self.files if f.name] if self.directory else []
        paths = paths or [self.filepath]
        if context.mode != 'OBJECT' and context.view_layer.objects.active is not None:
            bpy.ops.object.mode_set(mode='OBJECT')
        total = 0
        for path in paths:
            if not os.path.isfile(path):
                self.report({'ERROR'}, f'File not found: {path}')
                return {'CANCELLED'}
            try:
                objects = _Importer(path, context, self.import_rig, self.import_units, self.bone_orientation).run()
            except ET.ParseError as error:
                self.report({'ERROR'}, f'Could not read {os.path.basename(path)}: {error}')
                return {'CANCELLED'}
            if not objects:
                self.report({'WARNING'}, f'Nothing to import in {os.path.basename(path)}')
            total += len(objects)
        if total == 0:
            return {'CANCELLED'}
        self.report({'INFO'}, f'Imported {total} object{"" if total == 1 else "s"}')
        return {'FINISHED'}


class IMPORT_SCENE_FH_collada(FileHandler):
    bl_idname = 'IMPORT_SCENE_FH_collada'
    bl_label = 'Collada'
    bl_import_operator = IMPORT_SCENE_OT_collada.bl_idname
    bl_file_extensions = '.dae'

    @classmethod
    def poll_drop(cls, context):
        hide_brawlbox_collada()
        return context.area is not None and context.area.type in {'VIEW_3D', 'OUTLINER'}


def menu_func_import(self, _context):
    self.layout.operator(IMPORT_SCENE_OT_collada.bl_idname, text='Collada (.dae)')


# ---------------------------------------------------------------- BrawlBox

class _SkipOperatorLayout:
    """Stands in for a menu's layout, dropping one operator and passing the rest through."""

    def __init__(self, layout, skip):
        self._layout = layout
        self._skip = skip

    def operator(self, idname, *args, **kwargs):
        if idname in self._skip:
            return _IgnoredProperties()
        return self._layout.operator(idname, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._layout, name)


class _IgnoredProperties:
    def __setattr__(self, _name, _value):
        pass

    def __getattr__(self, _name):
        return None


class _MenuWithLayout:
    def __init__(self, menu, layout):
        self._menu = menu
        self.layout = layout

    def __getattr__(self, name):
        return getattr(self._menu, name)


class _HideBrawlboxCollada:
    """Draws BrawlBox's import entries except "Brawlbox Model (.dae)".

    It compares equal to the function it wraps, so BrawlBox's own
    TOPBAR_MT_file_import.remove() still finds and removes it.
    """

    def __init__(self, draw_func):
        self.draw_func = draw_func

    def __call__(self, menu, context):
        layout = _SkipOperatorLayout(menu.layout, BRAWLBOX_COLLADA_OPERATOR)
        self.draw_func(_MenuWithLayout(menu, layout), context)

    def __eq__(self, other):
        return other is self or other is self.draw_func

    def __hash__(self):
        return hash(self.draw_func)

    def __getattr__(self, name):
        # Blender reads _owner to skip entries of disabled add-ons.
        return getattr(self.draw_func, name)


def _draws_brawlbox_collada(draw_func):
    module = sys.modules.get(getattr(draw_func, '__module__', None) or '')
    if module is None:
        return False
    return any(getattr(value, 'bl_idname', None) in BRAWLBOX_COLLADA_OPERATOR
               for value in vars(module).values() if isinstance(value, type))


_brawlbox_poll_drop = {}


def hide_brawlbox_collada():
    """Hide BrawlBox's .dae menu entry and drop handler. Safe to call repeatedly.

    BrawlBox may be enabled before or after this add-on, so this also runs
    whenever the import menu draws or a .dae is dragged in.
    """
    draw_funcs = bpy.types.TOPBAR_MT_file_import._dyn_ui_initialize()
    for index, draw_func in enumerate(draw_funcs):
        if not isinstance(draw_func, _HideBrawlboxCollada) and _draws_brawlbox_collada(draw_func):
            draw_funcs[index] = _HideBrawlboxCollada(draw_func)

    handler = bpy.types.FileHandler.bl_rna_get_subclass_py(BRAWLBOX_COLLADA_FILE_HANDLER)
    if handler is not None and handler not in _brawlbox_poll_drop:
        _brawlbox_poll_drop[handler] = handler.__dict__.get('poll_drop')
        handler.poll_drop = classmethod(lambda _cls, _context: False)


def restore_brawlbox_collada():
    draw_funcs = bpy.types.TOPBAR_MT_file_import._dyn_ui_initialize()
    for index, draw_func in enumerate(draw_funcs):
        if isinstance(draw_func, _HideBrawlboxCollada):
            draw_funcs[index] = draw_func.draw_func
    for handler, poll_drop in _brawlbox_poll_drop.items():
        if poll_drop is None:
            del handler.poll_drop
        else:
            handler.poll_drop = poll_drop
    _brawlbox_poll_drop.clear()


def _hide_brawlbox_hook(_menu, _context):
    # Prepended, so it runs before BrawlBox's entry draws.
    hide_brawlbox_collada()


def _hide_brawlbox_after_startup():
    hide_brawlbox_collada()
    return None


classes = (IMPORT_SCENE_OT_collada, IMPORT_SCENE_FH_collada)
_registered = False


def register():
    global _registered
    if not supported():
        return
    for cls in classes:
        bpy.utils.register_class(cls)
    import_menu = bpy.types.TOPBAR_MT_file_import
    import_menu.prepend(_hide_brawlbox_hook)
    import_menu.append(menu_func_import)
    hide_brawlbox_collada()
    # Catches BrawlBox when it is enabled after this add-on at startup.
    bpy.app.timers.register(_hide_brawlbox_after_startup, first_interval=0.1)
    _registered = True


def unregister():
    global _registered
    if not _registered:
        return
    if bpy.app.timers.is_registered(_hide_brawlbox_after_startup):
        bpy.app.timers.unregister(_hide_brawlbox_after_startup)
    import_menu = bpy.types.TOPBAR_MT_file_import
    import_menu.remove(menu_func_import)
    import_menu.remove(_hide_brawlbox_hook)
    restore_brawlbox_collada()
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    _registered = False
