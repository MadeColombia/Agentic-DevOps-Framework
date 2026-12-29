#!/usr/bin/env python3
"""Attach visual evidence directly to Pull Requests (zero Git commits) and render PR visual Markdown.

- Azure DevOps: uploads .adf/context/tasks/<id>/evidence/* directly to the PR record via the official
  Pull Request Attachments REST API (`POST .../_apis/git/repositories/{repo}/pullRequests/{prId}/attachments/{fileName}?api-version=7.1`)
  using `az account get-access-token` or `AZURE_DEVOPS_EXT_PAT` / `SYSTEM_ACCESSTOKEN` in memory (never stored in config/context).
- GitHub: records `https://github.com/user-attachments/assets/...` URLs obtained via browser-tool upload on the PR page,
  or produces a clear manual drag-and-drop notice + remote-safe PR placeholder table when no browser tool is available.
"""

import argparse
import base64
import json
import os
import re
import stat
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from yaml_config import load_mapping  # noqa: E402


ADO_RESOURCE_ID = "499b84ac-1321-427f-aa17-267ca6975798"
ADO_DEV_REMOTE = re.compile(
    r"(?:https?://(?:[^/@]+@)?dev\.azure\.com/|git@ssh\.dev\.azure\.com:v3/)"
    r"(?P<org>[A-Za-z0-9_.-]+)/(?P<project>[A-Za-z0-9_.%20-]+)/(?:_git/)?(?P<repo>[A-Za-z0-9_.%20-]+?)(?:\.git)?/?$"
)
ADO_VSTS_REMOTE = re.compile(
    r"https?://(?:[^/@]+@)?(?P<org>[A-Za-z0-9_.-]+)\.visualstudio\.com/"
    r"(?:DefaultCollection/)?(?P<project>[A-Za-z0-9_.%20-]+)/_git/(?P<repo>[A-Za-z0-9_.%20-]+?)(?:\.git)?/?$"
)
INLINE_IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif")
VIDEO_EXTS = (".mp4", ".webm", ".mov")
SAFE_HTTP_URL = re.compile(r"\Ahttps?://[^\s<>\"']+\Z")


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


def write_frontmatter_doc(path: Path, fm: Dict[str, Any], body: str) -> None:
    """Write updated YAML frontmatter while keeping Markdown body untouched."""
    dumped = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True).strip()
    trailing = body if body.startswith("\n") else ("\n" + body if body else "\n")
    content = f"---\n{dumped}\n---{trailing}"
    if not content.endswith("\n"):
        content += "\n"
    path.write_text(content, encoding="utf-8")


def resolve_local_context(workspace: Path) -> Path:
    """Resolve the workspace's gitignored .adf/context directory."""
    exec_file = workspace / "config" / "execution.yaml"
    if exec_file.is_file() and not is_link(exec_file):
        exec_cfg = load_mapping(exec_file)
        ctx = exec_cfg.get("context") if isinstance(exec_cfg.get("context"), dict) else {}
        rel = ctx.get("directory")
        if isinstance(rel, str) and rel.strip() and not Path(rel).is_absolute() and ".." not in Path(rel).parts:
            return workspace / rel.strip()
    return workspace / ".adf" / "context"


def validate_safe_task_id(task_id: str) -> str:
    """Reject traversal in task IDs."""
    cleaned = task_id.strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", cleaned):
        raise ValueError(f"invalid task ID: {task_id!r}")
    return cleaned


def resolve_evidence_file(evidence_dir: Path, rel_name: str) -> Path:
    """Resolve one evidence file safely inside evidence_dir."""
    rel = Path(rel_name.strip())
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError(f"unsafe evidence file path: {rel_name!r}")
    current = evidence_dir
    for part in rel.parts:
        current = current / part
        if is_link(current):
            raise ValueError(f"refusing symlinked evidence path: {rel_name!r}")
    if not current.is_file() or current.stat().st_size <= 0:
        raise ValueError(f"evidence file missing or empty: {rel_name!r}")
    return current


