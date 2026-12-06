"""Wire overlays for bound colliders in a read-only Swing PRC."""
from math import sqrt, tau

import numpy as np


_SEGMENTS = 24
_ANGLES = np.linspace(0.0, tau, _SEGMENTS, endpoint=False, dtype=np.float32)
_RING_PTS = np.stack((np.cos(_ANGLES), np.sin(_ANGLES)), axis=1)
_RING_PAIRS = np.empty((_SEGMENTS * 2, 2), dtype=np.float32)
_RING_PAIRS[0::2] = _RING_PTS
_RING_PAIRS[1::2] = np.roll(_RING_PTS, -1, axis=0)

# Three orthogonal unit rings (XY, YZ, ZX) as line-segment pairs, shape (144, 3).
_SPHERE_UNIT = np.zeros((_SEGMENTS * 6, 3), dtype=np.float32)
_SPHERE_UNIT[0:_SEGMENTS * 2, 0] = _RING_PAIRS[:, 0]
_SPHERE_UNIT[0:_SEGMENTS * 2, 1] = _RING_PAIRS[:, 1]
_SPHERE_UNIT[_SEGMENTS * 2:_SEGMENTS * 4, 1] = _RING_PAIRS[:, 0]
_SPHERE_UNIT[_SEGMENTS * 2:_SEGMENTS * 4, 2] = _RING_PAIRS[:, 1]
_SPHERE_UNIT[_SEGMENTS * 4:_SEGMENTS * 6, 2] = _RING_PAIRS[:, 0]
_SPHERE_UNIT[_SEGMENTS * 4:_SEGMENTS * 6, 0] = _RING_PAIRS[:, 1]

# Semicircle arc for capsule endcaps: 12 segments = 24 vertices, shape (24, 2).
_HEMI_ANGLES = np.linspace(0.0, tau * 0.5, 13, dtype=np.float32)
_HEMI_PTS = np.stack((np.cos(_HEMI_ANGLES), np.sin(_HEMI_ANGLES)), axis=1)
_HEMI_PAIRS = np.empty((24, 2), dtype=np.float32)
_HEMI_PAIRS[0::2] = _HEMI_PTS[:-1]
_HEMI_PAIRS[1::2] = _HEMI_PTS[1:]

# Unit square + normal segment for plane overlay, shape (10, 3) in (side, up, normal).
_PLANE_UNIT = np.array((
    (1., 1., 0.), (-1., 1., 0.),
    (-1., 1., 0.), (-1., -1., 0.),
    (-1., -1., 0.), (1., -1., 0.),
    (1., -1., 0.), (1., 1., 0.),
    (0., 0., 0.), (0., 0., 1.),
), dtype=np.float32)

_CAPSULE_SIDE_SIGN = np.array((1., -1., 0., 0.), dtype=np.float32)
_CAPSULE_UP_SIGN = np.array((0., 0., 1., -1.), dtype=np.float32)


class WireBuffer:
    """Contiguous (N, 3) float32 line vertices with a lazily cached GPU batch."""

    __slots__ = ('array', '_batch', '_shader')

    def __init__(self, array):
        self.array = array
        self._batch = None
        self._shader = None

    def __len__(self):
        return int(self.array.shape[0])

    def __bool__(self):
        return bool(self.array.shape[0])

    def __getitem__(self, index):
        return self.array[index]

    def __iter__(self):
        return iter(self.array)


def _orthogonal_frame(axis):
    """Return unit (side, up) orthogonal to unit vector axis."""
    ax, ay, az = float(axis[0]), float(axis[1]), float(axis[2])
    if abs(ax) < 0.9:
        ref = np.array((1.0, 0.0, 0.0), dtype=np.float32)
    else:
        ref = np.array((0.0, 1.0, 0.0), dtype=np.float32)
    side = np.cross(axis, ref)
    norm = float(np.linalg.norm(side))
    if norm > 1e-8:
        side = side / norm
    else:
        side = np.array((0.0, 1.0, 0.0), dtype=np.float32)
    up = np.cross(axis, side)
    return side, up


