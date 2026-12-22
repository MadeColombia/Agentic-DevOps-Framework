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

**Folder-picker-first rule**: Every question that lets the developer choose or add a folder path (target workspace, `Custom` layout repositories, Git hook repository roots, `repo-docs` folder, or adding repositories to `config/repos.yaml`) must offer picking the folder through the native OS folder selection UI (`scripts/select_folder.py`) **first** before falling back to manual path entry.

1. **Target & existing setup check.** Inspect only the active workspace and any folders already open in the runtime (read-only; never scan parent directories or unopened siblings) so you can recommend a target folder based on what you see. Explain in plain language what the target folder is so the developer knows which one to pick:
   - It is the main folder where they open their AI coding tool and where the framework's skills, `config/`, and local `context/` will live.
   - For a **single-repo project**, pick that **product repository's root folder** (framework files stay hidden from Git via `.git/info/exclude`).
   - For a **multi-repo project**, pick a **dedicated coordinator folder** (either holding `workspace/<repos>` inside it or sitting next to sibling product repos — not inside one of the individual product repos).
   Present your evidence-based recommendation and let the developer choose:
   - **When one folder is open**: state what it looks like (existing framework workspace, folder with repos under `workspace/`, Git repository, or empty folder), recommend confirming `<active-path>` with the reason why (noting when to choose a separate coordinator folder instead), and offer: (1) confirm `<active-path>` *(Recommended)*, (2) **Browse for a folder…** via `scripts/select_folder.py`, or (3) enter an existing folder path manually.
   - **When multiple folders are open**: describe what each open root looks like, recommend the best open target based on visible evidence (or ask without preselecting if multiple roots look equally plausible), and offer **Browse for a folder…** (`scripts/select_folder.py`) first for any other path.
   - **When no workspace folder is open** (or whenever the developer chooses **Browse for a folder…**): tell the developer you are opening the native folder selection dialog and why, then run bundled `scripts/select_folder.py` (passing `--initial-dir <active-path>` when an open folder exists) with an available Python 3 interpreter. If `select_folder.py` exits `2` (cancelled), ask whether they want to stop setup (making no changes) or choose/enter a folder path. If it exits `3` (`GUI_UNAVAILABLE`, e.g., headless/SSH) or no Python interpreter is available yet, explain that the GUI folder picker is unavailable and ask them to type or paste an existing folder path.
   Do not create a missing target. If the target changes, discard prior observations and inspect the new target.
   - **Check saved progress on the confirmed target**: Run bundled `scripts/setup_state.py inspect --workspace <target>`:
     - **If `status` is `"incomplete"`**: Display a concise summary of what has already been configured (`completed_steps` and saved choices) and which step comes next, and offer **2 options**:
       1. **Continue setup** from where it left off (`next_step`).
       2. **Start all over**: run `scripts/setup_state.py reset --workspace <target>` (and if `.adf/managed-files.json` already exists in `<target>`, run the surgical uninstall flow below first so partial framework files are removed cleanly after human confirmation before restarting at Step 2).
     - **If `status` is `"complete"`**: Tell the developer framework setup is already complete, show a summary of the current setup, and offer **2 options**:
       1. **Make changes**: jump directly to reconfiguring providers, repositories, policies, MCP configs, Git hooks, or previewing a `--refresh` of unmodified framework files.
       2. **Delete the framework** from `<target>`:
          - First ask whether they want to **delete or keep** their **Claude Code** runtime/MCP files (`CLAUDE.md`, `.claude/skills/*`, `.claude/settings.json`, `.mcp.json`) and/or **GitHub Copilot** runtime/MCP files (`.github/copilot-instructions.md`, `.vscode/mcp.json`), passing `--keep-runtimes` for any runtime they want to keep.
          - Run bundled `scripts/uninstall_workspace.py --workspace <target> [--keep-runtimes ...]` **without `--apply`** and present the preview clearly (only framework-owned files are deleted and shared files like `.gitignore`, `.git/info/exclude`, `.mcp.json`, `.vscode/mcp.json`, and modified `.claude/settings.json` are surgically edited; project code, promoted specs, and user files are never erased).
          - Ask in chat if they want to proceed; if yes, explain that running `scripts/uninstall_workspace.py --workspace <target> [--keep-runtimes ...] --apply <preview_hash>` will open a **native OS confirmation dialog** (or direct `/dev/tty` code on headless SSH) that **only the human can approve** — never attempt to bypass, click, or self-approve this gate.
     - **If `status` is `"fresh"`**: Record `scripts/setup_state.py save --workspace <target> --step target_selected` and continue to Step 2.

