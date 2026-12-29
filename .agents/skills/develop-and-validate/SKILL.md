---
name: develop-and-validate
description: Enter the task's isolated Git worktree after Gate 1, implement spec.md, run an autonomous root-cause fix loop (up to 5 attempts, with user-approved bypass if needed), verify alignment with context.md, create clean local commits, and hand off to deliver.
---

# develop-and-validate (Phase 3 — Develop and Validate)

Use this skill immediately **after** Approval Gate 1 passes in `understand-and-plan`, or when re-entering development from `deliver` to address PR review feedback.

## Hard Rules

- **Verify Gate 1 first**: run `scripts/gate-check.sh gate1 <task-id>` before touching any product code. If it fails, stop and return to `understand-and-plan`.
- **Reuse the task's isolated worktree & branch**: Never duplicate branches or worktrees, and never commit or push directly to a default branch (`main`/`master`). Run `scripts/gate-check.sh branch` before committing.
- **Never deploy automatically** (`deploy.automatic: false`).
- **Fix failures autonomously up to `fix_loop.max_attempts` (default `5`)**: Do **not** interrupt the user on attempts `1..max_attempts` for lint/test/build bugs inside the approved `spec.md` scope — diagnose root causes and fix them autonomously (never suppressing checks or skipping tests). Only pause early if a fix requires changing the approved `spec.md` design.
- **Ask & support bypass when `max_attempts` is reached**: When `fix_attempts` reaches `max_attempts` (default `5`), pause, explain every attempt, and ask the user what they think and whether to keep going. If the user says to keep going, record `fix_loop_bypassed: true` + `fix_loop_bypass_approved_by` in `progress.md` to bypass the attempt cap and finish fixing.
- **Never claim evidence passes without running the commands** and recording real output (and every autonomous fix applied) in `progress.md`.
- **Capture Before & After visual evidence on UI changes — NEVER commit media to Git**: Whenever `visual_change: true`, capture `Before` baseline screenshot(s) **before** modifying existing UI code, and `After` screenshot(s) (plus an animated `.gif`/`.webp` or short `.mp4`/`.webm` video when an animation, transition, or multi-step UI interaction changed) once green. Store all captures strictly inside gitignored `.adf/context/tasks/<task-id>/evidence/` — `pre-commit` blocks committing evidence media into the repo.

## Procedure

### Step 1 — Pre-Flight Gate Check & Enter Existing Isolated Worktree

1. Run `scripts/gate-check.sh gate1 <task-id>`. Abort if exit code is non-zero.
2. Read `.adf/context/tasks/<task-id>/spec.md`, `.adf/context/tasks/<task-id>/context.md`, `.adf/context/tasks/<task-id>/progress.md`, `config/repos.yaml`, `config/execution.yaml`, and `config/evidence.yaml`.
3. Enter the task's isolated Git worktree and branch recorded in `spec.md` (`worktree_path` and `branch_name`, created at kickoff by `.agents/skills/understand-and-plan/scripts/task_session.py`):
   - If the worktree or branch is not present yet (e.g. legacy task), run `.agents/skills/understand-and-plan/scripts/task_session.py activate --workspace <workspace> --task <task-id>` to create/attach it idempotently.
   - **Important**: In-flight working files (`.adf/context/`) stay in the main workspace root (gitignored); keep `ADF_CONTEXT_DIR` pointing to `<workspace>/.adf/context` so all working task artifacts stay in one place.
4. Run `scripts/gate-check.sh branch --branch <branch-name>` to confirm branch safety.
5. Ensure the planner ticket is in `issue_tracker.statuses.in_progress`, `spec.md` has `task_stage: IN_DEVELOPMENT`, and `progress.md` has `current_phase: develop-and-validate`, `repo`, `branch`, and `worktree_path`.

### Step 2 — Capture "Before" Visual Baseline (UI Tasks), Implement Solution & Automated Validation

