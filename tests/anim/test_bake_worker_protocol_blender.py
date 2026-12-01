"""Deterministic worker publication/exit races and failure diagnostics."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('protocol_worker', ROOT / 'source/anim/retargeting/bake_worker.py')
worker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(worker)
baker = worker.load_baker()


def check(mode):
    jobs = []
    read_attempts = []
    original_open = Path.open

    def open_output(path, *args, **kwargs):
        if path.name == 'result-0.npz' and args == ('rb',):
            read_attempts.append(path)
            if mode == 'locked' and len(read_attempts) < 3:
                raise PermissionError('result is temporarily locked')
        return original_open(path, *args, **kwargs)

    def launch(command, stdout, **kwargs):
        assert '--factory-startup' in command
        config = Path(command[-1])
        class Process:
            returncode = None
            polls = 0
            terminated = False
            def poll(self):
                self.polls += 1
                if mode == 'cancel':
                    return self.returncode
                if self.polls == 2:
                    if mode in {'publish', 'locked'}:
                        # Publish exactly when the coordinator next polls the
                        # process, after the first scan saw no output files.
                        np.savez(config.parent / 'result-0.npz', frames=np.array([1.]),
                                 modes=np.array(['XYZ']), loc0=np.zeros((1, 3)),
                                 rot0=np.zeros((1, 3)), scale0=np.ones((1, 3)))
                    stdout.write('worker diagnostic sentinel\n')
                    stdout.flush()
                    self.returncode = 7 if mode == 'crash' else 0
                return self.returncode
            def terminate(self):
                self.terminated = True
                self.returncode = -1
            def wait(self):
                assert self.returncode is not None
                return self.returncode
        process = Process()
        jobs.append(process)
        return process
    fake_bpy = SimpleNamespace(
        app=SimpleNamespace(binary_path='blender'),
        ops=SimpleNamespace(wm=SimpleNamespace(save_as_mainfile=lambda *a, **k: None)),
        data=SimpleNamespace(scenes=[], libraries=SimpleNamespace(write=lambda *a, **k: None)))
    context = SimpleNamespace(scene=SimpleNamespace(name='Scene'), view_layer=SimpleNamespace(name='ViewLayer'))
    obj = SimpleNamespace(name='Armature')
    action = type('Action', (), {'name': 'Clip'})()
    with patch.object(baker, 'bpy', fake_bpy), patch.object(baker.subprocess, 'Popen', launch), \
         patch.object(baker.time, 'sleep', lambda _: None), patch.object(Path, 'open', open_output):
        samples = baker._parallel_samples(context, obj, obj, [action], [], [], [None],
                                          lambda _: None, lambda: mode == 'cancel')
        if mode in {'crash', 'missing'}:
            try:
                list(samples)
            except RuntimeError as error:
                message = str(error)
                assert 'worker diagnostic sentinel' in message, message
                assert ('(7)' in message if mode == 'crash' else 'Clip' in message), message
            else:
                raise AssertionError('Expected worker failure')
        else:
            results = list(samples)
            assert len(results) == (0 if mode == 'cancel' else 1)
            if results:
                assert results[0][0] == 0
                assert results[0][1][1] == ['XYZ']
    assert jobs and jobs[0].returncode is not None
    if mode == 'cancel':
        assert jobs[0].terminated
    if mode == 'locked':
        assert len(read_attempts) == 3
    print('PASS worker protocol:', mode)


for mode in ('publish', 'locked', 'missing', 'crash', 'cancel'):
    check(mode)
