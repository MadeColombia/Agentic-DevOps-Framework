#!/usr/bin/env python3
"""Track, inspect, and reset strict Q1-Q15 setup progress without writing to unapproved workspaces.

Before workspace preparation is applied, progress is stored in a user-local temporary draft
keyed by workspace path so cancelling Stage A leaves the target directory completely untouched.
Once workspace preparation is applied (`.adf/managed-files.json` exists), progress is promoted
into `<workspace>/.adf/setup-state.json`.
"""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import stat
import sys
import tempfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple


QUESTION_MAP: Tuple[Tuple[str, str, str], ...] = (
    ("target_selected", "Q1", "Confirm target workspace folder & check existing setup"),
    ("layout_selected", "Q2", "Choose workspace layout"),
    ("runtimes_selected", "Q3", "Select AI coding runtime(s)"),
    ("hooks_selected", "Q4", "Optional Git safety hooks"),
    ("python_checked", "Q5", "Python 3.10+ prerequisite check"),
    ("workspace_prepared", "Q6", "Review dry-run preview & apply workspace preparation"),
    ("tracker_selected", "Q7", "Choose issue tracker platform"),
    ("git_host_selected", "Q8", "Choose Git host & draft PR default"),
    ("docs_sources_selected", "Q9", "Choose documentation source(s) & repo-docs folder"),
    ("org_policy_confirmed", "Q10", "Confirm company / client external service permission"),
    ("repos_configured", "Q11", "Register repositories & confirm detected commands"),
    ("mcp_configured", "Q12", "Write deduplicated MCP config & sign in to all needed MCPs"),
    ("project_selected", "Q13", "Select issue tracker project & auto-fetch workflow statuses"),
    ("docs_space_selected", "Q14", "Select Confluence space / Azure Wiki from connected MCP"),
    ("policies_configured", "Q15", "Confirm execution & approval gate policies"),
    ("framework_ready", "Q16", "Confirm validation evidence & verify final readiness"),
)

STEPS: Tuple[str, ...] = tuple(step for step, _, _ in QUESTION_MAP)
STEP_TO_QUESTION: Dict[str, Tuple[str, str]] = {step: (qnum, title) for step, qnum, title in QUESTION_MAP}
LEGACY_STEP_ALIASES: Dict[str, str] = {
    "providers_configured": "docs_space_selected",
    "evidence_configured": "framework_ready",
}

SECRET_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"ghp_[A-Za-z0-9]+",
        r"github_pat_[A-Za-z0-9_]+",
        r"ATATT[A-Za-z0-9_\-=]+",
        r"sk-[A-Za-z0-9]{16,}",
        r"Bearer\s+[A-Za-z0-9._\-]{10,}",
    )
)


