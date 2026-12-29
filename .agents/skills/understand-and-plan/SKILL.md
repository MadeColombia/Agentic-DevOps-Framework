---
name: understand-and-plan
description: Initialize or resume a deduplicated task session (moving planner to In Progress and creating an upfront Conventional Branch + isolated worktree), gather context, filter strictly for outcome-changing missing info (tracking waiting questions in spec.md and tagging the task owner), and pass Approval Gate 1 into development.
---

# understand-and-plan (Phase 2 — Understand and Plan)

Use this skill when starting or resuming work on a task (e.g., `"work on US-201"`), checking answers on a blocked/waiting task, or preparing the implementation plan in `spec.md`.

## Hard Rules

- **Never edit product code or create commits** during this skill. Creating/entering the isolated task branch & worktree at kickoff is required, but product files stay untouched until Approval Gate 1 passes (`scripts/gate-check.sh gate1 <task-id>`).
- **One task = one working `spec.md`, one branch, one worktree**: In-flight working files live inside gitignored `.adf/context/tasks/<task-id>/` (`context.md`, `spec.md`, `progress.md`), while shared repo context lives inside each registered repo's uploaded `<context_dir>/` (e.g. `docs/` if the repo already has docs, or `context/` if not). Always use `scripts/task_session.py` so re-running a task updates `.adf/context/tasks/<task-id>/spec.md` in place and reuses its existing branch and worktree.
- **Ask before switching tasks**: If `scripts/task_session.py status` reports `"switch_confirmation_required"`, pause and follow the 3-option Task-Switch prompt (`Park & Switch`, `Run in Parallel`, or `Stay`) before mutating anything.
- **Only block on outcome-changing missing info**: Never flag minor internal details, naming, or repo-standard choices that do not alter the functional/technical outcome.
- **Keep `spec.md` and the planner synchronized**: Whenever the task moves between `In Progress` and `Blocked` / `Waiting`, update both the planner ticket and `spec.md` (`task_stage` + `tracker_status`).
- Keep all tool calls **provider-neutral** by consulting `config/providers.yaml` and `references/provider-operations.md`.

## Procedure

### Step 0 — Ticket Picker & Guided New User Story Creation *(when no `<task-id>` is provided, or creating a new story)*

Consult `references/ticket-picker-and-story-creation.md` and `references/provider-operations.md`:
1. **When no `<task-id>` is passed**: Run `scripts/task_session.py list --workspace <workspace>` and query `<project_key>` to show **Tasks Assigned to You** first, **Current Sprint Tasks** second, and **Create a New User Story / Task** third. Wait for user selection (assigning an unassigned sprint task to the user when they choose to start it).
2. **When creating a new User Story / Task**:
   - Inspect existing planner tasks to match the project's **nomenclature and template** (**if unsure, ask the user for clarification**).
   - Think through and agree with the user on **what needs to be accomplished** and a clear **Definition of Done (DoD)**.
   - Search `<repo>/<context_dir>/` (`repo-context.md`, repo docs, ADRs) and external docs (`Confluence`, `Azure Wiki`) for related docs, **share clickable links/paths so the user can inspect them first**, and **ask whether to add them** — **DO NOT add any document to the planner description or task context unless the user explicitly says to**.
   - Confirm the preview, create the ticket in the planner **assigned to the user** in initial `To Do` / open status (**do NOT move it to `In Progress` automatically**), and **ask if the user wants to start working on that task now** before continuing to Step 1.

### Step 1 — Session Check, Dashboard Prompt, Resume Check & Upfront Isolated Worktree

1. Read `config/providers.yaml`, `config/repos.yaml`, and `config/execution.yaml`, then run:
   ```text
   <workspace>/.adf/venv/bin/python .agents/skills/understand-and-plan/scripts/task_session.py status --workspace <workspace> --task <task-id>
   ```
   - If `"action": "switch_confirmation_required"`, stop and confirm with the user (`Park & Switch`, `Parallel Subagent`, or `Stay` — see `orchestration`).
   - If `"dashboard_running": false` (and not already asked in this turn), ask once if the user wants to open the live Web Dashboard (`.agents/skills/dashboard/scripts/serve.py --workspace <workspace> --open` in background). Never ask at the end of `setup`.
