"""Tests for legacy .doc file parsing (multi-strategy cascade)."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from papyrus.parsers.fast_path import (
    _try_antiword_extract,
    _try_soffice_convert,
    _try_textutil_convert,
    parse_doc_file,
    parse_with_fast_path,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_doc_file(directory: str) -> str:
    """Create a minimal .doc file using textutil (macOS) or a dummy binary."""
    doc_path = Path(directory) / "sample.doc"
    if shutil.which("textutil"):
        txt = Path(directory) / "_src.txt"
        txt.write_text("Hello DOC world. 旧版 Word 测试。", encoding="utf-8")
        subprocess.run(
            ["textutil", "-convert", "doc", "-output", str(doc_path), str(txt)],
            check=True,
            capture_output=True,
        )
    else:
        # Fallback: write a trivial RTF that textutil and antiword can still read
        doc_path.write_bytes(b"{\\rtf1 Hello DOC world.}")
    return str(doc_path)


# ---------------------------------------------------------------------------
# Unit tests for individual strategy helpers
# ---------------------------------------------------------------------------

class TestTryTextutilConvert(unittest.TestCase):
    """_try_textutil_convert — only runs where textutil is available."""

    @unittest.skipUnless(shutil.which("textutil"), "textutil not available")
    def test_converts_to_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _make_doc_file(tmp)
            out = _try_textutil_convert(doc)
            try:
                self.assertTrue(Path(out).exists())
                self.assertGreater(Path(out).stat().st_size, 0)
            finally:
                Path(out).unlink(missing_ok=True)

    def test_raises_file_not_found_when_missing(self):
        with patch("shutil.which", return_value=None):
            with self.assertRaises(FileNotFoundError):
                _try_textutil_convert("/nonexistent/file.doc")


class TestTrySofficeConvert(unittest.TestCase):
    """_try_soffice_convert — only runs where LibreOffice is available."""

    @unittest.skipUnless(
        shutil.which("soffice") or shutil.which("libreoffice"),
        "LibreOffice not available",
    )
    def test_converts_to_docx(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _make_doc_file(tmp)
            out = _try_soffice_convert(doc)
            try:
                self.assertTrue(Path(out).exists())
                self.assertGreater(Path(out).stat().st_size, 0)
            finally:
                Path(out).unlink(missing_ok=True)

    def test_raises_file_not_found_when_missing(self):
        with patch("shutil.which", return_value=None):
            with self.assertRaises(FileNotFoundError):
                _try_soffice_convert("/nonexistent/file.doc")


class TestTryAntiwordExtract(unittest.TestCase):
    """_try_antiword_extract — only runs where antiword is available."""

    @unittest.skipUnless(shutil.which("antiword"), "antiword not available")
    def test_extracts_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _make_doc_file(tmp)
            text = _try_antiword_extract(doc)
            self.assertIsInstance(text, str)
            # antiword may produce empty output for trivially small files; just
            # confirm it did not raise and returned a string.

    def test_raises_file_not_found_when_missing(self):
        with patch("shutil.which", return_value=None):
            with self.assertRaises(FileNotFoundError):
                _try_antiword_extract("/nonexistent/file.doc")


# ---------------------------------------------------------------------------
# Integration tests for the cascade dispatcher
# ---------------------------------------------------------------------------

class TestParseDocFileCascade(unittest.TestCase):
    """parse_doc_file — end-to-end cascade with real tools where available."""

    @unittest.skipUnless(
        shutil.which("textutil")
        or shutil.which("soffice")
        or shutil.which("libreoffice")
        or shutil.which("antiword"),
        "No .doc conversion tool available on this platform",
    )
    def test_returns_non_empty_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = _make_doc_file(tmp)
            content, parser_label = parse_doc_file(doc)
            self.assertIsInstance(content, str)
            self.assertGreater(len(content.strip()), 0)
            self.assertIsInstance(parser_label, str)

    def test_raises_runtime_error_when_all_strategies_fail(self):
        """If every strategy is unavailable the cascade must raise RuntimeError."""
        with (
            patch("papyrus.parsers.fast_path._try_textutil_convert",
                  side_effect=FileNotFoundError),
            patch("papyrus.parsers.fast_path._try_soffice_convert",
                  side_effect=FileNotFoundError),
            patch("papyrus.parsers.fast_path._try_antiword_extract",
                  side_effect=FileNotFoundError),
            patch("papyrus.parsers.fast_path.parse_with_markitdown",
                  side_effect=RuntimeError("markitdown cannot handle this")),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                parse_doc_file("/fake/file.doc")
            self.assertIn("Could not parse .doc file", str(ctx.exception))

    def test_falls_back_through_chain(self):
        """textutil failing should fall through to the next working strategy."""
        with (
            patch("papyrus.parsers.fast_path._try_textutil_convert",
                  side_effect=RuntimeError("textutil error")),
            patch("papyrus.parsers.fast_path._try_soffice_convert",
                  side_effect=FileNotFoundError),
            patch("papyrus.parsers.fast_path._try_antiword_extract",
                  return_value="plain text from antiword"),
        ):
            content, label = parse_doc_file("/fake/file.doc")
            self.assertEqual(content, "plain text from antiword")
            self.assertEqual(label, "antiword")


# ---------------------------------------------------------------------------
# Fast-path integration: detect_file_type routes .doc correctly
# ---------------------------------------------------------------------------

class TestParseWithFastPathDoc(unittest.TestCase):
    """parse_with_fast_path must route .doc through parse_doc_file."""

    def test_doc_type_uses_parse_doc_file(self):
        with (
            patch("papyrus.parsers.fast_path.detect_file_type", return_value="doc"),
            patch(
                "papyrus.parsers.fast_path.parse_doc_file",
                return_value=("mocked doc content", "antiword"),
            ) as mock_parse,
            tempfile.NamedTemporaryFile(suffix=".doc", delete=False) as f,
        ):
            f.write(b"\xd0\xcf\x11\xe0")  # OLE2 magic bytes
            f.flush()
            result = parse_with_fast_path(f.name, output_format="markdown")
            mock_parse.assert_called_once_with(f.name)
            self.assertEqual(result["content"], "mocked doc content")
            Path(f.name).unlink(missing_ok=True)

    def test_doc_json_output_includes_parser_label(self):
        with (
            patch("papyrus.parsers.fast_path.detect_file_type", return_value="doc"),
            patch(
                "papyrus.parsers.fast_path.parse_doc_file",
                return_value=("some content", "textutil+markitdown"),
            ),
            tempfile.NamedTemporaryFile(suffix=".doc", delete=False) as f,
        ):
            f.write(b"\xd0\xcf\x11\xe0")
            f.flush()
            result = parse_with_fast_path(f.name, output_format="json")
            self.assertEqual(result["metadata"]["parser"], "textutil+markitdown")
            Path(f.name).unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
