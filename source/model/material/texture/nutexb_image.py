"""Open or replace Blender images straight from .nutexb files.

Blender's own file browser only loads formats it knows, so these operators
decode the .nutexb, pack the pixels into the image, and remember the file they
came from. Model import remembers its textures the same way. Export copies that
file through untouched (keeping its compression, mipmaps and layout) for as
long as the image, its color space and the file on disk are all as they were.
"""
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from bpy.props import StringProperty
from bpy.types import Operator
from bpy_extras.io_utils import ImportHelper

from .convert_nutexb_to_png import convert_nutexb_to_png

SOURCE_KEY = 'sub_source_nutexb'
HASH_KEY = 'sub_source_nutexb_hash'
COLORSPACE_KEY = 'sub_source_nutexb_colorspace'
STAT_KEY = 'sub_source_nutexb_stat'

# Name suffixes whose textures hold data rather than color.
NON_COLOR_SUFFIXES = ('_nor', '_prm')


def _packed_hash(image) -> str:
    """Hash of the packed file. Hashing ``image.pixels`` costs ~200 ms per 2K image;
    this is about four times cheaper, and edits show up as ``is_dirty`` or new bytes."""
    return hashlib.sha1(image.packed_file.data).hexdigest()


def _file_stamp(path: Path) -> str:
    stat = path.stat()
    return f'{stat.st_size}:{stat.st_mtime_ns}'


def remember_source_nutexb(image, nutexb_path):
    """Mark a packed ``image`` as decoded from ``nutexb_path``, as it is right now."""
    nutexb_path = Path(nutexb_path)
    image[SOURCE_KEY] = str(nutexb_path)
    image[HASH_KEY] = _packed_hash(image)
    image[STAT_KEY] = _file_stamp(nutexb_path)
    remember_colorspace(image)


def remember_undecoded_nutexb(image, nutexb_path):
    """Mark an empty placeholder as standing in for a .nutexb Blender could not decode.

    Some shipped files have footers the decoder rejects but the game loads fine.
    With no pixels to edit, export copies the file through while it is unchanged on disk."""
    nutexb_path = Path(nutexb_path)
    image[SOURCE_KEY] = str(nutexb_path)
    image[HASH_KEY] = ''
    image[STAT_KEY] = _file_stamp(nutexb_path)
    remember_colorspace(image)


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
            image.colorspace_settings.name = _guess_colorspace(nutexb_path.stem)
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
    path = Path(source)
    try:
        stamp = _file_stamp(path)
    except OSError:
        return None
    if (stamp != image.get(STAT_KEY)
            or image.colorspace_settings.name != image.get(COLORSPACE_KEY)
            or pixels != image.get(HASH_KEY)):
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


def unregister():
    bpy.types.NODE_PT_active_node_properties.remove(draw_node_properties)
    bpy.types.IMAGE_MT_image.remove(draw_image_menu)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
