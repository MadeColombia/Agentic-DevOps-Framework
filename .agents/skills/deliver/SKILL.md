---
name: deliver
description: Run the selective user-approved 9-point documentation review, pass Approval Gate 2, open the PR, post the full spec & findings as a PR comment, update the issue tracker, and handle post-deliver review loops.
---

# deliver (Phase 4 — Deliver)

Use this skill after `develop-and-validate` passes `check-evidence.sh`, or when handling PR review comments on an open task PR.

## Hard Rules

- **Verify evidence first**: run `.agents/skills/develop-and-validate/scripts/check-evidence.sh <task-id>` before preparing delivery.
- **Run Review & Documentation BEFORE Approval Gate 2 and PR creation** (ADR-0002) so any user-approved repository documentation updates ship inside the same PR.
- **Specs never upload into the repository**: Keep `spec.md` strictly inside gitignored `.adf/context/tasks/<task-id>/`. Once the PR is opened, post the full sanitized spec, findings, autonomous fixes, and things to keep in mind as a **comment on the PR** (`scripts/render_pr_spec_comment.py`).
- **Visual evidence never commits into the repository (PR-only)**: When `visual_change: true`, Before/After screenshots, animations, and short videos stay strictly inside gitignored `.adf/context/tasks/<task-id>/evidence/` and are attached **directly to the Pull Request** (`scripts/attach_pr_visual_evidence.py`: native PR Attachments REST API on Azure DevOps; authenticated browser upload to `user-attachments` on GitHub). Whenever automatic attachment is not possible (e.g., no authenticated browser tool available on GitHub or missing Azure DevOps attachment permissions), **explicitly inform the user** with clickable local paths to `.adf/context/tasks/<task-id>/evidence/` so they can attach the files to the PR themselves.
- **Every documentation change requires explicit user approval**: Not every task needs doc or `repo-context.md` changes. Only propose updates when a change is important or would leave existing docs out of date — **always ask the user first** before editing repo docs, `repo-context.md`, Confluence, or Azure Wiki. If any changes happen past the `deliver` phase, you must also **get user approval** to either **erase/revert** those doc changes or **apply a new update**.
- **Stop at Approval Gate 2**: never push or open a PR until the user explicitly approves the PR preview and `scripts/gate-check.sh gate2 <task-id>` exits `0`.
- **Never deploy automatically** (`deploy.automatic: false`) and never merge a PR without explicit user direction.
- Keep all Git and tracker operations provider-neutral via `config/providers.yaml` and `references/provider-delivery.md`.

## Procedure

### Step 1 — Pre-Flight Evidence Check

1. Run `.agents/skills/develop-and-validate/scripts/check-evidence.sh <task-id>`. If it fails, return to `develop-and-validate`.
2. Read `config/providers.yaml`, `config/repos.yaml`, `config/execution.yaml`, `.adf/context/tasks/<task-id>/context.md`, `.adf/context/tasks/<task-id>/spec.md`, and `.adf/context/tasks/<task-id>/progress.md`.
3. Update `progress.md` `current_phase: deliver` and `spec.md` `task_stage: DELIVERING`.

### Step 2 — Selective Repo Context & 9-Point Documentation Review (User-Approved Only)

Consult `references/doc-impact-checklist.md` and `references/provider-delivery.md`:
1. **Evaluate Materiality Across Repo Context & All 9 Impact Areas**:
   - Inspect `git diff <base-branch>...HEAD` inside the task's isolated worktree against `.adf/context/tasks/<task-id>/context.md`, `spec.md`, `<worktree>/<context_dir>/repo-context.md`, repo Markdown docs, and any configured external documentation (`Confluence`, `Azure Wiki`) across all **9 documentation impact areas**:
     - Architecture, User behavior, APIs, Configuration, Business rules, Security behavior, Deployment process, Developer instructions, and Operational procedures.
   - **Not all tasks require doc updates**: If the task is a routine fix or internal change that does **not** introduce important new behavior or leave any existing doc / `repo-context.md` out of date, do **not** touch documentation — simply record `"No doc changes required"` with a brief rationale.
2. **Ask User & Apply Approved Document Updates Only**:
   - Whenever the task introduces something important or would leave one or more docs (`repo-context.md`, repo Markdown docs, Confluence pages, or Azure Wiki pages) **out of date**:
     1. Present the affected document(s) / page(s) to the user, explain *why* each would be out of date, and show a concise summary/draft of the proposed update.
     2. **Ask the user if they want to update the doc(s) so they stay up to date** — and **wait for explicit user approval** (the user may approve all, select specific docs, adjust wording, or decline).
     3. Apply updates **only** to the documents explicitly approved by the user, committing approved repo doc / `repo-context.md` edits onto the task branch and recording each updated doc/page + its pre-edit baseline commit SHA or page version/revision in `progress.md` (`## Approved Documentation Updates` and **Approval & Audit Log**).
