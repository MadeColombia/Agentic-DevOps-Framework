"""Read-only collector that summarizes agentic development state for the dashboard.

Everything here only reads files the framework skills already write (`config/*.yaml`,
`.adf/context/tasks/<id>/{context,spec,progress}.md`, `.adf/*.json`) plus read-only Git queries.
Nothing is written, no workspace code is executed, and secret-looking text is redacted.
"""

import json
import os
import re
import stat
import subprocess
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml


STEPS = (
    ("plan", "Plan & readiness check"),
    ("gate1", "Approval Gate 1 (plan)"),
    ("develop", "Develop & validate"),
    ("gate2", "Docs review & Approval Gate 2 (PR)"),
    ("delivered", "PR opened & tracker updated"),
)
STAGE_INDEX = {key: index for index, (key, _) in enumerate(STEPS)}
STALE_DAYS = 3
MAX_FILE_BYTES = 1_000_000
MAX_STRING = 600
MAX_ITEMS = 200
MAX_TASKS = 200
TASK_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*\Z")
HOOK_MARKER = "# Agentic DevOps Framework hook shim v2"
HOOK_NAMES = ("pre-commit", "pre-push")
PR_URL = re.compile(r"https?://[^\s)>\]]+/(?:pull|pullrequest|pull-requests)/\d+")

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


# --------------------------------------------------------------------------- safety helpers


def is_link(path: Path) -> bool:
    """Detect symbolic links and Windows junctions without following them."""
    try:
        info = path.lstat()
    except (FileNotFoundError, NotADirectoryError):
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def safe_path(root: Path, relative: Path) -> Path:
    """Join a relative path to root, rejecting traversal and any linked component."""
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("unsafe relative path")
    current = root
    for part in relative.parts:
        current = current / part
        if is_link(current):
            raise ValueError("refusing linked path")
    return current


def read_limited(path: Path) -> str:
    """Read a small regular text file, refusing links and oversized files."""
    if is_link(path) or not path.is_file():
        raise ValueError("not a regular file")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("file is too large")
    return path.read_text(encoding="utf-8-sig")


def redact(text: str) -> str:
    """Replace anything resembling a credential before it can reach the browser."""
    for pattern in SECRET_PATTERNS:
        text = pattern.sub("[REDACTED]", text)
    return text


def jsonable(value: Any) -> Any:
    """Convert YAML/Python values into bounded, redacted JSON-safe data."""
    if isinstance(value, dict):
        return {str(key)[:80]: jsonable(item) for key, item in list(value.items())[:MAX_ITEMS]}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in list(value)[:MAX_ITEMS]]
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = redact(str(value))
    return text if len(text) <= MAX_STRING else text[:MAX_STRING] + "..."


def safe_url(value: Any) -> str:
    """Return an http(s) URL without whitespace, or an empty string."""
    if isinstance(value, str) and re.fullmatch(r"https?://[^\s<>\"']+", value.strip()):
        return redact(value.strip())
    return ""


