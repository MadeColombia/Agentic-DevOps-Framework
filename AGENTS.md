# Agentic DevOps Framework

Shared instructions for Claude Code and GitHub Copilot. Keep this file short and put procedures in skills.

## Flow

Task (Jira) -> gather context -> plan -> user approval -> branch -> develop -> validate -> PR -> docs -> update Jira.

## Where things live

- Authored skills: `.agents/skills/`. Plugin preparation creates Claude discovery copies when selected.
- Settings: `config/*.yaml` (repos, providers, execution, evidence).
- Approved specs: `docs/specs/` (committed).
- Saved task and repo context: `context/` (ignored by Git). Read it before gathering context again.

## Rules

- Never change code before the user approves the plan.
- No automatic deployments.
- Never store passwords or tokens in `context/` or `config/`.
