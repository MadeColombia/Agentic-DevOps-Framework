"""Verify PR spec & findings comment rendering, sanitization, and local retention cleanup."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
RENDER_SCRIPT = ROOT / ".agents" / "skills" / "deliver" / "scripts" / "render_pr_spec_comment.py"


class RenderPrSpecCommentTests(unittest.TestCase):
    """Ensure task specs stay local in .adf/context/ and render clean PR comments."""

    def setUp(self):
        """Create an isolated workspace and product repo."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.workspace = base / "ws"
        self.product_repo = base / "payments-api"
        (self.workspace / "config").mkdir(parents=True)
        self.product_repo.mkdir(parents=True)

        (self.workspace / "config" / "execution.yaml").write_text(
            "specs:\n  post_pr_comment: true\n  local_retention_days: 180\n"
            "context:\n  directory: .adf/context\n",
            encoding="utf-8",
        )

    def run_renderer(self, *args: str) -> subprocess.CompletedProcess:
        """Run render_pr_spec_comment.py and return the completed process."""
        return subprocess.run(
            [sys.executable, str(RENDER_SCRIPT), "--workspace", str(self.workspace), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_renders_full_spec_findings_fixes_and_keep_in_mind_without_repo_writes(self):
        """Compile spec, assumptions, autonomous fixes, and caveats while scrubbing secrets & local paths."""
        secret = "ghp_" + "S" * 26
        task_dir = self.workspace / ".adf" / "context" / "tasks" / "ADF-301"
        task_dir.mkdir(parents=True)

        (task_dir / "context.md").write_text(
            "---\ntask_id: ADF-301\ntitle: Add webhook replay protection\nreadiness: READY\n---\n"
            "## Approved Assumptions\n"
            "| # | Assumption | Approved By | Date | Additional User Context |\n"
            "|---|---|---|---|---|\n"
            "| 1 | 5-minute timestamp window | Maria | 2026-12-23 | Matches Stripe convention |\n",
            encoding="utf-8",
        )
        (task_dir / "spec.md").write_text(
            "---\ntask_id: ADF-301\ntitle: Add webhook replay protection\n"
            "branch_name: feature/ADF-301\nbase_branch: main\n"
            "worktree_path: /Users/dev/secret-laptop/payments-api/.claude/worktrees/ADF-301\n"
            "approval_gate_1: APPROVED\napproved_by: Maria\n---\n\n"
            "## What Is Going to Change\nValidate X-Webhook-Timestamp and nonce cache.\n\n"
            "## Why It Needs to Change\nPrevent duplicate charge replays.\n\n"
            "## Proposed Implementation\n1. Add Redis SETNX nonce check in /Users/dev/secret-laptop/app.py\n\n"
            "## Risks & Open Notes\n- Ensure Redis TTL >= 300s in production; never leak " + secret + "\n",
            encoding="utf-8",
        )
        (task_dir / "progress.md").write_text(
            "---\ntask_id: ADF-301\nbranch: feature/ADF-301\nfix_attempts: 2\n"
            "fix_loop_bypassed: true\nfix_loop_bypass_approved_by: Maria\n"
            "current_phase: deliver\n---\n\n"
            "## Implementation Summary\nImplemented middleware and 8 unit tests.\n\n"
            "## Fix Loop Log\n"
            "| Attempt | Failure Observed | Root Cause | Autonomous / Approved Fix Applied | Re-test Result |\n"
            "|---|---|---|---|---|\n"
            "| 1 | Clock skew test failed | UTC vs naive datetime | Normalized to timezone.utc | Pass |\n\n"
            "## Context & Spec Alignment Check\n- Updated timeout constant from 180s to 300s.\n\n"
            "## Approved Documentation Updates\n"
            "| Document / Page | Source | Baseline | Action | Approved By |\n"
            "|---|---|---|---|---|\n"
            "| docs/webhooks.md | repo-docs | a1b2c3d | Updated | Maria |\n\n"
            "## Known Limitations & Unvalidated Items\n- Load testing above 10k RPS deferred to staging.\n",
            encoding="utf-8",
        )

        res = self.run_renderer("--task", "ADF-301")
        self.assertEqual(res.returncode, 0, res.stderr)
        comment = res.stdout

        # Contains full spec, findings, autonomous fixes, and things to keep in mind
        self.assertIn("Implementation Spec & Delivery Findings — `ADF-301`", comment)
        self.assertIn("Validate X-Webhook-Timestamp and nonce cache.", comment)
        self.assertIn("5-minute timestamp window", comment)
        self.assertIn("Clock skew test failed", comment)
        self.assertIn("attempt limit bypassed with user approval", comment)
        self.assertIn("Ensure Redis TTL >= 300s in production", comment)
        self.assertIn("Load testing above 10k RPS deferred to staging.", comment)
        self.assertIn("`docs/webhooks.md`", comment)

        # Zero secrets, zero local /Users/... paths, and zero files created in product repo
        self.assertNotIn(secret, comment)
        self.assertNotIn("/Users/dev/secret-laptop", comment)
        self.assertEqual(list(self.product_repo.iterdir()), [])

    def test_prune_local_cleans_only_expired_completed_local_tasks(self):
        """Clean completed local .adf/context/tasks/<id> >= 180 days old while keeping active ones."""
        tasks_root = self.workspace / ".adf" / "context" / "tasks"
        for tid, stage, stamp in (
            ("ADF-001", "COMPLETED", "2026-05-01T10:00:00Z"),
            ("ADF-002", "WAITING_FOR_INFO", "2026-04-01T10:00:00Z"),
            ("ADF-310", "DELIVERING", "2026-12-23T10:00:00Z"),
        ):
            p = tasks_root / tid / "spec.md"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(
                f"---\ntask_id: {tid}\ntitle: Task {tid}\ntask_stage: {stage}\n"
                f"completed_at: '{stamp}'\napproved_at: '{stamp}'\n---\n"
                "## What Is Going to Change\nChange.\n",
                encoding="utf-8",
            )

        res = self.run_renderer(
            "--task", "ADF-310", "--prune-local", "--now", "2026-12-23T12:00:00Z", "--json",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["pruned_local_tasks"], ["ADF-001"])
        self.assertFalse((tasks_root / "ADF-001").exists())
        self.assertTrue((tasks_root / "ADF-002").is_dir())
        self.assertTrue((tasks_root / "ADF-310").is_dir())


if __name__ == "__main__":
    unittest.main()