3. If approved doc edits touched linted/tested files, re-run the repo's lint/test checks and confirm `check-evidence.sh` still passes.

### Step 3 — Prepare PR Preview, Spec Comment Preview & Approval Gate 2 (`before_pr`)

1. Draft the PR title and body:
   - When `visual_change: true`, render the PR's `## Visual Evidence (Before / After)` preview table from `.adf/context/tasks/<task-id>/evidence/` (without committing any media files):
     ```text
     <workspace>/.adf/venv/bin/python .agents/skills/deliver/scripts/attach_pr_visual_evidence.py --workspace <workspace> --task <task-id> --mode preview
     ```
   - Use the target repo's `pr_template` from `config/repos.yaml` when present, ensuring every field from `templates/pr-description.md` is covered (task reference, summary, AC covered, testing performed & evidence, `Before / After` visual evidence when `visual_change: true`, 9-point doc review summary, known limitations, technical notes).
   - Otherwise render `templates/pr-description.md`.
2. Render the **PR Full Spec, Findings & Things to Keep in Mind Comment** from `.adf/context/tasks/<task-id>/` (without writing any spec file into the repo):
   ```text
   <workspace>/.adf/venv/bin/python .agents/skills/deliver/scripts/render_pr_spec_comment.py --workspace <workspace> --task <task-id>
   ```
3. Present to the user:
   - Target repo, base branch, head branch, isolated worktree path, and commit summary.
   - Full PR title and PR description (plus local `.adf/context/tasks/<task-id>/evidence/` links when `visual_change: true` so the user can review the captured `Before` / `After` screenshots or short video).
   - Full **PR Spec & Findings Comment** (including technical design, findings, **every autonomous / bypassed fix applied during development**, risks, limitations, and things for reviewers to keep in mind).
   - User-approved documentation/repo-context updates included (or `"None required"`), plus verified evidence summary.
4. **STOP and wait for explicit user approval (Approval Gate 2).**
   - If the user asks for edits, adjust and re-present.
5. Only after explicit approval:
   - Set `approval_gate_2: APPROVED`, `gate_2_approved_by: "<user>"`, and `gate_2_approved_at: "<ISO-8601 UTC>"` in `progress.md`, and append a Gate 2 row to **Approval & Audit Log**.
   - Run `scripts/gate-check.sh gate2 <task-id>` and verify exit code `0`.

### Step 4 — Push Branch, Create PR, Attach Visual Evidence (PR-Only), Post Full Spec Comment & Erase Worktree

Using `references/provider-delivery.md` for `git.type` (`github` or `azure-devops`):
1. Run `scripts/gate-check.sh branch --branch <branch-name>` and push the task branch to `origin` (verifying zero `.adf/` or evidence media files were staged or committed).
2. Open the Pull Request (honoring `git.pr_draft_default` in `config/providers.yaml`).
3. **If `visual_change: true`, attach Before / After screenshots & animation/short video directly to the PR (zero Git commits)**:
   - **Azure DevOps (`git.type: azure-devops`)**:
     1. Run:
        ```text
        <workspace>/.adf/venv/bin/python .agents/skills/deliver/scripts/attach_pr_visual_evidence.py --workspace <workspace> --task <task-id> --mode attach-ado --pr-id <pr-id> --json
        ```
     2. If `"status": "ATTACHED"`, update the PR description (`az repos pr update` or Azure DevOps MCP) with the returned `"pr_markdown"` so the `Before / After` images and video link(s) render directly on the PR Overview tab.
     3. If `"status": "USER_ACTION_REQUIRED"`, try browser-tool upload if available; otherwise update the PR description with `"pr_markdown"` placeholders and **explicitly display `"user_notice"` to the user** so they can attach the local files themselves.
   - **GitHub (`git.type: github`)**:
     1. If an authenticated browser tool (e.g., Chrome DevTools MCP / Playwright signed into GitHub) is available, upload each file in `.adf/context/tasks/<task-id>/evidence/` via the PR description's file attachment input on the open PR page to obtain `https://github.com/user-attachments/assets/<uuid>` URLs, then run:
        ```text
        <workspace>/.adf/venv/bin/python .agents/skills/deliver/scripts/attach_pr_visual_evidence.py --workspace <workspace> --task <task-id> --mode record-urls --url <file>=<https-url> ... --json
        ```
        and update the PR body (`gh pr edit <num> --body ...` or GitHub MCP) with the rendered `"pr_markdown"`.
     2. If **no authenticated browser tool is available**, run:
        ```text
        <workspace>/.adf/venv/bin/python .agents/skills/deliver/scripts/attach_pr_visual_evidence.py --workspace <workspace> --task <task-id> --mode fallback --reason "No authenticated browser tool available to upload GitHub user-attachments" --json
        ```
        ensure the PR body includes the `"pr_markdown"` drop-slots, and **explicitly inform the user** with clickable links to every file in `.adf/context/tasks/<task-id>/evidence/` so they can drag-and-drop them into the PR directly.
