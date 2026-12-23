#!/usr/bin/env python3
"""Preview and surgically remove framework-owned files while preserving all project content.

Safety guarantees:
  1. Never deletes project source, docs/specs/*.md, non-empty user folders, or pre-existing files.
  2. Surgically edits shared files (.gitignore, .git/info/exclude, .mcp.json, .vscode/mcp.json,
     modified .claude/settings.json) to strip only framework entries while keeping user settings.
  3. Supports `--keep-runtimes claude-code github-copilot` so users can keep runtime/MCP configs.
  4. Enforces a strict out-of-band human confirmation gate (native OS modal dialog defaulting to
     Cancel, or direct /dev/tty one-time code on headless SSH) with NO `--yes`/`--force` flag,
     so an AI runtime mechanically cannot self-approve deletion.
"""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple


PLUGIN = Path(__file__).resolve().parents[3]
MANIFEST = Path(".adf") / "managed-files.json"
PREVIEW_RECORD = Path(".adf") / "uninstall-preview.json"
CODE_WORKSPACE_META = Path(".adf") / "code-workspace.json"
RUNTIMES = ("claude-code", "github-copilot")
HOOK_MARKER = "# Agentic DevOps Framework hook shim v2"
IGNORE_BEGIN = "# BEGIN Agentic DevOps Framework"
IGNORE_END = "# END Agentic DevOps Framework"

CATALOG_MCP_MATCHERS = {
    "atlassian": lambda entry: isinstance(entry, dict) and "mcp.atlassian.com" in str(entry.get("url", "")),
    "github": lambda entry: isinstance(entry, dict) and "api.githubcopilot.com/mcp" in str(entry.get("url", "")),
    "azure-devops": lambda entry: isinstance(entry, dict) and "@azure-devops/mcp" in " ".join(map(str, entry.get("args", []))),
}

APPLESCRIPT_CONFIRM = """\
on run argv
  set dialogText to item 1 of argv
  display dialog dialogText with title "Agentic DevOps Framework — Confirm Uninstall" buttons {"Cancel", "Delete Framework"} default button "Cancel" cancel button "Cancel" with icon caution
  return button returned of result
end run
"""

POWERSHELL_CONFIRM = """\
Add-Type -AssemblyName System.Windows.Forms
$owner = New-Object System.Windows.Forms.Form
$owner.TopMost = $true
$res = [System.Windows.Forms.MessageBox]::Show(
  $owner,
  $env:ADF_UNINSTALL_MSG,
  "Agentic DevOps Framework - Confirm Uninstall",
  [System.Windows.Forms.MessageBoxButtons]::YesNo,
  [System.Windows.Forms.MessageBoxIcon]::Warning,
  [System.Windows.Forms.MessageBoxDefaultButton]::Button2
)
$owner.Dispose()
if ($res -eq [System.Windows.Forms.DialogResult]::Yes) {
  Write-Output "CONFIRMED"
  exit 0
}
exit 2
"""


def digest(content: bytes) -> str:
    """Return a SHA-256 hex digest for content integrity checks."""
    return hashlib.sha256(content).hexdigest()


def is_link(path: Path) -> bool:
    """Detect symbolic links and Windows NTFS junctions without following them."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def check_within(root: Path, relative: Path) -> Path:
    """Verify every existing path component stays inside root without symlinks."""
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"unsafe relative path: {relative}")
    if is_link(root):
        raise ValueError(f"workspace root is a link: {root}")
    current = root
    for part in relative.parts:
        current = current / part
        if is_link(current):
            raise ValueError(f"refusing linked path inside workspace: {current}")
    return current


def replace_file(path: Path, content: bytes) -> None:
    """Atomically replace an existing regular file preserving permissions."""
    mode = stat.S_IMODE(path.stat().st_mode)
    fd, tmp_name = tempfile.mkstemp(prefix=".adf-uninstall-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def strip_framework_ignore_block(content: bytes) -> Optional[bytes]:
    """Remove only the framework's delimited ignore block, returning None if unchanged."""
    text = content.decode("utf-8")
    if IGNORE_BEGIN not in text and IGNORE_END not in text:
        return None
    start = text.find(IGNORE_BEGIN)
    end = text.find(IGNORE_END)
    if start < 0 or end < start or text.count(IGNORE_BEGIN) != 1 or text.count(IGNORE_END) != 1:
        raise ValueError("framework ignore block is malformed; resolve manually")
    after_end = end + len(IGNORE_END)
    if after_end < len(text) and text[after_end:after_end + 2] == "\r\n":
        after_end += 2
    elif after_end < len(text) and text[after_end:after_end + 1] == "\n":
        after_end += 1
    before_text = text[:start]
    after_text = text[after_end:]
    if before_text.endswith("\n") and after_text == "":
        pass
    combined = before_text + after_text
    if combined and not combined.endswith("\n"):
        combined += "\n"
    return combined.encode("utf-8")


