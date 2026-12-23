---
name: deliver
description: Run the 9-point documentation review and spec promotion, pass Approval Gate 2, open the PR, update the issue tracker, and handle PR review feedback loops.
---

# deliver (Phase 4 — Deliver)

Use this skill after `develop-and-validate` passes `check-evidence.sh`, or when handling PR review comments on an open task PR.

## Hard Rules

- **Verify evidence first**: run `.agents/skills/develop-and-validate/scripts/check-evidence.sh <task-id>` before preparing delivery.
- **Run Review & Documentation BEFORE Approval Gate 2 and PR creation** (ADR-0002) so documentation and promoted specs ship inside the same PR.
- **Stop at Approval Gate 2**: never push or open a PR until the user explicitly approves the PR preview and `scripts/gate-check.sh gate2 <task-id>` exits `0`.
- **Never deploy automatically** (`deploy.automatic: false`) and never merge a PR without explicit user direction.
- Keep all Git and tracker operations provider-neutral via `config/providers.yaml` and `references/provider-delivery.md`.

## Procedure

### Step 1 — Pre-Flight Evidence Check

1. Run `.agents/skills/develop-and-validate/scripts/check-evidence.sh <task-id>`. If it fails, return to `develop-and-validate`.
2. Read `config/providers.yaml`, `config/repos.yaml`, `config/execution.yaml`, `.adf/context/tasks/<task-id>/context.md`, `.adf/context/tasks/<task-id>/spec.md`, and `.adf/context/tasks/<task-id>/progress.md`.
3. Update `progress.md` `current_phase: deliver` and `spec.md` `task_stage: DELIVERING`.

### Step 2 — Repo Context Update, 9-Point Documentation Review, Spec Upload & 6-Month Cleanup

Consult `references/doc-impact-checklist.md`:
1. **Repo Context Alignment Layer**:
   - Inspect `git diff <base-branch>...HEAD` inside the task's isolated worktree against `.adf/context/tasks/<task-id>/context.md`, `spec.md`, and the repo's uploaded `<context_dir>/` (from `config/repos.yaml` — adapts to existing `docs/` if the repo already has docs, or `context/` if not).
   - If the task introduced substantial architectural, API, or domain changes (or if `<worktree>/<context_dir>/repo-context.md` does not exist yet), create or update `<worktree>/<context_dir>/repo-context.md` so shared repo context stays current in Git for all developers and LLMs.
2. Inspect the diff against all **9 documentation impact areas**:
   - Architecture
   - User behavior
   - APIs
   - Configuration
   - Business rules
   - Security behavior
   - Deployment process
   - Developer instructions
   - Operational procedures
3. Update any impacted repository docs on the task branch and record links/paths (or explicitly record "No doc changes required" with brief rationale).
4. **Publish Completed Spec & Run 6-Month Spec Cleanup (`scripts/prune_specs.py`)**:
   - Run `scripts/prune_specs.py` inside the task's isolated worktree (`--apply`) to:
     1. Publish the clean completed spec from `.adf/context/tasks/<task-id>/spec.md` into `<worktree>/<specs_dir>/<task-id>.md` (reusing `<context_dir>/specs/` if it already exists, or creating `specs/` inside `<context_dir>/`).
     2. Delete any `COMPLETED` specs in `<worktree>/<specs_dir>/` older than `specs.retention_days` (default `180` days = 6 months) via `git rm` — **saving zero archive files in the repo** — and capture the returned `pr_comment_markdown` so you can show deleted specs at Gate 2 and post a comment on the PR once opened:
     ```text
     <workspace>/.adf/venv/bin/python .agents/skills/deliver/scripts/prune_specs.py --workspace <workspace> --repo <repo-name> --checkout <worktree-path> --publish-task <task-id> --apply
     ```
   - Stage and commit the updated repo context, docs, published spec, and any >6-month spec deletions onto the task branch.
5. If doc or spec edits touched code/linted files, re-run the repo's lint/test checks and confirm `check-evidence.sh` still passes.

### Step 3 — Prepare PR Preview & Approval Gate 2 (`before_pr`)

