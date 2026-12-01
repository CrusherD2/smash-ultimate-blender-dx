"""Wire overlays for bound colliders in a read-only Swing PRC."""
from math import cos, sin, sqrt, tau

from mathutils import Vector

_RING = tuple((cos(i * tau / 24), sin(i * tau / 24)) for i in range(24))
_UNIT = tuple(Vector(axis) for axis in ((1., 0., 0.), (0., 1., 0.), (0., 0., 1.)))


def _ring(lines, center, a, b):
    points = [center + x * a + y * b for x, y in _RING]
    for first, second in zip(points, points[1:] + points[:1]):
        lines.extend((first, second))


def _ellipsoid(lines, center, axes):
    for i in range(3):
        _ring(lines, center, axes[i], axes[(i + 1) % 3])


def _shape_lines(lines, kind, values):
    if kind == 'sphere':
        center, radius = values
        _ellipsoid(lines, Vector(center), [axis * radius for axis in _UNIT])
    elif kind == 'ellipsoid':
        center, axes = values
        _ellipsoid(lines, Vector(center), [Vector(axis) for axis in axes])
    elif kind in {'oval', 'capsule'}:
        start, end, radius, *tip_radius = values
        start, end = Vector(start), Vector(end)
        delta = end - start
        axis = delta.normalized() if delta.length > 1e-6 else _UNIT[0]
        side = axis.orthogonal().normalized()
        up = axis.cross(side)
        if kind == 'oval':
            major = sqrt(radius * radius + delta.length_squared * .25)
            _ellipsoid(lines, (start + end) * .5, (axis * major, side * radius, up * radius))
        else:
            radius_end = tip_radius[0]
            for center, size, direction in ((start, radius, -axis), (end, radius_end, axis)):
                _ring(lines, center, side * size, up * size)
                for tangent in (side, up):
                    points = [center + size * (cos(i * tau / 24) * tangent
                                               + sin(i * tau / 24) * direction) for i in range(13)]
                    for left, right in zip(points, points[1:]):
                        lines.extend((left, right))
            for tangent in (side, -side, up, -up):
                lines.extend((start + tangent * radius, end + tangent * radius_end))
    elif kind == 'plane':
        point, normal = map(Vector, values)
        if normal.length < 1e-6:
            return
        side = normal.orthogonal().normalized()
        up = normal.cross(side).normalized()
        corners = [point + a * side + b * up for a, b in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
        for first, second in zip(corners, corners[1:] + corners[:1]):
            lines.extend((first, second))
        lines.extend((point, point + normal))


def vertices(shapes):
    from ..viewport.smash_viewport import _Y_UP_TO_Z_UP

    lines = []
    for kind, *values in shapes:
        try:
            _shape_lines(lines, kind, values)
        except (TypeError, ValueError):
            # A malformed shape is never drawn; the native solver owns validation.
            continue
    rotation = _Y_UP_TO_Z_UP.to_3x3()
    return [rotation @ point for point in lines]


def draw(coords):
    import gpu
    from gpu_extras.batch import batch_for_shader

    shader = gpu.shader.from_builtin('UNIFORM_COLOR')
    batch = batch_for_shader(shader, 'LINES', {'pos': coords})
    shader.bind()
    shader.uniform_float('color', (0.1, 0.65, 1.0, 1.0))
    batch.draw(shader)
