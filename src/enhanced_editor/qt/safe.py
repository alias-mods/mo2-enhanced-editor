"""Never let an exception escape a Qt slot: PyQt6 then aborts the whole process, and here that is MO2."""
from __future__ import annotations

import functools
import inspect
import logging

log = logging.getLogger(__name__)


def safe(func):
    """Logs and swallows any exception raised by a slot or callback.

    PyQt drops signal arguments a slot does not take (currentIndexChanged's index for refresh(self)), but it
    cannot see through a *args wrapper, so the wrapper trims them itself to what `func` accepts."""
    params = inspect.signature(func).parameters.values()
    if any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params):
        limit = None
    else:
        limit = sum(1 for p in params if p.kind in (inspect.Parameter.POSITIONAL_ONLY,
                                                       inspect.Parameter.POSITIONAL_OR_KEYWORD))

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*(args if limit is None else args[:limit]), **kwargs)
        except Exception:
            log.exception(f"enhanced editor: {func.__qualname__} failed")
            return None
    return wrapper
