#!/usr/bin/env python3
"""Publish completed task specs to a repo's adaptive docs/context folder and prune specs older than retention_days."""

import argparse
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from yaml_config import load_mapping  # noqa: E402


DOCS_CANDIDATES = ("docs", "documentation")


def now_utc() -> datetime:
    """Return current UTC datetime without microseconds."""
    return datetime.now(timezone.utc).replace(microsecond=0)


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


def check_rel(rel: str) -> Path:
    """Reject absolute or parent-traversal relative paths."""
    candidate = Path(rel.strip())
    if not rel.strip() or candidate.is_absolute() or ".." in candidate.parts:
        raise ValueError(f"unsafe relative path: {rel!r}")
    return candidate


def parse_iso(raw: Any) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp, assuming UTC when tzinfo is absent."""
    if isinstance(raw, datetime):
        dt = raw
    elif isinstance(raw, str) and raw.strip():
        try:
            dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def split_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Split YAML frontmatter and Markdown body."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing YAML frontmatter")
    end = next((idx for idx in range(1, len(lines)) if lines[idx].strip() == "---"), None)
    if end is None:
        raise ValueError("unterminated YAML frontmatter")
    fm = yaml.safe_load("\n".join(lines[1:end])) or {}
    if not isinstance(fm, dict):
        raise ValueError("frontmatter must be a mapping")
    return fm, "\n".join(lines[end + 1:])


def serialize_doc(fm: Dict[str, Any], body: str) -> str:
    """Render YAML frontmatter and Markdown body cleanly."""
    dumped = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip()
    trailing = body if body.startswith("\n") else ("\n" + body if body else "\n")
    out = f"---\n{dumped}\n---{trailing}"
    return out if out.endswith("\n") else out + "\n"


def resolve_local_context(workspace: Path, exec_cfg: Dict[str, Any]) -> Path:
    """Resolve the workspace's local gitignored .adf/context directory."""
    ctx = exec_cfg.get("context") if isinstance(exec_cfg.get("context"), dict) else {}
    rel = ctx.get("directory")
    if isinstance(rel, str) and rel.strip() and not Path(rel).is_absolute() and ".." not in Path(rel).parts:
        return workspace / rel.strip()
    return workspace / ".adf" / "context"


def resolve_repo_dirs(repo_checkout: Path, repo_entry: Optional[Dict[str, Any]]) -> Tuple[Path, Path]:
    """Adapt to an existing docs folder (and existing specs subfolder), or use context/specs."""
    cfg_ctx = str((repo_entry or {}).get("context_dir") or "").strip()
    cfg_specs = str((repo_entry or {}).get("specs_dir") or "").strip()

    if cfg_ctx:
        ctx_rel = check_rel(cfg_ctx)
    else:
        existing_docs = next((name for name in DOCS_CANDIDATES if (repo_checkout / name).is_dir()), "")
        ctx_rel = Path(existing_docs) if existing_docs else Path("context")

    if cfg_specs:
        specs_rel = check_rel(cfg_specs)
    else:
        specs_rel = ctx_rel / "specs"
    return ctx_rel, specs_rel


def find_repo_entry(workspace: Path, repo_name: str) -> Optional[Dict[str, Any]]:
    """Look up a registered repository in config/repos.yaml."""
    repos_file = workspace / "config" / "repos.yaml"
    if not repos_file.is_file():
        return None
    cfg = load_mapping(repos_file)
    entries = [r for r in (cfg.get("repos") or []) if isinstance(r, dict) and r.get("name")]
    if repo_name:
        for entry in entries:
            if entry["name"] == repo_name:
                return entry
        raise ValueError(f"repository {repo_name!r} is not registered in config/repos.yaml")
    return entries[0] if len(entries) == 1 else None


def git_last_commit_time(checkout: Path, target: Path) -> Optional[datetime]:
    """Fall back to Git commit timestamp for a tracked completed spec without completed_at."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    res = subprocess.run(
        ["git", "-C", str(checkout), "log", "-1", "--format=%cI", "--", str(target)],
        capture_output=True, text=True, env=env, check=False,
    )
    if res.returncode == 0 and res.stdout.strip():
        return parse_iso(res.stdout.strip())
    return None


def git_remove_or_unlink(checkout: Path, target: Path) -> None:
    """Remove a spec file via `git rm -f` if tracked by Git, otherwise unlink."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    tracked = subprocess.run(
        ["git", "-C", str(checkout), "ls-files", "--error-unmatch", "--", str(target)],
        capture_output=True, text=True, env=env, check=False,
    )
    if tracked.returncode == 0:
        subprocess.run(
            ["git", "-C", str(checkout), "rm", "-f", "--quiet", "--", str(target)],
            capture_output=True, text=True, env=env, check=True,
        )
    elif target.exists():
        target.unlink()


