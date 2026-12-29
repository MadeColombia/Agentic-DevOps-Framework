"""Approval, evidence, and branch checks for the framework."""

import argparse
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import yaml

from yaml_config import load_mapping


ROOT = Path(os.environ.get("ADF_FRAMEWORK_DIR", Path(__file__).resolve().parent.parent))
VISUAL_KINDS = ("existing_ui", "new_ui", "animation_or_flow")
DEFAULT_IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
DEFAULT_MOTION_EXTENSIONS = (".gif", ".webp", ".mp4", ".webm", ".mov")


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


def is_link(path: Path) -> bool:
    """Detect symlinks and Windows reparse points without following them."""
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def normalize_ext_list(raw: object, default: tuple, label: str) -> tuple:
    """Validate a configured list of lowercase file extensions."""
    if raw is None:
        return default
    if not isinstance(raw, list) or not raw or not all(
        isinstance(item, str) and item.startswith(".") and len(item) > 1 for item in raw
    ):
        raise ValueError(f"{label} must be a nonempty list of file extensions")
    return tuple(item.lower() for item in raw)


def validate_evidence_files(
    evidence_dir: Path, raw_files: object, field_name: str, allowed_exts: tuple
) -> list:
    """Validate relative evidence file paths exist inside evidence_dir and are non-empty regular files."""
    if raw_files is None:
        return []
    if not isinstance(raw_files, list) or not all(
        isinstance(item, str) and item.strip() for item in raw_files
    ):
        raise ValueError(f"visual_evidence.{field_name} must be a list of relative file names")
    resolved_files = []
    for rel_raw in raw_files:
        rel = Path(rel_raw.strip())
        if rel.is_absolute() or ".." in rel.parts:
            raise ValueError(f"visual_evidence.{field_name} contains unsafe path: {rel_raw}")
        current = evidence_dir
        for part in rel.parts:
            current = current / part
            if is_link(current):
                raise ValueError(f"visual_evidence.{field_name} refuses symlinked path: {rel_raw}")
        if not current.is_file():
            raise ValueError(
                f"visual_evidence.{field_name} file not found in {evidence_dir.name}/: {rel_raw}"
            )
        if current.stat().st_size <= 0:
            raise ValueError(f"visual_evidence.{field_name} file is empty: {rel_raw}")
        if current.suffix.lower() not in allowed_exts:
            raise ValueError(
                f"visual_evidence.{field_name} file {rel_raw!r} must use one of: {', '.join(allowed_exts)}"
            )
        resolved_files.append(rel.as_posix())
    return resolved_files


def check_visual_evidence(
    evidence_cfg: dict, context: Path, task_id: str, progress: dict
) -> None:
    """Enforce Before/After screenshots and optional animation/video when visual_change is true."""
    prog_visual = progress.get("visual_change", False)
    if type(prog_visual) is not bool:
        raise ValueError("progress.md visual_change must be a boolean")

    spec_path = task_file(context, task_id, "spec.md")
    spec: dict = {}
    if spec_path.is_file() and not is_link(spec_path):
        spec = load_mapping(spec_path, frontmatter=True)
    spec_visual = spec.get("visual_change", False)
    if type(spec_visual) is not bool:
        raise ValueError("spec.md visual_change must be a boolean")
    if spec_visual and "visual_change" in progress and not prog_visual:
        raise ValueError("spec.md declares visual_change: true; progress.md cannot set visual_change: false")

    if not (prog_visual or spec_visual):
        return

    visual_policy = evidence_cfg.get("visual", {})
    if visual_policy is None:
        visual_policy = {}
    if not isinstance(visual_policy, dict):
        raise ValueError("evidence.yaml visual section must be a mapping")
    enforce = visual_policy.get("enforce_when_visual_change", True)
    if type(enforce) is not bool:
        raise ValueError("evidence.yaml visual.enforce_when_visual_change must be a boolean")
    if not enforce:
        return

    subdir = visual_policy.get("evidence_subdir", "evidence")
    if not isinstance(subdir, str) or not subdir.strip() or Path(subdir).is_absolute() or ".." in Path(subdir).parts:
        raise ValueError("evidence.yaml visual.evidence_subdir must be a safe relative folder name")
    image_exts = normalize_ext_list(
        visual_policy.get("image_extensions"), DEFAULT_IMAGE_EXTENSIONS, "visual.image_extensions"
    )
    motion_exts = normalize_ext_list(
        visual_policy.get("motion_extensions"), DEFAULT_MOTION_EXTENSIONS, "visual.motion_extensions"
    )
    all_visual_exts = tuple(dict.fromkeys((*image_exts, *motion_exts)))

    raw_kind = progress.get("visual_change_kind") or spec.get("visual_change_kind") or "existing_ui"
    if not isinstance(raw_kind, str) or raw_kind not in VISUAL_KINDS:
        raise ValueError(
            f"visual_change_kind must be one of {', '.join(VISUAL_KINDS)} when visual_change is true"
        )

    vis = progress.get("visual_evidence")
    if not isinstance(vis, dict) or vis.get("captured") is not True:
        raise ValueError(
            "required visual evidence missing: capture Before/After UI screenshots (and video/animation if applicable) "
            f"in .adf/context/tasks/{task_id}/{subdir}/ and set visual_evidence.captured: true"
        )

    no_prior_ui = vis.get("no_prior_ui", False)
    if type(no_prior_ui) is not bool:
        raise ValueError("visual_evidence.no_prior_ui must be a boolean")

    task_dir = context / "tasks" / task_id
    evidence_dir = task_dir / subdir
    if is_link(evidence_dir) or not evidence_dir.is_dir():
        raise ValueError(
            f"visual evidence directory missing: expected gitignored {evidence_dir}"
        )

    before_files = validate_evidence_files(evidence_dir, vis.get("before_files"), "before_files", all_visual_exts)
    after_files = validate_evidence_files(evidence_dir, vis.get("after_files"), "after_files", image_exts)
    motion_files = validate_evidence_files(evidence_dir, vis.get("motion_files"), "motion_files", motion_exts)

    if not after_files:
        raise ValueError(
            "visual_evidence.after_files must include at least one After screenshot when visual_change is true"
        )
    if raw_kind in ("existing_ui", "animation_or_flow") and not no_prior_ui and not before_files:
        raise ValueError(
            f"visual_evidence.before_files must include at least one Before baseline capture for {raw_kind} "
            "(or set visual_change_kind: new_ui / visual_evidence.no_prior_ui: true for brand-new UI)"
        )
    if raw_kind == "animation_or_flow" and not motion_files:
        raise ValueError(
            "visual_evidence.motion_files must include at least one animation or short video "
            "(.gif, .webp, .mp4, .webm, .mov) when visual_change_kind is animation_or_flow"
        )


