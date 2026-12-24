import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from papyrus.cli import cli, parse_document


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.docs = self.root / "docs"
        self.docs.mkdir()
        self.out = self.root / "out"
        self.cache = self.root / "cache"
        self.runner = CliRunner()
        env = patch.dict(os.environ, HOME=tmp.name, PAPYRUS_CACHE_DIR=str(self.cache))
        env.start()
        self.addCleanup(env.stop)
        self.a, self.b = self.docs / "试验.v1.md", self.docs / "试验.v1.txt"
        self.a.write_text("First", encoding="utf-8")
        self.b.write_text("Second", encoding="utf-8")

    def run_cli(self, *args, code=0):
        res = self.runner.invoke(cli, [str(s) for s in args])
        self.assertEqual(code, res.exit_code, (res.output, res.exception))
        return res.stdout

    def test_options_before_input_in_real_module(self):
        result = subprocess.run(
            [sys.executable, "-m", "papyrus", "-v", "-f", "json", str(self.a), str(self.b)],
            capture_output=True,
            text=True,
            check=True,
        )
        parsed = json.loads(result.stdout)
        self.assertEqual([r["content"] for r in parsed], ["First", "Second"])
        self.assertIn("Type", result.stderr)

    def test_mixed_success_multi_json_and_markdown(self):
        missing = self.root / "missing.pdf"
        result = json.loads(self.run_cli(self.a, "-f", "json", missing, self.b, code=1))
        self.assertEqual([r["source"] for r in result], list(map(str, (self.a, missing, self.b))))
        self.assertIn("error", result[1])
        self.assertEqual(result[2]["content"], "Second")
        self.run_cli(self.a, self.b, "-o", self.out)
        self.assertIn("Second", self.out.read_text(encoding="utf-8"))
        self.run_cli(self.a, self.b, "-o", self.a, code=2)
        self.assertEqual(self.a.read_text(), "First")

    def test_lazy_text_and_explicit_cache(self):
        code = """
import sys
from papyrus.cli import parse_document
parse_document(sys.argv[1])
assert not {'markitdown','pymupdf4llm','pymupdf','fitz','torch','marker','magic'}.intersection(sys.modules)
"""
        subprocess.run([sys.executable, "-c", code, str(self.a)], check=True)
        self.assertFalse(self.cache.exists())
        self.run_cli(self.a, "--cache")
        self.assertEqual(len(list(self.cache.glob("*.json"))), 1)

    def test_cache_io_errors_keep_result_and_stderr_clean(self):
        self.cache.write_text("not a directory")
        result = json.loads(self.run_cli("--cache", "-v", self.a, "-f", "json"))
        self.assertEqual(result["content"], "First")
        self.assertFalse(result["metadata"]["cache_hit"])
        self.assertEqual(self.cache.read_text(), "not a directory")
        for name in ["load_cached_result", "store_cached_result"]:
            with patch(f"papyrus.cli.{name}", side_effect=PermissionError):
                self.assertEqual(parse_document(str(self.a), use_cache=True)["content"], "First")

    def test_cache_failed_publication_cleans_temporary_file(self):
        with patch("papyrus.cache.Path.replace", side_effect=OSError("denied")):
            result = parse_document(str(self.a), use_cache=True)
        self.assertEqual(result["content"], "First")
        self.assertFalse(list(self.cache.iterdir()))

    def test_content_cache_preserves_current_path_and_file_type(self):
        self.run_cli(self.a, "--cache", "-f", "json")
        same = self.docs / "other.md"
        same.write_text("First")
        cached = json.loads(self.run_cli(same, "--cache", "-f", "json"))["metadata"]
        self.assertTrue(cached["cache_hit"])
        self.assertEqual(cached["path"], str(same))
        self.b.write_text("First")
        self.assertFalse(
            parse_document(str(self.b), "json", use_cache=True)["metadata"]["cache_hit"]
        )

    def test_config_cache_off_and_flag_precedence(self):
        folder = self.root / ".papyrus"
        folder.mkdir()
        (folder / "config.toml").write_text("[defaults]\ncache=false\nuse_heavy=true\n")
        self.run_cli("--use-fast", self.a)
        self.run_cli("batch", self.docs, "--use-fast", "-o", self.out)
        self.assertFalse(self.cache.exists())

    def test_conflicts_preserve_both_inputs_and_existing_results(self):
        for fmt, ext in [("markdown", "md"), ("json", "json")]:
            out = self.out / ext
            self.run_cli("batch", self.docs, "-o", out, "-f", fmt, "--extract-images")
            for file, value in ((self.a, "First"), (self.b, "Second")):
                self.assertIn(value, (out / (file.name + "." + ext)).read_text())
                self.assertTrue((out / (file.name + "_images")).is_dir())
            self.run_cli("batch", self.docs, "-o", out, "-f", fmt)
            self.assertEqual(len(list(out.glob("*." + ext))), 4)

    def test_conflict_error_preflights_and_skip_is_deterministic(self):
        self.run_cli("batch", self.docs, "-o", self.out, "--on-conflict", "error", code=1)
        self.assertFalse(self.out.exists())
        self.run_cli("batch", self.docs, "-o", self.out, "--on-conflict", "skip")
        self.assertEqual((self.out / "试验.v1.md").read_text(), "First")
        self.run_cli("batch", self.docs, "-o", self.out, "--on-conflict", "skip")
        self.assertEqual(len(list(self.out.iterdir())), 1)
        self.run_cli("batch", self.docs, "-o", self.docs, code=1)

    def test_recursive_avoids_reingestion_and_log_collisions(self):
        out = self.docs / "generated"
        out.mkdir()
        (out / "existing.md").write_text("keep")
        self.a.write_text("")
        self.b.write_text("")
        self.run_cli("batch", self.docs, "-o", out, "-r", code=1)
        self.assertFalse((out / "generated").exists())
        self.assertEqual(len(list(out.glob("*.log"))), 2)

    def test_doctor_cache_probe_and_json(self):
        self.cache.write_text("blocked")
        report = json.loads(self.run_cli("doctor", "--json"))
        checks = {item["name"]: item for item in report["checks"]}
        self.assertEqual(checks["Cache"]["status"], "warning")
        self.assertIn("--no-cache", checks["Cache"]["detail"])
        self.assertIn("OCR", checks)

    def test_batch_skips_office_locks_including_subdirectories(self):
        nested = self.docs / "nested"
        nested.mkdir()
        for directory in [self.docs, nested]:
            for lock in ("~$lesson.docx", ".~report.pptx", "~$workbook.xlsx"):
                (directory / lock).write_bytes(b"lock")
        (nested / "normal.txt").write_text("ordinary")
        self.run_cli("batch", self.docs, "-r", "-o", self.out)
        self.assertEqual(len(list(self.out.rglob("*.md"))), 3)
        self.assertFalse(list(self.out.rglob("*.log")))
        self.run_cli(self.docs / "~$lesson.docx", code=1)