def plan_mcp_cleanup(path: Path, top_key: str) -> Tuple[str, Optional[bytes], str]:
    """Classify an MCP JSON file as `delete`, `edit`, `preserve`, or `none`."""
    if not path.exists():
        return "none", None, ""
    if is_link(path) or not path.is_file():
        return "preserve", None, "path is a link or non-file; preserved"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return "preserve", None, "JSON could not be parsed cleanly; preserved untouched"
    if not isinstance(raw, dict) or not isinstance(raw.get(top_key), dict):
        return "preserve", None, "unrecognized MCP structure; preserved untouched"

    servers = dict(raw[top_key])
    removed = []
    for name, matcher in CATALOG_MCP_MATCHERS.items():
        if name in servers and matcher(servers[name]):
            del servers[name]
            removed.append(name)
    if not removed:
        return "preserve", None, "contains no framework catalog MCP entries; preserved untouched"

    updated = dict(raw)
    if servers:
        updated[top_key] = servers
    else:
        del updated[top_key]

    if not updated:
        return "delete", None, f"removes framework MCP server(s): {', '.join(removed)}"
    rendered = (json.dumps(updated, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    return "edit", rendered, f"removes framework MCP server(s) ({', '.join(removed)}) while keeping custom project MCP entries"


def registered_repo_paths(workspace: Path) -> Set[str]:
    """Extract registered repository paths from config/repos.yaml without requiring PyYAML."""
    repos_yaml = workspace / "config" / "repos.yaml"
    if not repos_yaml.is_file() or is_link(repos_yaml):
        return set()
    found = set()
    for line in repos_yaml.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if stripped.startswith("path:"):
            value = stripped[len("path:"):].strip().strip('"').strip("'")
            if value:
                found.add(value)
    return found


def plan_claude_settings_cleanup(workspace: Path, expected_digest: Optional[str]) -> Tuple[str, Optional[bytes], str]:
    """Delete unmodified framework `.claude/settings.json` or surgically strip framework rules."""
    settings_path = workspace / ".claude" / "settings.json"
    if not settings_path.exists():
        return "none", None, ""
    if is_link(settings_path) or not settings_path.is_file():
        return "preserve", None, "not a regular file; preserved"
    current_bytes = settings_path.read_bytes()
    if expected_digest and digest(current_bytes) == expected_digest:
        return "delete", None, "unmodified framework .claude/settings.json"

    payload_default = PLUGIN / "payload" / ".claude" / "settings.json"
    default_deny: Set[str] = set()
    default_ask: Set[str] = set()
    if payload_default.is_file():
        try:
            default_obj = json.loads(payload_default.read_text(encoding="utf-8"))
            perms = default_obj.get("permissions", {})
            default_deny = set(perms.get("deny", []))
            default_ask = set(perms.get("ask", []))
        except ValueError:
            pass

    try:
        data = json.loads(current_bytes.decode("utf-8"))
    except ValueError:
        return "preserve", None, "modified .claude/settings.json is not valid JSON; preserved untouched"
    if not isinstance(data, dict):
        return "preserve", None, "unrecognized .claude/settings.json root; preserved untouched"

    repo_dirs = registered_repo_paths(workspace)
    changed = False
    perms = data.get("permissions")
    if isinstance(perms, dict):
        if isinstance(perms.get("deny"), list):
            filtered = [item for item in perms["deny"] if item not in default_deny]
            if len(filtered) != len(perms["deny"]):
                changed = True
                if filtered:
                    perms["deny"] = filtered
                else:
                    del perms["deny"]
        if isinstance(perms.get("ask"), list):
            filtered = [item for item in perms["ask"] if item not in default_ask]
            if len(filtered) != len(perms["ask"]):
                changed = True
                if filtered:
                    perms["ask"] = filtered
                else:
                    del perms["ask"]
        if isinstance(perms.get("additionalDirectories"), list) and repo_dirs:
            filtered = [item for item in perms["additionalDirectories"] if item not in repo_dirs]
            if len(filtered) != len(perms["additionalDirectories"]):
                changed = True
                if filtered:
                    perms["additionalDirectories"] = filtered
                else:
                    del perms["additionalDirectories"]
        if not perms:
            del data["permissions"]
            changed = True

    env_block = data.get("env")
    if isinstance(env_block, dict) and env_block.get("CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD") == "1":
        del env_block["CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD"]
        changed = True
        if not env_block:
            del data["env"]

    if not data and expected_digest is not None:
        return "delete", None, "removes framework settings from .claude/settings.json (no custom settings remain)"
    if changed:
        rendered = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        return "edit", rendered, "strips framework rules from .claude/settings.json while preserving custom settings"
    return "preserve", None, ".claude/settings.json contains custom settings only; preserved untouched"


def plan_code_workspace_cleanup(
    path: Path,
    created_by_adf: bool,
    added_paths: Set[str],
) -> Tuple[str, Optional[bytes], str]:
    """Delete an unmodified ADF `.code-workspace` file or strip only ADF-added folder entries."""
    if not path.exists():
        return "none", None, ""
    if is_link(path) or not path.is_file():
        return "preserve", None, "path is a link or non-file; preserved"
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError:
        return "preserve", None, ".code-workspace JSON could not be parsed cleanly; preserved untouched"
    if not isinstance(raw, dict) or not isinstance(raw.get("folders"), list):
        return "preserve", None, "unrecognized .code-workspace structure; preserved untouched"

    folders = raw["folders"]
    removable = set(added_paths)
    if created_by_adf:
        removable.update({".", "./"})
    remaining = [
        item for item in folders
        if not (isinstance(item, dict) and item.get("path") in removable)
    ]
    changed = len(remaining) != len(folders)
    has_custom_settings = bool(raw.get("settings"))
    extra_top_keys = set(raw.keys()) - {"folders", "settings"}

    if created_by_adf and not remaining and not has_custom_settings and not extra_top_keys:
        return "delete", None, "removes framework-generated VS Code multi-root .code-workspace file"
    if changed:
        updated = dict(raw)
        updated["folders"] = remaining
        rendered = (json.dumps(updated, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        return "edit", rendered, "removes framework repo entries from .code-workspace while keeping custom settings/folders"
    return "preserve", None, ".code-workspace contains custom project folders/settings only; preserved untouched"


def is_runtime_protected_path(relative: str, keep_runtimes: Set[str]) -> bool:
    """Return True when a managed file belongs to a runtime the user chose to keep."""
    if not keep_runtimes:
        return False
    if relative == "AGENTS.md":
        return True
    if "claude-code" in keep_runtimes:
        if relative in ("CLAUDE.md", ".claude/settings.json") or relative.startswith(".claude/skills/"):
            return True
    if "github-copilot" in keep_runtimes:
        if relative == ".github/copilot-instructions.md" or relative.startswith(".agents/skills/"):
            return True
    return False


def build_uninstall_plan(workspace: Path, keep_runtimes: Tuple[str, ...]) -> Tuple[dict, Dict[str, bytes]]:
    """Build a read-only surgical uninstall preview and edited file contents."""
    if not workspace.is_dir() or is_link(workspace):
        raise ValueError("workspace must be an existing, non-linked directory")
    manifest_path = check_within(workspace, MANIFEST)
    if not manifest_path.is_file():
        raise ValueError(f"no framework managed-files manifest found at {manifest_path}")
    state = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(state, dict) or not isinstance(state.get("files"), dict):
        raise ValueError("managed-files.json is malformed")

    keep_set = set(keep_runtimes)
    managed_files: Dict[str, str] = state["files"]
    managed_hooks: Dict[str, str] = state.get("hooks", {}) if isinstance(state.get("hooks"), dict) else {}

    delete_files: List[dict] = []
    edit_files: List[dict] = []
    delete_hooks: List[dict] = []
    delete_trees: List[str] = []
    preserved: List[str] = []
    edited_bytes: Dict[str, bytes] = {}

    for relative, recorded_digest in sorted(managed_files.items()):
        if is_runtime_protected_path(relative, keep_set):
            preserved.append(f"{relative}: kept because runtime configuration was preserved")
            continue
        target = check_within(workspace, Path(relative))
        if not target.exists():
            continue
        if not target.is_file():
            preserved.append(f"{relative}: path is no longer a regular file; preserved")
            continue
        if relative == ".claude/settings.json":
            action, content, reason = plan_claude_settings_cleanup(workspace, recorded_digest)
            if action == "delete":
                delete_files.append({"path": relative, "before": digest(target.read_bytes()), "reason": reason})
            elif action == "edit" and content is not None:
                edited_bytes[relative] = content
                edit_files.append({
                    "path": relative,
                    "before": digest(target.read_bytes()),
                    "after": digest(content),
                    "reason": reason,
                })
            elif reason:
                preserved.append(f"{relative}: {reason}")
            continue

        current_digest = digest(target.read_bytes())
        # Protect files that developers commonly repurpose for project content if modified.
        if relative in ("requirements.txt", "AGENTS.md", "CLAUDE.md") and current_digest != recorded_digest:
            preserved.append(f"{relative}: modified since setup; preserved to protect project content")
            continue

        delete_files.append({
            "path": relative,
            "before": current_digest,
            "reason": "framework-created file",
        })

    # MCP configs (.mcp.json for Claude Code, .vscode/mcp.json for GitHub Copilot)
    mcp_targets = []
    if "claude-code" not in keep_set:
        mcp_targets.append((".mcp.json", "mcpServers"))
    else:
        if (workspace / ".mcp.json").exists():
            preserved.append(".mcp.json: kept with Claude Code runtime configuration")
    if "github-copilot" not in keep_set:
        mcp_targets.append((".vscode/mcp.json", "servers"))
    else:
        if (workspace / ".vscode" / "mcp.json").exists():
            preserved.append(".vscode/mcp.json: kept with GitHub Copilot runtime configuration")

    for rel_mcp, top_key in mcp_targets:
        mcp_path = workspace / Path(rel_mcp)
        if not mcp_path.exists():
            continue
        check_within(workspace, Path(rel_mcp))
        action, content, reason = plan_mcp_cleanup(mcp_path, top_key)
        if action == "delete":
            delete_files.append({"path": rel_mcp, "before": digest(mcp_path.read_bytes()), "reason": reason})
        elif action == "edit" and content is not None:
            edited_bytes[rel_mcp] = content
            edit_files.append({
                "path": rel_mcp,
                "before": digest(mcp_path.read_bytes()),
                "after": digest(content),
                "reason": reason,
            })
        elif reason:
            preserved.append(f"{rel_mcp}: {reason}")

    # VS Code multi-root `.code-workspace` file recorded in `.adf/code-workspace.json`
    cw_meta_path = workspace / CODE_WORKSPACE_META
    if cw_meta_path.is_file() and not is_link(cw_meta_path):
        try:
            cw_meta = json.loads(cw_meta_path.read_text(encoding="utf-8"))
        except ValueError:
            cw_meta = {}
        rel_cw = cw_meta.get("path", "") if isinstance(cw_meta, dict) else ""
        if isinstance(rel_cw, str) and rel_cw and not Path(rel_cw).is_absolute() and ".." not in Path(rel_cw).parts:
            cw_path = check_within(workspace, Path(rel_cw))
            if cw_path.exists():
                if "github-copilot" in keep_set:
                    preserved.append(f"{rel_cw}: kept with GitHub Copilot runtime configuration")
                else:
                    created_by_adf = bool(cw_meta.get("created_by_adf", False))
                    meta_added = cw_meta.get("added_paths", [])
                    added_paths = (
                        {str(p) for p in meta_added if isinstance(p, str)}
                        | registered_repo_paths(workspace)
                    )
                    action, content, reason = plan_code_workspace_cleanup(cw_path, created_by_adf, added_paths)
                    if action == "delete":
                        delete_files.append({"path": rel_cw, "before": digest(cw_path.read_bytes()), "reason": reason})
                    elif action == "edit" and content is not None:
                        edited_bytes[rel_cw] = content
                        edit_files.append({
                            "path": rel_cw,
                            "before": digest(cw_path.read_bytes()),
                            "after": digest(content),
                            "reason": reason,
                        })
                    elif reason:
                        preserved.append(f"{rel_cw}: {reason}")

    # Ignore files (.gitignore and .git/info/exclude)
    for rel_ignore in (".gitignore", ".git/info/exclude"):
        ign_path = workspace / Path(rel_ignore)
        if not ign_path.exists() or is_link(ign_path) or not ign_path.is_file():
            continue
        check_within(workspace, Path(rel_ignore))
        before_bytes = ign_path.read_bytes()
        stripped = strip_framework_ignore_block(before_bytes)
        if stripped is None:
            continue
        if rel_ignore == ".gitignore" and not stripped.decode("utf-8").strip():
            delete_files.append({
                "path": rel_ignore,
                "before": digest(before_bytes),
                "reason": ".gitignore contained only the framework ignore block",
            })
        else:
            edited_bytes[rel_ignore] = stripped
            edit_files.append({
                "path": rel_ignore,
                "before": digest(before_bytes),
                "after": digest(stripped),
                "reason": "removes only the # BEGIN/END Agentic DevOps Framework block",
            })

    # Framework-managed Git hooks
    for hook_str in sorted(managed_hooks):
        hook_path = Path(hook_str)
        if not hook_path.exists():
            continue
        if is_link(hook_path) or not hook_path.is_file():
            preserved.append(f"{hook_str}: hook is a link or non-file; preserved")
            continue
        raw_hook = hook_path.read_bytes()
        if HOOK_MARKER not in raw_hook.decode("utf-8", errors="replace"):
            preserved.append(f"{hook_str}: hook is no longer a framework v2 shim; preserved")
            continue
        delete_hooks.append({"path": hook_str, "before": digest(raw_hook)})

    # Framework-owned runtime state tree (.adf, including .adf/context).
    # Never delete top-level context/ or docs/, which belong to uploaded repository docs/specs.
    for tree_name in (".adf",):
        tree_path = check_within(workspace, Path(tree_name))
        if tree_path.exists() and tree_path.is_dir():
            delete_trees.append(tree_name)

    plan = {
        "workspace": str(workspace),
        "keep_runtimes": list(sorted(keep_set)),
        "delete_files": delete_files,
        "edit_files": edit_files,
        "delete_hooks": delete_hooks,
        "delete_trees": delete_trees,
        "preserved": preserved,
    }
    return plan, edited_bytes


def plan_digest(plan: dict) -> str:
    """Compute a deterministic digest of the uninstall preview."""
    return digest(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("utf-8"))


def save_preview_record(workspace: Path, preview_hash: str, keep_runtimes: Tuple[str, ...]) -> None:
    """Persist the latest preview hash inside `.adf/uninstall-preview.json`."""
    record_path = check_within(workspace, PREVIEW_RECORD)
    record_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "preview_hash": preview_hash,
        "keep_runtimes": list(sorted(set(keep_runtimes))),
    }
    fd, tmp_name = tempfile.mkstemp(prefix=".adf-prev-", dir=str(record_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(json.dumps(payload, indent=2) + "\n")
        os.replace(tmp_name, record_path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def require_human_confirmation(workspace: Path, plan: dict, platform: Optional[str] = None) -> Tuple[bool, str]:
    """Enforce an out-of-band human confirmation dialog (or /dev/tty code) that an AI agent cannot click."""
    active_platform = platform or sys.platform
    kept = ", ".join(plan["keep_runtimes"]) if plan["keep_runtimes"] else "none"
    summary = (
        f"Delete Agentic DevOps Framework from:\n{workspace}\n\n"
        f"- Framework files to delete: {len(plan['delete_files'])}\n"
        f"- Shared config files to edit: {len(plan['edit_files'])}\n"
        f"- Framework Git hooks to remove: {len(plan['delete_hooks'])}\n"
        f"- Framework data folders to remove: {', '.join(plan['delete_trees']) or 'none'}\n"
        f"- Runtimes kept: {kept}\n\n"
        "Project source files and custom project settings will NOT be deleted."
    )

    if active_platform == "darwin":
        osascript = shutil.which("osascript") or "/usr/bin/osascript"
        if os.path.isfile(osascript):
            res = subprocess.run(
                [osascript, "-e", APPLESCRIPT_CONFIRM, "--", summary],
                capture_output=True, text=True, timeout=300, check=False,
            )
            if res.returncode == 0 and "Delete Framework" in res.stdout:
                return True, "confirmed via macOS native dialog"
            stderr = (res.stderr or "").strip()
            if "(-128)" in stderr or "User canceled" in stderr:
                return False, "cancelled by user in macOS native dialog"

    elif active_platform == "win32":
        try:
            import tkinter
            from tkinter import messagebox
            root = tkinter.Tk()
            root.withdraw()
            try:
                root.attributes("-topmost", True)
            except Exception:
                pass
            confirmed = messagebox.askyesno(
                "Agentic DevOps Framework — Confirm Uninstall",
                summary,
                default="no",
                icon="warning",
                parent=root,
            )
            root.destroy()
            return (True, "confirmed via Windows dialog") if confirmed else (False, "cancelled by user in Windows dialog")
        except Exception:
            powershell = shutil.which("powershell") or shutil.which("pwsh")
            if powershell:
                env = os.environ.copy()
                env["ADF_UNINSTALL_MSG"] = summary
                res = subprocess.run(
                    [powershell, "-NoProfile", "-NonInteractive", "-Sta", "-Command", POWERSHELL_CONFIRM],
                    env=env, capture_output=True, text=True, timeout=300, check=False,
                )
                if res.returncode == 0 and "CONFIRMED" in res.stdout:
                    return True, "confirmed via Windows MessageBox"
                if res.returncode == 2:
                    return False, "cancelled by user in Windows MessageBox"

    else:
        if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
            try:
                import tkinter
                from tkinter import messagebox
                root = tkinter.Tk()
                root.withdraw()
                confirmed = messagebox.askyesno(
                    "Agentic DevOps Framework — Confirm Uninstall",
                    summary,
                    default="no",
                    icon="warning",
                    parent=root,
                )
                root.destroy()
                return (True, "confirmed via desktop dialog") if confirmed else (False, "cancelled by user in desktop dialog")
            except Exception:
                pass
            zenity = shutil.which("zenity")
            if zenity:
                res = subprocess.run(
                    [zenity, "--question", "--default-cancel",
                     "--title=Agentic DevOps Framework — Confirm Uninstall",
                     f"--text={summary}"],
                    capture_output=True, text=True, timeout=300, check=False,
                )
                return (True, "confirmed via zenity") if res.returncode == 0 else (False, "cancelled by user in zenity")

    # Headless fallback: strictly require an interactive controlling /dev/tty with a random one-time code.
    if os.name != "nt" and sys.stdin.isatty() and os.path.exists("/dev/tty"):
        try:
            code = secrets.token_hex(3).upper()
            with open("/dev/tty", "r+", encoding="utf-8") as tty:
                tty.write(f"\n{summary}\n\nType {code} to confirm framework uninstall (or press Enter to cancel): ")
                tty.flush()
                typed = tty.readline().strip()
            if typed == code:
                return True, "confirmed via interactive /dev/tty one-time code"
            return False, "cancelled at /dev/tty confirmation prompt"
        except OSError:
            pass

    raise RuntimeError(
        "out-of-band human confirmation dialog (or interactive /dev/tty) is unavailable; "
        "the AI runtime is not permitted to approve framework deletion automatically."
    )


def prune_empty_framework_dirs(workspace: Path) -> List[str]:
    """Remove candidate framework directories bottom-up ONLY if completely empty."""
    candidates = [
        Path(".agents"),
        Path(".claude"),
        Path(".github"),
        Path(".vscode"),
        Path("config"),
        Path("scripts"),
        Path("docs") / "specs",
        Path("docs"),
        Path("workspace"),
    ]
    pruned: List[str] = []
    seen: Set[Path] = set()
    to_check: List[Path] = []
    for root_rel in candidates:
        base = workspace / root_rel
        if not base.exists() or is_link(base) or not base.is_dir():
            continue
        for sub in sorted(base.rglob("*"), key=lambda p: len(p.parts), reverse=True):
            if sub.is_dir() and not is_link(sub) and sub not in seen:
                seen.add(sub)
                to_check.append(sub)
        if base not in seen:
            seen.add(base)
            to_check.append(base)

    for directory in sorted(to_check, key=lambda p: len(p.parts), reverse=True):
        try:
            if directory.is_dir() and not is_link(directory) and not any(directory.iterdir()):
                directory.rmdir()
                pruned.append(directory.relative_to(workspace).as_posix())
        except OSError:
            continue
    return pruned


def execute_uninstall(workspace: Path, plan: dict, edited_bytes: Dict[str, bytes]) -> dict:
    """Apply verified surgical deletions and edits after human confirmation."""
    # Verify nothing changed since preview before mutating any file.
    for item in plan["delete_files"]:
        target = check_within(workspace, Path(item["path"]))
        if not target.is_file() or digest(target.read_bytes()) != item["before"]:
            raise ValueError(f"file changed since preview; re-run preview first: {target}")
    for item in plan["edit_files"]:
        target = check_within(workspace, Path(item["path"]))
        if not target.is_file() or digest(target.read_bytes()) != item["before"]:
            raise ValueError(f"shared config changed since preview; re-run preview first: {target}")
    for item in plan["delete_hooks"]:
        hook = Path(item["path"])
        if is_link(hook) or not hook.is_file() or digest(hook.read_bytes()) != item["before"]:
            raise ValueError(f"hook changed since preview; re-run preview first: {hook}")

    for item in plan["delete_files"]:
        (workspace / Path(item["path"])).unlink()

    for item in plan["edit_files"]:
        rel = item["path"]
        replace_file(workspace / Path(rel), edited_bytes[rel])

    for item in plan["delete_hooks"]:
        Path(item["path"]).unlink()

    # Clear pre-apply draft if any exists
    setup_state_script = Path(__file__).with_name("setup_state.py")
    if setup_state_script.is_file():
        subprocess.run(
            [sys.executable, str(setup_state_script), "reset", "--workspace", str(workspace)],
            capture_output=True, check=False,
        )

    for tree_name in plan["delete_trees"]:
        tree_path = check_within(workspace, Path(tree_name))
        if tree_path.exists() and not is_link(tree_path):
            shutil.rmtree(tree_path)

    pruned_dirs = prune_empty_framework_dirs(workspace)
    return {
        "deleted_files": len(plan["delete_files"]),
        "edited_files": len(plan["edit_files"]),
        "deleted_hooks": len(plan["delete_hooks"]),
        "deleted_trees": plan["delete_trees"],
        "pruned_empty_dirs": pruned_dirs,
    }


def main() -> int:
    """Preview surgical framework uninstall or execute it behind the out-of-band human gate."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument(
        "--keep-runtimes",
        nargs="*",
        choices=RUNTIMES,
        default=[],
        help="optional runtime integrations (claude-code, github-copilot) to keep in the workspace",
    )
    parser.add_argument(
        "--apply",
        metavar="APPROVED_PREVIEW_HASH",
        help="execute a previously generated preview (triggers native OS human confirmation gate)",
    )
    args = parser.parse_args()
    try:
        workspace = args.workspace.absolute()
        keep_runtimes = tuple(sorted(set(args.keep_runtimes or ())))
        plan, edited_bytes = build_uninstall_plan(workspace, keep_runtimes)
        current_hash = plan_digest(plan)

        if not args.apply:
            save_preview_record(workspace, current_hash, keep_runtimes)
            print(json.dumps({"preview_hash": current_hash, **plan}, indent=2))
            return 0

        record_path = check_within(workspace, PREVIEW_RECORD)
        if not record_path.is_file():
            raise ValueError("run uninstall_workspace.py without --apply to generate and show a preview first")
        saved = json.loads(record_path.read_text(encoding="utf-8"))
        if saved.get("preview_hash") != args.apply or args.apply != current_hash:
            raise ValueError("uninstall preview hash is stale or mismatched; generate a fresh preview")
        if saved.get("keep_runtimes") != list(keep_runtimes):
            raise ValueError("--keep-runtimes differs from the previewed selection; generate a fresh preview")

        confirmed, via = require_human_confirmation(workspace, plan)
        if not confirmed:
            print(f"UNINSTALL CANCELLED: {via}; no files were modified.", file=sys.stderr)
            return 2

        summary = execute_uninstall(workspace, plan, edited_bytes)
        print(json.dumps({"status": "uninstalled", "confirmed_via": via, **summary}, indent=2))
        return 0
    except RuntimeError as exc:
        print(f"UNINSTALL GATE BLOCKED: {exc}", file=sys.stderr)
        return 3
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"UNINSTALL BLOCKED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
