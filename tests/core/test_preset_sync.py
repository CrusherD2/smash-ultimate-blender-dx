"""Pure Python tests for installing bundled presets without overwriting the user's edits.

python -m pytest tests/test_preset_sync.py
"""
import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('preset_sync', ROOT / 'source' / 'core' / 'preset_sync.py')
preset_sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(preset_sync)


class PresetSyncTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.bundled = base / 'bundled'
        self.bundled.mkdir()
        (self.bundled / '__pycache__').mkdir()
        self.user = base / 'user' / 'presets'

    def tearDown(self):
        self.temp.cleanup()

    def bundle(self, name, text):
        (self.bundled / name).write_text(text)

    def sync(self):
        return preset_sync.sync_presets(sorted(self.bundled.glob('*.py')), self.user)

    def test_missing_presets_are_installed(self):
        self.bundle('Smash.py', 'v1')
        self.sync()
        self.assertEqual((self.user / 'Smash.py').read_text(), 'v1')
        self.assertFalse((self.user / '__pycache__').exists())

    def test_an_untouched_preset_follows_the_bundled_one(self):
        self.bundle('Smash.py', 'v1')
        self.sync()
        self.bundle('Smash.py', 'v2')
        self.sync()
        self.assertEqual((self.user / 'Smash.py').read_text(), 'v2')

    def test_an_edited_preset_is_kept(self):
        self.bundle('Smash.py', 'v1')
        self.sync()
        (self.user / 'Smash.py').write_text('my bones')
        self.bundle('Smash.py', 'v2')
        self.sync()
        self.assertEqual((self.user / 'Smash.py').read_text(), 'my bones')

    def test_a_preset_of_unknown_origin_that_differs_is_kept(self):
        # Installed before this add-on recorded what it installed: can't tell an edit from an old version.
        self.user.mkdir(parents=True)
        (self.user / 'Smash.py').write_text('someone else')
        self.bundle('Smash.py', 'v1')
        self.bundle('Mixamo.py', 'm1')
        self.sync()
        self.assertEqual((self.user / 'Smash.py').read_text(), 'someone else')
        self.assertEqual((self.user / 'Mixamo.py').read_text(), 'm1')

    def test_a_deleted_preset_comes_back(self):
        self.bundle('Smash.py', 'v1')
        self.sync()
        (self.user / 'Smash.py').unlink()
        self.sync()
        self.assertEqual((self.user / 'Smash.py').read_text(), 'v1')

    def test_a_damaged_record_is_not_fatal(self):
        self.bundle('Smash.py', 'v1')
        self.user.mkdir(parents=True)
        (self.user / preset_sync.RECORD_NAME).write_text('{not json')
        self.sync()
        self.assertEqual((self.user / 'Smash.py').read_text(), 'v1')


if __name__ == '__main__':
    unittest.main()
