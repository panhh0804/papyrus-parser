# Papyrus MCP Server Setup Guide

Papyrus can be used as an **MCP (Model Context Protocol) server**, allowing any MCP-compatible tool to automatically use it for document parsing.

## What is MCP?

MCP is a standardized protocol that allows AI models to interact with external tools. Benefits:
- ✅ **Single configuration** for all tools (Claude, Codex, Kimi, etc.)
- ✅ **No redundant SKILL.md files** needed
- ✅ **Automatic tool discovery** - tools find Papyrus without manual setup
- ✅ **Standardized interface** compatible with any MCP-aware tool

## Running Papyrus as MCP Server

Run `papyrus setup claude-code --mcp`, `papyrus setup codex --mcp` or `papyrus setup kimi --mcp`, then restart the selected client. It launches the configured Python interpreter and communicates with Papyrus over stdio.

Setup retains existing Papyrus entries and other services. Repair malformed settings before retrying. For manual configuration, replace `/path/to/python` with the `python` value from `papyrus doctor --json`.

## Configuring Tools to Use Papyrus MCP

### Claude Code

Merge the Papyrus entry into `mcpServers` in the [Claude Code user configuration](https://code.claude.com/docs/en/mcp#user-scope) at `~/.claude.json`.

```json
{
  "mcpServers": {
    "papyrus": {
      "command": "/path/to/python",
      "args": ["-m", "papyrus.mcp_server"]
    }
  }
}
```

Then add the MCP server info to `~/.claude/CLAUDE.md`:

````markdown
# Using Papyrus MCP Server

Prefer `parse_document` for complex documents. Read plain text and Markdown directly.

## Supported Formats
- PDF (text-based and scanned with OCR)
- PPTX (PowerPoint presentations)
- DOC / DOCX (Word documents)
- XLSX (Excel spreadsheets)
- HTML (web pages)
- Markdown
- Plain text

## Tool Parameters
- `file_path`: Path to the document (required)
- `format`: Output format - "markdown" (default) or "json"
- `use_heavy`: Boolean - force OCR for scanned documents
- `use_fast`: Boolean - skip OCR for faster parsing

- `pages` selects PDF pages, for example `"1,3-5"`. Use `by_page=true` for numbered JSON or `page_markers=true` for Markdown.
- `info=true` returns metadata and native PDF character counts. `toc=true` reads embedded bookmarks.
- `extract_images=true` saves embedded assets. Set `image_dir` for their location and `use_cache=false` to bypass caching.

Use the separate `render_pdf` tool with `file_path="report.pdf"`, `pages="3"`, `output="page3.png"` and optional `dpi=150`. Use an output directory for multiple pages.

### Search and read a PDF

Use `search_pdf` with `{"file_path":"report.pdf","query":"operating income","limit":3}`. The optional `pages` accepts the same ranges as `parse_document`. Search reads the text layer and returns `matches` with one `page` and `snippet` per matching page. If `truncated` is true, refine the query or request more pages. An empty list is a successful search. Image-only pages require a separate OCR pass.

Pass the selected pages to `parse_document` with `by_page=true`. Read `structuredContent.pages[].content` or parse the equivalent JSON in `content[0].text`. Either representation includes the page text once. The CLI keeps the combined text for existing scripts.

If a document cannot be read, the result sets `isError: true`. Read `content[0].text` before retrying. Unknown tools and malformed calls produce JSON-RPC errors.

## Examples
Parse a PDF to markdown:
```
Use the parse_document tool with file_path="homework.pdf"
```

Parse a presentation as JSON:
```
Use the parse_document tool with file_path="slides.pptx", format="json"
```

Parse a scanned document with OCR:
```
Use the parse_document tool with file_path="scanned_doc.pdf", use_heavy=true
```
````

### Codex

Add this table once in the [Codex configuration file](https://developers.openai.com/codex/mcp/) at `~/.codex/config.toml`.

```toml
[mcp_servers.papyrus]
command = "/path/to/python"
args = ["-m", "papyrus.mcp_server"]
```

### Kimi Code

Use the same JSON entry as Claude Code in [Kimi Code CLI’s MCP file](https://moonshotai.github.io/kimi-cli/en/customization/mcp.html), `~/.kimi/mcp.json`. If `~/.kimi-code/config.toml` already exists, Papyrus also maintains the legacy table using the Codex syntax.

## Testing MCP Setup

### 1. Test Server Directly

```bash
# Send a JSON-RPC request over stdio
cat << 'EOF' | python -m papyrus.mcp_server
{"jsonrpc":"2.0","method":"initialize","params":{},"id":1}
EOF
```

### 2. Test with Your Tool

- **Claude Code**: Ask it to read a PDF file, it should automatically use parse_document
- **Codex**: Same - ask it to parse a document
- **Kimi**: Same - request document parsing

### 3. Read error details

For failed parsing or rendering calls, check the JSON-RPC `error.message` for the cause and available recovery hints.

## Advanced: Custom MCP Configuration

### Environment Variables

You can pass environment variables to the MCP server:

```json
{
  "mcpServers": {
    "papyrus": {
      "command": "/path/to/python",
      "args": ["-m", "papyrus.mcp_server"],
      "env": {
        "PAPYRUS_TESSERACT_CMD": "/custom/path/to/tesseract"
      }
    }
  }
}
```

### Custom Paths

If Papyrus is installed in a non-standard location:

```json
{
  "mcpServers": {
    "papyrus": {
      "command": "/path/to/python",
      "args": ["-m", "papyrus.mcp_server"]
    }
  }
}
```

## MCP vs SKILL.md: When to Use Which?

| Feature | MCP | SKILL.md |
|---------|-----|----------|
| Configuration | Single file per tool | One file per tool |
| Standardization | MCP standard | Tool-specific |
| Auto-discovery | Yes | Manual setup |
| Best for | Long-term, cross-tool | Quick setup |

**Recommendation**: 
- Use **MCP** if you want the most standardized, maintainable setup
- Use **SKILL.md** if you want simplicity or don't need all tools to share config

## Troubleshooting

### "Command not found: python"

Make sure Python is in PATH:
```bash
which python3
# Use full path if needed: /usr/bin/python3
```

### MCP Server Not Starting

Check the MCP logs in your client and run `papyrus doctor` to verify the interpreter and dependencies.

### Tool Not Finding Papyrus

1. Verify MCP server is running: `ps aux | grep papyrus`
2. Test manually: `echo '{"jsonrpc":"2.0","method":"tools/list","id":1}' | python -m papyrus.mcp_server`
3. Check configuration file format (JSON must be valid)
4. Restart your tool after configuration changes

### "initialize" Method Failed

This usually means the Python environment is wrong. Verify:
```bash
python -c "from papyrus.cli import parse_document; print('OK')"
```

## See Also

- [Main README](README.md) - General documentation
- [Setup Guides](README.md#installation) - Platform-specific setup
- [MCP Protocol](https://modelcontextprotocol.io/) - Official MCP documentation
