---
task_id: "ADF-1"
title: "Marketplace-First Workspace Setup"
repo: "Agentic-DevOps-Framework"
base_branch: "main"
branch_name: "feature/ADF-1-marketplace-setup"
approval_gate_1: APPROVED
approved_by: "user"
approved_at: "2026-12-14T09:10:46Z"
---

# Implementation Spec: ADF-1 — Marketplace-First Workspace Setup

## What Is Going to Change

Implement the marketplace-first setup transition and validate it with deterministic repository tests. Keep the existing setup procedure and framework assets aligned while moving workspace preparation from the bootstrap installer contract into an explicit, approved setup interview.

## Why It Needs to Change

The roadmap and active plan require plugin distribution, workspace-owned preparation, approval-safe writes, cross-runtime support, and Ruby-free gates. Completing this work prepares the framework for M5 beta-pilot adoption rather than prematurely treating live setup as complete.

## Proposed Implementation

1. Review the active implementation diff and run the existing baseline tests.
2. Complete or correct plugin manifests, payload generation, setup preparation, Python environment provisioning, gates, hooks, and documentation.
3. Preserve existing product instruction files, policies, configuration, ignores, and hooks; update only approved managed assets.
4. Add or correct focused automated tests for layout, state preservation, Python dependency handling, reruns, and gate behavior.
5. Run the smallest relevant test suites, then the full framework suite if targeted tests pass.
6. Record implementation and test evidence without opening a PR or deploying anything.

## Impacted Components & Files

| Repo | File / Component | Change Type | Notes |
|---|---|---|---|
| Framework | .agents/plugin manifests and marketplace metadata | Modify | Plugin discovery and distributed setup assets |
| Framework | .agents/skills/setup | Modify | Marketplace and workspace preparation procedure |
| Framework | scripts/gate-check.sh and gate helpers | Modify | Workspace-owned, Python-backed gate resolution |
| Framework | scripts/hooks | Modify | Preserve existing integrations and fail closed |
| Framework | tests/test_plugin_distribution.py and shell tests | Modify | Plugin, payload, layout, and state validation |
| Framework | README.md and docs | Modify | Installation, setup, roadmap, and migration guidance |

## Testing Approach

- **Automated validation**: `python -m unittest discover tests`, `./tests/run-tests.sh`, and `python scripts/build-plugin-payload.py`.
- **Manual / user testing**: live Claude Code, VS Code/Copilot, and Codex plugin smoke tests, pinned in [marketplace-smoke-tests.md](../marketplace-smoke-tests.md).

## Risks & Open Notes

- Live client plugin behavior may differ from manifest-only validation.
- No live provider credentials or beta-pilot project are available for M5 evidence.
