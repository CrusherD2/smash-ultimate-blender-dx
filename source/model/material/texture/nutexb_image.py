"""Open or replace Blender images straight from .nutexb files.

Blender's own file browser only loads formats it knows, so these operators
decode the .nutexb, pack the pixels into the image, and remember the file they
came from. Model import remembers its textures the same way. Export copies that
file through untouched (keeping its compression, mipmaps and layout) for as
long as the image, its color space and the file on disk are all as they were.
"""
import hashlib
import os
import struct
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from bpy.app.handlers import persistent
from bpy.props import StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ImportHelper

from .convert_nutexb_to_png import convert_nutexb_to_png

SOURCE_KEY = 'sub_source_nutexb'
HASH_KEY = 'sub_source_nutexb_hash'
COLORSPACE_KEY = 'sub_source_nutexb_colorspace'
STAT_KEY = 'sub_source_nutexb_stat'
FORMAT_KEY = 'sub_source_nutexb_format'
MIPMAPS_KEY = 'sub_source_nutexb_mipmaps'
LAYERS_KEY = 'sub_source_nutexb_layers'
FILE_HASH_KEY = 'sub_source_nutexb_file_hash'
RELATIVE_KEY = 'sub_source_nutexb_relative'

# Name suffixes whose textures hold data rather than color, for files whose format is unknown.
NON_COLOR_SUFFIXES = ('_nor', '_prm')

# Footer format ids (the nutexb crate's NutexbFormat), named as ultimate_tex_cli --format takes them.
NUTEXB_FORMATS = {
    0x0100: 'R8Unorm', 0x0400: 'R8G8B8A8Unorm', 0x0405: 'R8G8B8A8Srgb', 0x0434: 'R32G32B32A32Float',
    0x0450: 'B8G8R8A8Unorm', 0x0455: 'B8G8R8A8Srgb', 0x0480: 'BC1Unorm', 0x0485: 'BC1Srgb',
    0x0490: 'BC2Unorm', 0x0495: 'BC2Srgb', 0x04a0: 'BC3Unorm', 0x04a5: 'BC3Srgb',
    0x0180: 'BC4Unorm', 0x0185: 'BC4Snorm', 0x0280: 'BC5Unorm', 0x0285: 'BC5Snorm',
    0x04d7: 'BC6Ufloat', 0x04d8: 'BC6Sfloat', 0x04e0: 'BC7Unorm', 0x04e5: 'BC7Srgb',
}
# Formats that come in an sRGB and a linear variant.
PAIRED_FORMAT_FAMILIES = ('R8G8B8A8', 'B8G8R8A8', 'BC1', 'BC3', 'BC7')
FOOTER_SIZE = 112


def _parse_nutexb_footer_bytes(data: bytes):
    """Parse footer tuple from either the full file bytes or the last FOOTER_SIZE bytes."""
    if len(data) < FOOTER_SIZE:
        return None
    offset = len(data) - FOOTER_SIZE
    if data[offset:offset + 4] != b' XNT':
        return None
    format_id, _flags, mipmaps, _swizzle, layers = struct.unpack_from('<5I', data, offset + 80)
    return NUTEXB_FORMATS.get(format_id), mipmaps, layers


def read_nutexb_footer(path):
    """(format name or None, mipmap count, layer count), or None if the file has no footer."""
    try:
        with open(path, 'rb') as handle:
            handle.seek(-FOOTER_SIZE, 2)
            footer = handle.read(FOOTER_SIZE)
    except OSError:
        return None
    return _parse_nutexb_footer_bytes(footer)


def compute_nutexb_metadata(nutexb_path, png_path=None):
    """Read a .nutexb (and optional converted .png) once to compute all export-tracking metadata.

    Safe to call from worker threads (uses no Blender APIs). Returns
    ``(packed_hash, stat_stamp, file_hash, footer)``.
    """
    nutexb_path = Path(nutexb_path)
    stat = nutexb_path.stat()
    stat_stamp = f'{stat.st_size}:{stat.st_mtime_ns}'
    raw = nutexb_path.read_bytes()
    file_hash = hashlib.sha1(raw).hexdigest()
    footer = _parse_nutexb_footer_bytes(raw)
    packed_hash = None
    if png_path is not None:
        packed_hash = hashlib.sha1(Path(png_path).read_bytes()).hexdigest()
    return packed_hash, stat_stamp, file_hash, footer


