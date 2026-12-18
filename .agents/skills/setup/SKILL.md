---
name: setup
description: Run an interactive setup interview to configure providers, MCP servers, repository settings, runtime adapters (Claude Code, Copilot), policies, and verify readiness across Layouts A, B, C, or custom paths.
---

# setup (Phase 1 — Setup & Configure)

Use this skill to prepare and configure the Agentic DevOps Framework for a team workspace or an individual developer's machine. Workspaces created by the removed legacy installer are treated as conflicts, not migrated silently.

## Plugin workspace preparation preview

When this skill is loaded from the `agentic-devops` plugin, follow the preparation procedure below, then continue with the team and developer configuration interview. Never run the legacy bootstrap installer from the plugin. The legacy path remains available for existing bootstrapped workspaces.

### Interview and preparation

Use the runtime's question tool when available. Ask one clear question at a time, explain choices in plain language, and offer details on request. Before running a command or other action, briefly say what it will do and why. Ask the developer for input rather than inferring consent. If they cancel or decline to continue at any point, stop without making further changes.

1. **Target.** Identify the active workspace and show its path. Ask the developer to confirm it or choose another target. If multiple folders are open and the active target is unclear, ask which to use. If no workspace is available, ask for a target path. Do not create a missing target. If the target changes, discard prior observations and inspect the new target.
2. **Read-only layout recommendation.** Inspect only the confirmed target and folders already open in the runtime. Look at existing framework layout and registered paths if present, Git root/worktree metadata, and direct children of the target's `workspace` directory. Do not enumerate unopened siblings, scan parent directories, read product source, or follow links outside the allowed folders. Never treat a registered path as permission to inspect it. If a folder is inaccessible or open-folder metadata is unavailable, say so and use only visible evidence.
   - Consider a previously configured layout first if it agrees with visible evidence. If it conflicts, explain the conflict and do not recommend a migration.
   - For a fresh target, suggest **Inside** when product repos are visible under `workspace/`; **Alongside** when separately open product repos are siblings of a coordinator target; **Single repo** when the target is identifiable as a product repo without conflicting coordinator signals; or **Custom** when the developer confirms a nonstandard arrangement. A Git root alone does not establish that it is a product repo. An empty target or missing evidence does not establish a custom layout.
   - Explain the recommendation with the observation behind it. If evidence is insufficient or conflicting, ask where the product repos live relative to the target instead of preselecting a layout. Always offer **Inside**, **Alongside**, **Single repo**, and **Custom** and ask the developer to choose, including on reruns. Never register discovered repos or grant access based on a recommendation.
3. **Runtimes and hooks.** Ask which of Claude Code and VS Code/Copilot they want configured; allow multiple selections. When the current client is reliably identified by the host or the developer, recommend it and explain why; otherwise ask without a recommendation. Remember their answer for the developer-local interview. Introduce hooks simply: "Optional Git checks can help prevent unsafe commits and pushes." Ask whether to use them; if yes, ask them to identify each repository root where hooks should be installed; never infer targets from the layout. Explain that existing hooks and Git hook configurations are preserved, skipped installations are reported, and details are available in the preview. Grant no access to unnamed sibling repos. If the developer declines hooks, continue without them.
4. **Python prerequisite.** Detect Python 3.10 or later using available platform commands without changing the machine. Accept an existing compatible version; never silently upgrade it. Check its upstream support status against the Python release lifecycle when available. Python 3.10 has reached upstream end of life: warn that it no longer receives upstream security fixes, while allowing it to continue. If Python is unavailable, explain that a separate Python environment is needed and recommend a tested, supported, established version rather than assuming an official Python LTS exists. Do not claim a version is tested without evidence; if none is known, say so. Offer a platform-appropriate Python installation, describe its source and system changes, and obtain separate explicit confirmation before installing it. Use only a trusted, available installer or package manager; if unavailable, declined, or unsuccessful, report the blocker and stop. Never install Python silently or ask the developer to paste credentials.
5. **Preview changes.** Run the bundled `scripts/prepare_workspace.py` with the selected workspace, layout, and runtime identifiers (`claude-code`, `github-copilot`), plus `--hooks <repo-root> ...` when hooks were requested, without `--apply`. Use the confirmed Python executable and argument-safe process invocation. Present the returned file operations, directories, ignore additions, managed-state file, preserved files, conflicts, and per-repository hook actions (`create`, `update`, `unchanged`, `replace-legacy`, or `skip` with its reason). The helper does not modify the workspace or any repository during preview. If conflicts are reported, explain them and stop; never overwrite existing files or silently change layouts. A refresh requires the developer to request it explicitly, then re-run the preview with `--refresh`. Replacing a hook written by the retired installer requires separate explicit confirmation and `--replace-legacy-hooks`.
6. **Confirm changes and dependencies.** Explain that the approved changes create workspace-owned files and that setup will create or verify `<workspace>/.adf/venv` and may contact the package index for hash-verified PyYAML wheels. Explain that pip uses isolated configuration and that existing or incomplete environments are not overwritten. If hooks were requested, list the repositories and hook files that will be written; they are changed only after this confirmation. Obtain explicit confirmation of the displayed workspace and dependency changes; if declined, stop without changing the workspace.
7. **Apply.** Run the same preparation command with `--apply` and the exact `preview_hash` from the approved preview. If the preview changed, return to Step 5 and obtain fresh confirmation. The helper checks approved file writes, runtime discovery files, and the context ignore entry before reporting preparation. After preparation succeeds, run bundled `scripts/provision_python.py --workspace <workspace> --confirmed` with the confirmed Python executable. Report any failure, including partial state, without deleting or repairing user files.
8. **Report status and continue.** If the workspace was prepared, say **workspace prepared**, but do not yet claim **framework ready**. If provisioning failed, report that dependency setup is incomplete and stop. Otherwise continue with the team and developer configuration interview below. Remember which requested hooks were skipped and why, and do not claim that unverified runtimes, hooks, or providers work.