2. **Read-only layout recommendation.** Keep this question short and clear. Inspect only the confirmed target and folders already open in the runtime. Look at existing framework layout and registered paths if present, Git root/worktree metadata, and direct children of the target's `workspace` directory. Do not enumerate unopened siblings, scan parent directories, read product source, or follow links outside the allowed folders. Never treat a registered path as permission to inspect it. If a folder is inaccessible or open-folder metadata is unavailable, say so and use only visible evidence.
   - Consider a previously configured layout first if it agrees with visible evidence. If it conflicts, explain the conflict and do not recommend a migration.
   - For a fresh target, suggest **Inside** when product repos are visible under `workspace/`; **Alongside** when separately open product repos are siblings of a coordinator target; **Single repo** when the target is identifiable as a product repo without conflicting coordinator signals; or **Custom** when the developer confirms a nonstandard arrangement. A Git root alone does not establish that it is a product repo. An empty target or missing evidence does not establish a custom layout.
   - State the recommendation in one sentence with the scan observation behind it (if evidence is insufficient or conflicting, ask where the product repos live relative to the target instead of preselecting a layout). Always offer **Inside**, **Alongside**, **Single repo**, and **Custom** with a short 1-line plain-language explanation of each choice, including on reruns:
     - **Inside** — Product repos live inside `<target>/workspace/<repo>` (self-contained multi-repo workspace).
     - **Alongside** — This folder coordinates sibling product repos sitting next to it (`../repo-a`, `../repo-b`).
     - **Single repo** — Framework attaches directly inside this single product repository (hidden from `git status`).
     - **Custom** — Product repo(s) live in custom folder path(s) you pick.
   - If **Inside** is chosen, check whether `<target>/workspace` already exists: if it exists as a file or link rather than a normal directory, report the conflict and stop; otherwise note whether `workspace/` does not exist yet (it will be created during preparation) or already contains Git repositories.
   - If **Custom** is chosen, immediately offer **`scripts/select_folder.py` first** so the developer can select their custom product repository folder(s) with the native OS folder picker (allowing multiple selections until finished, falling back to manual path input only if declined or headless). Never register discovered repos or grant access based on a recommendation alone. Save progress with `scripts/setup_state.py save --workspace <target> --step layout_selected --data '{"layout": "...", "custom_repo_paths": [...]}'`.

3. **Runtimes and hooks.** Ask which of Claude Code and VS Code/Copilot they want configured; allow multiple selections. When the current client is reliably identified by the host or the developer, recommend it and explain why; otherwise ask without a recommendation. Remember their answer for the developer-local interview and save `runtimes_selected` via `scripts/setup_state.py`.
   - **Layout-aware Git hooks check**: Portable hooks (`pre-commit`, `pre-push`) work across all four layouts (`inside`, `alongside`, `single-repo`, `custom`) whenever product Git repositories exist, because each hook shim points `ADF_WORKSPACE` back to `<target>`. Before asking the hooks question, check whether hook targets exist for the selected layout:
     - For **Inside**: if `<target>/workspace` does not exist yet or contains **zero Git repositories**, **do not ask the hooks question** — briefly note that `workspace/` has no cloned product repos yet (hooks can be added later by re-running `setup` once product repos are cloned under `workspace/`), never target the coordinator `<target>` folder itself, save `hooks_selected` (`[]`), and proceed to Step 4.
     - For **Single repo**: if `<target>` is not a Git repository root yet, **do not ask the hooks question** — briefly note why, save `hooks_selected` (`[]`), and proceed to Step 4.
     - Otherwise, introduce hooks simply: "Optional Git checks can help prevent unsafe commits and pushes." Ask whether to use them; if yes, ask them to identify each repository root where hooks should be installed; never infer targets from the layout. Show any confirmed product repo candidates (such as existing `<target>/workspace/<repo>` dirs or `Custom` paths — never the coordinator root in `Inside`/`Alongside`), and **offer `scripts/select_folder.py` first** whenever picking or adding repository folder paths. Explain that existing hooks and Git hook configurations are preserved, skipped installations are reported, and details are available in the preview. Grant no access to unnamed sibling repos. If the developer declines hooks, continue without them. Save `hooks_selected` via `scripts/setup_state.py`.

