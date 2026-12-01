# *_blender.py and *_gpu.py tests need Blender's own Python; run *_blender.py with run_blender_test.py.
import sys
from pathlib import Path

_HELPERS = str(Path(__file__).resolve().parent / 'helpers')
if _HELPERS not in sys.path:
    sys.path.insert(0, _HELPERS)

collect_ignore_glob = ['*_blender.py', '*_gpu.py', 'benchmarks/*', 'tools/*', 'helpers/*']