def parse_time(value: Any) -> Optional[datetime]:
    """Parse an ISO-8601 timestamp (assuming UTC when no zone is given)."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


# --------------------------------------------------------------------------- document parsing


def split_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Split a Markdown file into its YAML frontmatter mapping and body."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing frontmatter")
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        raise ValueError("unterminated frontmatter")
    data = yaml.safe_load("\n".join(lines[1:end]))
    if not isinstance(data, dict):
        raise ValueError("frontmatter is not a mapping")
    return data, "\n".join(lines[end + 1:])


def table_rows(body: str, heading: str) -> List[List[str]]:
    """Return data rows of the first Markdown table under a `##` heading."""
    lines = body.splitlines()
    start = next(
        (i for i, line in enumerate(lines) if line.lstrip().startswith("##") and heading in line), None
    )
    if start is None:
        return []
    rows: List[List[str]] = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if stripped.startswith("##"):
            break
        if not stripped.startswith("|"):
            if rows:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if all(re.fullmatch(r":?-{2,}:?", cell) for cell in cells if cell):
            continue
        rows.append(cells)
    return rows[1:]  # drop the header row


def read_doc(path: Path) -> Dict[str, Any]:
    """Read one task document, reporting problems instead of raising."""
    result: Dict[str, Any] = {"exists": False, "fm": {}, "body": "", "mtime": None, "error": ""}
    try:
        if not path.exists() and not is_link(path):
            return result
        text = read_limited(path)
        result["exists"] = True
        result["mtime"] = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
        result["fm"], result["body"] = split_frontmatter(text)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        result["error"] = type(exc).__name__ if not isinstance(exc, ValueError) else str(exc)
    return result


def acceptance_from_context(body: str) -> Dict[str, int]:
    """Count acceptance criteria checkboxes that carry real text."""
    checked = total = 0
    for match in re.finditer(r"^\s*-\s*\[( |x|X)\]\s*(.+)$", body, re.M):
        text = re.sub(r"^AC-?\d+\s*:?\s*", "", match.group(2).strip())
        if not text:
            continue
        total += 1
        checked += match.group(1) in ("x", "X")
    return {"checked": checked, "total": total}


def acceptance_from_progress(body: str) -> Dict[str, int]:
    """Count acceptance criteria evidence statuses from the progress table."""
    counts = {"pass": 0, "fail": 0, "pending": 0}
    for cells in table_rows(body, "Acceptance Criteria to Evidence Map"):
        if len(cells) < 3 or not re.fullmatch(r"AC-?\d+", cells[0]) or not cells[1]:
            continue
        status = cells[2].lower()
        counts["pass" if status.startswith("pass") else "fail" if status.startswith("fail") else "pending"] += 1
    return counts


def open_questions(body: str) -> List[str]:
    """Extract the numbered questions listed under 'Questions to resolve'."""
    lines = body.splitlines()
    start = next((i for i, line in enumerate(lines) if "Questions to resolve" in line), None)
    questions: List[str] = []
    if start is None:
        return questions
    for line in lines[start + 1:]:
        match = re.match(r"^\s+\d+\.\s*(\S.*)$", line)
        if match:
            questions.append(match.group(1).strip())
        elif line.strip() and not re.match(r"^\s+\d+\.\s*$", line):
            break
    return questions


def audit_rows(body: str) -> List[Dict[str, str]]:
    """Return completed rows of the Approval & Audit Log (rows with a timestamp)."""
    rows = []
    for cells in table_rows(body, "Approval & Audit Log"):
        cells = (cells + ["", "", "", ""])[:4]
        if cells[0]:
            rows.append({"timestamp": cells[0], "event": cells[1], "actor": cells[2], "notes": cells[3]})
    return rows


def fix_log_entries(body: str) -> List[Dict[str, str]]:
    """Return filled rows in the Fix Loop Log as structured entries."""
    entries: List[Dict[str, str]] = []
    for cells in table_rows(body, "Fix Loop Log"):
        cells = (cells + ["", "", "", "", ""])[:5]
        if any(cell and cell != "1" for cell in cells):
            entries.append({
                "attempt": cells[0],
                "failure": cells[1],
                "cause": cells[2],
                "fix": cells[3],
                "retest": cells[4],
            })
    return entries


def fix_log_rows(body: str) -> int:
    """Count filled rows in the Fix Loop Log."""
    return sum(1 for cells in table_rows(body, "Fix Loop Log") if any(cells))


# --------------------------------------------------------------------------- state derivation


def derive_stage(facts: Dict[str, Any]) -> Dict[str, Any]:
    """Map saved task facts to a pipeline stage, a status, and who must act next."""
    phase = facts["phase"]
    task_stage = facts.get("task_stage", "")
    if phase == "completed" or task_stage == "COMPLETED":
        return {"stage": "delivered", "status": "done", "label": "Delivered", "waiting_on": "none", "kind": ""}
    if facts["readiness"] == "ON_HOLD" or phase == "on-hold" or task_stage in ("WAITING_FOR_INFO", "BLOCKED"):
        return {"stage": "plan", "status": "on_hold", "waiting_on": "pm", "kind": "on_hold",
                "label": "ON HOLD - waiting for answers from the PM / Product Owner"}
    if not facts["has_context"] and not facts["has_spec"]:
        return {"stage": "plan", "status": "not_started", "label": "Not started", "waiting_on": "none", "kind": ""}
    if not facts["has_context"] or facts["readiness"] != "READY":
        return {"stage": "plan", "status": "in_progress", "waiting_on": "none", "kind": "",
                "label": "Gathering context / readiness check"}
    if not facts["gate1_approved"]:
        if facts["has_spec"]:
            return {"stage": "gate1", "status": "waiting_you", "waiting_on": "you", "kind": "approval",
                    "label": "Awaiting Approval Gate 1 (review the plan)"}
        return {"stage": "plan", "status": "in_progress", "waiting_on": "none", "kind": "",
                "label": "Drafting the implementation spec"}
    if phase == "deliver" or task_stage == "DELIVERING":
        if not facts["gate2_approved"]:
            return {"stage": "gate2", "status": "waiting_you", "waiting_on": "you", "kind": "approval",
                    "label": "Awaiting Approval Gate 2 (review the PR preview)"}
        return {"stage": "gate2", "status": "in_progress", "waiting_on": "none", "kind": "",
                "label": "Gate 2 approved - opening the PR and updating the tracker"}
    if facts["fix_attempts"] >= facts["max_attempts"] and not facts.get("fix_loop_bypassed"):
        return {"stage": "develop", "status": "blocked", "waiting_on": "you", "kind": "blocked",
                "label": "Fix-loop limit reached (%d/%d) - ask to bypass or guide"
                         % (facts["fix_attempts"], facts["max_attempts"])}
    if facts["testing_required"] and facts["testing_status"] == "PENDING":
        return {"stage": "develop", "status": "waiting_you", "waiting_on": "you", "kind": "testing",
                "label": "Manual user testing needed"}
    if facts["testing_status"] == "FAILED":
        return {"stage": "develop", "status": "in_progress", "waiting_on": "none", "kind": "",
                "label": "Fixing after failed user testing"}
    return {"stage": "develop", "status": "in_progress", "waiting_on": "none", "kind": "",
            "label": "Developing & validating"}


def remaining_steps(stage: str, status: str, missing_evidence: List[str], ac: Dict[str, int]) -> List[str]:
    """List what is left to do for a task."""
    if status == "done":
        return []
    first = 0 if status == "not_started" else STAGE_INDEX[stage]
    steps = [label for _, label in STEPS[first:]]
    if missing_evidence:
        steps.append("Evidence still missing: " + ", ".join(missing_evidence))
    if ac["total"] and ac["checked"] < ac["total"]:
        steps.append("Acceptance criteria unchecked: %d of %d" % (ac["total"] - ac["checked"], ac["total"]))
    return steps


def build_timeline(ctx_fm: Dict[str, Any], spec_fm: Dict[str, Any], prog_fm: Dict[str, Any],
                   audit: List[Dict[str, str]], now: datetime) -> List[Dict[str, Any]]:
    """Merge dated events and compute the time spent between consecutive events."""
    events = []
    if ctx_fm.get("gathered_at"):
        events.append((str(ctx_fm["gathered_at"]), "Context gathered"))
    if spec_fm.get("approved_at"):
        events.append((str(spec_fm["approved_at"]), "Approval Gate 1 approved"))
    if prog_fm.get("gate_2_approved_at"):
        events.append((str(prog_fm["gate_2_approved_at"]), "Approval Gate 2 approved"))
    for row in audit:
        events.append((row["timestamp"], row["event"] or "Event"))
    seen = set()
    unique = []
    for when, event in events:
        if (when, event) not in seen:
            seen.add((when, event))
            unique.append((when, event))
    dated = sorted(((parse_time(w), w, e) for w, e in unique), key=lambda item: (item[0] is None, item[0] or now))
    timeline = []
    previous = None
    for parsed, when, event in dated:
        gap = int((parsed - previous).total_seconds()) if parsed and previous else None
        timeline.append({"when": when, "event": event, "since_previous_seconds": gap})
        previous = parsed or previous
    return timeline


def derive_road_and_guidance(
    task_id: str,
    facts: Dict[str, Any],
    state: Dict[str, Any],
    missing_evidence: List[str],
) -> Tuple[str, str, str]:
    """Return (road_node, friendly next_action text, copyable AI chat prompt)."""
    status = state["status"]
    stage = state["stage"]
    if status == "done":
        return (
            "delivered",
            "Completed — PR opened and issue tracker updated. If reviewers request changes, run the PR feedback loop.",
            f"Use deliver to address PR review comments on {task_id}",
        )
    if status == "on_hold":
        return (
            "on_hold",
            "Paused waiting on answers to the clarification questions below. Once answered in the ticket or chat, resume planning.",
            f"Use understand-and-plan to resume {task_id} with the updated answers",
        )
    if status == "not_started":
        return (
            "plan",
            "Not started yet. Ask the agent to gather ticket and documentation context.",
            f"Use orchestration to work on {task_id}",
        )
    if stage == "plan":
        return (
            "plan",
            "Agent is gathering context, checking readiness, and drafting the technical implementation spec.",
            f"Use understand-and-plan to finish planning {task_id}",
        )
    if stage == "gate1":
        return (
            "gate1",
            f"Review .adf/context/tasks/{task_id}/spec.md. No code can be changed until you approve Approval Gate 1.",
            f"I approve Gate 1 for {task_id}. Proceed to develop-and-validate.",
        )
    if stage == "gate2":
        if not facts["gate2_approved"]:
            return (
                "gate2",
                "Review the 9-point documentation check, validation evidence, and PR preview, then approve Approval Gate 2 to open the PR.",
                f"I approve Gate 2 for {task_id}. Open the pull request and update the issue tracker.",
            )
        return (
            "gate2",
            "Gate 2 is approved — opening the pull request and posting the delivery summary to the issue tracker.",
            f"Use deliver to complete PR creation and tracker update for {task_id}",
        )
    if status == "blocked":
        return (
            "fix_loop",
            f"Automated fix loop reached its {facts['fix_attempts']}/{facts['max_attempts']} retry budget. Inspect the Fix Loop Log and guide the next step.",
            f"Review .adf/context/tasks/{task_id}/progress.md fix loop failures and propose options before retrying {task_id}",
        )
    if state["kind"] == "testing":
        return (
            "user_testing",
            "Automated checks ran; verify the change manually and tell the agent whether user testing passed or what failed.",
            f"Manual user testing passed for {task_id}. Continue to deliver.",
        )
    if facts["fix_attempts"] > 0 or facts["testing_status"] == "FAILED":
        return (
            "fix_loop",
            f"Running root-cause fix loop (attempt {facts['fix_attempts']} of {facts['max_attempts']}).",
            f"Use develop-and-validate to continue fixing and validating {task_id}",
        )
    if not missing_evidence:
        return (
            "validate",
            "All required validation evidence is green — ready to move into documentation review and Approval Gate 2.",
            f"Use deliver to run the documentation review and prepare Gate 2 for {task_id}",
        )
    return (
        "develop",
        "Implementing the approved spec on the task branch and collecting required validation evidence.",
        f"Use develop-and-validate to continue implementing {task_id}",
    )


def build_task(task_dir: Path, name: str, required: List[str], optional: List[str],
               max_attempts: int, now: datetime) -> Dict[str, Any]:
    """Summarize one task directory."""
    ctx = read_doc(task_dir / "context.md")
    spec = read_doc(task_dir / "spec.md")
    prog = read_doc(task_dir / "progress.md")
    flags: List[Dict[str, str]] = []
    for label, doc in (("context.md", ctx), ("spec.md", spec), ("progress.md", prog)):
        if doc["error"]:
            flags.append({"severity": "warn", "text": "Could not read %s (%s)" % (label, doc["error"])})
    ctx_fm, spec_fm, prog_fm = ctx["fm"], spec["fm"], prog["fm"]

    attempts = prog_fm.get("fix_attempts", 0)
    attempts = attempts if isinstance(attempts, int) and not isinstance(attempts, bool) else 0
    evidence = prog_fm.get("evidence") if isinstance(prog_fm.get("evidence"), dict) else {}
    optional_evidence = prog_fm.get("optional_evidence") if isinstance(prog_fm.get("optional_evidence"), dict) else {}
    required_view = [{"name": item, "ok": evidence.get(item) is True} for item in required]
    visual_change = prog_fm.get("visual_change") is True or spec_fm.get("visual_change") is True
    if visual_change:
        vis = prog_fm.get("visual_evidence") if isinstance(prog_fm.get("visual_evidence"), dict) else {}
        vis_ok = vis.get("captured") is True and bool(vis.get("after_files"))
        required_view.append({"name": "visual_evidence", "ok": vis_ok})
    missing = [item["name"] for item in required_view if not item["ok"]]
    optional_view = [
        {"name": item, "ok": bool(optional_evidence.get(item)) and optional_evidence.get(item) is not False}
        for item in optional
    ]

    gate1_spec = spec_fm.get("approval_gate_1")
    gate1_prog = prog_fm.get("approval_gate_1")
    gate1_approved = "APPROVED" in (gate1_spec, gate1_prog)
    gate2_approved = prog_fm.get("approval_gate_2") == "APPROVED"
    phase = str(prog_fm.get("current_phase") or "")
    task_stage = str(spec_fm.get("task_stage") or "")
    bypassed = prog_fm.get("fix_loop_bypassed") is True
    facts = {
        "phase": phase,
        "task_stage": task_stage,
        "readiness": str(ctx_fm.get("readiness") or ""),
        "has_context": ctx["exists"] and not ctx["error"],
        "has_spec": spec["exists"] and not spec["error"],
        "gate1_approved": gate1_approved,
        "gate2_approved": gate2_approved,
        "fix_attempts": attempts,
        "max_attempts": max_attempts,
        "fix_loop_bypassed": bypassed,
        "testing_required": prog_fm.get("user_testing_required") is True,
        "testing_status": str(prog_fm.get("user_testing_status") or ""),
    }
    state = derive_stage(facts)

    ac_context = acceptance_from_context(ctx["body"])
    ac_table = acceptance_from_progress(prog["body"])
    audit = audit_rows(prog["body"])
    branch = str(prog_fm.get("branch") or spec_fm.get("branch_name") or "")

    pr_url = safe_url(prog_fm.get("pr_url"))
    if not pr_url:
        match = PR_URL.search(prog["body"])
        pr_url = safe_url(match.group(0)) if match else ""

    # Consistency and staleness flags.
    if gate1_spec == "APPROVED" and gate1_prog not in (None, "APPROVED"):
        flags.append({"severity": "warn", "text": "spec.md says Gate 1 is approved but progress.md does not"})
    if gate1_prog == "APPROVED" and gate1_spec not in (None, "APPROVED"):
        flags.append({"severity": "warn", "text": "progress.md says Gate 1 is approved but spec.md does not"})
    if gate2_approved and not gate1_approved:
        flags.append({"severity": "warn", "text": "Gate 2 is approved but Gate 1 is not"})
    if gate1_approved and phase in ("develop-and-validate", "deliver") and not branch:
        flags.append({"severity": "warn", "text": "Gate 1 approved but no branch is recorded"})
    if phase == "deliver" and missing:
        flags.append({"severity": "warn", "text": "In deliver phase but required evidence is missing: " + ", ".join(missing)})
    if state["status"] != "done" and state["status"] != "not_started":
        mtimes = [doc["mtime"] for doc in (ctx, spec, prog) if doc["mtime"]]
        if mtimes:
            idle = (now - max(mtimes)).total_seconds() / 86400
            if idle >= STALE_DAYS:
                text = ("ON HOLD for %d days" if state["status"] == "on_hold" else "No file activity for %d days") % int(idle)
                flags.append({"severity": "warn", "text": text})

    mtimes = [doc["mtime"] for doc in (ctx, spec, prog) if doc["mtime"]]
    last_activity = max(mtimes).isoformat() if mtimes else ""
    spec_questions = [
        str(q).strip() for q in (spec_fm.get("blocking_questions") or [])
        if isinstance(q, str) and str(q).strip()
    ] if isinstance(spec_fm.get("blocking_questions"), list) else []
    questions = (spec_questions or open_questions(ctx["body"])) if state["status"] == "on_hold" else []
    road_node, next_action, suggested_prompt = derive_road_and_guidance(
        name, facts, state, missing
    )

    return {
        "id": name,
        "title": ctx_fm.get("title") or spec_fm.get("title") or "",
        "repo": str(prog_fm.get("repo") or ctx_fm.get("repo") or spec_fm.get("repo") or ""),
        "branch": branch,
        "base_branch": str(spec_fm.get("base_branch") or ""),
        "worktree_path": str(prog_fm.get("worktree_path") or spec_fm.get("worktree_path") or ""),
        "tracker_status": str(spec_fm.get("tracker_status") or ""),
        "tagged_owner": str(spec_fm.get("tagged_owner") or ""),
        "task_stage": task_stage,
        "tracker_url": safe_url(ctx_fm.get("tracker_url")),
        "pr_url": pr_url,
        "head_commit_sha": str(prog_fm.get("head_commit_sha") or ""),
        "phase": phase,
        "readiness": facts["readiness"],
        "stage": state["stage"],
        "stage_index": STAGE_INDEX[state["stage"]],
        "road_node": road_node,
        "status": state["status"],
        "status_label": state["label"],
        "waiting_on": state["waiting_on"],
        "attention_kind": state["kind"],
        "next_action": next_action,
        "suggested_prompt": suggested_prompt,
        "gate1": {"approved": gate1_approved, "by": str(spec_fm.get("approved_by") or ""),
                  "at": str(spec_fm.get("approved_at") or "")},
        "gate2": {"approved": gate2_approved, "by": str(prog_fm.get("gate_2_approved_by") or ""),
                  "at": str(prog_fm.get("gate_2_approved_at") or "")},
        "user_testing": {"required": facts["testing_required"], "status": facts["testing_status"]},
        "fix_loop": {"attempts": attempts, "max": max_attempts,
                     "bypassed": bypassed,
                     "total": prog_fm.get("total_fix_attempts") if isinstance(prog_fm.get("total_fix_attempts"), int) else attempts,
                     "log_rows": fix_log_rows(prog["body"]),
                     "entries": fix_log_entries(prog["body"])},
        "evidence": {"required": required_view, "optional": optional_view, "missing": missing},
        "acceptance": {"context": ac_context, "evidence_table": ac_table},
        "remaining": remaining_steps(state["stage"], state["status"], missing, ac_context),
        "questions": questions,
        "audit": audit,
        "timeline": build_timeline(ctx_fm, spec_fm, prog_fm, audit, now),
        "flags": flags,
        "last_activity": last_activity,
    }


# --------------------------------------------------------------------------- other panels


def git_query(repo: Path, *args: str) -> Optional[str]:
    """Run a read-only Git query that never takes index locks."""
    env = {**os.environ, "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    try:
        result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                                timeout=5, env=env, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout if result.returncode == 0 else None


def parse_worktree_list(porcelain: str, main_repo: Path) -> List[Dict[str, Any]]:
    """Parse `git worktree list --porcelain` into structured worktree nodes."""
    blocks: List[Dict[str, str]] = []
    current: Dict[str, str] = {}
    for raw_line in porcelain.splitlines():
        line = raw_line.strip()
        if not line:
            if current:
                blocks.append(current)
                current = {}
            continue
        key, _, val = line.partition(" ")
        current[key] = val.strip()
    if current:
        blocks.append(current)

    details: List[Dict[str, Any]] = []
    try:
        resolved_main = main_repo.resolve()
    except OSError:
        resolved_main = main_repo
    for index, block in enumerate(blocks[:MAX_ITEMS]):
        wt_raw = block.get("worktree", "")
        if not wt_raw:
            continue
        try:
            is_main = Path(wt_raw).resolve() == resolved_main
        except OSError:
            is_main = index == 0
        ref = block.get("branch", "")
        branch = ref[len("refs/heads/"):] if ref.startswith("refs/heads/") else (
            "detached" if "detached" in block else ref
        )
        head = (block.get("HEAD") or "")[:10]
        details.append({
            "path": wt_raw,
            "name": Path(wt_raw).name or wt_raw,
            "branch": branch,
            "head": head,
            "is_main": is_main,
        })
    return details


def collect_repos(workspace: Path, repos_cfg: Dict[str, Any], tasks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Summarize registered repositories (branch, cleanliness, worktrees, tasks, active status)."""
    entries = repos_cfg.get("repos") if isinstance(repos_cfg.get("repos"), list) else []
    views = []
    for entry in entries[:MAX_ITEMS]:
        if not isinstance(entry, dict) or not isinstance(entry.get("name"), str):
            continue
        name = entry["name"]
        rel = str(entry.get("path") or "")
        repo_tasks = [t for t in tasks if t["repo"] == name]
        working_tasks = [
            t["id"] for t in repo_tasks
            if t["status"] in ("in_progress", "waiting_you", "blocked")
        ]
        on_hold_tasks = [t["id"] for t in repo_tasks if t["status"] == "on_hold"]
        latest_task_time = max((t["last_activity"] for t in repo_tasks if t["last_activity"]), default="")
        view: Dict[str, Any] = {
            "name": name,
            "path": rel,
            "resolved_path": "",
            "default_branch": str(entry.get("default_branch") or ""),
            "exists": False,
            "branch": "",
            "on_default_branch": False,
            "dirty_files": 0,
            "worktrees": 0,
            "worktree_details": [],
            "tasks": [t["id"] for t in repo_tasks],
            "active_tasks": working_tasks,
            "on_hold_tasks": on_hold_tasks,
            "prs": [{"task": t["id"], "url": t["pr_url"]} for t in repo_tasks if t["pr_url"]],
            "is_active": False,
            "active_reasons": [],
            "last_activity": latest_task_time,
        }
        try:
            path = (workspace / rel).resolve()
            view["resolved_path"] = str(path) if rel else ""
            if rel and path.is_dir() and git_query(path, "rev-parse", "--git-dir") is not None:
                view["exists"] = True
                branch = (git_query(path, "rev-parse", "--abbrev-ref", "HEAD") or "").strip()
                view["branch"] = branch
                view["on_default_branch"] = bool(branch) and branch == view["default_branch"]
                view["dirty_files"] = len([l for l in (git_query(path, "status", "--porcelain") or "").splitlines() if l.strip()])
                listing = git_query(path, "worktree", "list", "--porcelain") or ""
                wt_details = parse_worktree_list(listing, path)
                view["worktree_details"] = wt_details
                view["worktrees"] = max(0, len(wt_details) - 1)
        except OSError:
            pass

        reasons: List[str] = []
        if view["exists"] and view["branch"] and not view["on_default_branch"]:
            reasons.append("checked out on " + view["branch"])
        if view["dirty_files"] > 0:
            reasons.append(f"{view['dirty_files']} uncommitted file(s)")
        if view["worktrees"] > 0:
            reasons.append(f"{view['worktrees']} linked task worktree(s)")
        if working_tasks:
            reasons.append(f"{len(working_tasks)} active task(s): " + ", ".join(working_tasks[:4]))
        view["active_reasons"] = reasons
        view["is_active"] = bool(reasons)
        views.append(view)
    return views