2. **Fetch the ticket** (and latest comments) from the configured `issue_tracker` (`references/provider-operations.md`).
3. ** Step 1b — If resuming a waiting/blocked task (`target_task.task_stage == "WAITING_FOR_INFO"` or `readiness == "ON_HOLD"`)**:
   - Inspect `spec.md` (`blocking_questions`, `tagged_owner`, and `## Blocking Questions & Tracker Thread`) against the ticket's latest comments:
     - **If the question has been answered in the planner**:
       1. Summarize the answer clearly for the user.
       2. Transition the planner ticket **back to `issue_tracker.statuses.in_progress`**.
       3. Update `spec.md` (`scripts/task_session.py set-stage --workspace <workspace> --task <task-id> --stage PLANNING --clear-questions --tracker-status "<in_progress>"`, recording the answer in `## Blocking Questions & Tracker Thread`) and update `context.md` (`readiness: READY`), then proceed to Step 5.
     - **If the question is still NOT answered in the planner**:
       1. Remind the user that the question on `<task-id>` (tagged to `<tagged_owner>`) is still waiting for a reply in the planner, and **ask whether they already know what to do / want to provide the answer now, or keep waiting**.
       2. **If the user knows how to proceed**: transition the planner ticket **back to `issue_tracker.statuses.in_progress`**, record the user's resolution in `spec.md` (`task_stage: PLANNING`, clear blocking questions) and `context.md` (`readiness: READY`), and continue to Step 5.
       3. **If still waiting**: leave both the planner ticket and `spec.md` in `WAITING_FOR_INFO` and **STOP**.
