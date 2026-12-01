"""Pure Python tests for flip.prc entry generation.

python -m pytest tests/test_flip_prc.py
"""
import importlib.util
import math
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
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


def bone(name, parent=None, axes=IDENTITY):
    return flip_prc.FlipBone(name, parent, axes)


def arm_rig(*extra):
    arm = rotated(IDENTITY, 'z', -40)
    bones = [bone('Trans'), bone('ArmL', 0, arm), bone('ArmR', 0, mirrored(arm, 'z'))]
    for name, parent, axes in extra:
        bones.append(bone(name, parent, axes))
    return bones


class PairNameTest(unittest.TestCase):
    def test_swap_candidates_cover_smash_naming(self):
        self.assertIn('FingerR11', flip_prc.swap_candidates('FingerL11'))
        self.assertIn('TntFLIP', flip_prc.swap_candidates('Tnt'))
        self.assertIn('Tnt', flip_prc.swap_candidates('TntFLIP'))
        self.assertIn('right_upper_eyelid', flip_prc.swap_candidates('left_upper_eyelid'))
        self.assertIn('flagL_cloth_bone1', flip_prc.swap_candidates('flagR_cloth_bone1'))
        self.assertIn('spear_handler', flip_prc.swap_candidates('spear_handlel'))

    def test_left_side_is_lhs(self):
        self.assertTrue(flip_prc.is_left('ArmL', 'ArmR'))
        self.assertFalse(flip_prc.is_left('flagR_root', 'flagL_root'))
        self.assertTrue(flip_prc.is_left('Tnt', 'TntFLIP'))
        self.assertFalse(flip_prc.is_left('TntFLIP', 'Tnt'))
        self.assertTrue(flip_prc.is_left('left_eyelid', 'right_eyelid'))

    def test_new_bone_names_ignore_case(self):
        names = ['Trans', 'hip', 'TntL', 'TntR']
        self.assertEqual(flip_prc.new_bone_names(names, {'trans', 'hip'}), {'TntL', 'TntR'})

    def test_new_bone_names_fall_back_to_standard_check(self):
        standard = lambda name: name in ('Trans', 'Hip')
        self.assertEqual(flip_prc.new_bone_names(['Trans', 'Hip', 'Cape'], None, standard), {'Cape'})


class BoneEntryTest(unittest.TestCase):
    def test_new_pair_becomes_one_pair_entry(self):
        bones = arm_rig()
        entries, warnings = flip_prc.bone_entries(bones, {'ArmL', 'ArmR'}, set())
        self.assertEqual(entries, [flip_prc.BoneEntry(flip_prc.PAIR_BONES, 'ArmL', 'ArmR', 'kyz', 'kxy', True)])
        self.assertEqual(warnings, [])

    def test_pair_is_emitted_when_only_one_side_is_new(self):
        entries, _ = flip_prc.bone_entries(arm_rig(), {'ArmR'}, set())
        self.assertEqual([(e.lhs, e.rhs) for e in entries], [('ArmL', 'ArmR')])

    def test_center_bone_becomes_single(self):
        hip = ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))
        entries, _ = flip_prc.bone_entries(arm_rig(('Cape', 0, hip)), {'Cape'}, set())
        self.assertEqual(entries, [flip_prc.BoneEntry(flip_prc.SINGLE_BONES, 'Cape', None, 'kyz', 'kxy', True)])

    def test_helpers_and_controls_are_skipped_swing_bones_are_not(self):
        extra = (('H_Elbow', 0, IDENTITY), ('BL_Look', 0, IDENTITY), ('S_Cape1', 0, IDENTITY))
        entries, _ = flip_prc.bone_entries(arm_rig(*extra), {'H_Elbow', 'BL_Look', 'S_Cape1'}, set())
        self.assertEqual([e.lhs for e in entries], ['S_Cape1'])

    def test_already_listed_bones_are_skipped(self):
        listed = {flip_prc.hash40('arml')}
        entries, warnings = flip_prc.bone_entries(arm_rig(), {'ArmL', 'ArmR'}, listed)
        self.assertEqual([(e.list_key, e.lhs) for e in entries], [(flip_prc.SINGLE_BONES, 'ArmR')])
        self.assertTrue(any('ArmL' in w and 'already' in w for w in warnings))

    def test_sided_bone_without_partner_warns(self):
        entries, warnings = flip_prc.bone_entries(arm_rig(('GloveL', 1, IDENTITY)), {'GloveL'}, set())
        self.assertEqual(entries[0].list_key, flip_prc.SINGLE_BONES)
        self.assertTrue(any('GloveL' in w and 'counterpart' in w for w in warnings))

    def test_asymmetric_bone_warns(self):
        hair = rotated(((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)), 'y', 35)
        entries, warnings = flip_prc.bone_entries(arm_rig(('Hair1', 0, hair)), {'Hair1'}, set())
        self.assertFalse(entries[0].exact)
        self.assertTrue(any('Hair1' in w and 'symmetric' in w for w in warnings))


