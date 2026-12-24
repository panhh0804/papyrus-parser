"""MCP (Model Context Protocol) server for Papyrus document parser."""

import json
import sys
from typing import Optional

from . import __version__
from .errors import friendly_error_message


class MCPServer:
    """Simple MCP server implementation for Papyrus."""

    def __init__(self):
        self.version = __version__

    def handle_request(self, request: dict) -> Optional[dict]:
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

        except Exception as e:
            response = {
                "jsonrpc": "2.0",
                "error": {
                    "code": -32603,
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
                                "description": "Return JSON with PDF page numbers",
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
        tool_name = params.get("name")
        tool_params = params.get("arguments", {})

        if tool_name == "render_pdf":
            from .pdf_pages import render_pages

            for key in ("file_path", "pages", "output"):
                if not tool_params.get(key):
                    raise ValueError(f"{key} is required")
            try:
                images = render_pages(
                    tool_params["file_path"],
                    tool_params["pages"],
                    tool_params["output"],
                    tool_params.get("dpi", 150),
                )
            except Exception as exc:
                raise ValueError(friendly_error_message(exc, tool_params["file_path"])) from exc
            return {
                "content": [{"type": "text", "text": image["path"]} for image in images],
                "structuredContent": {"images": images},
                "isError": False,
            }
        if tool_name == "parse_document":
            return self.parse_document_tool(tool_params)
        else:
            raise ValueError(f"Unknown tool: {tool_name}")

    def parse_document_tool(self, params: dict) -> dict:
        """Parse a document using Papyrus."""
        from .cli import parse_document

        file_path = params.get("file_path")
        if not file_path:
            raise ValueError("file_path is required")

        output_format = params.get("format", "markdown")
        use_heavy = params.get("use_heavy", False)
        use_fast = params.get("use_fast", False)
        use_cache = params.get("use_cache")
        extract_images = params.get("extract_images", False)
        image_dir = params.get("image_dir")

        try:
            # Call the actual parsing function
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

            text = (
                json.dumps(result, ensure_ascii=False, indent=2)
                if result["format"] == "json"
                else result.get("content", "")
            )
            return {
                "content": [
                    {
                        "type": "text",
                        "text": text,
                    }
                ],
                "structuredContent": result,
                "isError": False,
            }
        except Exception as exc:
            raise ValueError(friendly_error_message(exc, file_path)) from exc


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
                    "message": f"Parse error: {str(e)}",
                },
            }
            print(json.dumps(error_response))
            sys.stdout.flush()
        except KeyboardInterrupt:
            break
        except Exception as e:
            error_response = {
                "jsonrpc": "2.0",
                "error": {
                    "code": -32603,
                    "message": f"Internal error: {str(e)}",
                },
            }
            print(json.dumps(error_response))
            sys.stdout.flush()


if __name__ == "__main__":
    run_mcp_server()
