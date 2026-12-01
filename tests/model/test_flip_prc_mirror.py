"""Animated proof that generated flip.prc masks mirror a rig when facing left.

python -m pytest tests/test_flip_prc_mirror.py
"""
import dataclasses
import importlib.util
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('flip_prc', ROOT / 'source' / 'model' / 'flip_prc.py')
flip_prc = importlib.util.module_from_spec(spec)
sys.modules['flip_prc'] = flip_prc
spec.loader.exec_module(flip_prc)
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'helpers'))
import flip_mirror_sim as sim  # noqa: E402

ONE = (1.0, 1.0, 1.0)


def build_rig():
    """Smash-like rig: Trans root, Hip rotated so its local Z is world X, mirrored limbs,
    a Y-flip prop pair and a tilted centre tail. R sides are built as exact mirrors."""
    names, parents, rest = [], [], []

    def add(name, parent, t, q):
        names.append(name); parents.append(parent); rest.append((t, q, ONE))
        return len(names) - 1

    trans = add('Trans', None, (0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))
    hip_q = sim.m2q([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    hip = add('Hip', trans, (0.0, 9.0, 0.2), hip_q)
    # On the centre line (no hip-local Z offset) and tilted only about Hip's mirror axis,
    # so it is left/right symmetric with itself.
    add('Tail', hip, (0.5, -0.3, 0.0), sim.q_axis_angle((0.0, 0.0, 1.0), 40))
    left = [('LegL', hip, (-1.0, 0.2, 1.1), sim.q_axis_angle((0.3, 0.2, 1.0), 70)),
            ('KneeL', 'LegL', (0.0, 4.0, 0.3), sim.q_axis_angle((1.0, 0.1, 0.0), -20)),
            ('ArmL', hip, (4.0, 0.5, 2.0), sim.q_axis_angle((0.0, 1.0, 0.4), 55)),
            ('HandL', 'ArmL', (3.0, 0.0, 0.0), sim.q_axis_angle((0.5, 0.5, 0.2), 30)),
            ('TntL', 'HandL', (0.7, 0.1, 0.0), sim.q_axis_angle((0.1, 0.9, 0.3), 25))]
    flips = {'LegL': 'z', 'KneeL': 'z', 'ArmL': 'z', 'HandL': 'z', 'TntL': 'y'}
    for name, parent, t, q in left:
        add(name, names.index(parent) if isinstance(parent, str) else parent, t, q)
    world = sim.Rig(names, parents, rest).rest_world
    for name, _, _, _ in left:
        i = names.index(name)
        k = 'xyz'.index(flips[name])
        s = [[1.0 if (r == c and r != k) else (-1.0 if r == c else 0.0) for c in range(4)] for r in range(4)]
        s[3][3] = 1.0
        target = sim.matmul(sim.matmul(sim.MX, world[i]), s)
        parent = parents[i]
        parent_name = names[parent]
        r_parent = names.index(parent_name[:-1] + 'R') if parent_name.endswith('L') else parent
        local = sim.matmul(sim.inverse(world[r_parent]), target)
        t, q, _ = sim.decompose(local)
        names.append(name[:-1] + 'R'); parents.append(r_parent); rest.append((t, q, ONE))
        world = sim.Rig(names, parents, rest).rest_world
    return sim.Rig(names, parents, rest)


def random_frames(rig, count=12, seed=7):
    rng = random.Random(seed)
    frames = []
    for _ in range(count):
        pose = {}
        for i, (t, q, s) in enumerate(rig.rest):
            axis = (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))
            dq = sim.q_axis_angle(axis, rng.uniform(-45, 45))
            dt = tuple(t[k] + rng.uniform(-0.5, 0.5) for k in range(3))
            pose[i] = (dt, sim.qmul(q, dq), s)
        frames.append(pose)
    return frames


class GeneratedMasksMirror(unittest.TestCase):
    def setUp(self):
        self.rig = build_rig()
        bones = self.rig.flip_bones()
        self.entries, self.warnings = flip_prc.bone_entries(bones, set(self.rig.names), set())

    def worst(self, entries):
        tuples = sim.entry_tuples(self.rig, entries)
        worst_pos = worst_rot = 0.0
        for pose in random_frames(self.rig):
            for pos, rot in sim.mirror_error(self.rig, pose, tuples).values():
                worst_pos, worst_rot = max(worst_pos, pos), max(worst_rot, rot)
        return worst_pos, worst_rot

    def test_rig_is_classified_as_expected(self):
        by_lhs = {e.lhs: e for e in self.entries}
        self.assertEqual((by_lhs['Hip'].trans, by_lhs['Hip'].rot), ('kyz', 'kxy'))
        self.assertEqual((by_lhs['LegL'].rhs, by_lhs['LegL'].rot), ('LegR', 'kxy'))
        self.assertEqual(by_lhs['TntL'].rot, 'kxz')
        self.assertEqual(self.warnings, [])

    def test_every_generated_bone_lands_on_the_true_mirror(self):
        pos, rot = self.worst(self.entries)
        self.assertLess(pos, 1e-4)
        self.assertLess(rot, 1e-3)

    def test_trans_from_the_bone_itself_is_caught(self):
        wrong = [dataclasses.replace(e, trans=e.rot) for e in self.entries]
        pos, _ = self.worst(wrong)
        self.assertGreater(pos, 1e-2)
