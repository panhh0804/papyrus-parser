import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from papyrus.mcp_server import MCPServer


class MCPServerTests(unittest.TestCase):
    def test_tools_call_returns_mcp_content_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.md"
            path.write_text("# Hello", encoding="utf-8")

            response = MCPServer().handle_request(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "parse_document",
                        "arguments": {"file_path": str(path)},
                    },
                }
            )

        self.assertEqual(response["id"], 1)
        result = response["result"]
        self.assertFalse(result["isError"])
        self.assertEqual(result["content"][0]["type"], "text")
        self.assertIn("# Hello", result["content"][0]["text"])
        self.assertEqual(result["structuredContent"]["format"], "markdown")

    def test_unexpected_server_failure_preserves_protocol_error(self):
        request = {
            "id": 54,
            "method": "tools/call",
            "params": {"name": "parse_document", "arguments": {"file_path": "report.pdf"}},
        }
        with patch("papyrus.cli.parse_document", side_effect=AssertionError("server bug")):
            response = MCPServer().handle_request(request)
        self.assertEqual(response["id"], 54)
        self.assertEqual(response["error"]["code"], -32603)

    def test_initialized_notification_has_no_response(self):
        response = MCPServer().handle_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )

        self.assertIsNone(response)

    def test_tool_schema_exposes_cache_flag(self):
        response = MCPServer().handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})

        properties = response["result"]["tools"][0]["inputSchema"]["properties"]
        self.assertIn("use_cache", properties)
        self.assertIn("extract_images", properties)
        self.assertIn("image_dir", properties)

    def test_parse_and_render_errors_keep_hints_and_request_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "blank.pdf"
            doc.touch()
            for name in ("parse_document", "render_pdf", "search_pdf"):
                args = {"file_path": str(doc)}
                if name == "search_pdf":
                    args.update(query="alpha")
                if name == "render_pdf":
                    args.update(pages="1", output=str(Path(tmp) / "out.png"))
                response = MCPServer().handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 42,
                        "method": "tools/call",
                        "params": {"name": name, "arguments": args},
                    }
                )
                self.assertEqual(response["id"], 42)
                self.assertNotIn("error", response)
                self.assertTrue(response["result"]["isError"])
                message = response["result"]["content"][0]["text"]
                self.assertIn("Suggestion: Re-download", message)
                self.assertEqual(message.count(str(doc)), 1)

    def test_empty_output_retains_ocr_recovery_suggestion(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = Path(tmp) / "empty.txt"
            doc.write_text("   ")
            result = MCPServer().parse_document_tool({"file_path": str(doc)})
            self.assertTrue(result["isError"])
            self.assertRegex(result["content"][0]["text"], "Suggestion: .*--use-heavy")

    def test_protocol_errors_and_tool_failures_are_distinct(self):
        server = MCPServer()

        def call(params):
            return server.handle_request({"id": 7, "method": "tools/call", "params": params})

        for params in [
            None,
            {},
            {"name": "unknown"},
            {"name": "parse_document", "arguments": []},
            {"name": "search_pdf", "arguments": {"query": "term"}},
            {"name": "render_pdf", "arguments": {"file_path": "p", "pages": "1", "output": False}},
        ]:
            with self.subTest(params=params):
                response = call(params)
                self.assertEqual(response["id"], 7)
                self.assertEqual(response["error"]["code"], -32602)
        with tempfile.TemporaryDirectory() as tmp:
            args = {"file_path": str(Path(tmp) / "missing.pdf")}
            response = call({"name": "parse_document", "arguments": args})
            self.assertTrue(response["result"]["isError"])
            self.assertIn("Check the path", response["result"]["content"][0]["text"])
        self.assertIn("tools", server.handle_request({"id": 8, "method": "tools/list"})["result"])


if __name__ == "__main__":
    unittest.main()
