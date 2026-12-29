---
task_id: ""
title: ""
task_stage: PLANNING # PLANNING | WAITING_FOR_INFO | AWAITING_GATE_1 | IN_DEVELOPMENT | DELIVERING | COMPLETED
tracker_status: ""
tagged_owner: ""
blocking_questions: []
repo: ""
base_branch: ""
branch_name: ""
worktree_path: ""
visual_change: false
visual_change_kind: none # none | existing_ui | new_ui | animation_or_flow
approval_gate_1: PENDING # PENDING | APPROVED
approved_by: ""
approved_at: ""
---

# Implementation Spec: {{task_id}} — {{title}}

> **Approval Gate 1**: Do not edit code or create commits until `approval_gate_1` is set to `APPROVED` by the user.

## What Is Going to Change
<!-- Clear, concise statement of the functional and technical changes. -->

## Why It Needs to Change
<!-- Link back to business/user value and acceptance criteria from context.md. -->

## Proposed Implementation
<!-- Step-by-step technical design and key decisions. -->
1.
2.

## Impacted Components & Files

| Repo | File / Component | Change Type | Notes |
|---|---|---|---|
| | | Add / Modify / Delete | |

## Testing Approach
- **Automated validation** (commands from `config/repos.yaml`):
  - Lint:
  - Test:
  - Build:
- **New or updated tests to write**:
  -
- **Manual / User testing required?**: No / Yes *(if yes, describe environment and scenarios)*
- **Visual / UI change?**: No / Yes *(if yes, specify `existing_ui`, `new_ui`, or `animation_or_flow`, and list the exact `Before` + `After` views and animation/short video to capture in `.adf/context/tasks/{{task_id}}/evidence/` — never committed to Git)*

## Branch & Worktree Plan
- **Target Repo**:
- **Base Branch**:
- **Proposed Branch Name**:
- **Worktree Path**:

## Repo Standards Checked
- Repo instructions / `CONTRIBUTING.md`:
- Branch naming convention:
- PR template present: Yes / No

## Risks & Open Notes
-

## Blocking Questions & Tracker Thread *(when `task_stage: WAITING_FOR_INFO`)*
- **Tracker Status Set To**:
- **Task Owner / PM Tagged**:
- **Tracker Comment Link / Timestamp**:
- **Questions Waiting on Answer**:
  1.
- **Answer / Resolution Recorded**:
