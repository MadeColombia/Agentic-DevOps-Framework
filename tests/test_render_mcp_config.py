"""Verify Ruby-free MCP rendering and existing-configuration preservation."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RENDERER = ROOT / ".agents" / "skills" / "setup" / "scripts" / "render-mcp-config.sh"
PYTHON_RENDERER = RENDERER.with_name("render_mcp_config.py")


class RenderMcpConfigTests(unittest.TestCase):
    """Run the public renderer against isolated configuration paths."""

    def setUp(self):
        """Create a temporary output directory."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def run_renderer(self, runtime, *extra, catalog=None, direct=False):
        """Invoke the renderer with the framework Python interpreter."""
        env = os.environ.copy()
        env["ADF_PYTHON"] = sys.executable
        if catalog is not None:
            env["ADF_MCP_CATALOG"] = str(catalog)
        command = (
            [sys.executable, str(PYTHON_RENDERER)]
            if direct else [env.get("ADF_TEST_BASH", "bash"), str(RENDERER)]
        )
        return subprocess.run(
            [*command, "--runtime", runtime, "--providers", "atlassian,github,azure-devops", *map(str, extra)],
            env=env, text=True, capture_output=True, check=False,
        )

    def test_client_formats_preserve_environment_references(self):
        """Render all supported formats without embedding token values."""
        for runtime in ("claude-code", "github-copilot", "codex"):
            with self.subTest(runtime=runtime):
                result = self.run_renderer(runtime)
                self.assertEqual(result.returncode, 0, result.stderr)
                if runtime == "codex":
                    self.assertIn("[mcp_servers.azure_devops]", result.stdout)
                    self.assertIn('bearer_token_env_var = "GITHUB_TOKEN"', result.stdout)
                else:
                    servers = json.loads(result.stdout)["servers" if runtime == "github-copilot" else "mcpServers"]
                    expression = "${env:GITHUB_TOKEN}" if runtime == "github-copilot" else "${GITHUB_TOKEN}"
                    self.assertEqual(servers["github"]["headers"]["Authorization"], f"Bearer {expression}")
                    self.assertEqual(servers["azure-devops"]["command"], "npx")
                    expected = "${env:AZURE_DEVOPS_ORG}" if runtime == "github-copilot" else "${AZURE_DEVOPS_ORG}"
                    self.assertIn(expected, servers["azure-devops"]["args"])

    def test_existing_configuration_is_not_overwritten(self):
        """A conflicting user-owned file remains unchanged."""
        output = self.directory / "mcp.json"
        output.write_text('{"custom": true}\n', encoding="utf-8")
        result = self.run_renderer("github-copilot", "--output", output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists and differs", result.stderr)
        self.assertEqual(output.read_text(encoding="utf-8"), '{"custom": true}\n')

    def test_python_entry_point_does_not_require_shell(self):
        """Render a Codex configuration directly with the managed interpreter."""
        result = self.run_renderer("codex", direct=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('bearer_token_env_var = "GITHUB_TOKEN"', result.stdout)

    def test_identical_configuration_is_preserved(self):
        """An identical rerun leaves the existing file unchanged."""
        output = self.directory / "mcp.json"
        first = self.run_renderer("claude-code", "--output", output)
        self.assertEqual(first.returncode, 0, first.stderr)
        before = (output.read_bytes(), output.stat().st_mtime_ns)
        second = self.run_renderer("claude-code", "--output", output)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("Preserved identical", second.stdout)
        self.assertEqual((output.read_bytes(), output.stat().st_mtime_ns), before)

    def test_invalid_catalog_fails_before_writing(self):
        """Reject ambiguous provider catalogs without creating output."""
        catalog = self.directory / "catalog.yaml"
        catalog.write_text("providers: {}\nproviders: {}\n", encoding="utf-8")
        output = self.directory / "mcp.json"
        result = self.run_renderer("claude-code", "--output", output, catalog=catalog)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("invalid or ambiguous catalog YAML", result.stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
