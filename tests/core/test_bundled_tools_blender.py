"""Bundled tools resolve per platform and get their execute bit back after a zip install."""
from pathlib import Path
import stat
from unittest.mock import patch

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
tools = importlib.import_module(MODULE + '.source.core.bundled_tools')
utex = importlib.import_module(MODULE + '.source.model.material.texture.convert_nutexb_to_png')
ai = importlib.import_module(MODULE + '.source.model.material.texture.ai_upscale')
components = importlib.import_module(MODULE + '.source.rig.components.component_native')

# macOS architecture folder follows platform.machine() (Rosetta reports x86_64)
for machine, folder in (('arm64', 'arm64'), ('x86_64', 'x86'), ('i386', 'x86')):
    with patch.object(tools.platform, 'machine', return_value=machine):
        assert tools.macos_arch_folder() == folder

# Every platform's ultimate_tex_cli is bundled and tracked as executable
for platform_name, machine, parts in (
    ('win32', 'AMD64', ('win', 'ultimate_tex_cli.exe')),
    ('linux', 'x86_64', ('linux', 'ultimate_tex_cli')),
    ('darwin', 'arm64', ('macos', 'arm64', 'ultimate_tex_cli')),
    ('darwin', 'x86_64', ('macos', 'x86', 'ultimate_tex_cli')),
):
    with patch.object(utex, 'platform', platform_name), \
         patch.object(tools.platform, 'machine', return_value=machine), \
         patch.object(tools, 'ensure_runnable', side_effect=lambda p: p), \
         patch.object(utex, '_ULTIMATE_TEX_PATH', None):
        path = utex.get_ultimate_tex_path()
    assert path.parts[-len(parts):] == parts, path
    assert path.is_file(), path

# A zip-extracted tool without execute bits gets them back (non-Windows only)
calls = []
target = utex.get_ultimate_tex_path()
with patch.object(tools.sys, 'platform', 'linux'), \
     patch.object(tools.os, 'chmod', side_effect=lambda p, m: calls.append(m)), \
     patch.object(tools, '_ready', set()):
    fake_stat = type('S', (), {'st_mode': stat.S_IFREG | 0o644})()
    with patch.object(Path, 'stat', return_value=fake_stat):
        tools.ensure_runnable(target)
        tools.ensure_runnable(target)  # cached: chmod only once
assert len(calls) == 1 and calls[0] & 0o111 == 0o111, calls
with patch.object(tools.sys, 'platform', 'linux'), patch.object(tools, '_ready', set()):
    try:
        tools.ensure_runnable(Path(target).with_name('missing_tool'))
        raise AssertionError('missing tool was accepted')
    except FileNotFoundError:
        pass

# Real-ESRGAN has a pinned official package for each desktop platform
assert set(ai.PACKAGES) == {'win32', 'linux', 'darwin'}
assert all(len(sha) == 64 for _name, sha in ai.PACKAGES.values())
assert ai.URL.endswith(ai.PACKAGES[sys.platform][0])

# Native component math library name follows the platform
for platform_name, name in (('win32', 'sub_ik_match_native.dll'),
                            ('linux', 'libsub_ik_match_native.so'),
                            ('darwin', 'libsub_ik_match_native.dylib')):
    with patch.object(components.sys, 'platform', platform_name):
        assert components.library_path().name == name

# Every nutexb format the add-on writes reaches the real CLI under a name it accepts
# (ultimate_tex_cli silently writes BC7Unorm for names it doesn't know).
import subprocess
import tempfile
nutexb_image = importlib.import_module(MODULE + '.source.model.material.texture.nutexb_image')
with tempfile.TemporaryDirectory(prefix='sub_utex_formats_') as folder:
    png = Path(folder) / 'src.png'
    image = bpy.data.images.new('utex_src', 6, 10, alpha=True)  # odd size: BCn must still encode
    image.filepath_raw = str(png)
    image.file_format = 'PNG'
    image.save()
    bpy.data.images.remove(image)
    for format_id, name in nutexb_image.NUTEXB_FORMATS.items():
        out = Path(folder) / f'{name}.nutexb'
        subprocess.run([str(target), str(png), str(out), '--format', utex.ultimate_tex_format(name)],
                       check=True, capture_output=True)
        written = nutexb_image.read_nutexb_footer(out)[0]
        assert written == name, (name, written)

print('BUNDLED_TOOLS_OK')
