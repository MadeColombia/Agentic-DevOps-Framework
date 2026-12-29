---
task_id: ""
repo: ""
branch: ""
worktree_path: ""
current_phase: understand-and-plan # understand-and-plan | develop-and-validate | deliver | completed | on-hold
fix_attempts: 0
total_fix_attempts: 0
fix_loop_bypassed: false
fix_loop_bypass_approved_by: ""
user_testing_required: false
user_testing_status: NOT_REQUIRED # NOT_REQUIRED | PENDING | PASSED | FAILED
visual_change: false
visual_change_kind: none # none | existing_ui | new_ui | animation_or_flow
visual_evidence:
  captured: false
  no_prior_ui: false
  before_files: [] # relative filenames inside .adf/context/tasks/<id>/evidence/ (NEVER committed to Git)
  after_files: []  # relative filenames inside .adf/context/tasks/<id>/evidence/
  motion_files: [] # animated .gif/.webp or short .mp4/.webm/.mov when animation/interaction changed
  pr_attachment_status: NOT_APPLICABLE # NOT_APPLICABLE | PENDING | ATTACHED | USER_ACTION_REQUIRED
  pr_media_urls: {}
approval_gate_1: PENDING # PENDING | APPROVED
approval_gate_2: PENDING # PENDING | APPROVED
gate_2_approved_by: ""
gate_2_approved_at: ""
pr_url: ""            # set by deliver after the PR is opened
head_commit_sha: ""   # set by deliver after the branch is pushed
evidence:
  tests_passed: false
  lint_passed: false
  acceptance_criteria_checked: false
optional_evidence:
  edge_case_testing_results: ""
  peer_review_feedback: ""
  performance_benchmark: ""
---

# Task Progress & Evidence: {{task_id}}

## Implementation Summary
<!-- Summary of completed changes. -->

### Files / Components Changed
-

## Acceptance Criteria to Evidence Map

| AC # | Acceptance Criterion | Status | Evidence (Test / Command / Observation) |
|---|---|---|---|
| AC-1 | | Pending / Pass / Fail | |
| AC-2 | | Pending / Pass / Fail | |

## Validation & Test Results

| Check | Command | Result | Environment | Notes |
|---|---|---|---|---|
| Lint | | Pass / Fail / Skipped | | |
| Tests | | Pass / Fail / Skipped | | |
| Build | | Pass / Fail / Skipped | | |

## Visual Evidence (Before / After / Motion) *(when `visual_change: true` — stored in `.adf/context/tasks/{{task_id}}/evidence/`, NEVER committed to Git)*

| View / Flow | Before File (Baseline) | After File (Updated) | Animation / Video *(if motion/flow)* | PR Attachment Status / URL |
|---|---|---|---|---|
| | | | | |

## User Testing *(when `user_testing_required: true`)*
- **Environment**:
- **Test Steps**:
  1.
- **Observed Result**:

## Fix Loop Log
<!-- Agent fixes failures autonomously up to fix_loop.max_attempts (default 5). When reached, ask the user whether to bypass (fix_loop_bypassed: true). Always include all autonomous fixes in the final task summary. -->

| Attempt | Failure Observed | Root Cause | Autonomous / Approved Fix Applied | Re-test Result |
|---|---|---|---|---|
| | | | | |

## Context & Spec Alignment Check
- **Changes aligned with `context.md` & `spec.md`?**: Yes / Updated *(note any substantial discoveries or adjustments synced back into `context.md` / `spec.md`)*

## Approved Documentation Updates
<!-- Only update docs when an important change would leave existing docs out of date. Every update, post-deliver re-update, or post-deliver erasure requires explicit user approval. -->

| Document / Page | Source (`repo-context` / `repo-docs` / `confluence` / `azure-wiki`) | Pre-Edit Baseline (Commit SHA / Page Version) | Action (`Updated` / `Re-updated` / `Erased`) | Approved By |
|---|---|---|---|---|
| | | | | |

## Known Limitations & Unvalidated Items
-

## Approval & Audit Log

| Timestamp | Event | Actor | Notes |
|---|---|---|---|
| | Gate 1 (Plan Approved) | | |
| | Gate 2 (PR Approved) | | |
