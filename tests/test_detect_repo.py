"""Verify JavaScript project detection without Ruby."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parent.parent
DETECTOR = ROOT / ".agents" / "skills" / "setup" / "scripts" / "detect-repo.sh"
PYTHON_DETECTOR = DETECTOR.with_name("detect_repo.py")


class DetectRepoTests(unittest.TestCase):
    """Run repository detection with a managed Python interpreter."""

    def setUp(self):
        """Create an isolated Git repository."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)
        subprocess.run(["git", "init", "-b", "main", str(self.repo)], capture_output=True, check=True)

    def run_detector(self, direct=False):
        """Invoke the public detector with the selected interpreter."""
        env = os.environ.copy()
        env["ADF_PYTHON"] = sys.executable
        command = (
            [sys.executable, str(PYTHON_DETECTOR)]
            if direct else [env.get("ADF_TEST_BASH", "bash"), str(DETECTOR)]
        )
        return subprocess.run(
            [*command, str(self.repo)],
            text=True,
            capture_output=True,
            env=env,
            check=False,
        )

    def test_detects_node_commands_without_ruby(self):
        """Detect present npm scripts and omit missing commands."""
        (self.repo / "package.json").write_text(
            json.dumps({"scripts": {"lint": "eslint", "test": "test"}}), encoding="utf-8"
        )
        result = self.run_detector()
        self.assertEqual(result.returncode, 0, result.stderr)
        entry = yaml.safe_load(result.stdout)[0]
        self.assertEqual(entry["path"], str(self.repo))
        commands = entry["commands"]
        self.assertEqual(commands["install"], "npm install")
        self.assertEqual(commands["lint"], "npm run lint")
        self.assertEqual(commands["test"], "npm test")
        self.assertEqual(commands["build"], "")

    def test_invalid_package_json_reports_failure(self):
        """Do not silently treat an invalid package file as an empty project."""
        (self.repo / "package.json").write_text("{", encoding="utf-8")
        result = self.run_detector()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ERROR: Cannot read package.json", result.stderr)
        self.assertEqual(result.stdout, "")

    def test_detects_pnpm_directly_without_shell(self):
        """The Python entry point detects pnpm scripts and a PR template."""
        (self.repo / "package.json").write_text(
            json.dumps({"scripts": {"lint": "lint", "test": "test", "build": "build"}}),
            encoding="utf-8",
        )
        (self.repo / "pnpm-lock.yaml").write_text("", encoding="utf-8")
        template = self.repo / ".github" / "pull_request_template.md"
        template.parent.mkdir()
        template.write_text("template\n", encoding="utf-8")
        result = self.run_detector(direct=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        entry = yaml.safe_load(result.stdout)[0]
        self.assertEqual(entry["pr_template"], ".github/pull_request_template.md")
        self.assertEqual(
            entry["commands"],
            {"install": "pnpm install", "lint": "pnpm lint", "test": "pnpm test", "build": "pnpm build"},
        )

    def test_detects_python_project_directly(self):
        """The Python entry point detects pytest and Ruff conventions."""
        (self.repo / "pyproject.toml").write_text("[tool.ruff]\n", encoding="utf-8")
        result = self.run_detector(direct=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        entry = yaml.safe_load(result.stdout)[0]
        self.assertEqual(entry["commands"]["test"], "pytest")
        self.assertEqual(entry["commands"]["lint"], "ruff check .")
        self.assertEqual(entry["context_dir"], "context")
        self.assertEqual(entry["specs_dir"], "context/specs")

    def test_conventional_branch_default_and_remote_metadata_detection(self):
        """Default to Conventional Branch feature/{task_id} and extract secret-free remote org/docs metadata."""
        (self.repo / "docs").mkdir()
        subprocess.run(
            ["git", "-C", str(self.repo), "remote", "add", "origin", "https://oauth2:ghp_faketoken@github.com/MadeColombia/demo-service.git"],
            capture_output=True, check=True,
        )
        yaml_res = self.run_detector(direct=True)
        self.assertEqual(yaml_res.returncode, 0, yaml_res.stderr)
        entry = yaml.safe_load(yaml_res.stdout)[0]
        self.assertEqual(entry["branch_pattern"], "feature/{task_id}")
        self.assertEqual(entry["context_dir"], "docs")
        self.assertEqual(entry["specs_dir"], "docs/specs")

        meta_res = subprocess.run(
            [sys.executable, str(PYTHON_DETECTOR), str(self.repo), "--print-remote-meta"],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(meta_res.returncode, 0, meta_res.stderr)
        self.assertNotIn("ghp_faketoken", meta_res.stdout)
        meta = json.loads(meta_res.stdout)
        self.assertEqual(meta, {
            "host": "github", "org": "MadeColombia", "project": "demo-service",
            "docs_dir": "docs", "context_dir": "docs", "specs_dir": "docs/specs",
        })

        subprocess.run(
            ["git", "-C", str(self.repo), "remote", "set-url", "origin", "https://dev.azure.com/contoso/Web%20Portal/_git/payments"],
            capture_output=True, check=True,
        )
        ado_res = subprocess.run(
            [sys.executable, str(PYTHON_DETECTOR), str(self.repo), "--print-remote-meta"],
            text=True, capture_output=True, check=False,
        )
        self.assertEqual(ado_res.returncode, 0, ado_res.stderr)
        self.assertEqual(
            json.loads(ado_res.stdout),
            {
                "host": "azure-devops", "org": "contoso", "project": "Web Portal",
                "docs_dir": "docs", "context_dir": "docs", "specs_dir": "docs/specs",
            },
        )


if __name__ == "__main__":
    unittest.main()
