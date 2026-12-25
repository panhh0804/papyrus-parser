<h1 align="center">
  Papyrus<br>
  <sub>A token-efficient document reader for AI agents.</sub>
</h1>

<p align="center">
  <a href="https://pypi.org/project/papyrus-parser/"><img src="https://img.shields.io/pypi/v/papyrus-parser" alt="PyPI"></a>
  <a href="https://pypi.org/project/papyrus-parser/#requires-python"><img src="https://img.shields.io/pypi/pyversions/papyrus-parser" alt="Python"></a>
  <a href="https://github.com/panhh0804/papyrus-parser/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-2563eb" alt="License: MIT"></a>
  <a href="https://skills.sh/panhh0804/papyrus-parser/papyrus"><img src="https://img.shields.io/badge/skills.sh-papyrus-2563eb" alt="Agent Skill"></a>
  <a href="https://registry.modelcontextprotocol.io/v0.1/servers/io.github.panhh0804%2Fpapyrus-parser/versions/latest"><img src="https://img.shields.io/badge/MCP_Registry-listed-2563eb" alt="MCP Registry: listed"></a>
</p>

**English** &nbsp; [简体中文](https://github.com/panhh0804/papyrus-parser/blob/main/README.zh-CN.md) &nbsp; | &nbsp; [Why Papyrus?](#why-papyrus) &nbsp; [Token benchmark](#token-benchmark) &nbsp; [Install](#installation) &nbsp; [Agents](#agent-integration) &nbsp; [Skill](#agent-skill) &nbsp; [MCP](#mcp) &nbsp; [Quick start](#quick-start) &nbsp; [Batch](#batch-processing)

Papyrus is a local document reader for the command line and AI agents. It turns PDFs, Office files and HTML into Markdown or JSON. An agent can look up a section, read a few pages and cite the passage that supports its answer.

**[92.62% fewer output tokens](#token-benchmark)** across four PDF section lookups. Bookmarks, search results and selected pages totaled **5,071 tokens** versus 68,719 for the full text.

![An agent uses Papyrus to find the Transformer training schedule on page 7 and checks the figures against a spreadsheet and a slide before answering.](https://raw.githubusercontent.com/panhh0804/papyrus-parser/main/assets/papyrus-demo.gif)

Save [*Attention Is All You Need*](https://arxiv.org/pdf/1706.03762) as `attention.pdf`. Try this prompt with [an agent that has access to Papyrus](#agent-integration).

<a name="example"></a>

> **How long did it take to train the Transformer?** Report the training steps and time for the base and big models separately. Cite the section and PDF page number.

The agent uses Papyrus to check the PDF bookmarks. They point to [section 5.2, *Hardware and Schedule*, on page 7](https://arxiv.org/pdf/1706.03762#page=7). Reading that one page is enough to verify both training times.

- The base model trained for 100,000 steps in **12 hours**.
- The big model trained for 300,000 steps in **3.5 days**.

The agent can also use Papyrus to cross-check the training figures in the paper against Excel spreadsheets and PowerPoint slides.

## Why Papyrus?

**Read less. Keep the evidence. Work across formats.**

A search for “training time” can turn up two different answers on the same page. To tell which one applies, you need the model name, the surrounding text and a way to check the original. Papyrus keeps that context available while letting you choose how much to pass to an agent.

- **Use fewer tokens for targeted questions.** Look up *Hardware and Schedule* with `--toc`, then read page 7 with `--pages 7`. This lookup returned 1,065 tokens of Markdown, down from 10,723 for all 15 pages.
- **Find evidence even without bookmarks.** Search for a section title or phrase and see a short excerpt from each matching page. In BERT, the same phrase occurs on pages 5 and 13. The excerpts show which page contains the appendix heading.
- **Give readers a citation they can check.** With `--by-page`, each passage carries its original PDF page number. Scripts can read `pages[].page` and `pages[].content` directly.
- **Check the original layout when it matters.** Render a PDF page to verify a table heading, an equation or a diagram. Use `--extract-images` to reuse an embedded image on its own.
- **Cross-check different files in one pass.** One command reads the paper, an Excel log and a PowerPoint deck. The JSON array keeps the filename with each result, so an agent can trace “84 h” back to the slide and compare it with “3.5 days” in the paper.
- **Let an agent find the right page.** The [Agent Skill](#agent-skill) teaches the lookup steps. The [local MCP server](#mcp) exposes PDF search, document parsing and page rendering to compatible clients.
- **Recover text from scans selectively.** Check for native text with `--info`. With the optional Marker backend installed, request OCR for just the pages that need it.
- **Keep a folder conversion running after an error.** [Batch processing](#batch-processing) preserves subdirectories and logs individual failures. Successful documents still get their own output files.
- **Control what leaves your machine.** Parse locally, save results with `-o` and choose which excerpts to send to a model. Reuse cached results on repeat reads or bypass the cache with `--no-cache`. A connected agent may still send tool results to its model provider.

### Token benchmark

In the demo, the bookmarks take 263 tokens and page 7 takes 802. The two commands return **1,065 tokens**, down **90.1%** from the full paper.

We ran one lookup in each of four public PDFs (91 pages). The target section titles were known. When a bookmark was missing, reading the full document brought total savings down to **44.99%**. Searching for the section title instead brought the total to **5,071 tokens**, a **92.62%** reduction. The last column counts the bookmarks, complete search results when needed and the selected page.

| Document | PDF page | Full text | Page known | Bookmarks only | Bookmarks + search |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Attention Is All You Need](https://arxiv.org/pdf/1706.03762) | 7 of 15 | 10,723 | 802 | 1,065 | 1,065 |
| [BERT](https://arxiv.org/pdf/1810.04805) | 13 of 16 | 17,383 | 995 | 17,406 | 1,119 |
| [Deep Residual Learning](https://arxiv.org/pdf/1512.03385) | 4 of 12 | 18,320 | 1,670 | 18,344 | 1,897 |
| [NIST AI RMF 1.0](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf) | 36 of 48 | 22,293 | 574 | 990 | 990 |
| Output tokens | | 68,719 | 4,041 | 37,805 | **5,071** |
| Reduction | | | 94.12% | 44.99% | **92.62%** |

All four strategies returned the same predefined evidence for each question. For the Transformer, we checked both step counts and both training times. These figures measure CLI output for these lookups.

<details>
<summary>Reproduction steps and counting script</summary>

Save the four linked PDFs as `attention.pdf`, `bert.pdf`, `resnet.pdf` and `ai-rmf.pdf`. In the Papyrus environment, install the optional counter with `python -m pip install tiktoken==0.13.0`. Save the script below as `count_tokens.py` and run `python count_tokens.py` from the PDF directory. It prints the four token columns in table order.

The reference run used Python 3.13.3 on macOS arm64. PyMuPDF, PyMuPDF4LLM and PyMuPDF Layout were all at version 1.27.2.3. PDF revisions, parser versions and platform differences can change the output. The first tokenizer run may download the encoding table.

```python
import json
import re
import subprocess

import tiktoken

enc = tiktoken.get_encoding("o200k_base")
cases = [
    ("attention.pdf", 7, "Hardware and Schedule",
     "100,000 steps or 12 hours", "300,000 steps (3.5 days)"),
    ("bert.pdf", 13, "Pre-training Procedure", "1,000,000 steps"),
    ("resnet.pdf", 4, "Implementation", "mini-batch size of 256"),
    ("ai-rmf.pdf", 36, "Manage", "respond to, recover from, and communicate"),
]

def read(pdf, *options):
    cmd = ["papyrus", "--use-fast", "--no-cache", "-f", "markdown", pdf, *options]
    return subprocess.check_output(cmd).decode("utf-8")

def count(text):
    return len(enc.encode_ordinary(text))

def find_section(pdf, title):
    cmd = ["papyrus", "search", pdf, title, "-f", "json"]
    raw = subprocess.check_output(cmd).decode("utf-8")
    hits = json.loads(raw)
    # Distinguish a numbered heading from mentions in running text.
    heading = r"\b(?:[A-Z]|\d+)(?:\.\d+)+\.?\s+" + re.escape(title) + r"\b"
    pages = [m["page"] for m in hits["matches"] if re.search(heading, m["snippet"], re.I)]
    page = pages[0] if len(pages) == 1 and not hits["truncated"] else None
    return page, count(raw)

for pdf, page, title, *phrases in cases:
    toc = read(pdf, "--toc")
    match = re.search(r"(?m)^ *- " + re.escape(title) + r" +\(p\. (\d+)\)$", toc, re.I)
    full = read(pdf)
    known = read(pdf, "--pages", str(page))
    lookup = read(pdf, "--pages", match[1]) if match else full
    found, cost = (int(match[1]), 0) if match else find_section(pdf, title)
    targeted = read(pdf, "--pages", str(found)) if found else full
    for answer in (full, known, lookup, targeted):
        text = " ".join(answer.split()).casefold()
        assert all(phrase.casefold() in text for phrase in phrases), pdf
    print(pdf, count(full), count(known), count(toc) + count(lookup),
          count(toc) + cost + count(targeted))
```

Percentages use the sum of tokens across files.

</details>

<a id="安装"></a>

## Installation

[Papyrus 0.2.1](https://github.com/panhh0804/papyrus-parser/blob/main/CHANGELOG.md) requires Python 3.10 or later. In a virtual environment your agent can access, install the CLI from [PyPI](https://pypi.org/project/papyrus-parser/) and enable the bundled Codex skill.

```bash
python -m pip install papyrus-parser==0.2.1
papyrus --version
papyrus doctor
papyrus setup codex --skill-only
```

Skip the last step if you only need the CLI. For Claude Code or Kimi, replace `codex` with `claude-code` or `kimi`. Restart your client after installing the skill.

### Install the CLI and skill together

For a dedicated environment, run the installer from the root of your checkout or unpacked source archive.

```bash
python3 install.py codex
```

On Windows, run `py install.py codex`.

The installer creates a dedicated environment in `~/.papyrus/venv`, installs the CLI and runs `papyrus doctor`. Only after that check passes does it install the skill for the selected agent. Restart your client and try the [opening prompt](#example). No manual activation or Node.js installation is required.

The installer prints the full CLI path and preserves existing commands. If your terminal cannot find `papyrus`, run `~/.papyrus/venv/bin/papyrus doctor` or use `& "$HOME\.papyrus\venv\Scripts\papyrus.exe" doctor` in PowerShell.

### Install only the CLI

The Python distribution is **`papyrus-parser`**. The command and Python module are both named `papyrus`. The [`papyrus` package on PyPI](https://pypi.org/project/papyrus/) belongs to a different project. To use your own virtual environment on macOS or Linux, run the following from the source directory.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
papyrus --version
papyrus doctor
```

On Windows, use `py -3.12 -m venv .venv` and `.\.venv\Scripts\Activate.ps1` in PowerShell to create and activate the environment. Check that `papyrus --version` prints `papyrus, version 0.2.1` in the shell that runs your agent.

`papyrus doctor --json` reports the active interpreter, parser imports and cache access. A missing optional OCR backend is a warning. To enable [Marker](https://github.com/datalab-to/marker) for scanned PDFs, run `python -m pip install "papyrus-parser[heavy]==0.2.1"` in the same environment. The first OCR request may download model weights.

## Agent integration

Agents with shell access can use the [Papyrus CLI](#cli) directly. Install the [Agent Skill](#agent-skill) to guide page selection and citations, or configure [MCP](#mcp) to expose PDF search, document parsing and page rendering as tools in your client.

### Agent Skill

The [Papyrus skill](https://github.com/panhh0804/papyrus-parser/blob/main/skills/papyrus/SKILL.md) describes tasks such as finding citations, extracting tables, reading scans and comparing documents in both English and Chinese. Agents that support automatic skill selection can match a request like this without you naming Papyrus.

> Extract quarterly revenue from this PDF financial report. Cite the PDF page for each figure and check it against the Excel spreadsheet.

If you [installed the CLI and skill together](#install-the-cli-and-skill-together), you’re ready to ask. If you already have the CLI and only need the skill, choose one of the following methods.

**Install for your user account.** Run `papyrus setup codex --skill-only`. Substitute `claude-code` or `kimi` as needed. This updates only the skill and preserves customized files. To maintain the Papyrus section of `~/AGENTS.md` separately, run `papyrus setup agents-md`.

**Install for a project with [skills.sh](https://skills.sh/panhh0804/papyrus-parser/papyrus).** This installs only the skill. First check that the agent can run `papyrus doctor`. With Node.js 22.20 or later, run these commands in the target project.

```bash
npx skills add panhh0804/papyrus-parser --list
npx skills add panhh0804/papyrus-parser --skill papyrus -a codex
```

The first command lists the public skill. To test a local checkout, replace `panhh0804/papyrus-parser` with its path, such as `../papyrus-parser`.

### MCP

For any stdio client, use `papyrus` with the argument `mcp`. With [uv](https://docs.astral.sh/uv/) installed, the equivalent command is `uvx papyrus-parser@0.2.1 mcp`. See the [MCP Registry manifest](https://github.com/panhh0804/papyrus-parser/blob/main/server.json).

Run the command for your client, then restart it. These commands update user-level settings. The client starts the local server over stdio.

```bash
papyrus setup codex --mcp
papyrus setup claude-code --mcp
papyrus setup kimi --mcp
```

The server exposes `search_pdf`, `parse_document` and `render_pdf`. See the [MCP setup guide](https://github.com/panhh0804/papyrus-parser/blob/main/MCP_SETUP.md) for configuration paths and a connection test.

A client can pass these two argument objects to `parse_document` in separate calls. Replace the example path with one the server process can read.

```json
{"file_path": "/path/to/attention.pdf", "toc": true}
```

```json
{"file_path": "/path/to/attention.pdf", "pages": "7", "by_page": true}
```

The first call returns bookmarks in `structuredContent.toc`. The second returns the page number and text in `structuredContent.pages[0]`.

If the bookmarks do not identify the page, call `search_pdf` with `{"file_path":"/path/to/bert.pdf","query":"Pre-training Procedure"}`. Use the snippets to choose a page, then read it with `parse_document`. With `by_page=true` the payload stores text only in `pages[].content`. On a tool failure, check `isError` and read the recovery hint in `content[0].text`.

### CLI

In the opening example, the agent checks the bookmarks before reading page 7. If a table looks misaligned, the agent can render the page to verify the numbers and units.

Scripts can read Markdown or JSON from stdout. Diagnostics go to stderr. Use `-o` to keep large results on disk, then pass only the relevant text to the model. `--by-page` includes both combined text and page records. Forward only the field you need.

```bash
papyrus attention.pdf --toc
papyrus attention.pdf --pages 7 --by-page -o evidence.json
papyrus render attention.pdf --pages 7 -o page7.png
```

## Quick start

Download the [paper used in the example](https://arxiv.org/pdf/1706.03762) and inspect its embedded bookmarks.

```bash
curl -fL https://arxiv.org/pdf/1706.03762 -o attention.pdf
papyrus attention.pdf --toc
```

The outline lists **Hardware and Schedule** on page 7. Read the passage in the terminal or save it as JSON with the original page number.

```bash
papyrus attention.pdf --pages 7
papyrus attention.pdf --pages 7 --by-page -o evidence.json
```

In `evidence.json`, `pages[0].page` is `7` and `metadata.pages` is `15`. Search `pages[0].content` for `12 hours` and `3.5 days` to see which training time belongs to each model.

Page numbers count from the first PDF page, including any cover. They can differ from the numbers printed in the document.

### Find a section without bookmarks

Save [BERT](https://arxiv.org/pdf/1810.04805) as `bert.pdf`. Search the text layer before converting any pages.

```bash
papyrus search bert.pdf "Pre-training Procedure"
papyrus bert.pdf --pages 13
```

Page 5 mentions the procedure. Page 13 starts **A.2 Pre-training Procedure** and gives the training step count. Search ignores case, treats the query literally and returns one snippet per matching page, up to ten pages by default. Use `--pages 10-16` to narrow the search, `--limit 3` to cap the number of pages or `-f json` for `matches[]` and `truncated`. Image-only pages need OCR.

### Extract a passage with its page number

Run this Python snippet in the directory containing `evidence.json`. It prints `attention.pdf 7` followed by the lines containing the training times.

```python
import json
from pathlib import Path

result = json.loads(Path("evidence.json").read_text(encoding="utf-8"))
page = result["pages"][0]
print(result["metadata"]["file"], page["page"])
for line in page["content"].splitlines():
    if "12 hours" in line or "3.5 days" in line:
        print(line)
```

### Cross-check multiple sources

Place your own `runs.xlsx` and `review.pptx` next to the paper, or substitute the paths to your files.

```bash
papyrus attention.pdf runs.xlsx review.pptx -f json -o sources.json
```

Read `source` and `content` from each record in `sources.json` to keep a claim with its filename. The command above reads whole documents. For a long paper, reuse `evidence.json` from the previous step and pass only the two Office files to this command.

### Common tasks

| Task | Command |
| --- | --- |
| Check whether pages have selectable text | `papyrus paper.pdf --info --pages 1-3` |
| Keep page boundaries in Markdown | `papyrus paper.pdf --pages 2,5-7 --page-markers` |
| Inspect diagrams and equations at higher resolution | `papyrus render paper.pdf --pages 4,6 --dpi 200 -o ./pages` |
| Extract original embedded images | `papyrus slides.pptx --extract-images -o slides.md` |
| Combine different documents into one JSON array | `papyrus report.pdf notes.docx data.xlsx -f json -o documents.json` |
| Request OCR for a scanned page | `papyrus scan.pdf --pages 3 --use-heavy -v` |

`--toc` reads embedded bookmarks. Some PDFs have a printed table of contents but no bookmarks. Use `papyrus search` to locate a heading in the text layer. `--info` counts native text characters on each requested PDF page. These commands skip Markdown conversion and OCR.

## Supported formats

| Input | What to expect |
| --- | --- |
| PDF | Markdown, page selection, bookmarks, text search, per-page JSON, PNG rendering, embedded images and optional OCR |
| DOCX, PPTX | Document or slide text and embedded images. Use the original file to check layout. |
| DOC | Legacy conversion depends on available tools such as macOS `textutil`, LibreOffice or `antiword`. |
| XLSX | Worksheet data as Markdown tables. Check formulas and cell formatting in the workbook. |
| HTML, Markdown, plain text | Local HTML conversion and direct UTF-8 text reading |

**Render or extract?** `render` captures a whole PDF page, including vector graphics, labels and their positions. `--extract-images` writes embedded assets from PDF, PPTX and DOCX. Repeated exports reuse identical files and preserve different images with numbered names.

## Batch processing

```bash
papyrus batch ./documents -r -o ./parsed --format json --workers 4
```

Batch mode keeps the input directory structure, skips Office lock files and writes a separate result for each document. For example, `report.pdf` and `report.docx` become `report.pdf.json` and `report.docx.json`. Failures produce individual `.log` files. Other documents continue, and the process exits with status `1` if any fail.

| `--on-conflict` | When a name is already taken |
| --- | --- |
| `rename` (default) | Preserve the source extension for collisions, then add a number if needed. |
| `skip` | Skip occupied names in sorted input order. This does not check whether the input changed. |
| `error` | Stop before workers start writing. |

Use `--executor processes` for parallel PDF conversion. PDF operations are serialized within a process. Each OCR worker can load its own model weights, so start with a small worker count.

## Configuration and troubleshooting

**Check for a cache hit.** Run the first command twice on the same file. With a writable cache, the second JSON result reports `metadata.cache_hit` as `true`. Different file contents or page selections use separate cache entries.

```bash
papyrus attention.pdf --pages 7 --by-page --cache
papyrus cache info
```

- **Cache and privacy.** Parsed text and metadata may be stored in `~/.cache/papyrus`. Use `--no-cache` for sensitive documents. Set `PAPYRUS_CACHE_DIR` only to a dedicated directory because `papyrus cache clear` removes that entire directory. Cache hits save parsing time, but repeated text still takes up model context.
- **Read-only environment.** A failed cache write does not discard the result. Use `-v` for diagnostics and `papyrus doctor` to inspect the environment.
- **Empty or garbled PDF.** Inspect `--info` and render a suspect page. Papyrus can select Marker automatically for scans. To retry after installing Marker, use `--use-heavy --no-cache -v` and check the diagnostics for a fallback to the fast parser. Use `--use-fast` to bypass Marker.
- **Defaults.** Use `papyrus config show` to inspect `~/.papyrus/config.toml`. Run `papyrus parse --help`, `papyrus search --help`, `papyrus render --help` or `papyrus batch --help` for all flags.

## Development

```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests
```

When [reporting a parsing issue](https://github.com/panhh0804/papyrus-parser/issues), include the command, Papyrus version, operating system and a small, shareable sample. Remove private paths and document contents from logs.

Papyrus is distributed under the [MIT license](https://github.com/panhh0804/papyrus-parser/blob/main/LICENSE). See [third-party notices](https://github.com/panhh0804/papyrus-parser/blob/main/THIRD_PARTY_NOTICES.md) for dependency and OCR model licenses.

<!-- mcp-name: io.github.panhh0804/papyrus-parser -->
