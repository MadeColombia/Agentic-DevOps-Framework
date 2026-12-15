"""Safely read registered repositories and synchronize runtime settings."""

import argparse
import json
import os
import stat
import sys
import tempfile
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
from yaml_config import load_mapping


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
    if path.is_symlink():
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
        path.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
                name = output.name
                output.write(content)
            if mode is not None:
                os.chmod(name, mode)
            if path.is_symlink() or (path.read_bytes() if path.exists() else None) != original:
                raise ValueError("settings changed during synchronization")
            os.replace(name, path)
            name = None
        finally:
            if name is not None:
                os.unlink(name)
    print(f"Synced {len(paths)} repo path(s) to {path}")


def main() -> int:
    """Run a repository configuration operation and report invalid input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("list", "sync-settings"))
    parser.add_argument("--repos", type=Path, required=True)
    parser.add_argument("--settings", type=Path)
    args = parser.parse_args()
    try:
        entries = repositories(args.repos)
        if args.operation == "list":
            sys.stdout.reconfigure(newline="\n")
            for entry in entries:
                print("\t".join(entry))
        else:
            if args.settings is None:
                raise ValueError("--settings is required for sync-settings")
            sync_settings(args.settings, entries)
    except (OSError, UnicodeError, json.JSONDecodeError, yaml.YAMLError, ValueError) as exc:
        message = "invalid or ambiguous repository YAML" if isinstance(exc, yaml.YAMLError) else str(exc)
        print(f"ERROR: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
