"""Readiness probes. No network requests, model downloads or persistent writes."""

import importlib
import sys
import tempfile
from importlib.util import find_spec

from . import __version__
from .cache import get_cache_dir
from .parsers.quiet import suppress_library_stdout
from .settings import config_path


def diagnose() -> dict:
    checks = []

    def check(name, status, detail):
        checks.append({"name": name, "status": status, "detail": detail})

    check("Markdown / TXT", "ok", "Built in")
    for label, module in [
        ("PDF", "pymupdf"),
        ("PDF Markdown", "pymupdf4llm"),
        ("HTML / Office", "markitdown"),
        ("DOCX", "docx"),
        ("PPTX", "pptx"),
        ("XLSX", "openpyxl"),
        ("MCP", "papyrus.mcp_server"),
    ]:
        try:
            with suppress_library_stdout():
                importlib.import_module(module)
            check(label, "ok", module)
        except Exception as exc:
            check(label, "error", f"{module} unavailable: {exc}")
    if find_spec("marker"):
        check("OCR", "ok", "Marker installed. Model weights not checked.")
    else:
        check("OCR", "warning", "Optional Marker backend missing. Use --use-fast for text PDFs.")
    directory = get_cache_dir()
    probe = directory
    try:
        while not probe.exists() and probe != probe.parent:
            probe = probe.parent
        with tempfile.NamedTemporaryFile(dir=probe, prefix=".papyrus-probe-"):
            pass
        check("Cache", "ok", str(directory))
    except OSError as exc:
        check("Cache", "warning", f"{directory}: {exc}. Use --no-cache or set PAPYRUS_CACHE_DIR.")
    return {
        "ok": not any(item["status"] == "error" for item in checks),
        "version": __version__,
        "python": sys.executable,
        "config": str(config_path()),
        "checks": checks,
    }
