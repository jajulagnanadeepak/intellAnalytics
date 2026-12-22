"""Cache for analytical results: in memory, and on disk next to the warehouse.

Results only change when the warehouse is rebuilt, so the warehouse file's identity (path, mtime,
size) is part of every key: a pipeline run invalidates the cache without any explicit call.

The disk copy lets a small server (512 MB) serve analyses it could not afford to compute itself: the
image build runs the pipeline and the slow analyses once (``python -m app.cli prebuild``), and every
start afterwards reads their results instead of recomputing them. The files are written only by this
application into its own data folder, which is why reading them with pickle is safe.
"""
from __future__ import annotations

import copy
import hashlib
import os
import pickle
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import Any

MAX_ENTRIES = 256
_store: OrderedDict[tuple, Any] = OrderedDict()
_lock = threading.Lock()
_key_locks: dict[tuple, threading.Lock] = {}


def warehouse_version(path: Path) -> tuple[str, int, int]:
    """Identity of the warehouse file. Whole seconds: image layers keep file times in seconds only, so a nanosecond time
    taken while the image was built would never match the same file in the running container, and every saved result
    would be computed again. A rebuild takes minutes and removes the saved results anyway (pipelines/modeling.py)."""
    st = Path(path).stat()
    return str(path), st.st_mtime_ns // 1_000_000_000, st.st_size


DISK_DIR_NAME = "analysis_cache"

# Analyses that are not cached yet are computed one at a time (ANALYSIS_CONCURRENCY, default 1). Each can briefly need a few
# hundred MB; on a 512 MB server two at once would end the process. Re-entrant: an analysis that calls another cached
# analysis keeps its turn instead of waiting for itself.
_compute_slots = threading.BoundedSemaphore(max(1, int(os.environ.get("ANALYSIS_CONCURRENCY", "1"))))
_held = threading.local()


@contextmanager
def _compute_slot() -> Iterator[None]:
    """Taken before the per-key lock, never after it, so two threads can never wait for each other."""
    depth = getattr(_held, "depth", 0)
    if depth == 0:
        _compute_slots.acquire()
    _held.depth = depth + 1
    try:
        yield
    finally:
        _held.depth = depth
        if depth == 0:
            _compute_slots.release()


def disk_cache_dir(warehouse_path: Path) -> Path:
    return Path(warehouse_path).parent / DISK_DIR_NAME


def _disk_file(warehouse_path: Path, key: tuple) -> Path:
    return disk_cache_dir(warehouse_path) / f"{hashlib.sha256(repr(key).encode()).hexdigest()}.pkl"


def _read_disk(path: Path) -> tuple[bool, Any]:
    try:
        with path.open("rb") as f:
            return True, pickle.load(f)
    except FileNotFoundError:
        return False, None
    except Exception:  # damaged or from another version: compute again
        return False, None


def _write_disk(path: Path, value: Any) -> None:
    """Atomic: a reader sees the old file, the new file or none, never half a file. Failures only cost speed."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        with tmp.open("wb") as f:
            pickle.dump(value, f, protocol=pickle.HIGHEST_PROTOCOL)
        tmp.replace(path)
    except Exception:
        pass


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
        with _compute_slot(), key_lock:
            with _lock:
                if key in _store:
                    return copy.deepcopy(_store[key])
            disk = _disk_file(self.warehouse.path, key)
            found, value = _read_disk(disk)
            if not found:
                value = fn(self, *args, **kwargs)
                _write_disk(disk, value)
            with _lock:
                _store[key] = value
                _key_locks.pop(key, None)
                while len(_store) > MAX_ENTRIES:
                    _store.popitem(last=False)
        return copy.deepcopy(value)

    return wrapper
