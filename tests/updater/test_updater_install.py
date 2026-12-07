"""Pure Python tests for installing a downloaded update over the add-on folder.

python -m pytest tests/test_updater_install.py
"""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('install', ROOT / 'source' / 'updater' / 'install.py')
install = importlib.util.module_from_spec(spec)
spec.loader.exec_module(install)

OLD = {
    '__init__.py': "bl_info = {'version': (1, 0, 0)}\n",
    'source/a.py': 'old a\n',
    'source/removed.py': 'gone in the new version\n',
    'native/bin/lib.dll': 'old dll\n',
    '.current_commit': 'abc\n',
    '.current_update_channel': 'dev\n',
    '.git/HEAD': 'ref: refs/heads/main\n',
    'source/__pycache__/a.cpython-311.pyc': 'cache\n',
}
NEW = {
    '__init__.py': "bl_info = {'version': (1, 1, 0)}\n",
    'source/a.py': 'new a\n',
    'source/added.py': 'new file\n',
    'native/bin/lib.dll': 'new dll\n',
}


def tree(folder):
    return {path.relative_to(folder).as_posix(): path.read_text() for path in sorted(folder.rglob('*')) if path.is_file()}


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        base = Path(self.temp.name)
        self.addon = base / 'addons' / 'smash-ultimate-blender'
        for name, text in OLD.items():
            path = self.addon / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.archive = base / 'update.zip'
        self.write_archive(NEW)

    def tearDown(self):
        self.temp.cleanup()

    def write_archive(self, files, top='smash-ultimate-blender-0123abcd'):
        with zipfile.ZipFile(self.archive, 'w') as archive:
            for name, text in files.items():
                archive.writestr(f'{top}/{name}' if top else name, text)

    def test_replaces_files_removes_old_ones_and_keeps_protected(self):
        install.install_archive(self.archive, self.addon)
        expected = dict(NEW)
        for kept in ('.current_commit', '.current_update_channel', '.git/HEAD', 'source/__pycache__/a.cpython-311.pyc'):
            expected[kept] = OLD[kept]
        self.assertEqual(tree(self.addon), expected)
        self.assertEqual(os.listdir(self.addon.parent), ['smash-ultimate-blender'])

    def test_a_failed_copy_leaves_the_old_install_untouched(self):
        before = tree(self.addon)
        original = install.shutil.copy2
        calls = []

        def failing_copy(src, dst, *args, **kwargs):
            calls.append(dst)
            if len(calls) == 3:
                raise OSError('disk full')
            return original(src, dst, *args, **kwargs)

        install.shutil.copy2 = failing_copy
        try:
            with self.assertRaises(install.InstallError) as caught:
                install.install_archive(self.archive, self.addon)
        finally:
            install.shutil.copy2 = original
        self.assertIn('disk full', str(caught.exception))
        self.assertEqual(tree(self.addon), before)

    def test_a_failed_swap_rolls_back(self):
        before = tree(self.addon)
        original = install.os.replace
        calls = []

        def failing_replace(src, dst):
            calls.append(dst)
            if len(calls) == 4:
                raise PermissionError('locked')
            return original(src, dst)

        install.os.replace = failing_replace
        try:
            with self.assertRaises(install.InstallError):
                install.install_archive(self.archive, self.addon)
        finally:
            install.os.replace = original
        self.assertEqual(tree(self.addon), before)

    def test_an_archive_that_is_not_the_addon_is_refused(self):
        before = tree(self.addon)
        self.write_archive({'README.md': 'hi'})
        with self.assertRaises(install.InstallError):
            install.install_archive(self.archive, self.addon)
        self.write_archive(NEW, top=None)  # files at the top level, not in one folder
        with self.assertRaises(install.InstallError):
            install.install_archive(self.archive, self.addon)
        self.assertEqual(tree(self.addon), before)

    def test_leftover_old_files_are_cleaned_up_later(self):
        stale = self.addon / 'native' / 'bin' / ('lib.dll' + install.OLD_SUFFIX)
        stale.write_text('locked last time')
        legacy = self.addon / 'native' / 'bin' / 'other.dll.old'
        legacy.write_text('legacy backup')
        install.remove_leftovers(self.addon)
        self.assertFalse(stale.exists())
        self.assertFalse(legacy.exists())

    def test_handles_paths_longer_than_windows_max_path(self):
        deep_dir = (
            'native/ssbh_blender_preview/target/release/.fingerprint/'
            'wgpu-core-deps-windows-linux-android-2b2bee9860e2ad39/'
            'extra_segment_to_exceed_windows_260_char_max_path_limit'
        )
        old_deep_rel = f'{deep_dir}/dep-lib-wgpu_core_deps_windows_linux_android_old_artifact_name'
        new_deep_rel = f'{deep_dir}/dep-lib-wgpu_core_deps_windows_linux_android_new_artifact_name'

        old_deep = install._fs_path(self.addon / old_deep_rel)
        self.assertGreater(len(str(self.addon / old_deep_rel)) + len(install.OLD_SUFFIX), 260)
        old_deep.parent.mkdir(parents=True, exist_ok=True)
        old_deep.write_text('old deep file\n')

        new_files = dict(NEW)
        new_files[new_deep_rel] = 'new deep file\n'
        self.write_archive(new_files)

        try:
            install.install_archive(self.archive, self.addon)

            self.assertFalse(old_deep.exists())
            new_deep = install._fs_path(self.addon / new_deep_rel)
            self.assertTrue(new_deep.is_file())
            self.assertEqual(new_deep.read_text(), 'new deep file\n')
        finally:
            deep_root = install._fs_path(self.addon / 'native' / 'ssbh_blender_preview')
            if deep_root.exists():
                install.shutil.rmtree(deep_root)


if __name__ == '__main__':
    unittest.main()