4. **Post the Full Spec, Findings & Things to Keep in Mind as a Comment on the PR** (when `specs.post_pr_comment: true` in `config/execution.yaml`), and clean up any expired completed local `.adf/context/tasks/` folders older than `specs.local_retention_days`:
   ```text
   <workspace>/.adf/venv/bin/python .agents/skills/deliver/scripts/render_pr_spec_comment.py --workspace <workspace> --task <task-id> --prune-local --json
   ```
5. **Erase the task's isolated `.adf/worktrees/<repo>/<task-id>` worktree** now that the branch is pushed and the full spec comment is live on the PR (keeping `.adf/context/tasks/<task-id>/` and its `evidence/` files intact so any manual drag-and-drop links remain available):
   ```text
   <workspace>/.adf/venv/bin/python .agents/skills/understand-and-plan/scripts/task_session.py cleanup-worktree --workspace <workspace> --task <task-id>
   ```
6. Record the PR URL and head commit SHA in `progress.md` (frontmatter keys `pr_url` and `head_commit_sha`, which the read-only dashboard displays).

### Step 5 — Update Issue Tracker (`TASK DELIVERED AND READY FOR REVIEW`)

Using `references/provider-delivery.md` for `issue_tracker.type`:
1. Render the delivery update using `templates/tracker-update.md` (branch, commit SHA, PR link, implementation summary, AC covered, test results & environment, relevant evidence, documentation links, known limitations).
2. Post the delivery update comment to the issue tracker task.
3. Transition the task status to `issue_tracker.statuses.ready_for_review` from `config/providers.yaml`.
4. Set `progress.md` `current_phase: completed` and update `spec.md` (`task_stage: COMPLETED`, `tracker_status: "<ready_for_review>"` via `.agents/skills/understand-and-plan/scripts/task_session.py set-stage --workspace <workspace> --task <task-id> --stage COMPLETED --tracker-status "<ready_for_review>"`).
5. Present the final summary to the user — including the PR link, planner status transition, context/doc alignment result, **every autonomous or bypassed fix applied during the fix loop**, and (when `visual_evidence.pr_attachment_status == "USER_ACTION_REQUIRED"`) a **clear manual-attachment reminder with clickable local paths to `.adf/context/tasks/<task-id>/evidence/`**.

### Step 6 — Post-Deliver Changes & PR Review Feedback Loop *(with User-Approved Doc Erase or Re-Update)*

Whenever the user asks to address PR review comments — or **any changes happen past the initial `deliver` phase**:
1. Fetch open review comments/threads using `references/provider-delivery.md` (if driven by PR feedback).
2. Transition the planner ticket back to `issue_tracker.statuses.in_progress` and update `spec.md` `task_stage: IN_DEVELOPMENT`.
3. Summarize each comment or post-deliver adjustment in `progress.md` (Approval & Audit Log), reset `approval_gate_2: PENDING` and `current_phase: develop-and-validate`, and re-activate the task's isolated worktree from `origin/<branch-name>` via `.agents/skills/understand-and-plan/scripts/task_session.py activate --workspace <workspace> --task <task-id>` (never duplicating the branch or spec).
4. Hand off to `develop-and-validate` to apply fixes, re-run tests, verify context alignment, and pass `check-evidence.sh`.
5. **Reconcile Previously Updated Documents (Erase or Re-Update — User Approval Required)**:
   - Inspect every entry in `progress.md` → `## Approved Documentation Updates` (plus all configured doc sources) against the new post-deliver diff:
     - **Erase / Revert**: If a feature, behavior, or decision documented earlier was removed or rolled back, propose **erasing/reverting** those changes from the document(s) using the recorded baseline commit/version.
     - **Re-Update**: If the implementation, contract, or behavior changed further, propose **another update** so the document(s) stay accurate.
     - **New Doc Impact**: If the post-deliver change newly leaves another doc out of date, propose updating it.
   - **Present every proposed doc erasure or re-update to the user and wait for explicit user approval** before modifying or reverting any repo doc, `repo-context.md`, Confluence page, or Azure Wiki page. Record the approved action (`Erased` or `Re-updated`) in `## Approved Documentation Updates`.
6. Pass Approval Gate 2 for the updated diff, push the follow-up commit(s), post/update the PR spec & findings comment (`scripts/render_pr_spec_comment.py`) if the design or findings changed, run `task_session.py cleanup-worktree --workspace <workspace> --task <task-id>` again once pushed, and update the PR and planner back to `ready_for_review` / `COMPLETED`.
