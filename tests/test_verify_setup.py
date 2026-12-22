"""Verify setup readiness checks without requiring Ruby."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
VERIFIER = ROOT / ".agents" / "skills" / "setup" / "scripts" / "verify-setup.sh"
PYTHON_VERIFIER = VERIFIER.with_name("verify_setup.py")


class VerifySetupTests(unittest.TestCase):
    """Run the public verifier against isolated workspaces."""

    def setUp(self):
        """Create a minimal, valid non-Git workspace."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name)
        (self.workspace / "AGENTS.md").write_text("instructions\n", encoding="utf-8")
        for skill in (
            "setup",
            "understand-and-plan",
            "develop-and-validate",
            "deliver",
            "orchestration",
            "dashboard",
        ):
            path = self.workspace / ".agents" / "skills" / skill / "SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text("---\nname: test\n---\n", encoding="utf-8")
        config = self.workspace / "config"
        config.mkdir()
        for name in ("repos", "providers", "execution", "evidence"):
            (config / f"{name}.yaml").write_text("{}\n", encoding="utf-8")

    def run_verifier(self, workspace=None, verifier=None, direct=False):
        """Execute the actual shell entry point with the selected interpreter."""
        env = os.environ.copy()
        env["ADF_PYTHON"] = sys.executable
        env["ADF_FRAMEWORK_DIR"] = str(ROOT)
        command = (
            [sys.executable, str(PYTHON_VERIFIER)]
            if direct else [env.get("ADF_TEST_BASH", "bash"), str(verifier or VERIFIER)]
        )
        return subprocess.run(
            [*command, "--workspace", str(workspace or self.workspace)],
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )

    def test_valid_workspace_passes_local_checks(self):
        """A valid workspace passes local checks without claiming full readiness."""
        result = self.run_verifier()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("LOCAL SETUP CHECK PASS", result.stdout)
        self.assertNotIn("READY TO USE", result.stdout)

    def test_python_entry_point_does_not_require_shell(self):
        """Verify an existing workspace through Python without starting Bash."""
        result = self.run_verifier(direct=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("LOCAL SETUP CHECK PASS", result.stdout)

    def test_linked_setup_skill_uses_framework_helpers(self):
        """A legacy workspace can verify through a linked setup skill."""
        workspace = self.workspace / "legacy workspace"
        workspace.mkdir()
        (workspace / "AGENTS.md").write_text("instructions\n", encoding="utf-8")
        shutil.copytree(self.workspace / "config", workspace / "config")
        skills = workspace / ".agents" / "skills"
        skills.mkdir(parents=True)
        for skill in (
            "understand-and-plan",
            "develop-and-validate",
            "deliver",
            "orchestration",
            "dashboard",
        ):
            path = skills / skill / "SKILL.md"
            path.parent.mkdir()
            path.write_text("---\nname: test\n---\n", encoding="utf-8")
        link = skills / "setup"
        target = ROOT / ".agents" / "skills" / "setup"
        if os.name == "nt":
            env = os.environ.copy()
            env["ADF_TEST_LINK"] = str(link)
            env["ADF_TEST_TARGET"] = str(target)
            subprocess.run(
                [
                    "powershell", "-NoProfile", "-NonInteractive", "-Command",
                    "New-Item -ItemType Junction -Path $env:ADF_TEST_LINK "
                    "-Target $env:ADF_TEST_TARGET | Out-Null",
                ],
                env=env, capture_output=True, text=True, check=True,
            )
            self.addCleanup(os.rmdir, link)
        else:
            link.symlink_to(target, target_is_directory=True)
            self.addCleanup(link.unlink)
        result = self.run_verifier(workspace, link / "scripts" / "verify-setup.sh")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("LOCAL SETUP CHECK PASS", result.stdout)

    def test_invalid_yaml_and_json_fail_closed(self):
        """Duplicate policy keys and malformed MCP JSON prevent readiness."""
        (self.workspace / "config" / "execution.yaml").write_text(
            "approvals: {}\napprovals: {}\n", encoding="utf-8"
        )
        (self.workspace / ".mcp.json").write_text("{", encoding="utf-8")
        result = self.run_verifier()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("config/execution.yaml YAML error", result.stdout)
        self.assertIn(".mcp.json JSON error", result.stdout)
        self.assertNotIn("LOCAL SETUP CHECK PASS", result.stdout)

    def test_documentation_sources_accept_legacy_and_multiple(self):
        """Accept existing single-source configurations and selected source lists."""
        for docs in (
            "  type: confluence\n  space_key: TEAM\n",
            "  type: ''\n  space_key: ''\n  sources:\n"
            "    - type: confluence\n      space_key: TEAM\n"
            "    - type: repo-docs\n      space_key: docs\n",
            "  type: none\n  space_key: ''\n  sources: []\n",
        ):
            with self.subTest(docs=docs):
                (self.workspace / "config" / "providers.yaml").write_text(
                    "docs:\n" + docs, encoding="utf-8"
                )
                result = self.run_verifier(direct=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("documentation sources are unambiguous", result.stdout)

    def test_invalid_documentation_sources_block_readiness(self):
        """Reject conflicting, unknown, malformed, or repeated selections."""
        for docs in (
            "  type: confluence\n  space_key: TEAM\n  sources:\n"
            "    - type: repo-docs\n      space_key: docs\n",
            "  sources: invalid\n",
            "  sources:\n    - type: none\n      space_key: docs\n",
            "  sources:\n    - type: confluence\n      space_key: ''\n",
            "  sources:\n    - type: repo-docs\n      space_key: docs\n"
            "    - type: repo-docs\n      space_key: docs\n",
        ):
            with self.subTest(docs=docs):
                (self.workspace / "config" / "providers.yaml").write_text(
                    "docs:\n" + docs, encoding="utf-8"
                )
                result = self.run_verifier(direct=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("config/providers.yaml documentation:", result.stdout)
                self.assertNotIn("LOCAL SETUP CHECK PASS", result.stdout)

    def test_secret_detection_fails_without_exposing_value(self):
        """Reject hardcoded credentials without including them in the output."""
        secret = "ghp_" + "a" * 24
        (self.workspace / "config" / "providers.yaml").write_text(
            f"token: {secret}\n", encoding="utf-8"
        )
        result = self.run_verifier()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("contains no hardcoded secrets", result.stdout)
        self.assertNotIn(secret, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
