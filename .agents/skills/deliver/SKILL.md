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
2. Read `config/providers.yaml`, `config/repos.yaml`, `config/execution.yaml`, `context/tasks/<task-id>/spec.md`, and `context/tasks/<task-id>/progress.md`.
3. Update `progress.md` `current_phase: deliver`.

### Step 2 — Review & Documentation (9-Point Impact Check)

Consult `references/doc-impact-checklist.md`:
1. Inspect the full diff (`git diff <base-branch>...HEAD`) against all **9 impact areas**:
   - Architecture
   - User behavior
   - APIs
   - Configuration
   - Business rules
   - Security behavior
   - Deployment process
   - Developer instructions
   - Operational procedures
2. Update any impacted repository docs on the task branch and record links/paths (or explicitly record "No doc changes required" with brief rationale).
3. **Spec promotion**: if `specs.promote_on_deliver: true` in `config/execution.yaml`, copy the approved `spec.md` into `<specs.directory>/<task-id>-<slug>.md` (removing local pending-gate notes) and include it in the commit.
4. If doc or spec edits touched code/linted files, re-run the repo's lint/test checks and confirm `check-evidence.sh` still passes.

### Step 3 — Prepare PR Preview & Approval Gate 2 (`before_pr`)

1. Draft the PR title and body:
   - Use the target repo's `pr_template` from `config/repos.yaml` when present, ensuring every field from `templates/pr-description.md` is covered (task reference, summary, AC covered, testing performed & evidence, 9-point doc review summary, known limitations, technical notes).
   - Otherwise render `templates/pr-description.md`.
2. Present to the user:
   - Target repo, base branch, head branch, and commit summary.
   - Full PR title and PR description.
   - Documentation/spec updates included.
   - Verified evidence summary from `progress.md`.
3. **STOP and wait for explicit user approval (Approval Gate 2).**
   - If the user asks for edits, adjust and re-present.
4. Only after explicit approval:
   - Set `approval_gate_2: APPROVED`, `gate_2_approved_by: "<user>"`, and `gate_2_approved_at: "<ISO-8601 UTC>"` in `progress.md`, and append a Gate 2 row to **Approval & Audit Log**.
   - Run `scripts/gate-check.sh gate2 <task-id>` and verify exit code `0`.

### Step 4 — Push Branch & Create PR

Using `references/provider-delivery.md` for `git.type` (`github` or `azure-devops`):
1. Run `scripts/gate-check.sh branch --branch <branch-name>` and push the task branch to `origin`.
2. Open the Pull Request (honoring `git.pr_draft_default` in `config/providers.yaml`).
3. Record the PR URL and head commit SHA in `progress.md` (frontmatter keys `pr_url` and `head_commit_sha`, which the read-only dashboard displays).

### Step 5 — Update Issue Tracker (`TASK DELIVERED AND READY FOR REVIEW`)

Using `references/provider-delivery.md` for `issue_tracker.type`:
1. Render the delivery update using `templates/tracker-update.md` (branch, commit SHA, PR link, implementation summary, AC covered, test results & environment, relevant evidence, documentation links, known limitations).
2. Post the delivery update comment to the issue tracker task.
3. Transition the task status to `issue_tracker.statuses.ready_for_review` from `config/providers.yaml`.
4. Set `progress.md` `current_phase: completed` and present the final summary to the user.

### Step 6 — PR Review Feedback Loop *(re-entry when reviewers comment)*

When the user asks to address PR review comments:
1. Fetch open review comments/threads using `references/provider-delivery.md`.
2. Summarize each comment and proposed fix in `progress.md` (Approval & Audit Log).
3. Reset `approval_gate_2: PENDING` and `current_phase: develop-and-validate` in `progress.md`.
4. Hand off to `develop-and-validate` to apply approved fixes, re-run tests, and pass `check-evidence.sh`.
5. Return to Step 2 (`deliver`) to re-check documentation impact, pass Approval Gate 2 for the updated diff, push the follow-up commit(s), and reply/update the PR and issue tracker.
