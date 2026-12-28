"""Behavioral tests for confirmed, conflict-safe workspace preparation."""

import importlib.util
import json
import os
import shutil
import stat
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


class PrepareWorkspaceTests(unittest.TestCase):
    """Run preparation against temporary workspaces and plugin copies."""

    def setUp(self):
        """Create an isolated workspace with spaces in its path."""
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "workspace with spaces"
        self.root.mkdir()

    def plan(self, layout="inside", runtimes=("github-copilot",), refresh=False, plugin=PLUGIN):
        """Generate a preview for the temporary workspace."""
        return prepare_workspace.make_plan(self.root, plugin, layout, runtimes, refresh)

    def test_preview_requires_matching_approval(self):
        """Preview is read-only and a stale approval cannot apply changes."""
        command = [
            sys.executable, str(SCRIPT), "--workspace", str(self.root),
            "--layout", "inside", "--runtimes", "github-copilot",
        ]
        result = subprocess.run(command, text=True, capture_output=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        preview = json.loads(result.stdout)
        self.assertEqual(list(self.root.iterdir()), [])
        (self.root / "AGENTS.md").write_text("existing", encoding="utf-8")
        result = subprocess.run(
            [*command, "--apply", preview["preview_hash"]],
            text=True, capture_output=True, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("preview changed", result.stderr)
        self.assertEqual((self.root / "AGENTS.md").read_text(encoding="utf-8"), "existing")
        self.assertFalse((self.root / ".adf").exists())

    def test_confirmed_cli_prepares_workspace(self):
        """Apply the exact preview through the public helper entrypoint."""
        command = [
            sys.executable, str(SCRIPT), "--workspace", str(self.root),
            "--layout", "alongside", "--runtimes", "github-copilot",
        ]
        preview = subprocess.run(command, text=True, capture_output=True, check=False)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        result = subprocess.run(
            [*command, "--apply", json.loads(preview.stdout)["preview_hash"]],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("WORKSPACE PREPARED", result.stdout)
        self.assertIn("not yet verified", result.stdout)
        self.assertTrue((self.root / ".agents" / "skills" / "setup" / "SKILL.md").is_file())

    def test_prepared_file_verification_rejects_changes(self):
        """Do not report preparation if an approved write was changed."""
        plan, desired = self.plan()
        prepare_workspace.apply_plan(self.root, plan, desired)
        prepare_workspace.verify_prepared(self.root, plan)
        (self.root / "AGENTS.md").write_text("changed after preparation", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "prepared file failed verification"):
            prepare_workspace.verify_prepared(self.root, plan)

    def test_helpers_survive_plugin_cache_removal(self):
        """Run workspace-owned helpers after removing a temporary plugin copy."""
        plugin = Path(self.temporary.name) / "plugin"
        shutil.copytree(PLUGIN, plugin)
        plan, desired = self.plan(plugin=plugin)
        prepare_workspace.apply_plan(self.root, plan, desired)
        if os.name == "nt":
            for directory in (plugin, *(path for path in plugin.rglob("*") if path.is_dir())):
                directory.chmod(directory.stat().st_mode | stat.S_IWRITE)
        shutil.rmtree(plugin)
        self.assertFalse(plugin.exists())
        env = os.environ.copy()
        env["ADF_PYTHON"] = sys.executable
        env.pop("ADF_FRAMEWORK_DIR", None)
        bash = env.get("ADF_TEST_BASH", "bash")
        renderer = self.root / ".agents" / "skills" / "setup" / "scripts" / "render_mcp_config.py"
        rendered = subprocess.run(
            [sys.executable, str(renderer), "--runtime", "github-copilot", "--providers", "github"],
            env=env, text=True, capture_output=True, check=False,
        )
        self.assertEqual(rendered.returncode, 0, rendered.stderr)
        self.assertIn("github", json.loads(rendered.stdout)["servers"])
        repos = self.root / ".agents" / "skills" / "orchestration" / "repos.sh"
        listed = subprocess.run(
            [bash, str(repos), "list", "--workspace", str(self.root)],
            env=env, text=True, capture_output=True, check=False,
        )
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("No repositories registered", listed.stdout)

    def test_layouts_and_runtime_adapters(self):
        """Prepare each layout and selected runtime without symbolic links."""
        combinations = (
            ("inside", ("claude-code",)),
            ("alongside", ("github-copilot",)),
            ("single-repo", ("github-copilot",)),
            ("custom", ("claude-code", "github-copilot")),
        )
        for layout, runtimes in combinations:
            with self.subTest(layout=layout, runtimes=runtimes):
                workspace = self.root / layout
                workspace.mkdir()
                if layout in ("single-repo", "custom"):
                    (workspace / ".git" / "info").mkdir(parents=True)
                    (workspace / ".git" / "info" / "exclude").write_text("# existing\n", encoding="utf-8")
                plan, desired = prepare_workspace.make_plan(workspace, PLUGIN, layout, runtimes, False)
                self.assertEqual(plan["conflicts"], [])
                prepare_workspace.apply_plan(workspace, plan, desired)
                self.assertTrue((workspace / ".agents" / "skills" / "setup" / "SKILL.md").is_file())
                self.assertTrue((workspace / "scripts" / "gate-check.sh").is_file())
                self.assertTrue((workspace / ".adf" / "context").is_dir())
                self.assertFalse((workspace / "docs" / "specs").exists())
                self.assertFalse((workspace / "context").exists())
                self.assertEqual((workspace / "workspace").exists(), layout == "inside")
                self.assertEqual((workspace / ".claude" / "skills" / "setup" / "SKILL.md").exists(), "claude-code" in runtimes)
                self.assertEqual((workspace / ".github" / "copilot-instructions.md").exists(), "github-copilot" in runtimes)
                if "claude-code" in runtimes:
                    for source in (PLUGIN / "skills").rglob("*"):
                        if source.is_file() and "__pycache__" not in source.parts and source.suffix != ".pyc":
                            relative = source.relative_to(PLUGIN / "skills")
                            copy = workspace / ".claude" / "skills" / relative
                            self.assertTrue(copy.is_file(), str(copy))
                            self.assertFalse(prepare_workspace.is_link(copy))
                            self.assertEqual(copy.read_bytes(), source.read_bytes())
                ignore = workspace / (".git/info/exclude" if layout in ("single-repo", "custom") else ".gitignore")
                self.assertIn(".adf/", ignore.read_text(encoding="utf-8").splitlines())
                self.assertNotIn("context/", ignore.read_text(encoding="utf-8").splitlines())
                self.assertIn(f'layout: "{layout}"', (workspace / "config" / "repos.yaml").read_text(encoding="utf-8"))

    def test_prepared_layouts_pass_local_verification_and_keep_git_clean(self):
        """Every layout verifies locally; ignore rules apply; refresh keeps customized config."""
        verifier = PLUGIN / "skills" / "setup" / "scripts" / "verify_setup.py"
        env = {**os.environ, "ADF_FRAMEWORK_DIR": str(ROOT)}
        for layout in ("inside", "alongside", "single-repo", "custom"):
            with self.subTest(layout=layout):
                workspace = self.root / layout
                workspace.mkdir()
                subprocess.run(["git", "init", "-b", "main", str(workspace)], capture_output=True, check=True)
                plan, desired = prepare_workspace.make_plan(workspace, PLUGIN, layout, ("claude-code",), False)
                prepare_workspace.apply_plan(workspace, plan, desired)
                result = subprocess.run(
                    [sys.executable, str(verifier), "--workspace", str(workspace)],
                    text=True, capture_output=True, env=env, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                ignored = subprocess.run(
                    ["git", "-C", str(workspace), "check-ignore", "-q", ".adf/context/tasks/x/progress.md"],
                    check=False,
                )
                self.assertEqual(ignored.returncode, 0)
                if layout in ("single-repo", "custom"):
                    status = subprocess.run(
                        ["git", "-C", str(workspace), "status", "--porcelain"],
                        text=True, capture_output=True, check=True,
                    )
                    self.assertEqual(status.stdout.strip(), "")
                providers = workspace / "config" / "providers.yaml"
                with providers.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write("\n# CUSTOM_PROJECT_MARKER\n")
                plan, desired = prepare_workspace.make_plan(workspace, PLUGIN, layout, ("claude-code",), True)
                self.assertEqual(plan["conflicts"], [])
                prepare_workspace.apply_plan(workspace, plan, desired)
                self.assertIn("CUSTOM_PROJECT_MARKER", providers.read_text(encoding="utf-8"))

    def test_preparation_needs_neither_bash_nor_ruby(self):
        """Preview and apply run with only the interpreter available on PATH."""
        empty = Path(self.temporary.name) / "empty-path"
        empty.mkdir()
        env = {**os.environ, "PATH": str(empty)}
        command = [
            sys.executable, str(SCRIPT), "--workspace", str(self.root),
            "--layout", "single-repo", "--runtimes", "claude-code", "github-copilot",
        ]
        preview = subprocess.run(command, text=True, capture_output=True, env=env, check=False)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        applied = subprocess.run(
            [*command, "--apply", json.loads(preview.stdout)["preview_hash"]],
            text=True, capture_output=True, env=env, check=False,
        )
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertIn("WORKSPACE PREPARED", applied.stdout)
        self.assertTrue((self.root / ".claude" / "skills" / "setup" / "SKILL.md").is_file())
        self.assertTrue((self.root / ".github" / "copilot-instructions.md").is_file())

    def test_identical_rerun_does_not_change_files(self):
        """A repeated preparation does not rewrite files or managed state."""
        plan, desired = self.plan()
        prepare_workspace.apply_plan(self.root, plan, desired)
        state = self.root / ".adf" / "managed-files.json"
        before = (state.read_bytes(), state.stat().st_mtime_ns)
        plan, desired = self.plan()
        self.assertEqual(plan["operations"], [])
        self.assertEqual(plan["directories"], [])
        prepare_workspace.apply_plan(self.root, plan, desired)
        self.assertEqual((state.read_bytes(), state.stat().st_mtime_ns), before)

    def test_existing_files_are_preserved(self):
        """Conflicting instructions block all writes; existing configuration is kept."""
        instruction = self.root / "AGENTS.md"
        instruction.write_text("product instructions", encoding="utf-8")
        plan, desired = self.plan()
        self.assertTrue(any("AGENTS.md" in item for item in plan["conflicts"]))
        with self.assertRaisesRegex(ValueError, "resolve"):
            prepare_workspace.apply_plan(self.root, plan, desired)
        self.assertEqual(instruction.read_text(encoding="utf-8"), "product instructions")
        self.assertFalse((self.root / ".adf").exists())
        instruction.unlink()
        config = self.root / "config" / "providers.yaml"
        config.parent.mkdir()
        config.write_text("custom configuration\n", encoding="utf-8")
        plan, desired = self.plan()
        self.assertTrue(any("config/providers.yaml" in item for item in plan["preserved"]))
        prepare_workspace.apply_plan(self.root, plan, desired)
        self.assertEqual(config.read_text(encoding="utf-8"), "custom configuration\n")

    def test_existing_or_changed_layout_does_not_migrate_silently(self):
        """Require manual integration instead of changing an existing layout."""
        config = self.root / "config" / "repos.yaml"
        config.parent.mkdir()
        config.write_text('layout: "custom"\nrepos: []\n', encoding="utf-8")
        plan, _ = self.plan()
        self.assertTrue(any("manual integration" in item for item in plan["conflicts"]))
        config.unlink()
        plan, desired = self.plan()
        prepare_workspace.apply_plan(self.root, plan, desired)
        plan, _ = self.plan(layout="custom")
        self.assertTrue(any("previously prepared layout" in item for item in plan["conflicts"]))

    def test_refresh_preserves_local_edits(self):
        """Only unchanged managed files can be refreshed after explicit approval."""
        plugin = Path(self.temporary.name) / "plugin"
        shutil.copytree(PLUGIN, plugin)
        plan, desired = self.plan(plugin=plugin)
        prepare_workspace.apply_plan(self.root, plan, desired)
        source = plugin / "payload" / "scripts" / "gate-check.sh"
        source.write_bytes(source.read_bytes() + b"\n# updated\n")
        plan, _ = self.plan(plugin=plugin)
        self.assertTrue(any("explicit refresh" in item for item in plan["conflicts"]))
        plan, desired = self.plan(refresh=True, plugin=plugin)
        self.assertEqual(plan["conflicts"], [])
        prepare_workspace.apply_plan(self.root, plan, desired)
        target = self.root / "scripts" / "gate-check.sh"
        self.assertEqual(target.read_bytes(), source.read_bytes())
        target.write_bytes(b"customized")
        source.write_bytes(source.read_bytes() + b"# newer\n")
        plan, desired = self.plan(refresh=True, plugin=plugin)
        self.assertTrue(any("local changes" in item for item in plan["conflicts"]))
        with self.assertRaisesRegex(ValueError, "resolve"):
            prepare_workspace.apply_plan(self.root, plan, desired)
        self.assertEqual(target.read_bytes(), b"customized")

    def test_interrupted_state_is_not_repaired_silently(self):
        """An interrupted preparation blocks reruns instead of modifying files."""
        state = self.root / ".adf" / "managed-files.json"
        state.parent.mkdir()
        state.write_text('{"version": 1, "status": "preparing", "files": {}}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "interrupted"):
            self.plan()

    def test_linked_directory_is_rejected(self):
        """Never follow a workspace directory link into another location."""
        outside = Path(self.temporary.name) / "outside"
        outside.mkdir()
        try:
            (self.root / ".agents").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"directory symlinks unavailable: {exc}")
        with self.assertRaisesRegex(ValueError, "linked path"):
            self.plan()
        self.assertEqual(list(outside.iterdir()), [])

    def test_git_worktree_excludes_are_not_followed(self):
        """Report unsupported external Git metadata before modifying the target."""
        (self.root / ".git").write_text("gitdir: ../outside\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "worktree metadata"):
            self.plan(layout="single-repo")
        self.assertEqual([path.name for path in self.root.iterdir()], [".git"])


if __name__ == "__main__":
    unittest.main()
