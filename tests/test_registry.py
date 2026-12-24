import json
import subprocess
import sys
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

from papyrus import __version__


class RegistryTests(unittest.TestCase):
    def test_registry_matches_release_and_exposes_working_stdio_tools(self):
        root = Path(__file__).resolve().parents[1]
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        server = json.loads((root / "server.json").read_text(encoding="utf-8"))
        readme = (root / project["readme"]).read_text(encoding="utf-8")
        self.assertIn(f"<!-- mcp-name: {server['name']} -->", readme)
        self.assertEqual(server["version"], __version__)
        self.assertEqual(project["version"], __version__)
        self.assertEqual(server["repository"]["url"], project["urls"]["Repository"])
        (package,) = server["packages"]
        self.assertEqual(package["version"], __version__)
        self.assertEqual(package["registryType"], "pypi")
        self.assertEqual(package["identifier"], project["name"])
        self.assertEqual(project["scripts"][project["name"]], project["scripts"]["papyrus"])
        self.assertEqual(package["transport"]["type"], "stdio")
        args = [arg["value"] for arg in package["packageArguments"]]
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        ]
        result = subprocess.run(
            [sys.executable, "-m", "papyrus", *args],
            input="".join(json.dumps(req) + "\n" for req in requests),
            capture_output=True,
            text=True,
            timeout=30,
            check=True,
        )
        init, tools = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(init["result"]["serverInfo"]["version"], __version__)
        self.assertTrue(
            {"parse_document", "search_pdf", "render_pdf"}
            <= {t["name"] for t in tools["result"]["tools"]}
        )
