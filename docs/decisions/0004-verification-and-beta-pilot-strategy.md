# 0004: Automated Framework Testing and Beta Pilot Strategy

- **Date**: 2026-12-02
- **Status**: Accepted

## Context
We are building and configuring this framework in isolation before rolling it out to a real client or internal project. Without a live project attached during initial construction, we still need high confidence that schemas, installation layouts, gate scripts, and skill contracts work reliably.

## Decision
1. **Automated framework self-tests during build (M1–M4)**: validate YAML config schemas, bootstrap installation across simulated Layouts A, B, C, and custom paths, Git hooks and gate/evidence scripts, and skill/template/symlink integrity via automated tests in `tests/`.
2. **Explicit Beta Pilot milestone (M5)**: defer live MCP server execution (Jira, Confluence, GitHub, Azure DevOps) and real multi-runtime agent runs until the first adopting project, and label that first rollout explicitly as a Beta Pilot to harden any real-world MCP or workflow friction.

## Consequences
- Development of the core framework is never blocked waiting for client Jira/Confluence permissions or a pilot repo.
- Deterministic plumbing (schemas, installer, hooks, gates, templates) is continuously verified in CI.
- **Accepted risk**: live MCP tool schemas, OAuth flows, and Jira workflow transitions remain unverified until M5 (Beta Pilot) runs on a real project.
