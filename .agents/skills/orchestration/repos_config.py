"""Safely read registered repositories and synchronize runtime settings."""

import argparse
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import List, Optional, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from yaml_config import load_mapping


CODE_WORKSPACE_META = Path(".adf") / "code-workspace.json"
WINDOWS_RESERVED = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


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


def atomic_write_bytes(path: Path, content: bytes, original: Optional[bytes], mode: Optional[int]) -> None:
    """Atomically write content if path was not modified or linked concurrently."""
    path.parent.mkdir(parents=True, exist_ok=True)
    name = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
            name = output.name
            output.write(content)
        if mode is not None:
            os.chmod(name, mode)
        if is_link(path) or (path.read_bytes() if path.exists() else None) != original:
            raise ValueError(f"file changed during synchronization: {path}")
        os.replace(name, path)
        name = None
    finally:
        if name is not None and os.path.exists(name):
            os.unlink(name)


def safe_workspace_filename(workspace: Path) -> str:
    """Build a portable, Windows-safe `<workspace>.code-workspace` filename."""
    cleaned = re.sub(r"[^A-Za-z0-9._ -]+", "-", workspace.name).strip(" .")
    if not cleaned or cleaned.upper().split(".")[0] in WINDOWS_RESERVED:
        cleaned = "adf-workspace"
    return f"{cleaned}.code-workspace"


def external_repositories(workspace: Path, entries: List[Tuple[str, str, str]]) -> List[Tuple[str, str, str]]:
    """Return registered repositories whose resolved path lives outside `workspace`."""
    ws_resolved = workspace.resolve()
    external: List[Tuple[str, str, str]] = []
    for name, repo_path, branch in entries:
        raw = Path(repo_path)
        candidate = (raw if raw.is_absolute() else (workspace / raw)).resolve()
        if candidate != ws_resolved and ws_resolved not in candidate.parents:
            external.append((name, repo_path, branch))
    return external


def copilot_configured(workspace: Path) -> bool:
    """Return True when GitHub Copilot runtime discovery or MCP files exist in workspace."""
    if (workspace / ".github" / "copilot-instructions.md").is_file():
        return True
    if (workspace / ".vscode" / "mcp.json").is_file():
        return True
    setup_state = workspace / ".adf" / "setup-state.json"
    if setup_state.is_file() and not is_link(setup_state):
        try:
            state = json.loads(setup_state.read_text(encoding="utf-8"))
            runtimes = state.get("data", {}).get("runtimes", [])
            if isinstance(runtimes, list) and "github-copilot" in runtimes:
                return True
        except ValueError:
            pass
    return False


def claude_configured(workspace: Path, settings_path: Path) -> bool:
    """Return True when Claude Code runtime files exist in workspace."""
    return (
        settings_path.is_file()
        or (workspace / "CLAUDE.md").is_file()
        or (workspace / ".claude" / "skills").is_dir()
        or (workspace / ".mcp.json").is_file()
    )


def repositories(path: Path) -> list:
    """Validate repository entries before using them in shell commands."""
    data = load_mapping(path)
    entries = data.get("repos", [])
    if not isinstance(entries, list):
        raise ValueError("repos must be a list")
    result = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("each repository must be a mapping")
        values = []
        for key in ("name", "path", "default_branch"):
            value = entry.get(key, "")
            if not isinstance(value, str) or any(char in value for char in "\t\r\n"):
                raise ValueError(f"repository {key} must be a single-line string")
            values.append(value.strip())
        name, repo_path, branch = values
        if not name or not repo_path:
            raise ValueError("repository name and path are required")
        result.append((name, repo_path, branch or "main"))
    return result


