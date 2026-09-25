"""Preview frame plans, blend and reconcile weights, transition presets.

Pure Python (no bpy / mathutils / relative imports) so it can be unit tested
outside Blender. Quaternions are (w, x, y, z) tuples.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import re


def cycle_source_frames(start, end, cycles):
    """Source frame for each preview frame; the duplicate seam frame is skipped."""
    frames = list(range(start, end + 1))
    for _ in range(cycles - 1):
        frames.extend(range(start + 1, end + 1))
    return frames


def cycle_index(offset, start, end):
    """Which repeat (0-based) the preview frame at offset belongs to."""
    length = end - start
    return 0 if offset <= length else (offset - 1) // length


def cycle_seams(start, end, cycles):
    return [start + (end - start) * index for index in range(1, cycles)]


@dataclass(frozen=True)
class TransitionFrame:
    a_frame: int | None
    b_frame: int | None
    weight: float


def blend_length(override, motion_blend, hard_cut):
    if hard_cut:
        return 0
    if override > 0:
        return override
    return max(0, motion_blend or 0)


def transition_frames(a_start, transition, b_start, b_end, blend):
    plan = [TransitionFrame(frame, None, 0.0) for frame in range(a_start, transition + 1)]
    for index, frame in enumerate(range(b_start, b_end + 1)):
        weight = 1.0 if blend <= 0 or index >= blend - 1 else (index + 1) / blend
        plan.append(TransitionFrame(transition if weight < 1.0 else None, frame, weight))
    return plan


def reconcile_window(start, end, fraction):
    return max(1, round((end - start) * fraction))


def window_position(frame, end, window):
    """0 where the fade window starts, 1 on the last frame."""
    return min(1.0, max(0.0, (frame - (end - window)) / window))


def _h01(t):
    return t * t * (3.0 - 2.0 * t)


def _h11(t):
    return t * t * (t - 1.0)


def seam_slope_term(delta, before_end, window):
    """Hermite tangent that makes the correction equal before_end one frame early.

    With the last frame corrected by delta and the frame before it by
    before_end, speed into the seam equals speed out of it.
    """
    if window < 2:
        return 0.0 * delta
    t = 1.0 - 1.0 / window
    return (before_end - delta * _h01(t)) / _h11(t)


def seam_correction(delta, slope_term, t):
    """Correction at window position t: flat at 0, delta at 1. Works on scalars or vectors."""
    return delta * _h01(t) + slope_term * _h11(t)


def lerp(a, b, w):
    return tuple(p + (q - p) * w for p, q in zip(a, b))


def _normalized(q):
    length = math.sqrt(sum(v * v for v in q)) or 1.0
    return tuple(v / length for v in q)


def slerp(q0, q1, w):
    q0, q1 = _normalized(q0), _normalized(q1)
    dot = sum(p * q for p, q in zip(q0, q1))
    if dot < 0.0:
        q1, dot = tuple(-v for v in q1), -dot
    if dot > 0.9995:
        return _normalized(lerp(q0, q1, w))
    theta = math.acos(dot)
    sin_theta = math.sin(theta)
    a = math.sin((1.0 - w) * theta) / sin_theta
    b = math.sin(w * theta) / sin_theta
    return tuple(a * p + b * q for p, q in zip(q0, q1))


PRESETS = {
    'WAIT_WALK': (('wait1', 'wait'), ('walkslow', 'walkmiddle', 'walk')),
    'WALK_DASH': (('walkfast', 'walkmiddle', 'walk'), ('dash',)),
    'DASH_RUN': (('dash',), ('run',)),
    'FALL_LANDING': (('fall',), ('landingheavy', 'landinglight', 'landing')),
    'ATTACK_WAIT': (('attack11', 'attack'), ('wait1', 'wait')),
    'AERIAL_FALL': (('attackairn', 'attackair'), ('fall', 'fallaerial')),
}
PRESET_LABELS = {
    'WAIT_WALK': 'Wait → Walk',
    'WALK_DASH': 'Walk → Dash',
    'DASH_RUN': 'Dash → Run',
    'FALL_LANDING': 'Fall → Landing',
    'ATTACK_WAIT': 'Attack → Wait',
    'AERIAL_FALL': 'Aerial → Fall',
}
_MOTION_PREFIX = re.compile(r'^[a-z]\d\d')


def _motion_stem(name):
    return _MOTION_PREFIX.sub('', name.casefold().split('.')[0])


def _usable(names):
    return sorted(
        name for name in names
        if 'looplab_preview' not in name.casefold() and not name.endswith(' SAP Data')
    )


def _pick(names, candidates):
    for candidate in candidates:
        for name in names:
            if _motion_stem(name) == candidate:
                return name
    for candidate in candidates:
        for name in names:
            if _motion_stem(name).startswith(candidate):
                return name
    return None


def pick_preset(action_names, preset):
    names = _usable(action_names)
    a_candidates, b_candidates = PRESETS[preset]
    return _pick(names, a_candidates), _pick(names, b_candidates)
