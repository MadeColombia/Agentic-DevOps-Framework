"""Verify the read-only dashboard collector, CLI formatter, and loopback HTTP server."""

import hashlib
import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / ".agents" / "skills" / "dashboard" / "scripts"
SERVE_PY = SCRIPTS_DIR / "serve.py"
sys.path.insert(0, str(SCRIPTS_DIR))
import dashboard_data  # noqa: E402
import serve  # noqa: E402


def write_text(path: Path, content: str, mtime: datetime = None) -> None:
    """Create parent folders, write UTF-8 text, and optionally set file mtime."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    if mtime is not None:
        stamp = mtime.timestamp()
        os.utime(path, (stamp, stamp))


def make_dir_link(link: Path, target: Path, cleanup_fn) -> None:
    """Create a directory symlink (POSIX) or NTFS junction (Windows) for link tests."""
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
        cleanup_fn(os.rmdir, link)
    else:
        link.symlink_to(target, target_is_directory=True)
        cleanup_fn(link.unlink)


def snapshot_tree(root: Path) -> dict:
    """Fingerprint every non-linked regular file under root to prove zero writes."""
    digest_map = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        current = Path(dirpath)
        dirnames[:] = [d for d in dirnames if not dashboard_data.is_link(current / d)]
        for filename in filenames:
            candidate = current / filename
            if not dashboard_data.is_link(candidate) and candidate.is_file():
                rel = candidate.relative_to(root).as_posix()
                digest_map[rel] = hashlib.sha256(candidate.read_bytes()).hexdigest()
    return digest_map


class DashboardTests(unittest.TestCase):
    """Test collector state derivation, redaction, zero-mutation, and HTTP safety."""

    def setUp(self):
        """Create an isolated temporary workspace and fixed reference clock."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name) / "ws"
        self.workspace.mkdir()
        self.now = datetime(2026, 12, 22, 18, 0, 0, tzinfo=timezone.utc)

    def populate_configs(self) -> None:
        """Write baseline workspace config files."""
        write_text(
            self.workspace / "config" / "providers.yaml",
            "issue_tracker:\n  type: jira\n  project_key: ADF\n"
            "git:\n  type: github\n  org: acme\n"
            "docs:\n  sources:\n"
            "    - type: confluence\n      space_key: ENG\n"
            "    - type: repo-docs\n      space_key: docs\n",
        )
        write_text(
            self.workspace / "config" / "execution.yaml",
            "approvals:\n  plan_before_code: true\n  before_pr: true\n"
            "fix_loop:\n  max_attempts: 3\ncontext:\n  directory: context\n",
        )
        write_text(
            self.workspace / "config" / "evidence.yaml",
            "required:\n  - lint_passed\n  - unit_tests_passed\noptional:\n  - e2e_passed\n",
        )
        write_text(
            self.workspace / "config" / "repos.yaml",
            "layout: alongside\nrepos:\n  - name: api-service\n    path: ../api-service\n"
            "    default_branch: main\n",
        )

    def test_empty_workspace_returns_clean_defaults(self):
        """An unprepared empty folder produces a valid empty dashboard snapshot."""
        state = dashboard_data.collect(self.workspace, now=self.now)
        self.assertIs(state["read_only"], True)
        self.assertEqual(Path(state["workspace_path"]), self.workspace.resolve())
        self.assertEqual(state["summary"]["total"], 0)
        self.assertEqual(state["active_repos"], [])
        self.assertEqual(state["attention"], [])
        self.assertEqual(state["tasks"], [])
        self.assertEqual(state["repos"], [])
        self.assertEqual(state["setup"]["status"], "not prepared")
        cli = serve.format_cli(state)
        self.assertIn("Agentic DevOps Dashboard (read-only)", cli)
        self.assertIn("Watching workspace:", cli)
        self.assertIn("Nothing is waiting on you.", cli)

    def test_pipeline_stages_attention_timeline_and_flags(self):
        """Verify all task stages, attention items, timeline gaps, and consistency flags."""
        self.populate_configs()
        stale_time = self.now - timedelta(days=5)
        recent_time = self.now - timedelta(hours=1)

        # 1. ON_HOLD task with numbered questions and >=3 days idle
        write_text(
            self.workspace / "context" / "tasks" / "US-101" / "context.md",
            "---\ntask_id: US-101\ntitle: Clarify SSO scope\nrepo: api-service\n"
            "tracker_url: https://jira.example.com/browse/US-101\nreadiness: ON_HOLD\n---\n"
            "## Readiness Decision\nQuestions to resolve:\n"
            "  1. Should SAML 2.0 be included in phase 1?\n"
            "  2. Which IdP tenant handles staging?\n",
            mtime=stale_time,
        )

        # 2. Waiting on Approval Gate 1
        write_text(
            self.workspace / "context" / "tasks" / "US-102" / "context.md",
            "---\ntask_id: US-102\ntitle: Add health endpoint\nrepo: api-service\n"
            "gathered_at: '2026-12-22T15:00:00Z'\nreadiness: READY\n---\n"
            "## Acceptance Criteria\n- [x] AC1: Returns 200\n- [ ] AC2: Checks DB\n",
            mtime=recent_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-102" / "spec.md",
            "---\ntask_id: US-102\nrepo: api-service\nbranch_name: feature/US-102\n"
            "approval_gate_1: PENDING\n---\n",
            mtime=recent_time,
        )

        # 3. Manual user testing pending
        write_text(
            self.workspace / "context" / "tasks" / "US-103" / "context.md",
            "---\ntask_id: US-103\ntitle: Checkout modal\nreadiness: READY\n---\n",
            mtime=recent_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-103" / "spec.md",
            "---\ntask_id: US-103\nbranch_name: feature/US-103\napproval_gate_1: APPROVED\n---\n",
            mtime=recent_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-103" / "progress.md",
            "---\ntask_id: US-103\nbranch: feature/US-103\ncurrent_phase: develop-and-validate\n"
            "approval_gate_1: APPROVED\napproval_gate_2: PENDING\nfix_attempts: 1\n"
            "user_testing_required: true\nuser_testing_status: PENDING\n"
            "evidence:\n  lint_passed: true\n  unit_tests_passed: false\n---\n",
            mtime=recent_time,
        )

        # 4. Fix-loop retry limit reached (3/3)
        write_text(
            self.workspace / "context" / "tasks" / "US-104" / "context.md",
            "---\ntask_id: US-104\ntitle: Flaky webhook retry\nreadiness: READY\n---\n",
            mtime=recent_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-104" / "spec.md",
            "---\ntask_id: US-104\napproval_gate_1: APPROVED\n---\n",
            mtime=recent_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-104" / "progress.md",
            "---\ntask_id: US-104\nbranch: feature/US-104\ncurrent_phase: develop-and-validate\n"
            "approval_gate_1: APPROVED\napproval_gate_2: PENDING\nfix_attempts: 3\n"
            "user_testing_required: false\nuser_testing_status: NOT_REQUIRED\n"
            "evidence:\n  lint_passed: true\n  unit_tests_passed: false\n---\n"
            "## Fix Loop Log\n| Attempt | Root Cause | Result |\n|---|---|---|\n"
            "| 1 | Timeout | Fail |\n| 2 | Race | Fail |\n| 3 | Lock | Fail |\n",
            mtime=recent_time,
        )

        # 5. Waiting on Gate 2 with missing required evidence + mismatched Gate 1 flag
        write_text(
            self.workspace / "context" / "tasks" / "US-105" / "context.md",
            "---\ntask_id: US-105\ntitle: Audit export\nreadiness: READY\n---\n",
            mtime=stale_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-105" / "spec.md",
            "---\ntask_id: US-105\napproval_gate_1: APPROVED\n---\n",
            mtime=stale_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-105" / "progress.md",
            "---\ntask_id: US-105\ncurrent_phase: deliver\n"
            "approval_gate_1: PENDING\napproval_gate_2: PENDING\nfix_attempts: 0\n"
            "evidence:\n  lint_passed: true\n  unit_tests_passed: false\n---\n",
            mtime=stale_time,
        )

        # 6. Delivered task with timeline, audit log, AC table, and body PR URL fallback
        write_text(
            self.workspace / "context" / "tasks" / "US-106" / "context.md",
            "---\ntask_id: US-106\ntitle: Rate limiter\nrepo: api-service\n"
            "gathered_at: '2026-12-22T12:00:00Z'\nreadiness: READY\n---\n"
            "## Acceptance Criteria\n- [x] AC1: Enforces 100 req/min\n",
            mtime=recent_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-106" / "spec.md",
            "---\ntask_id: US-106\nrepo: api-service\nbranch_name: feature/US-106\n"
            "approval_gate_1: APPROVED\napproved_by: Alice\n"
            "approved_at: '2026-12-22T12:30:00Z'\n---\n",
            mtime=recent_time,
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-106" / "progress.md",
            "---\ntask_id: US-106\nrepo: api-service\nbranch: feature/US-106\n"
            "current_phase: completed\napproval_gate_1: APPROVED\napproval_gate_2: APPROVED\n"
            "gate_2_approved_by: Alice\ngate_2_approved_at: '2026-12-22T14:00:00Z'\n"
            "head_commit_sha: abc1234\nfix_attempts: 0\n"
            "evidence:\n  lint_passed: true\n  unit_tests_passed: true\n"
            "optional_evidence:\n  e2e_passed: true\n---\n"
            "Opened https://github.com/acme/api-service/pull/42\n\n"
            "## Acceptance Criteria to Evidence Map\n"
            "| Criterion | Evidence | Status |\n|---|---|---|\n"
            "| AC1 | test_rate_limit | PASS |\n\n"
            "## Approval & Audit Log\n"
            "| Timestamp | Event | Actor | Notes |\n|---|---|---|---|\n"
            "| 2026-12-22T14:05:00Z | PR opened | agent | #42 |\n",
            mtime=recent_time,
        )

        state = dashboard_data.collect(self.workspace, now=self.now)
        self.assertEqual(state["summary"], {
            "total": 6, "done": 1, "in_progress": 0, "waiting_you": 3,
            "blocked": 1, "on_hold": 1, "not_started": 0,
        })
        by_id = {task["id"]: task for task in state["tasks"]}

        self.assertEqual(by_id["US-101"]["status"], "on_hold")
        self.assertEqual(by_id["US-101"]["road_node"], "on_hold")
        self.assertEqual(len(by_id["US-101"]["questions"]), 2)
        self.assertTrue(any("ON HOLD for 5 days" in f["text"] for f in by_id["US-101"]["flags"]))

        self.assertEqual(by_id["US-102"]["stage"], "gate1")
        self.assertEqual(by_id["US-102"]["road_node"], "gate1")
        self.assertIn("Gate 1", by_id["US-102"]["suggested_prompt"])
        self.assertEqual(by_id["US-102"]["acceptance"]["context"], {"checked": 1, "total": 2})

        self.assertEqual(by_id["US-103"]["attention_kind"], "testing")
        self.assertEqual(by_id["US-103"]["road_node"], "user_testing")
        self.assertEqual(by_id["US-104"]["status"], "blocked")
        self.assertEqual(by_id["US-104"]["road_node"], "fix_loop")
        self.assertEqual(by_id["US-104"]["fix_loop"]["log_rows"], 3)

        self.assertEqual(by_id["US-105"]["stage"], "gate2")
        us105_flags = " | ".join(f["text"] for f in by_id["US-105"]["flags"])
        self.assertIn("spec.md says Gate 1 is approved", us105_flags)
        self.assertIn("no branch is recorded", us105_flags)
        self.assertIn("required evidence is missing: unit_tests_passed", us105_flags)
        self.assertIn("No file activity for 5 days", us105_flags)

        done = by_id["US-106"]
        self.assertEqual(done["stage"], "delivered")
        self.assertEqual(done["status"], "done")
        self.assertEqual(done["remaining"], [])
        self.assertEqual(done["pr_url"], "https://github.com/acme/api-service/pull/42")
        self.assertEqual(done["acceptance"]["evidence_table"]["pass"], 1)
        self.assertEqual(done["timeline"][1]["since_previous_seconds"], 1800)
        self.assertEqual(done["timeline"][2]["since_previous_seconds"], 5400)

        cli = serve.format_cli(state)
        self.assertIn("NEEDS YOUR ATTENTION (5)", cli)
        self.assertIn("https://github.com/acme/api-service/pull/42", cli)

    def test_repos_setup_hooks_redaction_symlinks_and_zero_mutation(self):
        """Verify live Git repo stats, setup/MCP/hook health, redaction, and zero writes."""
        self.populate_configs()
        sibling_repo = self.workspace.parent / "api-service"
        sibling_repo.mkdir()
        subprocess.run(["git", "init", "-b", "main", str(sibling_repo)],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(sibling_repo), "config", "user.email", "t@example.com"],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(sibling_repo), "config", "user.name", "Test"],
                       capture_output=True, text=True, check=True)
        write_text(sibling_repo / "app.py", "print('ok')\n")
        subprocess.run(["git", "-C", str(sibling_repo), "add", "app.py"],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(sibling_repo), "commit", "-m", "chore: init"],
                       capture_output=True, text=True, check=True)
        write_text(sibling_repo / "dirty.txt", "uncommitted\n")

        hook_file = sibling_repo / ".git" / "hooks" / "pre-commit"
        write_text(hook_file, "#!/bin/sh\n# Agentic DevOps Framework hook shim v2 (pre-commit)\n")

        write_text(
            self.workspace / ".adf" / "managed-files.json",
            json.dumps({
                "version": 1, "status": "ready", "layout": "alongside",
                "files": {}, "hooks": {hook_file.as_posix(): "a" * 64},
            }),
        )
        write_text(
            self.workspace / ".adf" / "setup-state.json",
            json.dumps({
                "status": "in_progress",
                "completed_steps": ["Q1", "Q2", "Q3"],
                "next_question": "Q12",
                "next_question_title": "MCP sign-in",
                "pending_mcps": ["atlassian"],
                "data": {"layout": "alongside", "runtimes": ["claude-code", "github-copilot"]},
            }),
        )

        gh_secret = "ghp_" + "X" * 28
        atatt_secret = "ATATT3xFfGF0" + "Y" * 24
        sk_secret = "sk-" + "Z" * 24
        write_text(
            self.workspace / ".mcp.json",
            json.dumps({
                "mcpServers": {
                    "github": {"type": "http", "headers": {"Authorization": f"Bearer {gh_secret}"}},
                    "atlassian": {"type": "http"},
                }
            }),
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-200" / "context.md",
            f"---\ntask_id: US-200\ntitle: Leak check {atatt_secret} and api_key={sk_secret}\n"
            "repo: api-service\nreadiness: READY\n---\n",
        )

        # Linked task directory must be ignored rather than followed
        outside_task = self.workspace.parent / "outside-task"
        write_text(
            outside_task / "context.md",
            "---\ntask_id: US-999\ntitle: Outside linked task\nreadiness: READY\n---\n",
        )
        make_dir_link(
            self.workspace / "context" / "tasks" / "US-999",
            outside_task,
            self.addCleanup,
        )

        before_ws = snapshot_tree(self.workspace)
        before_repo = snapshot_tree(sibling_repo)

        state = dashboard_data.collect(self.workspace, now=self.now)
        serialized = json.dumps(state)
        cli = serve.format_cli(state)

        for secret in (gh_secret, atatt_secret, sk_secret):
            self.assertNotIn(secret, serialized)
            self.assertNotIn(secret, cli)

        task_ids = [t["id"] for t in state["tasks"]]
        self.assertEqual(task_ids, ["US-200"])
        self.assertNotIn("US-999", task_ids)

        self.assertEqual(len(state["repos"]), 1)
        repo_view = state["repos"][0]
        self.assertTrue(repo_view["exists"])
        self.assertEqual(repo_view["branch"], "main")
        self.assertTrue(repo_view["on_default_branch"])
        self.assertEqual(repo_view["dirty_files"], 1)
        self.assertEqual(repo_view["tasks"], ["US-200"])
        self.assertTrue(repo_view["is_active"])
        self.assertEqual(state["active_repos"], ["api-service"])
        self.assertEqual(len(repo_view["worktree_details"]), 1)
        self.assertTrue(repo_view["worktree_details"][0]["is_main"])
        self.assertEqual(len(state["tools"]["docs_sources"]), 2)

        setup_view = state["setup"]
        self.assertEqual(setup_view["status"], "in_progress")
        self.assertEqual(setup_view["next_question"], "Q12")
        self.assertEqual(setup_view["pending_mcps"], ["atlassian"])
        self.assertEqual(setup_view["mcp_configs"], [{
            "file": ".mcp.json", "valid": True, "servers": ["atlassian", "github"],
        }])
        self.assertEqual(setup_view["hooks"], [{
            "repo": "api-service", "hook": "pre-commit", "installed": True,
        }])

        self.assertEqual(before_ws, snapshot_tree(self.workspace))
        self.assertEqual(before_repo, snapshot_tree(sibling_repo))

    def test_active_session_bypassed_fix_loop_and_setup_complete_alignment(self):
        """Verify active/parked/parallel session tags, bypassed fix-loop CLI output, and setup status alignment in app.js."""
        self.populate_configs()
        write_text(
            self.workspace / "context" / "active-task.json",
            json.dumps({
                "active_task": "US-300",
                "parallel_tasks": ["US-301"],
                "parked_tasks": ["US-299"],
            }),
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-300" / "spec.md",
            "---\ntask_id: US-300\ntitle: Bypassed loop task\nrepo: api-service\n"
            "branch_name: feature/US-300\napproval_gate_1: APPROVED\napproved_by: alice\n---\n",
        )
        write_text(
            self.workspace / "context" / "tasks" / "US-300" / "progress.md",
            "---\ntask_id: US-300\nrepo: api-service\nbranch: feature/US-300\n"
            "current_phase: develop-and-validate\napproval_gate_1: APPROVED\n"
            "fix_attempts: 4\nfix_loop_bypassed: true\nfix_loop_bypass_approved_by: alice\n"
            "evidence:\n  lint_passed: true\n  unit_tests_passed: false\n---\n"
            "## Fix Loop Log\n\n| Attempt | Failure | Root Cause | Fix Applied | Re-test |\n"
            "|---|---|---|---|---|\n| 1 | pytest fail | bad mock | fixed mock | retry |\n",
        )
        state = dashboard_data.collect(self.workspace, now=self.now)
        cli = serve.format_cli(state)
        self.assertIn("Session focus: active=US-300 | parallel=US-301 | parked=US-299", cli)
        self.assertIn("fix loop 4/3 (bypassed)", cli)
        self.assertEqual(state["tasks"][0]["fix_loop"]["log_rows"], 1)
        self.assertEqual(len(state["tasks"][0]["fix_loop"]["entries"]), 1)

        app_js = (serve.ASSETS / "app.js").read_text(encoding="utf-8")
        self.assertIn('setup.status === "complete"', app_js)
        self.assertIn('setup.status === "incomplete"', app_js)
        self.assertIn("task.fix_loop.bypassed", app_js)
        self.assertIn("task.fix_loop.entries", app_js)
        self.assertIn("state.active_session", app_js)

    def test_http_handler_enforces_get_only_csp_and_host_header(self):
        """Verify GET routes, CSP headers, 405 on write methods, and 403 on bad Host."""
        self.populate_configs()

        class FakeServer:
            bound_port = 8765

            def __init__(self, workspace: Path):
                self.workspace = workspace
                self.assets = {
                    route: ((serve.ASSETS / name).read_bytes(), ctype)
                    for route, (name, ctype) in serve.STATIC_ROUTES.items()
                }

            def state(self):
                return dashboard_data.collect(self.workspace)

        class FakeSocket:
            def __init__(self, raw_request: bytes):
                self._rfile = io.BytesIO(raw_request)
                self.wfile = io.BytesIO()

            def makefile(self, mode: str, *args, **kwargs):
                return self._rfile if "r" in mode else self.wfile

            def sendall(self, data: bytes) -> None:
                self.wfile.write(data)

        fake_server = FakeServer(self.workspace)

        def dispatch(method: str, path: str, host: str = "127.0.0.1:8765"):
            raw = f"{method} {path} HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode("ascii")
            sock = FakeSocket(raw)
            serve.DashboardHandler(sock, ("127.0.0.1", 55000), fake_server)
            response_bytes = sock.wfile.getvalue()
            head, _, body = response_bytes.partition(b"\r\n\r\n")
            header_lines = head.decode("iso-8859-1").split("\r\n")
            status = int(header_lines[0].split()[1])
            headers = {}
            for line in header_lines[1:]:
                if ":" in line:
                    key, val = line.split(":", 1)
                    headers[key.strip().lower()] = val.strip()
            return status, headers, body

        for route, expected_fragment in (
            ("/", b"<!doctype html>"),
            ("/app.js", b"fetch"),
            ("/app.css", b"--"),
            ("/healthz", b"ok"),
        ):
            status, headers, body = dispatch("GET", route)
            self.assertEqual(status, 200, route)
            self.assertIn(expected_fragment.lower(), body.lower())
            self.assertIn("default-src 'none'", headers["content-security-policy"])
            self.assertEqual(headers["x-content-type-options"], "nosniff")

        status, _, body = dispatch("GET", "/api/state", host="localhost:8765")
        self.assertEqual(status, 200)
        payload = json.loads(body.decode("utf-8"))
        self.assertIs(payload["read_only"], True)

        for unknown in ("/config/providers.yaml", "/../README.md", "/api/write"):
            status, _, _ = dispatch("GET", unknown)
            self.assertEqual(status, 404, unknown)

        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"):
            status, headers, _ = dispatch(method, "/api/state")
            self.assertEqual(status, 405, method)
            self.assertEqual(headers.get("allow"), "GET")

        for bad_host in ("evil.example", "evil.example:8765", "127.0.0.1:1"):
            status, _, _ = dispatch("GET", "/api/state", host=bad_host)
            self.assertEqual(status, 403, bad_host)

    def test_http_server_binds_loopback_over_tcp(self):
        """Verify create_server binds 127.0.0.1 and serves /api/state over loopback TCP."""
        self.populate_configs()
        try:
            server = serve.create_server(self.workspace, port=0)
        except PermissionError:
            self.skipTest("loopback socket bind blocked by local OS sandbox")
        self.assertEqual(server.server_address[0], "127.0.0.1")
        port = server.bound_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            try:
                conn.request("GET", "/api/state")
            except PermissionError:
                self.skipTest("loopback TCP connect blocked by local OS sandbox")
            resp = conn.getresponse()
            body = resp.read()
            self.assertEqual(resp.status, 200)
            self.assertIs(json.loads(body.decode("utf-8"))["read_only"], True)
        finally:
            conn.close()

    def test_cli_and_json_modes_run_as_subprocesses(self):
        """Verify serve.py --cli, --json, and invalid port exit codes."""
        self.populate_configs()
        cli_run = subprocess.run(
            [sys.executable, str(SERVE_PY), "--workspace", str(self.workspace), "--cli"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(cli_run.returncode, 0, cli_run.stderr)
        self.assertIn("Agentic DevOps Dashboard (read-only)", cli_run.stdout)

        json_run = subprocess.run(
            [sys.executable, str(SERVE_PY), "--workspace", str(self.workspace), "--json"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(json_run.returncode, 0, json_run.stderr)
        parsed = json.loads(json_run.stdout)
        self.assertEqual(parsed["tools"]["project_key"], "ADF")

        bad_port = subprocess.run(
            [sys.executable, str(SERVE_PY), "--workspace", str(self.workspace), "--port", "70000"],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(bad_port.returncode, 2)


if __name__ == "__main__":
    unittest.main()
