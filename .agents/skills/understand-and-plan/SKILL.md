---
name: understand-and-plan
description: Gather task context from tracker/docs/repos, run the readiness gate (handling assumptions or putting the task ON HOLD), produce the implementation spec, and stop for Approval Gate 1 before any code edits.
---

# understand-and-plan (Phase 2 — Understand and Plan)

Use this skill when starting work on a task (e.g., `"work on US-201"`), refreshing saved task context, or preparing an implementation plan before coding.

## Hard Rules

- **Never edit product code or create commits** during this skill. Only write inside `context/tasks/<task-id>/`.
- **Never write `spec.md` until `context.md` has `readiness: READY`.** If critical information is missing, follow the Readiness / `ON HOLD` path instead of guessing.
- **Stop at Approval Gate 1**: never hand off to `develop-and-validate` until the user explicitly approves the plan and `scripts/gate-check.sh gate1 <task-id>` exits `0`.
- Keep all tool calls **provider-neutral** by consulting `config/providers.yaml` and `references/provider-operations.md`.

## Procedure

### Step 1 — Load Config & Reuse Existing Context

1. Read `config/providers.yaml`, `config/repos.yaml`, and `config/execution.yaml`.
2. Check whether `context/tasks/<task-id>/context.md` already exists:
   - If it exists, read it first. Compare `tracker_updated_at` and `base_commit_sha` against the current tracker/repo state and **refresh only what changed** instead of re-fetching everything blindly.

### Step 2 — Gather Context

Using the logical operations in `references/provider-operations.md` for the configured `issue_tracker` and `docs` providers:
1. Fetch the primary **story/task** and its parent **epic** (if any).
2. Fetch **linked issues** (blockers, dependencies, related tickets).
3. Search every selected, authorized **documentation** source (Confluence pages, Azure Wiki, or repo docs) for architecture, business rules, and constraints. Use `docs.sources` when present and nonempty; otherwise use the legacy single `docs.type` and `docs.space_key`. If both forms have values or a source is invalid, report the conflict and stop before contacting providers. Report an unavailable or unauthorized source explicitly; never claim it was searched or silently omit it.
4. Include **meeting transcripts** if provided by the user *(optional)*.

### Step 3 — Analyze & Summarize

1. Synthesize:
   - Functional and technical requirements.
   - Explicit **Acceptance Criteria (Definition of Done)**.
   - Business and technical context.
   - Dependencies (internal/external services, tickets, or multiple repos).
   - High-level summary of what needs to change.
2. Write or update `context/tasks/<task-id>/context.md` using `templates/context.md`, keeping `readiness: PENDING` until Step 4 passes.

### Step 4 — Readiness Gate (`Is the task ready?`)

Consult `references/readiness-and-on-hold.md` and evaluate whether all necessary information is available to plan safely:

- **If information is missing or ambiguous**:
  1. Fill the **Missing Information & Readiness Check** section of `context.md`:
     - State clearly what is missing.
     - Explain why it matters.
     - Identify what cannot safely be assumed.
     - Propose specific, concrete questions.
  2. Present the gaps and questions to the user and ask if they can answer or approve explicit assumptions:
     - **Path A — Covered by user input / explicit assumptions**:
       - Explain each proposed assumption clearly.
       - Record assumptions in `context.md` **only after explicit user approval**, along with any extra user context.
       - Re-summarize affected sections of `context.md`, set `readiness: READY`, and proceed to Step 5.
     - **Path B — Missing information NOT covered (`ON HOLD`)**:
       - Post the clarifying questions as a comment on the issue tracker task.
       - Transition the task status to `issue_tracker.statuses.on_hold` from `config/providers.yaml`.
       - Assign the task to the PM / Product Owner (confirming assignee with the user if unknown).
       - Fill the **On Hold Record** in `context.md`, set `readiness: ON_HOLD`, set `current_phase: on-hold` in `progress.md` (if present), and **STOP**.

- **If all required information is present**: set `readiness: READY` in `context.md` and proceed to Step 5.

### Step 5 — Prepare Development (`spec.md`)

1. Identify the target repository (or repositories) from `config/repos.yaml`.
2. Inspect each target repo:
   - Repo instructions (`AGENTS.md`, `CLAUDE.md`, `README.md`, `CONTRIBUTING.md`).
   - Branch naming convention (`branch_pattern` in `config/repos.yaml`, following [Conventional Branch](https://conventionalbranch.org/) prefixes such as `feature/<task-id>`, `bugfix/<task-id>`, `hotfix/<task-id>`, `release/<task-id>`, or `chore/<task-id>`, defaulting to `feature/<task-id>`).
   - Existing PR template (`pr_template`).
   - Configured `install`, `lint`, `test`, and `build` commands.
   - Relevant source files and existing tests.
3. Draft `context/tasks/<task-id>/spec.md` using `templates/spec.md`, keeping `approval_gate_1: PENDING`.

### Step 6 — Approval Gate 1 (`USER APPROVAL`)

1. Present the plan clearly to the user covering all required fields:
   - **What** is going to change
   - **Why** it needs to change
   - **Proposed implementation**
   - **Impacted components / files**
   - **Testing approach** (automated checks + whether manual user testing is required)
   - **Proposed branch name** (and worktree path if `git.use_worktrees: true`)
2. Ask the user for explicit approval. **STOP and wait.**
   - If the user requests changes, update `spec.md` and re-present for approval.
3. Only after explicit user approval:
   - Update `spec.md` frontmatter: `approval_gate_1: APPROVED`, `approved_by: "<user>"`, `approved_at: "<ISO-8601 UTC>"`.
   - Create (or update) `context/tasks/<task-id>/progress.md` from `.agents/skills/develop-and-validate/templates/progress.md` with `approval_gate_1: APPROVED`, `user_testing_required`, `current_phase: develop-and-validate`, and a Gate 1 row in **Approval & Audit Log**.
   - Run `scripts/gate-check.sh gate1 <task-id>` to confirm Gate 1 passes before handing off to `develop-and-validate`.