class MeshPairTest(unittest.TestCase):
    def test_mesh_key_is_lowercase_name_before_vis(self):
        self.assertEqual(flip_prc.mesh_key('ForkFLIP_VIS_O_OBJShape'), 'forkflip')
        self.assertIsNone(flip_prc.mesh_key('BodyShape'))

    def test_flip_suffix_and_mid_name_flip_pair(self):
        names = ['forkFLIP_VIS_O_OBJShape', 'fork_VIS_O_OBJShape',
                 'Amy_Brow4_VIS_O_OBJShape', 'Amy_Brow4FLIPLid_VIS_O_OBJShape', 'Amy_Brow4Lid_VIS_O_OBJShape',
                 'BodyShape']
        pairs, warnings = flip_prc.mesh_pairs(names, set())
        self.assertEqual(sorted(pairs), [('amy_brow4lid', 'amy_brow4fliplid'), ('fork', 'forkflip')])
        self.assertEqual(warnings, [])

    def test_left_right_meshes_pair(self):
        pairs, _ = flip_prc.mesh_pairs(['flagR_cloth_VIS_O_OBJShape', 'flagL_cloth_VIS_O_OBJShape'], set())
        self.assertEqual(pairs, [('flagl_cloth', 'flagr_cloth')])

    def test_duplicate_mesh_names_pair_once(self):
        names = ['fork_VIS_O_OBJShape', 'fork_VIS_O_OBJShape.001', 'forkFLIP_VIS_O_OBJShape']
        self.assertEqual(flip_prc.mesh_pairs(names, set())[0], [('fork', 'forkflip')])

    def test_listed_and_unpaired_meshes(self):
        names = ['fork_VIS_O_OBJShape', 'forkFLIP_VIS_O_OBJShape', 'spoonFLIP_VIS_O_OBJShape']
        pairs, warnings = flip_prc.mesh_pairs(names, {flip_prc.hash40('fork')})
        self.assertEqual(pairs, [])
        self.assertTrue(any('spoonflip' in w for w in warnings))


class MaterialPairTest(unittest.TestCase):
    def test_eye_materials_pair(self):
        pairs, _ = flip_prc.material_pairs(['EyeR', 'EyeL', 'eyel1', 'eyer1', 'EyeL2', 'EyeR2', 'Body'], set())
        self.assertEqual(sorted(pairs), [('EyeL', 'EyeR'), ('EyeL2', 'EyeR2'), ('eyel1', 'eyer1')])

    def test_listed_materials_are_skipped(self):
        pairs, _ = flip_prc.material_pairs(['EyeL', 'EyeR'], {flip_prc.hash40('eyel')})
        self.assertEqual(pairs, [])


class VanillaModelFilterTest(unittest.TestCase):
    """Pairs the base model already had are left alone; only what the mod adds is paired."""

    def test_vanilla_mesh_pairs_are_not_added(self):
        names = ['tonguel1_VIS_O_OBJShape', 'tonguer1_VIS_O_OBJShape', 'fork_VIS_O_OBJShape', 'forkFLIP_VIS_O_OBJShape']
        pairs, _ = flip_prc.mesh_pairs(names, set(), vanilla_keys={'tonguel1', 'tonguer1'})
        self.assertEqual(pairs, [('fork', 'forkflip')])

    def test_mesh_pair_with_one_new_side_is_added(self):
        names = ['fork_VIS_O_OBJShape', 'forkFLIP_VIS_O_OBJShape']
        pairs, _ = flip_prc.mesh_pairs(names, set(), vanilla_keys={'fork'})
        self.assertEqual(pairs, [('fork', 'forkflip')])

    def test_vanilla_material_pairs_are_not_added(self):
        pairs, _ = flip_prc.material_pairs(['EyeL', 'EyeR', 'CapeL', 'CapeR'], set(), vanilla_labels={'eyel', 'eyer'})
        self.assertEqual(pairs, [('CapeL', 'CapeR')])


class UnderscoreFlipTest(unittest.TestCase):
    """Rigs like Pac-Man/Shy Guy name the flipped copy with a separator: balloon_root_red_flip."""

    def test_swap_candidates_handle_separated_flip(self):
        self.assertIn('balloon_rope_yellow', flip_prc.swap_candidates('balloon_rope_yellow_flip'))
        self.assertIn('balloon_rope_yellow_flip', [c.lower() for c in flip_prc.swap_candidates('balloon_rope_yellow')])

    def test_separated_flip_bones_pair(self):
        bones = [bone('Trans'), bone('balloon_root_yellow', 0), bone('balloon_root_yellow_flip', 0),
                 bone('balloon_rope_red_FLIP', 0), bone('balloon_rope_red', 0)]
        new = {'balloon_root_yellow', 'balloon_root_yellow_flip', 'balloon_rope_red_FLIP', 'balloon_rope_red'}
        entries, warnings = flip_prc.bone_entries(bones, new, set())
        self.assertEqual(sorted((e.list_key, e.lhs, e.rhs) for e in entries),
                         [(flip_prc.PAIR_BONES, 'balloon_root_yellow', 'balloon_root_yellow_flip'),
                          (flip_prc.PAIR_BONES, 'balloon_rope_red', 'balloon_rope_red_FLIP')])
        self.assertFalse(any('counterpart' in w for w in warnings), warnings)

    def test_separated_flip_meshes_pair(self):
        names = ['balloon_body_red_VIS_O_OBJShape', 'balloon_body_red_flip_VIS_O_OBJShape']
        pairs, warnings = flip_prc.mesh_pairs(names, set())
        self.assertEqual(pairs, [('balloon_body_red', 'balloon_body_red_flip')])
        self.assertEqual(warnings, [])


class SwingToggleTest(unittest.TestCase):
    def test_swing_bones_can_be_left_out(self):
        bones = [bone('Trans'), bone('S_CapeL1', 0), bone('S_CapeR1', 0), bone('Cape', 0)]
        new = {'S_CapeL1', 'S_CapeR1', 'Cape'}
        entries, _ = flip_prc.bone_entries(bones, new, set(), include_swing=False)
        self.assertEqual([e.lhs for e in entries], ['Cape'])
        entries, _ = flip_prc.bone_entries(bones, new, set(), include_swing=True)
        self.assertEqual(sorted(e.lhs for e in entries), ['Cape', 'S_CapeL1'])
