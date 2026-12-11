# Readiness Gate & `ON HOLD` Reference

Use this checklist during Step 4 of `understand-and-plan` before setting `readiness: READY`.

## When a Task Is NOT Ready

Flag missing information whenever any of these is unclear:
- **Acceptance Criteria (DoD)** are absent, contradictory, or untestable.
- **Business rules or edge cases** have multiple valid interpretations that change user-visible behavior.
- **API / data contracts** (payload shape, schema migration, error codes, backward compatibility) are unspecified.
- **Security, permissions, or compliance requirements** are ambiguous.
- **Blocking dependencies** (upstream tickets, missing endpoints, unprovisioned environments) are unresolved.

## Safe vs. Unsafe Assumptions

| Safe to Propose as Explicit Assumption *(still requires user approval)* | Never Assume Silently *(must ask or put ON HOLD)* |
|---|---|
| Local code structure, helper naming, or test organization following existing repo patterns | Business logic, pricing/billing rules, or user-facing behavior |
| Branch name derived from `config/repos.yaml` `branch_pattern` | Auth, access control, PII/data retention, or security rules |
| Using existing repo lint/test commands | Breaking API or database schema changes |
| Minor UI copy/formatting when design guidelines already define it | External integrations or SLA/performance targets |

## Executing the `ON HOLD` Path

When the user confirms the gap must be answered by the PM / Product Owner:
1. Draft a concise, polite tracker comment listing:
   - What is missing and why it blocks implementation.
   - Numbered, specific questions (with proposed options where helpful).
2. Confirm the comment text and PM/PO assignee with the user before mutating the tracker.
3. Post the comment, transition the ticket to `issue_tracker.statuses.on_hold` (from `config/providers.yaml`), and assign to the PM/PO.
4. Record the comment link, status, assignee, and reason in `context/tasks/<task-id>/context.md` with `readiness: ON_HOLD`.
5. Stop — do not draft `spec.md` or create a branch.
