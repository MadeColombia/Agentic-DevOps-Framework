---
name: setup
description: Run an interactive setup interview to configure providers, MCP servers, repository settings, runtime adapters (Claude Code, Copilot, Codex), policies, and verify readiness across Layouts A, B, C, or custom paths.
---

# setup (Phase 1 — Setup & Configure)

Use this skill to configure the Agentic DevOps Framework for a team workspace or an individual developer's machine after bootstrapping with `scripts/install.sh`.

## Plugin discovery preview

When this skill is loaded from the `agentic-devops` plugin, explain that the plugin is a discovery preview and cannot yet prepare a workspace. Stop without changing files, installing dependencies, or running the bootstrap installer. The procedure below remains for existing bootstrapped workspaces.

## Rules

- **Never** write credentials, API keys, or personal access tokens into `config/*.yaml`, `.mcp.json`, `.vscode/mcp.json`, `.codex/config.toml`, or `context/`.
- **Never** commit a single team-wide `runtime:` key in `config/providers.yaml` — each developer chooses their own runtime(s).
- Confirm auto-detected repository settings and MCP changes with the developer before writing files.

## Procedure

### Step 1 — Team & Project Interview (shared `config/*.yaml`)

Skip any file that is already populated unless the developer asks to reconfigure it.

1. **External tools (`config/providers.yaml`)**:
   - Ask which **issue tracker** the team uses (`jira`, `azure-boards`, `github-issues`), project key, and exact workflow status names for `on_hold`, `in_progress`, and `ready_for_review`.
   - Ask which **docs system** is used (`confluence`, `repo-docs`, `azure-wiki`, `none`) and its space key or path.
   - Ask which **Git host** is used (`github`, `azure-devops`), org/project name, and whether PRs should open as drafts by default.
   - Check whether the client or organization restricts MCP servers or models before proceeding.

2. **Repositories (`config/repos.yaml`)**:
   - Ask which target repository path(s) to register.
   - For each repo, run `.agents/skills/setup/scripts/detect-repo.sh <repo-path> --display-path <relative-path>` to auto-detect `default_branch`, `pr_template`, and `install`/`lint`/`test`/`build` commands.
   - Show the detected YAML snippet to the developer, confirm `branch_pattern` and commands, and write it to `config/repos.yaml`.

3. **Policies & evidence (`config/execution.yaml`, `config/evidence.yaml`)**:
   - Confirm `approvals.plan_before_code: true`, `approvals.before_pr: true`, `deploy.automatic: false`, `git.protect_default_branch: true`, and `fix_loop.max_attempts` (default `3`).
   - Confirm the `required` and `optional` evidence items in `config/evidence.yaml`.

### Step 2 — Developer-Local Interview (runtime adapters & MCPs)

Consult `references/layouts-and-runtimes.md` and `references/mcp-catalog.yaml`.

4. **Developer runtime(s)**:
   - Ask which runtime(s) this developer uses: **Claude Code**, **GitHub Copilot**, and/or **Codex** (multiple allowed).
   - Ensure workspace-root discovery files exist for the selected runtime(s) (re-run `scripts/install.sh` if any adapter is missing).
   - If using **Claude Code** with Layout B (`alongside`) or `custom`, ensure each registered sibling repo path is listed under `permissions.additionalDirectories` in `.claude/settings.json`.

5. **Generate MCP configs from the bundled catalog**:
   - Map the team's providers from `config/providers.yaml` to catalog entries (`atlassian`, `github`, `azure-devops`).
   - Run `.agents/skills/setup/scripts/render-mcp-config.sh` for each selected runtime:
     - **Claude Code** → `--runtime claude-code --output .mcp.json`
     - **GitHub Copilot** → `--runtime github-copilot --output .vscode/mcp.json`
     - **Codex** → `--runtime codex --output .codex/config.toml`
   - Never inject literal tokens; rely on OAuth or environment variable placeholders (`${GITHUB_TOKEN}`, `${AZURE_DEVOPS_ORG}`, `${AZURE_DEVOPS_EXT_PAT}`).

6. **Auth readiness & Git hooks**:
   - Tell the developer which environment variables must be exported in their local shell profile (or how to run `/mcp` browser OAuth for Atlassian).
   - Ask whether to install portable Git hook shims (`scripts/install.sh ... --install-hooks`) in target repos to enforce protected branches and Gate 1 across all runtimes.

### Step 3 — Verify Readiness Loop (`Is everything ready?`)

7. Run `.agents/skills/setup/scripts/verify-setup.sh --workspace <workspace-root>`.
8. If verification reports any failure:
   - Fix the failing configuration, symlink, ignore rule, or repo path.
   - Re-run `verify-setup.sh` until it exits `0` and prints **`READY TO USE`**.
9. Confirm with the developer that MCP servers respond in their runtime (e.g., `/mcp` in Claude Code) before starting `understand-and-plan`.
