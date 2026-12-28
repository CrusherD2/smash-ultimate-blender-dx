"""Pruning the cache of converted textures keeps the ones an import is about to load."""
from pathlib import Path
import hashlib
import importlib
import os
import tempfile
import time

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))
materials = importlib.import_module(MODULE + '.source.model.material.create_blender_materials_from_matl')

with tempfile.TemporaryDirectory() as work:
    cache = materials._NUTEXB_PNG_CACHE_DIR = Path(work) / 'cache'
    cache.mkdir()
    limit = materials._NUTEXB_CACHE_MAX_FILES
    hour_ago = time.time() - 3600

    def cached(name, used):
        path = cache / f'{name}.png'
        path.write_bytes(b'png')
        os.utime(path, (used, used))
        return path

    # Converted long ago, and used again now.
    nutexb = Path(work) / 'texture.nutexb'
    nutexb.write_bytes(b'texture')
    reused = cached(hashlib.sha1(b'texture').hexdigest(), 0)
    error, _metadata, png, should_unlink = materials._convert_one_nutexb(nutexb, Path(work) / 'unused.png')
    assert error is None and png == reused and not should_unlink

    for index in range(limit):
        cached(f'old{index}', hour_ago + index)
    materials._prune_nutexb_cache_if_needed(cache)
    left = {path.stem for path in cache.iterdir()}
    assert reused.stem in left and len(left) == limit * 3 // 4
    assert 'old0' not in left and f'old{limit - 1}' in left

    # More new files than the limit are all kept.
    for index in range(limit):
        cached(f'new{index}', time.time())
    materials._prune_nutexb_cache_if_needed(cache)
    left = {path.stem for path in cache.iterdir()}
    assert reused.stem in left and len(left) == limit + 1

print('Texture cache test passed')
