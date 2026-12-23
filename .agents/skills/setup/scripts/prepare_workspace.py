"""Preview and safely prepare a framework workspace from plugin-owned assets."""

import argparse
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


PLUGIN = Path(__file__).resolve().parents[3]
MANIFEST = Path(".adf") / "managed-files.json"
RUNTIMES = ("claude-code", "github-copilot")
LAYOUTS = ("inside", "alongside", "single-repo", "custom")
HOOK_NAMES = ("pre-commit", "pre-push")
HOOK_MARKER = "# Agentic DevOps Framework hook shim v2"
LEGACY_HOOK_MARKER = "Agentic DevOps Framework hook shim"
IGNORE_BEGIN = "# BEGIN Agentic DevOps Framework"
IGNORE_END = "# END Agentic DevOps Framework"


def digest(content: bytes) -> str:
    """Return a stable fingerprint for content and change previews."""
    return hashlib.sha256(content).hexdigest()


def is_link(path: Path) -> bool:
    """Identify symbolic links and Windows junctions without following them."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def check_path(root: Path, relative: Path) -> Path:
    """Ensure every existing path component stays within the approved root."""
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"unsafe relative path: {relative}")
    path = root
    if is_link(path):
        raise ValueError(f"workspace or plugin root is a link: {path}")
    for part in relative.parts:
        path /= part
        if is_link(path):
            raise ValueError(f"refusing linked path: {path}")
    return path


def read_manifest(workspace: Path) -> dict:
    """Read managed-file fingerprints, rejecting malformed or incomplete state."""
    path = check_path(workspace, MANIFEST)
    if not path.exists():
        return {"version": 1, "status": "ready", "layout": None, "files": {}, "hooks": {}}
    if not path.is_file():
        raise ValueError(f"managed state is not a file: {path}")
    state = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(state, dict) or state.get("version") != 1 or state.get("status") != "ready":
        raise ValueError(f"managed state is invalid or an earlier preparation was interrupted: {path}")
    if state.get("layout") not in LAYOUTS:
        raise ValueError(f"managed state has an invalid layout: {path}")
    files = state.get("files")
    if not isinstance(files, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        or not re.fullmatch(r"[a-f0-9]{64}", value)
        for key, value in files.items()
    ):
        raise ValueError(f"managed state has invalid fingerprints: {path}")
    hooks = state.setdefault("hooks", {})
    if not isinstance(hooks, dict) or any(
        not isinstance(key, str) or not isinstance(value, str)
        or not re.fullmatch(r"[a-f0-9]{64}", value)
        for key, value in hooks.items()
    ):
        raise ValueError(f"managed state has invalid hook fingerprints: {path}")
    return state


def collect_files(plugin: Path, layout: str, runtimes: tuple) -> dict:
    """Collect workspace-owned assets from the plugin without following links."""
    payload = check_path(plugin, Path("payload"))
    skills = check_path(plugin, Path("skills"))
    if not payload.is_dir() or not skills.is_dir():
        raise ValueError("the plugin payload or skills directory is missing")
    files = {}
    for source_root, destination in ((payload, Path()), (skills, Path(".agents") / "skills")):
        for source in sorted(source_root.rglob("*")):
            relative = source.relative_to(plugin)
            check_path(plugin, relative)
            if source.is_file() and "__pycache__" not in source.parts and source.suffix != ".pyc":
                target = destination / source.relative_to(source_root)
                if target == Path("CLAUDE.md") or target == Path(".claude") / "settings.json":
                    if "claude-code" not in runtimes:
                        continue
                content = source.read_bytes()
                if target == Path("config") / "repos.yaml":
                    placeholder = b'layout: ""'
                    if content.count(placeholder) != 1:
                        raise ValueError("bundled repository configuration has no unique layout placeholder")
                    content = content.replace(placeholder, f'layout: "{layout}"'.encode("ascii"), 1)
                files[target] = content
                if source_root == skills and "claude-code" in runtimes:
                    files[Path(".claude") / "skills" / source.relative_to(skills)] = content
    if "github-copilot" in runtimes:
        files[Path(".github") / "copilot-instructions.md"] = (
            b"# GitHub Copilot Instructions\n\n"
            b"Follow the shared workflow, rules, and approval gates defined in "
            b"`AGENTS.md` and the skills in `.agents/skills/`.\n"
        )
    return files


def ignore_file(workspace: Path, layout: str) -> Path:
    """Choose the layout's ignore file without following external Git metadata."""
    git_path = check_path(workspace, Path(".git"))
    if layout in ("single-repo", "custom") and git_path.exists():
        if not git_path.is_dir():
            raise ValueError("Git worktree metadata requires manual exclude integration")
        return Path(".git") / "info" / "exclude"
    return Path(".gitignore")


