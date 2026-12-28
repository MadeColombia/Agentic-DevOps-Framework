---
name: orchestration
description: Primary task router and multi-repo coordinator that manages task-switch/parallel worktree orchestration, dashboard startup prompts, planner roadmap transitions, and seamless chaining across understand-and-plan, develop-and-validate, and deliver.
---

# orchestration (Task Lifecycle, Task-Switch & Multi-Repo Coordinator)

Use this skill whenever starting, resuming, or switching tasks (e.g., `"work on US-201"`), or when a task spans multiple repositories registered in `config/repos.yaml`.

## Hard Rules

- **Never bypass phase gates**: `orchestration` chains phases seamlessly; it never skips the readiness check, Approval Gate 1 (`scripts/gate-check.sh gate1`), evidence validation (`.agents/skills/develop-and-validate/scripts/check-evidence.sh`), or Approval Gate 2 (`scripts/gate-check.sh gate2`).
- **Zero duplicate specs, branches, or worktrees**: Always inspect and activate tasks via `.agents/skills/understand-and-plan/scripts/task_session.py` so every `<task-id>` reuses its single local working folder (`.adf/context/tasks/<task-id>/spec.md`), Conventional Branch, and isolated Git worktree.
- **Ask before switching away from an active unfinished task**: Never silently abandon or overwrite another active task.
- **Keep the planner & `spec.md` synchronized with the roadmap**: Move the issue tracker status (`in_progress`, `on_hold` / `Blocked` / `Waiting`, `ready_for_review`) and `spec.md` `task_stage` together at every transition.

## Procedure

### Step 0 — Ticket Picker & Guided Story Creation *(when no `<task-id>` is given, or user asks to list/create a task)*

If the user asks to start work, view tasks, or create a story without passing a specific `<task-id>`, follow `.agents/skills/understand-and-plan/references/ticket-picker-and-story-creation.md`:
1. Run `<workspace>/.adf/venv/bin/python .agents/skills/understand-and-plan/scripts/task_session.py list --workspace <workspace>` and query `<project_key>` in the configured planner (`provider-operations.md`) to display **upfront in one menu**:
   - **(1) Tasks Assigned to You** *(marking any with local `.adf/context/` progress)*
   - **(2) Other Current Sprint Tasks** *(showing `Unassigned` or current assignee)*
   - **(3) Create a New User Story / Task**
2. **If the user picks Create a New User Story / Task**:
   - Inspect existing planner tickets for **nomenclature & template** first (**ask the user for clarification if unsure**), refine **what needs to be accomplished & the Definition of Done (DoD)** with the user, search repo context & configured docs for related documents (**sharing clickable links/paths first — NEVER add any doc to the planner description or task context unless the user explicitly approves it**), and create the ticket **assigned to the user** in its initial open/`To Do` status (**do NOT move to `In Progress` unless the user tells you to start that task** — ask right after creating it).

### Step 1 — Check Workspace, Dashboard & Task-Switch Guard

1. Confirm `config/repos.yaml`, `config/providers.yaml`, `config/execution.yaml`, and `config/evidence.yaml` are configured. If not, invoke `setup` first.
2. Run the session pre-check using the workspace's `.adf/venv` Python:
   ```text
   <workspace>/.adf/venv/bin/python .agents/skills/understand-and-plan/scripts/task_session.py status --workspace <workspace> --task <task-id>
   ```
3. **Offer Web Dashboard once (only if `"dashboard_running": false`)**:
   - Ask the user once at task kickoff: *"Would you like to open the live Web Dashboard in your browser while we work on `<task-id>`?"*
   - If **Yes**: start `.agents/skills/dashboard/scripts/serve.py --workspace <workspace> --open` in the background (with `--port 0` if `8765` is busy), share the local URL, and continue immediately.
   - If **No** (or already running): continue without asking again during the rest of the task.
