"""Verify adaptive repo docs/context spec publishing and >6-month retention cleanup."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PRUNE_SCRIPT = ROOT / ".agents" / "skills" / "deliver" / "scripts" / "prune_specs.py"


class PruneSpecsTests(unittest.TestCase):
    """Test adaptive folder selection, spec publishing, and 180-day PR comment cleanup."""

    def setUp(self):
        """Create a temporary workspace with two product repos (one with docs/, one without)."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.workspace = base / "ws"
        self.repo_with_docs = base / "repo-docs-app"
        self.repo_no_docs = base / "repo-bare-app"
        (self.workspace / "config").mkdir(parents=True)

        for repo in (self.repo_with_docs, self.repo_no_docs):
            repo.mkdir(parents=True)
            subprocess.run(["git", "init", "-b", "main", str(repo)],
                           capture_output=True, text=True, check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.email", "t@example.com"],
                           capture_output=True, text=True, check=True)
            subprocess.run(["git", "-C", str(repo), "config", "user.name", "Tester"],
                           capture_output=True, text=True, check=True)

        # repo_with_docs already has its own docs/ folder
        (self.repo_with_docs / "docs").mkdir()
        (self.repo_with_docs / "docs" / "architecture.md").write_text("# Arch\n", encoding="utf-8")

        (self.workspace / "config" / "execution.yaml").write_text(
            "specs:\n  promote_on_deliver: true\n  directory: specs\n  retention_days: 180\n"
            "context:\n  directory: .adf/context\n",
            encoding="utf-8",
        )
        (self.workspace / "config" / "repos.yaml").write_text(
            "layout: alongside\nrepos:\n"
            "  - name: repo-docs-app\n    path: ../repo-docs-app\n    default_branch: main\n"
            "  - name: repo-bare-app\n    path: ../repo-bare-app\n    default_branch: main\n",
            encoding="utf-8",
        )

    def run_prune(self, *args: str) -> dict:
        """Execute prune_specs.py and parse its JSON response."""
        res = subprocess.run(
            [sys.executable, str(PRUNE_SCRIPT), "--workspace", str(self.workspace), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr + res.stdout)
        return json.loads(res.stdout)

    def write_local_spec(self, task_id: str, repo_name: str, title: str) -> None:
        """Write an approved in-flight local spec inside .adf/context/tasks/<id>/spec.md."""
        path = self.workspace / ".adf" / "context" / "tasks" / task_id / "spec.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\ntask_id: {task_id}\ntitle: {title}\ntask_stage: DELIVERING\n"
            f"repo: {repo_name}\nbase_branch: main\nbranch_name: feature/{task_id}\n"
            f"worktree_path: /Users/dev/local-machine-path/{task_id}\n"
            "approval_gate_1: APPROVED\napproved_by: Alice\napproved_at: '2026-12-20T10:00:00Z'\n"
            "---\n\n> **Approval Gate 1**: Do not edit code until APPROVED.\n\n"
            "## What Is Going to Change\nAdd OAuth callback handler.\n\n"
            "## Blocking Questions & Tracker Thread\n- Temporary waiting note\n",
            encoding="utf-8",
        )

    def test_adapts_to_existing_docs_vs_context_and_strips_local_fields(self):
        """Use docs/specs when docs/ exists, and context/specs when no docs/ exists."""
        self.write_local_spec("ADF-201", "repo-docs-app", "OAuth callback")
        out_docs = self.run_prune(
            "--repo", "repo-docs-app", "--publish-task", "ADF-201",
            "--now", "2026-12-23T12:00:00Z", "--apply",
        )
        self.assertEqual(out_docs["repo_context_dir"], "docs")
        self.assertEqual(out_docs["repo_specs_dir"], "docs/specs")
        self.assertEqual(out_docs["published_spec"], "docs/specs/ADF-201.md")
        self.assertFalse((self.repo_with_docs / "context").exists())

        uploaded = (self.repo_with_docs / "docs" / "specs" / "ADF-201.md").read_text(encoding="utf-8")
        self.assertIn("task_stage: COMPLETED", uploaded)
        self.assertIn("completed_at: '2026-12-23T12:00:00Z'", uploaded)
        self.assertNotIn("worktree_path", uploaded)
        self.assertNotIn("/Users/dev/local-machine-path", uploaded)
        self.assertNotIn("Blocking Questions & Tracker Thread", uploaded)

        # Repo without docs/ uses context/specs/
        self.write_local_spec("ADF-202", "repo-bare-app", "Webhook retry")
        out_bare = self.run_prune(
            "--repo", "repo-bare-app", "--publish-task", "ADF-202",
            "--now", "2026-12-23T12:00:00Z", "--apply",
        )
        self.assertEqual(out_bare["repo_context_dir"], "context")
        self.assertEqual(out_bare["repo_specs_dir"], "context/specs")
        self.assertTrue((self.repo_no_docs / "context" / "specs" / "ADF-202.md").is_file())

    def test_six_month_cleanup_deletes_only_expired_completed_specs_with_pr_comment(self):
        """Delete COMPLETED specs >=180 days old via git rm, keep active/recent ones, write zero archive files."""
        specs_dir = self.repo_with_docs / "docs" / "specs"
        specs_dir.mkdir(parents=True, exist_ok=True)

        # 1. Expired COMPLETED spec (210 days old, tracked in Git) -> MUST be deleted
        old_spec = specs_dir / "ADF-010.md"
        old_spec.write_text(
            "---\ntask_id: ADF-010\ntitle: Legacy billing sync\ntask_stage: COMPLETED\n"
            "completed_at: '2026-05-27T10:00:00Z'\n---\n# Old\n",
            encoding="utf-8",
        )
        # 2. Recent COMPLETED spec (60 days old) -> MUST be kept
        recent_spec = specs_dir / "ADF-090.md"
        recent_spec.write_text(
            "---\ntask_id: ADF-090\ntitle: Recent checkout polish\ntask_stage: COMPLETED\n"
            "completed_at: '2026-10-24T10:00:00Z'\n---\n# Recent\n",
            encoding="utf-8",
        )
        # 3. Very old WAITING_FOR_INFO spec (250 days old, NOT completed) -> MUST be kept
        waiting_spec = specs_dir / "ADF-005.md"
        waiting_spec.write_text(
            "---\ntask_id: ADF-005\ntitle: Still waiting on legal\ntask_stage: WAITING_FOR_INFO\n"
            "approved_at: '2026-04-01T10:00:00Z'\n---\n# Waiting\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "-C", str(self.repo_with_docs), "add", "."],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(self.repo_with_docs), "commit", "-m", "chore: seed specs"],
                       capture_output=True, text=True, check=True)

        # Seed an expired local completed task in .adf/context/tasks/ADF-010
        local_old = self.workspace / ".adf" / "context" / "tasks" / "ADF-010" / "spec.md"
        local_old.parent.mkdir(parents=True, exist_ok=True)
        local_old.write_text(
            "---\ntask_id: ADF-010\ntask_stage: COMPLETED\ncompleted_at: '2026-05-27T10:00:00Z'\n---\n",
            encoding="utf-8",
        )

        self.write_local_spec("ADF-210", "repo-docs-app", "New feature")
        result = self.run_prune(
            "--repo", "repo-docs-app", "--publish-task", "ADF-210",
            "--now", "2026-12-23T12:00:00Z", "--apply",
        )

        self.assertEqual([item["task_id"] for item in result["deleted_repo_specs"]], ["ADF-010"])
        self.assertEqual(result["pruned_local_tasks"], ["ADF-010"])
        self.assertFalse(old_spec.exists())
        self.assertFalse(local_old.parent.exists())
        self.assertTrue(recent_spec.exists())
        self.assertTrue(waiting_spec.exists())
        self.assertTrue((specs_dir / "ADF-210.md").is_file())

        # Zero archive/tombstone files saved in repo
        self.assertEqual(
            sorted(p.name for p in specs_dir.iterdir()),
            ["ADF-005.md", "ADF-090.md", "ADF-210.md"],
        )
        self.assertIn("ADF-010", result["pr_comment_markdown"])
        self.assertIn("Legacy billing sync", result["pr_comment_markdown"])


if __name__ == "__main__":
    unittest.main()
