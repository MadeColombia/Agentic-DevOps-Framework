#!/usr/bin/env python3
"""Render a sanitized PR comment containing the full task spec, findings, fixes, and things to keep in mind."""

import argparse
import json
import re
import shutil
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from yaml_config import load_mapping  # noqa: E402


SECRET_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"gh[pousr]_[A-Za-z0-9]{6,}",
        r"github_pat_[A-Za-z0-9_]+",
        r"ATATT[A-Za-z0-9_\-=]+",
        r"sk-[A-Za-z0-9]{16,}",
        r"AKIA[0-9A-Z]{16}",
        r"xox[abprs]-[A-Za-z0-9-]{10,}",
        r"Bearer\s+[A-Za-z0-9._\-]{10,}",
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
        r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\s*[:=]\s*\S+",
    )
)

LOCAL_PATH_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?<![A-Za-z0-9_])/(?:Users|home|private/var/folders|var/folders)/[^\s`)\"'>]+",
        r"\b[A-Za-z]:\\Users\\[^\s`)\"'>]+",
    )
)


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


def sanitize_text(text: str) -> str:
    """Redact credentials and scrub developer-local filesystem paths."""
    cleaned = text
    for pattern in SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED]", cleaned)
    for pattern in LOCAL_PATH_PATTERNS:
        cleaned = pattern.sub("<local-path>", cleaned)
    cleaned = re.sub(r"<!--.*?-->", "", cleaned, flags=re.S)
    return cleaned.strip()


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


def parse_sections(body: str) -> Dict[str, str]:
    """Extract `## Heading` sections from a Markdown document."""
    sections: Dict[str, List[str]] = {}
    current_key = ""
    for line in body.splitlines():
        if line.startswith("## "):
            current_key = line[3:].strip()
            sections[current_key] = []
        elif current_key:
            sections[current_key].append(line)
    return {k: sanitize_text("\n".join(v)) for k, v in sections.items()}


def parse_table_rows(section_text: str) -> List[List[str]]:
    """Return non-empty data rows from a Markdown table inside section_text."""
    table_lines = [ln.strip() for ln in section_text.splitlines() if ln.strip().startswith("|")]
    if len(table_lines) < 2:
        return []
    rows: List[List[str]] = []
    for line in table_lines:
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
            continue
        rows.append(cells)
    data_rows = rows[1:]
    return [r for r in data_rows if any(cell and cell != "1" for cell in r)]


def resolve_local_context(workspace: Path, exec_cfg: Dict[str, Any]) -> Path:
    """Resolve the workspace's local gitignored .adf/context directory."""
    ctx = exec_cfg.get("context") if isinstance(exec_cfg.get("context"), dict) else {}
    rel = ctx.get("directory")
    if isinstance(rel, str) and rel.strip() and not Path(rel).is_absolute() and ".." not in Path(rel).parts:
        return workspace / rel.strip()
    return workspace / ".adf" / "context"


def read_optional_doc(path: Path) -> Tuple[Dict[str, Any], Dict[str, str]]:
    """Read frontmatter and `##` sections of an optional task document."""
    if not path.is_file() or is_link(path):
        return {}, {}
    fm, body = split_frontmatter(path.read_text(encoding="utf-8-sig"))
    return fm, parse_sections(body)


def non_placeholder(text: str) -> str:
    """Return cleaned text if it carries real content beyond empty list bullets."""
    stripped = text.strip()
    if stripped in ("", "-", "1.", "1.\n2.", "- None", "- None identified"):
        return ""
    return stripped


