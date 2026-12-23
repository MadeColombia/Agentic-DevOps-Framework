"""Verify deduplicated task sessions, upfront isolated worktrees, and task-switch guards."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
TASK_SESSION = ROOT / ".agents" / "skills" / "understand-and-plan" / "scripts" / "task_session.py"


class TaskSessionTests(unittest.TestCase):
    """Exercise task_session.py across single-task resume, switch guards, and parallel mode."""

    def setUp(self):
        """Create an isolated workspace with one registered Git repository."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        base = Path(self.temp.name)
        self.workspace = base / "devops-ws"
        self.repo = base / "payments-api"
        (self.workspace / "config").mkdir(parents=True)
        self.repo.mkdir(parents=True)

        subprocess.run(["git", "init", "-b", "main", str(self.repo)],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.email", "t@example.com"],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(self.repo), "config", "user.name", "Tester"],
                       capture_output=True, text=True, check=True)
        (self.repo / "README.md").write_text("# payments\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(self.repo), "add", "README.md"],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-m", "chore: init"],
                       capture_output=True, text=True, check=True)

        (self.workspace / "config" / "repos.yaml").write_text(
            "layout: alongside\nrepos:\n  - name: payments-api\n"
            "    path: ../payments-api\n    default_branch: main\n"
            "    branch_pattern: feature/{task_id}\n",
            encoding="utf-8",
        )
        (self.workspace / "config" / "execution.yaml").write_text(
            "git:\n  protect_default_branch: true\n  use_worktrees: true\n"
            "fix_loop:\n  max_attempts: 5\ncontext:\n  directory: .adf/context\n",
            encoding="utf-8",
        )

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        """Invoke task_session.py with the active Python interpreter."""
        return subprocess.run(
            [sys.executable, str(TASK_SESSION), *args],
            capture_output=True,
            text=True,
            check=False,
        )

    def test_deduplicated_spec_worktree_and_waiting_stage_lifecycle(self):
        """Re-running a task reuses its single spec.md, branch, and isolated worktree."""
        # 1. Start new task (lowercase input normalizes to ADF-42)
        st = self.run_cli("status", "--workspace", str(self.workspace), "--task", "adf-42",
                          "--dashboard-port", "9")
        self.assertEqual(st.returncode, 0, st.stderr)
        st_json = json.loads(st.stdout)
        self.assertEqual(st_json["action"], "start_new_task")
        self.assertEqual(st_json["task_id"], "ADF-42")

        act = self.run_cli(
            "activate", "--workspace", str(self.workspace), "--task", "adf-42",
            "--prefix", "bugfix", "--title", "Fix currency rounding",
            "--tracker-status", "In Progress",
        )
        self.assertEqual(act.returncode, 0, act.stderr)
        act_json = json.loads(act.stdout)
        self.assertEqual(act_json["mode"], "created")
        self.assertEqual(act_json["task"]["branch_name"], "bugfix/ADF-42")
        self.assertEqual(
            act_json["task"]["worktree_path"], ".adf/worktrees/payments-api/ADF-42"
        )
        self.assertFalse((self.repo / ".claude").exists())
        wt_path = (self.workspace / act_json["task"]["worktree_path"]).resolve()
        self.assertTrue(wt_path.is_dir())

        self.assertEqual(act_json["repo_context_dir"], "context")
        self.assertNotIn("repo_specs_dir", act_json)
        spec_path = self.workspace / ".adf" / "context" / "tasks" / "ADF-42" / "spec.md"
        self.assertTrue(spec_path.is_file())
        original_spec = spec_path.read_text(encoding="utf-8").replace(
            "## Proposed Implementation\n<!-- Step-by-step technical design and key decisions. -->",
            "## Proposed Implementation\n1. Use Decimal quantize",
        )
        spec_path.write_text(original_spec, encoding="utf-8")

        # 2. Re-running the same task must resume without duplicating or clobbering spec body
        st2 = self.run_cli("status", "--workspace", str(self.workspace), "--task", "ADF-42",
                           "--dashboard-port", "9")
        self.assertEqual(json.loads(st2.stdout)["action"], "resume_same_task")

        act2 = self.run_cli("activate", "--workspace", str(self.workspace), "--task", "ADF-42")
        self.assertEqual(act2.returncode, 0, act2.stderr)
        act2_json = json.loads(act2.stdout)
        self.assertEqual(act2_json["mode"], "resumed")
        self.assertEqual(act2_json["task"]["branch_name"], "bugfix/ADF-42")
        self.assertIn("Use Decimal quantize", spec_path.read_text(encoding="utf-8"))
        self.assertEqual(len(list((self.workspace / ".adf" / "context" / "tasks").iterdir())), 1)

        # 3. Move to WAITING_FOR_INFO with tagged owner and question, then clear on resume
        wait = self.run_cli(
            "set-stage", "--workspace", str(self.workspace), "--task", "ADF-42",
            "--stage", "WAITING_FOR_INFO", "--tracker-status", "Blocked",
            "--tagged-owner", "@pm-lead",
            "--question", "Should rounding happen per line item?",
        )
        self.assertEqual(wait.returncode, 0, wait.stderr)
        wait_task = json.loads(wait.stdout)["task"]
        self.assertEqual(wait_task["task_stage"], "WAITING_FOR_INFO")
        self.assertEqual(wait_task["tagged_owner"], "@pm-lead")
        self.assertEqual(wait_task["blocking_questions"], ["Should rounding happen per line item?"])

        unblock = self.run_cli(
            "set-stage", "--workspace", str(self.workspace), "--task", "ADF-42",
            "--stage", "AWAITING_GATE_1", "--tracker-status", "In Progress",
            "--clear-questions",
        )
        self.assertEqual(unblock.returncode, 0, unblock.stderr)
        self.assertEqual(json.loads(unblock.stdout)["task"]["blocking_questions"], [])

    def test_switch_guard_park_and_switch_and_parallel_modes(self):
        """Switching to another task blocks until confirmed with --confirm-switch or --parallel."""
        self.assertEqual(
            self.run_cli("activate", "--workspace", str(self.workspace), "--task", "ADF-10").returncode,
            0,
        )

        # Starting ADF-11 while ADF-10 is unfinished requires user confirmation
        st = self.run_cli("status", "--workspace", str(self.workspace), "--task", "ADF-11",
                          "--dashboard-port", "9")
        self.assertEqual(json.loads(st.stdout)["action"], "switch_confirmation_required")

        blocked = self.run_cli("activate", "--workspace", str(self.workspace), "--task", "ADF-11")
        self.assertEqual(blocked.returncode, 2)
        self.assertIn("TASK_SWITCH_CONFIRMATION_REQUIRED", blocked.stderr)

        # Option 2: Parallel mode keeps ADF-10 active and creates ADF-11's own worktree
        par = self.run_cli("activate", "--workspace", str(self.workspace), "--task", "ADF-11", "--parallel")
        self.assertEqual(par.returncode, 0, par.stderr)
        par_json = json.loads(par.stdout)
        self.assertEqual(par_json["mode"], "parallel")
        self.assertEqual(par_json["active_state"]["active_task"], "ADF-10")
        self.assertEqual(par_json["active_state"]["parallel_tasks"], ["ADF-11"])

        # Option 1: Park & Switch moves ADF-10 to parked_tasks and focuses ADF-12
        sw = self.run_cli(
            "activate", "--workspace", str(self.workspace), "--task", "ADF-12", "--confirm-switch"
        )
        self.assertEqual(sw.returncode, 0, sw.stderr)
        sw_json = json.loads(sw.stdout)
        self.assertEqual(sw_json["active_state"]["active_task"], "ADF-12")
        self.assertIn("ADF-10", sw_json["active_state"]["parked_tasks"])

        # Switching back to ADF-10 reuses ADF-10's existing spec and isolated worktree
        back = self.run_cli(
            "activate", "--workspace", str(self.workspace), "--task", "ADF-10", "--confirm-switch"
        )
        self.assertEqual(back.returncode, 0, back.stderr)
        back_json = json.loads(back.stdout)
        self.assertEqual(back_json["mode"], "resumed")
        self.assertEqual(back_json["active_state"]["active_task"], "ADF-10")

        # Mark ADF-12 completed; `list` should return unfinished tasks ordered with active first
        self.assertEqual(
            self.run_cli(
                "set-stage", "--workspace", str(self.workspace), "--task", "ADF-12", "--stage", "COMPLETED"
            ).returncode,
            0,
        )
        listed = self.run_cli("list", "--workspace", str(self.workspace), "--dashboard-port", "9")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        list_json = json.loads(listed.stdout)
        self.assertEqual(list_json["active_task"], "ADF-10")
        self.assertEqual([t["task_id"] for t in list_json["unfinished_tasks"]], ["ADF-10", "ADF-11"])
        self.assertEqual(list_json["completed_count"], 1)

    def test_fetches_latest_origin_main_by_default_and_honors_base_branch_override(self):
        """Branch from latest origin/main by default, or --base-branch when user specifies otherwise."""
        base = Path(self.temp.name)
        remote = base / "remote.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin", str(remote)],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(self.repo), "push", "-u", "origin", "main"],
                       capture_output=True, text=True, check=True)

        # Simulate a teammate pushing a new commit + uploaded context to origin/main
        peer = base / "peer-clone"
        subprocess.run(["git", "clone", str(remote), str(peer)],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(peer), "config", "user.email", "p@example.com"], check=True)
        subprocess.run(["git", "-C", str(peer), "config", "user.name", "Peer"], check=True)
        (peer / "context").mkdir()
        (peer / "context" / "repo-context.md").write_text("# Team Architecture\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(peer), "add", "."], check=True)
        subprocess.run(["git", "-C", str(peer), "commit", "-m", "docs: upload team context"],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(peer), "push", "origin", "main"],
                       capture_output=True, text=True, check=True)

        # Also create a release/2.0 branch in self.repo for override testing
        subprocess.run(["git", "-C", str(self.repo), "branch", "release/2.0", "main"], check=True)

        # 1. Default task branches from latest fetched origin/main (gets peer's repo-context.md!)
        act_main = self.run_cli("activate", "--workspace", str(self.workspace), "--task", "ADF-50")
        self.assertEqual(act_main.returncode, 0, act_main.stderr)
        main_data = json.loads(act_main.stdout)
        self.assertEqual(main_data["task"]["base_branch"], "main")
        wt_50 = (self.workspace / main_data["task"]["worktree_path"]).resolve()
        self.assertTrue((wt_50 / "context" / "repo-context.md").is_file())

        # 2. Explicit --base-branch override branches from release/2.0 (prior to peer commit)
        act_rel = self.run_cli(
            "activate", "--workspace", str(self.workspace), "--task", "ADF-51",
            "--prefix", "hotfix", "--base-branch", "release/2.0", "--confirm-switch",
        )
        self.assertEqual(act_rel.returncode, 0, act_rel.stderr)
        rel_data = json.loads(act_rel.stdout)
        self.assertEqual(rel_data["task"]["base_branch"], "release/2.0")
        self.assertEqual(rel_data["task"]["branch_name"], "hotfix/ADF-51")
        wt_51 = (self.workspace / rel_data["task"]["worktree_path"]).resolve()
        self.assertFalse((wt_51 / "context" / "repo-context.md").exists())

    def test_cleanup_worktree_blocks_dirty_or_unpushed_and_reattaches_from_origin(self):
        """Erase .adf/worktrees/<repo>/<id> only when clean & pushed, preserving .adf/context and re-attaching later."""
        base = Path(self.temp.name)
        remote = base / "remote-clean.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(remote)],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(self.repo), "remote", "add", "origin", str(remote)],
                       capture_output=True, text=True, check=True)
        subprocess.run(["git", "-C", str(self.repo), "push", "-u", "origin", "main"],
                       capture_output=True, text=True, check=True)

        act = self.run_cli("activate", "--workspace", str(self.workspace), "--task", "ADF-60")
        self.assertEqual(act.returncode, 0, act.stderr)
        wt_rel = json.loads(act.stdout)["task"]["worktree_path"]
        wt_path = (self.workspace / wt_rel).resolve()

        # 1. Dirty worktree is refused
        (wt_path / "feature.py").write_text("x = 1\n", encoding="utf-8")
        dirty_res = self.run_cli("cleanup-worktree", "--workspace", str(self.workspace), "--task", "ADF-60")
        self.assertNotEqual(dirty_res.returncode, 0)
        self.assertIn("uncommitted or untracked", dirty_res.stderr)

        # 2. Committed locally but NOT pushed to origin yet -> refused so work is never lost
        subprocess.run(["git", "-C", str(wt_path), "add", "feature.py"], check=True)
        subprocess.run(["git", "-C", str(wt_path), "commit", "-m", "feat: add x"],
                       capture_output=True, text=True, check=True)
        unpushed_res = self.run_cli("cleanup-worktree", "--workspace", str(self.workspace), "--task", "ADF-60")
        self.assertNotEqual(unpushed_res.returncode, 0)
        self.assertIn("not been pushed to origin", unpushed_res.stderr)

        # 3. Once pushed (PR + spec comment up), cleanup-worktree erases the worktree and keeps .adf/context
        subprocess.run(["git", "-C", str(wt_path), "push", "-u", "origin", "feature/ADF-60"],
                       capture_output=True, text=True, check=True)
        clean_res = self.run_cli("cleanup-worktree", "--workspace", str(self.workspace), "--task", "ADF-60")
        self.assertEqual(clean_res.returncode, 0, clean_res.stderr)
        clean_json = json.loads(clean_res.stdout)
        self.assertEqual(clean_json["status"], "removed")
        self.assertFalse(wt_path.exists())
        self.assertTrue((self.workspace / ".adf" / "context" / "tasks" / "ADF-60" / "spec.md").is_file())

        # 4. Simulate local branch deletion too; PR review feedback re-attaches fresh worktree from origin/feature/ADF-60
        subprocess.run(["git", "-C", str(self.repo), "branch", "-D", "feature/ADF-60"],
                       capture_output=True, text=True, check=True)
        reenter = self.run_cli("activate", "--workspace", str(self.workspace), "--task", "ADF-60")
        self.assertEqual(reenter.returncode, 0, reenter.stderr)
        re_wt = (self.workspace / json.loads(reenter.stdout)["task"]["worktree_path"]).resolve()
        self.assertTrue((re_wt / "feature.py").is_file())


if __name__ == "__main__":
    unittest.main()
