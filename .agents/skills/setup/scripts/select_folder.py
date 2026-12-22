#!/usr/bin/env python3
"""Open a native OS folder selection dialog for choosing an existing workspace directory.

Exit codes:
  0 - Folder selected; absolute path printed on stdout.
  1 - Invalid selection or unexpected error.
  2 - User cancelled the folder picker dialog.
  3 - Graphical folder picker is unavailable in this environment (e.g., headless/SSH).
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional, Tuple


DEFAULT_PROMPT = "Select the target workspace folder for Agentic DevOps Framework"

APPLESCRIPT = """\
on run argv
  set dialogPrompt to item 1 of argv
  if (count of argv) > 1 then
    set startDir to POSIX file (item 2 of argv) as alias
    set chosenFolder to choose folder with prompt dialogPrompt default location startDir
  else
    set chosenFolder to choose folder with prompt dialogPrompt
  end if
  return POSIX path of chosenFolder
end run
"""

POWERSHELL_PICKER = """\
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Windows.Forms
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog
$dialog.Description = $env:ADF_PICKER_PROMPT
$dialog.UseDescriptionForTitle = $true
$dialog.ShowNewFolderButton = $false
if ($env:ADF_PICKER_INITIAL_DIR -and (Test-Path -LiteralPath $env:ADF_PICKER_INITIAL_DIR)) {
  $dialog.SelectedPath = $env:ADF_PICKER_INITIAL_DIR
}
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$result = $dialog.ShowDialog($owner)
$owner.Dispose()
if ($result -eq [System.Windows.Forms.DialogResult]::OK -and $dialog.SelectedPath) {
  Write-Output $dialog.SelectedPath
  exit 0
}
exit 2
"""


def resolve_initial_dir(raw: Optional[str]) -> Optional[str]:
    """Return an existing directory path for seeding the picker, or None."""
    if not raw:
        return None
    candidate = Path(raw).expanduser()
    if candidate.is_dir():
        return os.path.abspath(str(candidate))
    return None


def pick_with_tkinter(prompt: str, initial_dir: Optional[str]) -> Tuple[int, str]:
    """Open the standard-library Tk directory dialog when Tcl/Tk is available."""
    try:
        import tkinter
        from tkinter import filedialog
    except Exception as exc:
        raise RuntimeError(f"tkinter unavailable: {exc}") from exc

    try:
        root = tkinter.Tk()
    except Exception as exc:
        raise RuntimeError(f"tkinter display unavailable: {exc}") from exc

    try:
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        options = {"parent": root, "title": prompt, "mustexist": True}
        if initial_dir:
            options["initialdir"] = initial_dir
        selected = filedialog.askdirectory(**options)
    finally:
        try:
            root.destroy()
        except Exception:
            pass

    if not selected or not isinstance(selected, str):
        return 2, ""
    return 0, selected.strip()


def pick_macos(prompt: str, initial_dir: Optional[str]) -> Tuple[int, str]:
    """Open the native macOS Finder folder selection dialog via osascript."""
    osascript = shutil.which("osascript") or "/usr/bin/osascript"
    if not os.path.isfile(osascript):
        return 3, "macOS osascript is unavailable in this environment."
    command = [osascript, "-e", APPLESCRIPT, "--", prompt]
    if initial_dir:
        command.append(initial_dir)
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if result.returncode == 0:
        selected = result.stdout.strip()
        return (0, selected) if selected else (2, "")
    stderr = (result.stderr or "").strip()
    if "(-128)" in stderr or "User canceled" in stderr:
        return 2, ""
    return 3, stderr or "macOS GUI folder dialog could not be opened."


def pick_windows(prompt: str, initial_dir: Optional[str]) -> Tuple[int, str]:
    """Open the Windows Explorer folder picker via tkinter or PowerShell STA fallback."""
    try:
        return pick_with_tkinter(prompt, initial_dir)
    except RuntimeError:
        pass

    powershell = shutil.which("powershell") or shutil.which("pwsh")
    if not powershell:
        return 3, "Neither tkinter nor PowerShell is available to open a Windows folder picker."
    env = os.environ.copy()
    env["ADF_PICKER_PROMPT"] = prompt
    if initial_dir:
        env["ADF_PICKER_INITIAL_DIR"] = initial_dir
    else:
        env.pop("ADF_PICKER_INITIAL_DIR", None)
    result = subprocess.run(
        [powershell, "-NoProfile", "-NonInteractive", "-Sta", "-Command", POWERSHELL_PICKER],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )
    if result.returncode == 0:
        selected = result.stdout.strip()
        return (0, selected) if selected else (2, "")
    if result.returncode == 2:
        return 2, ""
    stderr = (result.stderr or "").strip()
    return 3, stderr or "Windows GUI folder dialog could not be opened."


def pick_linux(prompt: str, initial_dir: Optional[str]) -> Tuple[int, str]:
    """Open a desktop Linux folder picker when an X11/Wayland session is active."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return 3, "No DISPLAY or WAYLAND_DISPLAY environment detected (headless session)."
    try:
        return pick_with_tkinter(prompt, initial_dir)
    except RuntimeError:
        pass

    zenity = shutil.which("zenity")
    if zenity:
        command = [zenity, "--file-selection", "--directory", f"--title={prompt}"]
        if initial_dir:
            command.append(f"--filename={initial_dir.rstrip('/')}/")
        result = subprocess.run(command, capture_output=True, text=True, timeout=300, check=False)
        if result.returncode == 0 and result.stdout.strip():
            return 0, result.stdout.strip()
        return 2, ""

    kdialog = shutil.which("kdialog")
    if kdialog:
        start = initial_dir or os.getcwd()
        command = [kdialog, "--getexistingdirectory", start, "--title", prompt]
        result = subprocess.run(command, capture_output=True, text=True, timeout=300, check=False)
        if result.returncode == 0 and result.stdout.strip():
            return 0, result.stdout.strip()
        return 2, ""

    return 3, "No supported Linux GUI folder picker (tkinter, zenity, or kdialog) is installed."


