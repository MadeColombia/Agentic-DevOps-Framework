"""Provision the framework's isolated Python dependency environment."""

import argparse
import re
import stat
import subprocess
import sys
import venv
from pathlib import Path


LOCK = Path(__file__).resolve().parent.parent / "references" / "requirements.lock"
MARKER = "agentic-devops-framework:python-environment:1\n"


def expected_version(lock: Path) -> str:
    """Read the exact approved PyYAML version from the bundled lock."""
    content = lock.read_text(encoding="utf-8")
    match = re.search(r"^PyYAML==(\d+\.\d+\.\d+)\s*\\\s*$", content, re.MULTILINE)
    if not match or "--hash=sha256:" not in content:
        raise ValueError(f"{lock}: invalid PyYAML lock")
    return match.group(1)


def environment_python(environment: Path) -> Path:
    """Return the Python executable location for this platform."""
    if sys.platform == "win32":
        return environment / "Scripts" / "python.exe"
    return environment / "bin" / "python"


def is_link_or_reparse_point(path: Path) -> bool:
    """Reject symlinks and Windows junctions in framework-managed paths."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def verify_environment(environment: Path, version: str) -> None:
    """Check that the isolated interpreter can import the locked PyYAML version."""
    executable = environment_python(environment)
    if not executable.is_file():
        raise ValueError(f"managed Python executable is missing: {executable}")
    check = subprocess.run(
        [
            str(executable), "-I", "-c",
            "import importlib.metadata,sys,yaml;"
            "print(importlib.metadata.version('PyYAML'));"
            "sys.exit(sys.prefix == sys.base_prefix)",
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if check.returncode != 0 or check.stdout.strip() != version:
        raise ValueError(f"managed environment is unavailable or does not contain PyYAML {version}")


def provision(workspace: Path, lock: Path) -> Path:
    """Create or safely reuse an isolated environment without modifying existing ones."""
    if sys.version_info < (3, 10):
        raise ValueError("Python 3.10 or newer is required")
    if not workspace.is_dir():
        raise ValueError(f"workspace does not exist: {workspace}")
    version = expected_version(lock)
    managed_dir = workspace / ".adf"
    environment = managed_dir / "venv"
    marker = environment / ".adf-managed"
    if is_link_or_reparse_point(managed_dir) or is_link_or_reparse_point(environment):
        raise ValueError("refusing to use a symlinked .adf directory or environment")
    if environment.exists():
        if not environment.is_dir() or is_link_or_reparse_point(marker) or not marker.is_file():
            raise ValueError(f"existing environment is not managed by the framework: {environment}")
        if marker.read_text(encoding="utf-8") != MARKER:
            raise ValueError(f"unrecognized environment marker: {marker}")
        verify_environment(environment, version)
        return environment_python(environment)
    if managed_dir.exists() and not managed_dir.is_dir():
        raise ValueError(f"framework data path is not a directory: {managed_dir}")
    managed_dir.mkdir(exist_ok=True)
    environment.mkdir()
    try:
        venv.EnvBuilder(with_pip=True, symlinks=False).create(environment)
        executable = environment_python(environment)
        subprocess.run(
            [
                str(executable), "-I", "-m", "pip", "--isolated", "install", "--no-input",
                "--disable-pip-version-check", "--no-deps", "--only-binary=:all:",
                "--require-hashes", "-r", str(lock),
            ],
            check=True,
            timeout=300,
        )
        verify_environment(environment, version)
        marker.write_text(MARKER, encoding="utf-8")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        raise RuntimeError(
            f"Python environment setup failed at {environment}: {exc}. "
            "The incomplete directory was left untouched; review it before retrying."
        ) from exc
    return executable


def main() -> int:
    """Require explicit confirmation and report any provisioning failure."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--confirmed", action="store_true")
    args = parser.parse_args()
    if not args.confirmed:
        print("SETUP BLOCKED: explicit confirmation is required before provisioning.", file=sys.stderr)
        return 2
    if sys.version_info[:2] == (3, 10):
        print(
            "WARNING: Python 3.10 no longer receives upstream security fixes; "
            "consider upgrading to a supported version.",
            file=sys.stderr,
        )
    try:
        executable = provision(args.workspace.resolve(), LOCK)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"SETUP BLOCKED: {exc}", file=sys.stderr)
        return 1
    print(f"PYTHON ENVIRONMENT READY: {executable}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
