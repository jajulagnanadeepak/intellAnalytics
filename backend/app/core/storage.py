"""Facts about the container that decide whether the warehouse can be built: memory limit and a writable DATA_DIR.

Kept free of heavy imports: the start-up gate (app/asgi.py) uses it before the application is loaded.
"""
from __future__ import annotations

import os
import uuid
from pathlib import Path

# cgroup v2 first, then v1. Outside a container neither exists and the limit is unknown.
CGROUP_LIMIT_FILES = (Path("/sys/fs/cgroup/memory.max"), Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"))
_UNLIMITED = 1 << 60  # v1 reports "no limit" as a huge number


def memory_limit_mb(files: tuple[Path, ...] = CGROUP_LIMIT_FILES) -> int | None:
    """The container's memory limit in MB, or None when there is none or it cannot be read."""
    for f in files:
        try:
            text = f.read_text().strip()
        except OSError:
            continue
        if text == "max":
            return None
        try:
            value = int(text)
        except ValueError:
            continue
        return None if value >= _UNLIMITED else value // (1024 * 1024)
    return None


def writable_problem(data_dir: Path) -> str | None:
    """None when the pipeline can write below DATA_DIR, otherwise a short reason without the path."""
    target = data_dir / "processed"
    try:
        target.mkdir(parents=True, exist_ok=True)
        probe = target / f".write-test-{uuid.uuid4().hex}"
        probe.write_bytes(b"ok")
        probe.unlink()
        return None
    except PermissionError:
        return f"DATA_DIR is not writable by this process (uid {os.getuid() if hasattr(os, 'getuid') else 'n/a'})"
    except OSError as exc:
        return f"DATA_DIR cannot be written: {type(exc).__name__}"


def memory_problem(limit_mb: int | None, needed_mb: int) -> str | None:
    if needed_mb > 0 and limit_mb is not None and limit_mb < needed_mb:
        return f"memory limit {limit_mb} MB is below the {needed_mb} MB the first pipeline run needs"
    return None
