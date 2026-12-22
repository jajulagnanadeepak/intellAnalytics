"""Give freed memory back to the operating system.

pandas and numpy free their arrays, but glibc keeps the pages for later use, so the process size does not shrink.
``malloc_trim`` returns them. Elsewhere than glibc (Windows, macOS, musl) this only runs the garbage collector.
"""
from __future__ import annotations

import ctypes
import gc
from functools import lru_cache


@lru_cache(maxsize=1)
def _trim():
    try:
        return ctypes.CDLL("libc.so.6").malloc_trim
    except (OSError, AttributeError):
        return None


def release_memory() -> bool:
    """Collect garbage and trim the heap. Returns True when the heap was trimmed."""
    gc.collect()
    trim = _trim()
    if trim is None:
        return False
    trim(0)
    return True
