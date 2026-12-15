# 0005: Marketplace-First Workspace Setup

- **Date**: 2026-12-14
- **Status**: Accepted; implementation in progress
- **Supersedes**: The bootstrap distribution and linking approach in [ADR-0001](0001-reusable-framework-and-bootstrap-install.md), including `scripts/install.sh`.

## Context

The framework must support the four existing layouts and multiple AI runtimes without requiring a separate framework clone or an installer before the setup skill is discoverable. Plugin installation must not change a product workspace or grant access to repositories.

## Decision

Distribute the setup skill and its assets as a Git-backed plugin. Setup explicitly confirms the workspace, layout, runtimes, optional hooks, and proposed changes before preparing workspace-owned files. Preserve existing project files and hooks, report conflicts, and distinguish workspace preparation from verified framework readiness.

Use an isolated, managed Python environment with a pinned, integrity-checked PyYAML dependency for framework helpers. Existing provider, approval, and evidence policies remain in force. The supported client paths and acceptance evidence are specified in the [marketplace setup plan](../marketplace-first-workspace-setup-plan.md).

## Consequences

- Plugin cache removal or upgrades must not independently alter prepared workspaces; refreshes require review.
- Live client discovery and provider checks remain necessary in addition to automated tests.
- The legacy installer has been removed. Workspaces it created are reported as conflicts by setup rather than migrated silently; live client validation remains required.