def is_link(path: Path) -> bool:
    """Reject symbolic links and Windows junctions in framework-managed paths."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(
        attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    )


def draft_root() -> Path:
    """Return the directory holding pre-apply setup drafts."""
    override = os.environ.get("ADF_SETUP_DRAFT_DIR")
    if override:
        return Path(override)
    uid = getattr(os, "getuid", lambda: "user")()
    return Path(tempfile.gettempdir()) / f"adf-setup-drafts-{uid}"


def draft_path(workspace: Path) -> Path:
    """Return the deterministic draft file path for a target workspace."""
    normalized = os.path.normcase(os.path.abspath(str(workspace)))
    key = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:32]
    return draft_root() / f"{key}.json"


def workspace_state_path(workspace: Path) -> Path:
    """Return `<workspace>/.adf/setup-state.json`, rejecting symlinked parents."""
    if is_link(workspace):
        raise ValueError(f"workspace root is a link: {workspace}")
    adf_dir = workspace / ".adf"
    if is_link(adf_dir):
        raise ValueError(f"refusing linked .adf directory: {adf_dir}")
    state_file = adf_dir / "setup-state.json"
    if is_link(state_file):
        raise ValueError(f"refusing linked setup-state.json: {state_file}")
    return state_file


def reject_secrets(payload: str) -> None:
    """Refuse to persist literal credentials or tokens in setup state."""
    if any(pattern.search(payload) for pattern in SECRET_PATTERNS):
        raise ValueError("refusing to store potential credentials or tokens in setup state")


def normalize_step_name(step: str) -> str:
    """Resolve legacy step aliases to canonical Q1-Q15 step names."""
    resolved = LEGACY_STEP_ALIASES.get(step, step)
    if resolved not in STEPS:
        raise ValueError(f"unknown setup step: {step}")
    return resolved


def pending_mcp_list(data: dict) -> List[str]:
    """Extract any disconnected/skipped MCP names recorded in state data."""
    raw = data.get("pending_mcps", [])
    if not isinstance(raw, list):
        return []
    return [str(item) for item in raw if isinstance(item, str) and item.strip()]


def next_remaining_step(completed: List[str], data: Optional[dict] = None) -> Optional[str]:
    """Return the earliest step not yet completed (or `mcp_configured` if pending_mcps remain)."""
    done = set(completed)
    for step in STEPS:
        if step not in done:
            return step
    if data and pending_mcp_list(data):
        return "mcp_configured"
    return None


def question_metadata(step: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """Return (`Q#`, `title`) for a step name, or `(None, None)` when complete."""
    if step is None or step not in STEP_TO_QUESTION:
        return None, None
    return STEP_TO_QUESTION[step]


def write_json_atomic(path: Path, payload: dict, private: bool = False) -> None:
    """Atomically write validated state JSON without leaving partial files."""
    serialized = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    reject_secrets(serialized)
    path.parent.mkdir(parents=True, exist_ok=True)
    if private and os.name != "nt":
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
    fd, tmp_name = tempfile.mkstemp(prefix=".adf-state-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(serialized)
        if private and os.name != "nt":
            os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def load_json_file(path: Path) -> Optional[dict]:
    """Load a state JSON mapping if it exists, rejecting links or malformed structures."""
    if not path.exists():
        return None
    if is_link(path) or not path.is_file():
        raise ValueError(f"setup state path is not a regular file: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"setup state must be a JSON object: {path}")
    return data


def infer_existing_workspace_state(workspace: Path) -> Optional[dict]:
    """Infer setup progress when `.adf/managed-files.json` exists without `setup-state.json`."""
    managed_path = workspace / ".adf" / "managed-files.json"
    if is_link(managed_path) or not managed_path.is_file():
        return None
    managed = json.loads(managed_path.read_text(encoding="utf-8"))
    layout = managed.get("layout") if isinstance(managed, dict) else None
    files = managed.get("files", {}) if isinstance(managed, dict) else {}
    runtimes = []
    if "CLAUDE.md" in files or any(k.startswith(".claude/skills/") for k in files):
        runtimes.append("claude-code")
    if ".github/copilot-instructions.md" in files:
        runtimes.append("github-copilot")
    if not runtimes and (workspace / ".agents" / "skills" / "setup" / "SKILL.md").is_file():
        runtimes.append("github-copilot")

    completed = [
        "target_selected",
        "layout_selected",
        "runtimes_selected",
        "hooks_selected",
        "python_checked",
        "workspace_prepared",
    ]
    repos_file = workspace / "config" / "repos.yaml"
    has_repos = False
    if repos_file.is_file():
        text = repos_file.read_text(encoding="utf-8", errors="replace")
        if re.search(r"^\s*-\s*name:\s*\S+", text, re.M):
            has_repos = True
            completed.append("repos_configured")
    has_mcp = (workspace / ".mcp.json").is_file() or (workspace / ".vscode" / "mcp.json").is_file()
    if has_mcp:
        completed.append("mcp_configured")
    providers_file = workspace / "config" / "providers.yaml"
    has_providers = False
    if providers_file.is_file():
        text = providers_file.read_text(encoding="utf-8", errors="replace")
        if re.search(r'^\s*type:\s*"?(?:jira|azure-boards|github-issues|github|azure-devops)"?\s*(?:#.*)?$', text, re.M):
            has_providers = True
            completed.extend(["tracker_selected", "git_host_selected", "docs_sources_selected", "org_policy_confirmed", "project_selected", "docs_space_selected"])

    is_complete = has_providers and has_repos
    ordered = list(STEPS) if is_complete else [step for step in STEPS if step in set(completed)]
    nxt = None if is_complete else next_remaining_step(ordered)
    qnum, qtitle = question_metadata(nxt)
    return {
        "version": 1,
        "workspace": os.path.abspath(str(workspace)),
        "status": "complete" if is_complete else "incomplete",
        "storage": "inferred",
        "completed_steps": ordered,
        "next_step": nxt,
        "next_question": qnum,
        "next_question_title": qtitle,
        "pending_mcps": [],
        "data": {
            "layout": layout,
            "runtimes": runtimes,
            "hook_repos": sorted({str(Path(p).parents[2]) for p in managed.get("hooks", {})}) if isinstance(managed, dict) else [],
        },
        "updated_at": None,
    }


def inspect_state(workspace: Path) -> dict:
    """Return current setup status (`fresh`, `incomplete`, or `complete`) and exact next Q#."""
    ws_abs = os.path.abspath(str(workspace))
    if not workspace.exists() or not workspace.is_dir():
        raise ValueError(f"workspace does not exist or is not a directory: {workspace}")

    ws_file = workspace_state_path(workspace)
    draft_file = draft_path(workspace)

    saved = load_json_file(ws_file)
    storage = "workspace"
    if saved is None:
        saved = load_json_file(draft_file)
        storage = "draft"

    if saved is not None:
        raw_steps = saved.get("completed_steps", [])
        if not isinstance(raw_steps, list):
            raise ValueError("saved setup state completed_steps must be a list")
        normalized_steps = [normalize_step_name(s) for s in raw_steps]
        completed = [step for step in STEPS if step in set(normalized_steps)]
        data = saved.get("data", {})
        if not isinstance(data, dict):
            raise ValueError("saved setup state data must be an object")
        pending = pending_mcp_list(data)
        status = saved.get("status", "incomplete")
        if status not in ("incomplete", "complete"):
            raise ValueError("saved setup state has invalid status")
        if pending:
            status = "incomplete"
        nxt = None if status == "complete" else next_remaining_step(completed, data)
        qnum, qtitle = question_metadata(nxt)
        return {
            "version": 1,
            "workspace": ws_abs,
            "status": status,
            "storage": storage,
            "completed_steps": completed,
            "next_step": nxt,
            "next_question": qnum,
            "next_question_title": qtitle,
            "pending_mcps": pending,
            "data": data,
            "updated_at": saved.get("updated_at"),
        }

    inferred = infer_existing_workspace_state(workspace)
    if inferred is not None:
        return inferred

    qnum, qtitle = question_metadata(STEPS[0])
    return {
        "version": 1,
        "workspace": ws_abs,
        "status": "fresh",
        "storage": "none",
        "completed_steps": [],
        "next_step": STEPS[0],
        "next_question": qnum,
        "next_question_title": qtitle,
        "pending_mcps": [],
        "data": {},
        "updated_at": None,
    }