def sync_settings(path: Path, entries: list) -> None:
    """Preserve existing settings while updating registered directory paths."""
    if is_link(path):
        raise ValueError("refusing to overwrite linked settings")
    if path.exists():
        original = path.read_bytes()
        settings = json.loads(original.decode("utf-8-sig"))
        mode = stat.S_IMODE(path.stat().st_mode)
    else:
        original = None
        settings = {}
        mode = None
    if not isinstance(settings, dict):
        raise ValueError("settings must be a JSON object")
    permissions = settings.setdefault("permissions", {})
    if not isinstance(permissions, dict):
        raise ValueError("settings permissions must be an object")
    existing = permissions.get("additionalDirectories", [])
    if not isinstance(existing, list) or not all(isinstance(item, str) for item in existing):
        raise ValueError("settings additionalDirectories must be a list of strings")
    paths = list(dict.fromkeys([*existing, *(entry[1] for entry in entries)]))
    permissions["additionalDirectories"] = paths
    content = (json.dumps(settings, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if content != original:
        atomic_write_bytes(path, content, original, mode)
    print(f"Synced {len(paths)} repo path(s) to {path}")


def ensure_git_exclude_entry(workspace: Path, relative_name: str) -> None:
    """Add `/<relative_name>` inside the framework ignore block of `.git/info/exclude` if present."""
    git_dir = workspace / ".git"
    exclude = git_dir / "info" / "exclude"
    if not git_dir.is_dir() or is_link(git_dir) or not exclude.is_file() or is_link(exclude):
        return
    original = exclude.read_bytes()
    text = original.decode("utf-8")
    entry = f"/{relative_name}"
    if entry in text.splitlines():
        return
    end_marker = "# END Agentic DevOps Framework"
    if end_marker in text:
        idx = text.find(end_marker)
        updated = text[:idx] + entry + "\n" + text[idx:]
    else:
        prefix = "" if not text or text.endswith("\n") else "\n"
        updated = (
            text + prefix
            + "# BEGIN Agentic DevOps Framework\n"
            + entry + "\n"
            + end_marker + "\n"
        )
    atomic_write_bytes(
        exclude,
        updated.encode("utf-8"),
        original,
        stat.S_IMODE(exclude.stat().st_mode),
    )


def sync_code_workspace(workspace: Path, target: Path, external_entries: List[Tuple[str, str, str]]) -> None:
    """Create or update a VS Code `.code-workspace` file for Copilot external multi-repo setups."""
    if not external_entries:
        return
    if is_link(workspace) or is_link(target):
        raise ValueError("refusing to overwrite linked .code-workspace file")
    existed_before = target.exists()
    if existed_before:
        original = target.read_bytes()
        data = json.loads(original.decode("utf-8-sig"))
        mode = stat.S_IMODE(target.stat().st_mode)
    else:
        original = None
        data = {}
        mode = None
    if not isinstance(data, dict):
        raise ValueError(".code-workspace must be a JSON object")
    folders = data.get("folders", [])
    if not isinstance(folders, list) or not all(isinstance(item, dict) and isinstance(item.get("path"), str) for item in folders):
        raise ValueError(".code-workspace folders must be a list of objects with string path")

    updated_folders = list(folders)
    seen_paths = {item["path"] for item in updated_folders}
    if "." not in seen_paths and "./" not in seen_paths:
        updated_folders.insert(0, {"name": workspace.name, "path": "."})
        seen_paths.add(".")

    newly_added: List[str] = []
    for name, repo_path, _branch in external_entries:
        if repo_path not in seen_paths:
            updated_folders.append({"name": name, "path": repo_path})
            seen_paths.add(repo_path)
            newly_added.append(repo_path)

    data["folders"] = updated_folders
    if "settings" not in data:
        data["settings"] = {}
    elif not isinstance(data["settings"], dict):
        raise ValueError(".code-workspace settings must be a JSON object")

    content = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    if content != original:
        atomic_write_bytes(target, content, original, mode)

    # Record ownership inside gitignored `.adf/code-workspace.json` so surgical uninstall cleans up safely.
    try:
        rel_target = target.resolve().relative_to(workspace.resolve()).as_posix()
    except ValueError:
        rel_target = ""
    if rel_target and ".." not in Path(rel_target).parts:
        meta_path = workspace / CODE_WORKSPACE_META
        if not is_link(meta_path):
            prior_created = not existed_before
            prior_added: List[str] = []
            meta_original = meta_path.read_bytes() if meta_path.is_file() else None
            meta_mode = stat.S_IMODE(meta_path.stat().st_mode) if meta_path.is_file() else None
            if meta_original is not None:
                try:
                    existing_meta = json.loads(meta_original.decode("utf-8"))
                    if isinstance(existing_meta, dict) and existing_meta.get("path") == rel_target:
                        prior_created = bool(existing_meta.get("created_by_adf", False))
                        if isinstance(existing_meta.get("added_paths"), list):
                            prior_added = [str(p) for p in existing_meta["added_paths"]]
                except ValueError:
                    pass
            merged_added = list(dict.fromkeys([*prior_added, *(entry[1] for entry in external_entries if entry[1] in newly_added or prior_created)]))
            meta_payload = {
                "path": rel_target,
                "created_by_adf": prior_created,
                "added_paths": merged_added,
            }
            meta_bytes = (json.dumps(meta_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
            if meta_bytes != meta_original:
                atomic_write_bytes(meta_path, meta_bytes, meta_original, meta_mode)
            if prior_created:
                ensure_git_exclude_entry(workspace, rel_target)

    print(f"Synced {len(external_entries)} external repo(s) to {target}")


def main() -> int:
    """Run a repository configuration operation and report invalid input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("list", "sync-settings"))
    parser.add_argument("--repos", type=Path, required=True)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--settings", type=Path)
    parser.add_argument("--settings-explicit", action="store_true")
    parser.add_argument("--code-workspace", type=Path)
    args = parser.parse_args()
    try:
        entries = repositories(args.repos)
        if args.operation == "list":
            sys.stdout.reconfigure(newline="\n")
            for entry in entries:
                print("\t".join(entry))
        else:
            workspace = args.workspace.resolve() if args.workspace is not None else None
            settings_path = args.settings
            if settings_path is None and workspace is not None:
                settings_path = workspace / ".claude" / "settings.json"
            if settings_path is None and args.code_workspace is None:
                raise ValueError("--settings or --workspace is required for sync-settings")

            has_copilot = copilot_configured(workspace) if workspace is not None else False
            has_claude = claude_configured(workspace, settings_path) if (workspace is not None and settings_path is not None) else True

            # Update Claude settings when explicitly requested, when Claude is present, or when no runtime marker exists yet.
            if settings_path is not None and (args.settings_explicit or args.workspace is None or has_claude or not has_copilot):
                sync_settings(settings_path, entries)

            # Generate/update `<workspace>.code-workspace` ONLY for GitHub Copilot (or explicit --code-workspace) with external repos.
            if args.code_workspace is not None:
                cw_workspace = workspace or args.code_workspace.resolve().parent
                ext = external_repositories(cw_workspace, entries)
                sync_code_workspace(cw_workspace, args.code_workspace, ext)
            elif workspace is not None and has_copilot:
                ext = external_repositories(workspace, entries)
                if ext:
                    target = workspace / safe_workspace_filename(workspace)
                    sync_code_workspace(workspace, target, ext)
    except (OSError, UnicodeError, json.JSONDecodeError, yaml.YAMLError, ValueError) as exc:
        message = "invalid or ambiguous repository YAML" if isinstance(exc, yaml.YAMLError) else str(exc)
        print(f"ERROR: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
