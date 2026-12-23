"""Verify workspace configuration and report readiness without Ruby."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from yaml_config import load_mapping


SKILLS = (
    "setup",
    "understand-and-plan",
    "develop-and-validate",
    "deliver",
    "orchestration",
    "dashboard",
)
SECRET_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"ghp_[A-Za-z0-9]+",
        r"github_pat_[A-Za-z0-9_]+",
        r"ATATT[A-Za-z0-9_\-=]+",
        r"sk-[A-Za-z0-9]{16,}",
        r"Bearer\s+(?!\$\{)[A-Za-z0-9._\-]{10,}",
    )
)


class Verifier:
    """Track and report readiness checks without exposing file contents."""

    def __init__(self) -> None:
        """Initialize the failure count."""
        self.failures = 0

    def check(self, condition: bool, message: str) -> None:
        """Print a check result and record failures."""
        print(f"  {'PASS' if condition else 'FAIL'}: {message}")
        if not condition:
            self.failures += 1

    def check_json(self, path: Path, label: str) -> None:
        """Check JSON syntax without printing potentially sensitive content."""
        try:
            json.loads(path.read_text(encoding="utf-8-sig"))
        except (json.JSONDecodeError, UnicodeError) as exc:
            self.check(False, f"{label} JSON error: {type(exc).__name__}")
        else:
            self.check(True, f"{label} parses as valid JSON")

    def check_secrets(self, path: Path, label: str) -> None:
        """Reject known token formats without echoing their values."""
        text = path.read_text(encoding="utf-8-sig")
        self.check(not any(pattern.search(text) for pattern in SECRET_PATTERNS), label)


def git_check(workspace: Path, *arguments: str) -> bool:
    """Run a bounded read-only Git check and report process failures."""
    result = subprocess.run(
        ["git", "-C", str(workspace), *arguments],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return result.returncode == 0


def validate_documentation_sources(value: object) -> None:
    """Reject ambiguous documentation configuration without exposing its contents."""
    if not isinstance(value, dict):
        raise ValueError("docs must be a mapping")
    legacy_type = value.get("type", "")
    legacy_space = value.get("space_key", "")
    sources = value.get("sources", [])
    if not isinstance(legacy_type, str) or not isinstance(legacy_space, str):
        raise ValueError("legacy documentation type and space_key must be strings")
    if legacy_type not in ("", "none", "confluence", "repo-docs", "azure-wiki"):
        raise ValueError("unsupported legacy documentation source")
    if not isinstance(sources, list):
        raise ValueError("docs.sources must be a list")
    if sources and (legacy_type or legacy_space):
        raise ValueError("choose either legacy documentation settings or docs.sources")
    if not sources and legacy_type in ("", "none") and legacy_space:
        raise ValueError("documentation space_key requires a selected source")
    seen = set()
    for source in sources:
        if not isinstance(source, dict) or set(source) != {"type", "space_key"}:
            raise ValueError("each documentation source must contain type and space_key")
        kind = source["type"]
        space = source["space_key"]
        if not isinstance(kind, str) or kind not in ("confluence", "repo-docs", "azure-wiki"):
            raise ValueError("unsupported documentation source")
        if not isinstance(space, str) or not space.strip():
            raise ValueError("each documentation source needs a space key or path")
        key = (kind, space.strip())
        if key in seen:
            raise ValueError("duplicate documentation source")
        seen.add(key)


def verify(workspace: Path, config_dir: Path) -> int:
    """Check existing workspace files, Git ignores, and configuration hygiene."""
    checks = Verifier()
    print(f"Verifying Agentic DevOps Framework workspace: {workspace}")
    checks.check((workspace / "AGENTS.md").exists(), "AGENTS.md exists at workspace root")
    for skill in SKILLS:
        path = workspace / ".agents" / "skills" / skill / "SKILL.md"
        valid = path.is_file() and re.match(r"\A---\r?\n.*?\r?\n---", path.read_text(encoding="utf-8"), re.S)
        checks.check(bool(valid), f".agents/skills/{skill}/SKILL.md exists with valid frontmatter")

    claude_skills = workspace / ".claude" / "skills"
    if claude_skills.is_dir():
        for skill in SKILLS:
            checks.check((claude_skills / skill / "SKILL.md").exists(), f".claude/skills/{skill} resolves to SKILL.md")
    claude_settings = workspace / ".claude" / "settings.json"
    if claude_settings.exists():
        checks.check_json(claude_settings, ".claude/settings.json")

    for name in ("repos.yaml", "providers.yaml", "execution.yaml", "evidence.yaml"):
        path = config_dir / name
        if not path.exists():
            checks.check(False, f"config/{name} exists")
            continue
        try:
            data = load_mapping(path)
        except (yaml.YAMLError, ValueError):
            checks.check(False, f"config/{name} YAML error: invalid or ambiguous mapping")
        else:
            checks.check(True, f"config/{name} parses as YAML mapping")
            if name == "providers.yaml":
                checks.check("runtime" not in data, "config/providers.yaml has no team-wide runtime lock")
                if "docs" in data:
                    try:
                        validate_documentation_sources(data["docs"])
                    except ValueError as exc:
                        checks.check(False, f"config/providers.yaml documentation: {exc}")
                    else:
                        checks.check(True, "config/providers.yaml documentation sources are unambiguous")
            if name == "repos.yaml" and isinstance(data.get("repos"), list):
                for repo in data["repos"]:
                    if isinstance(repo, dict) and isinstance(repo.get("path"), str) and repo["path"]:
                        repo_path = repo["path"]
                        resolved = workspace / repo_path
                        valid = resolved.is_dir() and git_check(resolved, "rev-parse", "--git-dir")
                        checks.check(valid, f"registered repo {repo.get('name')} exists as a Git repo at {repo_path}")
        checks.check_secrets(path, f"config/{name} contains no hardcoded secrets")

    if git_check(workspace, "rev-parse", "--git-dir"):
        checks.check(
            git_check(workspace, "check-ignore", "-q", ".adf/context/test.md"),
            ".adf/context/ is ignored by Git (.gitignore or .git/info/exclude)",
        )
    else:
        print("  NOTE: workspace is not a Git repository; skipping git check-ignore.")

    for name in (".mcp.json", ".vscode/mcp.json"):
        path = workspace / name
        if path.exists():
            checks.check_json(path, name)
            checks.check_secrets(path, f"{name} contains no hardcoded tokens")

    cw_meta = workspace / ".adf" / "code-workspace.json"
    if cw_meta.is_file():
        try:
            cw_rel = json.loads(cw_meta.read_text(encoding="utf-8")).get("path", "")
        except ValueError:
            cw_rel = ""
        if isinstance(cw_rel, str) and cw_rel and ".." not in Path(cw_rel).parts:
            cw_path = workspace / cw_rel
            if cw_path.exists():
                checks.check_json(cw_path, cw_rel)
                checks.check_secrets(cw_path, f"{cw_rel} contains no hardcoded tokens")

    if checks.failures:
        print(f"\nVERIFY SETUP FAILED with {checks.failures} error(s).")
        return 1
    print("\nLOCAL SETUP CHECK PASS: live provider and hook verification may still be required.")
    return 0


def main() -> int:
    """Parse workspace arguments and report filesystem or Git failures."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument("--config-dir", type=Path)
    args = parser.parse_args()
    try:
        workspace = args.workspace.resolve(strict=True)
        if not workspace.is_dir():
            raise ValueError(f"workspace is not a directory: {workspace}")
        return verify(workspace, args.config_dir or workspace / "config")
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"VERIFY SETUP FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