def save_step(workspace: Path, step: str, extra_data: Optional[dict] = None,
              explicit_status: Optional[str] = None) -> dict:
    """Save progress for one Q1-Q15 setup step, blocking `complete` if `pending_mcps` remain."""
    canonical_step = normalize_step_name(step)
    current = inspect_state(workspace)
    completed_set = set(current["completed_steps"])
    completed_set.add(canonical_step)
    completed = [candidate for candidate in STEPS if candidate in completed_set]

    merged_data = dict(current["data"])
    if extra_data:
        merged_data.update(extra_data)

    pending = pending_mcp_list(merged_data)
    if pending:
        status = "incomplete"
    else:
        status = explicit_status or ("complete" if canonical_step == "framework_ready" else "incomplete")

    if status == "complete":
        completed = list(STEPS)

    nxt = None if status == "complete" else next_remaining_step(completed, merged_data)
    qnum, qtitle = question_metadata(nxt)

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    managed_exists = (workspace / ".adf" / "managed-files.json").is_file()
    use_workspace_file = managed_exists or canonical_step in STEPS[STEPS.index("workspace_prepared"):]

    payload = {
        "version": 1,
        "workspace": os.path.abspath(str(workspace)),
        "status": status,
        "completed_steps": completed,
        "next_step": nxt,
        "next_question": qnum,
        "next_question_title": qtitle,
        "pending_mcps": pending,
        "data": merged_data,
        "updated_at": now,
    }

    draft_file = draft_path(workspace)
    if use_workspace_file:
        ws_file = workspace_state_path(workspace)
        write_json_atomic(ws_file, payload, private=False)
        if draft_file.is_file() and not is_link(draft_file):
            draft_file.unlink()
        storage = "workspace"
    else:
        write_json_atomic(draft_file, payload, private=True)
        storage = "draft"

    return {**payload, "storage": storage}


def reset_state(workspace: Path) -> dict:
    """Remove saved setup progress (both pre-apply draft and `.adf/setup-state.json`)."""
    removed = []
    draft_file = draft_path(workspace)
    if draft_file.exists():
        if is_link(draft_file):
            raise ValueError(f"refusing linked draft file: {draft_file}")
        draft_file.unlink()
        removed.append(str(draft_file))

    if workspace.exists() and workspace.is_dir():
        ws_file = workspace_state_path(workspace)
        if ws_file.exists():
            ws_file.unlink()
            removed.append(str(ws_file))

    return {
        "status": "reset",
        "workspace": os.path.abspath(str(workspace)),
        "removed": removed,
    }


def main() -> int:
    """CLI entrypoint for `inspect`, `save`, and `reset`."""
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="inspect saved setup state for a workspace")
    inspect_parser.add_argument("--workspace", type=Path, required=True)

    save_parser = subparsers.add_parser("save", help="record a completed setup step")
    save_parser.add_argument("--workspace", type=Path, required=True)
    save_parser.add_argument("--step", choices=(*STEPS, *LEGACY_STEP_ALIASES.keys()), required=True)
    save_parser.add_argument("--status", choices=("incomplete", "complete"))
    save_parser.add_argument("--data", help="optional JSON object with step answers/metadata")

    reset_parser = subparsers.add_parser("reset", help="clear saved setup progress for a workspace")
    reset_parser.add_argument("--workspace", type=Path, required=True)

    args = parser.parse_args()
    try:
        workspace = args.workspace.absolute()
        if args.command == "inspect":
            result = inspect_state(workspace)
        elif args.command == "save":
            extra = None
            if args.data:
                extra = json.loads(args.data)
                if not isinstance(extra, dict):
                    raise ValueError("--data must decode to a JSON object")
            result = save_step(workspace, args.step, extra_data=extra, explicit_status=args.status)
        else:
            result = reset_state(workspace)
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"SETUP STATE ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
