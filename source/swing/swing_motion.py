"""Resolve swingblend inputs from Blender's playing animation."""
from functools import lru_cache
import math
from pathlib import Path
import re

import bpy

from ..anim import motion_list
from ..anim.layers.anim_layers_compat import viewport_driving_action
from .swing_native import SwingPhysicsError


def _path(value):
    return Path(bpy.path.abspath(value)) if value else None


@lru_cache(maxsize=16)
def _list_index(path, _revision):
    doc = motion_list.load(path)
    index = {}
    for key, motion in doc['list'].items():
        for animation in motion['animations']:
            name = motion_list.hash40(animation['name'])
            index.setdefault(name, set()).add(motion_list.hash40(key))
    return index


@lru_cache(maxsize=8)
def _read_blend(path, _revision):
    try:
        return path.read_bytes()
    except OSError as error:
        raise SwingPhysicsError(f'Could not read {path}: {error}') from error


def _playing_animation(armature, frame):
    ad = armature.animation_data
    if ad is None:
        return None, (), None
    active = (ad.action.as_pointer(), getattr(ad.action_slot, 'handle', 0)) if ad.action else ()
    if not ad.use_nla:
        return ad.action, (active, ()), None
    tracks = [track for track in ad.nla_tracks if not track.mute]
    if any(track.is_solo for track in tracks):
        tracks = [track for track in tracks if track.is_solo]
    strips = [strip for track in tracks for strip in track.strips
              if strip.action and not strip.mute and strip.frame_start <= frame <= strip.frame_end]
    sources = (active, tuple((strip.as_pointer(), strip.action.as_pointer(),
                             getattr(strip.action_slot, 'handle', 0), strip.frame_start, strip.frame_end)
                            for strip in strips))
    action, slot = viewport_driving_action(armature)
    strip = next((strip for strip in strips if strip.action == action and strip.action_slot == slot), None)
    if not ad.action and strips and strip is None:
        strip = strips[0]
        action = strip.action
    return action, sources, strip


def _clip_timing(action, strip):
    """Map evaluated scene frames to the original clip's authored frame units."""
    if action is None:
        return (lambda _frame: 0.), 0., ()
    origin, finish = map(float, action.frame_range)
    duration = max(0., finish - origin)
    if strip is None:
        return (lambda frame: max(0., min(duration, frame - origin))), duration, (origin, finish)

    start, end = strip.frame_start, strip.frame_end
    clip_start, clip_end = strip.action_frame_start, strip.action_frame_end
    length = clip_end - clip_start
    scale = max(strip.scale, 1e-6)
    reverse, repeat = strip.use_reverse, strip.repeat
    animated = strip.use_animated_time
    cyclic = strip.use_animated_time_cyclic
    time_curve = next((curve for curve in strip.fcurves if curve.data_path == 'strip_time' and not curve.mute), None) if animated else None

    def frame_in_clip(frame):
        if animated:
            source = time_curve.evaluate(frame) if time_curve is not None else strip.strip_time
            if cyclic and length > 0.:
                source = clip_start + (source - clip_start) % length
        else:
            elapsed = (max(start, min(frame, end)) - start) / scale
            if length <= 0.:
                source = clip_start
            elif frame >= end and math.isclose(repeat, round(repeat), abs_tol=1e-6):
                source = clip_start if reverse else clip_end
            else:
                phase = elapsed % length
                source = clip_end - phase if reverse else clip_start + phase
        return max(0., min(duration, source - origin))

    timing = (origin, finish, start, end, clip_start, clip_end, scale, reverse, repeat, animated, cyclic)
    return frame_in_clip, duration, timing


def motion_cache_key(scene, armature, swing_path=None):
    """Cheap in-memory key for motion_source inputs, performing no filesystem I/O."""
    frame = float(scene.frame_current_final)
    action, sources, strip = _playing_animation(armature, frame)
    if action is not None:
        origin, finish = action.frame_range
        action_info = (
            action.as_pointer(),
            action.name,
            action.get('sub_anim_source_path', ''),
            float(origin),
            float(finish),
        )
    else:
        action_info = None
    if strip is not None:
        strip_info = (
            strip.as_pointer(),
            strip.frame_start,
            strip.frame_end,
            strip.action_frame_start,
            strip.action_frame_end,
            strip.scale,
            strip.use_reverse,
            strip.repeat,
            strip.use_animated_time,
            strip.use_animated_time_cyclic,
        )
    else:
        strip_info = None
    folder_prop = scene.sub_scene_properties.animation_import_folder_path
    swing_src = str(swing_path) if swing_path is not None else armature.data.sub_swing_data.source_path
    return (sources, action_info, strip_info, folder_prop, swing_src)


def motion_source(scene, armature, swing_path=None):
    """Return motion hash, companion bytes, animation identity, frame mapping and clip duration."""
    frame = float(scene.frame_current_final)
    action, key, strip = _playing_animation(armature, frame)
    action_path = _path(action.get('sub_anim_source_path', '')) if action else None
    folder = (action_path.parent if action_path else
              _path(scene.sub_scene_properties.animation_import_folder_path))
    if swing_path is None:
        swing_path = _path(armature.data.sub_swing_data.source_path)
    candidates = []
    if swing_path is not None:
        candidates.append(swing_path.with_name('swingblend.prc'))
    if folder is not None:
        candidates.append(folder / 'swingblend.prc')
    blend = None
    for candidate in candidates:
        try:
            revision = candidate.stat().st_mtime_ns
        except FileNotFoundError:
            continue
        except OSError as error:
            raise SwingPhysicsError(f'Could not read {candidate}: {error}') from error
        blend = _read_blend(candidate, revision)
        break

    name = action_path.name if action_path else re.sub(r'\.\d{3}$', '', action.name) if action else ''
    stem = name.lower().removesuffix('.nuanmb').removesuffix('.rawanim')
    motion = motion_list.hash40(stem or 'default')
    if folder is not None and stem:
        try:
            paths = motion_list.discover(folder / (stem + '.nuanmb'))
            if paths:
                path = paths[0]
                keys = _list_index(path, path.stat().st_mtime_ns).get(
                    motion_list.hash40(stem + '.nuanmb'), (),
                )
                if len(keys) == 1:
                    motion = next(iter(keys))
        except (OSError, ValueError):
            # Fall back to the animation stem when a motion key cannot be resolved.
            pass

    clip_frame, duration, timing = _clip_timing(action, strip)
    key = (key, str(action_path), str(folder), motion, timing)
    return motion, blend, key, clip_frame, duration
