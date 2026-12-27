"""What Smash Viewport needs from the Stage Tools to light and grade the scene like the game."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import NamedTuple

from . import shpcanim

SHPC_ROLES = ("stage", "chara")
SHPC_ROLE_KEY = "sub_stage_shpc_role"
# On an edited grid that belongs to a look that isn't shown.
GRID_OFF_KEY = "sub_stage_shpc_off"
_NEUTRAL = (1.0, 1.0, 1.0, 0.0, 0.0, 0.0, 1.0, 1.0)


class StageLook(NamedTuple):
    # .shpcanim files and color corrections: for stage models, then for fighters and items.
    ambient: tuple = ("", "")
    ambient_stamp: tuple = (0, 0)
    correction: tuple = (None, None)
    bloom: bool = True
    background: tuple | None = None


_cache = (None, StageLook())
_param_cache = {}
_grid_cache = {}


def _pyprc():
    from ...dependencies import pyprc
    return pyprc


def shpc_role(root) -> str:
    """What a grid lights. Grids imported on their own are told apart by their file name."""
    role = root.get(SHPC_ROLE_KEY)
    if role in SHPC_ROLES:
        return role
    stem = Path(root.get("sub_shpc_source") or root.name).stem.lower()
    return "stage" if "stage" in stem else "chara"


def _hash(name) -> int:
    return _pyprc().hash(name).value


def read_color_corrections(path):
    """(whole image, fighters) gain rgb, offset rgb, saturation, contrast of a .stprm, or None."""
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return (None, None)
    cached = _param_cache.get(path)
    if cached is not None and cached[0] == stamp:
        return cached[1]
    result = []
    try:
        values = {key.value: child for key, child in list(_pyprc().param(str(path)))}
    except Exception:
        values = {}
    for prefix in ("stage_color_correction_", "chara_color_correction_"):
        names = ("gain_r", "gain_g", "gain_b", "offset_r", "offset_g", "offset_b", "saturation", "contrast")
        try:
            on = values[_hash(prefix + "enabled")].value is True
            numbers = tuple(float(values[_hash(prefix + name)].value) for name in names)
            result.append(numbers if on and numbers != _NEUTRAL else None)
        except (KeyError, TypeError, ValueError):
            result.append(None)
    _param_cache.clear()
    _param_cache[path] = (stamp, tuple(result))
    return _param_cache[path][1]


def _render_param_values(scene):
    """(bloom, background) from the Render Params table, edits included."""
    rows = getattr(scene, "sub_stage_render_params", None)
    if not rows:
        return True, None
    glare = f"h{_hash('glare_param')}/h{_hash('rate_')}"
    colors = {f"h{_hash('clear_color')}/h{_hash(channel)}": channel for channel in "rgb"}
    bloom, background = True, {}
    for row in rows:
        if row.key == glare:
            bloom = row.float_value > 0.0
        elif row.key in colors:
            background[colors[row.key]] = min(max(row.float_value, 0.0), 1.0)
    return bloom, tuple(background[c] for c in "rgb") if len(background) == 3 else None


def _grid_file(root):
    """(file, stamp) of an ambient grid: its own file, or a temporary one with the edits."""
    source = root.get("sub_shpc_source") or ""
    settings = getattr(root, "sub_shpc", None)
    painted = b""
    if settings is not None and settings.use_vertex_colors:
        mesh = shpcanim.find_shpc_mesh(root)
        attribute = mesh.data.color_attributes.get("Col") if mesh is not None else None
        if attribute is not None:
            import numpy as np
            colors = np.empty(len(attribute.data) * 4, dtype=np.float32)
            attribute.data.foreach_get("color", colors)
            painted = colors.tobytes()
    text = shpcanim.grid_text(root)
    stamp = hash((source, text, painted,
                  (settings.intensity, *settings.tint) if settings is not None else ()))
    cached = _grid_cache.get(root.name)
    if cached is not None and cached[1] == stamp:
        return cached
    path = source
    if shpcanim.shpc_changed(root) or not os.path.isfile(source):
        import bpy
        name = hashlib.sha1(root.name.encode("utf-8")).hexdigest()[:12]
        path = os.path.join(bpy.app.tempdir or os.path.dirname(source), f"smash_ambient_{name}.shpcanim")
        try:
            shpcanim.write_edited_grid(root, path)
        except Exception:
            path = ""
    _grid_cache[root.name] = (path, stamp)
    return _grid_cache[root.name]


def stage_look(scene, serial=None, playing=False) -> StageLook:
    """The stage look of ``scene``. ``serial`` changes with every edit; playback changes nothing here."""
    global _cache
    ssp = getattr(scene, "sub_scene_properties", None)
    if ssp is None:
        return StageLook()
    key = (scene.name, ssp.stage_param_path, ssp.stage_background, scene.sub_stage_render_params_source)
    if _cache[0] is not None and _cache[0][1] == key and (playing or (serial is not None and _cache[0][0] == serial)):
        return _cache[1]
    ambient = {}
    for obj in scene.objects:
        if obj.type == "EMPTY" and obj.get(shpcanim.ROOT_MARKER) and not obj.get(GRID_OFF_KEY):
            ambient.setdefault(shpc_role(obj), _grid_file(obj))
    files = [ambient.get(role, ("", 0)) for role in SHPC_ROLES]
    bloom, background = _render_param_values(scene)
    look = StageLook(
        tuple(path for path, _stamp in files), tuple(stamp for _path, stamp in files),
        read_color_corrections(ssp.stage_param_path) if ssp.stage_param_path else (None, None),
        bloom, background if ssp.stage_background else None)
    _cache = ((serial, key), look)
    return look


def clear_cache():
    global _cache
    _cache = (None, StageLook())
    _grid_cache.clear()
