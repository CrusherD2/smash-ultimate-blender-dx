"""Loop-seam math for the Loop & Transition Lab.

Pure Python (no bpy / mathutils / relative imports) so it can be unit tested
outside Blender. Quaternions are (w, x, y, z) tuples.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import re

MIN_BONE_LENGTH = 0.01
_LOOP_NAME = re.compile(r'wait|idle|walk|run|dash|fall|swim|appeal|squat|guard', re.IGNORECASE)


@dataclass(frozen=True)
class BoneSample:
    loc: tuple
    rot: tuple
    scale: tuple


@dataclass
class ActionSamples:
    frames: list
    bones: dict
    bone_lengths: dict
    basis: dict = field(default_factory=dict)
    vis: dict = field(default_factory=dict)
    mat: dict = field(default_factory=dict)
    # Other animated values previews must carry, e.g. the IK/FK switches:
    # ('OBJECT' | 'ARMATURE', data_path, index) -> per-frame values.
    extra: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Thresholds:
    rot_deg: float = 5.0
    loc_ratio: float = 0.05
    scale: float = 0.05
    vel_deg: float = 3.0
    vel_loc_ratio: float = 0.03
    minor: float = 0.25
    mat_ratio: float = 0.1


@dataclass(frozen=True)
class BoneResult:
    name: str
    rot_deg: float
    loc: float
    scale: float
    vel_deg: float
    vel_loc_ratio: float
    score: float


@dataclass
class LoopReport:
    verdict: str
    bones: list
    vis_jumps: list
    mat_jumps: list

    def score_of(self, name):
        return next((result.score for result in self.bones if result.name == name), 0.0)


def is_loop_name(name):
    return bool(_LOOP_NAME.search(name or ''))


def quat_mul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def quat_conj(q):
    w, x, y, z = q
    return (w, -x, -y, -z)


def quat_angle_deg(a, b):
    """Angle of the rotation taking a to b, ignoring quaternion sign."""
    norm = math.sqrt(sum(p * p for p in a)) * math.sqrt(sum(q * q for q in b))
    if norm == 0.0:
        return 0.0
    dot = min(1.0, abs(sum(p * q for p, q in zip(a, b))) / norm)
    return math.degrees(2.0 * math.acos(dot))


def _delta(a, b):
    return tuple(p - q for p, q in zip(a, b))


def _scale_animated(samples):
    first = samples[0].scale
    return any(max(abs(p - q) for p, q in zip(sample.scale, first)) > 1e-6 for sample in samples)


def bone_result(name, samples, length, thresholds, scale_animated, ignore_location=False):
    first, second, before_last, last = samples[0], samples[1], samples[-2], samples[-1]
    length = max(length, MIN_BONE_LENGTH)
    rot = quat_angle_deg(first.rot, last.rot)
    loc = 0.0 if ignore_location else math.dist(first.loc, last.loc)
    scale = max(abs(p - q) for p, q in zip(first.scale, last.scale)) if scale_animated else 0.0
    spin_in = quat_mul(last.rot, quat_conj(before_last.rot))
    spin_out = quat_mul(second.rot, quat_conj(first.rot))
    vel_deg = quat_angle_deg(spin_in, spin_out)
    vel_loc = 0.0 if ignore_location else (
        math.dist(_delta(last.loc, before_last.loc), _delta(second.loc, first.loc)) / length)
    terms = (
        rot / thresholds.rot_deg,
        (loc / length) / thresholds.loc_ratio,
        scale / thresholds.scale,
        vel_deg / thresholds.vel_deg,
        vel_loc / thresholds.vel_loc_ratio,
    )
    return BoneResult(name, rot, loc, scale, vel_deg, vel_loc, min(1.0, max(terms)))


def seam_jumps(samples, thresholds):
    vis = [name for name, values in samples.vis.items() if values and values[0] != values[-1]]
    mat = []
    for key, values in samples.mat.items():
        if not values:
            continue
        delta = abs(values[-1] - values[0])
        span = max(values) - min(values)
        if delta > 1e-6 and delta > thresholds.mat_ratio * span:
            mat.append((key, delta))
    return vis, mat


def verdict(results, thresholds):
    worst = max((result.score for result in results), default=0.0)
    if worst >= 1.0:
        return 'VISIBLE'
    if worst >= thresholds.minor:
        return 'MINOR'
    return 'GOOD'


def analyze(samples, thresholds=Thresholds(), ignore_location=()):
    """ignore_location: bones whose travel is intended (root motion on Move loops)."""
    if len(samples.frames) < 3:
        return LoopReport('TOO_SHORT', [], [], [])
    results = [
        bone_result(name, bone_samples, samples.bone_lengths.get(name, MIN_BONE_LENGTH),
                    thresholds, _scale_animated(bone_samples), name in ignore_location)
        for name, bone_samples in samples.bones.items()
    ]
    results.sort(key=lambda result: result.score, reverse=True)
    vis, mat = seam_jumps(samples, thresholds)
    return LoopReport(verdict(results, thresholds), results, vis, mat)


_COOL = (0.2, 0.5, 1.0)
_WARM = (1.0, 0.85, 0.1)
_HOT = (1.0, 0.1, 0.05)


def heat_color(score):
    s = min(1.0, max(0.0, score))
    low, high, t = (_COOL, _WARM, s / 0.5) if s < 0.5 else (_WARM, _HOT, (s - 0.5) / 0.5)
    return (*(p + (q - p) * t for p, q in zip(low, high)), 1.0)