1. **If `visual_change: true` and `visual_change_kind` is `existing_ui` or `animation_or_flow`** (unless brand-new UI with `no_prior_ui: true`):
   - **Before modifying product UI code**, boot/render the baseline UI inside the isolated worktree (using `commands.dev` / `preview_url` from `config/repos.yaml` or the project's dev/storybook/test preview) and capture `before-*.png` screenshot(s) (and a baseline clip if comparing motion) into `.adf/context/tasks/<task-id>/evidence/` via your browser / screenshot tool (Chrome DevTools MCP, Playwright, etc.).
   - Never stage or commit files from `.adf/context/tasks/<task-id>/evidence/` into the repository.
2. Work inside the task's isolated worktree (`worktree_path`), strictly following `spec.md` and the target repo's coding standards.
3. Add or update automated tests covering every acceptance criterion in `context.md` (including edge cases).
4. Run the repo's configured validation commands from `config/repos.yaml` (`install` if needed, `lint`, `test`, `build`). Do not invent commands when `repos.yaml` defines them.

### Step 3 — Autonomous Root-Cause Fix Loop (`max_attempts: 5` + User-Approved Bypass)

Evaluate whether lint, tests, build, and every acceptance criterion pass:

- **If anything fails**:
  1. Check `fix_attempts` and `fix_loop_bypassed` in `progress.md` against `fix_loop.max_attempts` in `config/execution.yaml` (default `5`).
     - `fix_attempts` counts consecutive root-cause fixes for the active failure; reset `fix_attempts` to `0` when a failure is resolved or an unrelated failure appears, while keeping the lifetime total in `total_fix_attempts`. Plain verification runs never consume an attempt.
  2. **While `fix_attempts < max_attempts` OR `fix_loop_bypassed: true`**:
     - Diagnose the **root cause** from logs/test output (never silence linters, weaken assertions, or skip tests).
     - *(Only if fixing the issue requires altering the approved architecture/scope in `spec.md`, pause to confirm the spec change with the user first.)*
     - Apply the fix **autonomously**, increment `fix_attempts` and `total_fix_attempts`, log the failure, root cause, fix applied, and re-test result in `progress.md` (`## Fix Loop Log`), and re-run validation until green.
  3. **If `fix_attempts >= max_attempts` AND `fix_loop_bypassed` is `false`**:
     - **PAUSE** and summarize for the user: what is failing, all `5` root-cause attempts tried so far, and your best assessment.
     - **Ask the user what they think and whether we should keep going with the fix.**
     - If the user confirms keeping going (with or without extra hints): set `fix_loop_bypassed: true` and `fix_loop_bypass_approved_by: "<user>"` in `progress.md`, log the bypass approval in **Approval & Audit Log**, and continue fixing autonomously until validation passes!

### Step 4 — Context Alignment Check, Local Commit(s) & Implementation Summary

Once automated validation is green:
1. **Context & Spec Alignment Check**:
   - Compare all implemented changes (including any autonomous fixes applied) against `.adf/context/tasks/<task-id>/context.md`, `.adf/context/tasks/<task-id>/spec.md`, and the target repo's uploaded `<context_dir>/` (`repo-context.md` / existing docs).
   - Verify the implementation aligns with the documented requirements and technical/business context. If substantial technical discoveries or user-approved adjustments occurred during development, update `.adf/context/tasks/<task-id>/context.md` (and `spec.md`) now and note any repo-wide context changes for `deliver`.
2. **Capture "After" & Motion Visual Evidence (when `visual_change: true`)**:
   - Render the updated UI at the exact same viewport/state(s) as the baseline and save `after-*.png` screenshot(s) into `.adf/context/tasks/<task-id>/evidence/`.
   - When `visual_change_kind: animation_or_flow` (or whenever an animation, transition, or multi-step UI interaction changed), also capture an animated `.gif`/`.webp` or short `.mp4`/`.webm` video in `.adf/context/tasks/<task-id>/evidence/`.
   - Keep all evidence media strictly inside `.adf/context/tasks/<task-id>/evidence/` (gitignored — never committed to the task branch).
3. **Local Commit(s) on Task Branch**:
   - Stage and create clean local Conventional Commit(s) inside the isolated worktree on `<branch-name>` for product/test changes only (never committing `.adf/context/` or visual evidence files, and never pushing to `origin` until Approval Gate 2 in `deliver`).
4. **Update `progress.md`**:
   - Fill **Implementation Summary**, **Files / Components Changed**, **Acceptance Criteria to Evidence Map**, **Validation & Test Results**, **Visual Evidence (Before / After / Motion)** (when `visual_change: true`), **Fix Loop Log** (recording every autonomous/bypassed fix so it can be reported clearly to the user at the end), and **Known Limitations**.
   - Update frontmatter booleans (`evidence.tests_passed`, `evidence.lint_passed`, `evidence.acceptance_criteria_checked`, `visual_evidence.captured`, `visual_evidence.before_files`, `visual_evidence.after_files`, `visual_evidence.motion_files`, plus `optional_evidence`).

### Step 5 — Optional Manual User Testing

- Check `user_testing_required` in `progress.md`:
  - **If `false`**: keep `user_testing_status: NOT_REQUIRED` and proceed directly to Step 6.
  - **If `true`**: set `user_testing_status: PENDING`, present clear environment instructions and numbered manual test steps (along with a summary of any autonomous fixes applied so far), and **STOP and wait** for the user's verdict (`PASSED` or `FAILED` — if `FAILED`, loop back through Step 3).

### Step 6 — Deterministic Evidence Gate & Automatic Handoff to `deliver`

1. Run:
   ```bash
   .agents/skills/develop-and-validate/scripts/check-evidence.sh <task-id>
   ```
2. As soon as `check-evidence.sh` exits `0` (`EVIDENCE CHECK PASS`):
   - Update `progress.md` `current_phase: deliver` and update `spec.md` `task_stage: DELIVERING` via `.agents/skills/understand-and-plan/scripts/task_session.py set-stage --workspace <workspace> --task <task-id> --stage DELIVERING`.
   - **Immediately continue into the `deliver` skill** in the same turn without waiting for a separate prompt.
