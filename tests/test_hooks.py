"""Behavioral tests for safe policy-hook installation and enforcement."""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / ".agents"
SCRIPT = PLUGIN / "skills" / "setup" / "scripts" / "prepare_workspace.py"
sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location("prepare_workspace", SCRIPT)
prepare_workspace = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(prepare_workspace)


class HookTests(unittest.TestCase):
    """Install hooks into temporary repositories and run real Git commands."""

    def setUp(self):
        """Create a prepared workspace with an approved task and a product repo."""
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        base = Path(self.temporary.name)
        self.workspace = base / "workspace with spaces"
        self.workspace.mkdir()
        self.env = {key: value for key, value in os.environ.items() if not key.startswith("ADF_")}
        self.env["GIT_TERMINAL_PROMPT"] = "0"
        self.app = self.make_repo(self.workspace / "workspace" / "app")
        self.remote = base / "remote.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(self.remote)],
                       capture_output=True, env=self.env, check=True)
        self.git(self.app, "remote", "add", "origin", str(self.remote))
        plan = self.prepare(["workspace/app"])
        self.assertEqual([item["action"] for item in plan["hooks"]], ["create", "create"])
        python = self.workspace / ".adf" / "venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_bytes(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n'.encode("utf-8"))
        python.chmod(0o755)
        task = self.workspace / ".adf" / "context" / "tasks" / "US-201"
        task.mkdir(parents=True)
        (task / "context.md").write_text("---\nreadiness: READY\n---\n", encoding="utf-8")
        (task / "spec.md").write_text(
            '---\napproval_gate_1: APPROVED\napproved_by: "alice"\n---\n', encoding="utf-8"
        )

    def git(self, repo, *args, check=True):
        """Run Git in a repository and return the completed process."""
        result = subprocess.run(["git", "-C", str(repo), *args], text=True,
                                capture_output=True, env=self.env, check=False)
        if check:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def make_repo(self, path):
        """Create a repository on main with one commit."""
        path.mkdir(parents=True)
        subprocess.run(["git", "init", "-b", "main", str(path)], capture_output=True, env=self.env, check=True)
        self.git(path, "config", "user.email", "test@example.com")
        self.git(path, "config", "user.name", "Test User")
        self.git(path, "config", "commit.gpgsign", "false")
        (path / "README.md").write_text("init\n", encoding="utf-8")
        self.git(path, "add", "README.md")
        self.git(path, "commit", "-m", "init")
        return path

    def prepare(self, repos, refresh=False):
        """Preview, apply, and verify preparation with the requested hook targets."""
        plan, desired = prepare_workspace.make_plan(
            self.workspace, PLUGIN, "inside", ("github-copilot",), refresh, tuple(repos)
        )
        prepare_workspace.apply_plan(self.workspace, plan, desired)
        prepare_workspace.verify_prepared(self.workspace, plan)
        return plan

    def commit(self, name, branch):
        """Try to commit a new file on a branch and return the result."""
        self.git(self.app, "checkout", "-B", branch, "main")
        (self.app / name).write_text("change\n", encoding="utf-8")
        self.git(self.app, "add", name)
        return self.git(self.app, "commit", "-m", f"change {name}", check=False)

    def test_hooks_enforce_branch_and_approval_policies(self):
        """Real commits and pushes are blocked unless the policy allows them."""
        blocked = self.commit("a.txt", "main")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("protected branch", blocked.stderr)
        blocked = self.commit("b.txt", "feature/US-999-unapproved")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("pre-commit blocked", blocked.stderr)
        self.assertEqual(self.commit("c.txt", "feature/US-201-approved").returncode, 0)
        self.assertEqual(self.git(self.app, "push", "origin", "feature/US-201-approved", check=False).returncode, 0)
        self.git(self.app, "checkout", "main")
        self.assertNotEqual(self.git(self.app, "push", "origin", "main", check=False).returncode, 0)

    def test_hooks_fail_closed_without_framework_python(self):
        """A missing managed interpreter blocks commits instead of skipping policy."""
        (self.workspace / ".adf" / "venv" / "bin" / "python").unlink()
        result = self.commit("d.txt", "feature/US-201-approved")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Python environment not found", result.stderr)

    def test_shims_are_workspace_owned_and_rerun_is_idempotent(self):
        """Shims never reference the plugin, and a repeated run changes nothing."""
        for name in ("pre-commit", "pre-push"):
            text = (self.app / ".git" / "hooks" / name).read_text(encoding="utf-8")
            self.assertIn(self.workspace.as_posix(), text)
            self.assertNotIn(PLUGIN.as_posix(), text)
        plan = self.prepare(["workspace/app"])
        self.assertEqual([item["action"] for item in plan["hooks"]], ["unchanged", "unchanged"])
        self.assertEqual(plan["managed_state_action"], "none")

    def test_existing_integrations_are_preserved_and_reported(self):
        """Foreign, edited, configured, and legacy hooks are never overwritten silently."""
        hooks = self.app / ".git" / "hooks"
        foreign = self.make_repo(self.workspace / "workspace" / "foreign")
        foreign_hook = foreign / ".git" / "hooks" / "pre-commit"
        foreign_hook.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")
        managed = self.make_repo(self.workspace / "workspace" / "managed")
        configured = self.make_repo(self.workspace / "workspace" / "configured")
        self.git(configured, "config", "core.hooksPath", ".husky")
        legacy = self.make_repo(self.workspace / "workspace" / "legacy")
        legacy_hook = legacy / ".git" / "hooks" / "pre-commit"
        legacy_text = "#!/usr/bin/env bash\n# Agentic DevOps Framework hook shim (pre-commit)\nexit 0\n"
        legacy_hook.write_text(legacy_text, encoding="utf-8")
        plan = self.prepare([
            "workspace/foreign", "workspace/managed", "workspace/configured",
            "workspace/legacy", "workspace/missing", "workspace",
        ])
        actions = {(Path(item["repo"]).name, item["hook"]): item for item in plan["hooks"]}
        self.assertEqual(actions[("foreign", "pre-commit")]["action"], "skip")
        self.assertEqual(foreign_hook.read_text(encoding="utf-8"), "#!/bin/sh\necho custom\n")
        self.assertEqual(actions[("foreign", "pre-push")]["action"], "create")
        self.assertEqual(actions[("managed", "pre-commit")]["action"], "create")
        self.assertEqual(actions[("configured", "*")]["action"], "skip")
        self.assertIn("core.hooksPath", actions[("configured", "*")]["reason"])
        self.assertFalse((configured / ".git" / "hooks" / "pre-commit").exists())
        self.assertEqual(actions[("legacy", "pre-commit")]["action"], "skip")
        self.assertEqual(legacy_hook.read_text(encoding="utf-8"), legacy_text)
        self.assertEqual(actions[("missing", "*")]["action"], "skip")
        self.assertEqual(actions[("workspace", "*")]["action"], "skip")
        edited = hooks / "pre-commit"
        edited.write_text(edited.read_text(encoding="utf-8") + "# local edit\n", encoding="utf-8")
        plan = self.prepare(["workspace/app"], refresh=True)
        self.assertEqual(
            {item["hook"]: item["action"] for item in plan["hooks"]},
            {"pre-commit": "skip", "pre-push": "unchanged"},
        )
        self.assertIn("local changes", plan["hooks"][0]["reason"])
        self.assertTrue(edited.read_text(encoding="utf-8").endswith("# local edit\n"))

    def test_hooks_enforce_policies_across_all_four_layouts_and_apostrophe_paths(self):
        """Verify portable Git hooks enforce branch and Gate 1 rules in inside, alongside, single-repo, and custom."""
        base = Path(self.temporary.name) / "team's multi-layout check"
        base.mkdir()
        for layout in ("inside", "alongside", "single-repo", "custom"):
            with self.subTest(layout=layout):
                slot = base / layout
                slot.mkdir()
                if layout == "inside":
                    ws = slot / "coord"
                    ws.mkdir()
                    repo = self.make_repo(ws / "workspace" / "service")
                elif layout == "alongside":
                    ws = slot / "coord"
                    ws.mkdir()
                    repo = self.make_repo(slot / "sibling-service")
                elif layout == "single-repo":
                    ws = self.make_repo(slot / "product-repo")
                    repo = ws
                else:
                    ws = slot / "custom-coord"
                    ws.mkdir()
                    repo = self.make_repo(slot / "external" / "custom-service")

                plan, desired = prepare_workspace.make_plan(
                    ws, PLUGIN, layout, ("github-copilot",), False, (str(repo),)
                )
                self.assertEqual([item["action"] for item in plan["hooks"]], ["create", "create"])
                prepare_workspace.apply_plan(ws, plan, desired)
                py_shim = ws / ".adf" / "venv" / "bin" / "python"
                py_shim.parent.mkdir(parents=True, exist_ok=True)
                py_shim.write_bytes(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "$@"\n'.encode("utf-8"))
                py_shim.chmod(0o755)

                task = ws / ".adf" / "context" / "tasks" / "US-300"
                task.mkdir(parents=True)
                (task / "context.md").write_text("---\nreadiness: READY\n---\n", encoding="utf-8")
                (task / "spec.md").write_text(
                    '---\napproval_gate_1: APPROVED\napproved_by: "bob"\n---\n', encoding="utf-8"
                )

                # Direct commit on protected main is blocked
                (repo / "m.txt").write_text("x\n", encoding="utf-8")
                self.git(repo, "add", "m.txt")
                blocked_main = self.git(repo, "commit", "-m", "main edit", check=False)
                self.assertNotEqual(blocked_main.returncode, 0)
                self.assertIn("protected branch", blocked_main.stderr)
                self.git(repo, "reset", "--hard", "HEAD")

                # Approved task branch commit passes
                self.git(repo, "checkout", "-B", "feature/US-300-ok", "main")
                (repo / "ok.txt").write_text("ok\n", encoding="utf-8")
                self.git(repo, "add", "ok.txt")
                allowed = self.git(repo, "commit", "-m", "approved change", check=False)
                self.assertEqual(allowed.returncode, 0, allowed.stderr)


    def test_pre_commit_blocks_visual_evidence_media_while_allowing_product_assets(self):
        """Reject committing captured task evidence screenshots/videos while allowing normal product images."""
        ev_dir = self.workspace / ".adf" / "context" / "tasks" / "US-201" / "evidence"
        ev_dir.mkdir(parents=True, exist_ok=True)
        evidence_png = b"\x89PNG\r\n\x1a\nunique-task-before-screenshot-bytes"
        (ev_dir / "before.png").write_bytes(evidence_png)

        self.git(self.app, "checkout", "-B", "feature/US-201-ui", "main")
        # Attempting to copy and commit the evidence screenshot into the repo must be blocked
        (self.app / "screenshots_before.png").write_bytes(evidence_png)
        self.git(self.app, "add", "screenshots_before.png")
        blocked = self.git(self.app, "commit", "-m", "bad: commit evidence screenshot", check=False)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("must never be committed", blocked.stderr)
        self.git(self.app, "reset", "--hard", "HEAD")
        (self.app / "screenshots_before.png").unlink(missing_ok=True)

        # Normal product images with different bytes still commit cleanly
        (self.app / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\nlegitimate-product-brand-logo")
        self.git(self.app, "add", "logo.png")
        allowed = self.git(self.app, "commit", "-m", "feat: add brand logo", check=False)
        self.assertEqual(allowed.returncode, 0, allowed.stderr)


if __name__ == "__main__":
    unittest.main()
