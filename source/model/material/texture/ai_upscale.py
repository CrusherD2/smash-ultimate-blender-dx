"""Optional Real-ESRGAN upscaling for Ultimate textures.

The model is not bundled in the add-on ZIP. The pinned official
``realesrgan-ncnn-vulkan`` package is downloaded on request (checked against
its SHA-256) into the add-on's local data directory. It runs as a child
process on a temporary PNG; Blender only ever sees the finished pixels.

Only colour textures go through the model by default: it invents plausible
detail, which suits albedo but corrupts normals and packed data channels.
Those get a conventional resize instead (normals are renormalized). Alpha
never goes through the model, which only handles RGB.
"""
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

import bpy
import numpy as np

from ....core.bundled_tools import ensure_runnable

_RELEASE = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/"
# Official portable builds (the macOS one is a universal arm64 + x86_64 binary).
PACKAGES = {
    'win32': ("realesrgan-ncnn-vulkan-20220424-windows.zip",
              "abc02804e17982a3be33675e4d471e91ea374e65b70167abc09e31acb412802d"),
    'linux': ("realesrgan-ncnn-vulkan-20220424-ubuntu.zip",
              "e5aa6eb131234b87c0c51f82b89390f5e3e642b7b70f2b9bbe95b6a285a40c96"),
    'darwin': ("realesrgan-ncnn-vulkan-20220424-macos.zip",
               "e0ad05580abfeb25f8d8fb55aaf7bedf552c375b5b4d9bd3c8d59764d2cc333a"),
}
_PACKAGE = PACKAGES.get(sys.platform)
URL = _RELEASE + _PACKAGE[0] if _PACKAGE else ""
HASH = _PACKAGE[1] if _PACKAGE else ""
MAX_DOWNLOAD = 128 * 1024 * 1024
MAX_SIZE = 16384
WRAP_PAD = 16
MODELS = (
    ('realesrgan-x4plus', "General Detail", "Best for realistic or mixed textures"),
    ('realesrgan-x4plus-anime', "Illustration", "Best for flat, drawn or cel-shaded textures"),
    ('realesr-animevideov3', "Fast Illustration", "Quicker, lighter illustration model"),
)

COLOR, NORMAL, DATA = 'COLOR', 'NORMAL', 'DATA'


def _data_home() -> Path:
    if sys.platform == 'win32':
        return Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir())
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Application Support'
    return Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share')


def runtime_dir() -> Path:
    base = _data_home()
    return Path(base) / 'Smash Ultimate Blender Deluxe' / 'upscalers' / 'realesrgan-20220424'


def executable(folder: Path) -> Path:
    return folder / ('realesrgan-ncnn-vulkan.exe' if sys.platform == 'win32' else 'realesrgan-ncnn-vulkan')


def installed(folder: Path | None = None) -> bool:
    folder = folder or runtime_dir()
    if not executable(folder).is_file():
        return False
    for model, _label, _description in MODELS:
        stem = 'realesr-animevideov3-x4' if model == 'realesr-animevideov3' else model
        if not all((folder / 'models' / f'{stem}.{ext}').is_file() for ext in ('bin', 'param')):
            return False
    return True


def install_unavailable_reason() -> str:
    if not URL:
        return "No official upscaler build for this platform; place realesrgan-ncnn-vulkan and its models in " + str(runtime_dir())
    if not getattr(bpy.app, 'online_access', True):
        return "Enable Allow Online Access in Preferences > System to download the upscaler"
    return ""


def download(progress=None) -> bytes:
    """The pinned package's bytes, verified. ``progress(fraction)`` is optional."""
    with urllib.request.urlopen(URL, timeout=180) as response:
        total = int(response.headers.get('Content-Length') or 0)
        data = bytearray()
        while chunk := response.read(1 << 16):
            data += chunk
            if len(data) > MAX_DOWNLOAD:
                raise RuntimeError("Upscaler download is larger than expected")
            if progress and total:
                progress(len(data) / total)
    if hashlib.sha256(data).hexdigest() != HASH:
        raise RuntimeError("Downloaded upscaler checksum does not match the pinned official package")
    return bytes(data)


def extract(data: bytes, folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    root = folder.resolve()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            target = (folder / entry.filename).resolve()
            if not target.is_relative_to(root):
                raise RuntimeError(f"Unsafe path in upscaler package: {entry.filename}")
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(entry) as source, open(target, 'wb') as destination:
                shutil.copyfileobj(source, destination)
    if not installed(folder):
        raise RuntimeError("Upscaler package is missing required files")
    ensure_runnable(executable(folder))


def install(progress=None, folder: Path | None = None):
    extract(download(progress), folder or runtime_dir())


def texture_role(slot_names, colorspace: str) -> str:
    """Normal maps (Texture4) win, then non-colour data, then colour."""
    if 'Texture4' in slot_names:
        return NORMAL
    if colorspace in {'Non-Color', 'Raw', 'Linear', 'Linear Rec.709', 'Generic Data'}:
        return DATA
    return COLOR


def _read(image) -> np.ndarray:
    """Pixels as a (height, width, 4) float32 array, bottom row first like Blender."""
    width, height = image.size
    pixels = np.empty(width * height * image.channels, dtype=np.float32)
    image.pixels.foreach_get(pixels)
    pixels = pixels.reshape(height, width, image.channels)
    if image.channels == 4:
        return pixels
    out = np.ones((height, width, 4), dtype=np.float32)
    out[..., :min(3, image.channels)] = pixels[..., :3]
    if image.channels == 1:
        out[..., 1] = out[..., 2] = pixels[..., 0]
    return out


def _write(image, pixels: np.ndarray):
    height, width = pixels.shape[:2]
    if tuple(image.size) != (width, height):
        image.scale(width, height)
    if image.channels != 4:
        pixels = pixels[..., :image.channels]
    image.pixels.foreach_set(np.ascontiguousarray(pixels, dtype=np.float32).ravel())


def _resize_axis(pixels: np.ndarray, size: int, axis: int) -> np.ndarray:
    """Linear interpolation with pixel-centre alignment and clamped edges."""
    source = pixels.shape[axis]
    position = np.clip((np.arange(size, dtype=np.float32) + 0.5) * source / size - 0.5, 0, source - 1)
    low = np.floor(position).astype(np.intp)
    high = np.minimum(low + 1, source - 1)
    shape = [1] * pixels.ndim
    shape[axis] = size
    weight = (position - low).reshape(shape)
    return np.take(pixels, low, axis=axis) * (1 - weight) + np.take(pixels, high, axis=axis) * weight


def _resized(pixels: np.ndarray, width: int, height: int) -> np.ndarray:
    # Done in numpy rather than with image.copy().scale(): a copy can lose unpacked edits.
    return _resize_axis(_resize_axis(pixels, height, 0), width, 1).astype(np.float32)


def _srgb_encode(v):
    v = np.clip(v, 0.0, 1.0)
    return np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)


