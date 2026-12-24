import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

from papyrus.config_manager import ConfigManager


class ConfigManagerTests(unittest.TestCase):
    def test_mcp_config_uses_current_python(self):
        manager = ConfigManager()

        config = manager._mcp_server_config()

        self.assertEqual(config["command"], sys.executable)
        self.assertEqual(config["args"], ["-m", "papyrus.mcp_server"])
        self.assertNotIn("cwd", config)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manager = ConfigManager()
        self.manager.home = self.home = Path(tmp.name)
        quiet = patch("papyrus.config_manager.print_compat")
        quiet.start()
        self.addCleanup(quiet.stop)

    def test_claude_user_scope_preserves_existing_settings(self):
        path = self.home / ".claude.json"
        path.write_text('{"projects":{"here":{}},"mcpServers":{"other":{"command":"custom"}}}')
        self.assertTrue(self.manager.setup_claude_code(mcp_mode=True))
        config = json.loads(path.read_bytes())
        self.assertEqual(config["projects"], {"here": {}})
        self.assertEqual(config["mcpServers"]["other"]["command"], "custom")
        self.assertEqual(config["mcpServers"]["papyrus"], self.manager._mcp_server_config())
        self.assertFalse((self.home / ".claude/claude.json").exists())
        original = path.read_bytes()
        self.assertTrue(self.manager.setup_claude_code(mcp_mode=True))
        self.assertEqual(path.read_bytes(), original)

    def test_malformed_or_conflicting_configs_are_never_replaced(self):
        claude = self.home / ".claude.json"
        codex = self.home / ".codex/config.toml"
        codex.parent.mkdir()
        for path, original, setup in [
            (claude, b"{", self.manager.setup_claude_code),
            (claude, b'{"mcpServers": null}', self.manager.setup_claude_code),
            (codex, b"[unclosed", self.manager.setup_codex),
            (codex, b"mcp_servers = {other = {}}", self.manager.setup_codex),
        ]:
            path.write_bytes(original)
            self.assertFalse(setup(mcp_mode=True))
            self.assertEqual(path.read_bytes(), original)

    def test_codex_and_legacy_kimi_toml_preserve_siblings_and_formatting(self):
        for folder, setup in [
            (".codex", self.manager.setup_codex),
            (".kimi-code", self.manager.setup_kimi),
        ]:
            path = self.home / folder / "config.toml"
            path.parent.mkdir()
            original = (
                b'# papyrus mentioned in a comment\r\n[mcp_servers.other]\r\ncommand = "check"'
            )
            path.write_bytes(original)
            self.assertTrue(setup(mcp_mode=True))
            data = path.read_bytes()
            self.assertTrue(data.startswith(original + b"\r\n[mcp_servers.papyrus]\r\n"))
            self.assertNotIn(b"[mcp_servers]", data)
            servers = tomllib.loads(data.decode())["mcp_servers"]
            self.assertEqual(servers["other"], {"command": "check"})
            self.assertEqual(servers["papyrus"], self.manager._mcp_server_config())
            self.assertTrue(setup(mcp_mode=True))
            self.assertEqual(path.read_bytes(), data)

    def test_preserve_customized_toml_entries(self):
        path = self.home / ".codex/config.toml"
        path.parent.mkdir()
        for content in [
            '[mcp_servers."papyrus"]\ncommand="mine"',
            '[mcp_servers]\npapyrus = { command = "mine" }',
        ]:
            path.write_text(content)
            self.assertTrue(self.manager.setup_codex(mcp_mode=True))
            self.assertEqual(path.read_text(), content)

    def test_kimi_uses_current_mcp_json_without_creating_legacy_config(self):
        self.assertTrue(self.manager.setup_kimi(mcp_mode=True))
        path = self.home / ".kimi/mcp.json"
        config = json.loads(path.read_bytes())
        self.assertEqual(config["mcpServers"]["papyrus"], self.manager._mcp_server_config())
        self.assertFalse((self.home / ".kimi-code/config.toml").exists())


if __name__ == "__main__":
    unittest.main()