def check_evidence(config: Path, context: Path, task_id: str, execution: dict) -> None:
    """Validate all required evidence, visual UI captures, and any required manual testing."""
    evidence_cfg = load_mapping(config / "evidence.yaml")
    required = evidence_cfg.get("required")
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
        max_attempts = setting(execution, "fix_loop", "max_attempts", 5)
        attempts = progress.get("fix_attempts", 0)
        if type(attempts) is not int or type(max_attempts) is not int or max_attempts < 1:
            raise ValueError("fix attempts and max attempts must be valid integers")
        bypassed = progress.get("fix_loop_bypassed", False)
        if not isinstance(bypassed, bool):
            raise ValueError("fix_loop_bypassed must be a boolean")
        bypass_approver = progress.get("fix_loop_bypass_approved_by", "")
        if bypassed and (not isinstance(bypass_approver, str) or not bypass_approver.strip()):
            raise ValueError("fix_loop_bypassed requires a nonempty fix_loop_bypass_approved_by")
        escalation = (
            "; retry limit reached, escalate to a human"
            if attempts >= max_attempts and not bypassed
            else ""
        )
        raise ValueError(f"required evidence missing: {', '.join(missing)}{escalation}")
    check_visual_evidence(evidence_cfg, context, task_id, progress)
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


def resolve_default_context_dir(config_dir: Path) -> Path:
    """Resolve the workspace's configured local context directory (default .adf/context)."""
    explicit = os.environ.get("ADF_CONTEXT_DIR")
    if explicit:
        return Path(explicit)
    exec_file = config_dir / "execution.yaml"
    if exec_file.is_file():
        try:
            cfg = load_mapping(exec_file)
            ctx = cfg.get("context") if isinstance(cfg.get("context"), dict) else {}
            rel = ctx.get("directory")
            if isinstance(rel, str) and rel.strip() and not Path(rel).is_absolute() and ".." not in Path(rel).parts:
                return ROOT / rel.strip()
        except (OSError, ValueError, yaml.YAMLError):
            pass
    return ROOT / ".adf" / "context"


def main() -> int:
    """Run the requested gate and fail closed on invalid input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("branch", "gate1", "gate2", "evidence"))
    parser.add_argument("task_id", nargs="?")
    parser.add_argument("--context-dir", type=Path, default=None)
    parser.add_argument("--config-dir", type=Path, default=Path(os.environ.get("ADF_CONFIG_DIR", ROOT / "config")))
    parser.add_argument("--branch", default="")
    parser.add_argument("--default-branch", default=os.environ.get("ADF_DEFAULT_BRANCH", ""))
    args = parser.parse_args()
    if args.context_dir is None:
        args.context_dir = resolve_default_context_dir(args.config_dir)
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
            if spec.get("task_stage") in ("WAITING_FOR_INFO", "BLOCKED"):
                raise ValueError("spec.md task_stage is still waiting for missing information")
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
