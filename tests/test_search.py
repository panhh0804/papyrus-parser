import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from click.testing import CliRunner

from papyrus.cli import cli, parse_document
from papyrus.mcp_server import MCPServer
from papyrus.search import search_pdf


class PdfSearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "no bookmarks.pdf"
        with pymupdf.open() as doc:
            for text in (
                "Heading\nPre-\ntraining Procedure\n[1] Costs $2.\nCost",
                "A.2 Pre-training\nProcedure\nCosts $4.",
                "",
            ):
                page = doc.new_page()
                if text:
                    page.insert_text((30, 40), text)
            doc.save(self.path)
        self.file = str(self.path)

    def test_cli_matches_literal_text_across_lines_without_conversion(self):
        with patch("papyrus.pdf_pages._fast_pages") as fast, patch(
            "papyrus.pdf_pages._ocr_pages"
        ) as heavy:
            result = CliRunner().invoke(cli, ["search", self.file, "pRE-training  procedure"])
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual(
                result.output.splitlines(),
                [
                    "Page 1: Heading Pre-training Procedure [1] Costs $2. Cost",
                    "Page 2: A.2 Pre-training Procedure Costs $4.",
                ],
            )
            fast.assert_not_called()
            heavy.assert_not_called()
        self.assertEqual(len(search_pdf(self.file, "[1] Costs $2.")["matches"]), 1)
        self.assertEqual(search_pdf(self.file, ".*")["matches"], [])

    def test_limit_counts_unique_pages_in_request_order(self):
        args = ["search", self.file, "Cost", "--pages", "2,2,1-3", "--limit", "1", "-f", "json"]
        result = CliRunner().invoke(cli, args)
        self.assertEqual(result.exit_code, 0, result.output)
        hits = json.loads(result.output)
        self.assertTrue(hits["truncated"])
        self.assertEqual([m["page"] for m in hits["matches"]], [2])
        self.assertFalse(search_pdf(self.file, "Cost", limit=2)["truncated"])
        self.assertFalse(search_pdf(self.file, "Cost", "1,1", 1)["truncated"])

    def test_empty_text_and_no_match_are_distinct(self):
        self.assertEqual(search_pdf(self.file, "zzz"), {"matches": [], "truncated": False})
        scan = search_pdf(self.file, "zzz", "3")
        self.assertEqual(scan["matches"], [])
        self.assertIn("--use-heavy", scan["hint"])

    def test_long_context_stays_bounded_and_includes_unicode(self):
        text = "a" * 10000 + "实验结果 ＡＢＣ" + "b" * 10000
        with patch.object(pymupdf.Page, "get_text", return_value=text):
            hit = search_pdf(self.file, "实验结果 abc", "1")["matches"][0]
        self.assertIn("实验结果 ABC", hit["snippet"])
        self.assertLess(len(hit["snippet"]), 170)

    def test_invalid_queries_and_damaged_input(self):
        for options in [["  "], ["abc", "--limit", "0"], ["a", "--pages", "4"]]:
            result = CliRunner().invoke(cli, ["search", self.file, *options])
            self.assertNotEqual(result.exit_code, 0)
        with self.assertRaises(ValueError):
            search_pdf(self.file, "x", limit=True)
        other = self.path.with_suffix(".txt")
        other.write_text("hello")
        with self.assertRaisesRegex(ValueError, "PDF"):
            search_pdf(str(other), "abc")
        self.path.write_bytes(b"not a PDF")
        result = CliRunner().invoke(cli, ["search", self.file, "abc"])
        self.assertIn("Suggestion:", result.output)
        self.assertEqual(result.exit_code, 1)

    def test_mcp_search_and_numbered_read_reuse_cli_cache_without_changing_it(self):
        server = MCPServer()
        args = {"file_path": self.file, "query": "pre-training", "limit": 1, "pages": "2-3"}
        result = server.call_tool({"name": "search_pdf", "arguments": args})
        self.assertFalse(result["isError"])
        data = json.loads(result["content"][0]["text"])
        self.assertEqual(data, result["structuredContent"])
        self.assertEqual([m["page"] for m in data["matches"]], [2])
        with patch.dict("os.environ", PAPYRUS_CACHE_DIR=str(self.path.parent / "cache")):
            original = parse_document(
                self.file, pages="2", by_page=True, force_fast=True, use_cache=True
            )
            args = {
                "file_path": self.file,
                "pages": "2",
                "by_page": True,
                "use_fast": True,
                "use_cache": True,
            }
            response = server.call_tool({"name": "parse_document", "arguments": args})
            data = response["structuredContent"]
            self.assertTrue(data["metadata"]["cache_hit"])
            self.assertNotIn("content", data)
            self.assertEqual(data["pages"], original["pages"])
            self.assertEqual(json.loads(response["content"][0]["text"]), data)
            cli_result = parse_document(
                self.file, pages="2", by_page=True, force_fast=True, use_cache=True
            )
            self.assertEqual(cli_result["content"], original["content"])

    def test_locked_pdfs_return_recovery_hint(self):
        path = self.path.with_name("locked.pdf")
        with pymupdf.open(self.file) as doc:
            doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="test", owner_pw="owner")
        result = MCPServer().call_tool(
            {"name": "search_pdf", "arguments": {"file_path": str(path), "query": "abc"}}
        )
        self.assertTrue(result["isError"])
        self.assertIn("Unlock", result["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