def normalize_docs_sources(docs_cfg: Any) -> List[Dict[str, str]]:
    """Extract configured documentation sources from docs.sources."""
    if not isinstance(docs_cfg, dict):
        return []
    sources = docs_cfg.get("sources")
    if not isinstance(sources, list):
        return []
    result: List[Dict[str, str]] = []
    for item in sources[:20]:
        if isinstance(item, dict) and item.get("type") and item.get("type") != "none":
            result.append({
                "type": str(item.get("type") or ""),
                "space_key": str(item.get("space_key") or ""),
            })
    return result


def read_json_file(path: Path) -> Optional[Dict[str, Any]]:
    """Read a small JSON mapping, returning None when absent or invalid."""
    try:
        data = json.loads(read_limited(path))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def collect_setup(workspace: Path) -> Dict[str, Any]:
    """Summarize setup progress, MCP configs (server names only), and Git hooks."""
    info: Dict[str, Any] = {"prepared": False, "status": "not prepared", "completed_steps": 0,
                            "next_question": "", "next_question_title": "", "pending_mcps": [],
                            "layout": "", "runtimes": [], "mcp_configs": [], "hooks": []}
    try:
        managed = read_json_file(safe_path(workspace, Path(".adf") / "managed-files.json"))
        state = read_json_file(safe_path(workspace, Path(".adf") / "setup-state.json"))
    except ValueError:
        managed = state = None
    if managed:
        info["prepared"] = True
        info["status"] = "prepared (setup progress not recorded)"
        info["layout"] = str(managed.get("layout") or "")
        hooks = managed.get("hooks") if isinstance(managed.get("hooks"), dict) else {}
        for hook_path in sorted(hooks)[:MAX_ITEMS]:
            path = Path(hook_path)
            installed = False
            try:
                if path.is_file() and not is_link(path):
                    installed = HOOK_MARKER in path.read_text(encoding="utf-8", errors="replace")[:4096]
            except OSError:
                pass
            repo = path.parents[2].name if len(path.parents) > 2 else ""
            info["hooks"].append({"repo": repo, "hook": path.name, "installed": installed})
    if state:
        steps = state.get("completed_steps") if isinstance(state.get("completed_steps"), list) else []
        data = state.get("data") if isinstance(state.get("data"), dict) else {}
        info["status"] = str(state.get("status") or "unknown")
        info["completed_steps"] = len(steps)
        info["next_question"] = str(state.get("next_question") or "")
        info["next_question_title"] = str(state.get("next_question_title") or "")
        pending = state.get("pending_mcps") if isinstance(state.get("pending_mcps"), list) else []
        info["pending_mcps"] = [str(item) for item in pending[:20]]
        info["layout"] = str(data.get("layout") or info["layout"])
        runtimes = data.get("runtimes") if isinstance(data.get("runtimes"), list) else []
        info["runtimes"] = [str(item) for item in runtimes[:5]]
    for rel, key in ((".mcp.json", "mcpServers"), (".vscode/mcp.json", "servers")):
        try:
            path = safe_path(workspace, Path(rel))
        except ValueError:
            continue
        if not path.exists():
            continue
        data = read_json_file(path)
        servers = data.get(key) if isinstance(data, dict) and isinstance(data.get(key), dict) else None
        info["mcp_configs"].append({"file": rel, "valid": servers is not None,
                                    "servers": sorted(str(name) for name in (servers or {}))[:20]})
    return info