def ignored_content(existing: bytes, layout: str, paths: list) -> bytes:
    """Append explicit framework ignore entries while preserving existing content."""
    try:
        text = existing.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("the selected ignore file is not UTF-8") from exc
    if IGNORE_BEGIN in text or IGNORE_END in text:
        start = text.find(IGNORE_BEGIN)
        end = text.find(IGNORE_END)
        if start < 0 or end < start or text.count(IGNORE_BEGIN) != 1 or text.count(IGNORE_END) != 1:
            raise ValueError("the existing framework ignore block is malformed")
        existing_block = text[start:end + len(IGNORE_END)]
    else:
        existing_block = ""
    entries = [
        ".adf/",
        ".adf/context/",
        ".adf/worktrees/",
        ".adf/venv/",
        ".adf/managed-files.json",
        ".adf/setup-state.json",
        ".adf/uninstall-preview.json",
        ".claude/worktrees/",
    ]
    if layout == "inside":
        entries.append("workspace/")
    if layout in ("single-repo", "custom"):
        entries.extend("/" + path for path in paths)
    missing = [entry for entry in sorted(set(entries)) if entry not in text.splitlines()]
    if not missing:
        return existing
    if existing_block:
        return (text + ("" if text.endswith("\n") else "\n") + "\n".join(missing) + "\n").encode("utf-8")
    block = "\n".join([IGNORE_BEGIN, *missing, IGNORE_END])
    return (text + ("" if not text or text.endswith("\n") else "\n") + block + "\n").encode("utf-8")


def hook_shim(workspace: Path, hook: str) -> bytes:
    """Build a shim that runs the workspace-owned Python hook and fails closed."""
    root = workspace.as_posix().replace("'", "'\"'\"'")
    return (
        "#!/bin/sh\n"
        f"{HOOK_MARKER} ({hook})\n"
        f"ADF_WORKSPACE='{root}'\n"
        'for py in "$ADF_WORKSPACE/.adf/venv/Scripts/python.exe" "$ADF_WORKSPACE/.adf/venv/bin/python"; do\n'
        '  if [ -x "$py" ]; then\n'
        f'    exec "$py" "$ADF_WORKSPACE/scripts/hooks/adf_hooks.py" {hook} --workspace "$ADF_WORKSPACE" "$@"\n'
        "  fi\n"
        "done\n"
        f'echo "ADF {hook} blocked: framework Python environment not found; run setup." >&2\n'
        "exit 1\n"
    ).encode("utf-8")


