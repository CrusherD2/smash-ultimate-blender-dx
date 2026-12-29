"""python -m pytest tests/core/test_fighter_names.py"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('fighter_names', ROOT / 'source' / 'core' / 'fighter_names.py')
fighter_names = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fighter_names)


def test_names_are_unique():
    names = list(fighter_names.FIGHTER_NAMES.values())
    assert len(set(names)) == len(names)


def test_sorted_by_real_name_and_unknown_fighters_keep_theirs():
    assert fighter_names.by_name(['mario', 'gaogaen', 'koopa', 'newcomer']) == ['koopa', 'gaogaen', 'mario', 'newcomer']
    assert fighter_names.fighter_name('newcomer') == 'newcomer'
