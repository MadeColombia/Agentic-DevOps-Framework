# Agentic DevOps Framework

Shared instructions for Claude Code and GitHub Copilot. Keep this file short and put procedures in skills.

## Flow

Task (Jira) -> in progress + isolated worktree -> gather context -> plan (`spec.md`) -> user approval (Gate 1) -> develop & autonomous validate -> context/docs review -> user approval (Gate 2) -> PR -> update Jira.

## Where things live

- Authored skills: `.agents/skills/`. Plugin preparation creates Claude discovery copies when selected.
- Settings: `config/*.yaml` (repos, providers, execution, evidence).
- Local task state & specs: `.adf/context/` (ignored by Git — task specs stay here and are never uploaded as files into the repo; once a PR opens, the full spec, findings, and things to keep in mind are posted as a comment on the PR).
- General repo context & docs: `<repo>/<docs-or-context>/` (adapts to existing repo `docs/`; updated only when material changes would leave docs out of date and explicitly approved by the user).

## Rules

- Never change code before the user approves the plan.
- No automatic deployments.
- Never store passwords or tokens in `context/` or `config/`.
- Never commit visual evidence (screenshots, animations, videos) into the repo — keep captures in `.adf/context/tasks/<id>/evidence/` and attach them directly to the PR (informing the user to attach manually whenever automatic upload is unavailable).
