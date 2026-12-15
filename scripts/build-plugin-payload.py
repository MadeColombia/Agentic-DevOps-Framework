#!/usr/bin/env python3
"""Refresh or verify the framework assets bundled with the discovery plugin."""

import argparse
import stat
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
PAYLOAD = ROOT / ".agents" / "payload"
ASSETS = (
    "AGENTS.md",
    "CLAUDE.md",
    ".claude/settings.json",
    "config/evidence.yaml",
    "config/execution.yaml",
    "config/providers.yaml",
    "config/repos.yaml",
    "requirements.txt",
    "scripts/gate-check.sh",
    "scripts/gate_checks.py",

    "scripts/run-gate-python.sh",
    "scripts/run-python.sh",
    "scripts/yaml_config.py",
    "scripts/hooks/adf_hooks.py",
)


def has_symlink(path: Path, root: Path) -> bool:
    """Reject symbolic links and Windows reparse points beneath the root."""
    for candidate in (path, *path.parents):
        try:
            attributes = getattr(candidate.lstat(), "st_file_attributes", 0)
        except FileNotFoundError:
            attributes = 0
        if candidate.is_symlink() or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            return True
        if candidate == root:
            return False
    raise ValueError(f"path is outside its expected root: {path}")


def build_payload(write: bool) -> int:
    """Check all bundled assets or explicitly refresh them from their sources."""
    if has_symlink(PAYLOAD, ROOT):
        raise ValueError(f"refusing symlinked payload: {PAYLOAD}")
    expected = {Path(path) for path in ASSETS}
    if PAYLOAD.exists():
        for path in PAYLOAD.rglob("*"):
            if has_symlink(path, ROOT):
                raise ValueError(f"refusing symlinked payload path: {path}")
            if path.is_file() and path.relative_to(PAYLOAD) not in expected:
                raise ValueError(f"unexpected payload file: {path}; review it manually")

    errors = []
    for relative in sorted(expected):
        source = ROOT / relative
        target = PAYLOAD / relative
        if has_symlink(source, ROOT) or not source.is_file():
            raise ValueError(f"asset source is missing or symlinked: {source}")
        if has_symlink(target, ROOT):
            raise ValueError(f"refusing symlinked payload path: {target}")
        if target.exists() and not target.is_file():
            raise ValueError(f"payload destination is not a file: {target}")
    for relative in sorted(expected):
        source = ROOT / relative
        target = PAYLOAD / relative
        source_bytes = source.read_bytes()
        if target.is_file() and target.read_bytes() == source_bytes:
            continue
        if write:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(source_bytes)
            print(f"Updated {target.relative_to(ROOT)}")
        else:
            errors.append(str(target.relative_to(ROOT)))
    if errors:
        print("Plugin payload is missing or out of date:", file=sys.stderr)
        for path in sorted(errors):
            print(f"  {path}", file=sys.stderr)
        print("Run python scripts/build-plugin-payload.py --write and review the changes.", file=sys.stderr)
        return 1
    print("PLUGIN PAYLOAD READY")
    return 0


def main() -> int:
    """Handle the refresh flag and report packaging errors."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="refresh the generated payload")
    args = parser.parse_args()
    try:
        return build_payload(args.write)
    except (OSError, ValueError) as exc:
        print(f"PLUGIN PAYLOAD ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
