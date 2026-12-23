---
name: setup
description: Run an interactive setup interview to configure providers, MCP servers, repository settings, runtime adapters (Claude Code, Copilot), policies, and verify readiness across Layouts A, B, C, or custom paths.
---

# setup (Phase 1 — Setup & Configure)

Use this skill to prepare and configure the Agentic DevOps Framework for a team workspace or an individual developer's machine. Workspaces created by the removed legacy installer are treated as conflicts, not migrated silently. Never run the legacy bootstrap installer from the plugin. The legacy path remains available for existing bootstrapped workspaces.

## Hard Rules

- **Strict sequential order (`Q1` → `Q16`)**: Follow `Q1` through `Q16` in exact numerical order (`next_question` from `scripts/setup_state.py`). Use the runtime's question tool when available. Ask **at most ONE question per message**, explain choices in plain language, offer details on request, and **STOP and wait** for the developer's answer before moving to the next `Q#`. Never bundle two `Q#` questions into one message or jump out of order. Ask the developer for input rather than inferring consent. If they cancel or decline to continue at any point, stop without making further changes.
- **Zero credentials in chat or files**: **Never** ask the developer to paste, type, or share any password, token, PAT, API key, or secret in chat, and **never** write or pass credentials into `config/*.yaml`, `.mcp.json`, `.vscode/mcp.json`, `.adf/setup-state.json`, `context/`, or commands. When a local environment variable is needed (`GITHUB_TOKEN` for GitHub MCP in Claude Code), direct the developer to the step-by-step OS guide in `README.md` (`#mcp-sign-in-guide`) so they configure it in their own terminal outside chat.
- **Folder-picker-first**: Every question that lets the developer choose or add a folder path (`Q1`, `Q2` Custom, `Q4` hook repos, `Q9a` `repo-docs` folder, `Q11` repositories) must offer picking the folder through the native OS folder selection UI (`scripts/select_folder.py`) **first** before falling back to manual path typing.
- **Single MCP sign-in gate (`Q12` only)**: Sign into and verify **all** selected MCP servers together in `Q12` — never ask the developer to sign into MCPs anywhere else.
- **Conventional Branch standard**: Follow [Conventional Branch](https://conventionalbranch.org/) (`feature/{task_id}`, `bugfix/{task_id}`, `hotfix/{task_id}`, `release/{task_id}`, `chore/{task_id}`, defaulting to `feature/{task_id}`) automatically — **never ask** about branch names or `branch_pattern`.
- **Action transparency & human uninstall gate**: Before running a command or other action, briefly say what it will do and why. Never commit a single team-wide `runtime:` key in `config/providers.yaml`. Confirm auto-detected repository commands and MCP changes before writing files. **Never** attempt to self-approve, simulate, or bypass the out-of-band human confirmation gate in `scripts/uninstall_workspace.py`.

---

## Stage A — Workspace Preparation (`Q1` – `Q6`)

### `Q1` — Target Workspace Folder & Existing Setup Check
Inspect only the active workspace and any folders already open in the runtime (read-only; Do not enumerate unopened siblings or scan parent directories) so you can recommend a target folder based on what you see. Explain in plain language what the target folder is so the developer knows which one to pick:
- It is the main folder where they open their AI coding tool and where the framework's skills, `config/`, and local `context/` will live.
- **Single-repo project** → pick that **product repository's root folder** (framework files stay hidden from Git via `.git/info/exclude`).
- **Multi-repo project** → pick a **dedicated coordinator folder** (holding `workspace/<repos>` inside it or sitting next to sibling product repos — not inside one of the product repos).

Present your evidence-based recommendation and offer choices:
- **One folder open**: state what it looks like, recommend confirming `<active-path>` with the reason why (noting when to pick a separate coordinator folder instead), and offer: (1) confirm `<active-path>` *(Recommended)*, (2) **Browse for a folder…** (`scripts/select_folder.py`), or (3) type an existing folder path.
- **Multiple folders open**: describe what each open root looks like, recommend the best open target based on visible evidence (or ask without preselecting if equally plausible), and offer **Browse for a folder…** (`scripts/select_folder.py`) first for any other path.
- **No workspace open** (or whenever **Browse for a folder…** is chosen): tell the developer you are opening the native folder dialog and why, then run bundled `scripts/select_folder.py` (`--initial-dir <active-path>` when available) with an available Python 3 interpreter. Exit `2` means cancelled (ask whether to stop setup making no changes or pick/type a path); exit `3` (`GUI_UNAVAILABLE`) or no Python yet means fall back to typing an existing folder path.
- Do not create a missing target. If the target changes, discard prior observations and inspect the new target.

**Existing setup check on confirmed `<target>`**: Run bundled `scripts/setup_state.py inspect --workspace <target>`:
- **If `status` is `"incomplete"`**: Summarize what is already configured (`completed_steps`, saved `data`, and any `pending_mcps` that failed earlier) and offer **2 options**:
  1. **Continue setup** — jump directly to the reported `next_question` (`Q#`).
  2. **Start all over** — run `scripts/setup_state.py reset --workspace <target>` (if `.adf/managed-files.json` exists in `<target>`, run the surgical uninstall flow below first so partial framework files are removed after human confirmation, then restart at `Q2`).
- **If `status` is `"complete"`**: Report that setup is already complete, show the current configuration summary, and offer **2 options**:
  1. **Make changes** — jump directly to the `Q#` they want to update (or preview a `--refresh` of unmodified framework files).
  2. **Delete the framework** — ask whether to remove or keep **Claude Code** and/or **GitHub Copilot** runtime/MCP files (`--keep-runtimes`), run `scripts/uninstall_workspace.py --workspace <target> [--keep-runtimes ...]` without `--apply` to preview surgical framework-only deletions and shared-file edits (project files and promoted specs are never erased), confirm in chat, and inform the developer that `--apply <preview_hash>` opens a **native OS human confirmation dialog** (or `/dev/tty` code) that only the human can approve.
- **If `status` is `"fresh"`**: Save `scripts/setup_state.py save --workspace <target> --step target_selected` and advance to `Q2`.

### `Q2` — Choose Workspace Layout
Keep this question short and clear. Inspect only `<target>` and already-open folders (existing framework layout/paths, Git root/worktree metadata, and direct children of `<target>/workspace`). Never treat a registered path as permission to inspect it; if a folder is inaccessible or open-folder metadata is unavailable, say so and use only visible evidence.
- Consider a previously configured layout first if it agrees with visible evidence. If it conflicts, explain the conflict and do not recommend a migration.
- For a fresh target, suggest **Inside** when product repos are visible under `workspace/`; **Alongside** when separately open product repos are siblings of a coordinator target; **Single repo** when `<target>` is identifiable as a product repo without conflicting coordinator signals; or **Custom** when confirmed by the developer. A Git root alone does not establish that it is a product repo. An empty target or missing evidence does not establish a custom layout.
- State the scan-based recommendation in one sentence (or ask where product repos live relative to `<target>` if evidence is insufficient/conflicting). Always offer **Inside**, **Alongside**, **Single repo**, and **Custom** with a short 1-line explanation of each, including on reruns:
  - **Inside** — Product repos live inside `<target>/workspace/<repo>` (self-contained multi-repo workspace).
  - **Alongside** — This folder coordinates sibling product repos next to it (`../repo-a`, `../repo-b`).
  - **Single repo** — Framework attaches directly inside this single product repo (hidden from `git status`).
  - **Custom** — Product repo(s) live in custom folder path(s) you pick.
- If **Inside** is chosen, check `<target>/workspace`: if it exists as a file or link, report the conflict and stop.
- If **Custom** is chosen, immediately offer **`scripts/select_folder.py` first** to pick custom product repository folder(s) (allowing multiple picks until finished). Never register discovered repos or grant access based on a recommendation. Save `layout_selected` (`layout`, `custom_repo_paths`) via `setup_state.py`.

### `Q3` — Select AI Coding Runtime(s)
Ask which runtime(s) to configure: **Claude Code**, **GitHub Copilot (VS Code)**, or **both** (multiple allowed); recommend the active client only when reliably known and explain why. Save `runtimes_selected` via `setup_state.py`.

### `Q4` — Optional Git Safety Hooks
Portable hooks (`pre-commit`, `pre-push`) work across all 4 layouts whenever product Git repositories exist. Check eligibility before asking:
- **Inside**: if `<target>/workspace` does not exist yet or contains **zero Git repositories**, **do not ask the hooks question** — briefly note that `workspace/` has no cloned product repos yet (hooks can be added later via `setup`), never target the coordinator `<target>` folder, save `hooks_selected` (`[]`), and proceed to `Q5`.
- **Single repo**: if `<target>` is not a Git repository root yet, **do not ask the hooks question** — briefly note why, save `hooks_selected` (`[]`), and proceed to `Q5`.
- Otherwise, introduce hooks simply: *"Optional Git checks can help prevent unsafe commits and pushes."* Ask whether to use them (`Yes` / `No`). If `Yes`, ask the developer to identify each repository root where hooks should be installed; never infer targets from the layout. Offer visible product repo candidates (`workspace/<repo>` or `Custom` paths — never the coordinator root in `Inside`/`Alongside`) and **offer `scripts/select_folder.py` first** to pick/add repo folders. Existing hooks and `core.hooksPath` are preserved and reported in the preview; grant no access to unnamed sibling repos. Save `hooks_selected` via `setup_state.py`.

### `Q5` — Python 3.10+ Prerequisite *(asks only if missing)*
Detect Python 3.10+ without changing the machine; accept any compatible version without silent upgrades. Warn if Python 3.10 is detected (upstream security EOL) while allowing it to continue. Only if Python 3.10+ is unavailable: explain that an isolated Python environment is needed, recommend a tested/supported version (without claiming untested versions or assuming a Python LTS exists), describe the trusted installer and system changes, and obtain separate explicit confirmation before installing it. Never install Python silently. If unavailable, declined, or unsuccessful, report the blocker and stop. Save `python_checked` via `setup_state.py`.

### `Q6` — Review Dry-Run Preview & Confirm Workspace Preparation
1. Run bundled `scripts/prepare_workspace.py` with `--workspace`, `--layout`, `--runtimes` (`claude-code`, `github-copilot`), and `--hooks <repo-root> ...` when requested, **without `--apply`**. Display all planned file operations, directories, ignore additions, managed-state file, preserved files, conflicts, and per-repo hook actions (`create`, `update`, `unchanged`, `replace-legacy`, `skip`). If conflicts exist, explain them and stop (a refresh requires explicit request + `--refresh`; replacing retired-installer hooks requires separate confirmation + `--replace-legacy-hooks`).
2. Explain that confirming writes workspace-owned files and creates/verifies `<workspace>/.adf/venv` (downloading hash-verified `PyYAML` wheels via isolated `pip` without overwriting existing/incomplete environments), listing any hook files to be written. Ask for explicit confirmation; if declined, stop without changing the workspace.
3. On approval, run `prepare_workspace.py` with `--apply <preview_hash>` (re-preview if hash changed), run `scripts/provision_python.py --workspace <workspace> --confirmed` (stopping if provisioning fails without deleting user files), save `workspace_prepared` via `setup_state.py`, report **workspace prepared** (do **not** yet claim **framework ready**), and continue to `Q7` using `<workspace>/.adf/venv` (`Scripts/python.exe` on Windows or `bin/python` on Unix; or `ADF_PYTHON` on legacy workspaces).

---

## Stage B & C — Tools, Repositories, Single MCP Sign-In & Readiness (`Q7` – `Q16`)

*(Skip any `Q#` already completed when resuming unless the developer chose `Make changes`.)*

### `Q7` — Choose Issue Tracker Platform
Ask the developer to pick their issue tracker tool individually (do **not** offer bundled stack presets upfront, and do **not** ask for project keys or status names here — those are fetched from MCP in `Q13`):
- **Jira**, **Azure Boards**, or **GitHub Issues**.
- *Additive Azure DevOps shortcut (`Q7a` — ask ONLY when **Azure Boards** is picked)*: Ask *"Do you also want to use the full Azure DevOps stack (Azure Repos for code and Azure Wiki for documentation)?"*
  - If **Yes**: pre-select **Azure Repos** (`azure-devops`) for Git host and **Azure Wiki** for documentation — while still allowing the developer to switch Git host in `Q8` or **add extra documentation sources** (such as `Repository docs` or `Confluence`) in `Q9`.
Save `tracker_selected` via `setup_state.py`.

### `Q8` — Choose Git Host & Draft PR Preference
- If `Q7a` pre-selected **Azure Repos**, confirm whether pull requests should open as **drafts by default** (`Yes` / `No`, default `No`, allowing them to change Git host if needed).
- Otherwise, ask the developer to pick their Git host (**GitHub** or **Azure DevOps** — recommending **GitHub** if **GitHub Issues** was picked in `Q7`) and whether pull requests open as **drafts by default** (`Yes` / `No`, default `No`).
- **Do not ask** for the Git organization/owner name or branch patterns. Save `git_host_selected` via `setup_state.py`.

### `Q9` — Choose Documentation Source(s) (& `Q9a` Repo-Docs Folder)
- If `Q7a` already pre-selected **Azure Wiki**, note that **Azure Wiki** is selected and ask whether they want to **keep just Azure Wiki** or **also add** **Repository docs** (`repo-docs`) and/or **Confluence** (or change the selection).
- Otherwise, ask the developer to pick their documentation tool(s): **Confluence**, **Repository docs** (`repo-docs`), **Azure Wiki**, or **None** (multiple allowed; `None` is exclusive; do **not** ask for Confluence/Wiki space keys yet — those are fetched in `Q14`).
- **`Q9a` *(ask right after `Q9` ONLY when `Repository docs` is included)***: Check whether a docs folder (e.g. `docs/` or `documentation/`) is already detected in the target/repo:
  - **If detected**: show the detected path (e.g. `docs`) and ask: (1) **Use detected `<path>` *(Recommended)***, or (2) **Change folder…** (runs `.agents/skills/setup/scripts/select_folder.py`).
  - **If not detected**: run/offer `.agents/skills/setup/scripts/select_folder.py` as its own question so the developer selects the docs folder visually via the native OS UI.
Save `docs_sources_selected` via `setup_state.py`.

### `Q10` — Confirm Company / Client External Service Permission
Resolve the exact deduplicated MCP set needed for the tools picked in `Q7`–`Q9` via `.agents/skills/setup/scripts/render_mcp_config.py --tracker <tracker> --git-host <git_host> --docs <comma-docs> --resolve-only` (for example, `Jira` + `Confluence` needs only **`atlassian`**; `Azure Boards` + `Azure Repos` + `Azure Wiki` needs only **`azure-devops`**; `GitHub Issues` + `GitHub` needs only **`github`**; `repo-docs` adds no MCP). State the safe default clearly: no external service is contacted until the developer confirms the selected services are permitted by their organization. Ask clearly:
> *"Does your company or client policy allow connecting your AI coding tool to `<list selected external services>`?"*
- **(1) Yes — connect via browser sign-in *(Recommended)***
- **(2) Yes, with specific restrictions** *(ask them to state what is restricted and record it; never assume missing policy means permission)*
- **(3) Not right now — configure offline manually** *(skips live MCP connection in `Q12` and uses manual lookup in `Q13`/`Q14`)*
Save `org_policy_confirmed` via `setup_state.py`.

### `Q11` — Register Repositories & Confirm Auto-Detected Commands (`config/repos.yaml`)
1. Show repository candidates found in `<workspace>`, already-open folders, or `custom_repo_paths` from `Q2`, explaining where each was found. Ask which to register and whether to add more; never register a candidate automatically, inspect unopened siblings, or grant access without explicit confirmation. When adding any repository path, **offer `.agents/skills/setup/scripts/select_folder.py` first**.
2. For each selected repo, run managed Python with `.agents/skills/setup/scripts/detect_repo.py <repo-path> --display-path <relative-path>` (and `--print-remote-meta` to silently capture any Git remote `org`/`project` for `Q12`/`Q13`). `detect_repo.py` automatically sets [Conventional Branch](https://conventionalbranch.org/) (`feature/{task_id}`) — **do not ask about branch names or `branch_pattern`**.
3. Show the detected `default_branch`, `pr_template`, and `install` / `lint` / `test` / `build` commands, ask the developer to confirm (or adjust commands), write `config/repos.yaml`, and save `repos_configured` via `setup_state.py`.

### `Q12` — Write Deduplicated MCP Config & Sign In to ALL Needed MCPs (Single Auth Gate)
Consult `references/layouts-and-runtimes.md` and `references/mcp-catalog.yaml`.
1. *(Only if `Alongside` or `Custom` has external repository paths outside `<workspace>`)*: Ask explicit permission before syncing external repo visibility via `.agents/skills/orchestration/repos.sh sync-settings --workspace <workspace>` — which updates `permissions.additionalDirectories` in `.claude/settings.json` for **Claude Code** and creates/updates `<workspace-name>.code-workspace` **only** when **GitHub Copilot** (or **both**) is configured (tell Copilot / VS Code users to open `<workspace-name>.code-workspace` via **File → Open Workspace from File…** so Copilot sees all repositories together; Claude-only workspaces never get a `.code-workspace` file).
2. Use the deduplicated MCP `<list>` resolved from `Q7`–`Q9` (`atlassian`, `github`, and/or `azure-devops`). If `<list>` is empty (or offline mode was chosen in `Q10`), explain that no external MCP connection is needed now and skip to `Q13`.
3. Preview MCP config first using `.agents/skills/setup/scripts/render_mcp_config.py` without `--output` (passing `--azure-org <org>` if `azure-devops` is in `<list>` and `<org>` was detected from `detect_repo.py --print-remote-meta`; only if `azure-devops` is in `<list>` and `<org>` could not be detected from Git remotes, ask for the Azure DevOps org name referencing `README.md#how-to-find-your-project--space-keys`), ask confirmation, and write:
   - **Claude Code** → `--runtime claude-code --providers <list> --output .mcp.json`
   - **GitHub Copilot** → `--runtime github-copilot --providers <list> --output .vscode/mcp.json`
   *(Existing identical files are preserved; if a file differs, stop and ask for manual integration rather than overwriting.)*
4. **Sign in once per deduplicated MCP right here & verify before continuing**:
   - Guide the developer to authenticate **each** deduplicated MCP server in `<list>` now (for example, signing into `atlassian` once covers both Jira and Confluence; point to `README.md#mcp-sign-in-guide` and **never ask for tokens in chat**):
     - **Atlassian**: Browser OAuth (`/mcp` in Claude Code or VS Code browser prompt).
     - **GitHub**: Built-in browser OAuth in VS Code; in Claude Code, point the developer to `README.md#mcp-sign-in-guide` to set `GITHUB_TOKEN` in their own local OS shell profile outside chat and reload `/mcp`.
     - **Azure DevOps**: Interactive Microsoft browser sign-in window on first connection (or `az login`).
   - Test each permitted MCP server with a lightweight read-only check so **every** needed MCP is verified signed-in **before** moving to `Q13`.
   - **If any MCP fails to sign in or respond**: tell the developer clearly which MCP failed and why, and offer **2 options**:
     1. **Try signing in again** — re-verify that MCP right here in `Q12`.
     2. **Continue setup anyway** — explicitly warn the developer that **`<failed-mcp>` will NOT work until they run the `setup` skill again later to finish connecting it**, and record `<failed-mcp>` in `pending_mcps` when saving `mcp_configured` via `setup_state.py`. (Clear `pending_mcps: []` only when all needed MCPs succeed.)

### `Q13` — Select Issue Tracker Project (& Auto-Fetch Workflow Statuses)
Ask this as its own single question (do **not** bundle documentation space selection into `Q13`):
- *When the tracker MCP is connected*: Query accessible projects (`KEY — Name`) via MCP and present them as a selectable question list so the developer picks their project. Immediately query that selected project's live workflow statuses from MCP context, auto-map `on_hold`, `in_progress`, and `ready_for_review`, and show the detected status mapping for quick 1-click confirmation (or adjustment).
- *Fallback ONLY if the tracker MCP was skipped in `Q12` or offline in `Q10`*: Ask for the Project Key with an inline lookup hint referencing `README.md#how-to-find-your-project--space-keys`, and confirm status names (`Blocked`, `In Progress`, `In Review`).
Save `project_selected` via `setup_state.py`.

### `Q14` — Select Documentation Space / Wiki (`config/providers.yaml`)
- **If neither `Confluence` nor `Azure Wiki` was selected in `Q9`** (for example, only `repo-docs` or `None` was selected): **do not ask a question here** — assemble and write `config/providers.yaml` (auto-populating `git.org` from the connected Git MCP or `detect_repo.py --print-remote-meta`), save `docs_space_selected` via `setup_state.py`, and proceed directly to `Q15`.
- **When `Confluence` and/or `Azure Wiki` was selected in `Q9`**:
  - *When the docs MCP (`atlassian` / `azure-devops`) is connected*: Query accessible spaces/wikis (`KEY — Name`) from the already-signed-in MCP and present them as a selectable question list so the developer picks their space(s).
  - *Fallback ONLY if that docs MCP was skipped in `Q12` or offline in `Q10`*: Ask for the Space Key referencing `README.md#how-to-find-your-project--space-keys`.
- Auto-populate `git.org` from the connected GitHub / Azure DevOps MCP or `detect_repo.py --print-remote-meta` (never ask for `git.org` unless neither MCP nor a Git remote exists). Save documentation sources in `docs.sources` (`[{type, space_key}]`) with legacy `docs.type` and `docs.space_key` empty (preserving an existing legacy single-source form if unchanged; use `docs.type: none` with empty `space_key` and empty `docs.sources` when `None` was chosen; never populate both forms). Write `config/providers.yaml` and save `docs_space_selected` via `setup_state.py`.

### `Q15` — Confirm Execution & Gate Policies (`config/execution.yaml`)
Show a concise summary of the safety defaults (`approvals.plan_before_code: true`, `approvals.before_pr: true`, `deploy.automatic: false`, `git.protect_default_branch: true`, `fix_loop.max_attempts: 5`) and ask to **Keep defaults *(Recommended)*** or customize. Save `policies_configured` via `setup_state.py`.

### `Q16` — Confirm Validation Evidence (`config/evidence.yaml`) & Final Verification
1. Show the `required` (`tests_passed`, `lint_passed`, `build_passed`, `acceptance_criteria_verified`) and `optional` evidence items in `config/evidence.yaml` and ask to **Keep defaults *(Recommended)*** or customize.
2. Run `.agents/skills/setup/scripts/verify_setup.py --workspace <workspace-root>` (fixing any local config/ignore issue until it prints **`LOCAL SETUP CHECK PASS`**) and report installed vs. skipped Git hooks (claiming hook enforcement only after a protected-branch commit is verified blocked). Do **not** ask to sign into MCPs again here.
3. **Final status**:
   - If `pending_mcps` is empty (all needed MCPs verified in `Q12`) and requested hooks are verified: run `setup_state.py save --workspace <workspace-root> --step framework_ready --status complete` and report **framework ready**.
   - If any MCP was deferred in `Q12` (`pending_mcps` non-empty) or a requested hook/provider remains unverified: save `framework_ready` (which keeps `status: "incomplete"` while `pending_mcps` remain), do **not** claim **framework ready**, and remind the developer to run the `setup` skill again later to finish connecting the remaining MCP(s).
