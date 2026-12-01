"""Launch Blender tests with user paths isolated before Blender starts.

python tests/run_blender_test.py --blender /path/to/blender tests/test_motion_list_blender.py
python tests/run_blender_test.py --blender /path/to/blender          # every tests/test_*_blender.py

--blender defaults to the BLENDER environment variable. With one test its
output is printed as it ran; with several, each gets a PASS/FAIL line and only
failures show their output. The exit code is nonzero if any test failed.
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time


def run(blender, test):
    with tempfile.TemporaryDirectory(prefix='sub_blender_profile_') as folder:
        environment = os.environ.copy()
        environment['BLENDER_USER_RESOURCES'] = folder
        for name in ('CONFIG', 'SCRIPTS', 'EXTENSIONS', 'DATAFILES'):
            path = Path(folder)/name.lower()
            path.mkdir()
            environment['BLENDER_USER_' + name] = str(path)
        helpers = str(Path(__file__).resolve().parent / 'helpers')
        existing_pypath = environment.get('PYTHONPATH', '')
        environment['PYTHONPATH'] = f'{helpers}{os.pathsep}{existing_pypath}' if existing_pypath else helpers
        return subprocess.run([
            blender, '--background', '--factory-startup', '--python-exit-code', '1',
            '--python', str(test.resolve()),
        ], env=environment, capture_output=True, text=True, encoding='utf-8', errors='replace',
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))


def main():
    # Blender's output can hold characters (the add-on prints emoji) that a
    # Windows cp1252 console can't encode.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors='replace')
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--blender', default=os.environ.get('BLENDER'),
                        help='Blender executable (default: $BLENDER)')
    parser.add_argument('tests', type=Path, nargs='*')
    args = parser.parse_args()
    if not args.blender:
        parser.error('pass --blender or set BLENDER')

    if len(args.tests) == 1:
        result = run(args.blender, args.tests[0])
        print(result.stdout, end='')
        print(result.stderr, end='', file=sys.stderr)
        return result.returncode

    tests_root = Path(__file__).parent
    tests = args.tests or sorted(
        p for p in tests_root.rglob('test_*_blender.py')
        if not any(part in ('benchmarks', 'tools', 'helpers') for part in p.relative_to(tests_root).parts)
    )
    failed = []
    for test in tests:
        started = time.perf_counter()
        result = run(args.blender, test)
        passed = result.returncode == 0
        print(f'{"PASS" if passed else "FAIL"} {time.perf_counter() - started:6.1f}s {test.name}', flush=True)
        if not passed:
            failed.append(test.name)
            output = (result.stdout + result.stderr).strip().splitlines()
            print('    ' + '\n    '.join(output[-15:]), flush=True)
    print(f'{len(tests) - len(failed)} passed, {len(failed)} failed' + (': ' + ' '.join(failed) if failed else ''))
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