def git_value(repo: Path, *args: str) -> tuple:
    """Run a read-only Git query and return its exit code and trimmed output."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), *args], text=True, capture_output=True, check=False
        )
    except OSError as exc:
        raise ValueError(f"Git is unavailable: {exc}") from exc
    return result.returncode, result.stdout.strip()


def plan_hooks(workspace: Path, repos: tuple, managed: dict, refresh: bool, replace_legacy: bool) -> list:
    """Classify each explicitly named repository's hooks without modifying anything."""
    entries = []

    def skip(repo, reason, hook="*", path=""):
        entries.append({"repo": str(repo), "hook": hook, "path": path, "action": "skip",
                        "reason": reason, "before": None, "after": None})

    if "\n" in str(workspace) or "\r" in str(workspace):
        skip(workspace, "workspace path contains line-break characters that cannot be quoted safely in a hook shim")
        return entries
    for name in repos:
        repo = Path(name)
        repo = (repo if repo.is_absolute() else workspace / repo).absolute()
        try:
            if not repo.is_dir() or is_link(repo):
                skip(repo, "target is not an existing, non-linked directory")
                continue
            code, top = git_value(repo, "rev-parse", "--show-toplevel")
            if code != 0 or Path(top).resolve() != repo.resolve():
                skip(repo, "target is not the root of a Git repository")
                continue
            code, configured = git_value(repo, "config", "--get", "core.hooksPath")
            if code == 0:
                skip(repo, f"core.hooksPath is set ({configured}); existing hook integration is not modified")
                continue
            code, hooks_dir = git_value(repo, "rev-parse", "--git-path", "hooks")
            if code != 0:
                skip(repo, "Git hook directory could not be determined")
                continue
            hooks_dir = Path(hooks_dir) if Path(hooks_dir).is_absolute() else repo / hooks_dir
            if is_link(hooks_dir):
                skip(repo, "the Git hooks directory is a link and is not followed")
                continue
        except ValueError as exc:
            skip(repo, str(exc))
            continue
        for hook in HOOK_NAMES:
            path = hooks_dir / hook
            desired = hook_shim(workspace, hook)
            entry = {"repo": str(repo), "hook": hook, "path": path.as_posix(),
                     "action": "create", "reason": "", "before": None, "after": digest(desired)}
            entries.append(entry)
            if is_link(path):
                entry.update(action="skip", reason="existing hook is a link and is not followed", after=None)
            elif path.exists() and not path.is_file():
                entry.update(action="skip", reason="existing hook is not a file", after=None)
            elif path.exists():
                content = path.read_bytes()
                current = digest(content)
                text = content.decode("utf-8", errors="replace")
                entry["before"] = current
                if content == desired:
                    entry.update(action="unchanged", after=current)
                elif HOOK_MARKER in text:
                    if managed.get(path.as_posix()) != current:
                        entry.update(action="skip", reason="managed hook has local changes", after=None)
                    elif not refresh:
                        entry.update(action="skip", reason="an explicit refresh is required", after=None)
                    else:
                        entry["action"] = "update"
                elif LEGACY_HOOK_MARKER in text:
                    if replace_legacy:
                        entry["action"] = "replace-legacy"
                    else:
                        entry.update(action="skip", after=None,
                                     reason="legacy installer hook found; confirm replacement with --replace-legacy-hooks")
                else:
                    entry.update(action="skip", after=None,
                                 reason="existing hook is not framework-managed; integrate it manually")
    return entries


def write_hook(entry: dict, content: bytes) -> None:
    """Create or replace one approved hook only if its previewed state remains."""
    path = Path(entry["path"])
    if entry["before"] is None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(content)
    else:
        if is_link(path) or not path.is_file() or digest(path.read_bytes()) != entry["before"]:
            raise ValueError(f"hook changed since preview: {path}")
        replace_file(path, content)
    path.chmod(0o755)


