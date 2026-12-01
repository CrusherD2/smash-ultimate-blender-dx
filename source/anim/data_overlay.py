"""Native NLA for imported material and visibility overlays."""
import json

import bpy

from ..core.blender_compat import assign_action, playable_action_slot
from .fcurve_compat import get_all_action_fcurves, new_fcurve

BASE = 'SUB Material and Visibility Base'
_DEFAULTS = 'SUB Material and Visibility Defaults'
OVERLAY_PREFIX = 'SUB Data Overlay: '
_NLA_STATE = 'sub_data_overlay_nla_state'


def overlay_tracks(animation):
    return [track for track in animation.nla_tracks if track.name.startswith(OVERLAY_PREFIX)] if animation else []


def base_track(animation):
    return animation.nla_tracks.get(BASE) if animation else None


def base_action(animation):
    track = base_track(animation)
    if track is not None and not track.mute and track.strips:
        return track.strips[0].action
    return animation.action if animation else None


def _add_strip(track, action, start, *, slot=None):
    strip = track.strips.new(action.name, int(start), action)
    if hasattr(strip, 'action_slot'):
        resolved = playable_action_slot(action, track.id_data, preferred=slot)
        if resolved is not None:
            strip.action_slot = resolved
    return strip


def _preserve_unkeyed_values(data, anim, overlay, defaults):
    """NLA uses RNA defaults outside strips for channels with no other keys."""
    default_action = defaults.strips[0].action if defaults.strips else None
    keyed = {(fc.data_path, fc.array_index)
             for fc in get_all_action_fcurves(default_action, 'ARMATURE')}
    # Any unmodified NLA tracks below the defaults must keep driving their
    # own properties. The base and overlay tracks above can override defaults.
    for track in anim.nla_tracks:
        if track == defaults:
            break
        if not track.mute:
            for strip in track.strips:
                if not strip.mute:
                    keyed.update((fc.data_path, fc.array_index)
                                 for fc in get_all_action_fcurves(strip.action, 'ARMATURE'))
    for source in get_all_action_fcurves(overlay, 'ARMATURE'):
        path, index = source.data_path, source.array_index
        if (path, index) in keyed:
            continue
        value = data.path_resolve(path)
        if not isinstance(value, (int, float)):
            value = value[index]
        if default_action is None:
            default_action = bpy.data.actions.new(f'{data.name} Overlay Defaults')
        curve = new_fcurve(default_action, path, index=index, id_type='ARMATURE')
        curve.keyframe_points.insert(0, float(value))
        curve.update_autoflags(data)
    if default_action is not None and not defaults.strips:
        strip = _add_strip(defaults, default_action, 0)
        strip.extrapolation = 'HOLD'


def set_base_action(animation, action, *, slot=None):
    """Switch the SAP action below any native overlays."""
    track = base_track(animation)
    if track is None:
        assign_action(animation, action)
        return
    if animation.use_tweak_mode:
        animation.use_tweak_mode = False
    if animation.action is not None:
        assign_action(animation, None)
    if action is None:
        track.mute = True
        return
    if not track.strips or track.strips[0].action != action:
        blend, influence = animation.action_blend_type, animation.action_influence
        extrapolation = animation.action_extrapolation
        if track.strips:
            old = track.strips[0]
            blend, influence = old.blend_type, old.influence
            extrapolation = old.extrapolation
            track.strips.remove(old)
        strip = _add_strip(track, action, action.frame_range[0], slot=slot)
        strip.blend_type, strip.influence = blend, influence
        strip.extrapolation = extrapolation
        strip.frame_start_ui = action.frame_range[0]
    elif slot is not None and hasattr(track.strips[0], 'action_slot'):
        track.strips[0].action_slot = slot
    track.mute = False


def install(data, action, start):
    """Layer a timed SAP action without changing the object's motion action."""
    anim = data.animation_data_create()
    if anim.use_tweak_mode:
        anim.use_tweak_mode = False
    if base_track(anim) is None:
        action_before, slot_before = anim.action, getattr(anim, 'action_slot', None)
        # The NLA switch may previously have been off. Keep those old tracks
        # from becoming active merely because an overlay needs the stack.
        inactive = [track.name for track in anim.nla_tracks if not anim.use_nla and not track.mute]
        data[_NLA_STATE] = {'enabled': anim.use_nla, 'inactive': json.dumps(inactive)}
        for name in inactive:
            anim.nla_tracks[name].mute = True
        defaults = anim.nla_tracks.new()
        defaults.name = _DEFAULTS
        track = anim.nla_tracks.new()
        track.name = BASE
        set_base_action(anim, action_before, slot=slot_before)
    elif anim.action is not None:
        set_base_action(anim, anim.action, slot=getattr(anim, 'action_slot', None))
    defaults = anim.nla_tracks.get(_DEFAULTS)
    if defaults is not None:
        _preserve_unkeyed_values(data, anim, action, defaults)
    track = anim.nla_tracks.new()
    track.name = OVERLAY_PREFIX + action.name
    strip = _add_strip(track, action, start)
    strip.blend_type = 'REPLACE'
    strip.influence = 1.0
    strip.extrapolation = 'NOTHING'
    anim.use_nla = True
    return track


def remove(data, name):
    anim = data.animation_data
    track = anim.nla_tracks.get(name) if anim else None
    if track is None or not track.name.startswith(OVERLAY_PREFIX):
        return False
    if anim.use_tweak_mode:
        anim.use_tweak_mode = False
    anim.nla_tracks.remove(track)
    base = base_track(anim)
    if not overlay_tracks(anim) and base is not None:
        if not base.mute and base.strips:
            strip = base.strips[0]
            assign_action(anim, strip.action)
            if hasattr(strip, 'action_slot') and strip.action_slot is not None:
                anim.action_slot = strip.action_slot
            anim.action_blend_type, anim.action_influence = strip.blend_type, strip.influence
            anim.action_extrapolation = strip.extrapolation
        anim.nla_tracks.remove(base)
        defaults = anim.nla_tracks.get(_DEFAULTS)
        if defaults is not None:
            default_action = defaults.strips[0].action if defaults.strips else None
            anim.nla_tracks.remove(defaults)
            if default_action is not None and not default_action.users:
                bpy.data.actions.remove(default_action)
        previous = data.get(_NLA_STATE, {})
        required = any(not item.mute for item in anim.nla_tracks)
        for name in json.loads(previous.get('inactive', '[]')):
            old = anim.nla_tracks.get(name)
            if old is not None:
                old.mute = False
        anim.use_nla = required or bool(previous.get('enabled', True))
        if _NLA_STATE in data:
            del data[_NLA_STATE]
    return True


def mute_defaults(animation):
    track = animation.nla_tracks.get(_DEFAULTS)
    if track is not None:
        track.mute = True