def colorspace_for_format(format_name) -> str | None:
    """The color space the game reads a format in: sRGB for *Srgb formats, data otherwise."""
    if not format_name:
        return None
    return 'sRGB' if format_name.endswith('Srgb') else 'Non-Color'


def source_colorspace(nutexb_path) -> str | None:
    footer = read_nutexb_footer(nutexb_path)
    return colorspace_for_format(footer[0]) if footer else None


def encode_format(image) -> tuple[str, bool]:
    """(ultimate_tex --format, mipmaps) for re-encoding ``image``.

    Images from a .nutexb keep its format family and mipmapping, with the sRGB or
    linear variant their color space asks for. Everything else is BC7 with mipmaps."""
    srgb = image.colorspace_settings.name == 'sRGB'
    source = image.get(FORMAT_KEY) or ''
    family = source.removesuffix('Srgb').removesuffix('Unorm')
    if family == 'BC2':
        family = 'BC3'  # the encoder has no BC2 compressor; BC3 is the same size
    if family in PAIRED_FORMAT_FAMILIES:
        name = family + ('Srgb' if srgb else 'Unorm')
    elif source in NUTEXB_FORMATS.values():
        name = source
    else:
        return ('BC7Srgb' if srgb else 'BC7Unorm'), True
    return name, image.get(MIPMAPS_KEY, 0) != 1


_UNSET = object()


def _store_footer(image, footer):
    for key in (FORMAT_KEY, MIPMAPS_KEY, LAYERS_KEY):
        image.pop(key, None)
    if footer is None:
        return
    format_name, mipmaps, layers = footer
    if format_name:
        image[FORMAT_KEY] = format_name
    image[MIPMAPS_KEY] = mipmaps
    image[LAYERS_KEY] = layers


def _remember_footer(image, nutexb_path):
    _store_footer(image, read_nutexb_footer(nutexb_path))


def _packed_hash(image) -> str:
    """Hash of the packed file. Hashing ``image.pixels`` costs ~200 ms per 2K image;
    this is about four times cheaper, and edits show up as ``is_dirty`` or new bytes."""
    return hashlib.sha1(image.packed_file.data).hexdigest()


def _file_stamp(path: Path) -> str:
    stat = path.stat()
    return f'{stat.st_size}:{stat.st_mtime_ns}'


