"""Verify step-by-step setup state persistence, pre-apply draft isolation, and inference."""

import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".agents" / "skills" / "setup" / "scripts" / "setup_state.py"


def load_module():
    """Load setup_state.py cleanly for direct unit testing."""
    spec = importlib.util.spec_from_file_location("setup_state", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SetupStateTests(unittest.TestCase):
    """Test pre-apply drafts, post-apply promotion, secret rejection, and reset."""

    def setUp(self):
        """Create isolated workspace and draft directories."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.workspace = base / "target workspace"
        self.workspace.mkdir()
        self.drafts = base / "drafts"
        self.env_patch = mock.patch.dict(os.environ, {"ADF_SETUP_DRAFT_DIR": str(self.drafts)}, clear=False)
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.state = load_module()

    def test_pre_apply_steps_use_draft_and_leave_workspace_untouched(self):
        """Saving Stage A steps before apply writes zero files inside the workspace."""
        fresh = self.state.inspect_state(self.workspace)
        self.assertEqual(fresh["status"], "fresh")
        self.assertEqual(fresh["next_step"], "target_selected")

        self.state.save_step(self.workspace, "target_selected")
        saved = self.state.save_step(
            self.workspace,
            "layout_selected",
            extra_data={"layout": "custom", "custom_repo_paths": ["/tmp/repo-a"]},
        )
        self.assertEqual(saved["storage"], "draft")
        self.assertEqual(list(self.workspace.iterdir()), [])

        inspected = self.state.inspect_state(self.workspace)
        self.assertEqual(inspected["status"], "incomplete")
        self.assertEqual(inspected["completed_steps"], ["target_selected", "layout_selected"])
        self.assertEqual(inspected["next_step"], "runtimes_selected")
        self.assertEqual(inspected["next_question"], "Q3")
        self.assertEqual(inspected["data"]["layout"], "custom")

    def test_post_apply_promotes_draft_to_workspace_and_completes(self):
        """Once workspace_prepared runs, state moves into .adf/setup-state.json and draft is deleted."""
        self.state.save_step(self.workspace, "target_selected")
        self.state.save_step(self.workspace, "layout_selected", extra_data={"layout": "inside"})
        draft_file = self.state.draft_path(self.workspace)
        self.assertTrue(draft_file.is_file())

        adf_dir = self.workspace / ".adf"
        adf_dir.mkdir()
        (adf_dir / "managed-files.json").write_text('{"version": 1, "status": "ready", "layout": "inside", "files": {}}', encoding="utf-8")

        promoted = self.state.save_step(self.workspace, "workspace_prepared")
        self.assertEqual(promoted["storage"], "workspace")
        self.assertFalse(draft_file.exists())
        self.assertTrue((adf_dir / "setup-state.json").is_file())

        done = self.state.save_step(self.workspace, "framework_ready")
        self.assertEqual(done["status"], "complete")
        self.assertIsNone(done["next_step"])

        reset = self.state.reset_state(self.workspace)
        self.assertEqual(reset["status"], "reset")
        self.assertFalse((adf_dir / "setup-state.json").exists())

    def test_rejects_secrets_and_infers_existing_prepared_workspaces(self):
        """Block credentials in state data and infer state when setup-state.json is absent."""
        with self.assertRaisesRegex(ValueError, "credentials"):
            self.state.save_step(self.workspace, "providers_configured", extra_data={"token": "ghp_secret123456"})

        adf_dir = self.workspace / ".adf"
        adf_dir.mkdir()
        (adf_dir / "managed-files.json").write_text(
            json.dumps({"version": 1, "status": "ready", "layout": "single-repo", "files": {"CLAUDE.md": "a" * 64}}),
            encoding="utf-8",
        )
        inferred = self.state.inspect_state(self.workspace)
        self.assertEqual(inferred["status"], "incomplete")
        self.assertEqual(inferred["next_step"], "tracker_selected")
        self.assertEqual(inferred["next_question"], "Q7")

        config_dir = self.workspace / "config"
        config_dir.mkdir()
        (config_dir / "providers.yaml").write_text('issue_tracker:\n  type: "jira"\n', encoding="utf-8")
        (config_dir / "repos.yaml").write_text('layout: "single-repo"\nrepos:\n  - name: "app"\n', encoding="utf-8")
        completed = self.state.inspect_state(self.workspace)
        self.assertEqual(completed["status"], "complete")

    def test_pending_mcps_blocks_premature_completion_and_resumes_at_q12(self):
        """An MCP deferred during Q12 keeps setup incomplete and points re-runs back to Q12."""
        adf_dir = self.workspace / ".adf"
        adf_dir.mkdir()
        (adf_dir / "managed-files.json").write_text('{"version": 1, "status": "ready", "layout": "inside", "files": {}}', encoding="utf-8")
        for step in self.state.STEPS[:-1]:
            extra = {"pending_mcps": ["atlassian"]} if step == "mcp_configured" else None
            self.state.save_step(self.workspace, step, extra_data=extra)
        blocked = self.state.save_step(self.workspace, "framework_ready", explicit_status="complete")
        self.assertEqual(blocked["status"], "incomplete")
        self.assertEqual(blocked["next_step"], "mcp_configured")
        self.assertEqual(blocked["next_question"], "Q12")
        self.assertEqual(blocked["pending_mcps"], ["atlassian"])

        resolved = self.state.save_step(self.workspace, "mcp_configured", extra_data={"pending_mcps": []}, explicit_status="complete")
        self.assertEqual(resolved["status"], "complete")
        self.assertIsNone(resolved["next_question"])


if __name__ == "__main__":
    unittest.main()
