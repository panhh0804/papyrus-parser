"""Content-addressed cache for parsed documents."""

from __future__ import annotations

from contextlib import suppress
import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Optional

from . import __version__


def get_cache_dir() -> Path:
    """Return the Papyrus cache directory."""
    override = os.environ.get("PAPYRUS_CACHE_DIR")
    if override:
        return Path(override).expanduser()
    return Path.home() / ".cache" / "papyrus"


def file_digest(file_path: str) -> str:
    """Compute a SHA256 digest for a file without loading it all at once."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def cache_key(
    file_path: str,
    output_format: str,
    force_heavy: bool,
    force_fast: bool,
    *,
    options: dict | None = None,
) -> str:
    """Build a cache key from file content and parse options."""
    payload = {
        "version": __version__,
        "suffix": Path(file_path).suffix.lower(),
        "options": options,
        "digest": file_digest(file_path),
        "format": output_format,
        "force_heavy": force_heavy,
        "force_fast": force_fast,
    }
    raw = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_cached_result(
    file_path: str,
    output_format: str,
    force_heavy: bool,
    force_fast: bool,
    *,
    key: str | None = None,
) -> Optional[dict]:
    """Load a cached parse result, returning None on cache miss/corruption."""
    key = key or cache_key(file_path, output_format, force_heavy, force_fast)
    cache_file = get_cache_dir() / f"{key}.json"
    try:
        result = json.loads(cache_file.read_text(encoding="utf-8"))
        if not isinstance(result, dict) or not isinstance(result.get("content"), str):
            return None
        metadata = result.setdefault("metadata", {})
        # A digest may belong to two source paths, or to a new stdin file.
        from .metadata import file_metadata

        metadata.update(file_metadata(file_path))
        metadata["cache_hit"] = True
        metadata["cache_key"] = key
        return result
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def store_cached_result(
    file_path: str,
    output_format: str,
    force_heavy: bool,
    force_fast: bool,
    result: dict,
    *,
    key: str | None = None,
) -> bool:
    """Publish an entry atomically. A cache I/O failure is a nonfatal miss."""
    tmp_file = None
    try:
        key = key or cache_key(file_path, output_format, force_heavy, force_fast)
        directory = get_cache_dir()
        directory.mkdir(parents=True, exist_ok=True)
        target = directory / f"{key}.json"
        tmp_file = directory / f"{key}.json.{uuid.uuid4().hex}.tmp"
        tmp_file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        tmp_file.replace(target)
        return True
    except OSError:
        return False
    finally:
        if tmp_file is not None:
            with suppress(OSError):
                tmp_file.unlink(missing_ok=True)


def cache_info() -> dict:
    """Return cache location, file count, and byte size."""
    cache_dir = get_cache_dir()
    files = list(cache_dir.glob("*.json")) if cache_dir.exists() else []
    size_bytes = sum(p.stat().st_size for p in files if p.is_file())
    return {
        "cache_dir": str(cache_dir),
        "entries": len(files),
        "size_bytes": size_bytes,
    }


def clear_cache() -> dict:
    """Delete all Papyrus cache entries."""
    info = cache_info()
    cache_dir = get_cache_dir()
    if cache_dir.exists():
        shutil.rmtree(cache_dir)
    return info
