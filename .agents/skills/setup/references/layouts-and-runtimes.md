# Layouts and Runtime Discovery Reference

## Supported Repository Layouts

| Layout | Flag | Structure | Best When |
|---|---|---|---|
| **A. Inside** | `--layout inside` | Product repos live under `workspace/<repo>` inside the framework folder (gitignored). | Multi-repo work in one self-contained directory. |
| **B. Alongside** | `--layout alongside` | Framework folder sits beside sibling product repos (`../repo-a`, `../repo-b`). | Existing local folder of sibling repos; Claude Code uses `permissions.additionalDirectories`. |
| **C. Single Repo** | `--layout single-repo` | Framework entrypoints installed directly at a product repo's root. | Single-repo teams or when opening the editor directly inside the product repo. |
| **Custom Path** | `--layout custom` | Framework source lives at any path on disk; installer links discovery files into `--target`. | Shared central framework clone linked into multiple independent workspaces. |

## Keeping Target Repos Clean

- `--exclude-mode git-exclude` *(default for `single-repo` & `custom` Git repos)*: writes a managed `# BEGIN/END Agentic DevOps Framework` block into `.git/info/exclude`, keeping `git status` clean without modifying tracked `.gitignore`.
- `--exclude-mode gitignore` *(default for `inside` & `alongside`)*: writes the managed block into `.gitignore` (ignoring `context/`, worktrees, local settings, and `workspace/` for Layout A).
- `--exclude-mode none`: leaves Git ignore files untouched (use when committing framework files directly into a repo).

## Per-Developer Runtime Discovery & MCP Files

Every developer on the same team can use a different runtime over the shared `AGENTS.md` + `.agents/skills/` core:

| Runtime | Instructions | Skills Discovery | MCP Config | Native Enforcement |
|---|---|---|---|---|
| **Claude Code** | `CLAUDE.md` (`@AGENTS.md`) | `.claude/skills/*` (symlinks to `.agents/skills/*`) | `.mcp.json` | `.claude/settings.json` (`deny`/`ask`) + optional `scripts/hooks/claude-pre-tool-use.sh` |
| **GitHub Copilot** | `AGENTS.md` + `.github/copilot-instructions.md` | `.agents/skills/*` | `.vscode/mcp.json` | Portable Git hooks (`pre-commit`, `pre-push`) + `gate-check.sh` |
| **Codex** | `AGENTS.md` | `.agents/skills/*` | `.codex/config.toml` (or `~/.codex/config.toml`) | Portable Git hooks (`pre-commit`, `pre-push`) + `gate-check.sh` |
