"""Verify surgical framework uninstall, project preservation, runtime keep options, and human gate."""

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / ".agents"
PREPARE_SCRIPT = PLUGIN / "skills" / "setup" / "scripts" / "prepare_workspace.py"
UNINSTALL_SCRIPT = PLUGIN / "skills" / "setup" / "scripts" / "uninstall_workspace.py"


def load_module(name: str, path: Path):
    """Import a script module directly."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UninstallWorkspaceTests(unittest.TestCase):
    """Ensure uninstall never deletes project files and enforces the out-of-band human gate."""

    def setUp(self):
        """Prepare a single-repo Git project containing both project files and framework files."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "product repo"
        self.workspace.mkdir()
        subprocess.run(["git", "init", "-b", "main", str(self.workspace)], capture_output=True, check=True)
        subprocess.run(["git", "-C", str(self.workspace), "config", "user.email", "t@example.com"], check=True)
        subprocess.run(["git", "-C", str(self.workspace), "config", "user.name", "Tester"], check=True)

        # Real project files that must NEVER be deleted
        (self.workspace / "src").mkdir()
        (self.workspace / "src" / "main.py").write_text("print('hello')\n", encoding="utf-8")
        (self.workspace / "docs").mkdir()
        (self.workspace / "docs" / "guide.md").write_text("# Guide\n", encoding="utf-8")
        (self.workspace / ".vscode").mkdir()
        (self.workspace / ".vscode" / "settings.json").write_text('{"editor.tabSize": 2}\n', encoding="utf-8")
        (self.workspace / ".git" / "info" / "exclude").write_text("# project-exclude\n*.log\n", encoding="utf-8")

        self.prepare = load_module("prepare_workspace", PREPARE_SCRIPT)
        self.uninstall = load_module("uninstall_workspace", UNINSTALL_SCRIPT)

        plan, desired = self.prepare.make_plan(
            self.workspace, PLUGIN, "single-repo", ("claude-code", "github-copilot"), False,
            hook_repos=(str(self.workspace),),
        )
        self.prepare.apply_plan(self.workspace, plan, desired)

        # Create uploaded project spec/context & local .adf/context task state
        (self.workspace / "docs" / "specs").mkdir(parents=True, exist_ok=True)
        (self.workspace / "docs" / "specs" / "US-100-login.md").write_text("# Promoted Spec\n", encoding="utf-8")
        (self.workspace / "context").mkdir(parents=True, exist_ok=True)
        (self.workspace / "context" / "repo-context.md").write_text("# Uploaded Repo Context\n", encoding="utf-8")
        (self.workspace / ".adf" / "context" / "tasks" / "US-100").mkdir(parents=True, exist_ok=True)
        (self.workspace / ".adf" / "context" / "tasks" / "US-100" / "context.md").write_text("local task\n", encoding="utf-8")

    def test_surgical_uninstall_preserves_project_files_and_edits_shared_configs(self):
        """Remove framework files/entries while keeping custom MCPs, settings, ignores, and project code."""
        # Repurpose requirements.txt with project dependencies -> must be preserved!
        (self.workspace / "requirements.txt").write_text("fastapi==0.115.0\n", encoding="utf-8")

        # Shared MCP config with both a framework server and a custom project server
        (self.workspace / ".mcp.json").write_text(
            json.dumps({
                "mcpServers": {
                    "github": {"type": "http", "url": "https://api.githubcopilot.com/mcp/"},
                    "postgres": {"type": "stdio", "command": "npx", "args": ["pg-mcp"]},
                }
            }, indent=2) + "\n",
            encoding="utf-8",
        )
        (self.workspace / ".vscode" / "mcp.json").write_text(
            json.dumps({
                "servers": {
                    "atlassian": {"type": "http", "url": "https://mcp.atlassian.com/v2/mcp"},
                }
            }, indent=2) + "\n",
            encoding="utf-8",
        )

        # Modified .claude/settings.json with both framework rules and custom project settings
        (self.workspace / "config" / "repos.yaml").write_text(
            'layout: "single-repo"\nrepos:\n  - name: "app"\n    path: "../sibling"\n', encoding="utf-8"
        )
        settings = json.loads((self.workspace / ".claude" / "settings.json").read_text(encoding="utf-8"))
        settings["model"] = "claude-opus"
        settings["permissions"]["allow"] = ["Bash(pytest:*)"]
        settings["permissions"]["additionalDirectories"] = ["../sibling", "../my-custom-dir"]
        (self.workspace / ".claude" / "settings.json").write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")

        # Framework-generated Copilot multi-root .code-workspace file -> deleted cleanly on full uninstall
        cw_path = self.workspace / "product repo.code-workspace"
        cw_path.write_text(
            json.dumps({
                "folders": [{"name": "product repo", "path": "."}, {"name": "app", "path": "../sibling"}],
                "settings": {},
            }, indent=2) + "\n",
            encoding="utf-8",
        )
        (self.workspace / ".adf" / "code-workspace.json").write_text(
            json.dumps({"path": "product repo.code-workspace", "created_by_adf": True, "added_paths": ["../sibling"]}) + "\n",
            encoding="utf-8",
        )

        plan, edited = self.uninstall.build_uninstall_plan(self.workspace, ())
        self.uninstall.execute_uninstall(self.workspace, plan, edited)

        # Project files, uploaded repo context & uploaded specs are 100% preserved
        self.assertTrue((self.workspace / "src" / "main.py").is_file())
        self.assertTrue((self.workspace / "docs" / "guide.md").is_file())
        self.assertTrue((self.workspace / "docs" / "specs" / "US-100-login.md").is_file())
        self.assertTrue((self.workspace / "context" / "repo-context.md").is_file())
        self.assertTrue((self.workspace / ".vscode" / "settings.json").is_file())
        self.assertEqual((self.workspace / "requirements.txt").read_text(encoding="utf-8"), "fastapi==0.115.0\n")

        # Shared files were surgically edited rather than erased
        mcp_after = json.loads((self.workspace / ".mcp.json").read_text(encoding="utf-8"))
        self.assertEqual(list(mcp_after["mcpServers"].keys()), ["postgres"])
        self.assertFalse((self.workspace / ".vscode" / "mcp.json").exists())

        claude_after = json.loads((self.workspace / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_after["model"], "claude-opus")
        self.assertEqual(claude_after["permissions"]["allow"], ["Bash(pytest:*)"])
        self.assertEqual(claude_after["permissions"]["additionalDirectories"], ["../my-custom-dir"])
        self.assertNotIn("deny", claude_after["permissions"])

        exclude_after = (self.workspace / ".git" / "info" / "exclude").read_text(encoding="utf-8")
        self.assertIn("*.log", exclude_after)
        self.assertNotIn("BEGIN Agentic DevOps Framework", exclude_after)

        # Pure framework artifacts & hooks are completely gone (including .adf/context and generated .code-workspace)
        for removed in ("CLAUDE.md", "AGENTS.md", ".github/copilot-instructions.md", "product repo.code-workspace", "config", "scripts", ".adf"):
            self.assertFalse((self.workspace / removed).exists(), removed)
        self.assertFalse((self.workspace / ".git" / "hooks" / "pre-commit").exists())
        self.assertFalse((self.workspace / ".git" / "hooks" / "pre-push").exists())

    def test_code_workspace_surgical_edit_and_copilot_keep(self):
        """Preserve custom settings/folders in .code-workspace or keep it completely with --keep-runtimes github-copilot."""
        cw_path = self.workspace / "product repo.code-workspace"
        cw_path.write_text(
            json.dumps({
                "folders": [
                    {"name": "product repo", "path": "."},
                    {"name": "app", "path": "../sibling"},
                    {"name": "my-shared-lib", "path": "../my-shared-lib"},
                ],
                "settings": {"editor.formatOnSave": True},
            }, indent=2) + "\n",
            encoding="utf-8",
        )
        (self.workspace / ".adf" / "code-workspace.json").write_text(
            json.dumps({"path": "product repo.code-workspace", "created_by_adf": True, "added_paths": ["../sibling"]}) + "\n",
            encoding="utf-8",
        )
        # 1. Keeping github-copilot preserves the .code-workspace untouched
        plan_keep, _ = self.uninstall.build_uninstall_plan(self.workspace, ("github-copilot",))
        self.assertTrue(any("product repo.code-workspace: kept" in item for item in plan_keep["preserved"]))

        # 2. Full uninstall edits .code-workspace rather than deleting it because user added a folder & setting
        plan_edit, edited = self.uninstall.build_uninstall_plan(self.workspace, ())
        self.uninstall.execute_uninstall(self.workspace, plan_edit, edited)
        self.assertTrue(cw_path.is_file())
        after_cw = json.loads(cw_path.read_text(encoding="utf-8"))
        self.assertEqual(after_cw["folders"], [{"name": "my-shared-lib", "path": "../my-shared-lib"}])
        self.assertEqual(after_cw["settings"], {"editor.formatOnSave": True})

    def test_keep_runtimes_preserves_selected_runtime_and_mcp_files(self):
        """Allow keeping Claude Code or GitHub Copilot runtime/MCP files while deleting the framework."""
        (self.workspace / ".mcp.json").write_text(
            '{"mcpServers": {"atlassian": {"type": "http", "url": "https://mcp.atlassian.com/v2/mcp"}}}\n',
            encoding="utf-8",
        )
        plan, edited = self.uninstall.build_uninstall_plan(self.workspace, ("claude-code",))
        self.uninstall.execute_uninstall(self.workspace, plan, edited)

        self.assertTrue((self.workspace / "CLAUDE.md").is_file())
        self.assertTrue((self.workspace / "AGENTS.md").is_file())
        self.assertTrue((self.workspace / ".claude" / "settings.json").is_file())
        self.assertTrue((self.workspace / ".claude" / "skills" / "setup" / "SKILL.md").is_file())
        self.assertTrue((self.workspace / ".mcp.json").is_file())
        self.assertFalse((self.workspace / ".github" / "copilot-instructions.md").exists())
        self.assertFalse((self.workspace / "config").exists())
        self.assertFalse((self.workspace / ".adf").exists())

    def test_strict_human_gate_blocks_unattended_or_cancelled_apply(self):
        """Reject --yes/--force flags, stale hashes, cancelled dialogs, and unattended subprocess calls."""
        # 1. No --yes or --force bypass flag exists
        for forbidden in ("--yes", "--force", "--confirmed"):
            res = subprocess.run(
                [sys.executable, str(UNINSTALL_SCRIPT), "--workspace", str(self.workspace), forbidden],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(res.returncode, 0)

        # 2. Preview generates preview_hash without deleting anything
        preview = subprocess.run(
            [sys.executable, str(UNINSTALL_SCRIPT), "--workspace", str(self.workspace)],
            capture_output=True, text=True, check=True,
        )
        preview_hash = json.loads(preview.stdout)["preview_hash"]
        self.assertTrue((self.workspace / "AGENTS.md").is_file())

        # 3. Cancelled human dialog aborts with exit 2 and deletes nothing
        with mock.patch.object(sys, "argv", ["uninstall_workspace.py", "--workspace", str(self.workspace), "--apply", preview_hash]), \
             mock.patch.object(self.uninstall, "require_human_confirmation", return_value=(False, "user clicked Cancel")):
            self.assertEqual(self.uninstall.main(), 2)
        self.assertTrue((self.workspace / "AGENTS.md").is_file())

        # 4. Unattended agent call without GUI or controlling TTY fails closed with exit 3
        with mock.patch.object(sys, "argv", ["uninstall_workspace.py", "--workspace", str(self.workspace), "--apply", preview_hash]), \
             mock.patch.object(self.uninstall, "require_human_confirmation", side_effect=RuntimeError("no human gate")):
            self.assertEqual(self.uninstall.main(), 3)
        self.assertTrue((self.workspace / "AGENTS.md").is_file())

        # 5. Confirmed human dialog succeeds (exit 0) and removes framework files
        with mock.patch.object(sys, "argv", ["uninstall_workspace.py", "--workspace", str(self.workspace), "--apply", preview_hash]), \
             mock.patch.object(self.uninstall, "require_human_confirmation", return_value=(True, "native OS dialog")):
            self.assertEqual(self.uninstall.main(), 0)
        self.assertFalse((self.workspace / "AGENTS.md").exists())
        self.assertTrue((self.workspace / "src" / "main.py").is_file())


if __name__ == "__main__":
    unittest.main()