## Rules

- **Never** write credentials, API keys, or personal access tokens into `config/*.yaml`, `.mcp.json`, `.vscode/mcp.json`, or `context/`.
- **Never** commit a single team-wide `runtime:` key in `config/providers.yaml` — each developer chooses their own runtime(s).
- Confirm auto-detected repository settings and MCP changes with the developer before writing files.

## Procedure

Use the confirmed workspace as the working directory and resolve all paths below from it. Use its managed Python interpreter in `.adf/venv` (`Scripts/python.exe` on Windows or `bin/python` on Unix) for Python helpers. For an existing bootstrapped workspace, `ADF_PYTHON` may select an isolated interpreter containing the pinned dependency instead. If neither is available, report the blocker; do not claim readiness.

### Step 1 — Team & Project Interview (shared `config/*.yaml`)

Skip any file that is already populated unless the developer asks to reconfigure it.

1. **External tools (`config/providers.yaml`)**:
   - Ask the developer to select one issue tracker: Jira, Azure Boards, or GitHub Issues. Ask for its project key. For each of "blocked", "in progress", and "ready for review", show the current suggested status and ask whether to keep or change it; record the team's exact names.
   - If Azure Boards is selected, offer: "Do you also use Azure DevOps for your code and documentation?" If yes, suggest Azure Repos and Azure Wiki; let the developer change either choice or add other documentation sources. Confirm the organization and project, and verify service availability only after the developer confirms the services are permitted.
   - Ask which documentation sources are used: Confluence, repository docs, or Azure Wiki. Allow multiple sources, or none; ask for the space key or path for each selected source. Save multiple sources in `docs.sources` as a list of `{type, space_key}` mappings, with legacy `docs.type` and `docs.space_key` empty. For a single source, preserve an existing legacy `docs.type` and `docs.space_key` configuration; use the list form for new selections. If none are selected, use legacy `docs.type: none`, an empty `space_key`, and an empty or absent `docs.sources`. Never silently replace existing choices or write both forms with values. Treat none as exclusive.
   - Confirm the Git host (GitHub or Azure DevOps), asking only if it was not already selected, its organization/project, and whether pull requests should open as drafts by default.
   - State the safe default: no external service is contacted until the developer confirms the selected services are permitted by their organization. Ask for that confirmation and allow restrictions to be specified; never assume missing policy means permission.

2. **Repositories (`config/repos.yaml`)**:
   - Show repository candidates found in the confirmed target or already-open folders, explaining where each was found. Ask which to register and whether to add more; never register a candidate automatically, inspect unopened siblings, or grant access without explicit confirmation.
   - For each repo, run the managed Python interpreter with `.agents/skills/setup/scripts/detect_repo.py <repo-path> --display-path <relative-path>` to auto-detect `default_branch`, `pr_template`, and `install`/`lint`/`test`/`build` commands.
   - Show the detected YAML snippet to the developer, confirm `branch_pattern` and commands, and write it to `config/repos.yaml`.

