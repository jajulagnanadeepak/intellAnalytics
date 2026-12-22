"""Dataset acquisition: download (or locate) the source zip and extract it into the raw layer.

Raw-layer rules:
* the original zip is archived byte-for-byte under ``data/raw/_archive/``;
* extracted files go to ``data/raw/<dataset_name>/`` and are made read-only;
* an existing raw file is never overwritten. If a file with the same name but a
  different checksum is offered, acquisition fails instead of replacing it.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import stat
import zipfile
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

import httpx

from app.core.config import Settings
from app.core.exceptions import IngestionError
from app.core.logging import get_logger

log = get_logger(__name__)

MAX_ENTRIES = 1_000
MAX_UNPACKED_BYTES = 600 * 1024 * 1024


def sha256_file(path: Path, chunk: int = 1 << 20) -> str:
    """Return the hex SHA-256 of a file."""
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()


@dataclass
class AcquisitionResult:
    zip_path: str
    zip_sha256: str
    source: str  # "url" | "local" | "existing"
    extracted_dir: str
    files: dict[str, str]  # file name -> sha256
    acquired_at: str


def _download(url: str, dest: Path) -> None:
    tmp = dest.with_suffix(".part")
    with httpx.stream("GET", url, timeout=120, follow_redirects=True) as resp:
        resp.raise_for_status()
        with tmp.open("wb") as fh:
            for chunk in resp.iter_bytes():
                fh.write(chunk)
    tmp.rename(dest)


def _obtain_zip(settings: Settings) -> tuple[Path, str]:
    """Return the archived zip path, downloading or copying it once if needed."""
    archive_dir = settings.raw_dir / "_archive"
    archive_dir.mkdir(parents=True, exist_ok=True)
    zip_name = PurePosixPath(settings.dataset_url).name or f"{settings.dataset_name}.zip"
    dest = archive_dir / zip_name
    if dest.exists():
        return dest, "existing"
    try:
        log.info("downloading dataset", extra={"url": settings.dataset_url})
        _download(settings.dataset_url, dest)
        return dest, "url"
    except Exception as exc:  # network blocked, DNS, HTTP error ...
        if settings.dataset_zip_path and Path(settings.dataset_zip_path).exists():
            log.warning("download failed, using local zip", extra={"error": str(exc), "path": str(settings.dataset_zip_path)})
            shutil.copy2(settings.dataset_zip_path, dest)
            return dest, "local"
        raise IngestionError(
            "Could not download the dataset and no DATASET_ZIP_PATH fallback is available",
            details={"url": settings.dataset_url, "error": str(exc)},
        ) from exc


def _safe_members(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    infos = zf.infolist()
    if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_UNPACKED_BYTES:
        raise IngestionError("Dataset zip exceeds safety limits", details={"entries": len(infos)})
    safe = []
    for info in infos:
        p = PurePosixPath(info.filename)
        if info.is_dir() or p.is_absolute() or ".." in p.parts or any(part.lower() == ".git" for part in p.parts):
            continue
        if stat.S_ISLNK(info.external_attr >> 16):
            continue
        safe.append(info)
    return safe


def acquire_dataset(settings: Settings) -> AcquisitionResult:
    """Make sure the raw layer holds the extracted, read-only dataset and return its manifest."""
    zip_path, source = _obtain_zip(settings)
    zip_sha = sha256_file(zip_path)
    out_dir = settings.raw_dataset_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    files: dict[str, str] = {}
    with zipfile.ZipFile(zip_path) as zf:
        for info in _safe_members(zf):
            name = PurePosixPath(info.filename).name
            target = out_dir / name
            data = zf.read(info)
            digest = hashlib.sha256(data).hexdigest()
            if target.exists():
                existing = sha256_file(target)
                if existing != digest:
                    raise IngestionError(
                        "Raw file already exists with different content; refusing to overwrite",
                        details={"file": name, "existing_sha256": existing, "incoming_sha256": digest},
                    )
            else:
                target.write_bytes(data)
                target.chmod(0o444)  # raw files are immutable
            files[name] = digest
    result = AcquisitionResult(
        zip_path=str(zip_path),
        zip_sha256=zip_sha,
        source=source,
        extracted_dir=str(out_dir),
        files=files,
        acquired_at=datetime.now(UTC).isoformat(),
    )
    manifest = out_dir.parent / f"{settings.dataset_name}.manifest.json"
    manifest.write_text(json.dumps(asdict(result), indent=2))
    log.info("dataset acquired", extra={"source": source, "files": len(files), "zip_sha256": zip_sha})
    return result
