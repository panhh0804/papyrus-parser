---
name: papyrus
description: Read local PDF, Word (DOC/DOCX), Excel (XLSX), PowerPoint (PPTX) and HTML. Search PDFs without bookmarks, find quotes with page numbers, extract tables and images, OCR scanned PDFs, compare files or batch convert to Markdown/JSON. 搜索无书签 PDF、查论文原文和页码、核对表格与幻灯片数据、识别扫描件、提取图片或批量转换文档。Use direct text tools for Markdown, code and logs.
license: MIT
---

# Papyrus

Use `papyrus` to extract only the material needed for the task. Read Markdown,
plain text, code, logs and configuration with ordinary text tools.

## Check the environment

Use the CLI from the combined installer if present, even when the agent
does not inherit a shell PATH. On macOS/Linux it is
`~/.papyrus/venv/bin/papyrus`. In PowerShell use
`& "$HOME\.papyrus\venv\Scripts\papyrus.exe"`. Otherwise check
`command -v papyrus` (PowerShell: `Get-Command papyrus`). Use the working
executable in place of `papyrus` below. Run `papyrus doctor --json` for diagnostics.

If only the skill is installed, use an available reader for the current task.
For installation requests, run `python3 install.py codex` from the trusted
papyrus-parser checkout (Windows: `py install.py codex`). Choose `claude-code`
or `kimi` for those clients. Do not install software or change agent settings
just to read a document.

## Read and verify a PDF

- If the page is known, go straight to it. Otherwise try `papyrus report.pdf --toc`
  for embedded bookmarks. If no bookmark matches, use
  `papyrus search report.pdf "training schedule" -f json` with a distinctive
  heading or phrase. Check the snippets for the right section, then read
  the matching pages. Do not assume the first mention is the answer.
  Search skips OCR. If results are truncated, narrow `--pages` or raise `--limit`.
- Use `papyrus report.pdf --pages 2,5-7 --page-markers` for Markdown or
  `papyrus report.pdf --pages 2,5-7 --by-page -o evidence.json` for records.
  Cite the source and `pages[].page`. PDF pages start at 1 and include the
  cover. Printed page labels may differ. Read the relevant `pages[].content`
  once. CLI JSON also includes combined text. With MCP, use `search_pdf`
  and then `parse_document` with `by_page=true` for page records only.
- Use `papyrus render report.pdf --pages 3 -o page3.png` to verify table
  columns, diagrams and equations against the page layout.
- For empty or garbled scans, inspect `papyrus report.pdf --info --pages 1-3`.
  Try `--use-heavy -v` if Marker is available and check for fallback.
  The first OCR run may download weights. Use `--use-fast` to skip Marker.
- Use `--no-cache` for sensitive material. If a result loses important
  structure, verify it against the original with another suitable reader.

## Work across formats

- `papyrus report.pdf notes.docx data.xlsx --format json -o sources.json`
  produces an array with a source filename per record. Inspect any error
  records before relying on the combined output.
- `papyrus legacy.doc notes.docx --format json` can use textutil, LibreOffice
  or antiword for legacy Word documents.
- `papyrus slides.pptx --extract-images -o slides.md` saves embedded assets.
  Image extraction also works on PDF and DOCX. Render PDF pages when
  positions, labels or vector graphics matter.
- `papyrus batch ./documents -r -o ./parsed --on-conflict rename` mirrors
  the input tree. Use `skip` to keep existing results or `error` to stop on
  name conflicts. Check the exit status and individual logs for failures.
