"""Plan collision-free output paths before starting workers."""

from collections import Counter
from pathlib import Path
from unicodedata import normalize

from .detector import EXTENSION_MAP
from .errors import is_temporary_document


def _key(path: Path) -> str:
    # Also protect case-insensitive and Unicode-normalizing filesystems.
    return normalize("NFC", str(path)).casefold()


def discover(root: Path, destination: Path, recursive: bool) -> list[Path]:
    if root == destination:
        raise ValueError("Choose a separate batch output directory")
    candidates = root.rglob("*") if recursive else root.iterdir()
    extensions = EXTENSION_MAP.keys() - {".ppt", ".xls"}
    nested = destination.is_relative_to(root)
    return sorted(
        path
        for path in candidates
        if path.suffix.lower() in extensions
        and not is_temporary_document(path)
        and path.is_file()
        and not (nested and path.is_relative_to(destination))
    )


def plan_outputs(files, root, destination, output_format, policy, images):
    """Return jobs and skipped sources. Reserve output, error log and asset paths together."""
    extension = ".json" if output_format == "json" else ".md"
    relatives = [path.relative_to(root) for path in files]
    counts = Counter(_key(rel.with_suffix("")) for rel in relatives)
    reserved = {_key(destination / parent) for rel in relatives for parent in rel.parents}
    jobs, skipped = [], []
    for path, rel in zip(files, relatives):
        directory = destination / rel.parent
        if not directory.resolve().is_relative_to(destination):
            raise ValueError(f"Output directory resolves outside {destination}: {directory}")
        shared = counts[_key(rel.with_suffix(""))] > 1
        stem = rel.name if shared and policy == "rename" else rel.stem
        index = 1
        while True:
            base = stem if index == 1 else f"{stem}-{index}"
            output = directory / (base + extension)
            log = directory / (base + ".log")
            paths = [output, log]
            if images:
                paths.append(directory / (base + "_images"))
            if not any(_key(p) in reserved or p.exists() or p.is_symlink() for p in paths):
                reserved.update(_key(p) for p in paths)
                jobs.append((path, output, log))
                break
            if policy == "error":
                raise ValueError(f"Output conflict for {path}: {output} or its log/assets")
            if policy == "skip":
                skipped.append(path)
                break
            index += 1
    return jobs, skipped
