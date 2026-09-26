"""Pure Python tests for flip.prc entry generation.

python -m pytest tests/test_flip_prc.py
"""
import importlib.util
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('flip_prc', ROOT / 'source' / 'model' / 'flip_prc.py')
flip_prc = importlib.util.module_from_spec(spec)
sys.modules['flip_prc'] = flip_prc  # dataclasses look their module up while the class is built
spec.loader.exec_module(flip_prc)

IDENTITY = ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))


def rotated(axes, axis, degrees):
    """Rotate every axis vector about world 'x'/'y'/'z'."""
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    i, j = {'x': (1, 2), 'y': (2, 0), 'z': (0, 1)}[axis]
    out = []
    for v in axes:
        v = list(v)
        v[i], v[j] = c * v[i] - s * v[j], s * v[i] + c * v[j]
        out.append(tuple(v))
    return tuple(out)


def mirrored(axes, flip_axis):
    """Axes of the partner bone: reflect across world X, then flip one local axis."""
    k = 'xyz'.index(flip_axis)
    return tuple(tuple((-v[0] if n != k else v[0], v[1] if n != k else -v[1], v[2] if n != k else -v[2]))
                 for n, v in enumerate(axes))


class HashTest(unittest.TestCase):
    def test_hash40_matches_smash(self):
        self.assertEqual(flip_prc.hash40('kxy'), 0x0375FCC7B5)
        self.assertEqual(flip_prc.hash40('lhs_name'), 0x0812ADEE70)
        self.assertEqual(flip_prc.hash40('pair_bones'), flip_prc.PAIR_BONES)


class MirrorAxisTest(unittest.TestCase):
    def test_parentless_bone_mirrors_across_x(self):
        self.assertEqual(flip_prc.mirror_axis(IDENTITY, IDENTITY), ('x', True))

    def test_pair_mirror_axis_is_the_flipped_local_axis(self):
        arm = rotated(rotated(IDENTITY, 'y', 30), 'z', -50)
        for axis in 'xyz':
            with self.subTest(axis=axis):
                self.assertEqual(flip_prc.mirror_axis(arm, mirrored(arm, axis)), (axis, True))

    def test_hip_like_center_bone_mirrors_on_local_z(self):
        hip = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        self.assertEqual(flip_prc.mirror_axis(hip, hip), ('z', True))

    def test_asymmetric_rest_pose_is_not_exact(self):
        hair = rotated(((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)), 'y', 35)
        axis, exact = flip_prc.mirror_axis(hair, hair)
        self.assertFalse(exact)
        self.assertIn(axis, 'xyz')

    def test_unnormalized_axes_are_fine(self):
        scaled = tuple(tuple(3.0 * c for c in v) for v in IDENTITY)
        self.assertEqual(flip_prc.mirror_axis(scaled, scaled), ('x', True))


class MaskTest(unittest.TestCase):
    def test_mask_label_drops_the_mirror_axis(self):
        self.assertEqual([flip_prc.mask_label(a) for a in 'xyz'], ['kyz', 'kxz', 'kxy'])

    def test_trans_mask_comes_from_the_parent(self):
        hip = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        bones = [flip_prc.FlipBone('Trans', None, IDENTITY), flip_prc.FlipBone('Hip', 0, hip)]
        self.assertEqual(flip_prc.pair_masks(bones, 1, 1), ('kyz', 'kxy', True))
        self.assertEqual(flip_prc.pair_masks(bones, 0, 0), ('kyz', 'kyz', True))

    def test_pair_under_mirrored_parents(self):
        arm = rotated(IDENTITY, 'z', -40)
        hand = rotated(arm, 'x', 25)
        bones = [flip_prc.FlipBone('ArmL', None, arm), flip_prc.FlipBone('ArmR', None, mirrored(arm, 'z')),
                 flip_prc.FlipBone('HandL', 0, hand), flip_prc.FlipBone('HandR', 1, mirrored(hand, 'y'))]
        self.assertEqual(flip_prc.pair_masks(bones, 2, 3), ('kxy', 'kxz', True))
