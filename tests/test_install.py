import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

import install
from papyrus.cli import cli
from papyrus.config_manager import SKILL_TEMPLATE


class JointInstallTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix="papyrus test ")
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        override = patch.object(Path, "home", return_value=self.home)
        override.start()
        self.addCleanup(override.stop)

    def test_unmanaged_environment_is_not_repurposed(self):
        root = self.home / ".papyrus" / "venv"
        root.mkdir(parents=True)
        (root / "notes").write_text("keep")
        with self.assertRaises(RuntimeError):
            install.prepare_env(root)
        self.assertEqual(list(root.iterdir()), [root / "notes"])

    def test_failed_health_check_stops_before_skill_and_shortcut(self):
        python, exe = self.home / "python", self.home / "papyrus"
        with (
            patch.object(install, "prepare_env", return_value=(python, exe)),
            patch.object(install, "show_command") as shortcut,
            patch.object(
                subprocess, "run", side_effect=[None, subprocess.CalledProcessError(1, "doctor")]
            ) as run,
            self.assertRaises(subprocess.CalledProcessError),
        ):
            install.install("codex")
        self.assertEqual(run.call_count, 2)
        self.assertEqual(run.call_args.args[0], [exe, "doctor"])
        shortcut.assert_not_called()

    def test_installer_invokes_the_new_cli_only(self):
        python, exe = self.home / "python", self.home / "papyrus"
        with (
            patch.object(install, "prepare_env", return_value=(python, exe)),
            patch.object(install, "show_command"),
            patch.dict(os.environ, {"PYTHONPATH": "other", "PIP_TARGET": "other"}),
            patch.object(subprocess, "run") as run,
        ):
            install.install("kimi")
        pip, doctor, setup = run.call_args_list
        self.assertEqual(pip.args[0][0], python)
        self.assertNotIn("PIP_TARGET", pip.kwargs["env"])
        self.assertNotIn("PYTHONPATH", setup.kwargs["env"])
        self.assertEqual(doctor.args[0], [exe, "doctor"])
        self.assertEqual(setup.args[0], [exe, "setup", "kimi", "--skill-only"])
        self.assertTrue(all(call.kwargs["check"] for call in run.call_args_list))

    @unittest.skipIf(os.name == "nt", "POSIX symlink")
    def test_shortcut_preserves_other_executables(self):
        command = self.home / ".local/bin/papyrus"
        command.parent.mkdir(parents=True)
        command.write_text("other")
        command.chmod(0o755)
        cli_path = self.home / "dedicated"
        cli_path.touch(mode=0o755)
        with patch.dict(os.environ, {"PATH": str(command.parent)}), patch("builtins.print"):
            install.show_command(cli_path)
            self.assertEqual(command.read_text(), "other")
            command.unlink()
            install.show_command(cli_path)
            self.assertTrue(command.samefile(cli_path))

    def test_skill_only_writes_just_the_selected_files(self):
        runner = CliRunner()
        expected = set()
        for agent, folders in [
            ("claude-code", [".claude"]),
            ("kimi", [".kimi-code"]),
            ("codex", [".agents", ".codex"]),
        ]:
            for folder in folders:
                expected.add(self.home / folder / "skills/papyrus/SKILL.md")
            args = ["setup", agent, "--skill-only"]
            for _ in range(2):
                result = runner.invoke(cli, args)
                self.assertEqual(result.exit_code, 0, result.output)
            actual = {p for p in self.home.rglob("*") if p.is_file()}
            self.assertEqual(expected, actual)
            for path in actual:
                self.assertTrue(path.read_text(encoding="utf-8").startswith(SKILL_TEMPLATE))

    def test_codex_checks_both_destinations_before_writing(self):
        custom = self.home / ".agents/skills/papyrus/SKILL.md"
        custom.parent.mkdir(parents=True)
        custom.write_text("custom")
        result = CliRunner().invoke(cli, ["setup", "codex", "--skill-only"])
        self.assertEqual(result.exit_code, 1)
        self.assertFalse((self.home / ".codex").exists())
        self.assertEqual(custom.read_text(), "custom")

    def test_ambiguous_targets_never_touch_policy_or_mcp(self):
        for args in [["codex", "--mcp"], ["all"], ["agents-md"], []]:
            result = CliRunner().invoke(cli, ["setup", "--skill-only", *args])
            self.assertEqual(result.exit_code, 2)
        self.assertFalse(list(self.home.iterdir()))
