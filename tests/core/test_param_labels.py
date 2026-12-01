"""Pure Python tests for appending to a user ParamLabels.csv.

python -m pytest tests/test_param_labels.py
"""
import importlib.util
import os
from pathlib import Path
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('param_labels', ROOT / 'source' / 'core' / 'param_labels.py')
param_labels = importlib.util.module_from_spec(spec)
spec.loader.exec_module(param_labels)


def fake_hash(index):
    return '0x%010x' % (0xfe00000000 + index)


class AppendEntriesTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / 'ParamLabels.csv'
        # Large enough that re-reading it on every append is measurable.
        rows = ''.join(f'{fake_hash(i)},label_{i}\n' for i in range(90_000))
        self.path.write_text(rows, encoding='utf-8')

    def tearDown(self):
        self.folder.cleanup()

    def rows(self):
        return self.path.read_text(encoding='utf-8').splitlines()

    def test_appends_new_and_skips_known(self):
        added, skipped = param_labels._append_entries(self.path, [(fake_hash(5), 'label_5'), (fake_hash(200_000), 'new')])
        self.assertEqual((added, skipped), (1, 1))
        self.assertEqual(self.rows()[-1], f'{fake_hash(200_000)},new')

    def test_repeated_appends_do_not_reread_the_file(self):
        param_labels._append_entries(self.path, [(fake_hash(300_000), 'warm')])
        started = time.perf_counter()
        for i in range(20):
            param_labels._append_entries(self.path, [(fake_hash(400_000 + i), f'swing_{i}')])
        per_label = (time.perf_counter() - started) / 20
        self.assertLess(per_label, 0.01, f'{per_label * 1000:.1f} ms per label')
        self.assertEqual(len(self.rows()), 90_000 + 21)

    def test_an_outside_edit_is_noticed(self):
        param_labels._append_entries(self.path, [(fake_hash(500_000), 'first')])
        # Another tool (or Blender instance) appends a label behind our back.
        with open(self.path, 'a', encoding='utf-8', newline='') as handle:
            handle.write(f'{fake_hash(600_000)},outside\n')
        future = time.time() + 5
        os.utime(self.path, (future, future))
        added, skipped = param_labels._append_entries(self.path, [(fake_hash(600_000), 'outside')])
        self.assertEqual((added, skipped), (0, 1))

    def test_duplicate_rows_are_removed_without_losing_others(self):
        with open(self.path, 'a', encoding='utf-8', newline='') as handle:
            handle.write(f'{fake_hash(1)},label_1\n')
        param_labels._append_entries(self.path, [(fake_hash(700_000), 'after')])
        rows = self.rows()
        self.assertEqual(rows.count(f'{fake_hash(1)},label_1'), 1)
        self.assertEqual(len(rows), 90_000 + 1)
        self.assertEqual([p.name for p in self.path.parent.iterdir()], ['ParamLabels.csv'])


class RepairLabelsFileTest(unittest.TestCase):
    """pyprc panics (and poisons its label lock) on lines it can't parse."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name) / 'ParamLabels.csv'
        param_labels._repaired.clear()

    def tearDown(self):
        self.folder.cleanup()

    def test_blank_and_malformed_lines_are_dropped_and_backed_up(self):
        original = (
            b'0x0000000000,\r\n0x02302d482a,-1\r\n0xad8697b0e,custom_leg\n\r\n'
            b'   \nnothex,foo\n0xZZ,bad\n0x172da065a9,mirror_bones'
        )
        self.path.write_bytes(original)
        self.assertEqual(param_labels.repair_labels_file(self.path), 4)
        self.assertEqual(
            self.path.read_bytes(),
            b'0x0000000000,\r\n0x02302d482a,-1\r\n0xad8697b0e,custom_leg\n0x172da065a9,mirror_bones',
        )
        self.assertEqual(self.path.with_name('ParamLabels.csv.bak').read_bytes(), original)

    def test_clean_file_is_left_alone(self):
        self.path.write_bytes(b'0x02302d482a,-1\r\n0x2990E599D,kx\r\n')
        self.assertEqual(param_labels.repair_labels_file(self.path), 0)
        self.assertEqual(self.path.read_bytes(), b'0x02302d482a,-1\r\n0x2990E599D,kx\r\n')
        self.assertFalse(self.path.with_name('ParamLabels.csv.bak').exists())

    def test_utf8_bom_is_stripped(self):
        self.path.write_bytes(b'\xef\xbb\xbf0x02302d482a,-1\n')
        param_labels.repair_labels_file(self.path)
        self.assertEqual(self.path.read_bytes(), b'0x02302d482a,-1\n')

    def test_append_after_unterminated_line_stays_valid(self):
        self.path.write_bytes(b'0x02302d482a,-1')
        param_labels._append_entries(self.path, [(fake_hash(1), 'a'), (fake_hash(2), 'bad\nlabel')])
        self.assertEqual(param_labels.repair_labels_file(self.path), 0)
        self.assertEqual(self.path.read_bytes(), f'0x02302d482a,-1\n{fake_hash(1)},a\r\n'.encode())


if __name__ == '__main__':
    unittest.main()
