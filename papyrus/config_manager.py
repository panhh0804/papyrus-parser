"""Configuration manager for setting up Papyrus with AI tools."""

import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

from .utils import print_compat

_HASH_COMMENT_PATTERN = re.compile(r"<!--\s*papyrus-template-hash:\s*([a-f0-9]+)\s*-->")


def _compute_hash(content: str) -> str:
    """Compute short SHA256 hash of template content."""
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:8]


def _inject_hash(content: str, h: str) -> str:
    """Inject or update hash comment at end of markdown content."""
    content = _HASH_COMMENT_PATTERN.sub("", content)
    return content.rstrip() + f"\n\n<!-- papyrus-template-hash: {h} -->"


def _extract_hash(content: str) -> str | None:
    """Extract hash from existing file content."""
    m = _HASH_COMMENT_PATTERN.search(content)
    return m.group(1) if m else None


def _is_outdated(filepath: Path, current_content: str) -> bool:
    """Check if an existing config file is outdated compared to current template."""
    if not filepath.exists():
        return False
    existing = filepath.read_text(encoding="utf-8")
    if _POLICY_START in existing:
        existing = existing.split(_POLICY_START, 1)[1].split(_POLICY_END, 1)[0]
    existing_hash = _extract_hash(existing)
    if existing_hash is None:
        # An exact copy managed by the skills CLI has no Papyrus hash.
        return existing.strip() != current_content.strip()
    return existing_hash != _compute_hash(current_content)


# Compact policy for AGENTS.md and CLAUDE.md.
DOCUMENT_POLICY = """# Document Parsing with Papyrus

Prefer Papyrus for PDF, DOC/DOCX, PPTX, XLSX and HTML conversion, OCR,
embedded images, and batches of mixed documents. Avoid installing parsing
libraries on the fly when existing tools can do the job.

Read Markdown, plain text, README.md, AGENTS.md, SKILL.md, code, logs and
configuration directly. Use standard text tools for searches and line ranges.

- Run `papyrus report.pdf` for Markdown or add `--format json` for metadata.
- If bookmarks do not help, run `papyrus search report.pdf "phrase"` to locate candidate pages.
- Use `papyrus report.pdf --pages 1,3-5 --by-page` for original PDF page numbers.
- Run `papyrus report.pdf notes.docx` for multiple files or `papyrus batch ./docs` for a directory.
- Use `--use-fast` to skip OCR. If a scanned PDF is empty or garbled, try
  `--use-heavy` when Marker is available.
- Use `papyrus doctor` to check dependencies and cache access. Use `--no-cache`
  to bypass the cache or set `PAPYRUS_CACHE_DIR` to a writable directory.
- If Papyrus is unavailable or loses required structure, use a suitable
  installed tool and verify the result against the source.
"""


def _read_skill() -> str:
    """Load the public skill from the installed wheel or a source checkout."""
    package = Path(__file__).resolve().parent
    path = package / "_skill" / "SKILL.md"
    if not path.is_file() and (package.parent / "pyproject.toml").is_file():
        path = package.parent / "skills" / "papyrus" / "SKILL.md"
    return path.read_text(encoding="utf-8")


SKILL_TEMPLATE = _read_skill()
_POLICY_START = "<!-- papyrus:start -->"
_POLICY_END = "<!-- papyrus:end -->"
_LEGACY_HEADINGS = ("# Agent Guidelines for Document Processing", "# Document Parsing with Papyrus")


def update_policy(path: Path) -> None:
    """Replace only our marked block or an intact, hash-verified legacy template."""
    old = path.read_bytes().decode("utf-8") if path.exists() else ""
    newline = "\r\n" if "\r\n" in old else "\n"
    policy = _inject_hash(DOCUMENT_POLICY, _compute_hash(DOCUMENT_POLICY))
    block = f"{_POLICY_START}\n{policy}\n{_POLICY_END}".replace("\n", newline)
    if _POLICY_START in old or _POLICY_END in old:
        if old.count(_POLICY_START) != 1 or old.count(_POLICY_END) != 1:
            raise ValueError(f"Ambiguous Papyrus policy markers in {path}")
        start = old.index(_POLICY_START)
        end = old.index(_POLICY_END, start) + len(_POLICY_END)
        new = old[:start] + block + old[end:]
    elif any(heading in old for heading in _LEGACY_HEADINGS):
        start = min(old.index(heading) for heading in _LEGACY_HEADINGS if heading in old)
        match = _HASH_COMMENT_PATTERN.search(old, start)
        if (
            not match
            or _compute_hash(old[start : match.start()].replace("\r\n", "\n").rstrip() + "\n")
            != match[1]
        ):
            raise ValueError(
                f"Preserving customized Papyrus instructions in {path}. Merge manually."
            )
        new = old[:start] + block + old[match.end() :]
    else:
        new = old + (newline * 2 if old else "") + block + newline
    if new != old:
        path.write_bytes(new.encode("utf-8"))