def make_plan(workspace: Path, plugin: Path, layout: str, runtimes: tuple, refresh: bool,
              hook_repos: tuple = (), replace_legacy: bool = False) -> tuple:
    """Build a read-only, fingerprinted preview and its desired file contents."""
    if not workspace.is_dir() or is_link(workspace):
        raise ValueError("the workspace must be an existing, non-linked directory")
    state = read_manifest(workspace)
    desired = collect_files(plugin, layout, runtimes)
    managed = state["files"]
    operations = []
    conflicts = []
    preserved = []
    if state["layout"] is not None and state["layout"] != layout:
        conflicts.append("the selected layout differs from the previously prepared layout")
    for relative, content in sorted(desired.items(), key=lambda item: str(item[0])):
        target = check_path(workspace, relative)
        key = relative.as_posix()
        if target.exists() and not target.is_file():
            conflicts.append(f"{key}: destination is not a file")
            continue
        if not target.exists():
            operations.append({"path": key, "action": "create", "before": None, "after": digest(content)})
            continue
        current = digest(target.read_bytes())
        if current == digest(content):
            continue
        if relative == Path("config") / "repos.yaml":
            if key in managed:
                preserved.append(f"{key}: existing repository configuration preserved; verify its layout")
            else:
                conflicts.append(f"{key}: existing repository configuration requires manual integration")
        elif relative.parts[0] == "config":
            preserved.append(f"{key}: existing configuration preserved")
        elif key not in managed:
            conflicts.append(f"{key}: existing file is not framework-managed")
        elif current != managed[key]:
            conflicts.append(f"{key}: managed file has local changes")
        elif not refresh:
            conflicts.append(f"{key}: an explicit refresh is required")
        else:
            operations.append({"path": key, "action": "update", "before": current, "after": digest(content)})
    ignore = ignore_file(workspace, layout)
    ignore_path = check_path(workspace, ignore)
    if ignore_path.exists() and not ignore_path.is_file():
        raise ValueError(f"ignore destination is not a file: {ignore_path}")
    original = ignore_path.read_bytes() if ignore_path.exists() else b""
    selected = [item["path"] for item in operations if item["action"] == "create"]
    updated = ignored_content(original, layout, selected)
    if updated != original:
        key = ignore.as_posix()
        desired[ignore] = updated
        operations.append({
            "path": key, "action": "append-ignore",
            "before": digest(original) if ignore_path.exists() else None,
            "after": digest(updated),
            "added_lines": [
                line for line in updated.decode("utf-8")[len(original.decode("utf-8")):].splitlines()
                if line not in ("", IGNORE_BEGIN, IGNORE_END)
            ],
        })
    directories = [Path(".adf") / "context"]
    if layout == "inside":
        directories.append(Path("workspace"))
    candidates = set()
    for relative in directories + [Path(item["path"]).parent for item in operations] + [MANIFEST.parent]:
        for directory in (relative, *relative.parents):
            if directory != Path("."):
                candidates.add(directory)
    missing_directories = []
    for directory in sorted(candidates, key=lambda value: (len(value.parts), str(value))):
        path = check_path(workspace, directory)
        if path.exists():
            if not path.is_dir():
                conflicts.append(f"{directory.as_posix()}: destination is not a directory")
        else:
            missing_directories.append(directory.as_posix())
    manifest_path = check_path(workspace, MANIFEST)
    hooks = plan_hooks(workspace, hook_repos, state["hooks"], refresh, replace_legacy)
    changes = bool(operations or missing_directories or any(
        item["action"] in ("create", "update", "replace-legacy")
        or (item["action"] == "unchanged" and item["path"] not in state["hooks"])
        for item in hooks
    ))
    plan = {
        "workspace": str(workspace), "layout": layout, "runtimes": list(runtimes),
        "refresh": refresh, "operations": operations, "directories": missing_directories,
        "conflicts": conflicts, "preserved": preserved, "hooks": hooks,
        "state": digest(manifest_path.read_bytes()) if manifest_path.exists() else None,
        "managed_state_action": ("update" if manifest_path.exists() else "create") if changes else "none",
        "managed_state_path": MANIFEST.as_posix(),
    }
    return plan, desired


def replace_file(path: Path, content: bytes) -> None:
    """Replace a previously checked file using a temporary sibling."""
    mode = stat.S_IMODE(path.stat().st_mode)
    handle, temporary = tempfile.mkstemp(prefix=".adf-", dir=str(path.parent))
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(content)
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def write_file(workspace: Path, relative: Path, content: bytes, before: str, append: bool = False) -> None:
    """Create or replace one file only if its approved previous state remains."""
    path = check_path(workspace, relative)
    path.parent.mkdir(parents=True, exist_ok=True)
    check_path(workspace, relative)
    if before is None:
        with path.open("xb") as stream:
            stream.write(content)
    else:
        if not path.is_file():
            raise ValueError(f"file changed since preview: {path}")
        previous = path.read_bytes()
        if digest(previous) != before:
            raise ValueError(f"file changed since preview: {path}")
        if append:
            if not content.startswith(previous):
                raise ValueError(f"ignore changes are not append-only: {path}")
            with path.open("ab") as stream:
                stream.write(content[len(previous):])
        else:
            replace_file(path, content)


def apply_plan(workspace: Path, plan: dict, desired: dict) -> None:
    """Apply approved changes and record an interrupted operation if necessary."""
    if plan["conflicts"]:
        raise ValueError("resolve the listed conflicts before preparing the workspace")
    if plan["managed_state_action"] == "none":
        return
    state = read_manifest(workspace)
    metadata = check_path(workspace, MANIFEST)
    metadata.parent.mkdir(parents=True, exist_ok=True)
    state["layout"] = plan["layout"]
    state["status"] = "preparing"
    write_file(workspace, MANIFEST, json.dumps(state, indent=2).encode("utf-8") + b"\n", plan["state"])
    for directory in plan["directories"]:
        path = check_path(workspace, Path(directory))
        path.mkdir(parents=True, exist_ok=True)
    for operation in plan["operations"]:
        relative = Path(operation["path"])
        write_file(
            workspace, relative, desired[relative], operation["before"],
            append=operation["action"] == "append-ignore",
        )
        if operation["action"] != "append-ignore":
            state["files"][operation["path"]] = operation["after"]
    for entry in plan["hooks"]:
        if entry["action"] in ("create", "update", "replace-legacy"):
            write_hook(entry, hook_shim(workspace, entry["hook"]))
            state["hooks"][entry["path"]] = entry["after"]
        elif entry["action"] == "unchanged":
            state["hooks"].setdefault(entry["path"], entry["after"])
    state["status"] = "ready"
    check_path(workspace, MANIFEST)
    replace_file(metadata, json.dumps(state, indent=2, sort_keys=True).encode("utf-8") + b"\n")


