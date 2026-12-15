---
name: orchestration
description: Optional coordinator that chains understand-and-plan, develop-and-validate, and deliver across one or more registered repos while resuming state from context/.
---

# orchestration (Optional End-to-End & Multi-Repo Coordinator)

Use this skill when starting or resuming a full task flow from a single task ID (e.g., `"work on US-201"`), or when a task spans multiple repositories registered in `config/repos.yaml`.

## Hard Rules

- **Never bypass phase gates**: `orchestration` routes between skills; it never skips the readiness check, Approval Gate 1 (`gate-check.sh gate1`), evidence validation (`check-evidence.sh`), or Approval Gate 2 (`gate-check.sh gate2`).
- **Always resume from `context/tasks/<task-id>/` first** so a new session picks up cleanly without redoing completed phases.
- **Never duplicate phase procedures** — delegate the actual work to `setup`, `understand-and-plan`, `develop-and-validate`, and `deliver`.

## Procedure

### Step 1 — Verify Workspace & Inspect Saved Task State

1. Confirm `config/repos.yaml`, `config/providers.yaml`, `config/execution.yaml`, and `config/evidence.yaml` are configured. If the workspace is not yet configured, invoke `setup` first.
2. Check `context/tasks/<task-id>/progress.md` and `context/tasks/<task-id>/context.md` to determine where to start or resume:

| Saved State | Next Action |
|---|---|
| No `context.md` or `readiness: PENDING` | Invoke `understand-and-plan` |
| `readiness: ON_HOLD` | Check tracker for new PM/PO answers; if still unanswered, report blocker and stop. If answered, resume `understand-and-plan`. |
| `readiness: READY` & `approval_gate_1: PENDING` | Resume `understand-and-plan` at Step 5/6 (spec & Approval Gate 1). |
| `approval_gate_1: APPROVED` & `current_phase: develop-and-validate` | Invoke `develop-and-validate`. |
| `current_phase: deliver` (evidence passes) | Invoke `deliver`. |
| `current_phase: completed` with PR review comments | Invoke `deliver` at Step 6 (PR Review Feedback Loop). |

### Step 2 — Chain Phases with Explicit Stops

Run each phase in order and **always stop for user input** at:
1. Missing information / assumptions / `ON HOLD` (`understand-and-plan`).
2. **Approval Gate 1** (`understand-and-plan` → before any code edits).
3. **User testing** or **fix-loop retry limit** (`develop-and-validate`).
4. **Approval Gate 2** (`deliver` → before opening any PR).

### Step 3 — Multi-Repo Task Coordination

When a single task spans two or more repos listed in `config/repos.yaml`:
1. Use `.agents/skills/orchestration/repos.sh` to inspect and keep repos aligned:
   - `repos.sh list` — verify all target repos exist.
   - `repos.sh status` — check current branches and dirty trees before branching.
   - `repos.sh pull` — safely fast-forward clean default branches before creating task branches.
   - `repos.sh sync-settings` — keep `.claude/settings.json` `permissions.additionalDirectories` including every repo in `config/repos.yaml` (existing entries are preserved, never removed).
2. In `understand-and-plan`: write **one shared `context.md`** and **one `spec.md`** detailing impacted files, branch names, and test commands per repo, and get a single **Approval Gate 1**.
3. In `develop-and-validate`: create one task branch (or worktree) per affected repo using each repo's `branch_pattern`, run each repo's configured lint/test/build commands, and map all repo results into `progress.md`.
4. In `deliver`: run the 9-point documentation check across all affected repos, present all PR previews together for **Approval Gate 2**, open linked PRs (cross-referencing each sibling PR URL in the PR descriptions), and post **one consolidated delivery update** to the issue tracker listing every repo's branch, commit SHA, and PR URL.
