"""Pure Python tests for reading data.arc.

python -m pytest tests/core/test_data_arc.py
"""
import hashlib
import importlib.util
from pathlib import Path

import pytest

from arc_fixture import build_arc, unframe

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('data_arc', ROOT / 'source' / 'core' / 'data_arc.py')
data_arc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(data_arc)

MODEL = [f'model{suffix}' for suffix in data_arc.MODEL_SUFFIXES]
FILES = {
    'fighter/mario/param/vl.prc': b'hello hello hello',
    'fighter/mario/param/empty.prc': b'',
    'ui/message/msg_name.msbt': [str(region).encode() for region in range(15)],
    **{f'fighter/mario/model/body/{slot}/{name}': (slot + name).encode() for slot in ('c00', 'c01') for name in MODEL},
    **{f'stage/end/normal/model/floor/{name}': name.encode() for name in MODEL},
    **{f'fighter/mario/model/aura/c00/{name}': name.encode() for name in MODEL},
    'fighter/mario/model/cape/c00/model.numdlb': b'incomplete',
    'fighter/mario/motion/body/c00/a00wait1.nuanmb': b'wait',
    'fighter/mario/motion/body/c00/a00walk.nuanmb': b'walk',
    'fighter/mario/motion/body/c00/update.prc': b'swing',
}


@pytest.fixture(autouse=True)
def without_zstd(monkeypatch):
    # Blender has a zstd module, plain Python may not.
    monkeypatch.setattr(data_arc, '_decompress', unframe)


@pytest.fixture
def arc_file(tmp_path):
    data, names = build_arc(FILES, {'stream:/sound/bgm/a.nus3audio': b'music'})
    path = tmp_path / 'data.arc'
    path.write_bytes(data)
    return path, names


def test_reads_every_file(arc_file):
    arc = data_arc.GameArc(*arc_file)
    assert arc.unnamed == 0
    for path, contents in FILES.items():
        assert arc.read(path) == (contents[data_arc.LANGUAGE] if isinstance(contents, list) else contents)
    assert arc.read('stream/sound/bgm/a.nus3audio') == b'music'
    assert arc.folders['fighter/mario'].folders == ['param', 'model', 'motion']
    with pytest.raises(data_arc.ArcError, match='not in data.arc'):
        arc.read('fighter/mario/param/luigi.prc')


def test_lists_the_parts_of_fighters(arc_file):
    arc = data_arc.GameArc(*arc_file)
    # The cape's model is incomplete, and only fighters are listed.
    assert arc.fighter_models() == {'mario': {'body': ['c00', 'c01'], 'aura': ['c00']}}
    assert list(arc.fighter_models()['mario']) == ['body', 'aura']
    assert arc.fighter_animations() == {'mario': {'body': ['c00']}}


def test_leaves_out_files_without_a_name(arc_file):
    path, names = arc_file
    arc = data_arc.GameArc(path, names.replace('vl.prc', 'other.prc'))
    assert arc.unnamed == 1
    assert list(arc.folders['fighter/mario/param'].files) == ['empty.prc']
    with pytest.raises(data_arc.ArcError, match='list of file names'):
        data_arc.GameArc(path, 'nothing')


def test_names_cannot_leave_the_cache_folder(tmp_path):
    data, names = build_arc({'../../outside/a.prc': b'a', 'c:/windows/a.prc': b'b', 'fighter/..': b'c',
                             'fighter/b\\c.prc': b'd', 'fighter/good.prc': b'e'})
    path = tmp_path / 'data.arc'
    path.write_bytes(data)
    arc = data_arc.GameArc(path, names)
    # A colon only ever follows a root such as `stream:/`, so it's dropped like ArcExplorer does.
    assert set(arc.folders) == {'', 'fighter', 'c', 'c/windows'}
    assert list(arc.folders['fighter'].files) == ['good.prc']


@pytest.mark.parametrize('damage', [
    lambda data: b'',
    lambda data: b'PK' + data[2:],
    lambda data: data[:-40],
    lambda data: data[:0x40],
])
def test_damaged_arcs_are_reported(tmp_path, arc_file, damage):
    path, names = arc_file
    path.write_bytes(damage(path.read_bytes()))
    with pytest.raises(data_arc.ArcError):
        data_arc.GameArc(path, names)


def test_extracts_a_folder_once(tmp_path, arc_file):
    arc = data_arc.GameArc(*arc_file)
    folder = 'fighter/mario/motion/body/c00'
    target = tmp_path / 'cache' / folder
    assert data_arc.extract_folder(arc, folder, target) == 3
    assert sorted(path.name for path in target.iterdir()) == ['a00wait1.nuanmb', 'a00walk.nuanmb', 'update.prc']
    assert [path.name for path in target.parent.iterdir()] == ['c00']
    # What's there already is never written over.
    (target / 'update.prc').write_bytes(b'edited')
    assert data_arc.extract_folder(arc, folder, target) == 0
    assert (target / 'update.prc').read_bytes() == b'edited'
    assert data_arc.extract_folder(arc, 'fighter/nobody', tmp_path / 'nobody') == 0
    assert not (tmp_path / 'nobody').exists()


def test_failed_extraction_leaves_nothing_behind(tmp_path, arc_file, monkeypatch):
    arc = data_arc.GameArc(*arc_file)
    read = arc.read

    def fail_on_last(path):
        if path.endswith('update.prc'):
            raise data_arc.ArcError('damaged')
        return read(path)

    monkeypatch.setattr(arc, 'read', fail_on_last)
    target = tmp_path / 'cache' / 'c00'
    with pytest.raises(data_arc.ArcError):
        data_arc.extract_folder(arc, 'fighter/mario/motion/body/c00', target)
    assert list(target.parent.iterdir()) == []


def test_file_names_come_from_the_cache_then_beside_the_arc_then_a_download(tmp_path, monkeypatch):
    names = 'fighter\nmario'
    monkeypatch.setattr(data_arc, 'NAMES_SHA256', hashlib.sha256(names.encode()).hexdigest())
    downloads = []
    monkeypatch.setattr(data_arc, '_download_names', lambda: downloads.append(1) or names.encode())
    arc, cache = tmp_path / 'data.arc', tmp_path / 'cache'
    beside = tmp_path / data_arc.NAMES_FILE

    with pytest.raises(data_arc.ArcError, match='Allow Online Access is off'):
        data_arc.load_names(arc, cache, online=False)
    beside.write_text('another version')
    assert data_arc.load_names(arc, cache, online=False) == 'another version'
    assert not downloads
    assert data_arc.load_names(arc, cache) == names
    assert data_arc.load_names(arc, cache) == names
    assert len(downloads) == 1

    (cache / data_arc.NAMES_FILE).unlink()
    beside.write_bytes(names.encode())
    assert data_arc.load_names(arc, cache, online=False) == names

    beside.unlink()
    monkeypatch.setattr(data_arc, '_download_names', lambda: b'something else')
    with pytest.raises(data_arc.ArcError, match='not the expected one'):
        data_arc.load_names(arc, cache)