4. **If starting or resuming an active unblocked task**:
   - Transition the planner ticket to **`issue_tracker.statuses.in_progress`** (if not already in that status).
   - Pick the [Conventional Branch](https://conventionalbranch.org/) prefix matching the ticket kind (`feature` for stories/enhancements, `bugfix` for bugs, `hotfix` for urgent prod fixes, `release`, or `chore` — defaulting to `feature`).
   - Activate the deduplicated task session, branch, isolated worktree, and single `spec.md` — always branching from the repository's `default_branch` (`main`, after fetching the latest `origin/main` automatically) **unless the user explicitly tells you to branch from a different base branch** (in which case pass `--base-branch <branch>`):
     ```text
     <workspace>/.adf/venv/bin/python .agents/skills/understand-and-plan/scripts/task_session.py activate --workspace <workspace> --task <task-id> --repo <repo-name> --prefix <prefix> --title "<ticket-title>" --tracker-status "<in_progress>"
     ```
     *(Add `--base-branch <branch>` only if the user requested a non-default base branch; add `--confirm-switch` or `--parallel` only after explicit user confirmation when switching tasks.)*

### Step 2 — Gather Context

Using the logical operations in `references/provider-operations.md` for the configured `issue_tracker` and `docs` providers:
1. Fetch the primary **story/task** (including reporter / owner / PM metadata) and its parent **epic** (if any).
2. Fetch **linked issues** (blockers, dependencies, related tickets).
3. Search every selected, authorized **documentation** source in `docs.sources` (Confluence pages, Azure Wiki, or repo docs) **plus the target repo's uploaded `<context_dir>/` (`repo-context.md` and relevant docs)** for architecture, business rules, and constraints. Keep AI context lean by reading `repo-context.md` and relevant topic docs rather than scanning unrelated files. If a configured source is invalid, unavailable, or unauthorized, report it explicitly and stop before assuming it was searched; never claim it was searched or silently omit it.
4. Include **meeting transcripts** if provided by the user *(optional)*.
   - If `.adf/context/tasks/<task-id>/context.md` already exists, compare `tracker_updated_at` and `base_commit_sha` and refresh only what changed.

### Step 3 — Analyze & Summarize (`.adf/context/tasks/<task-id>/context.md`)

1. Synthesize functional & technical requirements, explicit **Acceptance Criteria (Definition of Done)**, business/technical context, dependencies, and high-level change summary.
2. Write or update `.adf/context/tasks/<task-id>/context.md` using `templates/context.md`.

### Step 4 — Readiness Gate (`Does any missing info actually change the outcome?`)

Consult `references/readiness-and-on-hold.md` and evaluate strictly whether any **outcome-changing** requirement is missing:
- **Do NOT flag** internal code layout, helper/test naming, formatting, or standard repo conventions that do not change user-facing behavior, contracts, or security.
- **If outcome-changing information IS missing**:
  1. Record what is missing, why it changes the outcome, and specific concrete question(s) in `context.md`.
  2. Present the gap(s) to the user and ask whether they want to answer/approve explicit assumptions now, or wait for the task owner/PM in the planner:
     - **Path A — Answered by user / approved assumptions**:
       - Record the approved assumption(s) in `context.md`, set `readiness: READY`, and proceed to Step 5.
     - **Path B — User confirms waiting on planner answer (`Blocked` / `Waiting`)**:
       - Identify the task owner / reporter / PM from the ticket (confirming with the user if unclear).
       - Post a comment on the planner ticket with the specific missing-info question(s), **tagging/mentioning the task owner/PM** (`@owner`) so they are notified to reply.
       - Transition the planner ticket status to **Blocked** or **Waiting** (`issue_tracker.statuses.on_hold` from `config/providers.yaml`).
       - Update the existing `spec.md` in place via `scripts/task_session.py set-stage --workspace <workspace> --task <task-id> --stage WAITING_FOR_INFO --tracker-status "<on_hold>" --tagged-owner "<owner>" --question "<question>"` and fill `## Blocking Questions & Tracker Thread` in `spec.md`.
       - Fill **On Hold Record** in `context.md` with `readiness: ON_HOLD`, set `current_phase: on-hold` in `progress.md` (if present), and **STOP**.
- **If no outcome-changing information is missing**: set `readiness: READY` in `context.md` and proceed to Step 5.

### Step 5 — Complete the Single Implementation Spec (`spec.md`)

1. Inspect the target repository inside its isolated worktree (`worktree_path` from `spec.md`): repo instructions (`AGENTS.md`, `CLAUDE.md`, `README.md`, `CONTRIBUTING.md`), PR template, configured `install` / `lint` / `test` / `build` (and optional `dev` / `preview_url`) commands, and relevant source/test files.
2. Determine whether the task involves any **visual or UI change** (layout, styling, component states, animations, transitions, or multi-step UI flows):
   - Set `visual_change: true` and `visual_change_kind` (`existing_ui`, `new_ui`, or `animation_or_flow`; otherwise `false` / `none`) in `spec.md`.
   - Document in `## Testing Approach` which `Before` baseline view(s), `After` view(s), and animation/short video (`.gif`/`.webp` or `.mp4`/`.webm`) will be captured into gitignored `.adf/context/tasks/<task-id>/evidence/` (never committed to Git).
3. Update the **existing** `.adf/context/tasks/<task-id>/spec.md` (using `templates/spec.md` sections — never creating a second spec file), setting `task_stage: AWAITING_GATE_1` and keeping `approval_gate_1: PENDING`.

### Step 6 — Approval Gate 1 & Automatic Continuation Into `develop-and-validate`

1. Present the plan clearly to the user:
   - **What** is going to change and **Why**
   - **Proposed implementation** and **Impacted components / files**
   - **Testing approach** (automated checks, whether manual user testing is required, and planned **Before / After / animation or video visual evidence** when `visual_change: true`)
   - **Active branch & isolated worktree path** (already prepared)
2. Ask for explicit approval. **STOP and wait.** (If edits are requested, update `spec.md` in place and re-present.)
3. As soon as the user approves:
   - Update `spec.md`: `approval_gate_1: APPROVED`, `approved_by: "<user>"`, `approved_at: "<ISO-8601 UTC>"`, `task_stage: IN_DEVELOPMENT`.
   - Create or update `.adf/context/tasks/<task-id>/progress.md` from `.agents/skills/develop-and-validate/templates/progress.md` (`approval_gate_1: APPROVED`, `repo`, `branch`, `worktree_path`, `user_testing_required`, `visual_change`, `visual_change_kind`, `current_phase: develop-and-validate`, and Gate 1 row in **Approval & Audit Log**).
   - Run `scripts/gate-check.sh gate1 <task-id>` to confirm Gate 1 passes.
   - **Immediately continue into `develop-and-validate`** in the same turn without waiting for another prompt.