def select_folder(prompt: str, initial_dir: Optional[str], platform: Optional[str] = None) -> Tuple[int, str]:
    """Dispatch folder selection to the active operating system's native dialog."""
    active_platform = platform or sys.platform
    seeded_dir = resolve_initial_dir(initial_dir)
    if active_platform == "darwin":
        code, output = pick_macos(prompt, seeded_dir)
    elif active_platform == "win32":
        code, output = pick_windows(prompt, seeded_dir)
    else:
        code, output = pick_linux(prompt, seeded_dir)

    if code != 0:
        return code, output

    chosen = Path(output).expanduser()
    if not chosen.exists() or not chosen.is_dir():
        return 1, f"Selected path does not exist or is not a directory: {output}"
    return 0, os.path.abspath(str(chosen))


def main() -> int:
    """Parse CLI options, open the native folder dialog, and print the result."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prompt", default=DEFAULT_PROMPT, help="dialog prompt/title")
    parser.add_argument("--initial-dir", help="optional starting directory for the dialog")
    args = parser.parse_args()
    prompt = (args.prompt or DEFAULT_PROMPT).strip() or DEFAULT_PROMPT
    try:
        code, detail = select_folder(prompt, args.initial_dir)
    except subprocess.TimeoutExpired:
        print("FOLDER SELECTION CANCELLED: dialog timed out waiting for user selection.", file=sys.stderr)
        return 2
    except OSError as exc:
        print(f"GUI_UNAVAILABLE: {exc}", file=sys.stderr)
        return 3

    if code == 0:
        print(detail)
        return 0
    if code == 2:
        print("FOLDER SELECTION CANCELLED", file=sys.stderr)
        return 2
    if code == 3:
        print(f"GUI_UNAVAILABLE: {detail}", file=sys.stderr)
        return 3
    print(f"FOLDER SELECTION ERROR: {detail}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
