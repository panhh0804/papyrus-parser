<h1 align="center">
  Papyrus<br>
  <sub>为 AI 智能体设计的低 Token 消耗文档阅读工具。</sub>
</h1>

<p align="center">
  <a href="https://pypi.org/project/papyrus-parser/"><img src="https://img.shields.io/pypi/v/papyrus-parser" alt="PyPI"></a>
  <a href="https://pypi.org/project/papyrus-parser/#requires-python"><img src="https://img.shields.io/pypi/pyversions/papyrus-parser" alt="Python"></a>
  <a href="https://github.com/panhh0804/papyrus-parser/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-2563eb" alt="License: MIT"></a>
  <a href="https://skills.sh/panhh0804/papyrus-parser/papyrus"><img src="https://img.shields.io/badge/skills.sh-papyrus-2563eb" alt="Agent Skill"></a>
  <a href="https://registry.modelcontextprotocol.io/v0.1/servers/io.github.panhh0804%2Fpapyrus-parser/versions/latest"><img src="https://img.shields.io/badge/MCP_Registry-listed-2563eb" alt="MCP Registry: listed"></a>
</p>

[English](README.md) &nbsp; **简体中文** &nbsp; | &nbsp; [为什么用 Papyrus](#什么时候值得用-papyrus) &nbsp; [Token 实测](#token-实测) &nbsp; [安装](#安装) &nbsp; [接入智能体](#接入智能体) &nbsp; [Skill](#agent-skill) &nbsp; [MCP](#mcp) &nbsp; [快速上手](#快速上手) &nbsp; [批量处理](#批量处理)

Papyrus 是面向命令行和 AI 智能体的本地文档读取工具。它把 PDF、Office 文档和 HTML 转成 Markdown 或 JSON。智能体可以先定位章节，只读相关页面，再给出附有原文和页码的回答。

**[四份 PDF 实测，输出 token 减少 92.62%](#token-实测)**。按章节查找原文时，书签、搜索结果和目标页合计 **5,071 个 token**，读取全文需要 68,719 个。

![用户输入问题后，智能体用 Papyrus 定位论文第 7 页，核对 Excel 和 PowerPoint 中的训练记录，再给出带出处的回答。](assets/papyrus-demo.zh-CN.gif)

把[《Attention Is All You Need》](https://arxiv.org/pdf/1706.03762)保存为 `attention.pdf`，然后向[接入 Papyrus 的智能体](#接入智能体)提问。

<a name="example"></a>

> **Transformer 训练了多久？** 请分别列出基础模型和大模型的训练步数与用时，并注明章节和页码。

智能体用 Papyrus 查阅论文书签，找到[第 7 页第 5.2 节 *Hardware and Schedule*](https://arxiv.org/pdf/1706.03762#page=7)。只读这一页，就能核实两种模型的训练时间。

- 基础模型训练了 100,000 步，用时 **12 小时**。
- 大模型训练了 300,000 步，用时 **3.5 天**。

智能体还可以用 Papyrus 读取 Excel 表格和 PowerPoint 幻灯片，交叉核验论文中的训练数据。

## 什么时候值得用 Papyrus

**按需阅读，保留原文依据，统一处理多种文档。**

在同一页搜索“训练时间”，可能找到两个都正确的数字。要判断哪个适用于当前问题，还得看模型名称、相邻原文和页码。Papyrus 让你保留这些依据，又能控制送给智能体的内容量。

- **只读相关页，减少上下文占用。** 用 `--toc` 找到 *Hardware and Schedule*，再用 `--pages 7` 读取第 7 页。这次查询的 Markdown 输出从全文的 10,723 个 token 降至 1,065 个。
- **没有书签也能定位原文。** 用 `search` 搜索章节名或短语，先看命中页码和上下文。BERT 的第 5 页和第 13 页都提到了预训练流程，从片段就能看出哪一页是附录正文。
- **保留页码，让引用可以复核。** `--by-page` 将 PDF 原始页码与正文配对。脚本可以直接读取 `pages[].page` 和 `pages[].content`，生成带出处的引文。
- **核对图表和公式，减少误读。** 用 `render` 查看完整 PDF 页面，确认表头、公式和图例的位置。需要单独复用内嵌图片时，用 `--extract-images` 导出。
- **一条命令交叉核对多种文档。** 论文、Excel 实验记录和 PowerPoint 幻灯片可以一次读入。JSON 中每条记录都带文件名，智能体可以追溯幻灯片中的“84 小时”，核对它与论文里的“3.5 天”是否一致。
- **让智能体自己定位证据。** [Agent Skill](#agent-skill) 提供选页和引用方法。[本地 MCP 服务](#mcp)让兼容的客户端直接搜索 PDF、解析文档和渲染页面。
- **只对需要的扫描页做文字识别。** 先用 `--info` 检查原生文字量，安装可选的 Marker 后，可以只对指定页面尝试 OCR。
- **批量处理时，单个文件失败也能继续。** [批量转换](#批量处理)保留子目录结构，按文档分别写入结果，失败的文件有独立日志。
- **在本地处理，自己决定分享哪些内容。** 用 `-o` 将结果写入本地，只把相关片段发给模型。重复读取可以复用缓存，敏感文档可用 `--no-cache` 跳过缓存。连接到云端模型的智能体仍可能把工具结果发送给服务商。

### Token 实测

演示中，书签占 263 个 token，第 7 页占 802 个。两条命令合计输出 **1,065 个 token**，比读取全文减少 **90.1%**。

我们用四份公开 PDF（共 91 页）各查一个已知章节。先查书签，找不到就读全文，合计减少 **44.99%**。找不到书签时改用章节名搜索，再读目标页，合计只需 **5,071 个 token**，减少 **92.62%**。最后一列计入了书签、必要时的全部搜索结果和目标页正文。

| 文档 | 目标页 / 总页数 | 全文 | 已知页码 | 书签定位 | 书签 + 搜索 |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Attention Is All You Need](https://arxiv.org/pdf/1706.03762) | 7 / 15 | 10,723 | 802 | 1,065 | 1,065 |
| [BERT](https://arxiv.org/pdf/1810.04805) | 13 / 16 | 17,383 | 995 | 17,406 | 1,119 |
| [Deep Residual Learning](https://arxiv.org/pdf/1512.03385) | 4 / 12 | 18,320 | 1,670 | 18,344 | 1,897 |
| [NIST AI RMF 1.0](https://nvlpubs.nist.gov/nistpubs/ai/NIST.AI.100-1.pdf) | 36 / 48 | 22,293 | 574 | 990 | 990 |
| 输出 token 合计 | | 68,719 | 4,041 | 37,805 | **5,071** |
| 相对全文减少 | | | 94.12% | 44.99% | **92.62%** |

对每个问题，四种方式都找到了预先指定的原文。以 Transformer 为例，脚本同时核对两种模型的训练步数和用时。表中数字仅衡量这四次查询的命令行输出。

<details>
<summary>复现步骤和计数脚本</summary>

将表格中的四份 PDF 依次保存为 `attention.pdf`、`bert.pdf`、`resnet.pdf` 和 `ai-rmf.pdf`。在 Papyrus 环境中执行 `python -m pip install tiktoken==0.13.0` 安装计数工具。把下面的脚本保存为 `count_tokens.py`，在 PDF 所在目录执行 `python count_tokens.py`。输出的四列数字与上表顺序一致。

测试环境为 macOS arm64 和 Python 3.13.3。PyMuPDF、PyMuPDF4LLM 和 PyMuPDF Layout 的版本均为 1.27.2.3。PDF 修订、解析器版本和平台差异都可能改变结果。首次运行计数工具时可能需要下载编码表。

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

表中的降幅按四份文档的 token 总量计算。

</details>

## 安装

[Papyrus 0.2.1](CHANGELOG.md) 需要 Python 3.10 或更高版本。在智能体可以访问的虚拟环境中，从 [PyPI](https://pypi.org/project/papyrus-parser/) 安装 CLI，再启用随包提供的 Codex Skill。

```bash
python -m pip install papyrus-parser==0.2.1
papyrus --version
papyrus doctor
papyrus setup codex --skill-only
```

只需 CLI 时可跳过最后一步。使用 Claude Code 或 Kimi 时，将 `codex` 换成 `claude-code` 或 `kimi`。安装 Skill 后重启客户端。

### 一条命令安装 CLI 和 Skill

如果希望单独创建运行环境，请在仓库根目录或解压后的源码目录运行安装器。

```bash
python3 install.py codex
```

Windows 用 `py install.py codex`。

安装器在 `~/.papyrus/venv` 中安装 CLI，运行 `papyrus doctor`，通过后才为所选智能体安装 Skill。重启客户端即可尝试[上面的提问](#example)。无需激活虚拟环境，也无需安装 Node.js。

安装器会打印 CLI 的完整路径，并保留已有的同名命令。若终端找不到 `papyrus`，可直接运行 `~/.papyrus/venv/bin/papyrus doctor`。在 PowerShell 中使用 `& "$HOME\.papyrus\venv\Scripts\papyrus.exe" doctor`。

### 仅安装 CLI

Python 分发包名为 **`papyrus-parser`**，命令和模块名为 `papyrus`。[PyPI 上的 `papyrus`](https://pypi.org/project/papyrus/) 属于另一个项目。在 macOS 或 Linux 上，可以从源码安装到自己的虚拟环境。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
papyrus --version
papyrus doctor
```

Windows 用户可以在 PowerShell 中用 `py -3.12 -m venv .venv` 创建环境，再用 `.\.venv\Scripts\Activate.ps1` 激活。运行 `papyrus --version` 应显示 `papyrus, version 0.2.1`。从运行智能体的终端也应能找到这条命令。

运行 `papyrus doctor --json` 可以查看当前 Python 解释器、解析依赖和缓存权限。缺少可选的 OCR 后端时，自检会显示警告。需要处理扫描件时，可以在同一环境执行 `python -m pip install "papyrus-parser[heavy]==0.2.1"` 安装 [Marker](https://github.com/datalab-to/marker)。首次使用 OCR 时可能需要下载模型权重。

## 接入智能体

智能体能运行终端命令时，可以直接调用 [Papyrus 命令行](#命令行)。安装 [Agent Skill](#agent-skill) 可以教它如何选页和引用原文。若希望客户端直接搜索 PDF、解析文档和渲染页面，可以配置 [MCP](#mcp)。

### Agent Skill

[Papyrus Skill](skills/papyrus/SKILL.md) 用中英文描述了查找原文、提取表格、识别扫描件和跨文档核验等任务。支持自动选择 Skill 的智能体可以根据任务描述匹配 Papyrus，无需在提问中点名工具。

> 请从这份 PDF 财报中提取各季度的营收，标明原文页码，再和 Excel 表格里的数字逐项核对。

如果已经[一起安装了 CLI 和 Skill](#一条命令安装-cli-和-skill)，可以直接提问。以下两种方式适用于已有 CLI、只需添加 Skill 的用户。

**安装到用户目录。** 运行 `papyrus setup codex --skill-only`，或把 `codex` 换成 `claude-code` 或 `kimi`。这条命令只更新 Skill，保留已有的自定义内容。如需单独配置 `~/AGENTS.md` 中的 Papyrus 规则，运行 `papyrus setup agents-md`。

**通过 [skills.sh](https://skills.sh/panhh0804/papyrus-parser/papyrus) 安装到项目。** 此方式只安装 Skill。先确认智能体可以运行 `papyrus doctor`，再使用 Node.js 22.20 或更高版本，在目标项目中执行以下命令。

```bash
npx skills add panhh0804/papyrus-parser --list
npx skills add panhh0804/papyrus-parser --skill papyrus -a codex
```

第一条命令列出公开仓库中的 Skill。要测试本地版本，可以将 `panhh0804/papyrus-parser` 换成源码路径，例如 `../papyrus-parser`。

### MCP

支持 stdio 的客户端可用 `papyrus mcp` 启动服务。已安装 [uv](https://docs.astral.sh/uv/) 时，也可用 `uvx papyrus-parser@0.2.1 mcp`。详见 [MCP Registry 配置](server.json)。

根据使用的客户端选择一条命令。命令会更新用户级配置。客户端重启后会启动本地服务，并通过标准输入输出与它通信。

```bash
papyrus setup codex --mcp
papyrus setup claude-code --mcp
papyrus setup kimi --mcp
```

服务提供 `search_pdf`、`parse_document` 和 `render_pdf` 三个工具。配置文件位置和连接测试见 [MCP 中文设置指南](MCP_SETUP_CN.md)。

客户端可以依次把下面两组参数传给 `parse_document`。请将示例路径换成服务进程可读取的实际路径。

```json
{"file_path": "/path/to/attention.pdf", "toc": true}
```

```json
{"file_path": "/path/to/attention.pdf", "pages": "7", "by_page": true}
```

第一次调用在 `structuredContent.toc` 中返回书签。第二次调用在 `structuredContent.pages[0]` 中返回原始页码和正文。

书签无法定位时，可用 `{"file_path":"/path/to/bert.pdf","query":"Pre-training Procedure"}` 调用 `search_pdf`。根据片段选页后，用 `parse_document` 读取原文。设置 `by_page=true` 后，返回数据中的正文只保留在 `pages[].content`。若 `isError` 为 `true`，请查看 `content[0].text` 中的错误信息和处理建议。

### 命令行

在开头的示例中，智能体先查书签，再读取第 7 页。遇到表格错位时，可以渲染原页核对数字和单位。

Markdown 或 JSON 写入标准输出，诊断信息写入标准错误。使用 `-o` 将大文件留在磁盘上，只把相关片段送入模型。`--by-page` 会同时返回合并正文和按页记录，传给模型时只需选取其中一份。

```bash
papyrus attention.pdf --toc
papyrus attention.pdf --pages 7 --by-page -o evidence.json
papyrus render attention.pdf --pages 7 -o page7.png
```

## 快速上手

先下载[示例论文](https://arxiv.org/pdf/1706.03762)，查看 PDF 内嵌书签。

```bash
curl -fL https://arxiv.org/pdf/1706.03762 -o attention.pdf
papyrus attention.pdf --toc
```

目录中的 **Hardware and Schedule** 指向第 7 页。可以在终端阅读该页，也可以将正文和原始页码一起保存为 JSON，方便后续核对引用。

```bash
papyrus attention.pdf --pages 7
papyrus attention.pdf --pages 7 --by-page -o evidence.json
```

打开 `evidence.json`，`pages[0].page` 为 `7`，`metadata.pages` 为原文总页数 `15`。在 `pages[0].content` 中搜索 `12 hours` 和 `3.5 days`，就能看到两种模型各自的训练时间。

页码从 PDF 的第一页开始计数，封面也算一页。如果文档有前言或罗马数字页码，PDF 页码可能与印刷页码不同。

### 没有书签时，先搜索再选页

把 [BERT 论文](https://arxiv.org/pdf/1810.04805) 保存为 `bert.pdf`。先在 PDF 文字层中搜索章节标题，再读取目标页。

```bash
papyrus search bert.pdf "Pre-training Procedure"
papyrus bert.pdf --pages 13
```

第 5 页只是提到了预训练流程，第 13 页才是 **A.2 Pre-training Procedure**，可以在这里核实训练步数。搜索按字面匹配，忽略大小写，每页返回一段上下文，默认最多返回 10 页。可用 `--pages 10-16` 缩小范围，用 `--limit 3` 限制返回页数，或用 `-f json` 获取 `matches[]` 和 `truncated`。纯图片扫描页需要 OCR。

### 从 JSON 提取带页码的原文

在保存了 `evidence.json` 的目录中运行这段 Python 代码。它会打印 `attention.pdf 7`，再打印包含训练时长的原文。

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

### 核对多份材料

把自己的 `runs.xlsx` 和 `review.pptx` 放在论文旁边，或把下面的文件名换成实际路径。

```bash
papyrus attention.pdf runs.xlsx review.pptx -f json -o sources.json
```

读取 `sources.json` 中每条记录的 `source` 和 `content`，把结论和文件名放在一起。多文件命令会读取传入的整份文档。如果论文很长，可以复用上一步的 `evidence.json`，只把两个 Office 文件传给这条命令，避免再次读取全文。

### 常用操作

| 任务 | 命令 |
| --- | --- |
| 检查前几页能提取多少原生文字 | `papyrus paper.pdf --info --pages 1-3` |
| 读取多个页段，在 Markdown 中标出分页位置 | `papyrus paper.pdf --pages 2,5-7 --page-markers` |
| 放大查看第 4、6 页的图表和公式 | `papyrus render paper.pdf --pages 4,6 --dpi 200 -o ./pages` |
| 导出幻灯片中的原始图片 | `papyrus slides.pptx --extract-images -o slides.md` |
| 将多种格式的文档合并为一个 JSON 数组 | `papyrus report.pdf notes.docx data.xlsx -f json -o documents.json` |
| 对扫描件的第 3 页尝试 OCR | `papyrus scan.pdf --pages 3 --use-heavy -v` |

`--toc` 读取的是内嵌书签。有些 PDF 印有目录，却没有书签。这时可以用 `papyrus search` 在文字层中搜索标题。`--info` 会统计指定页的原生文本字符数。这些命令都会跳过 Markdown 转换和 OCR。

## 支持的格式

| 输入 | 能获取的内容与限制 |
| --- | --- |
| PDF | Markdown、选页、书签、文字搜索、按页 JSON、整页 PNG、内嵌图片和可选 OCR |
| DOCX、PPTX | 正文或幻灯片文字、内嵌图片。核对排版时仍需查看原文件。 |
| DOC | 旧版 Word 文件的转换效果取决于本机可用的 `textutil`、LibreOffice 或 `antiword` 等工具。 |
| XLSX | 工作表数据转换为 Markdown 表格。需要核对公式和单元格格式时，请查看原工作簿。 |
| HTML、Markdown、纯文本 | 转换本地 HTML，直接读取 UTF-8 文本 |

**整页渲染和提取图片怎么选？** 如果要看图例、箭头、公式及它们在页面上的位置，用 `render` 把 PDF 整页转成 PNG。如果要复用文档中嵌入的图片，用 `--extract-images` 从 PDF、PPTX 或 DOCX 导出。重复导出到同一目录时，内容相同的图片会复用原文件，同名但内容不同的图片会追加编号。

## 批量处理

```bash
papyrus batch ./documents -r -o ./parsed --format json --workers 4
```

批量处理会保留子目录结构，跳过 Office 临时锁文件，为每份文档分别保存结果。例如，同一目录中的 `report.pdf` 和 `report.docx` 会生成 `report.pdf.json` 和 `report.docx.json`。单个文件失败时，Papyrus 会记录独立的 `.log`，继续处理其余文件，并在结束时返回退出码 `1`。

| `--on-conflict` | 遇到同名文件时的行为 |
| --- | --- |
| `rename`，默认 | 保留原始扩展名区分同名文件，仍有冲突时追加编号。 |
| `skip` | 按输入文件排序跳过已占用的名称。不会判断原文档是否已更新。 |
| `error` | 在并发任务开始写入前终止。 |

需要并行处理多份 PDF 时，可以加 `--executor processes`。同一进程内的 PDF 操作会串行执行。多个 OCR 进程可能分别加载模型权重，建议从较小的并发数开始。

## 配置与排查

**确认缓存是否生效。** 对同一文件用相同选项重复执行第一条命令。缓存可用时，第二次返回的 JSON 中 `metadata.cache_hit` 为 `true`。文件内容或选页变化后会使用不同的缓存条目。

```bash
papyrus attention.pdf --pages 7 --by-page --cache
papyrus cache info
```

- **缓存与隐私。** 解析后的正文和元数据可能保存在 `~/.cache/papyrus`。敏感文档可加 `--no-cache`。如需更改位置，请将 `PAPYRUS_CACHE_DIR` 指向专用目录，因为 `papyrus cache clear` 会删除整个缓存目录。缓存命中能节省解析时间，同一段文字再次传给模型仍然占用上下文。
- **只读环境。** 缓存写入失败时仍会返回解析结果。加 `-v` 查看诊断信息，用 `papyrus doctor` 检查运行环境。
- **PDF 输出为空或乱码。** 先用 `--info` 查看页内字符数，再渲染可疑页面。Papyrus 会根据扫描件特征自动选择解析方式。刚安装 Marker 后，可加 `--use-heavy --no-cache -v` 重试，查看诊断信息，确认是否回退到了快速解析器。如需跳过 Marker，可加 `--use-fast`。
- **默认设置。** 用 `papyrus config show` 查看 `~/.papyrus/config.toml` 生效的选项。完整参数见 `papyrus parse --help`、`papyrus search --help`、`papyrus render --help` 和 `papyrus batch --help`。

## 参与开发

```bash
python -m pip install -e ".[dev]"
python -m unittest discover -s tests
```

[提交解析问题](https://github.com/panhh0804/papyrus-parser/issues)时，请附上复现命令、Papyrus 版本、操作系统和可公开的最小样例。分享日志前，请移除私人路径和敏感文档内容。

Papyrus 使用 [MIT 许可证](LICENSE)。依赖库和 OCR 模型权重的许可条款见[第三方声明](THIRD_PARTY_NOTICES.md)。