def build_pr_spec_comment(local_ctx: Path, task_id: str) -> str:
    """Compile spec.md, context.md, and progress.md into a reviewer-friendly PR comment."""
    task_dir = local_ctx / "tasks" / task_id
    spec_path = task_dir / "spec.md"
    if not spec_path.is_file() or is_link(spec_path):
        raise ValueError(f"local spec not found: {spec_path}")

    spec_fm, spec_sec = read_optional_doc(spec_path)
    ctx_fm, ctx_sec = read_optional_doc(task_dir / "context.md")
    prog_fm, prog_sec = read_optional_doc(task_dir / "progress.md")

    title = sanitize_text(str(spec_fm.get("title") or ctx_fm.get("title") or task_id))
    branch = sanitize_text(str(prog_fm.get("branch") or spec_fm.get("branch_name") or ""))
    base_branch = sanitize_text(str(spec_fm.get("base_branch") or "main"))
    approved_by = sanitize_text(str(spec_fm.get("approved_by") or ""))

    lines: List[str] = [
        f"## Implementation Spec & Delivery Findings — `{task_id}`: {title}",
        "",
    ]
    meta_bits = []
    if branch:
        meta_bits.append(f"**Branch**: `{branch}` → `{base_branch}`")
    if approved_by:
        meta_bits.append(f"**Plan Approved (Gate 1)**: {approved_by}")
    if meta_bits:
        lines.append(" · ".join(meta_bits))
        lines.append("")

    # 1. Full Implementation Spec sections
    lines.append("### 1. Implementation Specification")
    lines.append("")
    spec_order = (
        ("What Is Going to Change", "What Changed"),
        ("Why It Needs to Change", "Why It Changed"),
        ("Proposed Implementation", "Technical Design & Implementation"),
        ("Impacted Components & Files", "Impacted Components & Files"),
        ("Testing Approach", "Testing & Validation Approach"),
    )
    added_spec_part = False
    for raw_heading, display_heading in spec_order:
        val = non_placeholder(spec_sec.get(raw_heading, ""))
        if val:
            added_spec_part = True
            lines.extend([f"#### {display_heading}", val, ""])
    impl_summary = non_placeholder(prog_sec.get("Implementation Summary", ""))
    if impl_summary:
        added_spec_part = True
        lines.extend(["#### Final Implementation Summary", impl_summary, ""])
    if not added_spec_part:
        lines.extend(["_See task branch diff for implementation details._", ""])

    # 2. Key Findings, Assumptions & Autonomous Fixes Applied
    lines.append("### 2. Key Findings & Autonomous Fixes Applied")
    lines.append("")
    findings_added = False

    alignment = non_placeholder(prog_sec.get("Context & Spec Alignment Check", ""))
    if alignment:
        findings_added = True
        lines.extend(["**Context & Spec Alignment**:", alignment, ""])

    assumptions_rows = parse_table_rows(ctx_sec.get("Approved Assumptions", ""))
    if assumptions_rows:
        findings_added = True
        lines.append("**Approved Assumptions**:")
        for row in assumptions_rows:
            cells = (row + ["", "", "", "", ""])[:5]
            if cells[1]:
                note = f" ({cells[4]})" if cells[4] else ""
                lines.append(f"- {cells[1]} *(approved by {cells[2] or 'user'})*{note}")
        lines.append("")

    fix_rows = parse_table_rows(prog_sec.get("Fix Loop Log", ""))
    bypassed = prog_fm.get("fix_loop_bypassed") is True
    if fix_rows:
        findings_added = True
        bypass_note = " *(attempt limit bypassed with user approval)*" if bypassed else ""
        lines.append(f"**Autonomous Fix Loop Findings**{bypass_note}:")
        for row in fix_rows:
            cells = (row + ["", "", "", "", ""])[:5]
            attempt, failure, cause, fix_applied, retest = cells
            if any((failure, cause, fix_applied)):
                lines.append(
                    f"- **Attempt {attempt or '?'}**: {failure or 'Validation failure'} → "
                    f"*Root cause*: {cause or 'n/a'} → *Fix*: {fix_applied or 'n/a'} ({retest or 're-tested'})"
                )
        lines.append("")
    else:
        findings_added = True
        lines.extend(["- All automated validation checks passed without requiring fix-loop retries.", ""])

    if not findings_added:
        lines.extend(["- No unexpected findings during implementation.", ""])

    visual_change = prog_fm.get("visual_change") is True or spec_fm.get("visual_change") is True
    if visual_change:
        vis = prog_fm.get("visual_evidence") if isinstance(prog_fm.get("visual_evidence"), dict) else {}
        urls = vis.get("pr_media_urls") if isinstance(vis.get("pr_media_urls"), dict) else {}
        att_status = sanitize_text(str(vis.get("pr_attachment_status") or "PENDING"))
        before_files = [sanitize_text(str(x)) for x in (vis.get("before_files") or []) if str(x).strip()]
        after_files = [sanitize_text(str(x)) for x in (vis.get("after_files") or []) if str(x).strip()]
        motion_files = [sanitize_text(str(x)) for x in (vis.get("motion_files") or []) if str(x).strip()]
        lines.append("**Visual Evidence (PR-Only — Zero Git Commits)**:")
        if att_status == "ATTACHED" and urls:
            lines.append("- Before / After screenshots (and motion capture if applicable) are attached directly in the PR description.")
            for name in (*before_files, *after_files, *motion_files):
                clean_url = sanitize_text(str(urls.get(name) or ""))
                if clean_url.startswith(("http://", "https://")):
                    lines.append(f"  - `{Path(name).name}`: {clean_url}")
        else:
            all_names = ", ".join(f"`{Path(n).name}`" for n in (*before_files, *after_files, *motion_files)) or "captured locally"
            lines.append(
                f"- Visual captures ({all_names}) are saved locally outside Git (`{att_status}`) — "
                "see PR description for attached media or pending manual attachment slots."
            )
        lines.append("")

    # 3. Things to Keep in Mind
    lines.append("### 3. Things to Keep in Mind")
    lines.append("")
    keep_in_mind_added = False

    risks = non_placeholder(spec_sec.get("Risks & Open Notes", ""))
    if risks:
        keep_in_mind_added = True
        lines.extend(["**Risks & Design Notes**:", risks, ""])

    limitations_key = next(
        (k for k in prog_sec if k.startswith("Known Limitations")), ""
    )
    limitations = non_placeholder(prog_sec.get(limitations_key, "")) if limitations_key else ""
    if limitations:
        keep_in_mind_added = True
        lines.extend(["**Known Limitations & Unvalidated Items**:", limitations, ""])

    doc_rows = parse_table_rows(prog_sec.get("Approved Documentation Updates", ""))
    if doc_rows:
        keep_in_mind_added = True
        lines.append("**User-Approved Documentation Updates**:")
        for row in doc_rows:
            cells = (row + ["", "", "", "", ""])[:5]
            if cells[0]:
                lines.append(f"- `{cells[0]}` ({cells[1] or 'docs'}): **{cells[3] or 'Updated'}** *(approved by {cells[4] or 'user'})*")
        lines.append("")

    if not keep_in_mind_added:
        lines.extend(["- No special rollout caveats, known limitations, or external documentation changes.", ""])

    return "\n".join(lines).rstrip() + "\n"