1. Draft the PR title and body:
   - Use the target repo's `pr_template` from `config/repos.yaml` when present, ensuring every field from `templates/pr-description.md` is covered (task reference, summary, AC covered, testing performed & evidence, 9-point doc review summary, known limitations, technical notes).
   - Otherwise render `templates/pr-description.md`.
2. Present to the user:
   - Target repo, base branch, head branch, isolated worktree path, and commit summary.
   - Full PR title and PR description.
   - Documentation/repo-context updates, uploaded spec path (`<specs_dir>/<task-id>.md`), and any >6-month-old specs deleted during retention cleanup.
   - Verified evidence summary **and a clear summary of all autonomous / bypassed fixes applied during development** (from `progress.md` `Fix Loop Log`) so the user has full visibility into every fix made.
3. **STOP and wait for explicit user approval (Approval Gate 2).**
   - If the user asks for edits, adjust and re-present.
4. Only after explicit approval:
   - Set `approval_gate_2: APPROVED`, `gate_2_approved_by: "<user>"`, and `gate_2_approved_at: "<ISO-8601 UTC>"` in `progress.md`, and append a Gate 2 row to **Approval & Audit Log**.
   - Run `scripts/gate-check.sh gate2 <task-id>` and verify exit code `0`.

### Step 4 — Push Branch & Create PR

Using `references/provider-delivery.md` for `git.type` (`github` or `azure-devops`):
1. Run `scripts/gate-check.sh branch --branch <branch-name>` and push the task branch to `origin`.
2. Open the Pull Request (honoring `git.pr_draft_default` in `config/providers.yaml`).
3. **If `scripts/prune_specs.py` deleted any expired specs (`deleted_repo_specs` non-empty)**: post `pr_comment_markdown` as a comment on the newly opened Pull Request so reviewers and teammates see which >6-month-old specs were cleaned up (nothing extra is saved in the repo).
4. Record the PR URL and head commit SHA in `progress.md` (frontmatter keys `pr_url` and `head_commit_sha`, which the read-only dashboard displays).

### Step 5 — Update Issue Tracker (`TASK DELIVERED AND READY FOR REVIEW`)

Using `references/provider-delivery.md` for `issue_tracker.type`:
1. Render the delivery update using `templates/tracker-update.md` (branch, commit SHA, PR link, implementation summary, AC covered, test results & environment, relevant evidence, documentation links, known limitations).
2. Post the delivery update comment to the issue tracker task.
3. Transition the task status to `issue_tracker.statuses.ready_for_review` from `config/providers.yaml`.
4. Set `progress.md` `current_phase: completed` and update `spec.md` (`task_stage: COMPLETED`, `tracker_status: "<ready_for_review>"` via `.agents/skills/understand-and-plan/scripts/task_session.py set-stage --workspace <workspace> --task <task-id> --stage COMPLETED --tracker-status "<ready_for_review>"`), keeping the isolated Git worktree intact on disk until the PR is merged in case review feedback arrives.
5. Present the final summary to the user — including the PR link, planner status transition, context/doc alignment result, and **every autonomous or bypassed fix applied during the fix loop**.

### Step 6 — PR Review Feedback Loop *(re-entry when reviewers comment)*

When the user asks to address PR review comments:
1. Fetch open review comments/threads using `references/provider-delivery.md`.
2. Transition the planner ticket back to `issue_tracker.statuses.in_progress` and update `spec.md` `task_stage: IN_DEVELOPMENT`.
3. Summarize each comment and root-cause fix in `progress.md` (Approval & Audit Log), reset `approval_gate_2: PENDING` and `current_phase: develop-and-validate`, and re-enter the task's existing isolated worktree (never duplicating the branch or spec).
4. Hand off to `develop-and-validate` to apply fixes, re-run tests, verify context alignment, and pass `check-evidence.sh`.
5. Return to Step 2 (`deliver`) to re-check documentation/context impact, pass Approval Gate 2 for the updated diff, push the follow-up commit(s), and update the PR and planner back to `ready_for_review` / `COMPLETED`.
