"""Lightweight, page-addressable literal search over a PDF's native text."""

import re
import unicodedata

from .detector import detect_file_type
from .errors import validate_document_file
from .pdf_pages import page_numbers


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).replace("\u00ad", "").replace("\u2010", "-")
    # Keep real compound hyphens, but allow a line break after them.
    text = re.sub(r"(?<=-)[ \t]*\r?\n", "", text)
    return " ".join(text.split())


def _snippet(text: str, start: int, end: int) -> str:
    """Limit context even when the PDF puts an entire column on one line."""
    left, right = max(0, start - 75), min(len(text), end + 75)
    return ("…" if left else "") + text[left:right].strip() + ("…" if right < len(text) else "")


def search_pdf(file_path: str, query: str, pages: str | None = None, limit: int = 10) -> dict:
    """Return the first matching passage per selected PDF page, in request order."""
    import pymupdf

    if not isinstance(query, str) or not (phrase := _normalize(query)):
        raise ValueError("Enter a non-empty search phrase.")
    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer.")
    if detect_file_type(file_path) != "pdf":
        raise ValueError("search requires a PDF")
    validate_document_file(file_path)

    pattern = re.compile(re.escape(phrase), re.IGNORECASE)
    matches = []
    has_text = False
    with pymupdf.open(file_path) as doc:
        for number in page_numbers(pages, len(doc)):
            text = _normalize(doc[number - 1].get_text())
            if not text:
                continue
            has_text = True
            match = pattern.search(text)
            if match:
                if len(matches) == limit:
                    return {"matches": matches, "truncated": True}
                matches.append({"page": number, "snippet": _snippet(text, *match.span())})

    result = {"matches": matches, "truncated": False}
    if not has_text:
        result["hint"] = "No native text on the selected pages. Try parsing with OCR (--use-heavy)."
    return result