def strip_local_sections(body: str) -> str:
    """Strip local-only gate warnings and temporary blocking-question sections before uploading."""
    cleaned_lines: List[str] = []
    skip_blocking = False
    for line in body.splitlines():
        if line.strip().startswith("> **Approval Gate 1**:"):
            continue
        if line.lstrip().startswith("## Blocking Questions & Tracker Thread"):
            skip_blocking = True
            continue
        if skip_blocking and line.lstrip().startswith("## "):
            skip_blocking = False
        if not skip_blocking:
            cleaned_lines.append(line)
    return "\n".join(cleaned_lines)


def publish_spec(
    local_ctx: Path,
    checkout: Path,
    specs_rel: Path,
    task_id: str,
    completed_at: datetime,
) -> Path:
    """Publish the clean completed spec from .adf/context/tasks/<id>/spec.md into <checkout>/<specs_rel>/<id>.md."""
    source = local_ctx / "tasks" / task_id / "spec.md"
    if not source.is_file() or is_link(source):
        raise ValueError(f"local spec not found: {source}")
    fm, body = split_frontmatter(source.read_text(encoding="utf-8-sig"))

    # Keep only portable, secret-free team metadata (strip local machine worktree_path & waiting fields)
    published_fm = {
        "task_id": str(fm.get("task_id") or task_id),
        "title": str(fm.get("title") or ""),
        "task_stage": "COMPLETED",
        "repo": str(fm.get("repo") or ""),
        "base_branch": str(fm.get("base_branch") or ""),
        "branch_name": str(fm.get("branch_name") or ""),
        "approval_gate_1": str(fm.get("approval_gate_1") or "APPROVED"),
        "approved_by": str(fm.get("approved_by") or ""),
        "approved_at": str(fm.get("approved_at") or ""),
        "completed_at": completed_at.isoformat().replace("+00:00", "Z"),
    }
    dest_dir = checkout / specs_rel
    if is_link(dest_dir):
        raise ValueError(f"refusing linked specs directory: {dest_dir}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{task_id}.md"
    dest.write_text(serialize_doc(published_fm, strip_local_sections(body)), encoding="utf-8")
    return dest


def scan_and_prune_specs(
    checkout: Path,
    specs_rel: Path,
    local_ctx: Path,
    retention_days: int,
    exclude_task_id: str,
    now: datetime,
    apply: bool,
) -> Tuple[List[Dict[str, Any]], List[str], str]:
    """Find (and optionally delete) COMPLETED specs older than retention_days, building a PR comment."""
    if retention_days <= 0:
        return [], [], ""

    specs_dir = checkout / specs_rel
    deleted_repo_specs: List[Dict[str, Any]] = []
    if specs_dir.is_dir() and not is_link(specs_dir):
        for candidate in sorted(specs_dir.glob("*.md")):
            if is_link(candidate) or not candidate.is_file():
                continue
            try:
                fm, _ = split_frontmatter(candidate.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError, yaml.YAMLError):
                continue
            spec_id = str(fm.get("task_id") or candidate.stem)
            if exclude_task_id and spec_id == exclude_task_id:
                continue
            stage = str(fm.get("task_stage") or "")
            # Only COMPLETED specs are ever eligible for retention cleanup
            if stage and stage != "COMPLETED":
                continue
            completed_dt = (
                parse_iso(fm.get("completed_at"))
                or parse_iso(fm.get("approved_at"))
                or git_last_commit_time(checkout, candidate)
            )
            if completed_dt is None:
                continue
            age_days = int((now - completed_dt).total_seconds() // 86400)
            if age_days >= retention_days:
                rel_str = candidate.relative_to(checkout).as_posix()
                deleted_repo_specs.append({
                    "task_id": spec_id,
                    "title": str(fm.get("title") or ""),
                    "completed_at": completed_dt.date().isoformat(),
                    "age_days": age_days,
                    "path": rel_str,
                })
                if apply:
                    git_remove_or_unlink(checkout, candidate)

    # Also prune local .adf/context/tasks/<id> folders that were completed >= retention_days ago
    pruned_local: List[str] = []
    tasks_dir = local_ctx / "tasks"
    if tasks_dir.is_dir() and not is_link(tasks_dir):
        for entry in sorted(tasks_dir.iterdir()):
            if not entry.is_dir() or is_link(entry) or (exclude_task_id and entry.name == exclude_task_id):
                continue
            spec_file = entry / "spec.md"
            prog_file = entry / "progress.md"
            is_done = False
            stamp: Optional[datetime] = None
            for doc_path, key, val in (
                (spec_file, "task_stage", "COMPLETED"),
                (prog_file, "current_phase", "completed"),
            ):
                if doc_path.is_file() and not is_link(doc_path):
                    try:
                        fm, _ = split_frontmatter(doc_path.read_text(encoding="utf-8-sig"))
                        if fm.get(key) == val:
                            is_done = True
                            stamp = (
                                parse_iso(fm.get("completed_at"))
                                or parse_iso(fm.get("gate_2_approved_at"))
                                or datetime.fromtimestamp(doc_path.stat().st_mtime, tz=timezone.utc)
                            )
                    except (OSError, ValueError, yaml.YAMLError):
                        pass
            if is_done and stamp is not None and int((now - stamp).total_seconds() // 86400) >= retention_days:
                pruned_local.append(entry.name)
                if apply:
                    shutil.rmtree(entry)

    comment = ""
    if deleted_repo_specs:
        lines = [
            f"### Automated Spec Retention Cleanup (`>{retention_days}` days)",
            "",
            f"Removed **{len(deleted_repo_specs)}** completed task spec(s) older than `{retention_days}` days from `{specs_rel.as_posix()}/` (full history remains in Git and the issue tracker):",
            "",
        ]
        for item in deleted_repo_specs:
            title_part = f" — {item['title']}" if item["title"] else ""
            lines.append(
                f"- **`{item['task_id']}`**{title_part} *(completed {item['completed_at']}, {item['age_days']} days old — `{item['path']}`)*"
            )
        comment = "\n".join(lines) + "\n"

    return deleted_repo_specs, pruned_local, comment


def main() -> int:
    """CLI entrypoint for adaptive repo context resolution, spec publishing, and 6-month cleanup."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--repo", default="", help="registered repo name in config/repos.yaml")
    parser.add_argument("--checkout", type=Path, help="path to the target repo or isolated task worktree")
    parser.add_argument("--publish-task", default="", help="task ID to publish from .adf/context into <specs_dir>/")
    parser.add_argument("--retention-days", type=int, default=None)
    parser.add_argument("--now", default="", help="optional ISO-8601 clock override for deterministic tests")
    parser.add_argument("--apply", action="store_true", help="write published spec and delete expired specs")
    args = parser.parse_args()

    try:
        workspace = args.workspace.resolve(strict=True)
        exec_file = workspace / "config" / "execution.yaml"
        exec_cfg = load_mapping(exec_file) if exec_file.is_file() else {}
        specs_cfg = exec_cfg.get("specs") if isinstance(exec_cfg.get("specs"), dict) else {}
        promote = specs_cfg.get("promote_on_deliver", True) is not False
        cfg_retention = specs_cfg.get("retention_days", 180)
        retention_days = (
            args.retention_days
            if args.retention_days is not None
            else (cfg_retention if isinstance(cfg_retention, int) and not isinstance(cfg_retention, bool) else 180)
        )

        local_ctx = resolve_local_context(workspace, exec_cfg)
        repo_entry = find_repo_entry(workspace, args.repo)
        if args.checkout is not None:
            checkout = args.checkout.resolve(strict=True)
        elif repo_entry is not None and repo_entry.get("path"):
            checkout = (workspace / str(repo_entry["path"])).resolve(strict=True)
        else:
            checkout = workspace

        ctx_rel, specs_rel = resolve_repo_dirs(checkout, repo_entry)
        now = parse_iso(args.now) if args.now else now_utc()
        if now is None:
            raise ValueError(f"invalid --now timestamp: {args.now!r}")

        published_path = ""
        if args.publish_task and promote:
            if args.apply:
                dest = publish_spec(local_ctx, checkout, specs_rel, args.publish_task, now)
                published_path = dest.relative_to(checkout).as_posix()
            else:
                published_path = (specs_rel / f"{args.publish_task}.md").as_posix()

        deleted_specs, pruned_local, pr_comment = scan_and_prune_specs(
            checkout=checkout,
            specs_rel=specs_rel,
            local_ctx=local_ctx,
            retention_days=retention_days,
            exclude_task_id=args.publish_task,
            now=now,
            apply=args.apply,
        )

        print(json.dumps({
            "applied": args.apply,
            "checkout": str(checkout),
            "repo_context_dir": ctx_rel.as_posix(),
            "repo_specs_dir": specs_rel.as_posix(),
            "retention_days": retention_days,
            "published_spec": published_path,
            "deleted_repo_specs": deleted_specs,
            "pruned_local_tasks": pruned_local,
            "pr_comment_markdown": pr_comment,
        }, indent=2))
        return 0
    except (OSError, ValueError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        print(f"PRUNE SPECS ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
