"""Small in-process cache for analytical results.

Results only change when the warehouse is rebuilt, so the warehouse file's identity (path, mtime,
size) is part of every key: a pipeline run invalidates the cache without any explicit call.
"""
from __future__ import annotations

import copy
import threading
from collections import OrderedDict
from collections.abc import Callable
from functools import wraps
from pathlib import Path
from typing import Any

MAX_ENTRIES = 256
_store: OrderedDict[tuple, Any] = OrderedDict()
_lock = threading.Lock()
_key_locks: dict[tuple, threading.Lock] = {}


def warehouse_version(path: Path) -> tuple[str, int, int]:
    st = Path(path).stat()
    return str(path), st.st_mtime_ns, st.st_size


def clear_cache() -> None:
    with _lock:
        _store.clear()
        _key_locks.clear()


def cached_analysis(fn: Callable) -> Callable:
    """Cache a service method by service class, method, arguments and warehouse version.

    The owning object needs a ``warehouse`` attribute with a ``path``. Arguments must be hashable.
    A per-key lock stops concurrent requests from running the same slow analysis twice. Callers get
    a copy, so changing a returned dict cannot corrupt the cached value.
    """

    @wraps(fn)
    def wrapper(self, *args, **kwargs):
        key = (type(self).__name__, fn.__name__, args, tuple(sorted(kwargs.items())), warehouse_version(self.warehouse.path),
               self.warehouse.settings_key)
        with _lock:
            if key in _store:
                _store.move_to_end(key)
                return copy.deepcopy(_store[key])
            key_lock = _key_locks.setdefault(key, threading.Lock())
        with key_lock:
            with _lock:
                if key in _store:
                    return copy.deepcopy(_store[key])
            value = fn(self, *args, **kwargs)
            with _lock:
                _store[key] = value
                _key_locks.pop(key, None)
                while len(_store) > MAX_ENTRIES:
                    _store.popitem(last=False)
        return copy.deepcopy(value)

    return wrapper