def prune_expired_local_tasks(
    local_ctx: Path,
    retention_days: int,
    exclude_task_id: str,
    now: datetime,
) -> List[str]:
    """Delete completed local .adf/context/tasks/<id> folders older than retention_days."""
    if retention_days <= 0:
        return []
    tasks_dir = local_ctx / "tasks"
    if not tasks_dir.is_dir() or is_link(tasks_dir):
        return []

    pruned: List[str] = []
    for entry in sorted(tasks_dir.iterdir()):
        if not entry.is_dir() or is_link(entry) or (exclude_task_id and entry.name == exclude_task_id):
            continue
        is_done = False
        stamp: Optional[datetime] = None
        for filename, key, done_val in (
            ("spec.md", "task_stage", "COMPLETED"),
            ("progress.md", "current_phase", "completed"),
        ):
            doc_path = entry / filename
            if doc_path.is_file() and not is_link(doc_path):
                try:
                    fm, _ = split_frontmatter(doc_path.read_text(encoding="utf-8-sig"))
                    if fm.get(key) == done_val:
                        is_done = True
                        stamp = (
                            parse_iso(fm.get("completed_at"))
                            or parse_iso(fm.get("gate_2_approved_at"))
                            or parse_iso(fm.get("approved_at"))
                            or datetime.fromtimestamp(doc_path.stat().st_mtime, tz=timezone.utc)
                        )
                except (OSError, ValueError, yaml.YAMLError):
                    pass
        if is_done and stamp is not None and int((now - stamp).total_seconds() // 86400) >= retention_days:
            pruned.append(entry.name)
            shutil.rmtree(entry)
    return pruned


def main() -> int:
    """Render the PR spec & findings comment (and optionally prune expired local task folders)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--task", required=True, help="task ID in .adf/context/tasks/<id>")
    parser.add_argument("--prune-local", action="store_true", help="prune completed local task folders older than local_retention_days")
    parser.add_argument("--retention-days", type=int, default=None)
    parser.add_argument("--now", default="", help="optional ISO-8601 clock override for deterministic tests")
    parser.add_argument("--json", action="store_true", help="emit JSON containing comment_markdown and pruned_local_tasks")
    args = parser.parse_args()

    try:
        workspace = args.workspace.resolve(strict=True)
        exec_file = workspace / "config" / "execution.yaml"
        exec_cfg = load_mapping(exec_file) if exec_file.is_file() else {}
        specs_cfg = exec_cfg.get("specs") if isinstance(exec_cfg.get("specs"), dict) else {}
        cfg_ret = specs_cfg.get("local_retention_days", 180)
        retention_days = (
            args.retention_days
            if args.retention_days is not None
            else (cfg_ret if isinstance(cfg_ret, int) and not isinstance(cfg_ret, bool) else 180)
        )

        local_ctx = resolve_local_context(workspace, exec_cfg)
        now = parse_iso(args.now) if args.now else now_utc()
        if now is None:
            raise ValueError(f"invalid --now timestamp: {args.now!r}")

        comment = build_pr_spec_comment(local_ctx, args.task)
        pruned_local = (
            prune_expired_local_tasks(local_ctx, retention_days, args.task, now)
            if args.prune_local
            else []
        )

        if args.json:
            print(json.dumps({
                "task_id": args.task,
                "post_pr_comment": specs_cfg.get("post_pr_comment", True) is not False,
                "pruned_local_tasks": pruned_local,
                "comment_markdown": comment,
            }, indent=2))
        else:
            sys.stdout.write(comment)
        return 0
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"RENDER PR SPEC COMMENT ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
