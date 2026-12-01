"""Paste a clipboard bitmap (or copied image path) as a packed image empty."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import bpy


# Windows clipboard formats, best first. Clipboard.GetImage() only reads the plain
# bitmap, which has no alpha, so transparent copies used to paste opaque. Image
# editors and browsers also offer the original PNG, and often a 32-bit DIBV5 that
# carries alpha; those are tried first.
WINDOWS_CLIPBOARD_SCRIPT = """$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$out = $env:SUB_CLIPBOARD_IMAGE
$data = [System.Windows.Forms.Clipboard]::GetDataObject()
if ($null -eq $data) { exit 2 }
function Get-Bytes($value) {
    if ($value -is [byte[]]) { return ,$value }
    if ($value -is [System.IO.Stream]) {
        $copy = New-Object System.IO.MemoryStream
        $value.CopyTo($copy)
        return ,$copy.ToArray()
    }
    return $null
}
foreach ($format in 'PNG', 'image/png') {
    if ($data.GetDataPresent($format)) {
        $bytes = Get-Bytes $data.GetData($format)
        if ($bytes) { [System.IO.File]::WriteAllBytes($out, $bytes); 'png'; exit 0 }
    }
}
$drop = [System.Windows.Forms.DataFormats]::FileDrop
if ($data.GetDataPresent($drop)) {
    $files = $data.GetData($drop)
    if ($files.Count -gt 0) { "file`t" + $files[0]; exit 0 }
}
$dibv5 = [System.Windows.Forms.DataFormats]::GetFormat(17).Name
if ($data.GetDataPresent($dibv5)) {
    $bytes = Get-Bytes $data.GetData($dibv5)
    if ($bytes) { [System.IO.File]::WriteAllBytes($out + '.dib', $bytes) }
}
$picture = $null
$bitmap = [System.Windows.Forms.DataFormats]::Bitmap
if ($data.GetDataPresent($bitmap)) { $picture = $data.GetData($bitmap) }
if ($null -eq $picture) {
    if (Test-Path -LiteralPath ($out + '.dib')) { 'dib'; exit 0 }
    exit 2
}
try { $picture.Save($out, [System.Drawing.Imaging.ImageFormat]::Png) }
finally { $picture.Dispose() }
'bitmap'
"""


def decode_dib_alpha(data: bytes, opaque_ok=False):
    """RGBA rows (bottom first, as Blender stores them) from a 32-bit DIB, or None.

    None means the DIB carries no usable alpha (no alpha mask, or alpha that is
    all 0 or all 255), so the plain bitmap is just as good. With ``opaque_ok``
    such a DIB is returned fully opaque instead.
    """
    import numpy as np
    if len(data) < 40:
        return None
    header, width, height = (int.from_bytes(data[o:o + 4], 'little', signed=True) for o in (0, 4, 8))
    bits = int.from_bytes(data[14:16], 'little')
    compression = int.from_bytes(data[16:20], 'little')
    if bits != 32 or compression not in (0, 3, 6) or width <= 0 or height == 0 or header < 40:
        return None
    rows = abs(height)
    size = width * rows * 4
    if header >= 56:
        masks = [int.from_bytes(data[o:o + 4], 'little') for o in (40, 44, 48, 52)]
        offset = header
    elif compression in (3, 6):
        count = 3 if compression == 3 else 4
        masks = [int.from_bytes(data[header + 4 * i:header + 4 * i + 4], 'little') for i in range(count)]
        masks += [0] * (4 - count)
        offset = header + 4 * count
    else:
        masks, offset = [0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000], header
    if compression == 0:
        masks = [0x00FF0000, 0x0000FF00, 0x000000FF, masks[3] or 0xFF000000]
    profile = int.from_bytes(data[116:120], 'little') if header >= 124 else 0
    if header >= 124 and profile == 0 and len(data) >= header + size:
        # Some writers put the three colour masks after a V5 header as well; the
        # pixels always end the block when there is no embedded colour profile.
        offset = len(data) - size
    if not all(masks[:3]) or (not masks[3] and not opaque_ok) or len(data) < offset + size:
        return None
    pixels = np.frombuffer(data, dtype='<u4', count=width * rows, offset=offset).reshape(rows, width)
    channels = []
    for mask in masks:
        if not mask:
            channels.append(np.ones(pixels.shape, dtype=np.float32))
            continue
        shift = (mask & -mask).bit_length() - 1
        channels.append(((pixels & mask) >> shift).astype(np.float32) / (mask >> shift))
    rgba = np.stack(channels, axis=-1)
    alpha = rgba[..., 3]
    if alpha.max() == 0 or alpha.min() == 1:
        if not opaque_ok:
            return None
        alpha[:] = 1
    return rgba if height > 0 else rgba[::-1]


def _save_png(rgba, destination):
    height, width = rgba.shape[:2]
    image = bpy.data.images.new('sub_clipboard_dib', width, height, alpha=True)
    try:
        image.pixels.foreach_set(rgba.astype('float32').ravel())
        image.filepath_raw = str(destination)
        image.file_format = 'PNG'
        image.save()
    finally:
        bpy.data.images.remove(image)


def _clipboard_bitmap(destination):
    """Read the OS clipboard without changing it or requiring Python packages.

    Writes a PNG to ``destination`` and returns it, or returns the path of a
    copied image file.
    """
    destination = Path(destination)
    kwargs = dict(check=True, timeout=15, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if sys.platform == 'win32':
        # STA is required by Windows Forms. Pass the path as data, not shell code.
        env = os.environ.copy()
        env['SUB_CLIPBOARD_IMAGE'] = str(destination)
        result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-STA',
                                 '-Command', WINDOWS_CLIPBOARD_SCRIPT], env=env,
                                creationflags=subprocess.CREATE_NO_WINDOW, **kwargs)
        kind, _, value = result.stdout.decode('utf-8', 'replace').strip().partition('\t')
        if kind == 'file':
            return Path(value)
        dib = destination.with_name(destination.name + '.dib')
        if dib.is_file():
            rgba = decode_dib_alpha(dib.read_bytes(), opaque_ok=kind == 'dib')
            if rgba is not None:
                _save_png(rgba, destination)
            elif kind == 'dib':
                raise RuntimeError('The clipboard image format is not supported')
        return destination
    elif sys.platform == 'darwin':
        subprocess.run(['osascript', '-e', '''on run argv
set imageData to the clipboard as «class PNGf»
set outputFile to open for access POSIX file (item 1 of argv) with write permission
try
set eof outputFile to 0
write imageData to outputFile
close access outputFile
on error messageText
close access outputFile
error messageText
end try
end run''', str(destination)], **kwargs)
    else:
        if os.environ.get('WAYLAND_DISPLAY') and shutil.which('wl-paste'):
            command = ['wl-paste', '--no-newline', '--type', 'image/png']
        elif shutil.which('xclip'):
            command = ['xclip', '-selection', 'clipboard', '-t', 'image/png', '-o']
        else:
            raise RuntimeError('Clipboard images require wl-paste or xclip on Linux; you can also copy an image file path')
        result = subprocess.run(command, **kwargs)
        destination.write_bytes(result.stdout)
    return destination


def has_transparency(image) -> bool:
    if image.channels != 4 or not all(image.size):
        return False
    import numpy as np
    pixels = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return bool(pixels[3::4].min() < 1)


def load_clipboard_image(context):
    # Blender exposes clipboard text but not bitmap pixels.
    text = context.window_manager.clipboard.strip().strip('"')
    try:
        path = Path(bpy.path.abspath(text)) if text else None
        if path is not None and path.is_file():
            image = bpy.data.images.load(str(path), check_existing=False)
            try:
                image.pack()
            except Exception:
                bpy.data.images.remove(image)
                raise
            return image
    except (OSError, ValueError):
        pass
    with tempfile.TemporaryDirectory(prefix='sub_clipboard_') as directory:
        path = Path(directory) / 'Clipboard Image.png'
        source = Path(_clipboard_bitmap(path) or path)
        image = bpy.data.images.load(str(source), check_existing=False)
        try:
            image.pack()
            if source == path:
                image.filepath = '//Clipboard Image.png'
        except Exception:
            bpy.data.images.remove(image)
            raise
        return image


class SUB_OP_image_from_clipboard(bpy.types.Operator):
    """Add the clipboard image as a packed reference at the 3D cursor"""
    bl_idname = 'sub.image_from_clipboard'
    bl_label = 'From Clipboard'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.mode == 'OBJECT' and context.collection is not None

    def execute(self, context):
        try:
            image = load_clipboard_image(context)
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            message = ('No readable image on the clipboard. Copy an image or image file path.'
                       if isinstance(exc, subprocess.CalledProcessError) else str(exc))
            self.report({'ERROR'}, message)
            return {'CANCELLED'}
        obj = None
        try:
            obj = bpy.data.objects.new('Clipboard Image', None)
            obj.empty_display_type = 'IMAGE'
            obj.data = image
            obj.empty_display_size = 5.0
            # Blend partial transparency instead of only alpha-testing it.
            obj.use_empty_image_alpha = has_transparency(image)
            obj.location = context.scene.cursor.location
            if context.region_data is not None:
                obj.rotation_euler = context.region_data.view_rotation.to_euler()
            context.collection.objects.link(obj)
            for selected in context.selected_objects:
                selected.select_set(False)
            obj.select_set(True)
            context.view_layer.objects.active = obj
        except Exception:
            if obj is not None:
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.images.remove(image)
            raise
        return {'FINISHED'}


def menu_func(self, context):
    self.layout.operator(SUB_OP_image_from_clipboard.bl_idname, text='From Clipboard', icon='PASTEDOWN')


def register():
    bpy.utils.register_class(SUB_OP_image_from_clipboard)
    bpy.types.VIEW3D_MT_image_add.append(menu_func)


def unregister():
    bpy.types.VIEW3D_MT_image_add.remove(menu_func)
    bpy.utils.unregister_class(SUB_OP_image_from_clipboard)
