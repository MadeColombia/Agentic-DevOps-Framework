#!/usr/bin/env python3
"""Serve a strictly read-only local dashboard of the agentic development state.

Safety properties:
  * Binds to 127.0.0.1 only (there is no option to expose it on the network).
  * Only GET is accepted; every other method returns 405. There are no write endpoints.
  * Only three fixed static assets and `/api/state` are served (no file paths from requests).
  * Requests whose Host header is not 127.0.0.1/localhost on this port are refused
    (defends against DNS-rebinding), and responses carry a strict Content-Security-Policy.
  * All output is redacted for credentials by the collector.

Modes:
  serve.py                 start the web dashboard (default port 8765; --port 0 picks a free one)
  serve.py --cli           print a text summary and exit
  serve.py --json          print the JSON state once and exit
"""

import argparse
import json
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dashboard_data  # noqa: E402


ASSETS = Path(__file__).resolve().parent.parent / "assets"
STATIC_ROUTES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
}
CACHE_SECONDS = 2.0
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
}


class DashboardServer(ThreadingHTTPServer):
    """HTTP server that owns the workspace path, asset bytes, and a short state cache."""

    daemon_threads = True

    def __init__(self, workspace: Path, port: int, assets: Path = ASSETS):
        """Bind to loopback only and preload the fixed static assets."""
        self.workspace = workspace
        self.assets = {
            route: (assets_file.read_bytes(), ctype)
            for route, (name, ctype) in STATIC_ROUTES.items()
            for assets_file in [assets / name]
        }
        self._lock = threading.Lock()
        self._cached: Optional[Dict[str, Any]] = None
        self._cached_at = 0.0
        super().__init__(("127.0.0.1", port), DashboardHandler)

    @property
    def bound_port(self) -> int:
        """Return the actual listening port (useful with --port 0)."""
        return self.server_address[1]

    def state(self) -> Dict[str, Any]:
        """Return a recently collected state to avoid repeated Git work per request."""
        with self._lock:
            if self._cached is None or time.monotonic() - self._cached_at > CACHE_SECONDS:
                self._cached = dashboard_data.collect(self.workspace)
                self._cached_at = time.monotonic()
            return self._cached


class DashboardHandler(BaseHTTPRequestHandler):
    """GET-only request handler."""

    server_version = "ADFDashboard"
    sys_version = ""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        """Keep the terminal quiet; the dashboard prints its URL once at startup."""

    def _send(self, code: int, body: bytes, ctype: str, extra: Optional[Dict[str, str]] = None) -> None:
        """Send a response with the security headers attached."""
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for key, value in {**SECURITY_HEADERS, **(extra or {})}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _host_allowed(self) -> bool:
        """Accept only loopback Host headers for the port this server is bound to."""
        port = self.server.bound_port  # type: ignore[attr-defined]
        return (self.headers.get("Host") or "") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self) -> None:  # noqa: N802
        """Serve fixed assets and the JSON state."""
        if not self._host_allowed():
            self._send(403, b"Forbidden host", "text/plain; charset=utf-8")
            return
        route = self.path.split("?", 1)[0]
        if route in STATIC_ROUTES:
            body, ctype = self.server.assets[route]  # type: ignore[attr-defined]
            self._send(200, body, ctype)
        elif route == "/api/state":
            payload = json.dumps(self.server.state()).encode("utf-8")  # type: ignore[attr-defined]
            self._send(200, payload, "application/json; charset=utf-8")
        elif route == "/healthz":
            self._send(200, b"ok", "text/plain; charset=utf-8")
        else:
            self._send(404, b"Not found", "text/plain; charset=utf-8")

    def _read_only(self) -> None:
        """Reject every non-GET method: the dashboard has no write surface."""
        self._send(405, b"The dashboard is read-only", "text/plain; charset=utf-8", {"Allow": "GET"})

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = do_HEAD = _read_only  # noqa: N815


def create_server(workspace: Path, port: int = 8765, assets: Path = ASSETS) -> DashboardServer:
    """Create (but do not start) a dashboard server."""
    return DashboardServer(workspace, port, assets)


