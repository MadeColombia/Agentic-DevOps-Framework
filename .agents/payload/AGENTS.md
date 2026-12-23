# Agentic DevOps Framework

Shared instructions for Claude Code and GitHub Copilot. Keep this file short and put procedures in skills.

## Flow

Task (Jira) -> in progress + isolated worktree -> gather context -> plan (`spec.md`) -> user approval (Gate 1) -> develop & autonomous validate -> context/docs review -> user approval (Gate 2) -> PR -> update Jira.

## Where things live

- Authored skills: `.agents/skills/`. Plugin preparation creates Claude discovery copies when selected.
- Settings: `config/*.yaml` (repos, providers, execution, evidence).
- Local in-flight task state: `.adf/context/` (ignored by Git).
- Uploaded repo context & completed specs: `<repo>/<docs-or-context>/` and `<repo>/<docs-or-context>/specs/` (adapts to existing repo `docs/`; committed in PRs; completed specs older than `specs.retention_days` are deleted in PRs and noted in a PR comment).

## Rules

- Never change code before the user approves the plan.
- No automatic deployments.
- Never store passwords or tokens in `context/` or `config/`.
