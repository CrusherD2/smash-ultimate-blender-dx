"""Smash Viewport renders a stage's reflection cube map and color grading LUT.

Needs the gitignored .tests/stage_render fixture (a copy of a stage's normal/
folder) and a native plugin that exports the stage texture calls; skips cleanly
without either. Run with Blender --background --factory-startup
--python-exit-code 1 --python this_file.
"""
import ctypes as c
import importlib
import tempfile
from pathlib import Path
import sys
import types

import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
NORMAL = ROOT / '.tests/stage_render/normal'
# The renderer's module on its own, without enabling the add-on.
package = types.ModuleType('viewport_test')
package.__path__ = [str(ROOT / 'source/viewport')]
sys.modules['viewport_test'] = package
vp = importlib.import_module('viewport_test.smash_viewport')

name = {'win32': 'ssbh_blender_preview.dll', 'darwin': 'libssbh_blender_preview.dylib'}.get(
    sys.platform, 'libssbh_blender_preview.so')
# The newer of a local build and the packaged plugin, so an old build isn't tested by mistake.
dll = max((path for path in (
    ROOT / 'native/ssbh_blender_preview/target/release' / name,
    ROOT / 'native/bin' / name,
) if path.is_file()), key=lambda path: path.stat().st_mtime, default=None) if NORMAL.is_dir() else None
lib = vp._bind_lib(c.CDLL(str(dll))) if dll is not None else None
if not NORMAL.is_dir() or lib is None or not hasattr(lib, 'ssbh_preview_load_stage_cube_map'):
    print('STAGE VIEWPORT NATIVE SKIPPED (fixture or plugin missing)')
    raise SystemExit(0)

handle = lib.ssbh_preview_create()
assert handle, lib.ssbh_preview_last_error()


def ok(result):
    assert result == 0, lib.ssbh_preview_last_error()


SIZE = 256


def render():
    pixels = (c.c_ubyte * (SIZE * SIZE * 4))()
    w, h = c.c_uint(), c.c_uint()
    ok(lib.ssbh_preview_render_wait(handle, pixels, len(pixels), c.byref(w), c.byref(h)))
    return np.array(pixels, dtype=np.float32).reshape(SIZE, SIZE, 4)


# s10_island has a few shiny pixels that sample #replace_cubemap (Texture7).
MODEL = NORMAL / 'model/s10_island'
import sys
sys.path.insert(0, str(ROOT))
from dependencies import ssbh_data_py as ssbh
points = np.concatenate([
    np.asarray(obj.positions[0].data, dtype=np.float32)[:, :3]
    for obj in ssbh.mesh_data.read_mesh(str(MODEL / 'model.numshb')).objects
])
low, high = points.min(axis=0), points.max(axis=0)
center = Vector(((low + high) / 2).tolist())
radius = float(np.linalg.norm(high - low)) / 2

try:
    ok(lib.ssbh_preview_load_folder(handle, str(MODEL).encode()))
    ok(lib.ssbh_preview_resize(handle, SIZE, SIZE, 1))
    ok(lib.ssbh_preview_set_clear_color(handle, 0.2, 0.2, 0.2, 1))
    eye, target = center + Vector((0, radius * 0.3, radius * 2.2)), center
    world = (target - eye).to_track_quat('-Z', 'Y').to_matrix().to_4x4()
    world.translation = eye
    arr = lambda m: (c.c_float * 16)(*vp._mat4_col_major(m))
    proj = vp._GL_TO_WGPU_CLIP @ vp._perspective_rh(0.9, 1, radius * 0.01, radius * 10)
    ok(lib.ssbh_preview_set_camera(handle, arr(world.inverted()), arr(proj), (c.c_float * 4)(*eye, 1), SIZE, SIZE, 1))
    ok(lib.ssbh_preview_load_lighting(handle, str(NORMAL / 'render/light/light00.nuanmb').encode()))

    base = render()
    assert (np.abs(base[:, :, :3] - base[0, 0, :3]).sum(axis=2) > 10).sum() > 200, 'stage model not visible'

    # streetpass ships an identity grade, which must load but change nothing visible.
    ok(lib.ssbh_preview_load_color_lut(handle, str(NORMAL / 'lut/color_grading_lut.nutexb').encode()))
    assert np.abs(render() - base).mean() < 0.5
    # Inverting every data byte inverts the grade whatever the swizzle; the
    # 0xB0-byte footer stays intact.
    lut_bytes = (NORMAL / 'lut/color_grading_lut.nutexb').read_bytes()
    inverted = Path(tempfile.mkdtemp()) / 'inverted_lut.nutexb'
    inverted.write_bytes(bytes(255 - b for b in lut_bytes[:-0xB0]) + lut_bytes[-0xB0:])
    ok(lib.ssbh_preview_load_color_lut(handle, str(inverted).encode()))
    graded = render()
    lut_change = np.abs(graded - base).mean()
    assert lut_change > 5, lut_change
    # Resizing the viewport keeps the stage's grade.
    ok(lib.ssbh_preview_resize(handle, SIZE + 8, SIZE + 8, 1))
    ok(lib.ssbh_preview_resize(handle, SIZE, SIZE, 1))
    assert np.abs(render() - graded).mean() < 0.5, 'LUT lost on resize'

    ok(lib.ssbh_preview_load_stage_cube_map(handle, str(NORMAL / 'render/reflection_cubemap.nutexb').encode()))
    reflected = render()
    cube_change = np.abs(reflected - graded).max()
    assert cube_change > 5, cube_change

    ok(lib.ssbh_preview_clear_stage_cube_map(handle))
    ok(lib.ssbh_preview_clear_color_lut(handle))
    restored = render()
    assert np.abs(restored - base).mean() < 0.5, np.abs(restored - base).mean()

    if hasattr(lib, 'ssbh_preview_collect_float'):
        float_pixels = (c.c_float * (SIZE * SIZE * 4))()
        rect = (c.c_uint * 4)()
        ok(lib.ssbh_preview_submit_readback(handle))
        ok(lib.ssbh_preview_collect_float(handle, float_pixels, len(float_pixels), rect))
        assert tuple(rect) == (0, 0, SIZE, SIZE), tuple(rect)
        # The two captures submit separate frames. Allow the same sub-byte mean
        # variation as the stage render checks above.
        difference = np.abs(np.array(float_pixels).reshape(SIZE, SIZE, 4) * 255 - restored)
        assert difference.mean() < 0.5, (difference.mean(), difference.max())

    # A bad path reports an error instead of crashing.
    assert lib.ssbh_preview_load_stage_cube_map(handle, str(NORMAL / 'missing.nutexb').encode()) != 0
    print(f'STAGE VIEWPORT NATIVE PASSED (lut change {lut_change:.2f}, cube change {cube_change:.2f})')
finally:
    lib.ssbh_preview_destroy(handle)
