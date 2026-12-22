"""Verify cross-platform native folder picker dispatch, cancellation, and fallbacks."""

import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".agents" / "skills" / "setup" / "scripts" / "select_folder.py"


def load_module():
    """Import select_folder.py directly without modifying sys.path."""
    spec = importlib.util.spec_from_file_location("select_folder", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SelectFolderTests(unittest.TestCase):
    """Test native OS dialog dispatch headlessly across platforms."""

    def setUp(self):
        """Create a temporary workspace directory containing spaces."""
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.target = Path(self.temp.name) / "my workspace 'project' (v2)"
        self.target.mkdir()
        self.picker = load_module()

    def test_macos_picker_passes_argv_safely_and_returns_existing_directory(self):
        """Pass prompt and initial directory via argv rather than AppleScript interpolation."""
        completed = subprocess.CompletedProcess(
            args=["osascript"], returncode=0, stdout=f"{self.target}\n", stderr=""
        )
        with mock.patch.object(self.picker.shutil, "which", return_value="/usr/bin/osascript"), \
             mock.patch.object(self.picker.os.path, "isfile", return_value=True), \
             mock.patch.object(self.picker.subprocess, "run", return_value=completed) as run_mock:
            code, selected = self.picker.select_folder(
                'Pick "target" folder', str(self.target), platform="darwin"
            )
        self.assertEqual(code, 0)
        self.assertEqual(Path(selected), Path(os.path.abspath(str(self.target))))
        called_args = run_mock.call_args[0][0]
        self.assertIn("--", called_args)
        self.assertEqual(called_args[-2], 'Pick "target" folder')
        self.assertEqual(called_args[-1], os.path.abspath(str(self.target)))

    def test_macos_picker_handles_user_cancel_and_headless_failure(self):
        """Map AppleScript -128 cancel to exit 2 and GUI errors to exit 3."""
        cancelled = subprocess.CompletedProcess(
            args=["osascript"], returncode=1, stdout="", stderr="execution error: User canceled. (-128)\n"
        )
        headless = subprocess.CompletedProcess(
            args=["osascript"], returncode=1, stdout="", stderr="no user interaction allowed\n"
        )
        with mock.patch.object(self.picker.shutil, "which", return_value="/usr/bin/osascript"), \
             mock.patch.object(self.picker.os.path, "isfile", return_value=True):
            with mock.patch.object(self.picker.subprocess, "run", return_value=cancelled):
                code, _ = self.picker.select_folder("Pick", None, platform="darwin")
                self.assertEqual(code, 2)
            with mock.patch.object(self.picker.subprocess, "run", return_value=headless):
                code, detail = self.picker.select_folder("Pick", None, platform="darwin")
                self.assertEqual(code, 3)
                self.assertIn("no user interaction allowed", detail)

    def test_windows_picker_uses_tkinter_and_falls_back_to_powershell_sta(self):
        """Prefer tkinter on Windows and fall back to PowerShell STA without command interpolation."""
        with mock.patch.object(self.picker, "pick_with_tkinter", return_value=(0, str(self.target))):
            code, selected = self.picker.select_folder("Pick", None, platform="win32")
            self.assertEqual(code, 0)
            self.assertEqual(Path(selected), Path(os.path.abspath(str(self.target))))

        ps_ok = subprocess.CompletedProcess(
            args=["powershell"], returncode=0, stdout=f"{self.target}\r\n", stderr=""
        )
        ps_cancel = subprocess.CompletedProcess(
            args=["powershell"], returncode=2, stdout="", stderr=""
        )
        with mock.patch.object(self.picker, "pick_with_tkinter", side_effect=RuntimeError("no _tkinter")), \
             mock.patch.object(self.picker.shutil, "which", return_value="C:/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"):
            with mock.patch.object(self.picker.subprocess, "run", return_value=ps_ok) as run_mock:
                code, selected = self.picker.select_folder("Pick folder", str(self.target), platform="win32")
                self.assertEqual(code, 0)
                self.assertEqual(Path(selected), Path(os.path.abspath(str(self.target))))
                env = run_mock.call_args[1]["env"]
                self.assertEqual(env["ADF_PICKER_PROMPT"], "Pick folder")
                self.assertEqual(env["ADF_PICKER_INITIAL_DIR"], os.path.abspath(str(self.target)))
            with mock.patch.object(self.picker.subprocess, "run", return_value=ps_cancel):
                code, _ = self.picker.select_folder("Pick folder", None, platform="win32")
                self.assertEqual(code, 2)

    def test_linux_headless_and_zenity_fallback(self):
        """Return exit 3 when headless on Linux, and use zenity when a display exists."""
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("DISPLAY", None)
            os.environ.pop("WAYLAND_DISPLAY", None)
            code, detail = self.picker.select_folder("Pick", None, platform="linux")
            self.assertEqual(code, 3)
            self.assertIn("headless", detail)

        zenity_ok = subprocess.CompletedProcess(
            args=["zenity"], returncode=0, stdout=f"{self.target}\n", stderr=""
        )
        with mock.patch.dict(os.environ, {"DISPLAY": ":0"}, clear=False), \
             mock.patch.object(self.picker, "pick_with_tkinter", side_effect=RuntimeError("no tk")), \
             mock.patch.object(self.picker.shutil, "which", side_effect=lambda cmd: "/usr/bin/zenity" if cmd == "zenity" else None), \
             mock.patch.object(self.picker.subprocess, "run", return_value=zenity_ok):
            code, selected = self.picker.select_folder("Pick", str(self.target), platform="linux")
            self.assertEqual(code, 0)
            self.assertEqual(Path(selected), Path(os.path.abspath(str(self.target))))

    def test_nonexistent_selected_path_fails_closed(self):
        """Reject missing directories rather than creating or accepting them."""
        missing = Path(self.temp.name) / "does-not-exist"
        with mock.patch.object(self.picker, "pick_macos", return_value=(0, str(missing))):
            code, detail = self.picker.select_folder("Pick", None, platform="darwin")
            self.assertEqual(code, 1)
            self.assertIn("does not exist", detail)


if __name__ == "__main__":
    unittest.main()
