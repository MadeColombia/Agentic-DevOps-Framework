"""Tests for zero-commit PR visual evidence upload (Azure DevOps REST API, GitHub browser URLs, and manual fallback)."""

import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
ATTACH_SCRIPT = ROOT / ".agents" / "skills" / "deliver" / "scripts" / "attach_pr_visual_evidence.py"
RENDER_SPEC_SCRIPT = ROOT / ".agents" / "skills" / "deliver" / "scripts" / "render_pr_spec_comment.py"

SPEC = importlib.util.spec_from_file_location("attach_pr_visual_evidence", ATTACH_SCRIPT)
attach_mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(attach_mod)


class AttachPrVisualEvidenceTests(unittest.TestCase):
    """Verify PR-only attachment flows on Azure DevOps and GitHub without committing files to Git."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.workspace = base / "ws"
        self.repo = base / "web-portal"
        (self.workspace / "config").mkdir(parents=True)
        self.repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-b", "main", str(self.repo)], capture_output=True, check=True)
        subprocess.run(
            ["git", "-C", str(self.repo), "remote", "add", "origin", "https://dev.azure.com/contoso/Checkout/_git/web-portal"],
            capture_output=True,
            check=True,
        )

        (self.workspace / "config" / "execution.yaml").write_text(
            "specs:\n  post_pr_comment: true\n  local_retention_days: 180\ncontext:\n  directory: .adf/context\n",
            encoding="utf-8",
        )
        (self.workspace / "config" / "providers.yaml").write_text(
            'issue_tracker:\n  type: azure-boards\n  project_key: "Checkout"\n'
            'git:\n  type: azure-devops\n  org: "contoso"\n  pr_draft_default: false\n',
            encoding="utf-8",
        )
        (self.workspace / "config" / "repos.yaml").write_text(
            'layout: alongside\nrepos:\n  - name: web-portal\n    path: "../web-portal"\n    default_branch: main\n',
            encoding="utf-8",
        )

        self.task_dir = self.workspace / ".adf" / "context" / "tasks" / "UI-101"
        self.ev_dir = self.task_dir / "evidence"
        self.ev_dir.mkdir(parents=True)
        (self.ev_dir / "before.png").write_bytes(b"\x89PNG\r\n\x1a\nbefore-bytes")
        (self.ev_dir / "after.png").write_bytes(b"\x89PNG\r\n\x1a\nafter-bytes")
        (self.ev_dir / "drawer.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42video-bytes")

        (self.task_dir / "spec.md").write_text(
            "---\ntask_id: UI-101\ntitle: Redesign cart drawer animation\nrepo: web-portal\n"
            "branch_name: feature/UI-101\nbase_branch: main\n"
            "visual_change: true\nvisual_change_kind: animation_or_flow\n"
            "approval_gate_1: APPROVED\napproved_by: Alice\n---\n"
            "## What Is Going to Change\nSmooth slide-over cart drawer.\n",
            encoding="utf-8",
        )
        (self.task_dir / "progress.md").write_text(
            "---\ntask_id: UI-101\nrepo: web-portal\nbranch: feature/UI-101\ncurrent_phase: deliver\n"
            "visual_change: true\nvisual_change_kind: animation_or_flow\n"
            "visual_evidence:\n  captured: true\n  before_files: [before.png]\n"
            "  after_files: [after.png]\n  motion_files: [drawer.mp4]\n"
            "  pr_attachment_status: PENDING\n  pr_media_urls: {}\n"
            "evidence:\n  tests_passed: true\n  lint_passed: true\n  acceptance_criteria_checked: true\n---\n"
            "## Implementation Summary\nUpdated cart drawer transition.\n",
            encoding="utf-8",
        )

    def run_cli_inprocess(self, *args: str, env_extra=None):
        """Run attach_pr_visual_evidence.main() in-process so urlopen can be mocked cleanly without sockets."""
        stdout_buf = io.StringIO()
        stderr_buf = io.StringIO()
        clean_env = {
            k: v for k, v in os.environ.items()
            if k not in ("AZURE_DEVOPS_EXT_PAT", "SYSTEM_ACCESSTOKEN", "ADF_ADO_BEARER_TOKEN")
        }
        if env_extra:
            clean_env.update(env_extra)
        argv = ["attach_pr_visual_evidence.py", "--workspace", str(self.workspace), "--task", "UI-101", *args]
        with mock.patch.dict(os.environ, clean_env, clear=True), \
             mock.patch.object(sys, "argv", argv), \
             mock.patch.object(sys, "stdout", stdout_buf), \
             mock.patch.object(sys, "stderr", stderr_buf):
            code = attach_mod.main()
        return code, stdout_buf.getvalue(), stderr_buf.getvalue()

    def run_subprocess(self, *args: str) -> subprocess.CompletedProcess:
        """Run attach_pr_visual_evidence.py as a real CLI subprocess for non-network modes."""
        return subprocess.run(
            [sys.executable, str(ATTACH_SCRIPT), "--workspace", str(self.workspace), "--task", "UI-101", *args],
            text=True,
            capture_output=True,
            check=False,
        )

    def test_azure_devops_uploads_binary_attachments_to_pr_without_git_commits(self):
        """Stream PNG and MP4 bytes to ADO PR Attachments API, embed URLs in PR Markdown, and keep repo clean."""
        captured_requests = []

        class _FakeResponse:
            def __init__(self, payload_bytes: bytes):
                self._payload = payload_bytes

            def read(self):
                return self._payload

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        def fake_urlopen(req, timeout=60):
            captured_requests.append(req)
            clean_url = req.full_url.split("?", 1)[0]
            body = json.dumps({"_links": {"self": {"href": clean_url}}, "url": clean_url}).encode("utf-8")
            return _FakeResponse(body)

        with mock.patch.object(attach_mod.urllib.request, "urlopen", side_effect=fake_urlopen):
            code, out, err = self.run_cli_inprocess(
                "--mode", "attach-ado", "--pr-id", "77", "--json",
                env_extra={"AZURE_DEVOPS_EXT_PAT": "test-pat-value"},
            )

        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "ATTACHED")
        self.assertEqual(len(captured_requests), 3)
        expected_bytes = {
            "before.png": b"\x89PNG\r\n\x1a\nbefore-bytes",
            "after.png": b"\x89PNG\r\n\x1a\nafter-bytes",
            "drawer.mp4": b"\x00\x00\x00\x18ftypmp42video-bytes",
        }
        for req in captured_requests:
            self.assertEqual(req.get_method(), "POST")
            self.assertIn(
                "https://dev.azure.com/contoso/Checkout/_apis/git/repositories/web-portal/pullRequests/77/attachments/",
                req.full_url,
            )
            self.assertIn("api-version=7.1", req.full_url)
            self.assertEqual(req.get_header("Content-type"), "application/octet-stream")
            self.assertTrue(req.get_header("Authorization", "").startswith("Basic "))
            fname = req.full_url.split("/attachments/", 1)[1].split("?", 1)[0]
            self.assertEqual(req.data, expected_bytes[fname])

        md = payload["pr_markdown"]
        self.assertIn("![Before — before.png](https://dev.azure.com/contoso/Checkout/", md)
        self.assertIn("![After — after.png](https://dev.azure.com/contoso/Checkout/", md)
        self.assertIn("[Watch Video — drawer.mp4](https://dev.azure.com/contoso/Checkout/", md)

        # Product repository has zero untracked or committed media files
        git_status = subprocess.run(
            ["git", "-C", str(self.repo), "status", "--porcelain"],
            text=True, capture_output=True, check=True,
        )
        self.assertEqual(git_status.stdout.strip(), "")

        # PR spec comment includes the attached PR URLs and scrubs any local paths
        spec_comment = subprocess.run(
            [sys.executable, str(RENDER_SPEC_SCRIPT), "--workspace", str(self.workspace), "--task", "UI-101"],
            text=True, capture_output=True, check=True,
        )
        self.assertIn("Visual Evidence (PR-Only — Zero Git Commits)", spec_comment.stdout)
        self.assertIn("pullRequests/77/attachments/after.png", spec_comment.stdout)
        self.assertNotIn(str(self.workspace), spec_comment.stdout)

    def test_azure_devops_api_failure_informs_user_to_attach_manually(self):
        """Fall back gracefully to USER_ACTION_REQUIRED with local file paths when ADO upload returns 403."""
        def fail_403(req, timeout=60):
            raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", hdrs=None, fp=io.BytesIO(b""))

        with mock.patch.object(attach_mod.urllib.request, "urlopen", side_effect=fail_403):
            code, out, err = self.run_cli_inprocess(
                "--mode", "attach-ado", "--pr-id", "77", "--json",
                env_extra={"AZURE_DEVOPS_EXT_PAT": "insufficient-pat"},
            )

        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["status"], "USER_ACTION_REQUIRED")
        self.assertEqual(len(payload["manual_files"]), 3)
        self.assertIn("please drag and drop these local files", payload["user_notice"])
        self.assertIn("before.png", payload["user_notice"])
        self.assertNotIn(str(self.workspace), payload["pr_markdown"])

    def test_github_record_urls_and_no_browser_fallback(self):
        """Support GitHub user-attachments URLs (including inline video URL) and manual fallback notice."""
        fb = self.run_subprocess("--mode", "fallback", "--reason", "No browser tool configured", "--json")
        self.assertEqual(fb.returncode, 0, fb.stderr)
        fb_data = json.loads(fb.stdout)
        self.assertEqual(fb_data["status"], "USER_ACTION_REQUIRED")
        self.assertIn("No browser tool configured", fb_data["user_notice"])
        self.assertIn("Action Required — Attach Visual Evidence", fb_data["pr_markdown"])
        self.assertNotIn(str(self.workspace), fb_data["pr_markdown"])

        rec = self.run_subprocess(
            "--mode", "record-urls",
            "--url", "before.png=https://github.com/user-attachments/assets/11111111-1111-1111-1111-111111111111",
            "--url", "after.png=https://github.com/user-attachments/assets/22222222-2222-2222-2222-222222222222",
            "--url", "drawer.mp4=https://github.com/user-attachments/assets/33333333-3333-3333-3333-333333333333",
            "--json",
        )
        self.assertEqual(rec.returncode, 0, rec.stderr)
        rec_data = json.loads(rec.stdout)
        self.assertEqual(rec_data["status"], "ATTACHED")
        self.assertIn("![Before — before.png](https://github.com/user-attachments/assets/11111111", rec_data["pr_markdown"])
        self.assertIn("![After — after.png](https://github.com/user-attachments/assets/22222222", rec_data["pr_markdown"])
        self.assertIn("\nhttps://github.com/user-attachments/assets/33333333-3333-3333-3333-333333333333", rec_data["pr_markdown"])


if __name__ == "__main__":
    unittest.main()
