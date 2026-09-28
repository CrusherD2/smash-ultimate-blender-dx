"""Cursor progress shared by synchronous and modal exporters (see progress.py)."""
from functools import wraps
import bpy

from .progress import Progress


class ExportProgress(Progress):
    """A fraction-reporting step; exporters fill it with ``progress.update_current``."""

    def __init__(self, context, label='Exporting'):
        super().__init__(context, label=label)


def export_progress(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with ExportProgress(bpy.context) as progress:
            result = function(*args, **kwargs)
            progress.set_fraction(1.0)
            return result
    return wrapped
