"""Endpoint reconcile, seam visibility and tangent matching for the Loop Lab."""
import re

from mathutils import Quaternion

from ..fcurve_compat import get_all_action_fcurves, is_visibility_fcurve
from .timeline import reconcile_weight, reconcile_window

_BONE_PATH = re.compile(
    r'^pose\.bones\["(.+)"\]\.(location|rotation_quaternion|rotation_euler|scale)$')
FRAME_EPSILON = 1e-3
SLOPE_STEP = 0.01


def _bone_channels(action):
    """(bone, property) -> {array_index: fcurve}."""
    channels = {}
    for fcurve in get_all_action_fcurves(action, id_type='OBJECT'):
        match = _BONE_PATH.match(fcurve.data_path)
        if match:
            channels.setdefault((match.group(1), match.group(2)), {})[fcurve.array_index] = fcurve
    return channels


def _window_frames(curves, end, window):
    frames = {float(end)}
    for fcurve in curves:
        for point in fcurve.keyframe_points:
            if end - window + FRAME_EPSILON < point.co.x <= end + FRAME_EPSILON:
                frames.add(round(point.co.x, 4))
    return sorted(frames)


def _write(fcurve, frame, value):
    fcurve.keyframe_points.insert(frame, value, options={'REPLACE'})


def _reconcile_scalar(fcurve, start, end, window):
    delta = fcurve.evaluate(start) - fcurve.evaluate(end)
    if abs(delta) < 1e-7:
        return
    targets = [(frame, fcurve.evaluate(frame) + reconcile_weight(frame, end, window) * delta)
               for frame in _window_frames([fcurve], end, window)]
    for frame, value in targets:
        _write(fcurve, frame, value)


def _reconcile_quaternion(curves, start, end, window):
    def quat(frame):
        return Quaternion([fcurve.evaluate(frame) for fcurve in curves])

    first, last = quat(start).normalized(), quat(end).normalized()
    if first.dot(last) < 0.0:
        last.negate()
    delta = first @ last.inverted()
    if delta.angle < 1e-6:
        return
    identity = Quaternion()
    targets = [
        (frame, identity.slerp(delta, reconcile_weight(frame, end, window)) @ quat(frame))
        for frame in _window_frames(curves, end, window)
    ]
    for frame, value in targets:
        for fcurve, component in zip(curves, value):
            _write(fcurve, frame, component)


def reconcile_endpoints(action, bone_names, start, end, window_fraction, skip_location=()):
    """Fade each bone's last-frame error back over the end of the action.

    Keys at or before end - window are never touched, so the first frame and
    everything leading into the fade stay as authored.
    """
    window = reconcile_window(start, end, window_fraction)
    channels = _bone_channels(action)
    changed, skipped = [], []
    for name in bone_names:
        props = {prop: curves for (bone, prop), curves in channels.items()
                 if bone == name and not (prop == 'location' and name in skip_location)}
        if not props:
            skipped.append(name)
            continue
        for prop, curves in props.items():
            if prop == 'rotation_quaternion':
                if len(curves) == 4:
                    _reconcile_quaternion([curves[index] for index in range(4)], start, end, window)
            else:
                for fcurve in curves.values():
                    _reconcile_scalar(fcurve, start, end, window)
        changed.append(name)
    for curves in channels.values():
        for fcurve in curves.values():
            fcurve.update()
    return changed, skipped


def match_visibility(sap_action, start, end):
    if sap_action is None:
        return 0
    count = 0
    for fcurve in get_all_action_fcurves(sap_action, id_type='ARMATURE'):
        if not is_visibility_fcurve(fcurve):
            continue
        value = fcurve.evaluate(start)
        if abs(fcurve.evaluate(end) - value) < 0.5:
            continue
        point = fcurve.keyframe_points.insert(end, value, options={'REPLACE'})
        point.interpolation = 'CONSTANT'
        fcurve.update()
        count += 1
    return count


def match_tangents(action, start, end, id_type='OBJECT'):
    """Give each Bezier curve the same slope leaving the first key and entering the last."""
    count = 0
    for fcurve in get_all_action_fcurves(action, id_type=id_type):
        if is_visibility_fcurve(fcurve) or len(fcurve.keyframe_points) < 2:
            continue
        points = sorted(fcurve.keyframe_points, key=lambda point: point.co.x)
        first, last = points[0], points[-1]
        if abs(first.co.x - start) > FRAME_EPSILON or abs(last.co.x - end) > FRAME_EPSILON:
            continue
        if first.interpolation != 'BEZIER' or points[-2].interpolation != 'BEZIER':
            continue
        out_slope = (fcurve.evaluate(start + SLOPE_STEP) - fcurve.evaluate(start)) / SLOPE_STEP
        in_slope = (fcurve.evaluate(end) - fcurve.evaluate(end - SLOPE_STEP)) / SLOPE_STEP
        slope = (out_slope + in_slope) / 2.0
        _set_slope(first, slope, (points[1].co.x - first.co.x) / 3.0)
        _set_slope(last, slope, (last.co.x - points[-2].co.x) / 3.0)
        fcurve.update()
        count += 1
    return count


def _set_slope(point, slope, fallback_length):
    """Aligned handles along slope, keeping each side's horizontal length."""
    x, y = point.co
    right = max(point.handle_right.x - x, fallback_length)
    left = max(x - point.handle_left.x, fallback_length)
    point.handle_left_type = 'ALIGNED'
    point.handle_right_type = 'ALIGNED'
    point.handle_right = (x + right, y + slope * right)
    point.handle_left = (x - left, y - slope * left)
