"""Fast path: lightweight parsing using pymupdf4llm and markitdown."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Dict, Any

from ..detector import detect_file_type

try:
    import pymupdf4llm
    HAS_PYMUPDF4LLM = True
except ImportError:
    HAS_PYMUPDF4LLM = False

try:
    import fitz  # PyMuPDF
    HAS_FITZ = True
except ImportError:
    HAS_FITZ = False

try:
    import markitdown
    HAS_MARKITDOWN = True
except ImportError:
    HAS_MARKITDOWN = False


@contextlib.contextmanager
def _suppress_library_stdout():
    """Suppress noisy Python and C-level stdout from third-party parsers."""
    sys_stdout = io.StringIO()
    saved_fd = os.dup(1)
    try:
        with tempfile.TemporaryFile(mode="w+b") as tmp:
            os.dup2(tmp.fileno(), 1)
            with contextlib.redirect_stdout(sys_stdout):
                yield
    finally:
        os.dup2(saved_fd, 1)
        os.close(saved_fd)


def parse_pdf_with_pymupdf4llm(file_path: str) -> str:
    """Parse PDF using pymupdf4llm (optimized for LLM consumption)."""
    if not HAS_PYMUPDF4LLM:
        raise ImportError("pymupdf4llm not installed. Run: pip install pymupdf4llm")

    with _suppress_library_stdout():
        md_text = pymupdf4llm.to_markdown(file_path)
    return md_text


def parse_pdf_with_fitz_raw(file_path: str) -> str:
    """Parse PDF using raw PyMuPDF fitz API (stable fallback for large files)."""
    if not HAS_FITZ:
        raise ImportError("PyMuPDF not installed. Run: pip install pymupdf")

    doc = fitz.open(file_path)
    try:
        pages = []
        for page_num, page in enumerate(doc, start=1):
            text = page.get_text().strip()
            if text:
                pages.append(f"## Page {page_num}\n\n{text}")
        return "\n\n".join(pages) if pages else ""
    finally:
        doc.close()


def parse_with_markitdown(file_path: str) -> str:
    """Parse document using markitdown (supports PDF, DOCX, images, etc.)."""
    if not HAS_MARKITDOWN:
        raise ImportError("markitdown not installed. Run: pip install markitdown")

    converter = markitdown.MarkItDown()
    with _suppress_library_stdout():
        result = converter.convert(file_path)
    return result.text_content


def _try_textutil_convert(doc_path: str) -> str:
    """
    Strategy 1 (macOS): Convert .doc → .docx using the built-in textutil command.

    Returns the path to a temporary .docx file (caller must delete).
    Raises RuntimeError / FileNotFoundError when unavailable or failed.
    """
    if shutil.which("textutil") is None:
        raise FileNotFoundError("textutil not found (macOS only)")

    fd, out_path = tempfile.mkstemp(suffix=".docx", prefix="papyrus-doc-")
    os.close(fd)
    try:
        r = subprocess.run(
            ["textutil", "-convert", "docx", "-output", out_path, doc_path],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode != 0:
            raise RuntimeError(
                f"textutil exited {r.returncode}: {r.stderr.strip()}"
            )
        return out_path
    except Exception:
        Path(out_path).unlink(missing_ok=True)
        raise


def _try_soffice_convert(doc_path: str) -> str:
    """
    Strategy 2 (Linux / Windows / macOS with LibreOffice):
    Convert .doc → .docx using LibreOffice in headless mode.

    Returns the path to a temporary .docx file (caller must delete).
    Raises RuntimeError / FileNotFoundError when unavailable or failed.
    """
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if soffice is None:
        raise FileNotFoundError("soffice / libreoffice not found")

    tmp_dir = tempfile.mkdtemp(prefix="papyrus-lo-")
    try:
        r = subprocess.run(
            [soffice, "--headless", "--convert-to", "docx",
             "--outdir", tmp_dir, doc_path],
            capture_output=True, text=True, timeout=120,
        )
        if r.returncode != 0:
            raise RuntimeError(
                f"LibreOffice exited {r.returncode}: {r.stderr.strip()}"
            )
        stem = Path(doc_path).stem
        converted = Path(tmp_dir) / f"{stem}.docx"
        if not converted.exists():
            candidates = list(Path(tmp_dir).glob("*.docx"))
            if not candidates:
                raise RuntimeError("LibreOffice produced no .docx output")
            converted = candidates[0]

        # Move out of tmp_dir so we can clean up the directory
        fd, out_path = tempfile.mkstemp(suffix=".docx", prefix="papyrus-doc-")
        os.close(fd)
        shutil.move(str(converted), out_path)
        return out_path
    except Exception:
        raise
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _try_antiword_extract(doc_path: str) -> str:
    """
    Strategy 3 (cross-platform): Extract plain text from .doc using antiword.

    Unlike the other strategies this does NOT produce a .docx file —
    it returns the extracted text directly as a string.
    Raises RuntimeError / FileNotFoundError when unavailable or failed.
    """
    if shutil.which("antiword") is None:
        raise FileNotFoundError("antiword not found")

    r = subprocess.run(
        ["antiword", doc_path],
        capture_output=True, timeout=60,
    )
    if r.returncode != 0:
        raise RuntimeError(
            f"antiword exited {r.returncode}: {r.stderr.decode(errors='replace').strip()}"
        )
    return r.stdout.decode("utf-8", errors="replace")


def parse_doc_file(file_path: str) -> tuple[str, str]:
    """
    Parse a legacy .doc file using the best available strategy on this platform.

    Cascade order:
      1. textutil   — macOS built-in, best fidelity
      2. soffice    — LibreOffice headless (Linux / Windows / macOS)
      3. antiword   — lightweight text extractor (cross-platform via pkg manager)
      4. markitdown — last-resort direct attempt (may work for some .doc variants)

    Returns:
        (content, parser_label) — the extracted markdown/text and the strategy used.

    Raises:
        RuntimeError: if all strategies fail.
    """
    errors: list[str] = []

    # --- Strategy 1: textutil (macOS) ---
    try:
        tmp_docx = _try_textutil_convert(file_path)
        try:
            return parse_with_markitdown(tmp_docx), "textutil+markitdown"
        finally:
            Path(tmp_docx).unlink(missing_ok=True)
    except FileNotFoundError:
        pass  # Not on macOS or textutil missing — try next
    except Exception as e:
        errors.append(f"textutil: {e}")

    # --- Strategy 2: LibreOffice headless (Linux / Windows / macOS) ---
    try:
        tmp_docx = _try_soffice_convert(file_path)
        try:
            return parse_with_markitdown(tmp_docx), "libreoffice+markitdown"
        finally:
            Path(tmp_docx).unlink(missing_ok=True)
    except FileNotFoundError:
        pass  # LibreOffice not installed — try next
    except Exception as e:
        errors.append(f"libreoffice: {e}")

    # --- Strategy 3: antiword (plain-text extraction, cross-platform) ---
    try:
        text = _try_antiword_extract(file_path)
        return text, "antiword"
    except FileNotFoundError:
        pass  # antiword not installed — try next
    except Exception as e:
        errors.append(f"antiword: {e}")

    # --- Strategy 4: markitdown direct (some .doc variants are RTF/XML in disguise) ---
    try:
        return parse_with_markitdown(file_path), "markitdown"
    except Exception as e:
        errors.append(f"markitdown: {e}")

    # All strategies exhausted
    hint = (
        "To fix, install one of:\n"
        "  • macOS  : textutil is built-in (no install needed)\n"
        "  • Linux  : sudo apt install libreoffice  OR  sudo apt install antiword\n"
        "  • Windows: install LibreOffice from https://www.libreoffice.org\n"
        "  • brew   : brew install antiword"
    )
    raise RuntimeError(
        f"Could not parse .doc file '{file_path}'. Tried: {', '.join(errors) or 'none succeeded'}.\n{hint}"
    )


def parse_with_fast_path(
    file_path: str,
    output_format: str = "markdown",
    use_markitdown: bool = False,
) -> Dict[str, Any]:
    """
    Parse file using fast path (lightweight parsers).

    Args:
        file_path: Path to the file
        output_format: "markdown" or "json"
        use_markitdown: Force use of markitdown instead of pymupdf4llm

    Returns:
        Dict with 'content' and 'format' keys
    """
    path = Path(file_path)

    if not path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    if output_format not in {"markdown", "json"}:
        raise ValueError(f"Unsupported output format: {output_format}")

    parser_used = "markitdown"
    suffix = path.suffix.lower()
    file_type = detect_file_type(str(path))

    if file_type in {"markdown", "txt"}:
        content = path.read_text(encoding="utf-8", errors="replace")
        parser_used = "text"
    # Try pymupdf4llm for PDFs first (if not forced to markitdown)
    elif file_type == "pdf" and not use_markitdown:
        try:
            content = parse_pdf_with_pymupdf4llm(file_path)
            parser_used = "pymupdf4llm"
        except Exception:
            # Fallback 1: raw PyMuPDF (more stable for large / tricky PDFs)
            try:
                content = parse_pdf_with_fitz_raw(file_path)
                parser_used = "pymupdf-raw"
            except Exception:
                # Fallback 2: markitdown
                content = parse_with_markitdown(file_path)
                parser_used = "markitdown"
    elif file_type == "doc":
        # Legacy .doc: try platform-appropriate strategies in cascade order
        content, parser_used = parse_doc_file(file_path)
    else:
        content = parse_with_markitdown(file_path)

    if output_format == "json":
        return {
            "content": content,
            "format": "json",
            "metadata": {
                "file": path.name,
                "size_bytes": path.stat().st_size,
                "parser": parser_used,
            },
        }

    return {
        "content": content,
        "format": "markdown",
    }