def collect_task_visual_state(workspace: Path, task_id: str) -> Dict[str, Any]:
    """Load visual evidence metadata and verify referenced local files."""
    local_ctx = resolve_local_context(workspace)
    task_dir = local_ctx / "tasks" / task_id
    progress_path = task_dir / "progress.md"
    if not progress_path.is_file() or is_link(progress_path):
        raise ValueError(f"progress.md not found for task {task_id}")
    prog_fm, prog_body = split_frontmatter(progress_path.read_text(encoding="utf-8-sig"))

    spec_fm: Dict[str, Any] = {}
    spec_path = task_dir / "spec.md"
    if spec_path.is_file() and not is_link(spec_path):
        spec_fm, _ = split_frontmatter(spec_path.read_text(encoding="utf-8-sig"))

    visual_change = bool(prog_fm.get("visual_change") is True or spec_fm.get("visual_change") is True)
    kind = str(prog_fm.get("visual_change_kind") or spec_fm.get("visual_change_kind") or "existing_ui")
    vis = prog_fm.get("visual_evidence") if isinstance(prog_fm.get("visual_evidence"), dict) else {}

    evidence_cfg_path = workspace / "config" / "evidence.yaml"
    subdir = "evidence"
    if evidence_cfg_path.is_file() and not is_link(evidence_cfg_path):
        ev_cfg = load_mapping(evidence_cfg_path)
        vis_cfg = ev_cfg.get("visual") if isinstance(ev_cfg.get("visual"), dict) else {}
        raw_sub = vis_cfg.get("evidence_subdir")
        if isinstance(raw_sub, str) and raw_sub.strip() and not Path(raw_sub).is_absolute() and ".." not in Path(raw_sub).parts:
            subdir = raw_sub.strip()

    evidence_dir = task_dir / subdir
    before_files = [str(x).strip() for x in (vis.get("before_files") or []) if str(x).strip()]
    after_files = [str(x).strip() for x in (vis.get("after_files") or []) if str(x).strip()]
    motion_files = [str(x).strip() for x in (vis.get("motion_files") or []) if str(x).strip()]

    ordered_unique: List[str] = []
    resolved_map: Dict[str, Path] = {}
    if visual_change:
        if is_link(evidence_dir) or not evidence_dir.is_dir():
            raise ValueError(f"evidence directory not found: {evidence_dir}")
        for name in (*before_files, *after_files, *motion_files):
            path = resolve_evidence_file(evidence_dir, name)
            key = Path(name).as_posix()
            if key not in resolved_map:
                resolved_map[key] = path
                ordered_unique.append(key)

    existing_urls = vis.get("pr_media_urls") if isinstance(vis.get("pr_media_urls"), dict) else {}
    clean_urls = {
        str(k): str(v).strip()
        for k, v in existing_urls.items()
        if isinstance(k, str) and isinstance(v, str) and SAFE_HTTP_URL.match(v.strip())
    }

    return {
        "progress_path": progress_path,
        "prog_fm": prog_fm,
        "prog_body": prog_body,
        "spec_fm": spec_fm,
        "visual_change": visual_change,
        "kind": kind,
        "no_prior_ui": vis.get("no_prior_ui") is True or kind == "new_ui",
        "evidence_dir": evidence_dir,
        "before_files": [Path(x).as_posix() for x in before_files],
        "after_files": [Path(x).as_posix() for x in after_files],
        "motion_files": [Path(x).as_posix() for x in motion_files],
        "ordered_files": ordered_unique,
        "resolved_map": resolved_map,
        "pr_media_urls": clean_urls,
        "pr_attachment_status": str(vis.get("pr_attachment_status") or "PENDING"),
    }


def detect_ado_target(
    workspace: Path, repo_name: str, org_arg: str, project_arg: str, repo_arg: str
) -> Tuple[str, str, str]:
    """Resolve Azure DevOps (org, project, repository) from CLI args, config, and Git origin URL."""
    org = org_arg.strip()
    project = project_arg.strip()
    repo = repo_arg.strip()

    providers_path = workspace / "config" / "providers.yaml"
    if providers_path.is_file() and not is_link(providers_path):
        providers = load_mapping(providers_path)
        git_cfg = providers.get("git") if isinstance(providers.get("git"), dict) else {}
        tracker_cfg = providers.get("issue_tracker") if isinstance(providers.get("issue_tracker"), dict) else {}
        if not org and isinstance(git_cfg.get("org"), str):
            org = git_cfg["org"].strip()
        if not project and isinstance(tracker_cfg.get("project_key"), str):
            project = tracker_cfg["project_key"].strip()

    repos_path = workspace / "config" / "repos.yaml"
    repo_dir: Optional[Path] = None
    if repos_path.is_file() and not is_link(repos_path):
        repos_cfg = load_mapping(repos_path)
        entries = repos_cfg.get("repos") if isinstance(repos_cfg.get("repos"), list) else []
        chosen = None
        for entry in entries:
            if isinstance(entry, dict):
                if repo_name and entry.get("name") == repo_name:
                    chosen = entry
                    break
                if chosen is None:
                    chosen = entry
        if chosen:
            if not repo and isinstance(chosen.get("name"), str):
                repo = chosen["name"].strip()
            rel = str(chosen.get("path") or "").strip()
            if rel:
                candidate = (workspace / rel).resolve()
                if candidate.is_dir():
                    repo_dir = candidate

    if repo_dir is None and (workspace / ".git").exists():
        repo_dir = workspace

    if repo_dir is not None:
        res = subprocess.run(
            ["git", "-C", str(repo_dir), "remote", "get-url", "origin"],
            text=True,
            capture_output=True,
            check=False,
        )
        if res.returncode == 0:
            raw_url = res.stdout.strip()
            for pattern in (ADO_DEV_REMOTE, ADO_VSTS_REMOTE):
                match = pattern.match(raw_url)
                if match:
                    org = org or urllib.parse.unquote(match.group("org"))
                    project = project or urllib.parse.unquote(match.group("project"))
                    if not repo_arg.strip():
                        repo = urllib.parse.unquote(match.group("repo"))
                    break

    if not (org and project and repo):
        raise ValueError(
            "could not resolve Azure DevOps organization/project/repository; "
            "pass --org, --project, and --repo or configure config/providers.yaml and origin remote"
        )
    return org, project, repo