def verify_prepared(workspace: Path, plan: dict) -> None:
    """Verify approved writes and runtime entry points before reporting preparation."""
    state = read_manifest(workspace)
    if state["layout"] != plan["layout"]:
        raise ValueError("prepared workspace layout does not match the approved plan")
    for operation in plan["operations"]:
        path = check_path(workspace, Path(operation["path"]))
        if not path.is_file() or digest(path.read_bytes()) != operation["after"]:
            raise ValueError(f"prepared file failed verification: {path}")
    for entry in plan["hooks"]:
        if entry["action"] in ("create", "update", "replace-legacy", "unchanged"):
            hook = Path(entry["path"])
            if is_link(hook) or not hook.is_file() or digest(hook.read_bytes()) != entry["after"]:
                raise ValueError(f"installed hook failed verification: {hook}")
    required = [Path("AGENTS.md")]
    for skill in (
        "setup",
        "understand-and-plan",
        "develop-and-validate",
        "deliver",
        "orchestration",
        "dashboard",
    ):
        required.append(Path(".agents") / "skills" / skill / "SKILL.md")
        if "claude-code" in plan["runtimes"]:
            required.append(Path(".claude") / "skills" / skill / "SKILL.md")
    if "claude-code" in plan["runtimes"]:
        required.extend((Path("CLAUDE.md"), Path(".claude") / "settings.json"))
    if "github-copilot" in plan["runtimes"]:
        required.append(Path(".github") / "copilot-instructions.md")
    for relative in required:
        path = check_path(workspace, relative)
        if not path.is_file():
            raise ValueError(f"runtime discovery file is missing: {path}")
    ignore = check_path(workspace, ignore_file(workspace, plan["layout"]))
    ignore_lines = ignore.read_text(encoding="utf-8").splitlines() if ignore.is_file() else []
    if not ignore.is_file() or (".adf/" not in ignore_lines and ".adf/context/" not in ignore_lines):
        raise ValueError(f"workspace .adf ignore entry is missing: {ignore}")


def main() -> int:
    """Print the preview or apply it only with its previously approved digest."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--layout", choices=LAYOUTS, required=True)
    parser.add_argument("--runtimes", nargs="+", choices=RUNTIMES, required=True)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--hooks", nargs="+", default=[], metavar="REPO",
                        help="Git repository roots that should receive the policy hooks")
    parser.add_argument("--replace-legacy-hooks", action="store_true",
                        help="replace hook shims written by the retired installer")
    parser.add_argument("--apply", metavar="APPROVED_PREVIEW_HASH")
    args = parser.parse_args()
    try:
        workspace = args.workspace.absolute()
        runtimes = tuple(sorted(set(args.runtimes)))
        plan, desired = make_plan(
            workspace, PLUGIN, args.layout, runtimes, args.refresh,
            tuple(dict.fromkeys(args.hooks)), args.replace_legacy_hooks,
        )
        preview_hash = digest(json.dumps(plan, sort_keys=True, separators=(",", ":")).encode("utf-8"))
        if args.apply:
            if args.apply != preview_hash:
                raise ValueError("the preview changed; review and approve the new preview")
            apply_plan(workspace, plan, desired)
            verify_prepared(workspace, plan)
            print("WORKSPACE PREPARED; framework configuration and readiness are not yet verified.")
            if args.hooks:
                installed = sum(item["action"] in ("create", "update", "replace-legacy") for item in plan["hooks"])
                print(f"HOOKS: {installed} written; enforcement is not verified until a protected-branch commit is blocked.")
                for item in plan["hooks"]:
                    if item["action"] == "skip":
                        print(f"HOOK NOT INSTALLED: {item['repo']} {item['hook']}: {item['reason']}")
        else:
            print(json.dumps({"preview_hash": preview_hash, **plan}, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"WORKSPACE PREPARATION BLOCKED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
