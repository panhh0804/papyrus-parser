# Papyrus MCP 服务器设置指南

Papyrus 可以作为 **MCP (Model Context Protocol) 服务器**运行，允许任何支持 MCP 的工具自动使用它进行文档解析。

## 什么是 MCP？

MCP 是一个标准化的协议，允许 AI 模型与外部工具交互。优势：
- ✅ **单一配置** - 所有工具共享一个配置（Claude、Codex、Kimi 等）
- ✅ **无需重复 SKILL.md 文件**
- ✅ **自动工具发现** - 工具无需手动设置即可找到 Papyrus
- ✅ **标准化接口** - 兼容任何支持 MCP 的工具

## 运行 Papyrus 作为 MCP 服务器

运行 `papyrus setup claude-code --mcp`、`papyrus setup codex --mcp` 或 `papyrus setup kimi --mcp` 后，重启相应客户端。客户端会自动启动配置中的 Python 解释器，并通过标准输入输出与 Papyrus 通信。

安装程序保留已有的 Papyrus 配置和其他服务。如果文件格式有误，先修复配置再重试。手动配置时，把下文的 `/path/to/python` 换成 `papyrus doctor --json` 中的 `python` 路径。

## 配置工具使用 Papyrus MCP

### Claude Code

将 Papyrus 合并到 [Claude Code 用户配置](https://code.claude.com/docs/en/mcp#user-scope) `~/.claude.json` 的 `mcpServers` 中。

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

然后在 `~/.claude/CLAUDE.md` 添加 MCP 服务器信息：

````markdown
# 使用 Papyrus MCP 服务器

复杂文档优先使用 `parse_document`，普通文本和 Markdown 可直接读取。

## 支持的格式
- PDF（文字版和扫描版含 OCR）
- PPTX（PowerPoint 演示文稿）
- DOC / DOCX（Word 文档）
- XLSX（Excel 电子表格）
- HTML（网页）
- Markdown
- 纯文本

## 工具参数
- `file_path`: 文档路径（必需）
- `format`: 输出格式 - "markdown"（默认）或 "json"
- `use_heavy`: 布尔值 - 强制对扫描件使用 OCR
- `use_fast`: 布尔值 - 跳过 OCR 以提高速度

- `pages="1,3-5"` 指定 PDF 页码。用 `by_page=true` 获取带原始页码的 JSON，或用 `page_markers=true` 在正文内标页。
- `info=true` 读取元信息和 PDF 原生字符数，`toc=true` 读取内嵌书签。
- `extract_images=true` 提取内嵌图片，`image_dir` 指定目录，`use_cache=false` 跳过缓存。

整页渲染可调用独立工具 `render_pdf`，传入 `file_path="report.pdf"`、`pages="3"`、`output="page3.png"`，按需指定 `dpi=150`。多页需指定输出目录。

### 搜索并读取 PDF

用 `{"file_path":"report.pdf","query":"营业收入","limit":3}` 调用 `search_pdf`。可选参数 `pages` 与 `parse_document` 使用相同的页码范围。搜索只读取 PDF 文字层，`matches` 中每个命中页返回一条记录，包含页码 `page` 和上下文 `snippet`。若 `truncated` 为 `true`，可缩小搜索范围或提高返回上限。没有命中时正常返回空列表。纯图片扫描页需另外运行 OCR。

用 `parse_document` 读取所选页，设置 `by_page=true`。可以读取 `structuredContent.pages[].content`，也可以解析 `content[0].text` 中的等价 JSON。两种表示各自只保留一份正文。命令行仍保留合并正文，方便已有脚本使用。

文档无法读取时，结果包含 `isError: true`。重试前请查看 `content[0].text` 中的错误信息。工具名称未知或请求格式错误时，服务会返回 JSON-RPC 错误。

## 示例
解析 PDF 为 markdown：
```
使用 parse_document 工具，参数 file_path="homework.pdf"
```

解析演示文稿为 JSON：
```
使用 parse_document 工具，参数 file_path="slides.pptx", format="json"
```

用 OCR 解析扫描件：
```
使用 parse_document 工具，参数 file_path="scanned_doc.pdf", use_heavy=true
```
````

### Codex

在 [Codex 配置文件](https://developers.openai.com/codex/mcp/) `~/.codex/config.toml` 中只添加一次以下子表。

```toml
[mcp_servers.papyrus]
command = "/path/to/python"
args = ["-m", "papyrus.mcp_server"]
```

### Kimi Code

按照 [Kimi Code CLI 文档](https://moonshotai.github.io/kimi-cli/en/customization/mcp.html)，将上方 Claude 示例中的 `mcpServers.papyrus` 合并到 `~/.kimi/mcp.json`。如果之前已存在 `~/.kimi-code/config.toml`，Papyrus 也会按 Codex 示例维护旧子表。

## 测试 MCP 设置

### 1. 直接测试服务器

```bash
# 通过 stdio 发送 JSON-RPC 请求
cat << 'EOF' | python -m papyrus.mcp_server
{"jsonrpc":"2.0","method":"initialize","params":{},"id":1}
EOF
```

### 2. 用你的工具测试

- **Claude Code**：请求它读一个 PDF 文件，它应该自动使用 parse_document
- **Codex**：同样 - 请求解析文档
- **Kimi**：同样 - 请求文档解析

### 3. 查看报错

调用解析或渲染工具失败时，可在 JSON-RPC 返回的 `error.message` 查看原因和可用的操作建议。

## 高级：自定义 MCP 配置

### 环境变量

你可以向 MCP 服务器传递环境变量：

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

### 自定义路径

如果 Papyrus 安装在非标准位置：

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

## MCP vs SKILL.md：何时使用哪个？

| 功能 | MCP | SKILL.md |
|------|-----|----------|
| 配置 | 每个工具一个文件 | 每个工具一个文件 |
| 标准化 | MCP 标准 | 工具特定 |
| 自动发现 | 是 | 否 |
| 最适合 | 长期维护、多工具 | 快速设置 |

**建议**：
- 使用 **MCP** 如果你想要最标准化、易维护的设置
- 使用 **SKILL.md** 如果你想要简单或不需要所有工具共享配置

## 故障排除

### "找不到命令：python"

确保 Python 在 PATH 中：
```bash
which python3
# 如果需要，使用完整路径：/usr/bin/python3
```

### MCP 服务器无法启动

查看客户端的 MCP 日志，并通过 `papyrus doctor` 检查解释器和依赖。

### 工具无法找到 Papyrus

1. 验证 MCP 服务器正在运行：`ps aux | grep papyrus`
2. 手动测试：`echo '{"jsonrpc":"2.0","method":"tools/list","id":1}' | python -m papyrus.mcp_server`
3. 检查配置文件格式（JSON 必须有效）
4. 配置更改后重启工具

### "initialize" 方法失败

这通常意味着 Python 环境有问题。验证：
```bash
python -c "from papyrus.cli import parse_document; print('OK')"
```

## 参考

- [中文 README](README.zh-CN.md) - 通用文档
- [安装指南](README.zh-CN.md#安装) - 平台特定设置
- [MCP 协议](https://modelcontextprotocol.io/) - 官方 MCP 文档
