# Readiness Gate & `WAITING_FOR_INFO` (`Blocked` / `Waiting`) Reference

Use this checklist during Step 4 of `understand-and-plan` before completing `spec.md`.

## Strict Materiality Filter — What Counts as Missing Info?

**Only** flag missing information when guessing could build the wrong feature, break a contract, or create a security/business bug:
- **Outcome-changing business rules**: Calculations, eligibility, workflows, or user-visible behaviors that have multiple contradictory interpretations.
- **Unspecified external contracts**: Public API payloads, database schema/migration behavior, error codes, or backward-compatibility requirements.
- **Security, auth, or compliance**: Permissions/RBAC, PII handling, data retention, or trust boundaries left undefined.
- **Hard blocking dependencies**: Required upstream services, credentials/environments, or blocking tickets that do not exist yet.
- **Absent or untestable Acceptance Criteria**: No way to verify whether the story succeeded.

## Never Interrupt or Block Over Non-Outcome Details

Do **not** mark a task missing info or ask questions about items that do not alter the development outcome:

| Resolve Automatically Using Repo Conventions *(do not block)* | Must Clarify or Move to `Blocked` / `Waiting` |
|---|---|
| Internal file/folder placement, helper/function naming, or test layout following existing repo patterns | Core business logic, pricing/settlement rules, or visible user workflows |
| Conventional Branch prefix (`feature/`, `bugfix/`, `hotfix/`, `release/`, `chore/`) and worktree setup | Authentication, authorization, secrets, PII, or compliance rules |
| Running the repo's configured `install` / `lint` / `test` / `build` commands | Breaking API, event, or database schema contracts |
| Minor internal implementation choices covered by existing architecture or ADRs | Unresolved external service integrations or SLA thresholds |

## Executing the `WAITING_FOR_INFO` (`Blocked` / `Waiting`) Path

When the user confirms we need to wait for an answer from the task owner / PM:
1. Identify the **task owner / reporter / PM** from the ticket metadata (confirming with the user if unclear).
2. Draft and post a concise comment on the planner ticket that:
   - **Tags/mentions the task owner / PM** (`@owner` using the planner's native mention format) so they are notified.
   - States briefly what decision is needed and lists numbered, concrete question(s).
3. Transition the planner ticket to **Blocked** or **Waiting** (using `issue_tracker.statuses.on_hold` from `config/providers.yaml`, depending on the planner).
4. Update the single `context/tasks/<task-id>/spec.md`:
   - Set `task_stage: WAITING_FOR_INFO`, `tracker_status`, `tagged_owner`, and `blocking_questions`.
   - Record the comment link/timestamp and questions under `## Blocking Questions & Tracker Thread`.
5. Record the On Hold details in `context/tasks/<task-id>/context.md` with `readiness: ON_HOLD`, and **stop** without editing product code.

## Resuming From `WAITING_FOR_INFO`

Whenever the user runs the task again while `spec.md` has `task_stage: WAITING_FOR_INFO`:
1. Fetch the latest comments on the planner ticket and check whether every question in `spec.md` was answered.
2. **If answered**: summarize the answer, transition the planner ticket **back to `issue_tracker.statuses.in_progress`**, record the answer in `spec.md`, move `task_stage` forward (`PLANNING` → `AWAITING_GATE_1`), set `context.md` `readiness: READY`, and present Approval Gate 1.
3. **If still unanswered**: remind the user that the question tagged to `<tagged_owner>` is still waiting for an answer in the planner, and ask whether **they already know what to do** or want to keep waiting. If they provide the direction to proceed, move the planner ticket back to `in_progress`, update `spec.md` and `context.md`, and continue!
