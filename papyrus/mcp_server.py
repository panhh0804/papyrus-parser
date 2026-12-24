"""MCP (Model Context Protocol) server for Papyrus document parser."""

import json
import sys

from . import __version__
from .errors import PapyrusError, friendly_error_message

_TOOL_ERRORS = (PapyrusError, OSError, ValueError, RuntimeError, ImportError)


class InvalidParams(ValueError):
    """The request does not identify a tool or supply an arguments object."""


def _tool_error(exc: Exception, file_path: str | None = None) -> dict:
    message = friendly_error_message(exc, file_path)
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _tool_result(payload: dict, text: str | None = None) -> dict:
    # Keep the text representation for clients without structured output.
    if text is None:
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": payload,
        "isError": False,
    }


class MCPServer:
    """Simple MCP server implementation for Papyrus."""

    def __init__(self):
        self.version = __version__

    def handle_request(self, request: dict) -> dict | None:
        """Handle MCP JSON-RPC 2.0 request."""
        request_id = request.get("id")

        try:
            method = request.get("method")
            params = request.get("params", {})

            if request_id is None and str(method).startswith("notifications/"):
                return None
            if method == "initialize":
                result = self.initialize(params)
            elif method == "tools/list":
                result = self.list_tools()
            elif method == "tools/call":
                result = self.call_tool(params)
            else:
                response = {
                    "jsonrpc": "2.0",
                    "error": {
                        "code": -32601,
                        "message": f"Method not found: {method}",
                    },
                }
                if request_id is not None:
                    response["id"] = request_id
                return response

            response = {
                "jsonrpc": "2.0",
                "result": result,
            }
            if request_id is not None:
                response["id"] = request_id
            return response

        except Exception as e:  # noqa: BLE001 - preserve the RPC id on unexpected server failures
            response = {
                "jsonrpc": "2.0",
                "error": {
                    "code": -32602 if isinstance(e, InvalidParams) else -32603,
                    "message": str(e),
                },
            }
            if request_id is not None:
                response["id"] = request_id
            return response

    def initialize(self, params: dict) -> dict:
        """Handle initialization."""
        return {
            "protocolVersion": "2024-11-05",
            "capabilities": {
                "tools": {
                    "listChanged": False,
                },
            },
            "serverInfo": {
                "name": "papyrus",
                "version": self.version,
            },
        }

    def list_tools(self) -> dict:
        """List available tools."""
        return {
            "tools": [
                {
                    "name": "parse_document",
                    "description": "Parse and extract content from various document formats (PDF, PPTX, DOCX, XLSX, HTML, Markdown, plain text)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "file_path": {
                                "type": "string",
                                "description": "Path to the document file to parse",
                            },
                            "format": {
                                "type": "string",
                                "enum": ["markdown", "json"],
                                "description": "Output format (default: markdown)",
                                "default": "markdown",
                            },
                            "use_heavy": {
                                "type": "boolean",
                                "description": "Use heavy path with OCR for scanned documents (slower but better for complex/scanned PDFs)",
                                "default": False,
                            },
                            "use_fast": {
                                "type": "boolean",
                                "description": "Force fast path without OCR (faster but may fail on scanned documents)",
                                "default": False,
                            },
                            "use_cache": {
                                "type": "boolean",
                                "description": "Use Papyrus content-addressed parse cache",
                            },
                            "pages": {
                                "type": "string",
                                "description": "PDF pages starting at 1, for example 1,3-5",
                            },
                            "by_page": {
                                "type": "boolean",
                                "description": "Return pages[].page and pages[].content without a second copy of the text",
                            },
                            "page_markers": {
                                "type": "boolean",
                                "description": "Mark PDF page breaks",
                            },
                            "info": {
                                "type": "boolean",
                                "description": "Preview metadata and character counts",
                            },
                            "toc": {
                                "type": "boolean",
                                "description": "Preview embedded PDF bookmarks",
                            },
                            "extract_images": {
                                "type": "boolean",
                                "description": "Extract embedded PDF/PPTX/DOCX images to disk and include asset metadata",
                                "default": False,
                            },
                            "image_dir": {
                                "type": "string",
                                "description": "Directory for extracted images when extract_images is true",
                            },
                        },
                        "required": ["file_path"],
                    },
                },
                {
                    "name": "search_pdf",
                    "description": "Find a literal phrase in PDF text without OCR or Markdown. Returns one snippet per matching page. Read selected pages with parse_document to verify.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "file_path": {"type": "string"},
                            "query": {
                                "type": "string",
                                "description": "Case-insensitive text to find",
                            },
                            "pages": {"type": "string", "description": "PDF pages, e.g. 1,3-5"},
                            "limit": {"type": "integer", "minimum": 1, "default": 10},
                        },
                        "required": ["file_path", "query"],
                    },
                },
                {
                    "name": "render_pdf",
                    "description": "Render PDF pages to a new local PNG file or directory",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "file_path": {"type": "string"},
                            "pages": {"type": "string", "description": "PDF pages, e.g. 1,3-5"},
                            "output": {"type": "string", "description": "A PNG path or directory"},
                            "dpi": {
                                "type": "integer",
                                "minimum": 36,
                                "maximum": 600,
                                "default": 150,
                            },
                        },
                        "required": ["file_path", "pages", "output"],
                    },
                },
            ]
        }

    def call_tool(self, params: dict) -> dict:
        """Call a tool."""
        if not isinstance(params, dict) or not isinstance(params.get("name"), str):
            raise InvalidParams("tools/call requires a tool name")
        name = params["name"]
        args = params.get("arguments", {})
        if not isinstance(args, dict):
            raise InvalidParams("arguments must be an object")
        tool = next((t for t in self.list_tools()["tools"] if t["name"] == name), None)
        if tool is None:
            raise InvalidParams(f"Unknown tool: {name}")

        schema = tool["inputSchema"]
        for key in schema["required"]:
            if key not in args:
                raise InvalidParams(f"{key} is required")
        types = {"string": str, "integer": int, "boolean": bool}
        for key, spec in schema["properties"].items():
            if key in args and type(args[key]) is not types[spec["type"]]:
                raise InvalidParams(f"{key} has an invalid type. Expected {spec['type']}.")

        if name == "parse_document":
            return self.parse_document_tool(args)

        path = args["file_path"]
        try:
            if name == "search_pdf":
                from .search import search_pdf

                return _tool_result(
                    search_pdf(path, args["query"], args.get("pages"), args.get("limit", 10))
                )

            from .pdf_pages import render_pages

            if not args["output"]:
                raise ValueError("output is required")
            images = render_pages(path, args["pages"], args["output"], args.get("dpi", 150))
        except _TOOL_ERRORS as exc:
            return _tool_error(exc, path)
        return {
            "content": [{"type": "text", "text": image["path"]} for image in images],
            "structuredContent": {"images": images},
            "isError": False,
        }

    def parse_document_tool(self, params: dict) -> dict:
        """Parse a document using Papyrus."""
        from .cli import parse_document

        file_path = params.get("file_path")
        if not file_path:
            return _tool_error(ValueError("file_path is required"))

        output_format = params.get("format", "markdown")
        use_heavy = params.get("use_heavy", False)
        use_fast = params.get("use_fast", False)
        use_cache = params.get("use_cache")
        extract_images = params.get("extract_images", False)
        image_dir = params.get("image_dir")

        try:
            result = parse_document(
                file_path,
                output_format=output_format,
                force_heavy=use_heavy,
                force_fast=use_fast,
                use_cache=use_cache,
                extract_images_flag=extract_images,
                image_dir=image_dir,
                pages=params.get("pages"),
                by_page=params.get("by_page", False),
                page_markers=params.get("page_markers", False),
                info=params.get("info", False),
                toc=params.get("toc", False),
                verbose=False,
            )
        except _TOOL_ERRORS as exc:
            return _tool_error(exc, file_path)

        if params.get("by_page") and "pages" in result:
            # Do not mutate a shared CLI/cache result.
            result = {key: value for key, value in result.items() if key != "content"}
        return _tool_result(result, None if result["format"] == "json" else result["content"])


def run_mcp_server():
    """Run the MCP server in stdio mode."""
    server = MCPServer()

    # Read from stdin, write to stdout
    while True:
        try:
            line = input()
            if not line.strip():
                continue

            request = json.loads(line)
            response = server.handle_request(request)
            if response is not None:
                print(json.dumps(response))
                sys.stdout.flush()

        except EOFError:
            break
        except json.JSONDecodeError as e:
            error_response = {
                "jsonrpc": "2.0",
                "error": {
                    "code": -32700,
                    "message": f"Parse error: {e!s}",
                },
            }
            print(json.dumps(error_response))
            sys.stdout.flush()
        except KeyboardInterrupt:
            break
        except Exception as e:  # noqa: BLE001 - keep the stdio server alive
            error_response = {
                "jsonrpc": "2.0",
                "error": {
                    "code": -32603,
                    "message": f"Internal error: {e!s}",
                },
            }
            print(json.dumps(error_response))
            sys.stdout.flush()


if __name__ == "__main__":
    run_mcp_server()
