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
        """Render browser-first formats without embedding token values."""
        for runtime in ("claude-code", "github-copilot"):
            with self.subTest(runtime=runtime):
                result = self.run_renderer(runtime)
                self.assertEqual(result.returncode, 0, result.stderr)
                servers = json.loads(result.stdout)["servers" if runtime == "github-copilot" else "mcpServers"]
                self.assertNotIn("headers", servers["atlassian"])
                if runtime == "github-copilot":
                    self.assertNotIn("headers", servers["github"])
                else:
                    self.assertEqual(servers["github"]["headers"]["Authorization"], "Bearer ${GITHUB_TOKEN}")
                self.assertEqual(servers["azure-devops"]["command"], "npx")
                self.assertNotIn("env", servers["azure-devops"])
                expected = "${env:AZURE_DEVOPS_ORG}" if runtime == "github-copilot" else "${AZURE_DEVOPS_ORG}"
                self.assertIn(expected, servers["azure-devops"]["args"])

    def test_unsupported_runtime_is_rejected(self):
        """A retired runtime fails argument validation without output."""
        result = self.run_renderer("codex")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "")

    def test_existing_configuration_is_not_overwritten(self):
        """A conflicting user-owned file remains unchanged."""
        output = self.directory / "mcp.json"
        output.write_text('{"custom": true}\n', encoding="utf-8")
        result = self.run_renderer("github-copilot", "--output", output)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("already exists and differs", result.stderr)
        self.assertEqual(output.read_text(encoding="utf-8"), '{"custom": true}\n')

    def test_python_entry_point_does_not_require_shell(self):
        """Render a Copilot configuration directly with the managed interpreter."""
        result = self.run_renderer("github-copilot", direct=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        servers = json.loads(result.stdout)["servers"]
        self.assertNotIn("headers", servers["github"])
        self.assertIn("${env:AZURE_DEVOPS_ORG}", servers["azure-devops"]["args"])

    def test_azure_org_argument_replaces_placeholder_and_rejects_invalid_slugs(self):
        """Bake a safe Azure DevOps org slug into args while rejecting unsafe values."""
        for runtime in ("claude-code", "github-copilot"):
            with self.subTest(runtime=runtime):
                result = self.run_renderer(runtime, "--azure-org", "contoso-org", direct=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                key = "servers" if runtime == "github-copilot" else "mcpServers"
                ado = json.loads(result.stdout)[key]["azure-devops"]
                self.assertEqual(ado["args"], ["-y", "@azure-devops/mcp", "contoso-org"])
                self.assertNotIn("env", ado)
        for bad in ("bad/org", "bad org", ""):
            with self.subTest(bad=bad):
                invalid = self.run_renderer("claude-code", "--azure-org", bad, direct=True)
                self.assertNotEqual(invalid.returncode, 0)
                self.assertIn("invalid Azure DevOps organization name", invalid.stderr)

    def test_tool_selections_deduplicate_to_exact_needed_mcps(self):
        """Map individual tool picks (including additive docs) to the minimal deduplicated MCP set."""
        cases = (
            (("--tracker", "jira", "--docs", "confluence"), "atlassian"),
            (("--tracker", "jira", "--git-host", "github", "--docs", "confluence,repo-docs"), "atlassian,github"),
            (("--tracker", "azure-boards", "--git-host", "azure-devops", "--docs", "azure-wiki,repo-docs"), "azure-devops"),
            (("--tracker", "azure-boards", "--git-host", "azure-devops", "--docs", "azure-wiki,confluence,repo-docs"), "azure-devops,atlassian"),
            (("--tracker", "github-issues", "--git-host", "github", "--docs", "repo-docs"), "github"),
            (("--docs", "repo-docs"), ""),
        )
        for flags, expected in cases:
            with self.subTest(flags=flags):
                res = subprocess.run(
                    [sys.executable, str(PYTHON_RENDERER), *flags, "--resolve-only"],
                    capture_output=True, text=True, check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(res.stdout.strip(), expected)

        none_needed = subprocess.run(
            [sys.executable, str(PYTHON_RENDERER), "--runtime", "claude-code", "--docs", "repo-docs"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(none_needed.returncode, 0, none_needed.stderr)
        self.assertEqual(none_needed.stdout.strip(), "NO_EXTERNAL_MCP_REQUIRED")

        unknown = subprocess.run(
            [sys.executable, str(PYTHON_RENDERER), "--tracker", "linear", "--resolve-only"],
            capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(unknown.returncode, 0)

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