4. **Python prerequisite.** Detect Python 3.10 or later using available platform commands without changing the machine. Accept an existing compatible version; never silently upgrade it. Check its upstream support status against the Python release lifecycle when available. Python 3.10 has reached upstream end of life: warn that it no longer receives upstream security fixes, while allowing it to continue. If Python is unavailable, explain that a separate Python environment is needed and recommend a tested, supported, established version rather than assuming an official Python LTS exists. Do not claim a version is tested without evidence; if none is known, say so. Offer a platform-appropriate Python installation, describe its source and system changes, and obtain separate explicit confirmation before installing it. Use only a trusted, available installer or package manager; if unavailable, declined, or unsuccessful, report the blocker and stop. Never install Python silently or ask the developer to paste credentials. Save `python_checked` via `scripts/setup_state.py`.

5. **Preview changes.** Run the bundled `scripts/prepare_workspace.py` with the selected workspace, layout, and runtime identifiers (`claude-code`, `github-copilot`), plus `--hooks <repo-root> ...` when hooks were requested, without `--apply`. Use the confirmed Python executable and argument-safe process invocation. Present the returned file operations, directories, ignore additions, managed-state file, preserved files, conflicts, and per-repository hook actions (`create`, `update`, `unchanged`, `replace-legacy`, or `skip` with its reason). The helper does not modify the workspace or any repository during preview. If conflicts are reported, explain them and stop; never overwrite existing files or silently change layouts. A refresh requires the developer to request it explicitly, then re-run the preview with `--refresh`. Replacing a hook written by the retired installer requires separate explicit confirmation and `--replace-legacy-hooks`.

6. **Confirm changes and dependencies.** Explain that the approved changes create workspace-owned files and that setup will create or verify `<workspace>/.adf/venv` and may contact the package index for hash-verified PyYAML wheels. Explain that pip uses isolated configuration and that existing or incomplete environments are not overwritten. If hooks were requested, list the repositories and hook files that will be written; they are changed only after this confirmation. Obtain explicit confirmation of the displayed workspace and dependency changes; if declined, stop without changing the workspace.

7. **Apply.** Run the same preparation command with `--apply` and the exact `preview_hash` from the approved preview. If the preview changed, return to Step 5 and obtain fresh confirmation. The helper checks approved file writes, runtime discovery files, and the context ignore entry before reporting preparation. After preparation succeeds, run bundled `scripts/provision_python.py --workspace <workspace> --confirmed` with the confirmed Python executable, then record `scripts/setup_state.py save --workspace <workspace> --step workspace_prepared` (which promotes the pre-apply draft into `<workspace>/.adf/setup-state.json`). Report any failure, including partial state, without deleting or repairing user files.

8. **Report status and continue.** If the workspace was prepared, say **workspace prepared**, but do not yet claim **framework ready**. If provisioning failed, report that dependency setup is incomplete and stop. Otherwise continue with the team and developer configuration interview below. Remember which requested hooks were skipped and why, and do not claim that unverified runtimes, hooks, or providers work.

## Rules

- **Never** write credentials, API keys, or personal access tokens into `config/*.yaml`, `.mcp.json`, `.vscode/mcp.json`, `.adf/setup-state.json`, or `context/`.
- **Never** commit a single team-wide `runtime:` key in `config/providers.yaml` — each developer chooses their own runtime(s).
- **Always** offer the native OS folder picker (`scripts/select_folder.py`) first whenever a question lets the developer pick or add a directory path, and save step progress via `scripts/setup_state.py` after every completed step.
- **Never** attempt to self-approve, simulate, or bypass the out-of-band human confirmation gate in `scripts/uninstall_workspace.py`.
- Confirm auto-detected repository settings and MCP changes with the developer before writing files.

## Procedure

Use the confirmed workspace as the working directory and resolve all paths below from it. Use its managed Python interpreter in `.adf/venv` (`Scripts/python.exe` on Windows or `bin/python` on Unix) for Python helpers. For an existing bootstrapped workspace, `ADF_PYTHON` may select an isolated interpreter containing the pinned dependency instead. If neither is available, report the blocker; do not claim readiness.

### Step 1 — Team & Project Interview (shared `config/*.yaml`)

Skip any file that is already populated (or already recorded in `setup_state.py` when resuming) unless the developer asks to reconfigure it.

