"""Behavioral tests for Python-backed approval and evidence gates."""

import os
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class GateTests(unittest.TestCase):
    """Run gate commands against isolated configuration and task state."""

    def setUp(self):
        """Create a minimal valid approved task."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.config = root / "config"
        self.context = root / "context"
        self.task = self.context / "tasks" / "ADF-1"
        self.config.mkdir()
        self.task.mkdir(parents=True)
        (self.config / "execution.yaml").write_text(
            "approvals:\n  plan_before_code: true\n  before_pr: true\n"
            "git:\n  protect_default_branch: true\nfix_loop:\n  max_attempts: 3\n",
            encoding="utf-8",
        )
        (self.config / "evidence.yaml").write_text(
            "required:\n  - tests_passed\n  - lint_passed\n", encoding="utf-8"
        )
        (self.config / "repos.yaml").write_text(
            "repos:\n  - name: app\n    default_branch: develop\n", encoding="utf-8"
        )
        self.write_task("context.md", "readiness: READY")
        self.write_task("spec.md", 'approval_gate_1: APPROVED\napproved_by: "alice"')
        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\napproval_gate_2: APPROVED\n'
            'gate_2_approved_by: "alice"\nuser_testing_required: true\n'
            "user_testing_status: PASSED\nevidence:\n  tests_passed: true\n  lint_passed: true",
        )

    def write_task(self, name, content):
        """Write frontmatter for one fixture task file."""
        (self.task / name).write_text(f"---\n{content}\n---\n", encoding="utf-8")

    def run_gate(self, mode, *args):
        """Execute the actual gate CLI and capture its decision."""
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "gate_checks.py"), mode, *args,
             "--config-dir", str(self.config), "--context-dir", str(self.context)],
            text=True, capture_output=True, env=env, check=False,
        )

    def test_gate1_requires_ready_approved_and_named(self):
        """Gate 1 permits only a ready task with an attributed approval and unblocked spec."""
        self.assertEqual(self.run_gate("gate1", "ADF-1").returncode, 0)
        self.write_task("context.md", "readiness: ON_HOLD")
        self.assertNotEqual(self.run_gate("gate1", "ADF-1").returncode, 0)
        self.write_task("context.md", "readiness: READY")
        self.write_task("spec.md", 'task_stage: WAITING_FOR_INFO\napproval_gate_1: APPROVED\napproved_by: "alice"')
        self.assertNotEqual(self.run_gate("gate1", "ADF-1").returncode, 0)
        self.write_task("spec.md", 'approval_gate_1: APPROVED\napproved_by: ""')
        self.assertNotEqual(self.run_gate("gate1", "ADF-1").returncode, 0)

    def test_gate2_requires_evidence_testing_and_approval(self):
        """PR approval cannot bypass evidence or required user testing."""
        self.assertEqual(self.run_gate("gate2", "ADF-1").returncode, 0)
        progress = self.task / "progress.md"
        valid = progress.read_text(encoding="utf-8")
        for invalid in (
            valid.replace("lint_passed: true", "lint_passed: false"),
            valid.replace("user_testing_status: PASSED", "user_testing_status: PENDING"),
            valid.replace("approval_gate_2: APPROVED", "approval_gate_2: PENDING"),
        ):
            with self.subTest(invalid=invalid):
                progress.write_text(invalid, encoding="utf-8")
                self.assertNotEqual(self.run_gate("gate2", "ADF-1").returncode, 0)
        progress.write_text(valid, encoding="utf-8")
        self.assertEqual(self.run_gate("evidence", "ADF-1").returncode, 0)

    def test_retry_limit_escalates_and_supports_user_approved_bypass(self):
        """Report escalation at configured max (3) or default max (5), unless bypassed by user."""
        execution = self.config / "execution.yaml"
        original = execution.read_text(encoding="utf-8")
        for policy, expected_max in (
            (original, 3),
            (original.replace("fix_loop:\n  max_attempts: 3\n", ""), 5),
        ):
            execution.write_text(policy, encoding="utf-8")
            for attempts in (expected_max - 1, expected_max):
                with self.subTest(policy=policy, attempts=attempts):
                    self.write_task(
                        "progress.md",
                        f"approval_gate_1: APPROVED\nfix_attempts: {attempts}\n"
                        "user_testing_required: false\nevidence:\n"
                        "  tests_passed: false\n  lint_passed: true",
                    )
                    result = self.run_gate("evidence", "ADF-1")
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual("retry limit reached" in result.stderr, attempts == expected_max)

        # Bypassed with named approver suppresses retry-limit escalation while still requiring evidence
        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\nfix_attempts: 7\nfix_loop_bypassed: true\n'
            'fix_loop_bypass_approved_by: "alice"\nuser_testing_required: false\nevidence:\n'
            "  tests_passed: false\n  lint_passed: true",
        )
        bypassed_res = self.run_gate("evidence", "ADF-1")
        self.assertNotEqual(bypassed_res.returncode, 0)
        self.assertNotIn("retry limit reached", bypassed_res.stderr)

        # Bypassed without named approver is rejected
        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\nfix_attempts: 7\nfix_loop_bypassed: true\n'
            'fix_loop_bypass_approved_by: ""\nuser_testing_required: false\nevidence:\n'
            "  tests_passed: false\n  lint_passed: true",
        )
        unattributed_res = self.run_gate("evidence", "ADF-1")
        self.assertNotEqual(unattributed_res.returncode, 0)
        self.assertIn("fix_loop_bypass_approved_by", unattributed_res.stderr)

    def test_invalid_policy_and_paths_fail_closed(self):
        """Reject ambiguous policy, wrong boolean types, and path traversal."""
        self.assertNotEqual(self.run_gate("gate1", "../ADF-1").returncode, 0)
        execution = self.config / "execution.yaml"
        for invalid in (
            "approvals:\n  plan_before_code: true\n  plan_before_code: false\n",
            'approvals:\n  plan_before_code: "false"\n',
        ):
            with self.subTest(invalid=invalid):
                execution.write_text(invalid, encoding="utf-8")
                self.assertNotEqual(self.run_gate("gate1", "ADF-1").returncode, 0)

    def test_branch_checks_registered_default(self):
        """Protect standard and registered default branches."""
        for branch in ("main", "master", "develop"):
            with self.subTest(branch=branch):
                self.assertNotEqual(self.run_gate("branch", "--branch", branch).returncode, 0)
        self.assertEqual(self.run_gate("branch", "--branch", "feature/ADF-1-test").returncode, 0)

    def test_existing_shell_entrypoints_use_python_and_fail_closed(self):
        """Exercise the existing gate and evidence shell entrypoints."""
        bash = os.environ.get("ADF_TEST_BASH", "bash")
        env = os.environ.copy()
        env["ADF_PYTHON"] = sys.executable
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        common = ["--config-dir", str(self.config), "--context-dir", str(self.context)]
        gate = ROOT / "scripts" / "gate-check.sh"
        evidence = ROOT / ".agents" / "skills" / "develop-and-validate" / "scripts" / "check-evidence.sh"
        for script, args in ((gate, ["gate1", "ADF-1"]), (evidence, ["ADF-1"])):
            with self.subTest(script=script):
                result = subprocess.run(
                    [bash, str(script), *args, *common],
                    text=True, capture_output=True, env=env, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
        env["ADF_PYTHON"] = str(self.config / "missing-python")
        result = subprocess.run(
            [bash, str(gate), "gate1", "ADF-1", *common],
            text=True, capture_output=True, env=env, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("GATE BLOCKED", result.stderr)

    def test_bundled_assets_run_without_source_checkout(self):
        """Run packaged gate and evidence scripts from a standalone workspace."""
        bash = os.environ.get("ADF_TEST_BASH", "bash")
        workspace = Path(self.tmp.name) / "packaged-workspace"
        shutil.copytree(ROOT / ".agents" / "payload", workspace)
        shutil.copytree(ROOT / ".agents" / "skills", workspace / ".agents" / "skills")
        env = os.environ.copy()
        env.pop("ADF_FRAMEWORK_DIR", None)
        env["ADF_PYTHON"] = sys.executable
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        common = ["--config-dir", str(self.config), "--context-dir", str(self.context)]
        scripts = (
            (workspace / "scripts" / "gate-check.sh", ["gate1", "ADF-1"]),
            (workspace / ".agents" / "skills" / "develop-and-validate" / "scripts" / "check-evidence.sh", ["ADF-1"]),
        )
        for script, args in scripts:
            with self.subTest(script=script):
                result = subprocess.run(
                    [bash, str(script), *args, *common],
                    text=True, capture_output=True, env=env, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_claude_hook_blocks_violations_and_invalid_input(self):
        """Check tool policies and fail closed when events cannot be parsed."""
        hook = ROOT / "scripts" / "hooks" / "adf_hooks.py"
        env = os.environ.copy()
        env.update({
            "ADF_FRAMEWORK_DIR": str(ROOT),
            "ADF_CONTEXT_DIR": str(self.context),
            "ADF_CONFIG_DIR": str(self.config),
            "ADF_TASK_ID": "ADF-1",
            "PYTHONDONTWRITEBYTECODE": "1",
        })
        cases = (
            (json.dumps({"tool_name": "Bash", "tool_input": {"command": "terraform apply"}}), 2),
            (json.dumps({"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}), 2),
            (json.dumps({"tool_name": "Bash", "tool_input": {"command": "echo safe"}}), 0),
            (json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr create"}}), 0),
            (json.dumps({"tool_name": "Edit", "tool_input": {"file_path": "src/app.py"}}), 0),
            ("not-json", 2),
        )
        for event, expected in cases:
            with self.subTest(event=event):
                result = subprocess.run(
                    [sys.executable, str(hook), "claude-pre-tool-use"], input=event, text=True,
                    capture_output=True, env=env, check=False,
                )
                self.assertEqual(result.returncode, expected, result.stderr)
        self.write_task("spec.md", 'approval_gate_1: PENDING\napproved_by: ""')
        event = json.dumps({"tool_name": "Edit", "tool_input": {"file_path": "src/app.py"}})
        result = subprocess.run(
            [sys.executable, str(hook), "claude-pre-tool-use"], input=event,
            text=True, capture_output=True, env=env, check=False,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        event = json.dumps({"tool_name": "Write", "tool_input": {"file_path": "context/tasks/ADF-1/spec.md"}})
        result = subprocess.run(
            [sys.executable, str(hook), "claude-pre-tool-use"], input=event,
            text=True, capture_output=True, env=env, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        env["ADF_FRAMEWORK_DIR"] = str(self.config / "missing-framework")
        result = subprocess.run(
            [sys.executable, str(hook), "claude-pre-tool-use", "--workspace", str(self.config / "missing-framework")],
            input=cases[2][0], text=True, capture_output=True, env=env, check=False,
        )
        self.assertEqual(result.returncode, 2)


    def test_visual_evidence_gate_enforces_before_after_and_motion(self):
        """Require Before/After screenshots and motion media when visual_change is true."""
        ev_dir = self.task / "evidence"
        ev_dir.mkdir()
        (ev_dir / "before.png").write_bytes(b"\x89PNG\r\n\x1a\nbefore")
        (ev_dir / "after.png").write_bytes(b"\x89PNG\r\n\x1a\nafter")
        (ev_dir / "demo.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42demo")

        # spec.md says visual_change: true, progress.md tries to omit visual_evidence -> blocked
        self.write_task("spec.md", 'approval_gate_1: APPROVED\napproved_by: "alice"\nvisual_change: true\nvisual_change_kind: existing_ui')
        blocked = self.run_gate("evidence", "ADF-1")
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("visual evidence missing", blocked.stderr)

        # progress.md explicitly disabling visual_change when spec.md enabled it -> blocked
        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\napproval_gate_2: APPROVED\ngate_2_approved_by: "alice"\n'
            "user_testing_required: false\nvisual_change: false\nevidence:\n  tests_passed: true\n  lint_passed: true",
        )
        mismatch = self.run_gate("evidence", "ADF-1")
        self.assertNotEqual(mismatch.returncode, 0)
        self.assertIn("spec.md declares visual_change: true", mismatch.stderr)

        # existing_ui without before_files -> blocked
        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\napproval_gate_2: APPROVED\ngate_2_approved_by: "alice"\n'
            "user_testing_required: false\nvisual_change: true\nvisual_change_kind: existing_ui\n"
            "visual_evidence:\n  captured: true\n  before_files: []\n  after_files: [after.png]\n"
            "evidence:\n  tests_passed: true\n  lint_passed: true",
        )
        no_before = self.run_gate("evidence", "ADF-1")
        self.assertNotEqual(no_before.returncode, 0)
        self.assertIn("before_files", no_before.stderr)

        # existing_ui with both before.png and after.png -> passes evidence and gate2
        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\napproval_gate_2: APPROVED\ngate_2_approved_by: "alice"\n'
            "user_testing_required: false\nvisual_change: true\nvisual_change_kind: existing_ui\n"
            "visual_evidence:\n  captured: true\n  before_files: [before.png]\n  after_files: [after.png]\n"
            "evidence:\n  tests_passed: true\n  lint_passed: true",
        )
        self.assertEqual(self.run_gate("gate2", "ADF-1").returncode, 0)

        # new_ui requires only after_files (no prior UI existed) -> passes
        self.write_task("spec.md", 'approval_gate_1: APPROVED\napproved_by: "alice"\nvisual_change: true\nvisual_change_kind: new_ui')
        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\napproval_gate_2: APPROVED\ngate_2_approved_by: "alice"\n'
            "user_testing_required: false\nvisual_change: true\nvisual_change_kind: new_ui\n"
            "visual_evidence:\n  captured: true\n  before_files: []\n  after_files: [after.png]\n"
            "evidence:\n  tests_passed: true\n  lint_passed: true",
        )
        self.assertEqual(self.run_gate("evidence", "ADF-1").returncode, 0)

        # animation_or_flow requires motion_files as well -> blocked without motion, passes with demo.mp4
        self.write_task("spec.md", 'approval_gate_1: APPROVED\napproved_by: "alice"\nvisual_change: true\nvisual_change_kind: animation_or_flow')
        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\napproval_gate_2: APPROVED\ngate_2_approved_by: "alice"\n'
            "user_testing_required: false\nvisual_change: true\nvisual_change_kind: animation_or_flow\n"
            "visual_evidence:\n  captured: true\n  before_files: [before.png]\n  after_files: [after.png]\n  motion_files: []\n"
            "evidence:\n  tests_passed: true\n  lint_passed: true",
        )
        no_motion = self.run_gate("evidence", "ADF-1")
        self.assertNotEqual(no_motion.returncode, 0)
        self.assertIn("motion_files", no_motion.stderr)

        self.write_task(
            "progress.md",
            'approval_gate_1: APPROVED\napproval_gate_2: APPROVED\ngate_2_approved_by: "alice"\n'
            "user_testing_required: false\nvisual_change: true\nvisual_change_kind: animation_or_flow\n"
            "visual_evidence:\n  captured: true\n  before_files: [before.png]\n  after_files: [after.png]\n  motion_files: [demo.mp4]\n"
            "evidence:\n  tests_passed: true\n  lint_passed: true",
        )
        self.assertEqual(self.run_gate("gate2", "ADF-1").returncode, 0)


if __name__ == "__main__":
    unittest.main()
