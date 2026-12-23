#!/usr/bin/env python3
"""Manage deduplicated task sessions, isolated Git worktrees, and task-switch guards."""

import argparse
import http.client
import json
import os
import re
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from yaml_config import load_mapping  # noqa: E402


TASK_ID_RE = re.compile(r"\A[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
PREFIX_CHOICES = ("feature", "bugfix", "hotfix", "release", "chore")
STAGE_CHOICES = (
    "PLANNING",
    "WAITING_FOR_INFO",
    "AWAITING_GATE_1",
    "IN_DEVELOPMENT",
    "DELIVERING",
    "COMPLETED",
)
SPEC_TEMPLATE = Path(__file__).resolve().parent.parent / "templates" / "spec.md"


def now_iso() -> str:
    """Return an ISO-8601 UTC timestamp without microseconds."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def is_link(path: Path) -> bool:
    """Detect symlinks and Windows junctions without following them."""
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def normalize_task_id(raw: str) -> str:
    """Normalize a task identifier (e.g. '#42' -> '42', 'adf-42' -> 'ADF-42')."""
    cleaned = raw.strip().lstrip("#").strip()
    if re.fullmatch(r"[A-Za-z]+-[0-9]+", cleaned):
        prefix, number = cleaned.split("-", 1)
        cleaned = f"{prefix.upper()}-{number}"
    if not TASK_ID_RE.fullmatch(cleaned):
        raise ValueError(f"invalid task ID: {raw!r}")
    return cleaned


def split_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Parse YAML frontmatter and Markdown body."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing YAML frontmatter")
    end = next((idx for idx in range(1, len(lines)) if lines[idx].strip() == "---"), None)
    if end is None:
        raise ValueError("unterminated YAML frontmatter")
    data = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(data, dict):
        raise ValueError("frontmatter must be a mapping")
    return data, "\n".join(lines[end + 1:])


def write_frontmatter_doc(path: Path, fm: Dict[str, Any], body: str) -> None:
    """Serialize YAML frontmatter and body atomically without clobbering body text."""
    path.parent.mkdir(parents=True, exist_ok=True)
    dumped = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip()
    trailing = body if body.startswith("\n") else ("\n" + body if body else "\n")
    content = f"---\n{dumped}\n---{trailing}"
    if not content.endswith("\n"):
        content += "\n"
    path.write_text(content, encoding="utf-8")


def context_root(workspace: Path) -> Path:
    """Locate the configured local gitignored working context directory (default .adf/context)."""
    exec_path = workspace / "config" / "execution.yaml"
    rel = ".adf/context"
    if exec_path.is_file():
        cfg = load_mapping(exec_path)
        ctx = cfg.get("context") if isinstance(cfg.get("context"), dict) else {}
        candidate = ctx.get("directory")
        if isinstance(candidate, str) and candidate.strip() and not Path(candidate).is_absolute() and ".." not in Path(candidate).parts:
            rel = candidate.strip()
    target = workspace / rel
    if is_link(target):
        raise ValueError("refusing linked context directory")
    return target


def read_active_state(ctx_dir: Path) -> Dict[str, Any]:
    """Load context/active-task.json or return clean default state."""
    path = ctx_dir / "active-task.json"
    if not path.is_file() or is_link(path):
        return {"active_task": "", "parked_tasks": [], "parallel_tasks": [], "updated_at": ""}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"active_task": "", "parked_tasks": [], "parallel_tasks": [], "updated_at": ""}
    if not isinstance(data, dict):
        return {"active_task": "", "parked_tasks": [], "parallel_tasks": [], "updated_at": ""}
    return {
        "active_task": str(data.get("active_task") or ""),
        "parked_tasks": [str(x) for x in (data.get("parked_tasks") or []) if isinstance(x, str)],
        "parallel_tasks": [str(x) for x in (data.get("parallel_tasks") or []) if isinstance(x, str)],
        "updated_at": str(data.get("updated_at") or ""),
    }


def write_active_state(ctx_dir: Path, state: Dict[str, Any]) -> None:
    """Persist context/active-task.json."""
    ctx_dir.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = now_iso()
    (ctx_dir / "active-task.json").write_text(
        json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def git_run(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """Execute a Git command in repo."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


def dirty_count(path: Path) -> int:
    """Count dirty working-tree entries if path is a live Git checkout/worktree."""
    if not path.is_dir() or is_link(path):
        return 0
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    res = subprocess.run(
        ["git", "-C", str(path), "status", "--porcelain"],
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )
    if res.returncode != 0:
        return 0
    return sum(1 for line in res.stdout.splitlines() if line.strip())


def inspect_task(workspace: Path, ctx_dir: Path, task_id: str) -> Dict[str, Any]:
    """Read existing saved facts for task_id without modifying anything."""
    task_dir = ctx_dir / "tasks" / task_id
    spec_path = task_dir / "spec.md"
    context_path = task_dir / "context.md"
    progress_path = task_dir / "progress.md"

    spec_fm: Dict[str, Any] = {}
    ctx_fm: Dict[str, Any] = {}
    prog_fm: Dict[str, Any] = {}
    if spec_path.is_file() and not is_link(spec_path):
        spec_fm, _ = split_frontmatter(spec_path.read_text(encoding="utf-8-sig"))
    if context_path.is_file() and not is_link(context_path):
        ctx_fm, _ = split_frontmatter(context_path.read_text(encoding="utf-8-sig"))
    if progress_path.is_file() and not is_link(progress_path):
        prog_fm, _ = split_frontmatter(progress_path.read_text(encoding="utf-8-sig"))

    stage = str(spec_fm.get("task_stage") or "")
    if not stage:
        phase = str(prog_fm.get("current_phase") or "")
        if phase == "completed":
            stage = "COMPLETED"
        elif ctx_fm.get("readiness") == "ON_HOLD" or phase == "on-hold":
            stage = "WAITING_FOR_INFO"
        elif phase == "deliver":
            stage = "DELIVERING"
        elif spec_fm.get("approval_gate_1") == "APPROVED" or prog_fm.get("approval_gate_1") == "APPROVED":
            stage = "IN_DEVELOPMENT"
        elif spec_path.is_file():
            stage = "AWAITING_GATE_1"
        elif context_path.is_file():
            stage = "PLANNING"

    wt_rel = str(spec_fm.get("worktree_path") or prog_fm.get("worktree_path") or "")
    wt_abs = (workspace / wt_rel).resolve() if wt_rel and not Path(wt_rel).is_absolute() else (
        Path(wt_rel) if wt_rel else None
    )
    questions = spec_fm.get("blocking_questions") if isinstance(spec_fm.get("blocking_questions"), list) else []

    return {
        "task_id": task_id,
        "exists": any(p.is_file() for p in (spec_path, context_path, progress_path)),
        "has_spec": spec_path.is_file(),
        "has_context": context_path.is_file(),
        "has_progress": progress_path.is_file(),
        "spec_path": str(spec_path),
        "title": str(spec_fm.get("title") or ctx_fm.get("title") or ""),
        "task_stage": stage,
        "tracker_status": str(spec_fm.get("tracker_status") or ""),
        "tagged_owner": str(spec_fm.get("tagged_owner") or ""),
        "blocking_questions": questions,
        "repo": str(spec_fm.get("repo") or prog_fm.get("repo") or ctx_fm.get("repo") or ""),
        "base_branch": str(spec_fm.get("base_branch") or ""),
        "branch_name": str(spec_fm.get("branch_name") or prog_fm.get("branch") or ""),
        "worktree_path": wt_rel,
        "dirty_files": dirty_count(wt_abs) if wt_abs else 0,
        "approval_gate_1": str(spec_fm.get("approval_gate_1") or "PENDING"),
    }


def check_dashboard_running(port: int = 8765) -> bool:
    """Perform a non-intrusive 150ms local /healthz probe."""
    try:
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=0.15)
        try:
            conn.request("GET", "/healthz", headers={"Host": f"127.0.0.1:{port}"})
            resp = conn.getresponse()
            body = resp.read()
            return resp.status == 200 and body.strip() == b"ok"
        finally:
            conn.close()
    except OSError:
        return False


