"""Resize Textures: downsample, plain upscale, and the optional Real-ESRGAN path.

Run with Blender --background --factory-startup --python-exit-code 1 --python this_file.
The real-model section runs only when the shared SSBH Studio runtime is installed
(or SUB_AI_UPSCALE_RUNTIME points at an extracted package); it needs a Vulkan GPU.
"""
from pathlib import Path
fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

import io
import tempfile
import zipfile
from unittest.mock import patch

import numpy as np

ai = importlib.import_module(MODULE + '.source.model.material.texture.ai_upscale')
optimize = importlib.import_module(MODULE + '.source.model.material.texture.optimize_textures')


def image(name, width, height, rgba, colorspace='sRGB', float_buffer=False):
    img = bpy.data.images.new(name, width, height, alpha=True, float_buffer=float_buffer)
    img.colorspace_settings.name = colorspace
    img.pixels.foreach_set(np.tile(np.array(rgba, dtype=np.float32), width * height))
    img.pack()
    return img


def pixels(img):
    return ai._read(img)


# Roles: Texture4 is a normal map even when shared; Non-Color is data; otherwise colour.
assert ai.texture_role({'Texture4', 'Texture0'}, 'sRGB') == ai.NORMAL
assert ai.texture_role({'Texture6'}, 'Non-Color') == ai.DATA
assert ai.texture_role({'Texture0'}, 'sRGB') == ai.COLOR

# Normal XY renormalization leaves packed B/A alone.
p = np.array([[[1.0, 1.0, 0.27, 0.63]]], dtype=np.float32)
ai.normalize_xy(p)
assert abs((p[0, 0, 0] * 2 - 1) ** 2 + (p[0, 0, 1] * 2 - 1) ** 2 - 1) < 1e-5
assert np.allclose(p[0, 0, 2:], [0.27, 0.63])

# Plain upscale of a normal map: size changes, XY stays unit, B/A kept.
nor = image('nor', 4, 4, [1.0, 1.0, 0.25, 0.75], 'Non-Color')
assert ai.upscale_image(nor, 4, ai.NORMAL, use_ai=True) is False
assert tuple(nor.size) == (16, 16)
out = pixels(nor)
assert np.allclose((out[..., 0] * 2 - 1) ** 2 + (out[..., 1] * 2 - 1) ** 2, 1, atol=0.02)
assert np.allclose(out[..., 2], 0.25, atol=0.01) and np.allclose(out[..., 3], 0.75, atol=0.01)

# Unpacked edits survive a plain upscale (image.copy() used to drop them).
edited = bpy.data.images.new('edited', 2, 2, alpha=True)
edited.pixels.foreach_set(np.tile(np.array([0.8, 0.6, 0.4, 0.5], dtype=np.float32), 4))
ai.upscale_image(edited, 2, ai.COLOR, use_ai=False)
assert np.allclose(pixels(edited), [0.8, 0.6, 0.4, 0.5], atol=1 / 255)
ramp = ai._resized(np.array([[[0.0]], [[1.0]]], dtype=np.float32).reshape(1, 2, 1), 4, 1)
assert np.allclose(ramp[0, :, 0], [0, 0.25, 0.75, 1])

# AI path with a stand-in model: RGB comes from the model, alpha from a plain resize,
# 2x is a box reduction of the model's 4x, and float buffers round-trip through sRGB.
calls = []
def fake_infer(rgb, model, wrap, folder=None):
    calls.append((rgb.copy(), model, wrap))
    return np.repeat(np.repeat(rgb, 4, axis=0), 4, axis=1)

with patch.object(ai, 'infer', fake_infer):
    col = image('col', 4, 2, [0.5, 0.25, 0.125, 0.5])
    assert ai.upscale_image(col, 2, ai.COLOR, True, 'realesrgan-x4plus-anime', wrap=True) is True
    assert tuple(col.size) == (8, 4) and calls[-1][1:] == ('realesrgan-x4plus-anime', True)
    out = pixels(col)
    assert np.allclose(out[..., :3], [0.5, 0.25, 0.125], atol=1 / 255)
    assert np.allclose(out[..., 3], 0.5, atol=1 / 255)

    lin = image('lin', 2, 2, [0.2, 0.2, 0.2, 1.0], float_buffer=True)
    ai.upscale_image(lin, 4, ai.COLOR, True)
    assert abs(calls[-1][0][0, 0, 0] - float(ai._srgb_encode(0.2))) < 1e-4
    assert np.allclose(pixels(lin)[..., 0], 0.2, atol=1e-4)

    # Data maps skip the model unless forced.
    before = len(calls)
    prm = image('prm', 2, 2, [0.1, 0.9, 0.5, 1.0], 'Non-Color')
    assert ai.upscale_image(prm, 2, ai.DATA, True) is False and len(calls) == before
    assert ai.upscale_image(prm, 2, ai.DATA, True, ai_on_data=True) is True and len(calls) == before + 1

