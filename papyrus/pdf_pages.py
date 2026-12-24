"""PDF page selection, lightweight previews, text and raster output."""

import re
import tempfile
from pathlib import Path

from .errors import ensure_non_empty_output, validate_document_file
from .metadata import extract_metadata
from .parsers.quiet import suppress_library_stdout


def page_numbers(spec: str | None, total: int) -> list[int]:
    """Return distinct one-based pages in request order, checking before expansion."""
    if spec is None:
        return list(range(1, total + 1))
    if not isinstance(spec, str):
        raise ValueError("--pages must be a string such as 1,3-5")
    selected = {}
    for part in spec.split(","):
        match = re.fullmatch(r"([0-9]+)(?:\s*-\s*([0-9]+))?", part.strip())
        if not match:
            raise ValueError(f"Invalid --pages value {part!r}. Use 1,3-5")
        first, last = int(match[1]), int(match[2] or match[1])
        if not 1 <= first <= last <= total:
            raise ValueError(
                f"Invalid --pages range {part!r}. Choose ascending pages from 1 to {total}"
            )
        selected.update(dict.fromkeys(range(first, last + 1)))
    return list(selected)


def selected_pages(file_path: str, spec: str | None) -> list[int]:
    import pymupdf

    with pymupdf.open(file_path) as doc:
        return page_numbers(spec, len(doc))


def preview(file_path: str, output_format: str, info: bool, toc: bool, pages: str | None) -> dict:
    """Read bookmarks and native character counts without conversion or OCR."""
    meta = extract_metadata(file_path)
    result = {"format": output_format, "metadata": meta}
    lines = [
        f"# {meta.get('title') or meta['file']}",
        f"Type: {meta['type']}",
        f"Bytes: {meta['size_bytes']}",
    ]
    if meta["type"] == "pdf":
        import pymupdf

        with pymupdf.open(file_path) as doc:
            lines.append(f"Pages: {len(doc)}")
            selection = page_numbers(pages, len(doc))
            if info:
                result["page_stats"] = [
                    {"page": n, "characters": len(doc[n - 1].get_text().strip())} for n in selection
                ]
                lines += [
                    f"Page {p['page']}: {p['characters']} characters" for p in result["page_stats"]
                ]
            if toc:
                allowed = set(selection)
                entries = [
                    {"level": level, "title": title, "page": n}
                    for level, title, n in doc.get_toc()
                    if pages is None or n in allowed
                ]
                result["toc"] = entries
                lines.append("## Table of contents" if entries else "No embedded bookmarks.")
                for e in entries:
                    indent = "  " * (e["level"] - 1)
                    lines.append(f"{indent}- {e['title']} (p. {e['page']})")
    result["content"] = "\n\n".join(lines)
    return result


def _fast_pages(file_path: str, numbers: list[int]) -> tuple[list[str], str]:
    # Request just the selected pages. Some library versions sort the page
    # indices internally, so send them sorted and restore the caller's order.
    ordered = sorted(numbers)
    try:
        with suppress_library_stdout():
            import pymupdf4llm

            chunks = pymupdf4llm.to_markdown(
                file_path,
                pages=[n - 1 for n in ordered],
                page_chunks=True,
            )
        text = {n: chunk["text"] for n, chunk in zip(ordered, chunks, strict=True)}
        return [text[n] for n in numbers], "pymupdf4llm"
    except Exception:
        # Never fall back to a whole-document converter on a partial request.
        import pymupdf

        with pymupdf.open(file_path) as doc:
            return [doc[n - 1].get_text().strip() for n in numbers], "pymupdf-raw"


def _ocr_pages(file_path: str, numbers: list[int]) -> list[str]:
    """Give Marker exactly one page at a time, including on older backends."""
    import pymupdf
    from .parsers.heavy_path import parse_with_marker

    texts = []
    with pymupdf.open(file_path) as doc, tempfile.TemporaryDirectory() as tmp:
        for n in numbers:
            path = Path(tmp) / f"{n}.pdf"
            with pymupdf.open() as page:
                page.insert_pdf(doc, from_page=n - 1, to_page=n - 1)
                page.save(path)
            texts.append(parse_with_marker(str(path))["content"])
            path.unlink()
    return texts


def parse_pages(
    file_path: str,
    numbers: list[int],
    output_format: str,
    heavy: bool,
    by_page: bool,
    page_markers: bool,
) -> dict:
    if heavy:
        texts, parser = _ocr_pages(file_path, numbers), "marker"
    else:
        texts, parser = _fast_pages(file_path, numbers)
    ensure_non_empty_output({"content": "".join(texts)}, file_path)
    chunks = [{"page": n, "content": text} for n, text in zip(numbers, texts, strict=True)]
    parts = [
        f"<!-- Page {n} -->\n\n{text}" if page_markers else text for n, text in zip(numbers, texts)
    ]
    result = {
        "content": "\n\n".join(parts),
        "format": output_format,
        "metadata": {"parser": parser, "selected_pages": numbers},
    }
    if by_page:
        result["pages"] = chunks
    return result


def render_pages(file_path: str, pages: str, output: str, dpi: int = 150) -> list[dict]:
    """Render selected PDF pages, including vector art, to separate PNG files."""
    import pymupdf
    from .detector import detect_file_type

    if detect_file_type(file_path) != "pdf":
        raise ValueError("render requires a PDF")
    if not 36 <= dpi <= 600:
        raise ValueError("DPI must be between 36 and 600")
    validate_document_file(file_path)
    target = Path(output).expanduser()
    with pymupdf.open(file_path) as doc:
        numbers = page_numbers(pages, len(doc))
        if target.suffix.lower() == ".png" and not target.is_dir():
            if len(numbers) != 1:
                raise ValueError(
                    "For multiple pages, provide an output directory instead of a PNG file"
                )
            outputs = [target]
        else:
            outputs = [target / f"page-{n:04d}.png" for n in numbers]
        for path in outputs:
            if path.exists() or path.is_symlink():
                raise FileExistsError(f"Output already exists: {path}")
        outputs[0].parent.mkdir(parents=True, exist_ok=True)
        images = []
        for n, path in zip(numbers, outputs, strict=True):
            page = doc[n - 1]
            if page.rect.get_area() * (dpi / 72) ** 2 > 80_000_000:
                raise ValueError(f"Page {n} is too large. Reduce --dpi")
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            data = pix.tobytes("png")
            with path.open("xb") as fh:
                fh.write(data)
            images.append(
                {"page": n, "path": str(path.resolve()), "width": pix.width, "height": pix.height}
            )
    return images
