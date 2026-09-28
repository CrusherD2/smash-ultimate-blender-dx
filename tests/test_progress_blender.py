"""Shared progress: percentage and count, nesting, throttled redraws and Esc.

Run with Blender --background --factory-startup --python-exit-code 1
--python this_file.
"""
from pathlib import Path
fixture = Path(__file__).with_name('test_addon_registration_blender.py')
exec(compile(fixture.read_text(encoding='utf-8').split('addon_utils.disable(MODULE')[0], str(fixture), 'exec'))

progress = importlib.import_module(MODULE + '.source.progress')
Progress = progress.Progress

# Count and percentage for a flat batch.
with Progress(total=40, label='Exporting') as batch:
    batch.update(11, 'a00wait1')
    headline, detail = progress.badge_lines()
    assert headline == '27%   12 / 40', headline
    assert 'Exporting' in detail and 'a00wait1' in detail, detail
assert progress._stack == [] and progress.badge_lines() == ('', '')

# A nested step fills its parent's current item; the count stays the batch's.
with Progress(total=4, label='Batch') as outer:
    outer.update(1, 'second')
    with Progress(label='Baking') as inner:
        inner.set_fraction(0.5)
        assert abs(progress.overall_fraction() - 0.375) < 1e-9, progress.overall_fraction()
        headline, detail = progress.badge_lines()
        assert headline == '37%   2 / 4', headline
        assert 'Baking' in detail and 'second' in detail, detail
    outer.update(4)
    assert progress.overall_fraction() == 1.0
    assert progress.badge_lines()[0] == '100%   4 / 4'

# Fraction-only work shows just a percentage, and update_current reaches it.
with Progress(label='Model') as only:
    progress.update_current(0.65, 'textures')
    assert progress.badge_lines()[0] == '65%'
progress.update_current(0.5)  # no progress running: harmless

# Esc latches on the outermost step and every nested step sees it.
presses = []
progress.escape_pressed = lambda: bool(presses and presses.pop())
with Progress(total=3, cancellable=True) as batch:
    assert not batch.cancel_requested
    with Progress() as inner:
        presses.append(True)
        assert inner.cancel_requested
    assert batch.cancel_requested  # stays latched after the key is released
    assert 'Stopping' in progress.badge_lines()[1]
with Progress(total=3) as batch:
    presses.append(True)
    assert not batch.cancel_requested

# Forced redraws are throttled by interval and by their own cost.
now = [100.0]
redraws = []
progress.clock = lambda: now[0]
progress._locate_cursor = lambda context: None
progress._add_draw_handlers = lambda: None
progress._remove_draw_handlers = lambda: None
progress._redraw_all = lambda context: None


def fake_redraw(context):
    redraws.append(now[0])
    now[0] += 0.05  # each redraw costs 50 ms


progress._redraw_cursor_region = fake_redraw
progress._show_badge = lambda: True
with Progress(total=100) as batch:
    assert len(redraws) == 1  # entering forces one
    for step in range(100):
        now[0] += 0.01
        batch.update(step)
    # 50 ms per redraw at a 10% budget means one every 0.5 s at most.
    gaps = [b - a for a, b in zip(redraws, redraws[1:])]
    assert all(gap >= 0.5 - 1e-9 for gap in gaps), gaps
    assert len(redraws) <= 4, redraws

# The old decorator still works on top of the new helper.
export_progress = importlib.import_module(MODULE + '.source.export_progress')


@export_progress.export_progress
def exporter():
    assert len(progress._stack) == 1
    return 'done'


assert exporter() == 'done' and progress._stack == []

print('PROGRESS PASSED')
profile.cleanup()
