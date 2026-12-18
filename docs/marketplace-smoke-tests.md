# Marketplace Setup Smoke Tests

Interactive checks that automated tests cannot prove. Run them on a machine with the named client and record the result in the task's `progress.md`. Until a row is filled in, that client path is **unverified**.

Preconditions for every client: an empty test folder whose path contains a space, `git init` run in it, Python 3.10 or later available, and the framework repository reachable by URL (or by local folder path for a pre-publication check). A local path does not verify the URL, private-repository or trust prompts; test those separately once the repository is hosted.

## Claude Code

1. Add the framework as a plugin marketplace (URL or local path) and install `agentic-devops` from `agentic-devops-framework`.
2. Confirm the `setup` skill is listed and starts when asked ("Run the setup skill").
3. Confirm setup asks for target, layout, runtimes, and hooks before any write, then shows a preview and waits for confirmation.
4. Cancel at the confirmation: the folder is unchanged.
5. Rerun and confirm: `.agents/skills`, `.claude/skills`, and `.adf/venv` exist, and the output says the workspace is prepared but not yet verified.
6. Block or decline the source/plugin and Python install: a clear blocker is reported, with no readiness claim.

## GitHub Copilot (VS Code)

No plugin installation path is verified. After a workspace is prepared by another client, open it in VS Code and confirm `.github/copilot-instructions.md` and the skills are discovered.

## Result record

| Client | Version | Source (URL or local path) | Discovered | Preview and cancel behaved | Prepared files present | Blocker handling | Date | Tester |
|---|---|---|---|---|---|---|---|---|
| Claude Code | 2.1.348 | `https://github.com/MadeColombia/Agentic-DevOps-Framework.git` | PASS (5 skills, 0 hooks/MCPs on install) | PASS (revised interview, preview shown, cancel left folder untouched) | PASS (`.agents/skills`, `.claude/skills`, `.github/copilot-instructions.md`, `.adf/venv`; reported `workspace prepared`) | PASS (unreachable Git URL rejected cleanly with no silent fallback) | 2026-12-18 | Ethan |
| GitHub Copilot | VS Code 1.150.0 | Prepared workspace (`/tmp/adf smoke test`, prepared via hosted GitHub plugin in Claude Code) | PASS (`.github/copilot-instructions.md`, `AGENTS.md`, and all 5 skills discovered) | N/A (prepared by Claude Code) | PASS | N/A (prepared-workspace path) | 2026-12-18 | Ethan |