def resolve_repo_context_paths(workspace: Path, repo_entry: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Return the repo's uploaded context_dir (adapting to existing docs/)."""
    if not repo_entry:
        return {"repo_context_dir": ""}
    rel_repo = str(repo_entry.get("path") or ".")
    repo_root = (workspace / rel_repo).resolve()
    ctx_dir = str(repo_entry.get("context_dir") or "").strip()
    if not ctx_dir:
        existing_docs = next((d for d in ("docs", "documentation") if (repo_root / d).is_dir()), "")
        ctx_dir = existing_docs or "context"
    return {
        "repo_context_dir": ctx_dir,
    }


def resolve_repo_entry(workspace: Path, repo_name: str) -> Optional[Dict[str, Any]]:
    """Find the target repository entry from config/repos.yaml."""
    repos_file = workspace / "config" / "repos.yaml"
    if not repos_file.is_file():
        return None
    cfg = load_mapping(repos_file)
    entries = [item for item in (cfg.get("repos") or []) if isinstance(item, dict) and item.get("name")]
    if repo_name:
        for entry in entries:
            if entry["name"] == repo_name:
                return entry
        raise ValueError(f"repository {repo_name!r} is not registered in config/repos.yaml")
    if len(entries) == 1:
        return entries[0]
    return None


def compute_branch_name(task_id: str, prefix: str, explicit_branch: str, repo_entry: Optional[Dict[str, Any]]) -> str:
    """Derive a Conventional Branch name without duplicating an existing branch."""
    if explicit_branch.strip():
        return explicit_branch.strip()
    if prefix:
        return f"{prefix}/{task_id}"
    pattern = str((repo_entry or {}).get("branch_pattern") or "")
    if "{task_id}" in pattern:
        return pattern.replace("{task_id}", task_id)
    return f"feature/{task_id}"


def sync_base_start_ref(repo_path: Path, base_branch: str) -> str:
    """Fetch origin/<base_branch> when origin exists and return the freshest start ref."""
    has_origin = git_run(repo_path, "remote", "get-url", "origin").returncode == 0
    if has_origin:
        git_run(repo_path, "fetch", "--quiet", "origin", base_branch)
        remote_ref = f"refs/remotes/origin/{base_branch}"
        if git_run(repo_path, "show-ref", "--verify", "--quiet", remote_ref).returncode == 0:
            # Fast-forward local base_branch ref when safe (clean or not checked out)
            head_branch = git_run(repo_path, "symbolic-ref", "--quiet", "--short", "HEAD").stdout.strip()
            local_exists = git_run(
                repo_path, "show-ref", "--verify", "--quiet", f"refs/heads/{base_branch}"
            ).returncode == 0
            if local_exists:
                is_anc = git_run(
                    repo_path, "merge-base", "--is-ancestor", base_branch, f"origin/{base_branch}"
                ).returncode == 0
                if is_anc:
                    if head_branch == base_branch and dirty_count(repo_path) == 0:
                        git_run(repo_path, "merge", "--ff-only", "--quiet", f"origin/{base_branch}")
                    elif head_branch != base_branch:
                        git_run(repo_path, "branch", "-f", base_branch, f"origin/{base_branch}")
            return f"origin/{base_branch}"
    return base_branch


def ensure_worktree(
    workspace: Path,
    repo_entry: Dict[str, Any],
    task_id: str,
    branch_name: str,
    use_worktrees: bool,
    explicit_base_branch: str = "",
) -> Tuple[str, str]:
    """Create or reuse an isolated Git worktree (or branch checkout) from base_branch (default main)."""
    rel_repo = str(repo_entry.get("path") or ".")
    repo_path = (workspace / rel_repo).resolve()
    base_branch = (explicit_base_branch.strip() or str(repo_entry.get("default_branch") or "main")).strip()
    if not (repo_path.is_dir() and git_run(repo_path, "rev-parse", "--git-dir").returncode == 0):
        return base_branch, ""

    has_origin = git_run(repo_path, "remote", "get-url", "origin").returncode == 0
    branch_exists = git_run(repo_path, "show-ref", "--verify", "--quiet", f"refs/heads/{branch_name}").returncode == 0
    remote_task_branch_exists = False
    if not branch_exists and has_origin:
        git_run(repo_path, "fetch", "--quiet", "origin", branch_name)
        remote_task_branch_exists = git_run(
            repo_path, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{branch_name}"
        ).returncode == 0

    if branch_exists:
        start_ref = base_branch
    elif remote_task_branch_exists:
        start_ref = f"origin/{branch_name}"
    else:
        start_ref = sync_base_start_ref(repo_path, base_branch)

    if not use_worktrees:
        if branch_exists:
            res = git_run(repo_path, "checkout", branch_name)
        else:
            res = git_run(repo_path, "checkout", "-b", branch_name, start_ref)
        if res.returncode != 0:
            raise ValueError(f"could not checkout branch {branch_name}: {res.stderr.strip()}")
        try:
            wt_display = os.path.relpath(repo_path, workspace).replace("\\", "/")
        except ValueError:
            wt_display = str(repo_path)
        return base_branch, wt_display

    repo_slug = re.sub(r"[^A-Za-z0-9_.-]+", "-", str(repo_entry.get("name") or repo_path.name)).strip("-") or "repo"
    wt_dir = workspace / ".adf" / "worktrees" / repo_slug / task_id
    listing = git_run(repo_path, "worktree", "list", "--porcelain").stdout
    registered_paths = set()
    branch_worktree: Optional[Path] = None
    current_wt: Optional[Path] = None
    for raw in listing.splitlines():
        line = raw.strip()
        if line.startswith("worktree "):
            current_wt = Path(line.split(" ", 1)[1]).resolve()
            registered_paths.add(current_wt)
        elif line.startswith("branch ") and current_wt is not None:
            ref = line.split(" ", 1)[1]
            if ref == f"refs/heads/{branch_name}":
                branch_worktree = current_wt

    target_wt = branch_worktree or wt_dir.resolve()
    if target_wt not in registered_paths:
        target_wt.parent.mkdir(parents=True, exist_ok=True)
        if branch_exists:
            res = git_run(repo_path, "worktree", "add", str(target_wt), branch_name)
        else:
            res = git_run(repo_path, "worktree", "add", "-b", branch_name, str(target_wt), start_ref)
        if res.returncode != 0:
            raise ValueError(f"could not create worktree for {branch_name}: {res.stderr.strip()}")

    try:
        wt_display = os.path.relpath(target_wt, workspace).replace("\\", "/")
    except ValueError:
        wt_display = str(target_wt)
    return base_branch, wt_display


def ensure_single_spec(
    ctx_dir: Path,
    task_id: str,
    title: str,
    repo_name: str,
    base_branch: str,
    branch_name: str,
    worktree_path: str,
    tracker_status: str,
) -> Path:
    """Initialize spec.md once or update missing metadata in place without overwriting plans."""
    spec_path = ctx_dir / "tasks" / task_id / "spec.md"
    if spec_path.is_file():
        fm, body = split_frontmatter(spec_path.read_text(encoding="utf-8-sig"))
        fm["task_id"] = task_id
        if title and not fm.get("title"):
            fm["title"] = title
        if repo_name and not fm.get("repo"):
            fm["repo"] = repo_name
        if base_branch and not fm.get("base_branch"):
            fm["base_branch"] = base_branch
        if branch_name and not fm.get("branch_name"):
            fm["branch_name"] = branch_name
        if worktree_path:
            fm["worktree_path"] = worktree_path
        if not fm.get("task_stage"):
            fm["task_stage"] = "PLANNING"
        if tracker_status:
            fm["tracker_status"] = tracker_status
        write_frontmatter_doc(spec_path, fm, body)
        return spec_path

    template_text = SPEC_TEMPLATE.read_text(encoding="utf-8")
    fm, body = split_frontmatter(template_text)
    fm["task_id"] = task_id
    fm["title"] = title
    fm["task_stage"] = "PLANNING"
    fm["tracker_status"] = tracker_status
    fm["repo"] = repo_name
    fm["base_branch"] = base_branch
    fm["branch_name"] = branch_name
    fm["worktree_path"] = worktree_path
    rendered_body = body.replace("{{task_id}}", task_id).replace("{{title}}", title or task_id)
    write_frontmatter_doc(spec_path, fm, rendered_body)
    return spec_path


def cmd_list(args: argparse.Namespace) -> int:
    """List local unfinished/active/parked/waiting tasks to pair with the planner ticket picker."""
    workspace = args.workspace.resolve(strict=True)
    ctx_dir = context_root(workspace)
    active = read_active_state(ctx_dir)
    tasks_dir = ctx_dir / "tasks"
    all_entries = []
    if tasks_dir.is_dir() and not is_link(tasks_dir):
        for entry in sorted(tasks_dir.iterdir(), key=lambda p: p.name):
            if entry.is_dir() and not is_link(entry) and TASK_ID_RE.fullmatch(entry.name):
                info = inspect_task(workspace, ctx_dir, entry.name)
                if info["exists"]:
                    all_entries.append(info)

    active_id = active["active_task"]
    parallel_set = set(active["parallel_tasks"])
    parked_set = set(active["parked_tasks"])

    def sort_key(item: Dict[str, Any]) -> Tuple[int, str]:
        tid = item["task_id"]
        if tid == active_id:
            return (0, tid)
        if tid in parallel_set:
            return (1, tid)
        if tid in parked_set:
            return (2, tid)
        return (3, tid)

    unfinished = sorted(
        (item for item in all_entries if item["task_stage"] != "COMPLETED"),
        key=sort_key,
    )
    completed_count = sum(1 for item in all_entries if item["task_stage"] == "COMPLETED")

    print(json.dumps({
        "dashboard_running": check_dashboard_running(args.dashboard_port),
        "active_task": active_id,
        "parked_tasks": active["parked_tasks"],
        "parallel_tasks": active["parallel_tasks"],
        "unfinished_tasks": unfinished,
        "completed_count": completed_count,
    }, indent=2))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    """Inspect current active task, deduplicated task state, and dashboard status."""
    workspace = args.workspace.resolve(strict=True)
    ctx_dir = context_root(workspace)
    task_id = normalize_task_id(args.task)
    active = read_active_state(ctx_dir)
    target_info = inspect_task(workspace, ctx_dir, task_id)
    active_id = active["active_task"]
    current_active = inspect_task(workspace, ctx_dir, active_id) if active_id else None

    need_switch = bool(
        current_active
        and active_id != task_id
        and current_active["exists"]
        and current_active["task_stage"] != "COMPLETED"
    )
    if need_switch:
        action = "switch_confirmation_required"
    elif target_info["exists"]:
        action = "resume_same_task"
    else:
        action = "start_new_task"

    payload = {
        "action": action,
        "task_id": task_id,
        "dashboard_running": check_dashboard_running(args.dashboard_port),
        "active_task": current_active,
        "target_task": target_info,
        "parked_tasks": active["parked_tasks"],
        "parallel_tasks": active["parallel_tasks"],
    }
    print(json.dumps(payload, indent=2))
    return 0


def cmd_activate(args: argparse.Namespace) -> int:
    """Activate or resume a task, enforcing switch confirmation and single spec/worktree."""
    workspace = args.workspace.resolve(strict=True)
    ctx_dir = context_root(workspace)
    task_id = normalize_task_id(args.task)
    active = read_active_state(ctx_dir)
    active_id = active["active_task"]
    current_active = inspect_task(workspace, ctx_dir, active_id) if active_id else None

    need_switch = bool(
        current_active
        and active_id != task_id
        and current_active["exists"]
        and current_active["task_stage"] != "COMPLETED"
    )
    if need_switch and not (args.confirm_switch or args.parallel):
        print(
            json.dumps({
                "error": "TASK_SWITCH_CONFIRMATION_REQUIRED",
                "message": (
                    f"Active task {active_id} is currently at stage "
                    f"{current_active['task_stage'] or 'PLANNING'}. Ask the user whether to "
                    "(1) Park & Switch (--confirm-switch), (2) Run in Parallel (--parallel), "
                    f"or (3) Stay on {active_id}."
                ),
                "active_task": current_active,
                "requested_task_id": task_id,
            }, indent=2),
            file=sys.stderr,
        )
        return 2

    existing = inspect_task(workspace, ctx_dir, task_id)
    repo_name = args.repo or existing["repo"]
    repo_entry = resolve_repo_entry(workspace, repo_name)
    if repo_entry and not repo_name:
        repo_name = str(repo_entry["name"])

    branch_name = existing["branch_name"] or compute_branch_name(
        task_id, args.prefix, args.branch, repo_entry
    )
    exec_file = workspace / "config" / "execution.yaml"
    exec_cfg = load_mapping(exec_file) if exec_file.is_file() else {}
    git_cfg = exec_cfg.get("git") if isinstance(exec_cfg.get("git"), dict) else {}
    use_worktrees = False if args.no_worktree else (git_cfg.get("use_worktrees", True) is not False)

    requested_base = args.base_branch.strip() or existing["base_branch"]
    base_branch = requested_base
    worktree_path = existing["worktree_path"]
    if repo_entry is not None:
        base_branch, created_wt = ensure_worktree(
            workspace, repo_entry, task_id, branch_name, use_worktrees, requested_base
        )
        if created_wt:
            worktree_path = created_wt

    spec_path = ensure_single_spec(
        ctx_dir,
        task_id=task_id,
        title=args.title,
        repo_name=repo_name,
        base_branch=base_branch,
        branch_name=branch_name,
        worktree_path=worktree_path,
        tracker_status=args.tracker_status,
    )

    if args.parallel and need_switch:
        if task_id not in active["parallel_tasks"]:
            active["parallel_tasks"].append(task_id)
        mode = "parallel"
    else:
        if need_switch and active_id and active_id not in active["parked_tasks"]:
            active["parked_tasks"].append(active_id)
        active["parked_tasks"] = [t for t in active["parked_tasks"] if t != task_id]
        active["parallel_tasks"] = [t for t in active["parallel_tasks"] if t != task_id]
        active["active_task"] = task_id
        mode = "resumed" if existing["exists"] else "created"

    write_active_state(ctx_dir, active)
    updated = inspect_task(workspace, ctx_dir, task_id)
    repo_dirs = resolve_repo_context_paths(workspace, repo_entry)
    print(json.dumps({
        "status": "ok",
        "mode": mode,
        "spec_path": str(spec_path),
        **repo_dirs,
        "task": updated,
        "active_state": active,
    }, indent=2))
    return 0


def cmd_set_stage(args: argparse.Namespace) -> int:
    """Update task_stage, tracker_status, or blocker tracking in the single spec.md."""
    workspace = args.workspace.resolve(strict=True)
    ctx_dir = context_root(workspace)
    task_id = normalize_task_id(args.task)
    spec_path = ctx_dir / "tasks" / task_id / "spec.md"
    if not spec_path.is_file():
        ensure_single_spec(ctx_dir, task_id, "", "", "", "", "", args.tracker_status)

    fm, body = split_frontmatter(spec_path.read_text(encoding="utf-8-sig"))
    fm["task_stage"] = args.stage
    if args.tracker_status:
        fm["tracker_status"] = args.tracker_status
    if args.tagged_owner is not None:
        fm["tagged_owner"] = args.tagged_owner
    if args.question:
        fm["blocking_questions"] = list(args.question)
    if args.clear_questions:
        fm["blocking_questions"] = []
    write_frontmatter_doc(spec_path, fm, body)

    active = read_active_state(ctx_dir)
    if args.stage == "COMPLETED":
        active["parked_tasks"] = [t for t in active["parked_tasks"] if t != task_id]
        active["parallel_tasks"] = [t for t in active["parallel_tasks"] if t != task_id]
    write_active_state(ctx_dir, active)
    print(json.dumps({"status": "ok", "task": inspect_task(workspace, ctx_dir, task_id)}, indent=2))
    return 0


def clear_recorded_worktree_path(ctx_dir: Path, task_id: str) -> None:
    """Clear worktree_path in .adf/context/tasks/<id>/{spec,progress}.md while preserving all task notes."""
    task_dir = ctx_dir / "tasks" / task_id
    for name in ("spec.md", "progress.md"):
        doc = task_dir / name
        if doc.is_file() and not is_link(doc):
            fm, body = split_frontmatter(doc.read_text(encoding="utf-8-sig"))
            if fm.get("worktree_path"):
                fm["worktree_path"] = ""
                write_frontmatter_doc(doc, fm, body)


def cmd_cleanup_worktree(args: argparse.Namespace) -> int:
    """Safely remove a task's isolated .adf/worktrees/<repo>/<id> folder once its PR & spec comment are up."""
    workspace = args.workspace.resolve(strict=True)
    ctx_dir = context_root(workspace)
    task_id = normalize_task_id(args.task)
    info = inspect_task(workspace, ctx_dir, task_id)

    repo_name = args.repo or info["repo"]
    repo_entry = resolve_repo_entry(workspace, repo_name)
    repo_path = (workspace / str(repo_entry.get("path") or ".")).resolve() if repo_entry else None

    wt_rel = info["worktree_path"]
    if not wt_rel:
        if repo_path and repo_path.is_dir():
            git_run(repo_path, "worktree", "prune")
        print(json.dumps({"status": "already_clean", "task_id": task_id, "removed_worktree": ""}, indent=2))
        return 0

    target_wt = (workspace / wt_rel).resolve() if not Path(wt_rel).is_absolute() else Path(wt_rel).resolve()
    if repo_path and target_wt == repo_path:
        raise ValueError("refusing to remove primary repository root (use_worktrees is false)")

    if not target_wt.exists():
        if repo_path and repo_path.is_dir():
            git_run(repo_path, "worktree", "prune")
        clear_recorded_worktree_path(ctx_dir, task_id)
        print(json.dumps({"status": "already_clean", "task_id": task_id, "removed_worktree": wt_rel}, indent=2))
        return 0

    if dirty_count(target_wt) > 0:
        raise ValueError(f"worktree has uncommitted or untracked files: {wt_rel}")

    branch_name = info["branch_name"]
    if repo_path and repo_path.is_dir() and branch_name and not args.allow_unpushed:
        if git_run(repo_path, "remote", "get-url", "origin").returncode == 0:
            git_run(repo_path, "fetch", "--quiet", "origin", branch_name)
            remote_ref = f"refs/remotes/origin/{branch_name}"
            if git_run(repo_path, "show-ref", "--verify", "--quiet", remote_ref).returncode != 0:
                raise ValueError(
                    f"branch {branch_name!r} has not been pushed to origin yet; push before removing worktree"
                )
            head_sha = git_run(target_wt, "rev-parse", "HEAD").stdout.strip()
            if head_sha and git_run(
                repo_path, "merge-base", "--is-ancestor", head_sha, f"origin/{branch_name}"
            ).returncode != 0:
                raise ValueError(
                    f"worktree HEAD ({head_sha[:8]}) has unpushed commits not on origin/{branch_name}"
                )

    if repo_path and repo_path.is_dir():
        rem = git_run(repo_path, "worktree", "remove", str(target_wt))
        if rem.returncode != 0:
            raise ValueError(f"git worktree remove failed: {rem.stderr.strip()}")
        git_run(repo_path, "worktree", "prune")

    # Prune empty .adf/worktrees/<repo> and .adf/worktrees parent folders
    worktrees_root = (workspace / ".adf" / "worktrees").resolve()
    parent = target_wt.parent
    while parent != worktrees_root.parent and parent.is_dir() and not is_link(parent):
        try:
            parent.rmdir()
        except OSError:
            break
        if parent == worktrees_root:
            break
        parent = parent.parent

    clear_recorded_worktree_path(ctx_dir, task_id)
    print(json.dumps({
        "status": "removed",
        "task_id": task_id,
        "removed_worktree": wt_rel,
        "context_preserved": True,
    }, indent=2))
    return 0


def main() -> int:
    """Dispatch task_session CLI commands."""
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="list local unfinished/waiting tasks for the ticket picker")
    p_list.add_argument("--workspace", type=Path, required=True)
    p_list.add_argument("--dashboard-port", type=int, default=8765)

    p_status = sub.add_parser("status", help="check active task, deduplication, and dashboard status")
    p_status.add_argument("--workspace", type=Path, required=True)
    p_status.add_argument("--task", required=True)
    p_status.add_argument("--dashboard-port", type=int, default=8765)

    p_act = sub.add_parser("activate", help="activate or resume a task and its isolated worktree")
    p_act.add_argument("--workspace", type=Path, required=True)
    p_act.add_argument("--task", required=True)
    p_act.add_argument("--repo", default="")
    p_act.add_argument("--prefix", choices=PREFIX_CHOICES, default="")
    p_act.add_argument("--branch", default="")
    p_act.add_argument("--base-branch", default="", help="override default_branch (main) only when requested by user")
    p_act.add_argument("--title", default="")
    p_act.add_argument("--tracker-status", default="")
    p_act.add_argument("--no-worktree", action="store_true")
    switch_group = p_act.add_mutually_exclusive_group()
    switch_group.add_argument("--confirm-switch", action="store_true")
    switch_group.add_argument("--parallel", action="store_true")

    p_stage = sub.add_parser("set-stage", help="update task_stage and tracker_status in spec.md")
    p_stage.add_argument("--workspace", type=Path, required=True)
    p_stage.add_argument("--task", required=True)
    p_stage.add_argument("--stage", choices=STAGE_CHOICES, required=True)
    p_stage.add_argument("--tracker-status", default="")
    p_stage.add_argument("--tagged-owner", default=None)
    p_stage.add_argument("--question", action="append", default=[])
    p_stage.add_argument("--clear-questions", action="store_true")

    p_clean = sub.add_parser("cleanup-worktree", help="remove isolated .adf/worktrees folder after PR & spec comment are posted")
    p_clean.add_argument("--workspace", type=Path, required=True)
    p_clean.add_argument("--task", required=True)
    p_clean.add_argument("--repo", default="")
    p_clean.add_argument("--allow-unpushed", action="store_true")

    args = parser.parse_args()
    try:
        handler = {
            "list": cmd_list,
            "status": cmd_status,
            "activate": cmd_activate,
            "set-stage": cmd_set_stage,
            "cleanup-worktree": cmd_cleanup_worktree,
        }[args.command]
        return handler(args)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"TASK SESSION ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