4. **Handle Task-Switch Orchestration (when `"action": "switch_confirmation_required"`)**:
   - Another unfinished task (`<active-id>`) is currently active. Checkpoint `<active-id>`'s `task_stage` in its `spec.md` and ask the user how to proceed:
     1. **Park `<active-id>` & Switch Focus to `<task-id>`** — Keeps `<active-id>`'s `spec.md` and isolated worktree intact on disk, activates `<task-id>` (`task_session.py activate ... --confirm-switch`), switches into `<task-id>`'s isolated worktree & branch, and routes `<task-id>`.
     2. **Run `<task-id>` in Parallel via a Subagent** *(when the runtime supports subagents)* — Keeps `<active-id>` as your primary active task while activating `<task-id>` (`task_session.py activate ... --parallel`) in its own isolated worktree and `.adf/context/tasks/<task-id>/` folder. Any parallel subagent must still **stop for user approval** at missing-info questions, Approval Gate 1, and Approval Gate 2.
     3. **Stay on `<active-id>`** — Cancel the switch without changing any files, branches, worktrees, or planner statuses.

### Step 2 — Route From `spec.md` Stage & Chain Skills Continuously

Inspect `target_task.task_stage` (plus `context.md` / `progress.md`) and chain automatically across skills without stalling between phases:

| Saved Task Stage | Action |
|---|---|
| New task or `PLANNING` | Invoke `understand-and-plan` (moves planner to `in_progress`, creates/reuses branch + isolated worktree + single `spec.md`, gathers context, checks outcome-changing readiness). |
| `WAITING_FOR_INFO` (`ON_HOLD`) | Invoke `understand-and-plan` Step 1b: check planner comments for answers to `blocking_questions` in `spec.md`. If answered (or user provides the decision), move planner back to `in_progress`, update `spec.md`, and continue to Gate 1; otherwise remind the user it is still waiting and ask if they already know how to proceed. |
| `AWAITING_GATE_1` (`approval_gate_1: PENDING`) | Present `spec.md` for **Approval Gate 1**. The moment the user approves, mark Gate 1 `APPROVED` and **immediately continue into `develop-and-validate`** in the same turn. |
| `IN_DEVELOPMENT` (`approval_gate_1: APPROVED`) | Invoke `develop-and-validate` inside the task's isolated worktree (autonomous fix loop up to `fix_loop.max_attempts`, context alignment check, local commits, evidence gate). Once `check-evidence.sh` passes, **immediately continue into `deliver`**. |
| `DELIVERING` (`current_phase: deliver`) | Invoke `deliver` (selective user-approved 9-point doc review, **Approval Gate 2**, push, PR creation + full spec/findings PR comment, worktree cleanup, planner → `ready_for_review`, final summary including all autonomous fixes). |
| `COMPLETED` with new PR review comments | Move planner back to `in_progress` and `spec.md` `task_stage: IN_DEVELOPMENT`, then invoke `deliver` Step 6 (PR Review Feedback Loop) inside the existing worktree. |

Always **stop for user input** only at:
1. Task-switch confirmation (when another task is active).
2. Outcome-changing missing information (`understand-and-plan`).
3. **Approval Gate 1** (`understand-and-plan` → before any product code edits).
4. Required **manual user testing** or reaching `fix_loop.max_attempts` (`5` by default — asking whether to bypass the limit and keep fixing).
5. **Approval Gate 2** (`deliver` → before pushing or opening the PR).

### Step 3 — Multi-Repo Task Coordination

When a single task spans two or more repos listed in `config/repos.yaml`:
1. Use `.agents/skills/orchestration/repos.sh` to inspect and align repos (`list`, `status`, `pull`, `sync-settings`).
2. Create one Conventional Branch and isolated Git worktree per affected repo, tracked through **one shared `context.md`**, **one `spec.md`**, and **one `progress.md`**.
3. Run each repo's validation commands, present all PR previews together at **Approval Gate 2**, cross-link sibling PR URLs, and post **one consolidated delivery update** to the planner.
