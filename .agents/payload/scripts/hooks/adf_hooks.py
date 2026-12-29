"""Git and Claude Code policy hooks that enforce branch protection and approval gates."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path


TASK_PATTERN = re.compile(r"[A-Z][A-Z0-9]+-[0-9]+")
VISUAL_MEDIA_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov")
STAGE_ADF_PATTERN = re.compile(r"(^|[;&|]\s*)git\s+add\b[^;&|]*(?:^|\s|[\"'])\.adf(?:/|\b)", re.IGNORECASE)
DEPLOY_PATTERN = re.compile(
    r"(^|[;&|]\s*)(terraform\s+apply|kubectl\s+apply|firebase\s+deploy|helm\s+upgrade|gh\s+release\s+create)\b",
    re.IGNORECASE,
)
PROTECTED_PUSH_PATTERN = re.compile(r"git\s+push\s+.*(--force\b|-f\b|\bmain\b|\bmaster\b)", re.IGNORECASE)
PULL_REQUEST_PATTERN = re.compile(
    r"(^|[;&|]\s*)(gh\s+pr\s+create|az\s+repos\s+pr\s+create)\b", re.IGNORECASE
)


class HookBlocked(Exception):
    """Signal a policy violation or an unavailable framework asset."""


class Framework:
    """Locate workspace-owned gates and run them with the current interpreter."""

    def __init__(self, workspace):
        """Resolve the framework directory and fail closed if its gates are missing."""
        raw = workspace or os.environ.get("ADF_FRAMEWORK_DIR") or str(Path(__file__).resolve().parents[2])
        self.root = Path(raw)
        self.gates = self.root / "scripts" / "gate_checks.py"
        if not self.gates.is_file():
            raise HookBlocked(f"could not locate {self.gates}; run setup or set ADF_FRAMEWORK_DIR")
        self.config = Path(os.environ.get("ADF_CONFIG_DIR") or self.root / "config")
        self.context = Path(os.environ.get("ADF_CONTEXT_DIR") or self.root / ".adf" / "context")

    def gate(self, mode, *args):
        """Run one gate and raise when it does not approve the action."""
        env = {**os.environ, "ADF_FRAMEWORK_DIR": str(self.root), "PYTHONDONTWRITEBYTECODE": "1"}
        result = subprocess.run(
            [sys.executable, str(self.gates), mode, *args,
             "--context-dir", str(self.context), "--config-dir", str(self.config)],
            text=True, capture_output=True, env=env, check=False,
        )
        if result.returncode != 0:
            raise HookBlocked((result.stderr or result.stdout).strip() or f"{mode} gate failed")


def current_branch():
    """Return the checked-out branch, or an empty string for a detached HEAD."""
    result = subprocess.run(
        ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
        text=True, capture_output=True, check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def detect_task(branch):
    """Prefer an explicit task ID, then fall back to the branch name."""
    explicit = os.environ.get("ADF_TASK_ID", "")
    if explicit:
        return explicit
    match = TASK_PATTERN.search(branch or "")
    return match.group(0) if match else ""


def check_branch_and_task(framework, branch, evidence):
    """Block protected branches and tasks whose plan is not approved."""
    if os.environ.get("ADF_ALLOW_DEFAULT_BRANCH") != "1":
        framework.gate("branch", "--branch", branch)
    task = detect_task(branch)
    if task:
        framework.gate("gate1", task)
        if evidence:
            framework.gate("evidence", task)
    elif os.environ.get("ADF_REQUIRE_GATE1") == "1":
        raise HookBlocked(f'ADF_REQUIRE_GATE1=1 but no task ID found in ADF_TASK_ID or branch "{branch}"')


def task_evidence_hashes(framework, task):
    """Return SHA-256 digests of local visual evidence files so they can never be committed to Git."""
    hashes = {}
    if not task or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", task):
        return hashes
    evidence_dir = framework.context / "tasks" / task / "evidence"
    if not evidence_dir.is_dir() or evidence_dir.is_symlink():
        return hashes
    for item in evidence_dir.rglob("*"):
        if item.is_file() and not item.is_symlink():
            try:
                data = item.read_bytes()
            except OSError:
                continue
            if data:
                hashes[hashlib.sha256(data).hexdigest()] = item.name
    return hashes


def check_staged_no_evidence_artifacts(framework, branch):
    """Reject staged .adf/ files and any visual evidence media copied from .adf/context/tasks/<id>/evidence/."""
    staged = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "-z"],
        capture_output=True,
        check=False,
    )
    if staged.returncode != 0 or not staged.stdout:
        return
    paths = [
        raw.decode("utf-8", errors="replace").replace("\\", "/")
        for raw in staged.stdout.split(b"\x00")
        if raw
    ]
    for rel in paths:
        if rel == ".adf" or rel.startswith(".adf/") or "/.adf/" in rel:
            raise HookBlocked(
                f'refusing to commit local framework artifact "{rel}"; '
                "task specs and visual evidence must never be committed to Git"
            )

    task = detect_task(branch)
    evidence_hashes = task_evidence_hashes(framework, task)
    if not evidence_hashes:
        return
    for rel in paths:
        if Path(rel).suffix.lower() not in VISUAL_MEDIA_EXTS:
            continue
        blob = subprocess.run(
            ["git", "show", f":{rel}"],
            capture_output=True,
            check=False,
        )
        if blob.returncode == 0 and blob.stdout:
            digest = hashlib.sha256(blob.stdout).hexdigest()
            if digest in evidence_hashes:
                raise HookBlocked(
                    f'visual evidence file "{rel}" (matches {evidence_hashes[digest]}) must never be committed '
                    f"to Git; keep it in .adf/context/tasks/{task}/evidence/ and attach it directly to the PR"
                )


def pre_commit(framework):
    """Enforce branch protection, Approval Gate 1, and zero-commit visual evidence before a commit."""
    branch = current_branch()
    check_branch_and_task(framework, branch, evidence=False)
    check_staged_no_evidence_artifacts(framework, branch)


def pre_push(framework):
    """Enforce branch protection, Gate 1, and optional evidence for pushed branches."""
    evidence = os.environ.get("ADF_REQUIRE_EVIDENCE_ON_PUSH") == "1"
    seen = False
    for line in sys.stdin:
        fields = line.split()
        if len(fields) < 3:
            continue
        seen = True
        remote_ref = fields[2]
        if remote_ref.startswith("refs/heads/"):
            check_branch_and_task(framework, remote_ref[len("refs/heads/"):], evidence)
    if not seen:
        branch = current_branch()
        if branch:
            check_branch_and_task(framework, branch, evidence)


def parse_event(raw):
    """Return normalized tool fields or reject a malformed Claude event."""
    try:
        event = json.loads(raw)
    except ValueError as exc:
        raise HookBlocked(f"invalid Claude tool event: {exc}") from exc
    if not isinstance(event, dict) or not isinstance(event.get("tool_name"), str):
        raise HookBlocked("invalid Claude tool event: tool_name must be a string")
    tool_input = event.get("tool_input")
    if not isinstance(tool_input, dict):
        raise HookBlocked("invalid Claude tool event: tool_input must be a mapping")
    command = tool_input.get("command", "")
    path = tool_input.get("file_path", tool_input.get("path", ""))
    if not isinstance(command, str) or not isinstance(path, str):
        raise HookBlocked("invalid Claude tool event: command and path must be strings")
    return " ".join(event["tool_name"].split()), " ".join(command.split()), path.strip().replace("\\", "/")


def claude_pre_tool_use(framework):
    """Block deployments, protected pushes, and unapproved edits or pull requests."""
    tool, command, path = parse_event(sys.stdin.read())
    if tool == "Bash":
        if DEPLOY_PATTERN.search(command):
            raise HookBlocked("automatic deployments are disabled by config/execution.yaml")
        if PROTECTED_PUSH_PATTERN.search(command):
            raise HookBlocked("direct or force pushes to protected branches are forbidden")
        if STAGE_ADF_PATTERN.search(command):
            raise HookBlocked(".adf/ files and visual evidence must never be staged or committed to Git")
        if PULL_REQUEST_PATTERN.search(command):
            task = detect_task(current_branch())
            if task:
                framework.gate("gate2", task)
            elif os.environ.get("ADF_REQUIRE_GATE2") == "1":
                raise HookBlocked("set ADF_TASK_ID or work on a task branch with approved Gate 2")
    elif tool in ("Edit", "Write", "MultiEdit"):
        if (
            path.startswith((".adf/context/", "context/", "docs/"))
            or "/.adf/context/" in path
            or "/context/" in path
            or "/docs/" in path
        ):
            return
        task = detect_task(current_branch())
        if task and (os.environ.get("ADF_TASK_ID") or (framework.context / "tasks" / task).is_dir()):
            framework.gate("gate1", task)


def main():
    """Run the requested hook; Claude blocks use exit code 2 and Git blocks use 1."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hook", choices=("pre-commit", "pre-push", "claude-pre-tool-use"))
    parser.add_argument("--workspace")
    args, _ = parser.parse_known_args()
    code = 2 if args.hook == "claude-pre-tool-use" else 1
    try:
        framework = Framework(args.workspace)
        {"pre-commit": pre_commit, "pre-push": pre_push, "claude-pre-tool-use": claude_pre_tool_use}[args.hook](framework)
        return 0
    except (HookBlocked, OSError) as exc:
        print(f"ADF {args.hook} blocked: {exc}", file=sys.stderr)
        return code


if __name__ == "__main__":
    sys.exit(main())