def _srgb_decode(v):
    return np.where(v <= 0.04045, v / 12.92, np.power((v + 0.055) / 1.055, 2.4))


def normalize_xy(pixels: np.ndarray):
    """Keep XY normals inside the unit circle; packed B/A channels stay untouched."""
    x = pixels[..., 0] * 2 - 1
    y = pixels[..., 1] * 2 - 1
    length = np.maximum(np.sqrt(x * x + y * y), 1.0)
    pixels[..., 0] = (x / length + 1) * 0.5
    pixels[..., 1] = (y / length + 1) * 0.5


def _box_reduce(pixels: np.ndarray, factor: int) -> np.ndarray:
    height, width, channels = pixels.shape
    return pixels.reshape(height // factor, factor, width // factor, factor, channels).mean(axis=(1, 3))


def _save_png(rgb: np.ndarray, path: Path):
    height, width = rgb.shape[:2]
    temp = bpy.data.images.new('sub_upscale_input', width=width, height=height, alpha=False)
    try:
        rgba = np.ones((height, width, 4), dtype=np.float32)
        rgba[..., :3] = rgb
        temp.pixels.foreach_set(rgba.ravel())
        temp.filepath_raw = str(path)
        temp.file_format = 'PNG'
        temp.save()
    finally:
        bpy.data.images.remove(temp)


def _load_png(path: Path) -> np.ndarray:
    temp = bpy.data.images.load(str(path))
    try:
        return _read(temp)[..., :3]
    finally:
        bpy.data.images.remove(temp)


def infer(rgb: np.ndarray, model: str, wrap: bool, folder: Path | None = None) -> np.ndarray:
    """Run the model on display-referred RGB in [0, 1]; returns RGB at 4x."""
    folder = folder or runtime_dir()
    if not installed(folder):
        raise RuntimeError("Install the AI upscaler first")
    ensure_runnable(executable(folder))
    height, width = rgb.shape[:2]
    pad = WRAP_PAD if wrap else 0
    if pad:
        rgb = np.pad(rgb, ((pad, pad), (pad, pad), (0, 0)), mode='wrap')
    with tempfile.TemporaryDirectory(prefix='sub-upscale-') as scratch:
        source, result = Path(scratch) / 'input.png', Path(scratch) / 'output.png'
        _save_png(rgb, source)
        completed = subprocess.run(
            [str(executable(folder)), '-i', str(source), '-o', str(result),
             '-n', model, '-s', '4', '-t', '128', '-j', '1:1:1'],
            cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=1800,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if completed.returncode != 0 or not result.is_file():
            message = completed.stderr.decode('utf-8', 'replace')[-2000:].strip()
            raise RuntimeError(f"Real-ESRGAN failed: {message or 'no output'}")
        output = _load_png(result)
    if output.shape[:2] != (rgb.shape[0] * 4, rgb.shape[1] * 4):
        raise RuntimeError("Upscaler returned incorrect dimensions")
    return output[pad * 4:pad * 4 + height * 4, pad * 4:pad * 4 + width * 4]


def upscale_image(image, factor: int, role: str, use_ai: bool, model: str = MODELS[0][0],
                  wrap: bool = False, ai_on_data: bool = False, folder: Path | None = None) -> bool:
    """Resize ``image`` in place by 2x or 4x. Returns True when the model was used."""
    if factor not in (2, 4):
        raise ValueError("Choose 2x or 4x upscaling")
    width, height = (int(v) * factor for v in image.size)
    if width > MAX_SIZE or height > MAX_SIZE:
        raise ValueError(f"Result would be {width} x {height}; the limit is {MAX_SIZE}")
    ai = use_ai and (role == COLOR or ai_on_data)
    source = _read(image)
    if not ai:
        resized = _resized(source, width, height)
        if role == NORMAL:
            normalize_xy(resized)
        _write(image, resized)
        return False
    rgb = source[..., :3]
    # Float buffers hold scene-linear colour; the model expects display-encoded RGB.
    linear = image.is_float and role == COLOR
    if linear:
        rgb = _srgb_encode(rgb)
    output = infer(np.clip(rgb, 0, 1), model, wrap, folder)
    if factor == 2:
        output = _box_reduce(output, 2)
    if linear:
        output = _srgb_decode(output)
    result = np.empty((height, width, 4), dtype=np.float32)
    result[..., :3] = output
    result[..., 3] = np.clip(_resized(source[..., 3:], width, height)[..., 0], 0, 1)
    _write(image, result)
    return True
