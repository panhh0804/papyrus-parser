import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from papyrus.cli import cli, parse_document
from papyrus.mcp_server import MCPServer
from papyrus.pdf_pages import page_numbers
from test_images import PNG_BYTES


class PdfPageTests(unittest.TestCase):
    def setUp(self):
        import pymupdf

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "report.pdf"
        env = patch.dict(os.environ, PAPYRUS_CACHE_DIR=str(self.root / "cache"))
        env.start()
        self.addCleanup(env.stop)
        with pymupdf.open() as doc:
            for word in ["Alpha", "Bravo", "Charlie"]:
                page = doc.new_page(width=360, height=300)
                page.insert_text((36, 50), word + " is the label of this test page.")
                page.draw_rect(pymupdf.Rect(40, 110, 90, 160), fill=(1, 0, 0))
                page.insert_image(pymupdf.Rect(36, 72, 50, 86), stream=PNG_BYTES)
            doc.set_toc([[1, "Main", 1], [2, "Second", 2], [1, "Final", 3]])
            doc.set_metadata({"title": "Page checks"})
            doc.save(self.path)

    def test_validate_before_expanding_ranges(self):
        self.assertEqual(page_numbers("3, 1-2, 1", 3), [3, 1, 2])
        for bad in ["", "0", "-2", "1,", "3-2", "1-100000000000", "4", "1:3"]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                page_numbers(bad, 3)
        other = self.root / "nonpdf.txt"
        other.write_text("test")
        with self.assertRaisesRegex(ValueError, "PDF"):
            parse_document(str(other), pages="1")

    def test_page_content_and_cache_isolation(self):
        def parse(spec, **kwargs):
            return parse_document(
                str(self.path), pages=spec, force_fast=True, use_cache=True, **kwargs
            )

        first = parse("2", by_page=True)
        self.assertEqual(first["format"], "json")
        self.assertEqual(first["metadata"]["pages"], 3)
        self.assertEqual(first["pages"][0]["page"], 2)
        self.assertIn("Bravo", first["pages"][0]["content"])
        self.assertNotIn("Alpha", first["content"])
        self.assertTrue(parse("2", by_page=True)["metadata"]["cache_hit"])
        different = parse("3,1", by_page=True)
        self.assertFalse(different["metadata"]["cache_hit"])
        self.assertEqual([p["page"] for p in different["pages"]], [3, 1])
        self.assertIn("Charlie", different["pages"][0]["content"])
        self.assertIn("Alpha", different["pages"][1]["content"])
        marked = parse("2", page_markers=True)
        self.assertIn("<!-- Page 2 -->", marked["content"])
        self.assertNotIn("<!-- Page", parse("2")["content"])

    def test_images_are_limited_to_selected_pages_even_on_cache_hit(self):
        for n in [1, 2]:
            result = parse_document(
                str(self.path),
                pages="3",
                force_fast=True,
                use_cache=True,
                image_dir=str(self.root / f"img{n}"),
                extract_images_flag=True,
            )
            self.assertEqual([i["page"] for i in result["assets"]["images"]], [3])
            self.assertEqual(result["metadata"]["cache_hit"], n == 2)

    def test_preview_has_bookmarks_no_conversion_and_no_body(self):
        with patch("papyrus.cli._do_parse", side_effect=AssertionError):
            result = parse_document(str(self.path), "json", toc=True, info=True, pages="2")
        self.assertEqual(result["metadata"]["title"], "Page checks")
        self.assertEqual(result["metadata"]["pages"], 3)
        self.assertEqual(result["toc"], [{"level": 2, "title": "Second", "page": 2}])
        self.assertEqual(len(result["page_stats"]), 1)
        self.assertGreater(result["page_stats"][0]["characters"], 20)
        self.assertNotIn("Bravo", json.dumps(result))
        self.assertNotIn("page_stats", parse_document(str(self.path), toc=True))

    def test_fast_backend_receives_only_requested_indices_and_fallback_is_bounded(self):
        import pymupdf4llm

        with patch.object(pymupdf4llm, "to_markdown", return_value=[{"text": "Bravo"}]) as convert:
            parse_document(str(self.path), pages="2", force_fast=True, use_cache=False)
            self.assertEqual(convert.call_args.kwargs["pages"], [1])
        with patch.object(pymupdf4llm, "to_markdown", side_effect=ValueError):
            result = parse_document(str(self.path), pages="3", force_fast=True, use_cache=False)
        self.assertEqual(result["metadata"]["parser"], "pymupdf-raw")
        self.assertNotIn("Bravo", result["content"])
        self.assertIn("Charlie", result["content"])

    def test_render_single_and_multiple_pages_without_overwriting(self):
        runner = CliRunner()
        output = self.root / "a.png"
        args = ["render", str(self.path), "--pages", "3", "--dpi", "72", "-o", str(output)]
        result = runner.invoke(cli, args)
        self.assertEqual(result.exit_code, 0, result.output)
        data = output.read_bytes()
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(struct.unpack(">II", data[16:24]), (360, 300))
        self.assertNotEqual(runner.invoke(cli, args).exit_code, 0)
        self.assertEqual(output.read_bytes(), data)
        args[3] = "1,3"
        self.assertNotEqual(runner.invoke(cli, args).exit_code, 0)
        args[-1] = str(self.root / "rendered")
        self.assertEqual(runner.invoke(cli, args).exit_code, 0)
        self.assertEqual(
            sorted(p.name for p in Path(args[-1]).iterdir()), ["page-0001.png", "page-0003.png"]
        )

    def test_mcp_schema_preview_and_render(self):
        server = MCPServer()
        tools = {item["name"]: item for item in server.list_tools()["tools"]}
        self.assertIn("render_pdf", tools)
        props = tools["parse_document"]["inputSchema"]["properties"]
        self.assertTrue({"pages", "info", "toc", "page_markers", "by_page"} <= props.keys())
        preview = server.call_tool(
            {
                "name": "parse_document",
                "arguments": {
                    "file_path": str(self.path),
                    "pages": "2",
                    "info": True,
                    "toc": True,
                },
            }
        )
        self.assertEqual(preview["structuredContent"]["toc"][0]["page"], 2)
        render = server.call_tool(
            {
                "name": "render_pdf",
                "arguments": {
                    "file_path": str(self.path),
                    "pages": "1",
                    "output": str(self.root / "mcp.png"),
                },
            }
        )
        self.assertTrue(Path(render["structuredContent"]["images"][0]["path"]).is_file())

    def test_noisy_ocr_model_is_reused_and_keeps_mcp_stdout_clean(self):
        # A fake Marker module exercises the real subprocess and native fd 1.
        fake = self.root / "marker"
        (fake / "converters").mkdir(parents=True)
        (fake / "__init__.py").write_text('print("importing marker")')
        (fake / "converters/__init__.py").touch()
        (fake / "models.py").write_text(
            """
import sys
def create_model_dict():
    print("loading", file=sys.stderr)
    return {}
"""
        )
        (fake / "converters/pdf.py").write_text(
            """
import os
from types import SimpleNamespace
import pymupdf
class PdfConverter:
    def __init__(self, artifact_dict):
        print("initializing")
    def __call__(self, path):
        os.write(1, b"native log")
        with pymupdf.open(path) as pdf:
            assert len(pdf) == 1
            return SimpleNamespace(markdown=pdf[0].get_text())
"""
        )
        calls = [
            {
                "id": n,
                "jsonrpc": "2.0",
                "method": "tools/call",
                "params": {
                    "name": "parse_document",
                    "arguments": {
                        "file_path": str(self.path),
                        "pages": str(n),
                        "by_page": True,
                        "use_heavy": True,
                        "use_cache": False,
                    },
                },
            }
            for n in (1, 3)
        ]
        result = subprocess.run(
            [sys.executable, "-m", "papyrus.mcp_server"],
            input="".join(json.dumps(call) + "\n" for call in calls),
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONPATH": str(self.root)},
        )
        messages = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(len(messages), 2)
        self.assertEqual(result.stderr.splitlines().count("loading"), 1)
        for response, (n, word) in zip(messages, [(1, "Alpha"), (3, "Charlie")]):
            result = response["result"]["structuredContent"]
            self.assertEqual(result["pages"][0]["page"], n)
            self.assertNotIn("content", result)
            self.assertIn(word, result["pages"][0]["content"])
            text = response["result"]["content"][0]["text"]
            self.assertEqual(json.loads(text), result)
            self.assertEqual(text.count(word), 1)
            self.assertEqual(result["metadata"]["parser"], "marker")

    def test_cached_extraction_reuses_paths_and_restores_deleted_image(self):
        dest = self.root / "images"

        def run():
            return parse_document(
                str(self.path),
                pages="2",
                force_fast=True,
                use_cache=True,
                image_dir=str(dest),
                extract_images_flag=True,
            )

        first = run()
        second = run()
        self.assertTrue(second["metadata"]["cache_hit"])
        self.assertEqual(first["assets"], second["assets"])
        self.assertEqual(first["content"], second["content"])
        self.assertEqual(len(list(dest.iterdir())), 1)
        image = Path(first["assets"]["images"][0]["path"])
        image.unlink()
        self.assertEqual(run()["assets"], first["assets"])
        self.assertTrue(image.is_file())