def load_config(workspace: Path, name: str, warnings: List[str]) -> Dict[str, Any]:
    """Load a config mapping; problems become warnings instead of errors."""
    try:
        path = safe_path(workspace, Path("config") / name)
        if not path.exists():
            return {}
        data = yaml.safe_load(read_limited(path))
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ValueError("expected a mapping")
        return data
    except (OSError, ValueError, yaml.YAMLError) as exc:
        warnings.append("config/%s is unreadable (%s)" % (name, type(exc).__name__))
        return {}


def string_list(value: Any) -> List[str]:
    """Return the non-empty strings of a list value."""
    return [item for item in value if isinstance(item, str) and item.strip()] if isinstance(value, list) else []


def collect(workspace: Path, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Collect the complete, redacted dashboard state for a workspace."""
    workspace = Path(workspace)
    now = now or datetime.now(timezone.utc)
    warnings: List[str] = []
    providers = load_config(workspace, "providers.yaml", warnings)
    repos_cfg = load_config(workspace, "repos.yaml", warnings)
    execution = load_config(workspace, "execution.yaml", warnings)
    evidence_cfg = load_config(workspace, "evidence.yaml", warnings)

    loop = execution.get("fix_loop") if isinstance(execution.get("fix_loop"), dict) else {}
    max_attempts = loop.get("max_attempts")
    max_attempts = max_attempts if isinstance(max_attempts, int) and not isinstance(max_attempts, bool) and max_attempts > 0 else 5
    context_cfg = execution.get("context") if isinstance(execution.get("context"), dict) else {}
    context_dir = context_cfg.get("directory")
    if not (isinstance(context_dir, str) and context_dir.strip()
            and not Path(context_dir).is_absolute() and ".." not in Path(context_dir).parts):
        context_dir = ".adf/context"
    required = string_list(evidence_cfg.get("required"))
    optional = string_list(evidence_cfg.get("optional"))

    tasks: List[Dict[str, Any]] = []
    try:
        tasks_root = safe_path(workspace, Path(context_dir) / "tasks")
        entries = sorted(tasks_root.iterdir(), key=lambda p: p.name) if tasks_root.is_dir() else []
    except (OSError, ValueError):
        entries = []
    for entry in entries:
        if len(tasks) >= MAX_TASKS:
            warnings.append("Only the first %d tasks are shown" % MAX_TASKS)
            break
        if TASK_ID.fullmatch(entry.name) and not is_link(entry) and entry.is_dir():
            tasks.append(build_task(entry, entry.name, required, optional, max_attempts, now))

    attention = []
    for task in tasks:
        if task["status"] in ("waiting_you", "blocked", "on_hold"):
            attention.append({
                "task_id": task["id"],
                "title": task["title"],
                "repo": task["repo"],
                "branch": task["branch"],
                "kind": task["attention_kind"],
                "waiting_on": task["waiting_on"],
                "reason": task["status_label"],
                "next_action": task["next_action"],
                "suggested_prompt": task["suggested_prompt"],
                "questions": task["questions"],
            })
    counts = {key: 0 for key in ("total", "done", "in_progress", "waiting_you", "blocked", "on_hold", "not_started")}
    for task in tasks:
        counts["total"] += 1
        counts[task["status"]] += 1

    flags = [{"task_id": t["id"], **flag} for t in tasks for flag in t["flags"]]
    issue = providers.get("issue_tracker") if isinstance(providers.get("issue_tracker"), dict) else {}
    git_cfg = providers.get("git") if isinstance(providers.get("git"), dict) else {}
    docs_sources = normalize_docs_sources(providers.get("docs"))
    git_exec = execution.get("git") if isinstance(execution.get("git"), dict) else {}
    specs_exec = execution.get("specs") if isinstance(execution.get("specs"), dict) else {}
    approvals_exec = execution.get("approvals") if isinstance(execution.get("approvals"), dict) else {}

    repos_view = collect_repos(workspace, repos_cfg, tasks)
    setup_view = collect_setup(workspace)
    if not setup_view["layout"] and isinstance(repos_cfg.get("layout"), str):
        setup_view["layout"] = repos_cfg["layout"]

    active_repos = [
        r["name"] for r in sorted(
            (r for r in repos_view if r["is_active"]),
            key=lambda r: (
                r["dirty_files"] > 0,
                bool(r["branch"]) and not r["on_default_branch"],
                r["worktrees"] > 0,
                len(r["active_tasks"]),
                r["last_activity"],
            ),
            reverse=True,
        )
    ]

    try:
        resolved_ws = str(workspace.resolve())
    except OSError:
        resolved_ws = str(workspace.absolute())

    try:
        active_session = read_json_file(safe_path(workspace, Path(context_dir) / "active-task.json")) or {}
    except ValueError:
        active_session = {}

    state = {
        "generated_at": now.isoformat(),
        "read_only": True,
        "workspace_name": workspace.name or Path(resolved_ws).name,
        "workspace_path": resolved_ws,
        "stale_after_days": STALE_DAYS,
        "active_session": {
            "active_task": str(active_session.get("active_task") or ""),
            "parked_tasks": string_list(active_session.get("parked_tasks")),
            "parallel_tasks": string_list(active_session.get("parallel_tasks")),
        },
        "tools": {
            "issue_tracker": str(issue.get("type") or ""),
            "project_key": str(issue.get("project_key") or ""),
            "git_host": str(git_cfg.get("type") or ""),
            "git_org": str(git_cfg.get("org") or ""),
            "pr_draft_default": git_cfg.get("pr_draft_default") is True,
            "docs_sources": docs_sources,
        },
        "limits": {
            "fix_loop_max_attempts": max_attempts,
            "gate1_required": approvals_exec.get("plan_before_code", True) is not False,
            "gate2_required": approvals_exec.get("before_pr", True) is not False,
            "protect_default_branch": git_exec.get("protect_default_branch", True) is not False,
            "use_worktrees": git_exec.get("use_worktrees") is True,
            "post_pr_spec_comment": specs_exec.get("post_pr_comment", True) is not False,
            "local_retention_days": (
                specs_exec.get("local_retention_days")
                if isinstance(specs_exec.get("local_retention_days"), int)
                and not isinstance(specs_exec.get("local_retention_days"), bool)
                else 180
            ),
        },
        "summary": counts,
        "active_repos": active_repos,
        "attention": attention,
        "tasks": tasks,
        "repos": repos_view,
        "setup": setup_view,
        "flags": flags,
        "warnings": warnings,
    }
    return jsonable(state)