def _shape_array(kind, values):
    if kind == 'sphere':
        center, radius = values
        c = np.asarray(center, dtype=np.float32)
        if c.shape != (3,):
            raise ValueError('Invalid sphere center')
        return c + _SPHERE_UNIT * float(radius)

    if kind == 'ellipsoid':
        center, axes = values
        c = np.asarray(center, dtype=np.float32)
        a = np.asarray(axes, dtype=np.float32)
        if c.shape != (3,) or a.shape != (3, 3):
            raise ValueError('Invalid ellipsoid')
        return c + _SPHERE_UNIT @ a

    if kind in {'oval', 'capsule'}:
        start, end, radius, *tip_radius = values
        p0 = np.asarray(start, dtype=np.float32)
        p1 = np.asarray(end, dtype=np.float32)
        if p0.shape != (3,) or p1.shape != (3,):
            raise ValueError('Invalid capsule/oval endpoints')
        r0 = float(radius)
        delta = p1 - p0
        length_sq = float(delta @ delta)
        if length_sq > 1e-12:
            axis = delta / sqrt(length_sq)
        else:
            axis = np.array((1.0, 0.0, 0.0), dtype=np.float32)
        side, up = _orthogonal_frame(axis)
        if kind == 'oval':
            major = sqrt(r0 * r0 + length_sq * 0.25)
            basis = np.stack((axis * major, side * r0, up * r0), axis=0)
            return (p0 + p1) * 0.5 + _SPHERE_UNIT @ basis

        r1 = float(tip_radius[0])
        parts = []
        su = np.stack((side, up), axis=0)
        for center_pt, size, direction in ((p0, r0, -axis), (p1, r1, axis)):
            parts.append(center_pt + (_RING_PAIRS * size) @ su)
            parts.append(center_pt + (_HEMI_PAIRS * size) @ np.stack((side, direction), axis=0))
            parts.append(center_pt + (_HEMI_PAIRS * size) @ np.stack((up, direction), axis=0))
        # Four axial lines connecting the two rings.
        tangents = np.stack((side, -side, up, -up), axis=0)
        sides = np.empty((8, 3), dtype=np.float32)
        sides[0::2] = p0 + tangents * r0
        sides[1::2] = p1 + tangents * r1
        parts.append(sides)
        return np.concatenate(parts, axis=0)

    if kind == 'plane':
        point, normal = values
        p = np.asarray(point, dtype=np.float32)
        n = np.asarray(normal, dtype=np.float32)
        if p.shape != (3,) or n.shape != (3,):
            raise ValueError('Invalid plane')
        n_len = float(np.linalg.norm(n))
        if n_len < 1e-6:
            return None
        unit_n = n / n_len
        side, up = _orthogonal_frame(unit_n)
        basis = np.stack((side, up, n), axis=0)
        return p + _PLANE_UNIT @ basis

    return None


def vertices(shapes):
    chunks = []
    for kind, *values in shapes:
        try:
            chunk = _shape_array(kind, values)
        except (TypeError, ValueError, IndexError):
            # A malformed shape is never drawn; the native solver owns validation.
            continue
        if chunk is not None and chunk.shape[0]:
            chunks.append(chunk)
    if not chunks:
        return []
    combined = chunks[0] if len(chunks) == 1 else np.concatenate(chunks, axis=0)
    # Convert Smash Y-up to Blender Z-up: Matrix.Rotation(+90 deg, X) maps (x, y, z) -> (x, -z, y).
    z_up = np.empty_like(combined)
    z_up[:, 0] = combined[:, 0]
    z_up[:, 1] = -combined[:, 2]
    z_up[:, 2] = combined[:, 1]
    return WireBuffer(z_up)


def draw(coords):
    import gpu
    from gpu_extras.batch import batch_for_shader

    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    if isinstance(coords, WireBuffer):
        if coords._batch is None or coords._shader is not shader:
            coords._batch = batch_for_shader(shader, 'LINES', {'pos': coords.array})
            coords._shader = shader
        batch = coords._batch
    else:
        batch = batch_for_shader(shader, 'LINES', {'pos': coords})
    shader.bind()
    shader.uniform_float('color', (0.1, 0.65, 1.0, 1.0))
    batch.draw(shader)