def acquire_ado_auth_header() -> str:
    """Obtain an in-memory Authorization header for Azure DevOps without reading/writing config secrets."""
    pat = os.environ.get("AZURE_DEVOPS_EXT_PAT", "").strip()
    if pat:
        token_b64 = base64.b64encode(f":{pat}".encode("utf-8")).decode("ascii")
        return f"Basic {token_b64}"
    bearer = os.environ.get("SYSTEM_ACCESSTOKEN", "").strip() or os.environ.get("ADF_ADO_BEARER_TOKEN", "").strip()
    if bearer:
        return f"Bearer {bearer}"
    try:
        res = subprocess.run(
            [
                "az",
                "account",
                "get-access-token",
                "--resource",
                ADO_RESOURCE_ID,
                "--query",
                "accessToken",
                "-o",
                "tsv",
            ],
            text=True,
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"Azure CLI (`az`) unavailable: {exc}") from exc
    token = res.stdout.strip()
    if res.returncode != 0 or not token:
        detail = (res.stderr or res.stdout).strip() or "no active az login session"
        raise RuntimeError(
            f"could not obtain Azure DevOps access token from `az login` or AZURE_DEVOPS_EXT_PAT ({detail})"
        )
    return f"Bearer {token}"


def upload_ado_pr_attachment(
    api_base_url: str,
    org: str,
    project: str,
    repo: str,
    pr_id: int,
    attachment_name: str,
    file_path: Path,
    auth_header: str,
) -> str:
    """Upload one binary file to the Azure DevOps Pull Request Attachments REST endpoint."""
    base = api_base_url.rstrip("/")
    quoted_org = urllib.parse.quote(org, safe="")
    quoted_project = urllib.parse.quote(project, safe="")
    quoted_repo = urllib.parse.quote(repo, safe="")
    safe_name = attachment_name.replace("/", "_")
    quoted_file = urllib.parse.quote(safe_name, safe="")
    endpoint = (
        f"{base}/{quoted_org}/{quoted_project}/_apis/git/repositories/{quoted_repo}"
        f"/pullRequests/{pr_id}/attachments/{quoted_file}?api-version=7.1"
    )
    payload = file_path.read_bytes()
    req = urllib.request.Request(
        endpoint,
        data=payload,
        method="POST",
        headers={
            "Authorization": auth_header,
            "Content-Type": "application/octet-stream",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw_body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise RuntimeError(
            f"Azure DevOps PR attachment upload failed for {safe_name} (HTTP {exc.code})"
        ) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(
            f"Azure DevOps PR attachment upload failed for {safe_name} ({exc.reason})"
        ) from exc

    try:
        parsed = json.loads(raw_body) if raw_body.strip() else {}
    except ValueError:
        parsed = {}
    url = ""
    if isinstance(parsed, dict):
        links = parsed.get("_links") if isinstance(parsed.get("_links"), dict) else {}
        self_link = links.get("self") if isinstance(links.get("self"), dict) else {}
        url = str(self_link.get("href") or parsed.get("url") or "").strip()
    if not url:
        url = endpoint.split("?", 1)[0]
    if not SAFE_HTTP_URL.match(url):
        raise RuntimeError(f"Azure DevOps returned an invalid attachment URL for {safe_name}")
    return url


def format_media_cell(label: str, filename: str, url: str) -> str:
    """Format one Markdown cell or bullet for an attached or pending visual file."""
    if not filename:
        return "_N/A (new UI)_"
    ext = Path(filename).suffix.lower()
    display = Path(filename).name
    if not url:
        return f"_Pending manual attach_: `{display}`"
    if ext in INLINE_IMAGE_EXTS:
        return f"![{label} — {display}]({url})"
    if ext in VIDEO_EXTS:
        return f"[Watch Video — {display}]({url})"
    return f"[{display}]({url})"


def render_pr_visual_markdown(state: Dict[str, Any], urls: Dict[str, str], status: str) -> str:
    """Render the PR's Visual Evidence (Before / After / Motion) Markdown section."""
    if not state["visual_change"]:
        return "Not applicable (non-visual change)."

    before_list: List[str] = state["before_files"]
    after_list: List[str] = state["after_files"]
    motion_list: List[str] = state["motion_files"]
    row_count = max(len(before_list), len(after_list), 1)

    lines: List[str] = []
    if status == "USER_ACTION_REQUIRED":
        lines.append(
            "> **Action Required — Attach Visual Evidence**: Automatic PR media upload was unavailable in this session. "
            "Please drag and drop the local capture(s) listed by the agent into the slot(s) below (never commit them to Git)."
        )
        lines.append("")

    lines.extend([
        "| # | Before | After |",
        "|---|---|---|",
    ])
    for idx in range(row_count):
        b_file = before_list[idx] if idx < len(before_list) else ""
        a_file = after_list[idx] if idx < len(after_list) else ""
        b_cell = (
            "_N/A (new UI)_"
            if (not b_file and state["no_prior_ui"])
            else format_media_cell("Before", b_file, urls.get(b_file, ""))
        )
        a_cell = format_media_cell("After", a_file, urls.get(a_file, "")) if a_file else "—"
        lines.append(f"| {idx + 1} | {b_cell} | {a_cell} |")

    if motion_list:
        lines.extend(["", "**Animation / Interaction Recording**:"])
        for m_file in motion_list:
            m_url = urls.get(m_file, "")
            ext = Path(m_file).suffix.lower()
            display = Path(m_file).name
            if not m_url:
                lines.append(f"- _Pending manual attach_: `{display}`")
            elif ext in INLINE_IMAGE_EXTS:
                lines.append(f"- ![Animation — {display}]({m_url})")
            elif "github.com/user-attachments/assets/" in m_url:
                lines.append(f"- **{display}**:")
                lines.append("")
                lines.append(m_url)
                lines.append("")
            else:
                lines.append(f"- [Watch Video — {display}]({m_url})")

    return "\n".join(lines).rstrip()


def persist_visual_urls(
    state: Dict[str, Any], status: str, urls: Dict[str, str]
) -> None:
    """Save pr_attachment_status and pr_media_urls back into progress.md."""
    prog_fm = dict(state["prog_fm"])
    vis = dict(prog_fm.get("visual_evidence") or {}) if isinstance(prog_fm.get("visual_evidence"), dict) else {}
    vis["pr_attachment_status"] = status
    vis["pr_media_urls"] = urls
    prog_fm["visual_evidence"] = vis
    write_frontmatter_doc(state["progress_path"], prog_fm, state["prog_body"])


def build_user_notice(state: Dict[str, Any], reason: str) -> str:
    """Construct a clear human-facing instruction when manual PR attachment is required."""
    if not state["visual_change"] or not state["ordered_files"]:
        return ""
    file_bullets = "\n".join(
        f"  - {state['resolved_map'][name]}" for name in state["ordered_files"]
    )
    why = f" ({reason})" if reason else ""
    return (
        f"Visual evidence could not be uploaded automatically to the PR{why}.\n"
        "Because evidence media is never committed to Git, please drag and drop these local files "
        "into the PR's Visual Evidence section:\n"
        f"{file_bullets}"
    )


def parse_url_pairs(pairs: List[str], valid_files: Dict[str, Path]) -> Dict[str, str]:
    """Parse --url filename=https://... pairs and validate HTTP(S) URLs."""
    mapped: Dict[str, str] = {}
    by_basename = {Path(k).name: k for k in valid_files}
    for raw in pairs:
        if "=" not in raw:
            raise ValueError(f"expected --url <filename>=<https-url>, got {raw!r}")
        name, url = raw.split("=", 1)
        key = Path(name.strip()).as_posix()
        if key not in valid_files and Path(key).name in by_basename:
            key = by_basename[Path(key).name]
        if key not in valid_files:
            raise ValueError(f"--url file {name!r} is not listed in progress.md visual_evidence")
        clean_url = url.strip()
        if not SAFE_HTTP_URL.match(clean_url):
            raise ValueError(f"invalid attachment URL for {name!r}: {clean_url!r}")
        mapped[key] = clean_url
    return mapped


def main() -> int:
    """CLI entrypoint for previewing, uploading (Azure DevOps), recording (GitHub), or falling back on PR media."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument(
        "--mode",
        choices=("preview", "attach-ado", "record-urls", "fallback"),
        default="preview",
    )
    parser.add_argument("--pr-id", type=int, default=0, help="Pull Request ID (required for attach-ado)")
    parser.add_argument("--org", default="", help="Azure DevOps organization override")
    parser.add_argument("--project", default="", help="Azure DevOps project override")
    parser.add_argument("--repo", default="", help="Repository name override")
    parser.add_argument(
        "--api-base-url",
        default=os.environ.get("ADF_ADO_API_BASE_URL", "https://dev.azure.com"),
        help="Azure DevOps base URL (defaults to https://dev.azure.com)",
    )
    parser.add_argument(
        "--url",
        action="append",
        default=[],
        help="Map <filename>=<https-url> after browser upload (repeatable, used with --mode record-urls)",
    )
    parser.add_argument("--reason", default="", help="Fallback reason shown to the user")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero if attach-ado falls back to manual action")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args()

    try:
        workspace = args.workspace.resolve(strict=True)
        task_id = validate_safe_task_id(args.task)
        state = collect_task_visual_state(workspace, task_id)

        if not state["visual_change"]:
            payload = {
                "task_id": task_id,
                "visual_change": False,
                "status": "NOT_APPLICABLE",
                "pr_media_urls": {},
                "manual_files": [],
                "user_notice": "",
                "pr_markdown": "Not applicable (non-visual change).",
            }
            if args.json:
                print(json.dumps(payload, indent=2))
            else:
                print(payload["pr_markdown"])
            return 0

        urls = dict(state["pr_media_urls"])
        status = state["pr_attachment_status"]
        user_notice = ""

        if args.mode == "preview":
            status = "ATTACHED" if (urls and all(f in urls for f in state["ordered_files"])) else "PENDING"

        elif args.mode == "record-urls":
            if not args.url:
                raise ValueError("--mode record-urls requires at least one --url <file>=<https-url>")
            urls.update(parse_url_pairs(args.url, state["resolved_map"]))
            missing_urls = [f for f in state["ordered_files"] if f not in urls]
            if missing_urls:
                status = "USER_ACTION_REQUIRED"
                user_notice = build_user_notice(
                    state, f"missing uploaded URL(s) for: {', '.join(missing_urls)}"
                )
            else:
                status = "ATTACHED"
            persist_visual_urls(state, status, urls)

        elif args.mode == "fallback":
            reason = args.reason.strip() or "no authenticated browser/attachment tool available"
            status = "USER_ACTION_REQUIRED"
            persist_visual_urls(state, status, urls)
            user_notice = build_user_notice(state, reason)

        elif args.mode == "attach-ado":
            if args.pr_id <= 0:
                raise ValueError("--mode attach-ado requires a positive --pr-id")
            repo_hint = args.repo.strip() or str(
                state["prog_fm"].get("repo") or state["spec_fm"].get("repo") or ""
            ).strip()
            try:
                org, project, repo = detect_ado_target(
                    workspace, repo_hint, args.org, args.project, args.repo
                )
                auth_header = acquire_ado_auth_header()
                for rel_file in state["ordered_files"]:
                    uploaded_url = upload_ado_pr_attachment(
                        args.api_base_url,
                        org,
                        project,
                        repo,
                        args.pr_id,
                        rel_file,
                        state["resolved_map"][rel_file],
                        auth_header,
                    )
                    urls[rel_file] = uploaded_url
                status = "ATTACHED"
                persist_visual_urls(state, status, urls)
            except (RuntimeError, ValueError) as exc:
                status = "USER_ACTION_REQUIRED"
                persist_visual_urls(state, status, urls)
                user_notice = build_user_notice(state, str(exc))
                if args.strict:
                    raise

        markdown = render_pr_visual_markdown(state, urls, status)
        manual_files = (
            [str(state["resolved_map"][f]) for f in state["ordered_files"] if f not in urls]
            if status == "USER_ACTION_REQUIRED"
            else []
        )
        payload = {
            "task_id": task_id,
            "visual_change": True,
            "kind": state["kind"],
            "status": status,
            "pr_media_urls": urls,
            "manual_files": manual_files,
            "user_notice": user_notice,
            "pr_markdown": markdown,
        }
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(markdown)
            if user_notice:
                print(f"\n{user_notice}", file=sys.stderr)
        return 0
    except (OSError, ValueError, RuntimeError, yaml.YAMLError) as exc:
        print(f"VISUAL EVIDENCE ATTACHMENT ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
