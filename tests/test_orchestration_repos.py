"""Verify Ruby-free repository orchestration and settings preservation."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent.parent
HELPER = ROOT / ".agents" / "skills" / "orchestration" / "repos.sh"


class OrchestrationTests(unittest.TestCase):
    """Run orchestration commands against isolated repositories."""

    def setUp(self):
        """Create a workspace containing one registered Git repository."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "workspace with spaces"
        self.workspace.mkdir()
        repo = self.workspace / "app"
        subprocess.run(["git", "init", "-b", "main", str(repo)], capture_output=True, check=True)
        self.config = self.workspace / "config"
        self.config.mkdir()
        self.repos = self.config / "repos.yaml"
        self.repos.write_text(
            yaml.safe_dump({"repos": [{"name": "app", "path": "app", "default_branch": "main"}]}),
            encoding="utf-8",
        )

    def run_helper(self, operation):
        """Invoke the shell entry point with the managed Python interpreter."""
        env = os.environ.copy()
        env["ADF_PYTHON"] = sys.executable
        return subprocess.run(
            [
                env.get("ADF_TEST_BASH", "bash"), str(HELPER),
                operation, "--workspace", str(self.workspace),
            ],
            env=env, text=True, capture_output=True, check=False,
        )

    def test_list_and_status_use_registered_repository(self):
        """Report a registered repository and its branch without Ruby."""
        result = self.run_helper("list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("app\tapp\tmain\tOK", result.stdout)
        result = self.run_helper("status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("app (app): branch=main clean", result.stdout)

    def test_sync_preserves_unrelated_settings(self):
        """Update only registered directories while retaining user settings."""
        settings = self.workspace / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text(
            json.dumps({"permissions": {"deny": ["secret"], "ask": ["review"]}, "env": {"A": "B"}}),
            encoding="utf-8",
        )
        result = self.run_helper("sync-settings")
        self.assertEqual(result.returncode, 0, result.stderr)
        content = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(content["permissions"]["additionalDirectories"], ["app"])
        self.assertEqual(content["permissions"]["deny"], ["secret"])
        self.assertEqual(content["permissions"]["ask"], ["review"])
        self.assertEqual(content["env"], {"A": "B"})

    def test_sync_keeps_existing_additional_directories(self):
        """Add registered repos without dropping user-added directories; reject malformed values."""
        settings = self.workspace / ".claude" / "settings.json"
        settings.parent.mkdir()
        settings.write_text(json.dumps({"permissions": {"additionalDirectories": ["../mine", "app"]}}), encoding="utf-8")
        result = self.run_helper("sync-settings")
        self.assertEqual(result.returncode, 0, result.stderr)
        content = json.loads(settings.read_text(encoding="utf-8"))
        self.assertEqual(content["permissions"]["additionalDirectories"], ["../mine", "app"])
        malformed = json.dumps({"permissions": {"additionalDirectories": "../mine"}})
        settings.write_text(malformed, encoding="utf-8")
        result = self.run_helper("sync-settings")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(settings.read_text(encoding="utf-8"), malformed)

    def test_invalid_repo_configuration_fails_without_modifying_settings(self):
        """Reject ambiguous config rather than reporting an empty repository list."""
        self.repos.write_text("repos: []\nrepos: []\n", encoding="utf-8")
        settings = self.workspace / ".claude" / "settings.json"
        for operation in ("list", "sync-settings"):
            with self.subTest(operation=operation):
                result = self.run_helper(operation)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid or ambiguous repository YAML", result.stderr)
                self.assertNotIn("No repositories registered", result.stdout)
                self.assertFalse(settings.exists())

    def test_code_workspace_generated_only_for_copilot_with_external_repos(self):
        """Create `<workspace>.code-workspace` only when Copilot is configured and external repos exist."""
        sibling = Path(self.temp.name) / "backend-api"
        subprocess.run(["git", "init", "-b", "main", str(sibling)], capture_output=True, check=True)
        self.repos.write_text(
            yaml.safe_dump({
                "layout": "alongside",
                "repos": [
                    {"name": "app", "path": "app", "default_branch": "main"},
                    {"name": "backend-api", "path": "../backend-api", "default_branch": "main"},
                ],
            }),
            encoding="utf-8",
        )
        cw_file = self.workspace / "workspace with spaces.code-workspace"

        # 1. Claude-only workspace: updates .claude/settings.json, never creates .code-workspace
        claude_settings = self.workspace / ".claude" / "settings.json"
        claude_settings.parent.mkdir(parents=True, exist_ok=True)
        claude_settings.write_text('{"permissions": {}}\n', encoding="utf-8")
        res_claude = self.run_helper("sync-settings")
        self.assertEqual(res_claude.returncode, 0, res_claude.stderr)
        self.assertFalse(cw_file.exists())

        # 2. Copilot-only workspace: creates .code-workspace for external repo (not internal `app`) and skips .claude
        claude_settings.unlink()
        (self.workspace / ".claude").rmdir()
        copilot_file = self.workspace / ".github" / "copilot-instructions.md"
        copilot_file.parent.mkdir(parents=True, exist_ok=True)
        copilot_file.write_text("# Copilot\n", encoding="utf-8")

        res_copilot = self.run_helper("sync-settings")
        self.assertEqual(res_copilot.returncode, 0, res_copilot.stderr)
        self.assertFalse(claude_settings.exists())
        self.assertTrue(cw_file.is_file())
        cw_data = json.loads(cw_file.read_text(encoding="utf-8"))
        self.assertEqual(
            cw_data["folders"],
            [
                {"name": "workspace with spaces", "path": "."},
                {"name": "backend-api", "path": "../backend-api"},
            ],
        )
        meta = json.loads((self.workspace / ".adf" / "code-workspace.json").read_text(encoding="utf-8"))
        self.assertTrue(meta["created_by_adf"])
        self.assertEqual(meta["added_paths"], ["../backend-api"])

        # 3. Copilot single-repo / inside-only workspace: does not create .code-workspace when no repo is external
        cw_file.unlink()
        (self.workspace / ".adf" / "code-workspace.json").unlink()
        self.repos.write_text(
            yaml.safe_dump({"layout": "inside", "repos": [{"name": "app", "path": "app", "default_branch": "main"}]}),
            encoding="utf-8",
        )
        res_inside = self.run_helper("sync-settings")
        self.assertEqual(res_inside.returncode, 0, res_inside.stderr)
        self.assertFalse(cw_file.exists())


if __name__ == "__main__":
    unittest.main()