def minutes_text(seconds: Optional[int]) -> str:
    """Format a duration for the text summary."""
    if seconds is None:
        return ""
    if seconds < 3600:
        return "%dm" % (seconds // 60)
    if seconds < 172800:
        return "%.1fh" % (seconds / 3600)
    return "%.1fd" % (seconds / 86400)


def format_cli(state: Dict[str, Any]) -> str:
    """Render the same information as the web dashboard as plain ASCII text."""
    lines: List[str] = []
    summary = state["summary"]
    lines.append("Agentic DevOps Dashboard (read-only) - %s - %s" % (state["workspace_name"], state["generated_at"]))
    if state.get("workspace_path"):
        lines.append("Watching workspace: %s" % state["workspace_path"])
    tools = state.get("tools", {})
    docs_text = ", ".join(
        "%s (%s)" % (d["type"], d["space_key"]) if d.get("space_key") else d["type"]
        for d in tools.get("docs_sources", [])
    ) or "none"
    lines.append("Services: tracker=%s | git=%s | docs=%s" % (
        ("%s (%s)" % (tools.get("issue_tracker") or "unset", tools.get("project_key"))
         if tools.get("project_key") else (tools.get("issue_tracker") or "unset")),
        ("%s (%s)" % (tools.get("git_host") or "unset", tools.get("git_org"))
         if tools.get("git_org") else (tools.get("git_host") or "unset")),
        docs_text,
    ))
    if state.get("active_repos"):
        lines.append("Currently working on repo(s): %s" % ", ".join(state["active_repos"]))
    active_sess = state.get("active_session") or {}
    sess_parts = []
    if active_sess.get("active_task"):
        sess_parts.append("active=%s" % active_sess["active_task"])
    if active_sess.get("parallel_tasks"):
        sess_parts.append("parallel=%s" % ", ".join(active_sess["parallel_tasks"]))
    if active_sess.get("parked_tasks"):
        sess_parts.append("parked=%s" % ", ".join(active_sess["parked_tasks"]))
    if sess_parts:
        lines.append("Session focus: %s" % " | ".join(sess_parts))
    lines.append("Tasks: %d total | %d delivered | %d in progress | %d waiting on you | %d blocked | %d on hold | %d not started" % (
        summary["total"], summary["done"], summary["in_progress"], summary["waiting_you"],
        summary["blocked"], summary["on_hold"], summary["not_started"]))
    lines.append("")
    lines.append("NEEDS YOUR ATTENTION (%d)" % len(state["attention"]))
    for item in state["attention"] or []:
        lines.append("  - %s [%s] %s" % (item["task_id"], item["kind"], item["reason"]))
        for question in item["questions"]:
            lines.append("      ? " + question)
    if not state["attention"]:
        lines.append("  Nothing is waiting on you.")
    lines.append("")
    lines.append("TASKS")
    for task in state["tasks"] or []:
        done = sum(1 for e in task["evidence"]["required"] if e["ok"])
        total = len(task["evidence"]["required"])
        lines.append("  %s  %s" % (task["id"], task["title"]))
        lines.append("      stage: %s | status: %s" % (dashboard_data.STEPS[task["stage_index"]][1], task["status_label"]))
        bypass_tag = " (bypassed)" if task["fix_loop"].get("bypassed") else ""
        lines.append("      gates: G1 %s, G2 %s | evidence %d/%d | fix loop %d/%d%s | repo: %s | branch: %s" % (
            "yes" if task["gate1"]["approved"] else "no", "yes" if task["gate2"]["approved"] else "no",
            done, total, task["fix_loop"]["attempts"], task["fix_loop"]["max"], bypass_tag,
            task["repo"] or "-", task["branch"] or "-"))
        if task["remaining"]:
            lines.append("      left to do: " + "; ".join(task["remaining"]))
        for link_name, key in (("ticket", "tracker_url"), ("PR", "pr_url")):
            if task[key]:
                lines.append("      %s: %s" % (link_name, task[key]))
        for event in task["timeline"]:
            gap = minutes_text(event["since_previous_seconds"])
            lines.append("      * %s  %s%s" % (event["when"], event["event"], " (+%s)" % gap if gap else ""))
    if not state["tasks"]:
        lines.append("  No tasks yet. Start one with: Use orchestration to work on <TASK-ID>")
    lines.append("")
    lines.append("REPOS")
    for repo in state["repos"] or []:
        lines.append("  %s (%s): %s" % (repo["name"], repo["path"], (
            "branch %s, %d changed file(s), %d task worktree(s)" % (repo["branch"] or "?", repo["dirty_files"], repo["worktrees"])
            if repo["exists"] else "not found / not a Git repo")))
    if not state["repos"]:
        lines.append("  No repositories registered.")
    setup = state["setup"]
    lines.append("")
    lines.append("SETUP: %s | layout %s | runtimes %s" % (setup["status"], setup["layout"] or "-", ", ".join(setup["runtimes"]) or "-"))
    if setup["next_question"]:
        lines.append("  next setup question: %s - %s" % (setup["next_question"], setup["next_question_title"]))
    if setup["pending_mcps"]:
        lines.append("  MCPs still to connect (re-run setup): " + ", ".join(setup["pending_mcps"]))
    for config in setup["mcp_configs"]:
        lines.append("  %s: %s" % (config["file"], ", ".join(config["servers"]) if config["valid"] else "invalid JSON"))
    for hook in setup["hooks"]:
        lines.append("  hook %s/%s: %s" % (hook["repo"], hook["hook"], "installed" if hook["installed"] else "missing or modified"))
    if state["flags"] or state["warnings"]:
        lines.append("")
        lines.append("FLAGS")
        for flag in state["flags"]:
            lines.append("  - %s: %s" % (flag["task_id"], flag["text"]))
        for warning in state["warnings"]:
            lines.append("  - %s" % warning)
    return "\n".join(lines) + "\n"


def main() -> int:
    """Parse options, then print a summary or run the loopback web server."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workspace", type=Path, default=Path(__file__).resolve().parents[4])
    parser.add_argument("--port", type=int, default=8765, help="loopback port (0 picks a free port)")
    parser.add_argument("--open", action="store_true", help="open the dashboard in the default browser")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cli", action="store_true", help="print a text summary and exit")
    mode.add_argument("--json", action="store_true", help="print the JSON state once and exit")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        print("DASHBOARD ERROR: port must be between 0 and 65535", file=sys.stderr)
        return 2
    try:
        workspace = args.workspace.resolve(strict=True)
        if not workspace.is_dir():
            raise ValueError("not a directory")
    except (OSError, ValueError) as exc:
        print(f"DASHBOARD ERROR: workspace is not usable: {exc}", file=sys.stderr)
        return 1

    if args.cli or args.json:
        state = dashboard_data.collect(workspace)
        sys.stdout.write(json.dumps(state, indent=2) + "\n" if args.json else format_cli(state))
        return 0

    try:
        server = create_server(workspace, args.port)
    except OSError as exc:
        print(f"DASHBOARD ERROR: could not listen on 127.0.0.1:{args.port} ({exc}). Try --port 0.", file=sys.stderr)
        return 1
    url = f"http://127.0.0.1:{server.bound_port}/"
    print(f"ADF DASHBOARD: {url}  (read-only, local only; press Ctrl+C to stop)", flush=True)
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
