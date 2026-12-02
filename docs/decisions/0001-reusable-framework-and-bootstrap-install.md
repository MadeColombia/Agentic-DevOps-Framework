# 0001: Reusable Framework Repo and Bootstrap Installation

- **Date**: 2026-12-02
- **Status**: Accepted

## Context
This repository is being built as a reusable DevOps framework that multiple teams and projects can adopt later, rather than a live workspace hardcoded to a single client project. Teams also differ in how they organize repositories: repos inside the framework (Layout A), sibling repos alongside the framework (Layout B), single-repo installation (Layout C), or a custom framework path on disk.

Additionally, AI coding runtimes discover instructions and skills from the workspace root where the developer opens their session, and an agent cannot run a `setup` skill inside a target repo before the framework files are present there.

## Decision
1. **Keep this repository generic**: ship schemas, examples, skills, templates, scripts, and runtime adapters — never commit client Jira keys, real local repo paths, or credentials.
2. **Bootstrap script + `setup` skill**: provide a lightweight bootstrap installer supporting Layouts A, B, C, and custom paths. It places or links runtime entrypoints (`AGENTS.md`, `CLAUDE.md`, `.agents/skills/`, `.claude/skills/`, `.github/`) at the workspace root where the developer opens their agent session, without overwriting project-owned `config/*.yaml` on framework upgrades.
3. **Clean target repos**: when installing into or linking against a product repo that should not commit framework files, configure `.git/info/exclude` (or `.gitignore` when the team prefers committed setup).

## Consequences
- Any team can adopt the framework regardless of folder layout or install path.
- Framework upgrades remain clean because framework source and project configuration stay separated.
- Requires automated tests verifying installation and upgrades across simulated A, B, C, and custom-path layouts.
