import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from papyrus.config_manager import ConfigManager, _compute_hash, _inject_hash, update_policy


class PolicyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.manager = ConfigManager()
        self.manager.home = self.home = Path(tmp.name)
        quiet = patch("papyrus.config_manager.print_compat")
        quiet.start()
        self.addCleanup(quiet.stop)

    def test_setup_preserves_personal_prefix_suffix_and_is_idempotent(self):
        for path, setup in [
            (self.home / "AGENTS.md", self.manager.setup_agents_md),
            (self.home / ".claude/CLAUDE.md", self.manager.setup_claude_code),
        ]:
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"# Personal\r\nUse English.\r\n")
            self.assertTrue(setup())
            original = path.read_bytes() + b"\r\n# More\r\nKeep me."
            path.write_bytes(original)
            self.assertTrue(setup())
            self.assertEqual(path.read_bytes(), original)
            self.assertTrue(original.startswith(b"# Personal\r\nUse English.\r\n"))
            self.assertEqual(original.count(b"<!-- papyrus:start -->"), 1)

    def test_migrate_only_verified_legacy_blocks(self):
        original = "# Document Parsing with Papyrus\n\nOld policy\n"
        path = self.home / ".codex/AGENTS.md"
        path.parent.mkdir()
        path.write_text(_inject_hash(original, _compute_hash(original)) + "\n\n# Keep my notes")
        self.assertTrue(self.manager.setup_agents_md())
        self.assertNotIn("Old policy", path.read_text())
        self.assertTrue(path.read_text().endswith("\n\n# Keep my notes"))
        self.assertIn("Read Markdown", path.read_text())
        for broken in [original, "<!-- papyrus:start -->\nPersonal", _inject_hash(original, "bad")]:
            path.write_text(broken)
            with self.assertRaises(ValueError):
                update_policy(path)
            self.assertEqual(path.read_text(), broken)

    def test_stale_hash_and_shared_skill(self):
        self.assertTrue(self.manager.setup_codex())
        self.assertTrue(self.manager.setup_kimi())
        self.assertEqual(self.manager.check_all_configs(), [])
        shared = self.home / ".agents/skills/papyrus/SKILL.md"
        for term in ("papyrus search", "--pages", "command -v papyrus", "batch", "--extract-images", "legacy.doc"):
            self.assertIn(term, shared.read_text())
        shared.write_text(_inject_hash("old\n", _compute_hash("old\n")))
        self.assertEqual(self.manager.check_all_configs(), ["Agents SKILL.md"])
        self.assertTrue(self.manager.setup_codex())
        self.assertEqual(self.manager.check_all_configs(), [])
        shared.write_text("personal notes")
        self.assertFalse(self.manager.setup_codex())
        self.assertEqual(shared.read_text(), "personal notes")

    def test_public_skill_and_all_managed_copies_share_one_source(self):
        public = Path(__file__).resolve().parents[1] / "skills/papyrus/SKILL.md"
        text = public.read_text(encoding="utf-8")
        self.assertTrue(self.manager.setup_codex())
        self.assertTrue(self.manager.setup_kimi())
        for folder in (".codex", ".agents", ".kimi-code"):
            path = self.home / folder / "skills/papyrus/SKILL.md"
            expected = _inject_hash(text, _compute_hash(text))
            self.assertEqual(path.read_text(encoding="utf-8"), expected)

    def test_setup_leaves_matching_skills_cli_install_unmanaged(self):
        public = Path(__file__).resolve().parents[1] / "skills/papyrus/SKILL.md"
        shared = self.home / ".agents/skills/papyrus/SKILL.md"
        shared.parent.mkdir(parents=True)
        shared.write_bytes(public.read_bytes())
        self.assertEqual(self.manager.check_all_configs(), [])
        self.assertTrue(self.manager.setup_codex())
        self.assertEqual(shared.read_bytes(), public.read_bytes())
        self.assertEqual(self.manager.check_all_configs(), [])
        shared.write_bytes(public.read_bytes() + b"\nCustom notes\n")
        original = shared.read_bytes()
        self.assertFalse(self.manager.setup_codex())
        self.assertEqual(shared.read_bytes(), original)
