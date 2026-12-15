"""Approval, evidence, and branch checks for the framework."""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

from yaml_config import load_mapping


ROOT = Path(os.environ.get("ADF_FRAMEWORK_DIR", Path(__file__).resolve().parent.parent))


def setting(config: dict, section: str, key: str, default: object) -> object:
    """Return a typed policy value; malformed sections never disable a gate."""
    group = config.get(section, {})
    if not isinstance(group, dict):
        raise ValueError(f"{section} must be a mapping")
    value = group.get(key, default)
    if type(value) is not type(default):
        raise ValueError(f"{section}.{key} must have type {type(default).__name__}")
    return value


def task_file(context: Path, task_id: str, name: str) -> Path:
    """Restrict task IDs to a single safe path component."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", task_id):
        raise ValueError("invalid task ID")
    return context / "tasks" / task_id / name


def require_approval(data: dict, gate: str, actor: str) -> str:
    """Verify an approval marker and its named approver."""
    approver = data.get(actor)
    if data.get(gate) != "APPROVED" or not isinstance(approver, str) or not approver.strip():
        raise ValueError(f"{gate} must be APPROVED with a nonempty {actor}")
    return approver.strip()


def check_evidence(config: Path, context: Path, task_id: str, execution: dict) -> None:
    """Validate all required evidence and any required manual testing."""
    required = load_mapping(config / "evidence.yaml").get("required")
    if not isinstance(required, list) or not required or not all(
        isinstance(item, str) and item.strip() for item in required
    ):
        raise ValueError("evidence.yaml must define a nonempty list of required evidence")
    progress = load_mapping(task_file(context, task_id, "progress.md"), frontmatter=True)
    if progress.get("approval_gate_1") != "APPROVED":
        raise ValueError("progress.md approval_gate_1 must be APPROVED")
    testing = progress.get("user_testing_required", False)
    if not isinstance(testing, bool):
        raise ValueError("user_testing_required must be a boolean")
    if testing and progress.get("user_testing_status") != "PASSED":
        raise ValueError("required user testing must be PASSED")
    evidence = progress.get("evidence")
    if not isinstance(evidence, dict):
        raise ValueError("progress.md evidence must be a mapping")
    missing = [item for item in required if evidence.get(item) is not True]
    if missing:
        max_attempts = setting(execution, "fix_loop", "max_attempts", 3)
        attempts = progress.get("fix_attempts", 0)
        if type(attempts) is not int or type(max_attempts) is not int or max_attempts < 1:
            raise ValueError("fix attempts and max attempts must be valid integers")
        escalation = "; retry limit reached, escalate to a human" if attempts >= max_attempts else ""
        raise ValueError(f"required evidence missing: {', '.join(missing)}{escalation}")
    print(f"EVIDENCE CHECK PASS: task {task_id} satisfies all required evidence.")


def check_branch(config: Path, execution: dict, branch: str, default_branch: str) -> None:
    """Block protected branches unless the configured policy disables protection."""
    if not setting(execution, "git", "protect_default_branch", True):
        print("GATE PASS (branch): branch protection is disabled.")
        return
    if not branch:
        result = subprocess.run(
            ["git", "symbolic-ref", "--quiet", "--short", "HEAD"],
            text=True,
            capture_output=True,
            check=False,
        )
        if result.returncode == 1:
            print("GATE PASS (branch): detached HEAD.")
            return
        if result.returncode != 0:
            raise ValueError(f"cannot determine Git branch: {result.stderr.strip()}")
        branch = result.stdout.strip()
    protected = {"main", "master", default_branch}
    repo_file = config / "repos.yaml"
    if repo_file.exists():
        repos = load_mapping(repo_file).get("repos", [])
        if not isinstance(repos, list):
            raise ValueError("repos.yaml repos must be a list")
        for repo in repos:
            if not isinstance(repo, dict):
                raise ValueError("each registered repo must be a mapping")
            value = repo.get("default_branch", "")
            if not isinstance(value, str):
                raise ValueError("default_branch must be a string")
            protected.add(value.strip())
    if branch in protected:
        raise ValueError(f'direct work on protected branch "{branch}" is forbidden')
    print(f'GATE PASS (branch): branch "{branch}" is allowed.')


def main() -> int:
    """Run the requested gate and fail closed on invalid input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("branch", "gate1", "gate2", "evidence"))
    parser.add_argument("task_id", nargs="?")
    parser.add_argument("--context-dir", type=Path, default=Path(os.environ.get("ADF_CONTEXT_DIR", ROOT / "context")))
    parser.add_argument("--config-dir", type=Path, default=Path(os.environ.get("ADF_CONFIG_DIR", ROOT / "config")))
    parser.add_argument("--branch", default="")
    parser.add_argument("--default-branch", default=os.environ.get("ADF_DEFAULT_BRANCH", ""))
    args = parser.parse_args()
    try:
        execution = load_mapping(args.config_dir / "execution.yaml")
        if args.mode == "branch":
            check_branch(args.config_dir, execution, args.branch, args.default_branch)
            return 0
        if not args.task_id:
            raise ValueError("task ID is required")
        task_file(args.context_dir, args.task_id, "context.md")
        if args.mode == "gate1":
            if not setting(execution, "approvals", "plan_before_code", True):
                print("GATE 1 PASS: plan_before_code is disabled.")
                return 0
            context = load_mapping(task_file(args.context_dir, args.task_id, "context.md"), frontmatter=True)
            spec = load_mapping(task_file(args.context_dir, args.task_id, "spec.md"), frontmatter=True)
            if context.get("readiness") != "READY":
                raise ValueError("context.md readiness must be READY")
            approver = require_approval(spec, "approval_gate_1", "approved_by")
            print(f"GATE 1 PASS: task {args.task_id} is READY and plan is APPROVED by {approver}.")
        else:
            check_evidence(args.config_dir, args.context_dir, args.task_id, execution)
            if args.mode == "gate2":
                if setting(execution, "approvals", "before_pr", True):
                    progress = load_mapping(task_file(args.context_dir, args.task_id, "progress.md"), frontmatter=True)
                    approver = require_approval(progress, "approval_gate_2", "gate_2_approved_by")
                    print(f"GATE 2 PASS: task {args.task_id} PR is APPROVED by {approver}.")
                else:
                    print("GATE 2 PASS: before_pr is disabled.")
        return 0
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"{args.mode.upper()} BLOCKED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