def _save_mcp_config(path: Path, original: bytes | None, content: str) -> None:
    """Stage valid configuration beside the original and avoid clobbering concurrent edits."""
    path.parent.mkdir(parents=True, exist_ok=True)
    target = path.resolve()
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temp:
        staging = Path(temp.name)
    try:
        staging.write_bytes(content.encode("utf-8"))
        if (target.read_bytes() if target.exists() else None) != original:
            raise ValueError(f"Configuration changed during setup: {path}. Retry setup.")
        staging.replace(target)
    finally:
        staging.unlink(missing_ok=True)
    print_compat(f"✓ Updated {path}")


class ConfigManager:
    """Manages Papyrus configuration for different AI tools."""

    def __init__(self):
        self.home = Path.home()

    def _python_command(self) -> str:
        """Return the Python executable that can import this Papyrus install."""
        return sys.executable or "python"

    def _mcp_server_config(self) -> dict:
        """Build a portable MCP server config for the current installation."""
        return {
            "command": self._python_command(),
            "args": ["-m", "papyrus.mcp_server"],
        }

    def check_all_configs(self) -> list[str]:
        """Compare managed templates, including shared Agent skills."""
        checks = [
            ("Claude Code CLAUDE.md", self.home / ".claude" / "CLAUDE.md", DOCUMENT_POLICY),
            ("AGENTS.md", self.home / "AGENTS.md", DOCUMENT_POLICY),
            ("Codex AGENTS.md", self.home / ".codex" / "AGENTS.md", DOCUMENT_POLICY),
        ]
        for name, folder in [
            ("Codex", ".codex"),
            ("Agents", ".agents"),
            ("Kimi", ".kimi-code"),
            ("Claude Code", ".claude"),
        ]:
            path = self.home / folder / "skills" / "papyrus" / "SKILL.md"
            checks.append((f"{name} SKILL.md", path, SKILL_TEMPLATE))
        return [name for name, path, template in checks if _is_outdated(path, template)]

    def setup_claude_code(self, mcp_mode: bool = False) -> bool:
        """Set up Claude Code to use Papyrus.

        Args:
            mcp_mode: If True, configure for MCP server; if False, use SKILL.md

        Returns:
            True if successful, False otherwise
        """
        try:
            if mcp_mode:
                return self._setup_claude_code_mcp()
            (self.home / ".claude").mkdir(exist_ok=True)
            return self._setup_claude_code_skill()
        except Exception as e:
            print_compat(f"❌ Error setting up Claude Code: {e}")
            return False

    def _setup_claude_code_skill(self) -> bool:
        """Set up Claude Code with SKILL.md approach."""
        claude_md = self.home / ".claude" / "CLAUDE.md"

        try:
            update_policy(claude_md)
            print_compat(f"✓ Updated {claude_md}")
            # Older installations may have a second, stale companion skill.
            if (self.home / ".claude/skills/papyrus/SKILL.md").is_file():
                return self.setup_skill("claude-code")
            return True
        except Exception as e:
            print_compat(f"❌ Failed to update {claude_md}: {e}")
            return False

    def _setup_claude_code_mcp(self) -> bool:
        return self._setup_json_mcp(self.home / ".claude.json")

    def _setup_json_mcp(self, path: Path) -> bool:
        """Register Papyrus in the client user file without replacing other settings."""
        try:
            raw = path.read_bytes() if path.exists() else None
            config = json.loads(raw) if raw is not None else {}
            if not isinstance(config, dict) or not isinstance(config.get("mcpServers", {}), dict):
                raise ValueError("Expected a JSON object with an optional mcpServers object")
            servers = config.setdefault("mcpServers", {})
            if "papyrus" in servers:
                if not isinstance(servers["papyrus"], dict):
                    raise ValueError("Invalid existing mcpServers.papyrus entry")
                print_compat(f"✓ Preserved existing Papyrus MCP entry in {path}")
                return True
            servers["papyrus"] = self._mcp_server_config()
            _save_mcp_config(path, raw, json.dumps(config, indent=2, ensure_ascii=False) + "\n")
            return True
        except (OSError, ValueError) as exc:
            print_compat(f"Failed to update {path}: {exc}")
            return False

    def _setup_toml_mcp(self, path: Path) -> bool:
        """Inspect actual TOML keys and append only the Papyrus table, retaining comments."""
        try:
            import tomllib
        except ModuleNotFoundError:  # Python 3.10
            import tomli as tomllib

        try:
            raw = path.read_bytes() if path.exists() else None
            original = (raw or b"").decode("utf-8")
            servers = tomllib.loads(original).get("mcp_servers", {})
            if not isinstance(servers, dict):
                raise ValueError("Expected mcp_servers to be a table")
            if "papyrus" in servers:
                if not isinstance(servers["papyrus"], dict):
                    raise ValueError("Invalid existing mcp_servers.papyrus entry")
                print_compat(f"✓ Preserved existing Papyrus MCP entry in {path}")
                return True
            newline = "\r\n" if "\r\n" in original else "\n"
            lines = ["[mcp_servers.papyrus]"]
            for key, value in self._mcp_server_config().items():
                lines.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
            separator = newline if original and not original.endswith("\n") else ""
            content = original + separator + newline.join(lines) + newline
            # Reparse before publishing. An inline parent table cannot be extended.
            tomllib.loads(content)
            _save_mcp_config(path, raw, content)
            return True
        except (OSError, ValueError) as exc:
            print_compat(f"Failed to update {path}: {exc}")
            return False

    def setup_codex(self, mcp_mode: bool = False) -> bool:
        """Set up Codex to use Papyrus.

        Args:
            mcp_mode: If True, configure for MCP server; if False, use SKILL.md

        Returns:
            True if successful, False otherwise
        """
        try:
            if mcp_mode:
                return self._setup_codex_mcp()
            else:
                return self._setup_codex_skill()
        except Exception as e:
            print_compat(f"❌ Error setting up Codex: {e}")
            return False

    def _setup_codex_skill(self) -> bool:
        """Set up Codex with SKILL.md approach."""
        return self.setup_skill("codex")

    def _setup_codex_mcp(self) -> bool:
        return self._setup_toml_mcp(self.home / ".codex" / "config.toml")

    def setup_kimi(self, mcp_mode: bool = False) -> bool:
        """Set up Kimi Code to use Papyrus.

        Args:
            mcp_mode: If True, configure for MCP server; if False, use SKILL.md

        Returns:
            True if successful, False otherwise
        """
        try:
            if mcp_mode:
                return self._setup_kimi_mcp()
            else:
                return self._setup_kimi_skill()
        except Exception as e:
            print_compat(f"❌ Error setting up Kimi Code: {e}")
            return False

    def _setup_kimi_skill(self) -> bool:
        return self.setup_skill("kimi")

    def setup_skill(self, agent: str) -> bool:
        """Install just the skill, without changing agent policy or MCP settings."""
        folders = {
            "codex": (".codex", ".agents"),
            "claude-code": (".claude",),
            "kimi": (".kimi-code",),
        }[agent]
        pending = []
        content = SKILL_TEMPLATE
        managed = _inject_hash(content, _compute_hash(content))
        # Check all destinations before changing either of the Codex copies.
        for folder in folders:
            path = self.home / folder / "skills" / "papyrus" / "SKILL.md"
            if path.exists():
                original = path.read_text(encoding="utf-8")
                if original.strip() in (content.strip(), managed.strip()):
                    print_compat(f"✓ Existing skill matches {path}")
                    continue
                match = _HASH_COMMENT_PATTERN.search(original)
                if original.strip() and (
                    not match
                    or original[match.end() :].strip()
                    or _compute_hash(original[: match.start()].rstrip() + "\n") != match[1]
                ):
                    print_compat(f"Preserving customized skill at {path}. Merge manually.")
                    return False
            pending.append(path)
        for path in pending:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(managed, encoding="utf-8")
            print_compat(f"✓ Updated {path}")
        return True

    def _setup_kimi_mcp(self) -> bool:
        """Use Kimi CLI's JSON file and maintain the legacy integration only if present."""
        if not self._setup_json_mcp(self.home / ".kimi" / "mcp.json"):
            return False
        legacy = self.home / ".kimi-code" / "config.toml"
        return not legacy.exists() or self._setup_toml_mcp(legacy)

    def setup_agents_md(self) -> bool:
        """Maintain the home policy and migrate an existing Codex Papyrus policy."""
        paths = [self.home / "AGENTS.md"]
        codex = self.home / ".codex" / "AGENTS.md"
        try:
            if codex.is_file():
                text = codex.read_text(encoding="utf-8")
                if _POLICY_START in text or any(heading in text for heading in _LEGACY_HEADINGS):
                    paths.append(codex)
            for path in paths:
                update_policy(path)
                print_compat(f"✓ Updated {path}")
            return True
        except (OSError, ValueError) as e:
            print_compat(f"❌ Failed to update AGENTS.md: {e}")
            return False