3. **Policies & evidence (`config/execution.yaml`, `config/evidence.yaml`)**:
   - Confirm `approvals.plan_before_code: true`, `approvals.before_pr: true`, `deploy.automatic: false`, `git.protect_default_branch: true`, and `fix_loop.max_attempts` (shipped value `3`).
   - Confirm the `required` and `optional` evidence items in `config/evidence.yaml`.

### Step 2 — Developer-Local Interview (runtime adapters & MCPs)

Consult `references/layouts-and-runtimes.md` and `references/mcp-catalog.yaml`.

4. **Developer runtime(s)**:
   - Reuse the confirmed runtime choices from workspace preparation. For an existing workspace without those choices, ask which runtime(s) this developer uses: **Claude Code**, and/or **GitHub Copilot** (multiple allowed); recommend the active client only when reliably known.
   - Ensure workspace-root discovery files exist for the selected runtime(s). For plugin workspaces, re-preview workspace preparation and obtain approval before adding missing files; do not run the legacy installer.
   - If using **Claude Code** with Layout B (`alongside`) or `custom`, ask for explicit permission before adding registered sibling paths to `permissions.additionalDirectories` in `.claude/settings.json`. Preserve existing settings.

5. **Generate MCP configs from the bundled catalog**:
   - Map the tracker, Git host, and every selected documentation source from `config/providers.yaml` to catalog entries (`atlassian`, `github`, `azure-devops`), deduplicate them, and join them with commas for the required `--providers` argument (for example `--providers atlassian,github`). Jira and Confluence map to `atlassian`; GitHub and GitHub Issues to `github`; Azure services to `azure-devops`. Repository docs require no MCP server by themselves. Legacy `docs.type` is the single source only when `docs.sources` is empty or absent. If both forms have values or a source is invalid, report the conflict and stop before generating MCP configuration or contacting providers. If no external provider is selected, explain that no MCP configuration is needed instead of running the renderer.
   - Run the managed Python interpreter with `.agents/skills/setup/scripts/render_mcp_config.py` for each selected runtime, always passing `--providers` (plus `--azure-org <org>` when `azure-devops` is selected and the Azure DevOps organization slug is known). Omit `--output` first to preview without writing:
     - **Claude Code** → `--runtime claude-code --providers <list> --output .mcp.json`
     - **GitHub Copilot** → `--runtime github-copilot --providers <list> --output .vscode/mcp.json`
   - Never inject literal tokens; rely on browser OAuth / interactive sign-in wherever supported (Atlassian on both runtimes, GitHub on VS Code/Copilot, and Azure DevOps interactive browser sign-in), using environment variable placeholders only where required (`${GITHUB_TOKEN}` for GitHub on Claude Code, and `${AZURE_DEVOPS_ORG}` only if `--azure-org` was omitted).
   - Existing identical files are preserved. If a file differs, stop and ask the developer to integrate the configuration manually; never overwrite it.

6. **Auth readiness & Git hooks**:
   - Guide the developer through browser-first sign-in for their selected providers: browser OAuth for Atlassian (`/mcp` in Claude Code or browser prompt in VS Code), built-in GitHub browser sign-in in VS Code, and interactive Microsoft browser sign-in on first tool call for Azure DevOps. Ask them to export `GITHUB_TOKEN` in their local shell profile only when using GitHub MCP in Claude Code (and `AZURE_DEVOPS_ORG` only if `--azure-org` was not set).
   - For plugin workspaces, report each hook that was written and each that was skipped with its reason. Written hooks are not proof of enforcement; claim enforcement only after a protected-branch commit is actually blocked. For an existing legacy workspace, confirm the developer's hook preferences before replacing legacy shims.

### Step 3 — Verify Readiness Loop (`Is everything ready?`)

7. Run the managed Python interpreter with `.agents/skills/setup/scripts/verify_setup.py --workspace <workspace-root>`.
8. Treat `LOCAL SETUP CHECK PASS` as a local file/configuration check only, not full framework readiness. If verification reports any failure:
   - Fix the failing configuration, symlink, ignore rule, or repo path.
   - Re-run the verifier until it exits `0` and prints **`LOCAL SETUP CHECK PASS`**.
9. Confirm with the developer that MCP servers respond in their runtime (e.g., `/mcp` in Claude Code), and that any requested hooks are actually installed and working. Report **framework ready** only after these checks pass. If a requested hook or provider remains unverified, report the unmet condition and do not claim readiness.