try:
    ai.upscale_image(image('big', 8192, 4, [0, 0, 0, 1]), 4, ai.COLOR, False)
    raise AssertionError("oversized upscale was allowed")
except ValueError:
    pass

# Package extraction refuses paths that escape the folder, and validates contents.
with tempfile.TemporaryDirectory() as folder:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        archive.writestr('../evil.txt', 'x')
    try:
        ai.extract(buffer.getvalue(), Path(folder) / 'rt')
        raise AssertionError("unsafe archive was extracted")
    except RuntimeError as error:
        assert 'Unsafe' in str(error)
    assert not (Path(folder) / 'evil.txt').exists()

# The operator: one colour, one normal map, one shared image; mixed modes.
bpy.ops.mesh.primitive_cube_add()
mesh = bpy.context.object
material = bpy.data.materials.new('mat_body')
material.sub_matl_data.shader_label = 'SFX_PBS_0100000008008269_opaque'
mesh.data.materials.append(material)
albedo = image('albedo', 4, 4, [0.6, 0.3, 0.1, 1.0])
normal = image('normal', 8, 8, [0.5, 0.5, 1.0, 1.0], 'Non-Color')
for param, img in (('Texture0', albedo), ('Texture4', normal), ('Texture5', albedo)):
    slot = material.sub_matl_data.textures.add()
    slot.param_id_name = param
    slot.node_name = param
    slot.image = img

def entry(name, **fields):
    # Passing a collection to an operator needs every property spelled out.
    item = {'name': name, 'image_name': name, 'role': ai.COLOR, 'selected': True,
            'mode': 'DOWN', 'steps': 1, 'factor': '2'}
    item.update(fields)
    return item


roles = {img.name: role for img, role in optimize._texture_roles(material)}
assert roles == {'albedo': ai.COLOR, 'normal': ai.NORMAL}

with patch.object(ai, 'infer', fake_infer), patch.object(ai, 'installed', lambda folder=None: True):
    calls.clear()
    result = bpy.ops.sub.optimize_textures(textures=[
        entry('albedo', mode='UP', factor='4'),
        entry('normal', role=ai.NORMAL, steps=2),
    ])
assert result == {'FINISHED'}
assert tuple(albedo.size) == (16, 16) and tuple(normal.size) == (2, 2)
assert len(calls) == 1 and albedo.packed_file is not None

# Without the runtime, AI requests fall back to a plain resize.
with patch.object(ai, 'installed', lambda folder=None: False):
    assert bpy.ops.sub.optimize_textures(textures=[
        entry('albedo', mode='UP'),
    ]) == {'FINISHED'}
assert tuple(albedo.size) == (32, 32)

# Downsample default (no explicit list) still halves everything once.
assert bpy.ops.sub.optimize_textures() == {'FINISHED'}
assert tuple(albedo.size) == (16, 16) and tuple(normal.size) == (1, 1)

runtime = Path(os.environ.get('SUB_AI_UPSCALE_RUNTIME') or ai.runtime_dir())
if ai.installed(runtime):
    for model, _label, _description in ai.MODELS:
        real = image('real_' + model, 8, 8, [0.8, 0.4, 0.2, 0.5])
        checker = pixels(real)
        checker[::2, ::2, :3] = 0.1
        ai._write(real, checker)
        assert ai.upscale_image(real, 2, ai.COLOR, True, model, wrap=True, folder=runtime) is True
        assert tuple(real.size) == (16, 16)
        out = pixels(real)
        assert np.allclose(out[..., 3], 0.5, atol=0.01), model
        assert out[..., 0].max() > 0.3, model
    print("real Real-ESRGAN models: OK")
else:
    print("SKIP real Real-ESRGAN run: runtime not installed at", runtime)

print("test_ai_upscale_blender: OK")
