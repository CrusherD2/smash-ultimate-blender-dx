"""Endpoint reconcile, seam visibility and tangent matching for the Loop Lab."""
import re

from mathutils import Quaternion, Vector

from ..fcurve_compat import get_all_action_fcurves, is_visibility_fcurve
from .timeline import reconcile_window, seam_correction, seam_slope_term, window_position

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
    """Keyed frames inside the fade window, plus the last frame and the one before it."""
    frames = {float(end)}
    if window >= 2:
        frames.add(float(end - 1))
    for fcurve in curves:
        for point in fcurve.keyframe_points:
            if end - window + FRAME_EPSILON < point.co.x <= end + FRAME_EPSILON:
                frames.add(round(point.co.x, 4))
    return sorted(frames)


def _write(fcurve, frame, value):
    fcurve.keyframe_points.insert(frame, value, options={'REPLACE'})


def _reconcile_scalar(fcurve, start, end, window):
    """Land the last frame on the first and match the speed leaving the first frame.

    The frame before the last is corrected so that last - before_last equals
    second - first; a Hermite curve spreads both corrections over the window.
    """
    first, last = fcurve.evaluate(start), fcurve.evaluate(end)
    delta = first - last
    speed_out = fcurve.evaluate(start + 1) - first
    before_end = (first - speed_out) - fcurve.evaluate(end - 1)
    if abs(delta) < 1e-7 and abs(before_end) < 1e-7:
        return
    slope = seam_slope_term(delta, before_end, window)
    targets = [
        (frame, fcurve.evaluate(frame) + seam_correction(delta, slope, window_position(frame, end, window)))
        for frame in _window_frames([fcurve], end, window)
    ]
    for frame, value in targets:
        _write(fcurve, frame, value)


def _shortest(quaternion):
    if quaternion.w < 0.0:
        quaternion.negate()
    return quaternion


def _reconcile_quaternion(curves, start, end, window):
    """Rotation version of _reconcile_scalar, working on the correction's exponential map."""
    def quat(frame):
        return Quaternion([fcurve.evaluate(frame) for fcurve in curves]).normalized()

    first, last = quat(start), quat(end)
    spin_out = _shortest(quat(start + 1) @ first.inverted())
    delta = _shortest(first @ last.inverted())
    wanted_before_end = spin_out.inverted() @ first
    before_end = _shortest(wanted_before_end @ quat(end - 1).inverted())
    if delta.angle < 1e-6 and before_end.angle < 1e-6:
        return
    delta_map = Vector(delta.to_exponential_map())
    slope = seam_slope_term(delta_map, Vector(before_end.to_exponential_map()), window)
    targets = []
    for frame in _window_frames(curves, end, window):
        correction = seam_correction(delta_map, slope, window_position(frame, end, window))
        targets.append((frame, Quaternion(correction) @ quat(frame)))
    for frame, value in targets:
        for fcurve, component in zip(curves, value):
            _write(fcurve, frame, component)


def reconcile_endpoints(action, bone_names, start, end, window_fraction, skip_location=()):
    """Fade each bone's last-frame error back over the end of the action.

    The last frame lands on the first and moves at the speed the first frame
    leaves with, so the seam hides both jumps and lurches. Keys at or before
    end - window are never touched, so the first frame and everything leading
    into the fade stay as authored.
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
