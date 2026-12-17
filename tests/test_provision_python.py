"""Tests for safe Python dependency provisioning."""

import contextlib
import importlib.util
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".agents" / "skills" / "setup" / "scripts" / "provision_python.py"
sys.dont_write_bytecode = True
SPEC = importlib.util.spec_from_file_location("provision_python", SCRIPT)
provision_python = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(provision_python)


class ProvisionTests(unittest.TestCase):
    """Exercise provisioning decisions in temporary workspaces."""

    def setUp(self):
        """Create an isolated workspace."""
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.workspace = Path(self.tmp.name)
        self.environment = self.workspace / ".adf" / "venv"

    def test_confirmation_is_required_before_writing(self):
        """Reject an unconfirmed request without creating files."""
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--workspace", str(self.workspace)],
            text=True, capture_output=True, check=False,
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("confirmation", result.stderr)
        self.assertFalse((self.workspace / ".adf").exists())

    def test_end_of_life_python_warns_without_blocking_compatible_version(self):
        """Warn for Python 3.10 while continuing with an approved request."""
        for version, expects_warning in (((3, 10, 0), True), ((3, 14, 0), False)):
            with self.subTest(version=version):
                stderr = io.StringIO()
                with (
                    mock.patch.object(sys, "argv", ["provision_python", "--workspace", str(self.workspace), "--confirmed"]),
                    mock.patch.object(sys, "version_info", version),
                    mock.patch.object(provision_python, "provision", return_value=self.workspace / "python"),
                    contextlib.redirect_stderr(stderr),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    self.assertEqual(provision_python.main(), 0)
                self.assertEqual("no longer receives upstream security fixes" in stderr.getvalue(), expects_warning)

    def test_new_and_existing_environment(self):
        """Install with locked wheels once, then reuse the verified environment."""
        with (
            mock.patch.object(provision_python.venv, "EnvBuilder") as builder,
            mock.patch.object(provision_python.subprocess, "run") as run,
            mock.patch.object(provision_python, "verify_environment") as verify,
        ):
            executable = provision_python.provision(self.workspace, provision_python.LOCK)
            self.assertEqual(executable, provision_python.environment_python(self.environment))
            self.assertTrue((self.environment / ".adf-managed").is_file())
            command = run.call_args.args[0]
            self.assertIn("--require-hashes", command)
            self.assertIn("--only-binary=:all:", command)
            self.assertIn("--no-deps", command)
            provision_python.provision(self.workspace, provision_python.LOCK)
            self.assertEqual(builder.call_count, 1)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(verify.call_count, 2)

    def test_install_failure_leaves_partial_environment_unmanaged(self):
        """Report a failed pip invocation without deleting or reusing its files."""
        failure = subprocess.CalledProcessError(1, ["pip"])
        with (
            mock.patch.object(provision_python.venv, "EnvBuilder"),
            mock.patch.object(provision_python.subprocess, "run", side_effect=failure),
        ):
            with self.assertRaisesRegex(RuntimeError, "incomplete directory"):
                provision_python.provision(self.workspace, provision_python.LOCK)
        self.assertTrue(self.environment.is_dir())
        self.assertFalse((self.environment / ".adf-managed").exists())
        with self.assertRaisesRegex(ValueError, "not managed"):
            provision_python.provision(self.workspace, provision_python.LOCK)

    def test_missing_venv_pip_fails_without_repair(self):
        """Preserve partial state if Python cannot create a pip-enabled environment."""
        with mock.patch.object(provision_python.venv, "EnvBuilder") as builder:
            builder.return_value.create.side_effect = subprocess.CalledProcessError(1, ["ensurepip"])
            with self.assertRaisesRegex(RuntimeError, "incomplete directory"):
                provision_python.provision(self.workspace, provision_python.LOCK)
        self.assertTrue(self.environment.is_dir())
        self.assertFalse((self.environment / ".adf-managed").exists())

    def test_invalid_wheel_hash_is_rejected(self):
        """Reject a wheel whose contents do not match the approved lock."""
        wheels = self.workspace / "wheels"
        wheels.mkdir()
        (wheels / "PyYAML-6.0.4-py3-none-any.whl").write_bytes(b"untrusted wheel")
        lock = self.workspace / "invalid.lock"
        lock.write_text(
            "PyYAML==6.0.4 \\\n    --hash=sha256:" + "0" * 64 + "\n",
            encoding="utf-8",
        )
        run = subprocess.run

        def run_with_local_wheel(command, **kwargs):
            """Limit the test installation to the deliberately untrusted wheel."""
            if "pip" in command:
                command = [*command, "--no-index", "--find-links", str(wheels), "--no-cache-dir"]
            return run(command, **kwargs)

        with mock.patch.object(provision_python.subprocess, "run", side_effect=run_with_local_wheel):
            with self.assertRaisesRegex(RuntimeError, "incomplete directory"):
                provision_python.provision(self.workspace, lock)
        self.assertFalse((self.environment / ".adf-managed").exists())

    def test_conflicting_environment_is_preserved(self):
        """Never overwrite a pre-existing, unrecognized environment."""
        self.environment.mkdir(parents=True)
        existing = self.environment / "user-file"
        existing.write_text("keep", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "not managed"):
            provision_python.provision(self.workspace, provision_python.LOCK)
        self.assertEqual(existing.read_text(encoding="utf-8"), "keep")

    def test_symlinked_managed_directory_is_rejected(self):
        """Reject managed directories redirected outside the workspace."""
        outside = self.workspace / "outside"
        outside.mkdir()
        try:
            (self.workspace / ".adf").symlink_to(outside, target_is_directory=True)
        except OSError as exc:
            self.skipTest(f"directory symlinks unavailable: {exc}")
        with self.assertRaisesRegex(ValueError, "symlinked"):
            provision_python.provision(self.workspace, provision_python.LOCK)
        self.assertEqual(list(outside.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
