"""Pure Python unit tests for source/core/blender_compat.py."""
import importlib.util
from pathlib import Path
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parents[2]


def _load_blender_compat(version):
    fake_bpy = types.SimpleNamespace(app=types.SimpleNamespace(version=version))
    prev = sys.modules.get('bpy')
    sys.modules['bpy'] = fake_bpy
    try:
        spec = importlib.util.spec_from_file_location(
            'test_blender_compat_mod',
            ROOT / 'source' / 'core' / 'blender_compat.py',
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        if prev is None:
            sys.modules.pop('bpy', None)
        else:
            sys.modules['bpy'] = prev


class UsesLegacyActionFCurvesTest(unittest.TestCase):
    def test_blender_5_3_never_uses_legacy_even_with_fcurves_attr(self):
        compat = _load_blender_compat((5, 3, 0))
        shimmed_action = types.SimpleNamespace(fcurves=[])
        self.assertFalse(compat.uses_legacy_action_fcurves(None))
        self.assertFalse(compat.uses_legacy_action_fcurves(shimmed_action))

    def test_blender_5_0_never_uses_legacy(self):
        compat = _load_blender_compat((5, 0, 0))
        self.assertFalse(compat.uses_legacy_action_fcurves(types.SimpleNamespace(fcurves=[])))
        self.assertFalse(compat.uses_legacy_action_fcurves(types.SimpleNamespace()))

    def test_blender_4_4_uses_legacy_when_action_exposes_fcurves(self):
        compat = _load_blender_compat((4, 4, 0))
        self.assertTrue(compat.uses_legacy_action_fcurves(None))
        self.assertTrue(compat.uses_legacy_action_fcurves(types.SimpleNamespace(fcurves=[])))
        self.assertFalse(compat.uses_legacy_action_fcurves(types.SimpleNamespace()))