def _file_hash(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()


def _relative_to_blend(path, blend_path) -> str | None:
    """``path`` relative to the folder of ``blend_path``, or None (unsaved, or another drive)."""
    if not blend_path:
        return None
    try:
        return os.path.relpath(path, os.path.dirname(blend_path))
    except ValueError:
        return None


def _remember_file(image, nutexb_path: Path, *, stat_stamp=None, file_hash=None, footer=_UNSET):
    image[SOURCE_KEY] = str(nutexb_path)
    image[STAT_KEY] = stat_stamp if stat_stamp is not None else _file_stamp(nutexb_path)
    image[FILE_HASH_KEY] = file_hash if file_hash is not None else _file_hash(nutexb_path)
    _store_relative(image, bpy.data.filepath)
    if footer is _UNSET:
        _remember_footer(image, nutexb_path)
    else:
        _store_footer(image, footer)


def remember_source_nutexb(image, nutexb_path, *, metadata=None):
    """Mark a packed ``image`` as decoded from ``nutexb_path``, as it is right now."""
    nutexb_path = Path(nutexb_path)
    if metadata is not None:
        packed_hash, stat_stamp, file_hash, footer = metadata
        image[HASH_KEY] = packed_hash if packed_hash is not None else _packed_hash(image)
        _remember_file(image, nutexb_path, stat_stamp=stat_stamp, file_hash=file_hash, footer=footer)
    else:
        image[HASH_KEY] = _packed_hash(image)
        _remember_file(image, nutexb_path)
    remember_colorspace(image)


def remember_undecoded_nutexb(image, nutexb_path, *, metadata=None):
    """Mark an empty placeholder as standing in for a .nutexb Blender could not decode.

    Some shipped files have footers the decoder rejects but the game loads fine.
    With no pixels to edit, export copies the file through while it is unchanged on disk."""
    nutexb_path = Path(nutexb_path)
    image[HASH_KEY] = ''
    if metadata is not None:
        _packed_hash_val, stat_stamp, file_hash, footer = metadata
        _remember_file(image, nutexb_path, stat_stamp=stat_stamp, file_hash=file_hash, footer=footer)
    else:
        _remember_file(image, nutexb_path)
    remember_colorspace(image)


def _store_relative(image, blend_path):
    relative = _relative_to_blend(image[SOURCE_KEY], blend_path)
    if relative is None:
        image.pop(RELATIVE_KEY, None)
    else:
        image[RELATIVE_KEY] = relative


def source_path(image) -> Path | None:
    """Where the image's source .nutexb is now: its recorded path, or failing that the same
    place relative to the .blend (for projects moved or copied elsewhere)."""
    source = image.get(SOURCE_KEY)
    if not source:
        return None
    path = Path(source)
    relative = image.get(RELATIVE_KEY)
    if not path.is_file() and relative and bpy.data.filepath:
        moved = Path(os.path.normpath(os.path.join(os.path.dirname(bpy.data.filepath), relative)))
        if moved.is_file():
            return moved
    return path


@persistent
def _store_relative_sources(blend_path, *_args):
    """Before every save, record each source .nutexb relative to where the .blend is going."""
    for image in bpy.data.images:
        if image.get(SOURCE_KEY) and not image.library:
            _store_relative(image, blend_path)


def remember_colorspace(image):
    """Accept the image's current color space as matching its source .nutexb.

    For code that sets the color space right after loading, like model import."""
    if image.get(SOURCE_KEY):
        image[COLORSPACE_KEY] = image.colorspace_settings.name


def _guess_colorspace(stem: str) -> str:
    return 'Non-Color' if stem.lower().endswith(NON_COLOR_SUFFIXES) else 'sRGB'


def load_nutexb_image(nutexb_path, image=None):
    """Decode ``nutexb_path`` into ``image`` (or a new image) and pack it.

    Replacing keeps the datablock, its name and its color space, so every
    material and node that uses it picks up the new pixels.
    """
    nutexb_path = Path(nutexb_path)
    with TemporaryDirectory(prefix='sub-nutexb-') as folder:
        png_path = Path(folder) / (nutexb_path.stem + '.png')
        convert_nutexb_to_png(nutexb_path, png_path)
        if image is None:
            image = bpy.data.images.load(str(png_path))
            image.name = nutexb_path.stem
            image.colorspace_settings.name = source_colorspace(nutexb_path) or _guess_colorspace(nutexb_path.stem)
        else:
            colorspace = image.colorspace_settings.name
            if image.packed_file is not None:
                image.unpack(method='REMOVE')
            image.source = 'FILE'
            image.filepath = str(png_path)
            image.reload()
            image.colorspace_settings.name = colorspace
        image.pack()
    remember_source_nutexb(image, nutexb_path)
    return image


def unchanged_source_nutexb(image):
    """The .nutexb to copy through on export, or None if it must be re-encoded."""
    source = image.get(SOURCE_KEY)
    if not source or image.is_dirty:
        return None
    if image.packed_file is not None:
        pixels = _packed_hash(image)
    elif image.source == 'FILE' and not image.filepath:
        pixels = ''  # still the empty placeholder for an undecodable file
    else:
        return None
    if image.colorspace_settings.name != image.get(COLORSPACE_KEY) or pixels != image.get(HASH_KEY):
        return None
    path = source_path(image)
    try:
        stamp = _file_stamp(path)
        if stamp != image.get(STAT_KEY):
            # Copies and clones get new timestamps; only different bytes mean a different file.
            if _file_hash(path) != image.get(FILE_HASH_KEY):
                return None
            try:
                image[STAT_KEY] = stamp  # skip the hash next time
            except AttributeError:
                pass  # drawing code may not write to IDs
    except OSError:
        return None
    return path


def _context_image(context):
    """The image the user is looking at: the Image Editor's, or the active image node's."""
    space = context.space_data
    if space is not None and space.type == 'IMAGE_EDITOR':
        return space.image
    node = _active_image_node(context)
    return node.image if node is not None else None


def _active_image_node(context):
    space = context.space_data
    tree = getattr(space, 'edit_tree', None) if space is not None and space.type == 'NODE_EDITOR' else None
    node = tree.nodes.active if tree is not None else None
    return node if node is not None and node.type == 'TEX_IMAGE' else None


class _NutexbFileBrowser(ImportHelper):
    filename_ext = '.nutexb'
    filter_glob: StringProperty(default='*.nutexb', options={'HIDDEN'})


class SUB_OP_open_nutexb_image(Operator, _NutexbFileBrowser):
    bl_idname = 'sub.open_nutexb_image'
    bl_label = 'Open .nutexb'
    bl_description = 'Open a Smash .nutexb texture as a Blender image. Export copies the original file through unless you paint over it'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        try:
            image = load_nutexb_image(self.filepath)
        except Exception as error:
            self.report({'ERROR'}, f'Could not read {Path(self.filepath).name}: {error}')
            return {'CANCELLED'}
        space = context.space_data
        if space is not None and space.type == 'IMAGE_EDITOR':
            space.image = image
        node = _active_image_node(context)
        if node is not None:
            node.image = image
        self.report({'INFO'}, f'Opened {Path(self.filepath).name} as "{image.name}"')
        return {'FINISHED'}


class SUB_OP_replace_image_nutexb(Operator, _NutexbFileBrowser):
    bl_idname = 'sub.replace_image_nutexb'
    bl_label = 'Replace with .nutexb'
    bl_description = "Replace this image's pixels with a Smash .nutexb texture. Everything using the image updates, and export copies the .nutexb through unless you paint over it"
    bl_options = {'REGISTER', 'UNDO'}

    image_name: StringProperty(options={'SKIP_SAVE', 'HIDDEN'})

    def _target(self, context):
        if self.image_name:
            return bpy.data.images.get(self.image_name)
        return _context_image(context)

    def invoke(self, context, event):
        if self._target(context) is None:
            self.report({'ERROR'}, 'No image to replace')
            return {'CANCELLED'}
        return super().invoke(context, event)

    def execute(self, context):
        image = self._target(context)
        if image is None:
            self.report({'ERROR'}, 'No image to replace')
            return {'CANCELLED'}
        try:
            load_nutexb_image(self.filepath, image)
        except Exception as error:
            self.report({'ERROR'}, f'Could not read {Path(self.filepath).name}: {error}')
            return {'CANCELLED'}
        self.report({'INFO'}, f'Replaced "{image.name}" with {Path(self.filepath).name}')
        return {'FINISHED'}


def _draw_nutexb_buttons(layout, image):
    row = layout.row(align=True)
    row.operator(SUB_OP_open_nutexb_image.bl_idname, icon='FILE_IMAGE')
    if image is not None:
        row.operator(SUB_OP_replace_image_nutexb.bl_idname, icon='FILE_REFRESH', text='Replace')
        source = image.get(SOURCE_KEY)
        if source:
            layout.label(text=f'Source: {Path(source).name}', icon='LINKED')


def draw_image_menu(self, context):
    self.layout.separator()
    self.layout.operator(SUB_OP_open_nutexb_image.bl_idname, icon='FILE_IMAGE')
    if _context_image(context) is not None:
        self.layout.operator(SUB_OP_replace_image_nutexb.bl_idname, icon='FILE_REFRESH')


def draw_node_properties(self, context):
    node = _active_image_node(context)
    if node is not None:
        _draw_nutexb_buttons(self.layout, node.image)


classes = (
    SUB_OP_open_nutexb_image,
    SUB_OP_replace_image_nutexb,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.IMAGE_MT_image.append(draw_image_menu)
    bpy.types.NODE_PT_active_node_properties.append(draw_node_properties)
    if _store_relative_sources not in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.append(_store_relative_sources)


def unregister():
    if _store_relative_sources in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.remove(_store_relative_sources)
    bpy.types.NODE_PT_active_node_properties.remove(draw_node_properties)
    bpy.types.IMAGE_MT_image.remove(draw_image_menu)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
