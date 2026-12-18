# 0003: Per-User Multi-Runtime Support, MCP Catalog, and Layered Enforcement

- **Date**: 2026-12-02
- **Status**: Accepted (amended: Codex support was retired during ADF-1; supported runtimes are Claude Code and GitHub Copilot, and MCP configs prefer browser-first OAuth / interactive sign-in wherever supported)

## Context
Developers on the same team may use different AI coding runtimes — specifically **Claude Code**, **GitHub Copilot**, or **Codex**. Locking the entire repository to a single `runtime:` value in `config/providers.yaml` or relying solely on Claude Code hooks would break teammates on other tools or leave them without safety enforcement.

Furthermore, developers should not have to hunt down MCP server URLs and config syntax manually for each runtime and DevOps provider (Jira/Confluence, GitHub, Azure DevOps).

## Decision
1. **Shared portable core**: all runtimes share `AGENTS.md`, `.agents/skills/`, `config/*.yaml`, and portable shell scripts.
2. **Per-user runtime choice**: remove the single `runtime:` field from shared `config/providers.yaml`. Shared config defines *team platforms* (`issue_tracker`, `docs`, `git`), while each developer selects their own runtime(s) during `setup`.
3. **Bundled MCP catalog + interactive setup interview**: ship tested MCP server definitions inside `setup` for supported providers across Claude Code (`.mcp.json`), GitHub Copilot/VS Code (`.vscode/mcp.json`), and Codex (`config.toml`, subsequently retired). During `setup`, ask the developer which providers, runtimes, repos, and policies they need and generate only the matching configs — preferring browser OAuth / interactive sign-in wherever supported and using env-var placeholders only where required (never hardcoded secrets).
4. **Layered gate enforcement**:
   - **Portable layer (all runtimes)**: shared gate/evidence verification scripts + local Git hooks (`pre-commit` / `pre-push`) enforcing plan approval markers, branch protection, and `evidence.yaml`.
   - **Native layer (optional)**: runtime-specific hooks and permissions where supported (e.g., Claude Code `.claude/settings.json` and `PreToolUse` hooks).

## Consequences
- Teams can mix Claude Code, GitHub Copilot, and Codex on the same project without config conflicts.
- Core safety gates work regardless of which runtime a developer uses.
- Requires keeping MCP catalog templates up to date as provider/runtime MCP specs evolve.
