---
name: dashboard
description: Open a strictly read-only local web dashboard (or a chat summary) showing the live state of agentic development - tasks and their phase, what needs the user's approval, what is left to do, evidence, repos, setup and MCP health. Use when the user asks for status, a dashboard, progress, or what is happening across tasks.
---

# dashboard (Read-only status view)

Use this skill when the developer wants to see the current state of the agentic workflow: which tasks exist, what phase each is in, what is waiting on them, what is left, and whether setup, MCPs, hooks and repositories are healthy.

The dashboard only **reads** files the other skills already write (`config/*.yaml`, `.adf/context/tasks/<id>/{context,spec,progress}.md`, `.adf/*.json`) plus read-only Git queries. It never edits anything, never calls an issue tracker or other external service, and never executes workspace code.

## Hard Rules

- **Read-only, always**: Do not edit task files, config, or Git state to change what the dashboard shows. If something looks wrong, tell the developer which skill or step should fix it (for example, re-run `setup` for a pending MCP) instead of editing state by hand.
- **Local only**: The server binds to `127.0.0.1` and has no option to listen on the network. Never wrap it in a tunnel, proxy, or port-forward, and never change the bind address.
- **No credentials**: The dashboard redacts anything that looks like a secret. Never ask the developer for, or pass, tokens or passwords to it.
- **Use the managed Python**: Run it with the workspace's `.adf/venv` interpreter (`Scripts/python.exe` on Windows, `bin/python` on macOS/Linux). If that interpreter is missing, tell the developer setup is not complete and stop.

## Procedure

1. **Check the workspace is prepared.** Confirm `<workspace>/.adf/venv` exists. If not, explain that the dashboard needs a prepared workspace and offer to run `setup`.
2. **Choose how to show it.**
   - **Web dashboard** (default when the developer asks for a dashboard): start the server as a long-running background process and keep it running:
     ```text
     <workspace>/.adf/venv/bin/python .agents/skills/dashboard/scripts/serve.py --workspace <workspace> --open
     ```
     It prints `ADF DASHBOARD: http://127.0.0.1:<port>/`. Tell the developer the URL, that it refreshes every 5 seconds, and that it is read-only. If the default port 8765 is busy, re-run with `--port 0` to pick a free one.
   - **Chat summary** (when the developer just wants a quick status, or no browser is available): run the same script with `--cli` and relay the output. Use `--json` only when structured data is needed.
3. **Explain what they are seeing**, briefly: the overview counts, the *Needs your attention* queue (Gate 1, Gate 2, manual user testing, fix-loop limit, ON HOLD questions), per-task pipeline and *Left to do*, evidence and acceptance-criteria progress, audit trail and timeline, repositories, setup/MCP/hook health, and flags for stale or inconsistent state.
4. **Stopping it**: the server runs until stopped. To stop it, end the background process (Ctrl+C in the terminal that started it).

## What each panel is based on

| Panel | Source |
|---|---|
| Overview, tasks, pipeline, left to do | `.adf/context/tasks/<id>/context.md`, `spec.md`, `progress.md` frontmatter and tables, plus `.adf/context/active-task.json` |
| Needs your attention | Tasks waiting on Approval Gate 1/2, manual user testing, a reached fix-loop limit, or `ON_HOLD` |
| Evidence & fix loop | `config/evidence.yaml` required/optional items, `progress.md` `evidence`, `fix_attempts`, `config/execution.yaml` `fix_loop.max_attempts` |
| Audit trail & timeline | `progress.md` Approval & Audit Log, plus recorded approval timestamps |
| Repositories | `config/repos.yaml` plus read-only `git` queries (branch, changed files, task worktrees) |
| Setup, MCPs & hooks | `.adf/setup-state.json`, `.adf/managed-files.json`, MCP config server names only (never values), installed hook shims |
| Flags | Inconsistent gates, missing branch, missing evidence in deliver phase, files idle for 3+ days, unreadable files |

Token usage and plan limits are not shown: the AI runtimes do not expose them in a form this dashboard can read reliably.
