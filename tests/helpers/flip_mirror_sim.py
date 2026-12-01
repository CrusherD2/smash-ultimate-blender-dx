"""Pure-Python model of Smash's facing-left flip, for tests.

Matches the prc-editor preview (flip_apply.rs), which reproduces vanilla
flip.prc files to 0.001 degrees: for a listed bone the engine takes its
partner's rest-relative motion, negates every translation delta and then the
axes named in `trans` again, and negates the quaternion x/y/z named in `rot`.
Matrices are 4x4 lists, column vectors (translation in the last column).
"""
import math

MX = [[-1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def matmul(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]


def inverse(m):
    """Inverse of an orthonormal-rotation matrix with translation (det may be -1)."""
    r = [[m[j][i] for j in range(3)] for i in range(3)]
    t = [-sum(r[i][k] * m[k][3] for k in range(3)) for i in range(3)]
    return [r[0] + [t[0]], r[1] + [t[1]], r[2] + [t[2]], [0.0, 0.0, 0.0, 1.0]]


def qmul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz)


def qinv(q):
    return (-q[0], -q[1], -q[2], q[3])


def qnorm(q):
    n = math.sqrt(sum(c * c for c in q))
    return tuple(c / n for c in q)


def q_axis_angle(axis, degrees):
    h = math.radians(degrees) / 2
    x, y, z = axis
    n = math.sqrt(x * x + y * y + z * z)
    return (x / n * math.sin(h), y / n * math.sin(h), z / n * math.sin(h), math.cos(h))


def q2m(q):
    x, y, z, w = qnorm(q)
    return [[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
            [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
            [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]]


def m2q(m):
    t = m[0][0] + m[1][1] + m[2][2]
    if t > 0:
        s = math.sqrt(t + 1) * 2
        return ((m[2][1] - m[1][2]) / s, (m[0][2] - m[2][0]) / s, (m[1][0] - m[0][1]) / s, s / 4)
    i = max(range(3), key=lambda n: m[n][n])
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(1 + m[i][i] - m[j][j] - m[k][k]) * 2
    q = [0.0, 0.0, 0.0, 0.0]
    q[i], q[j], q[k], q[3] = s / 4, (m[j][i] + m[i][j]) / s, (m[k][i] + m[i][k]) / s, (m[k][j] - m[j][k]) / s
    return tuple(q)


def trs(t, q, s):
    r = q2m(q)
    return [[r[i][0] * s[0], r[i][1] * s[1], r[i][2] * s[2], t[i]] for i in range(3)] + [[0.0, 0.0, 0.0, 1.0]]


def decompose(m):
    s = [math.sqrt(sum(m[r][c] ** 2 for r in range(3))) for c in range(3)]
    r = [[m[i][j] / s[j] for j in range(3)] for i in range(3)]
    return (m[0][3], m[1][3], m[2][3]), m2q(r), tuple(s)


class Rig:
    def __init__(self, names, parents, rest):
        self.names, self.parents, self.rest = list(names), list(parents), list(rest)
        self.rest_world = self.world({})

    def world(self, local):
        out = [None] * len(self.names)

        def get(i):
            if out[i] is None:
                m = trs(*local.get(i, self.rest[i]))
                p = self.parents[i]
                out[i] = matmul(get(p), m) if p is not None else m
            return out[i]
        for i in range(len(self.names)):
            get(i)
        return out

    def flip_bones(self):
        from importlib import import_module
        flip_prc = import_module('flip_prc')
        return [flip_prc.FlipBone(n, p, tuple(tuple(w[r][c] for r in range(3)) for c in range(3)))
                for n, p, w in zip(self.names, self.parents, self.rest_world)]


def _mask(label):
    return set() if label == 'knone' else set(label[1:])


def flip_pose(rig, current, entries):
    out = dict(current)

    def apply(dst, src, trans, rot, scale):
        rest_t, rest_q, _ = rig.rest[dst]
        src_t, src_q, _ = rig.rest[src]
        cur_t, cur_q, cur_s = current.get(src, rig.rest[src])
        delta = [-(cur_t[i] - src_t[i]) for i in range(3)]
        delta = [-d if 'xyz'[i] in _mask(trans) else d for i, d in enumerate(delta)]
        dq = qmul(qinv(src_q), cur_q)
        dq = tuple(-c if i < 3 and 'xyz'[i] in _mask(rot) else c for i, c in enumerate(dq))
        own_s = current.get(dst, rig.rest[dst])[2]
        out[dst] = (tuple(rest_t[i] + delta[i] for i in range(3)), qmul(rest_q, qnorm(dq)), cur_s if scale else own_s)

    for a, b, trans, rot, scale in entries:
        apply(a, b, trans, rot, scale)
        if a != b:
            apply(b, a, trans, rot, scale)
    return out


def mirror_error(rig, current, entries):
    """Per listed bone: (position error, rotation error in degrees) against a true mirror."""
    partner = {}
    for a, b, *_ in entries:
        partner[a], partner[b] = b, a
    posed, flipped = rig.world(current), rig.world(flip_pose(rig, current, entries))
    errors = {}
    for bone, other in partner.items():
        fix = matmul(matmul(inverse(rig.rest_world[other]), MX), rig.rest_world[bone])
        target = matmul(matmul(MX, posed[other]), fix)
        got = flipped[bone]
        position = math.sqrt(sum((got[i][3] - target[i][3]) ** 2 for i in range(3)))
        trace = sum(got[r][c] * target[r][c] for r in range(3) for c in range(3))
        angle = math.degrees(math.acos(max(-1.0, min(1.0, (trace - 1) / 2))))
        errors[bone] = (position, angle)
    return errors


def entry_tuples(rig, entries):
    index = {n: i for i, n in enumerate(rig.names)}
    return [(index[e.lhs], index[e.rhs or e.lhs], e.trans, e.rot, e.rhs is not None) for e in entries]
