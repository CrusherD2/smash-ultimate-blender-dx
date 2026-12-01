"""Motion-specific blend timing follows trimmed, stretched and repeated NLA clips."""
from pathlib import Path
from types import SimpleNamespace

fixture = Path(__file__).resolve().parents[1] / 'core' / 'test_addon_registration_blender.py'
exec(compile(fixture.read_text().split('floor = importlib.import_module')[0], str(fixture), 'exec'))
motion = importlib.import_module(MODULE + '.source.swing.swing_motion')
action = SimpleNamespace(frame_range=(1., 61.))
strip = SimpleNamespace(frame_start=3., frame_end=83., action_frame_start=11.,
                        action_frame_end=31., scale=2., repeat=2., use_reverse=False,
                        use_animated_time=False, use_animated_time_cyclic=False, fcurves=[])
frame, duration, _ = motion._clip_timing(action, strip)
assert duration == 60.
assert [frame(value) for value in (3., 13., 43., 83.)] == [10., 15., 10., 30.]
strip.use_reverse = True
frame, _, _ = motion._clip_timing(action, strip)
assert [frame(value) for value in (3., 13., 43., 83.)] == [30., 25., 30., 10.]
strip.use_animated_time = strip.use_animated_time_cyclic = True
strip.fcurves = [SimpleNamespace(data_path='strip_time', mute=False, evaluate=lambda _frame: 37.)]
frame, _, _ = motion._clip_timing(action, strip)
assert frame(10.) == 16.
print('SWING BLEND SOURCE FRAMES FOLLOW NLA CLIP TIMING')
