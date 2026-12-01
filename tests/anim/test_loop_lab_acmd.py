"""Pure Python tests for reading transition frames from ACMD scripts.

python -m pytest tests/test_loop_lab_acmd.py
"""
import importlib.util
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    'loop_lab_acmd', ROOT / 'source' / 'anim' / 'loop_lab' / 'acmd.py')
acmd = importlib.util.module_from_spec(spec)
sys.modules['loop_lab_acmd'] = acmd
spec.loader.exec_module(acmd)

# Shape of the dumped scripts (WuBoytH/SSBU-Dumped-Scripts) and of smashline source.
PACMAN_DASH = """unsafe extern "C" fn game_dash(agent: &mut L2CAgentBase) {
    frame(agent.lua_state_agent, 11.0);
    if macros::is_excute(agent) {
        WorkModule::enable_transition_term(agent.module_accessor, *FIGHTER_STATUS_TRANSITION_TERM_ID_DASH_TO_RUN);
    }
}

unsafe extern "C" fn effect_dash(agent: &mut L2CAgentBase) {
    frame(agent.lua_state_agent, 3.0);
}
"""


def test_reads_frame_before_transition_term():
    assert acmd.transition_frame(PACMAN_DASH) == 11.0


def test_wait_adds_to_the_current_frame_and_other_scripts_are_ignored():
    text = """unsafe extern "C" fn game_turndash(agent: &mut L2CAgentBase) {
    frame(agent.lua_state_agent, 15.0);
    WorkModule::enable_transition_term(agent.module_accessor, *FIGHTER_STATUS_TRANSITION_TERM_ID_DASH_TO_RUN);
}
unsafe extern "C" fn game_dash(agent: &mut L2CAgentBase) {
    let f = MotionModule::frame(agent.module_accessor);
    frame(agent.lua_state_agent, 4.0);
    wait(agent.lua_state_agent, 5.0);
    if macros::is_excute(agent) {
        WorkModule::enable_transition_term(agent.module_accessor, *FIGHTER_STATUS_TRANSITION_TERM_ID_DASH_TO_RUN);
    }
}
"""
    assert acmd.transition_frame(text) == 9.0


def test_missing_script_or_term_is_none():
    assert acmd.transition_frame('unsafe extern "C" fn game_run(agent: &mut L2CAgentBase) {}') is None
    assert acmd.transition_frame('unsafe extern "C" fn game_dash(agent: &mut L2CAgentBase) {\n}\n') is None


def test_acmd_frames_count_from_one():
    assert acmd.frame_index(11.0) == 10
    assert acmd.frame_index(1.0) == 0


def test_fighter_and_moveset_root_from_motion_folder(tmp_path):
    motion = tmp_path / 'Mod' / 'romfs' / 'fighter' / 'pacman' / 'motion' / 'body' / 'c40'
    motion.mkdir(parents=True)
    (tmp_path / 'Mod' / 'Cargo.toml').write_text('[workspace]\n')
    assert acmd.fighter_from_path(str(motion)) == 'pacman'
    assert acmd.find_moveset_root(str(motion)) == tmp_path / 'Mod'
    assert acmd.find_moveset_root(str(tmp_path)) is None
    assert acmd.fighter_from_path(str(tmp_path)) is None


def _moveset(tmp_path, with_override):
    root = tmp_path / 'Mod'
    motion = root / 'romfs' / 'fighter' / 'pacman' / 'motion' / 'body' / 'c40'
    motion.mkdir(parents=True)
    (root / 'Cargo.toml').write_text('[workspace]\n')
    # Scratch copies of other fighters and build output never count.
    scratch = root / '.temp' / 'goomba'
    scratch.mkdir(parents=True)
    (scratch / 'dash.rs').write_text(PACMAN_DASH.replace('11.0', '13.0'))
    target = root / 'target' / 'debug'
    target.mkdir(parents=True)
    (target / 'dash.rs').write_text(PACMAN_DASH.replace('11.0', '2.0'))
    if with_override:
        src = root / 'plugin' / 'src' / 'pacman' / 'acmd'
        src.mkdir(parents=True)
        (src / 'movement.rs').write_text(PACMAN_DASH.replace('11.0', '7.0'))
    return motion


def test_moveset_override_wins(tmp_path):
    motion = _moveset(tmp_path, with_override=True)
    def no_network(_url):
        raise AssertionError('should not fetch when the moveset overrides game_dash')
    frame, source = acmd.resolve_dash_to_run(str(motion), fetch=no_network)
    assert frame == 7.0
    assert source.endswith('movement.rs')


def test_falls_back_to_base_fighter_dump(tmp_path):
    motion = _moveset(tmp_path, with_override=False)
    urls = []
    def fake_fetch(url):
        urls.append(url)
        return PACMAN_DASH
    frame, source = acmd.resolve_dash_to_run(str(motion), fetch=fake_fetch)
    assert frame == 11.0
    assert urls == [acmd.dump_url('pacman', 'Dash')]
    assert urls[0] == ('https://raw.githubusercontent.com/WuBoytH/SSBU-Dumped-Scripts/'
                       'main/smashline/lua2cpp_pacman/pacman/Dash.txt')
    assert source == urls[0]


def test_explicit_source_folder_is_searched(tmp_path):
    motion = _moveset(tmp_path, with_override=False)
    other = tmp_path / 'OtherSrc'
    other.mkdir()
    (other / 'dash.rs').write_text(PACMAN_DASH.replace('11.0', '5.0'))
    frame, _source = acmd.resolve_dash_to_run(str(motion), source_folder=str(other),
                                              fetch=lambda url: PACMAN_DASH)
    assert frame == 5.0


def test_unresolvable_raises_a_readable_error(tmp_path):
    with pytest.raises(LookupError, match='fighter'):
        acmd.resolve_dash_to_run(str(tmp_path), fetch=lambda url: PACMAN_DASH)
    motion = _moveset(tmp_path, with_override=False)
    def offline(_url):
        raise OSError('no network')
    with pytest.raises(LookupError, match='no network'):
        acmd.resolve_dash_to_run(str(motion), fetch=offline)
