# Layouts and Runtime Discovery Reference

## Supported Repository Layouts

| Layout | Flag | Structure | Best When |
|---|---|---|---|
| **A. Inside** | `--layout inside` | Product repos live under `workspace/<repo>` inside the framework folder (gitignored). | Multi-repo work in one self-contained directory. |
| **B. Alongside** | `--layout alongside` | Framework folder sits beside sibling product repos (`../repo-a`, `../repo-b`). | Existing local folder of sibling repos; Claude Code uses `permissions.additionalDirectories`. |
| **C. Single Repo** | `--layout single-repo` | Framework entrypoints installed directly at a product repo's root. | Single-repo teams or when opening the editor directly inside the product repo. |
| **Custom Path** | `--layout custom` | A confirmed nonstandard arrangement of the workspace and product repositories. | Teams whose arrangement does not fit the other layouts. |

## Keeping Target Repos Clean

For plugin preparation, `single-repo` and `custom` use `.git/info/exclude` when the selected target contains a Git directory; otherwise preparation uses `.gitignore`. `inside` and `alongside` use `.gitignore`. The preview shows the additions and existing entries are preserved. Git worktree metadata requires manual exclude integration.

The legacy installer's `--exclude-mode` options apply only to existing installer-based workflows.

## Per-Developer Runtime Discovery & MCP Files

Every developer on the same team can use a different runtime over the shared `AGENTS.md` + `.agents/skills/` core:

| Runtime | Instructions | Skills Discovery | MCP Config | Native Enforcement |
|---|---|---|---|---|
| **Claude Code** | `CLAUDE.md` (`@AGENTS.md`) | `.claude/skills/*` (workspace-owned copies for plugin preparation; legacy installs may use links) | `.mcp.json` | `.claude/settings.json` (`deny`/`ask`) + optional `scripts/hooks/adf_hooks.py claude-pre-tool-use` |
| **GitHub Copilot** | `AGENTS.md` + `.github/copilot-instructions.md` | `.agents/skills/*` | `.vscode/mcp.json` | Portable Git hooks (`pre-commit`, `pre-push`) + `gate-check.sh` |
| **Codex** | `AGENTS.md` | `.agents/skills/*` | `.codex/config.toml` (or `~/.codex/config.toml`) | Portable Git hooks (`pre-commit`, `pre-push`) + `gate-check.sh` |

Plugin preparation installs portable Git hooks (`pre-commit`, `pre-push`) only into repositories the developer names. Each hook is a small shell stub, run by Git's own shell, that starts the workspace-owned `scripts/hooks/adf_hooks.py` with the managed `.adf/venv` interpreter and blocks if it is missing. Existing hooks, `core.hooksPath`, linked hooks, edited shims, and retired-installer shims are never overwritten without explicit confirmation. A written hook is not proof of enforcement; it is verified only by a blocked protected-branch commit.
