---
name: setup
description: Run an interactive setup interview to configure providers, MCP servers, repository settings, runtime adapters (Claude Code, Copilot, Codex), policies, and verify readiness across Layouts A, B, C, or custom paths.
---

# setup (Phase 1 — Setup & Configure)

Use this skill to configure the Agentic DevOps Framework for a team workspace or an individual developer's machine after bootstrapping with `scripts/install.sh`.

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

You run every command in this step yourself. The developer only clicks through browser sign-ins and restarts the runtime when told. Never ask them to paste a token into the chat, and never print a token.

5. **GitHub sign-in** (when `github` is a provider and the developer uses Claude Code or Codex; Copilot in VS Code signs in on its own):
   - Run `gh auth status`. If `gh` is missing, tell the developer to install it (`brew install gh` on macOS) and stop here until it is.
   - If not signed in, run `gh auth login --web --hostname github.com --git-protocol https`. Show the developer the one-time code and URL it prints; they finish in the browser. If the command cannot run in your shell (it needs a terminal), ask the developer to run that exact command in their own terminal (in Claude Code: type `! ` followed by it) and tell you when done. Re-run `gh auth status` to confirm.
   - **Codex only**: Codex reads the token from `GITHUB_TOKEN`. With the developer's consent, append `export GITHUB_TOKEN=$(gh auth token)` to their shell profile (`~/.zshrc` or `~/.bashrc`) if it is not already there. This stores a command, not the token.

6. **Generate MCP configs from the bundled catalog**:
   - Run `.agents/skills/setup/scripts/mcp.sh render --from-config config/providers.yaml` for each selected runtime (it maps Jira/Confluence → `atlassian`, GitHub → `github`, Azure → `azure-devops`):
     - **Claude Code** → `--runtime claude-code --output .mcp.json` (GitHub gets a `headersHelper` that runs `gh auth token` on each connect, so no env var is needed)
     - **GitHub Copilot** → `--runtime github-copilot --output .vscode/mcp.json`
     - **Codex** → `--runtime codex --output .codex/config.toml`
   - Existing files are merged: only the catalog servers are replaced, the developer's other MCP servers are kept. Show the resulting file to the developer.
   - Never inject literal tokens; rely on OAuth, `gh auth token`, or environment variable placeholders (`${AZURE_DEVOPS_ORG}`, `${AZURE_DEVOPS_EXT_PAT}`).

7. **Live MCP check**:
   - Run `.agents/skills/setup/scripts/mcp.sh check --from-config config/providers.yaml`. It sends a real MCP `initialize` to each server: `OK` = connected, `SIGN IN` = reachable and waiting for browser OAuth (expected for Atlassian), `FAIL` = fix and re-run (the message says how).
   - Ask whether to install portable Git hook shims (`scripts/install.sh ... --install-hooks`) in target repos to enforce protected branches and Gate 1 across all runtimes.

### Step 3 — Verify Readiness Loop (`Is everything ready?`)

8. Run `.agents/skills/setup/scripts/verify-setup.sh --workspace <workspace-root>`.
   - If it reports any failure, fix the failing configuration, symlink, ignore rule, or repo path and re-run until it exits `0` and prints **`READY TO USE`**.
9. **Restart & Atlassian sign-in** (a runtime loads new MCP servers only at startup):
   - Tell the developer exactly what to do, then stop and wait:
     - **Claude Code**: type `/exit`, run `claude --continue` in the same folder (this resumes this setup), approve the project MCP servers when asked, then run `/mcp` → `atlassian` → browser login.
     - **Codex**: restart Codex in a new terminal (so `GITHUB_TOKEN` is set), then run `/mcp` and complete the Atlassian login.
     - **Copilot (VS Code)**: open `.vscode/mcp.json`, click **Start** on each server, and accept the GitHub and Atlassian sign-in prompts.
10. **Confirm** once the developer is back:
   - Claude Code: run `claude mcp list` and confirm `atlassian` and `github` show `✔ Connected`. Codex: run `codex mcp list` if available.
   - Make one read-only call per provider (list accessible Jira sites/projects, search one Confluence page, get the authenticated GitHub user) and show the results.
   - Setup is complete; the developer can start `understand-and-plan`.