1. **External tools (`config/providers.yaml`)**:
   - Ask the developer to select one issue tracker: Jira, Azure Boards, or GitHub Issues. Ask for its project key. For each of "blocked", "in progress", and "ready for review", show the current suggested status and ask whether to keep or change it; record the team's exact names.
   - If Azure Boards is selected, offer: "Do you also use Azure DevOps for your code and documentation?" If yes, suggest Azure Repos and Azure Wiki; let the developer change either choice or add other documentation sources. Confirm the organization and project, and verify service availability only after the developer confirms the services are permitted.
   - Ask which documentation sources are used: Confluence, repository docs, or Azure Wiki. Allow multiple sources, or none; ask for the space key or path for each selected source. When **repository docs** (`repo-docs`) is selected and the developer wants to choose a custom docs folder path (other than confirming default `docs`), offer **`scripts/select_folder.py` first** to pick the folder visually. Save multiple sources in `docs.sources` as a list of `{type, space_key}` mappings, with legacy `docs.type` and `docs.space_key` empty. For a single source, preserve an existing legacy `docs.type` and `docs.space_key` configuration; use the list form for new selections. If none are selected, use legacy `docs.type: none`, an empty `space_key`, and an empty or absent `docs.sources`. Never silently replace existing choices or write both forms with values. Treat none as exclusive.
   - Confirm the Git host (GitHub or Azure DevOps), asking only if it was not already selected, its organization/project, and whether pull requests should open as drafts by default.
   - State the safe default: no external service is contacted until the developer confirms the selected services are permitted by their organization. Ask for that confirmation and allow restrictions to be specified; never assume missing policy means permission.
   - Save progress: `.agents/skills/setup/scripts/setup_state.py save --workspace <workspace> --step providers_configured`.

2. **Repositories (`config/repos.yaml`)**:
   - Show repository candidates found in the confirmed target, already-open folders, or `custom_repo_paths` chosen in Stage A, explaining where each was found. Ask which to register and whether to add more; never register a candidate automatically, inspect unopened siblings, or grant access without explicit confirmation. When adding any additional repository path, **offer `.agents/skills/setup/scripts/select_folder.py` first** so the developer can pick each repository folder with the native OS folder dialog.
   - For each repo, run the managed Python interpreter with `.agents/skills/setup/scripts/detect_repo.py <repo-path> --display-path <relative-path>` to auto-detect `default_branch`, `pr_template`, and `install`/`lint`/`test`/`build` commands.
   - Show the detected YAML snippet to the developer, confirm `branch_pattern` and commands, write it to `config/repos.yaml`, and save `repos_configured` via `setup_state.py`.

3. **Policies & evidence (`config/execution.yaml`, `config/evidence.yaml`)**:
   - Confirm `approvals.plan_before_code: true`, `approvals.before_pr: true`, `deploy.automatic: false`, `git.protect_default_branch: true`, and `fix_loop.max_attempts` (shipped value `3`), then save `policies_configured` via `setup_state.py`.
   - Confirm the `required` and `optional` evidence items in `config/evidence.yaml`, then save `evidence_configured` via `setup_state.py`.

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
   - Save `mcp_configured` via `.agents/skills/setup/scripts/setup_state.py`.

6. **Auth readiness & Git hooks**:
   - Guide the developer through browser-first sign-in for their selected providers: browser OAuth for Atlassian (`/mcp` in Claude Code or browser prompt in VS Code), built-in GitHub browser sign-in in VS Code, and interactive Microsoft browser sign-in on first tool call for Azure DevOps. Ask them to export `GITHUB_TOKEN` in their local shell profile only when using GitHub MCP in Claude Code (and `AZURE_DEVOPS_ORG` only if `--azure-org` was not set).
   - For plugin workspaces, report each hook that was written and each that was skipped with its reason. Written hooks are not proof of enforcement; claim enforcement only after a protected-branch commit is actually blocked. For an existing legacy workspace, confirm the developer's hook preferences before replacing legacy shims.

### Step 3 — Verify Readiness Loop (`Is everything ready?`)

7. Run the managed Python interpreter with `.agents/skills/setup/scripts/verify_setup.py --workspace <workspace-root>`.
8. Treat `LOCAL SETUP CHECK PASS` as a local file/configuration check only, not full framework readiness. If verification reports any failure:
   - Fix the failing configuration, symlink, ignore rule, or repo path.
   - Re-run the verifier until it exits `0` and prints **`LOCAL SETUP CHECK PASS`**.
9. Confirm with the developer that MCP servers respond in their runtime (e.g., `/mcp` in Claude Code), and that any requested hooks are actually installed and working. Report **framework ready** and run `.agents/skills/setup/scripts/setup_state.py save --workspace <workspace-root> --step framework_ready --status complete` only after these checks pass. If a requested hook or provider remains unverified, report the unmet condition and do not claim readiness.
