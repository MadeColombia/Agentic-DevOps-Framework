"""Detect a candidate repository configuration without Bash or Ruby."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml


DEFAULT_BRANCH_PATTERN = "feature/{task_id}"

PR_TEMPLATES = (
    ".github/pull_request_template.md",
    ".github/PULL_REQUEST_TEMPLATE.md",
    "docs/pull_request_template.md",
    ".azuredevops/pull_request_template.md",
    "pull_request_template.md",
)

DOCS_CANDIDATES = (
    "docs",
    "documentation",
)

GITHUB_REMOTE = re.compile(
    r"(?:https?://(?:[^/@]+@)?github\.com/|git@github\.com:|ssh://git@github\.com/)"
    r"(?P<org>[A-Za-z0-9_.-]+)/(?P<repo>[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)
ADO_DEV_REMOTE = re.compile(
    r"(?:https?://(?:[^/@]+@)?dev\.azure\.com/|git@ssh\.dev\.azure\.com:v3/)"
    r"(?P<org>[A-Za-z0-9_.-]+)/(?P<project>[A-Za-z0-9_.%20-]+)/(?:_git/)?(?P<repo>[A-Za-z0-9_.%20-]+?)(?:\.git)?/?$"
)
ADO_VSTS_REMOTE = re.compile(
    r"https?://(?:[^/@]+@)?(?P<org>[A-Za-z0-9_.-]+)\.visualstudio\.com/"
    r"(?:DefaultCollection/)?(?P<project>[A-Za-z0-9_.%20-]+)/_git/(?P<repo>[A-Za-z0-9_.%20-]+?)(?:\.git)?/?$"
)


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """Run a bounded read-only Git query for the selected repository."""
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        check=False,
    )


def default_branch(repo: Path) -> str:
    """Detect the remote default, common local branches, or current branch."""
    remote = git(repo, "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
    if remote.returncode == 0:
        return remote.stdout.strip().removeprefix("origin/")
    if remote.returncode != 1:
        raise ValueError(f"cannot determine remote default branch: {remote.stderr.strip()}")
    for branch in ("main", "master"):
        result = git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}")
        if result.returncode == 0:
            return branch
        if result.returncode not in (1, 128):
            raise ValueError(f"cannot inspect branch {branch}: {result.stderr.strip()}")
    current = git(repo, "symbolic-ref", "--quiet", "--short", "HEAD")
    if current.returncode == 0:
        return current.stdout.strip()
    if current.returncode == 1:
        return "main"
    raise ValueError(f"cannot determine current branch: {current.stderr.strip()}")


def parse_remote_url(raw_url: str) -> dict:
    """Extract secret-free host, org/owner, and project metadata from a Git remote URL."""
    url = (raw_url or "").strip()
    match = GITHUB_REMOTE.match(url)
    if match:
        return {
            "host": "github",
            "org": match.group("org"),
            "project": match.group("repo"),
        }
    for pattern in (ADO_DEV_REMOTE, ADO_VSTS_REMOTE):
        match = pattern.match(url)
        if match:
            return {
                "host": "azure-devops",
                "org": match.group("org"),
                "project": match.group("project").replace("%20", " "),
            }
    return {"host": "", "org": "", "project": ""}


def adaptive_context_dirs(repo: Path) -> dict:
    """Adapt to an existing docs folder (reusing its specs subfolder if present), or fall back to context/."""
    existing_docs = next((name for name in DOCS_CANDIDATES if (repo / name).is_dir()), "")
    context_dir = existing_docs or "context"
    specs_dir = f"{context_dir}/specs"
    return {
        "docs_dir": existing_docs,
        "context_dir": context_dir,
        "specs_dir": specs_dir,
    }


def remote_and_docs_metadata(repo: Path) -> dict:
    """Inspect origin remote metadata and conventional docs directories without exposing credentials."""
    remote = git(repo, "remote", "get-url", "origin")
    parsed = parse_remote_url(remote.stdout if remote.returncode == 0 else "")
    dirs = adaptive_context_dirs(repo)
    return {**parsed, "docs_dir": dirs["docs_dir"], "context_dir": dirs["context_dir"], "specs_dir": dirs["specs_dir"]}


def commands(repo: Path) -> dict:
    """Detect conventional install and validation commands without executing them."""
    result = {"install": "", "lint": "", "test": "", "build": ""}
    package = repo / "package.json"
    if package.is_file():
        try:
            data = json.loads(package.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, UnicodeError) as exc:
            raise ValueError(f"Cannot read package.json: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("scripts", {}), dict):
            raise ValueError("Cannot read package.json: package and scripts must be objects")
        scripts = data.get("scripts", {})
        manager = "pnpm" if (repo / "pnpm-lock.yaml").is_file() else "yarn" if (repo / "yarn.lock").is_file() else "npm"
        prefix = "npm run" if manager == "npm" else manager
        result["install"] = f"{manager} install"
        result["lint"] = f"{prefix} lint" if "lint" in scripts else ""
        result["test"] = ("npm test" if manager == "npm" else f"{manager} test") if "test" in scripts else ""
        result["build"] = f"{prefix} build" if "build" in scripts else ""
    elif (repo / "pyproject.toml").is_file() or (repo / "requirements.txt").is_file():
        result["test"] = "pytest"
        project = repo / "pyproject.toml"
        if project.is_file() and "ruff" in project.read_text(encoding="utf-8").lower():
            result["lint"] = "ruff check ."
    elif (repo / "go.mod").is_file():
        result.update(lint="go vet ./...", test="go test ./...", build="go build ./...")
    elif (repo / "pom.xml").is_file():
        result.update(test="mvn test", build="mvn package -DskipTests")
    elif (repo / "build.gradle").is_file() or (repo / "build.gradle.kts").is_file():
        result.update(test="./gradlew test", build="./gradlew build")
    elif (repo / "Makefile").is_file():
        makefile = (repo / "Makefile").read_text(encoding="utf-8")
        for name in ("lint", "test", "build"):
            if re.search(rf"^{name}:", makefile, re.MULTILINE):
                result[name] = f"make {name}"
    return result


def main() -> int:
    """Validate the selected repository and print an encoded YAML proposal (or JSON metadata)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_path", type=Path)
    parser.add_argument("--display-path")
    parser.add_argument(
        "--print-remote-meta",
        action="store_true",
        help="print secret-free Git remote host/org/project and detected docs folder as JSON",
    )
    args = parser.parse_args()
    try:
        repo = args.repo_path.resolve(strict=True)
        if not repo.is_dir():
            raise ValueError(f"not a directory: {repo}")
        if git(repo, "rev-parse", "--git-dir").returncode != 0:
            raise ValueError(f"not a Git repository: {repo}")
        if args.print_remote_meta:
            print(json.dumps(remote_and_docs_metadata(repo), indent=2))
            return 0
        dirs = adaptive_context_dirs(repo)
        entry = {
            "name": repo.name,
            "path": args.display_path if args.display_path is not None else str(args.repo_path),
            "default_branch": default_branch(repo),
            "branch_pattern": DEFAULT_BRANCH_PATTERN,
            "context_dir": dirs["context_dir"],
            "specs_dir": dirs["specs_dir"],
            "pr_template": next((name for name in PR_TEMPLATES if (repo / name).is_file()), ""),
            "commands": commands(repo),
        }
        sys.stdout.write(yaml.safe_dump([entry], sort_keys=False, allow_unicode=True))
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
