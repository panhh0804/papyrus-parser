# Changelog

## 0.2.0 (unreleased)

### Installation and agent skills

- Run `python3 install.py codex` from the source tree to install the CLI and skill together. The installer checks the CLI before setting up Codex, Claude Code or Kimi. Existing CLI users can run `papyrus setup codex --skill-only` without changing their agent policy.
- The skill describes common document tasks in English and Chinese and locates the dedicated CLI even if the agent has a limited PATH. Python 3.13 and later use NumPy 2.1 or newer.
- The Python distribution is now `papyrus-parser`. The executable, import name and MCP server name remain `papyrus`. Use a fresh virtual environment to avoid collisions with the old distribution.
- The [public skill](skills/papyrus/SKILL.md) works with the skills CLI. Papyrus bundles the same file in the Python distribution for `papyrus setup`. Setup preserves matching copies installed by other tools and reports customized files without replacing them.
- `papyrus doctor` checks parser imports and cache access. Agent setup preserves unrelated settings and user instructions outside the Papyrus block.

### Document processing

- Preview PDF bookmarks and native text counts, select pages and preserve PDF page numbers in JSON or Markdown. The MCP tools also support targeted PDF reads and page rendering.
- Read several input files in one command. Batch processing keeps the directory structure and lets you rename, skip or reject conflicting output names.
- Continue returning parsed content when the cache cannot be written. Reuse identical embedded images and preserve different images with the same name.

### Documentation

- Separate [English](README.md) and [Simplified Chinese](README.zh-CN.md) guides include a page-level citation example, a reproducible four-document token benchmark and an agent walkthrough.
