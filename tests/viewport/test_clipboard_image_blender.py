"""Clipboard import packs pixels, places the empty, and cleans temporary files."""
from pathlib import Path
import importlib
import shutil
import tempfile
from unittest.mock import patch
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
clipboard = importlib.import_module(MODULE + '.source.viewport.clipboard_image')
with tempfile.TemporaryDirectory() as directory:
    source = Path(directory) / 'source.png'
    image = bpy.data.images.new('source', width=2, height=2, alpha=True)
    image.pixels[:] = [1, 0, 0, 1] * 4
    image.filepath_raw = str(source)
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)
    import struct
    import numpy as np

    def alphas(path):
        loaded = bpy.data.images.load(str(path), check_existing=False)
        try:
            values = np.empty(len(loaded.pixels), dtype=np.float32)
            loaded.pixels.foreach_get(values)
            return values.reshape(-1, 4)
        finally:
            bpy.data.images.remove(loaded)

    # A 2x2 PNG with a transparent, a half-transparent and two opaque pixels.
    transparent_png = Path(directory) / 'transparent.png'
    image = bpy.data.images.new('transparent', width=2, height=2, alpha=True)
    image.pixels[:] = [1, 0, 0, 0, 0, 1, 0, 0.5, 0, 0, 1, 1, 1, 1, 1, 1]
    image.filepath_raw = str(transparent_png)
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)

    def dibv5(pixels_bgra, width, height, extra_masks=False):
        header = struct.pack('<IiiHHIIiiII', 124, width, height, 1, 32, 3,
                             len(pixels_bgra), 2835, 2835, 0, 0)
        header += struct.pack('<IIII', 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
        header += b'BGRs' + bytes(36) + bytes(12) + struct.pack('<IIII', 4, 0, 0, 0)
        assert len(header) == 124
        masks = struct.pack('<III', 0x00FF0000, 0x0000FF00, 0x000000FF) if extra_masks else b''
        return header + masks + pixels_bgra

    # Bottom-up rows: (blue, a=0), (red, a=128) / (green, 255), (white, 255).
    bottom_up = bytes([255, 0, 0, 0, 0, 0, 255, 128, 0, 255, 0, 255, 255, 255, 255, 255])
    for extra in (False, True):
        rgba = clipboard.decode_dib_alpha(dibv5(bottom_up, 2, 2, extra), False)
        assert rgba.shape == (2, 2, 4)
        assert np.allclose(rgba[0, 0], [0, 0, 1, 0]) and np.allclose(rgba[0, 1], [1, 0, 0, 128 / 255])
        assert np.allclose(rgba[1, 0], [0, 1, 0, 1])
    top_down = clipboard.decode_dib_alpha(dibv5(bottom_up, 2, -2), False)
    assert np.allclose(top_down[1, 0], [0, 0, 1, 0])
    # Plain BITMAPINFOHEADER with BI_BITFIELDS masks after the header.
    v3 = struct.pack('<IiiHHIIiiII', 40, 2, 2, 1, 32, 6, 16, 0, 0, 0, 0)
    v3 += struct.pack('<IIII', 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    assert np.allclose(clipboard.decode_dib_alpha(v3 + bottom_up)[0, 1, 3], 128 / 255)
    # Alpha that is all zero means "unused": no alpha unless an image is required.
    unused = bytes([9, 9, 9, 0]) * 4
    assert clipboard.decode_dib_alpha(dibv5(unused, 2, 2)) is None
    assert np.allclose(clipboard.decode_dib_alpha(dibv5(unused, 2, 2), opaque_ok=True)[..., 3], 1)
    assert clipboard.decode_dib_alpha(struct.pack('<IiiHHI', 40, 2, 2, 1, 24, 0) + bytes(40)) is None

    if clipboard.sys.platform == 'win32':
        # Run the real PowerShell script against synthetic clipboard contents.
        # Only the clipboard read is substituted; no system clipboard mutation.
        run = clipboard.subprocess.run
        dib_path = Path(directory) / 'clip.dib'
        dib_path.write_bytes(dibv5(bottom_up, 2, 2))
        sets = {
            'png': f"$d.SetData('PNG', $false, [System.IO.MemoryStream]::new([System.IO.File]::ReadAllBytes('{transparent_png}')))",
            'dib': (f"$d.SetData([System.Windows.Forms.DataFormats]::GetFormat(17).Name, $false, "
                    f"[System.IO.MemoryStream]::new([System.IO.File]::ReadAllBytes('{dib_path}')));"
                    "$d.SetData([System.Windows.Forms.DataFormats]::Bitmap, $false, [System.Drawing.Bitmap]::new(2, 2))"),
            'dib_only': (f"$d.SetData([System.Windows.Forms.DataFormats]::GetFormat(17).Name, $false, "
                         f"[System.IO.MemoryStream]::new([System.IO.File]::ReadAllBytes('{dib_path}')))"),
            'bitmap': "$d.SetData([System.Windows.Forms.DataFormats]::Bitmap, $false, [System.Drawing.Bitmap]::new(2, 2))",
            'file': f"$d.SetData([System.Windows.Forms.DataFormats]::FileDrop, [string[]]@('{transparent_png}'))",
        }

        def synthetic(case):
            def fake_run(command, **kwargs):
                command = list(command)
                assert '[System.Windows.Forms.Clipboard]::GetDataObject()' in command[-1]
                command[-1] = command[-1].replace(
                    '[System.Windows.Forms.Clipboard]::GetDataObject()',
                    '& { $d = [System.Windows.Forms.DataObject]::new(); ' + sets[case] + '; $d }')
                return run(command, **kwargs)
            return fake_run

        for case in sets:
            native_path = Path(directory) / f'native_{case}.png'
            with patch.object(clipboard.subprocess, 'run', synthetic(case)):
                result = clipboard._clipboard_bitmap(native_path)
            if case == 'file':
                assert result == transparent_png, result
                continue
            assert result == native_path and native_path.read_bytes().startswith(b'\x89PNG\r\n\x1a\n'), case
            alpha = sorted(alphas(native_path)[:, 3].round(2))
            expected = {'png': [0, 0.5, 1, 1], 'dib': [0, 0.5, 1, 1], 'dib_only': [0, 0.5, 1, 1],
                        'bitmap': None}[case]
            if expected:
                assert alpha == expected, (case, alpha)
    paths = []
    def capture(path):
        paths.append(path)
        shutil.copyfile(source, path)
    # Stand in for the OS clipboard, leaving the user's clipboard untouched.
    from types import SimpleNamespace
    context = SimpleNamespace(window_manager=SimpleNamespace(clipboard=''))
    with patch.object(clipboard, '_clipboard_bitmap', capture):
        image = clipboard.load_clipboard_image(context)
    assert image.packed_file and tuple(image.size) == (2, 2)
    assert not paths[0].exists()
    bpy.context.scene.cursor.location = (1, 2, 3)
    with patch.object(clipboard, 'load_clipboard_image', return_value=image):
        assert bpy.ops.sub.image_from_clipboard() == {'FINISHED'}
    obj = bpy.context.object
    assert obj.type == 'EMPTY' and obj.empty_display_type == 'IMAGE'
    assert obj.data == image and tuple(obj.location) == (1, 2, 3)
    assert not obj.use_empty_image_alpha  # opaque source
    see_through = bpy.data.images.load(str(transparent_png), check_existing=False)
    with patch.object(clipboard, 'load_clipboard_image', return_value=see_through):
        assert bpy.ops.sub.image_from_clipboard() == {'FINISHED'}
    assert bpy.context.object.use_empty_image_alpha
    context.window_manager.clipboard = str(source)
    copied = clipboard.load_clipboard_image(context)
    assert copied.packed_file and tuple(copied.size) == (2, 2)
    count = len(bpy.data.objects)
    operator = SimpleNamespace(report=lambda *args: None)
    with patch.object(clipboard, 'load_clipboard_image', side_effect=RuntimeError('Empty clipboard')):
        assert clipboard.SUB_OP_image_from_clipboard.execute(operator, bpy.context) == {'CANCELLED'}
    assert len(bpy.data.objects) == count
addon_utils.disable(MODULE, default_set=False, handle_error=on_error)
assert not errors, errors
print('CLIPBOARD IMAGE PASSED')
