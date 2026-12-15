---
name: develop-and-validate
description: Create a task branch/worktree, implement the approved spec, handle user testing and the root-cause fix loop within retry limits, and record required evidence in progress.md.
---

# develop-and-validate (Phase 3 — Develop and Validate)

Use this skill only **after** Approval Gate 1 has passed in `understand-and-plan`, or when re-entering development from `deliver` to address PR review feedback.

## Hard Rules

- **Verify Gate 1 first**: run `scripts/gate-check.sh gate1 <task-id>` before touching any product code. If it fails, stop and return to `understand-and-plan`.
- **Never commit or push directly to a repo's default branch** (`main`/`master`). Run `scripts/gate-check.sh branch` before committing.
- **Never deploy automatically** (`deploy.automatic: false`).
- **Always propose root-cause fixes before applying them** during the fix loop, and **stop immediately** if `fix_attempts` reaches `fix_loop.max_attempts` in `config/execution.yaml`.
- **Never claim evidence passes without running the commands** and recording actual output in `progress.md`.

## Procedure

### Step 1 — Pre-Flight Checks & Branch / Worktree Setup

1. Run `scripts/gate-check.sh gate1 <task-id>`. Abort if exit code is non-zero.
2. Read `context/tasks/<task-id>/spec.md`, `context/tasks/<task-id>/progress.md`, `config/repos.yaml`, `config/execution.yaml`, and `config/evidence.yaml`.
3. Create (or resume) the task branch in the target repo using `branch_name` from `spec.md` (derived from `branch_pattern` in `config/repos.yaml`):
   - If `git.use_worktrees: true` in `config/execution.yaml` and a worktree does not yet exist:
     ```bash
     git -C <repo-path> worktree add -b <branch-name> <repo-path>/.claude/worktrees/<task-id> <base-branch>
     ```
   - **Important**: Gitignored files (`context/`) are not copied into new worktrees. Keep `ADF_CONTEXT_DIR` pointing back to the original workspace `context/` directory so all task artifacts stay in one place.
   - If `git.use_worktrees: false`, create/checkout `<branch-name>` directly from `<base-branch>`.
4. Run `scripts/gate-check.sh branch --branch <branch-name>` to confirm branch safety.
5. Update `context/tasks/<task-id>/progress.md`: set `current_phase: develop-and-validate`, `repo`, `branch`, and `worktree_path`.

### Step 2 — Develop Solution

1. Implement the changes strictly following `spec.md` and the target repo's coding standards and conventions.
2. Add or update automated tests covering every acceptance criterion in `context.md` (including relevant edge cases).
3. Run the repo's configured validation commands from `config/repos.yaml` (`install` if needed, `lint`, `test`, `build`). Do not invent commands when `repos.yaml` defines them.
4. Check every acceptance criterion against the actual implementation and test output.

### Step 3 — Implementation Complete Summary

Update `context/tasks/<task-id>/progress.md` with:
- **Implementation Summary** and **Files / Components Changed**.
- **Acceptance Criteria to Evidence Map** (mapping each AC to concrete test/command output or observation).
- **Validation & Test Results** (exact commands, Pass/Fail/Skipped, environment).
- **Known Limitations & Unvalidated Items** (be explicit about anything that could not be verified locally).
- Update frontmatter booleans (`evidence.tests_passed`, `evidence.lint_passed`, `evidence.acceptance_criteria_checked`, plus any `optional_evidence` collected).

### Step 4 — User Testing Branch (`Does this task need user input?`)

- Check `user_testing_required` in `progress.md` (and `spec.md`):
  - **If `false`**: keep `user_testing_status: NOT_REQUIRED` and proceed to Step 5.
  - **If `true`**:
    1. Set `user_testing_status: PENDING` in `progress.md`.
    2. Present clear environment instructions and numbered manual test steps to the user.
    3. **STOP and wait** for the user to run the tests and report back.
    4. Record the observed result in `progress.md` and set `user_testing_status` to `PASSED` or `FAILED`.

### Step 5 — Validate Acceptance Criteria & Fix Loop

Evaluate whether the solution works, satisfies every acceptance criterion, and passes user testing (if required):

- **If anything failed** (lint, tests, build, acceptance criteria, user testing, or PR review comments):
  1. Check `fix_attempts` in `progress.md` against `fix_loop.max_attempts` in `config/execution.yaml` (default `3`). `fix_attempts` counts consecutive approved fixes for the current failure; reset it to 0 when a new, unrelated failure appears or the failure is resolved, and keep the lifetime count in `total_fix_attempts`. Plain test runs that pass or only confirm a fix never consume an attempt.
  2. **If `fix_attempts >= max_attempts`**: **STOP immediately**, summarize every attempt and remaining blocker, and ask the user for guidance.
  3. Otherwise (**Gather Information and Fix**):
     - Review the failure logs/feedback and identify the **root cause** (do not suppress checks or skip tests to turn green).
     - **Propose the specific adjustments** to the user and get approval before editing.
     - Apply the approved fix, increment `fix_attempts` in `progress.md`, log the attempt in **Fix Loop Log**, and loop back to Step 2/3 to re-run validation.

### Step 6 — Deterministic Evidence Check

1. Run:
   ```bash
   .agents/skills/develop-and-validate/scripts/check-evidence.sh <task-id>
   ```
2. Only when `check-evidence.sh` exits `0` (`EVIDENCE CHECK PASS`), update `progress.md` `current_phase: deliver` and hand off to the `deliver` skill.
