# Agentic DevOps Framework

A reusable, runtime-agnostic DevOps workflow framework for **Claude Code** and **GitHub Copilot**.

It guides engineering work from issue ticket to reviewed pull request through four phase skills — **`setup`**, **`understand-and-plan`**, **`develop-and-validate`**, and **`deliver`** — plus an optional **`orchestration`** coordinator and a read-only local **`dashboard`**, with deterministic safety gates enforced across runtimes.

### Key Guarantees
- **Mixed-runtime teams**: Developers on the same project can independently use **Claude Code**, **GitHub Copilot (VS Code)**, or both over the same shared `AGENTS.md`, `.agents/skills/`, and `config/*.yaml` contracts.
- **Zero-touch plugin install**: Adding the plugin does **not** modify your workspace, start MCP servers, install Git hooks, or grant sibling repo access. Every workspace write is shown in a dry-run preview first and applied only after your explicit approval.
- **Hard safety gates**: Plan approval before code (**Approval Gate 1**), protected default branches, required validation evidence checks, a 9-point documentation review, and PR approval (**Approval Gate 2**) — no automatic deployments.
- **Zero committed secrets**: Configs and generated MCP files never contain API keys or tokens; authentication uses browser OAuth or local shell environment variables.

---

## Prerequisites

- **Git** installed locally, with your AI client authorized to access the repositories you work with (never paste tokens or passwords into chat).
- **Python 3.10 or newer** (`3.11+` recommended; Python `3.10` is accepted with an end-of-life security notice).
  - You do **not** need to run `pip install` manually or install Ruby. During setup, the framework provisions an isolated `<workspace>/.adf/venv` virtual environment with a hash-verified `PyYAML` dependency after your confirmation.
- **Node.js / `npx`** *(only if using the Azure DevOps stdio MCP server)*.

---

## Workspace Layout Options

Before running setup, decide how you want the framework arranged relative to your product repository (or repositories). During the `setup` interview, the agent inspects only your open target folder, explains what it sees, and recommends a layout — while always letting you choose any of the four options:

| Layout | How It Works | Open Your Editor In | How Git Stays Clean | Best For |
|---|---|---|---|---|
| **`inside`** *(Layout A)* | Product repos are cloned inside `<framework-workspace>/workspace/<repo>`. | The framework workspace root | `.gitignore` ignores `workspace/` and `.adf/` (including `.adf/context/`) | Multi-repo stories managed from one self-contained coordinator folder |
| **`alongside`** *(Layout B)* | The framework coordinator folder sits beside existing sibling repos (`../repo-a`, `../repo-b`). | The framework workspace root | `.gitignore` in the coordinator folder *(product repos untouched)* | Teams that already keep sibling repos checked out side by side |
| **`single-repo`** *(Layout C)* | Framework entrypoints live directly inside one existing product repo root. | That product repository | `.git/info/exclude` hides framework files from `git status` without altering the repo's `.gitignore` | Single-repository projects where developers open the repo directly |
| **`custom`** | Any nonstandard folder arrangement you confirm during setup. | Your chosen target folder | `.git/info/exclude` if the target has a `.git` directory, otherwise `.gitignore` | Monorepos or custom directory layouts that don't fit A, B, or C |

### Directory Examples

```text
# Layout A: inside                     # Layout B: alongside                  # Layout C: single-repo
my-devops-workspace/                   parent-folder/                         my-product-repo/
├── AGENTS.md / CLAUDE.md              ├── devops-workspace/  <-- open here   ├── src/
├── .agents/skills/                    │   ├── AGENTS.md / CLAUDE.md          ├── docs/ (or context/)   (general repo
├── config/*.yaml                      │   ├── .agents/skills/                │   └── repo-context.md    docs/context)
├── .adf/context/     (gitignored)     │   ├── config/*.yaml                  ├── AGENTS.md / CLAUDE.md (excluded via
└── workspace/        (gitignored)     │   └── .adf/context/  (gitignored)    ├── .agents/skills/        .git/info/exclude)
    ├── service-api/                   ├── service-api/                       └── .adf/context/
    └── web-frontend/                  └── web-frontend/
```

> **External repository access (`alongside` / `custom`)**: When product repositories live outside the workspace root, setup asks for explicit permission before running `repos.sh sync-settings` — adding registered repo paths to `permissions.additionalDirectories` in `.claude/settings.json` for **Claude Code**, and generating `<workspace>.code-workspace` **only** when **GitHub Copilot** (or **both**) is selected so VS Code opens the coordinator and all external repos together in one window.

---

## Step-by-Step Setup Guide

### Step 1 — Install the Framework Plugin

Choose your AI coding tool below. Installing the plugin only makes the `setup` skill discoverable; it makes **no changes** to your files until you run `setup` and approve its preview.

#### Option A: Claude Code
1. Inside an active Claude Code session (v2.1.275+), add the marketplace and install the **`agentic-devops`** plugin in one step:
   ```text
   /plugin install agentic-devops --marketplace MadeColombia/Agentic-DevOps-Framework
   ```
   *(Or in two steps: `/plugin marketplace add https://github.com/MadeColombia/Agentic-DevOps-Framework.git` followed by `/plugin` → install **`agentic-devops`** from **`agentic-devops-framework`**. See [Claude Code plugin docs](https://code.claude.com/docs/en/plugins/install).)*
2. Open Claude Code in the folder you want to prepare and prompt:
   ```text
   Run the setup skill
   ```

#### Option B: GitHub Copilot (VS Code)
1. Enable Agent Plugins in VS Code settings (`chat.plugins.enabled`: `true`), subject to your organization's policy ([VS Code Agent Plugins docs](https://code.visualstudio.com/docs/agent-customization/agent-plugins)).
2. Install the plugin from the Git repository using either method:
   - **Command Palette**: Run **`Chat: Install Plugin from Source`** and enter:
     ```text
     https://github.com/MadeColombia/Agentic-DevOps-Framework.git
     ```
   - **Agent Customizations UI / Settings**: Open **`Chat: Open Customizations`** → **Plugins** → **`+`** and paste the URL above (or add `"MadeColombia/Agentic-DevOps-Framework"` to `chat.plugins.marketplaces`).
3. Open your target workspace folder in VS Code and ask Copilot Chat:
   ```text
   Run the setup skill
   ```
> **Sharing a prepared workspace with Copilot**: Once any team member prepares a workspace with `--runtime github-copilot` (or both runtimes), opening that folder in VS Code automatically exposes `AGENTS.md`, `.github/copilot-instructions.md`, `.agents/skills/`, and `.vscode/mcp.json` even without installing the plugin first.

---

### Step 2 — Workspace Preparation (Preview & Apply)

When `setup` starts, it walks through an interactive, one-question-at-a-time preparation phase before writing anything:

1. **Confirm Target Folder & Check Existing Setup**:
   - Explains whether to pick a single product repo root or a multi-repo coordinator folder, recommends a target based on what is open in your editor, and offers the **native OS folder picker dialog** (`Browse for a folder…`) first whenever picking or adding any directory path.
   - **Automatic step-by-step save & resume**: Every setup step is saved automatically. If setup was interrupted earlier, re-running `setup` shows what was already configured and offers **Continue setup** or **Start all over**. If setup is already complete, re-running `setup` offers **Make changes** or **Delete the framework** (see [Updating, Resuming, or Uninstalling](#updating-resuming-or-uninstalling)).
2. **Choose Workspace Layout**: Shows a concise scan-based recommendation plus a 1-line explanation of **`Inside`**, **`Alongside`**, **`Single repo`**, and **`Custom`** (opening the native OS folder picker automatically if you pick **`Custom`**).
3. **Select Runtime(s) & Optional Git Hooks**:
   - Pick **Claude Code**, **GitHub Copilot**, or **both**.
   - Portable Git hooks (`pre-commit` and `pre-push`) work across **all 4 layouts** whenever product Git repositories exist. If you chose **`Inside`** before any product repos are cloned into `workspace/` (or **`Single repo`** before `git init`), setup skips the hook question automatically until repos exist. When enabled, you pick target repositories via candidates or the native folder picker — existing custom hooks and `core.hooksPath` configs are never overwritten silently.
4. **Check Python**: Detects Python 3.10+ without modifying your global Python installation.
5. **Review Dry-Run Preview**: Runs `prepare_workspace.py` in preview mode and displays every file to be created, ignore rule addition, preserved file, conflict, and per-repo hook action.
   - *Cancelling here leaves your folder completely untouched.*
6. **Approve & Provision**: After you confirm, setup writes the workspace-owned files and creates `<workspace>/.adf/venv` with hash-locked `PyYAML`. At this point the workspace status is **`workspace prepared`**.

#### Runtime Files Created in a Prepared Workspace

| Runtime Selected | Workspace Entrypoints & Discovery Files | MCP Config File | Enforcement Layer |
|---|---|---|---|
| **Claude Code** | `CLAUDE.md` (`@AGENTS.md`), `.claude/skills/*` *(managed copies)*, `.claude/settings.json` | `.mcp.json` | `.claude/settings.json` (`deny`/`ask` rules), optional `PreToolUse` hook + portable Git hooks |
| **GitHub Copilot** | `AGENTS.md`, `.github/copilot-instructions.md`, `.agents/skills/*` | `.vscode/mcp.json` | Portable Git hooks (`pre-commit`, `pre-push`) + `scripts/gate-check.sh` |

#### Updating, Resuming, or Uninstalling
- **Resume an interrupted setup**: Re-run `setup` in the folder — it summarizes completed steps and lets you **Continue** from the exact next step or **Start all over**.
- **Refresh after a plugin update**: Re-running setup preserves your customized `config/*.yaml`. Ask setup to preview a **`--refresh`** to update unmodified framework files. Workspaces created by the retired `scripts/install.sh` installer are reported as conflicts for manual integration.
- **Delete / Uninstall the framework**: Re-run `setup` on a completed workspace and choose **Delete the framework**:
  - Lets you choose whether to also remove or **keep** your **Claude Code** and/or **GitHub Copilot** runtime & MCP configurations (`--keep-runtimes`).
  - Surgically deletes **only** framework-owned files and edits shared files (`.gitignore`, `.git/info/exclude`, `.mcp.json`, `.vscode/mcp.json`, `.claude/settings.json`) to strip framework blocks while leaving **100% of your project source, promoted specs, and custom settings untouched**.
  - Protected by a **strict out-of-band human confirmation gate** (a native OS confirmation modal defaulting to *Cancel*, or a `/dev/tty` one-time code on headless SSH) so an AI agent cannot self-approve deletion.

---

### Step 3 — Tools, Single MCP Sign-In & Auto-Discovered Project Setup (`Q7` – `Q16`)

Setup asks **one question at a time in strict `Q1` → `Q16` order** and saves progress after every step. You pick each tool individually, setup automatically deduplicates them into **only the exact MCP(s) needed** (e.g. choosing *Jira + Confluence* requires only **`atlassian`**; *Azure Boards + Azure Repos + Azure Wiki* requires only **`azure-devops`**), and **MCP browser sign-in happens first** so you don't have to look up org names, project keys, or workflow statuses by hand:

1. **Choose Your Tools & Confirm Org Permission (`Q7` – `Q10`)**:
   - **`Q7` Issue tracker**: Pick `Jira`, `Azure Boards`, or `GitHub Issues`. *(If you pick `Azure Boards`, setup asks whether you also want the full Azure DevOps stack — Azure Repos + Azure Wiki — while still letting you keep adding extra docs sources like `Repository docs` or `Confluence` in `Q9`.)*
   - **`Q8` Git host & PR default**: Pick `GitHub` or `Azure DevOps` and whether PRs open as drafts by default *(never asks for org/owner names or branch patterns)*.
   - **`Q9` Documentation source(s)**: Pick `Confluence`, `Repository docs` (`repo-docs`), `Azure Wiki`, or `None` *(multiple allowed)*. If you include `Repository docs` (`Q9a`), setup shows any detected docs folder (like `docs/`) with an option to change it via the native OS folder picker, or opens the folder picker directly if none is detected.
   - **`Q10` Organization permission**: Confirms your company/client policy allows connecting to the selected external services (or lets you specify restrictions / offline mode).
2. **Register Repositories (`Q11` — `config/repos.yaml`)**:
   - Pick repositories via detected candidates or the **native OS folder picker**.
   - Auto-detects `default_branch`, Git remote org/owner, PR template, and `install` / `lint` / `test` / `build` commands, and automatically sets the [Conventional Branch](https://conventionalbranch.org/) standard (`feature/{task_id}`, `bugfix/{task_id}`, `hotfix/{task_id}`, `release/{task_id}`, `chore/{task_id}`, defaulting to `feature/{task_id}`).
3. **Connect & Sign In Once Per Needed MCP (`Q12`)**:
   - Previews and writes secret-free `.mcp.json` (Claude Code) and/or `.vscode/mcp.json` (VS Code / Copilot) containing **only** the deduplicated MCP(s) for your chosen tools, guides you through signing in right here (see [MCP Sign-In Guide](#mcp-sign-in-guide)), and verifies each connection before moving on.
   - **If an MCP fails to connect**: Setup lets you either **(1) Try again** right away, or **(2) Continue setup anyway** (recording that MCP as pending and warning that it will not work until you re-run `setup` later to finish connecting it).
4. **Pick Your Project (`Q13`) & Documentation Space (`Q14`) From Connected MCPs (`config/providers.yaml`)**:
   - **`Q13` Select Issue Tracker Project**: Lists your accessible projects straight from the signed-in MCP so you pick in one click, and automatically pulls that project's **live workflow statuses** (`on_hold`, `in_progress`, `ready_for_review`) and **Git org/owner**.
   - **`Q14` Select Confluence Space / Azure Wiki** *(skipped automatically if you only chose `repo-docs` or `None`)*: Lists accessible spaces/wikis from the already-signed-in MCP as its own separate question. *(If an MCP was deferred or offline, setup falls back to [How to Find Your Project & Space Keys](#how-to-find-your-project--space-keys)).*
5. **Confirm Policies, Evidence & Final Readiness (`Q15` – `Q16`)**:
   - Confirms `config/execution.yaml` (`Q15`) and `config/evidence.yaml` (`Q16`) defaults, runs `verify_setup.py` (`LOCAL SETUP CHECK PASS`), and reports **`framework ready`** once all needed MCPs and requested hooks are verified.

<details>
<summary><strong>Example: Multiple documentation sources in <code>config/providers.yaml</code></strong></summary>

```yaml
docs:
  type: ""
  space_key: ""
  sources:
    - type: repo-docs
      space_key: docs
    - type: confluence
      space_key: TEAM
```

For a single legacy source, keep `type` and `space_key` populated with `sources` empty or omitted (do not populate both forms at once). When no documentation source is used, set `type: none` with an empty `space_key` and empty `sources`.
</details>

---

## Available MCP Servers & Sign-In Reference

> **Security rule — Never share credentials with the AI**: The framework and setup skill **never** ask you to type or paste a password, Personal Access Token (PAT), or API key into chat, and **never** write secrets into any file. Always sign in through your browser or set environment variables in your own local OS terminal outside chat.

The framework ships a secret-free MCP catalog ([`.agents/skills/setup/references/mcp-catalog.yaml`](.agents/skills/setup/references/mcp-catalog.yaml)):

| Catalog Entry | Used For | Transport & Endpoint / Command | How You Authenticate Locally (Browser-First) |
|---|---|---|---|
| **`atlassian`** | **Jira** (issues) & **Confluence** (docs) | **HTTP** — `https://mcp.atlassian.com/v2/mcp` | **Browser OAuth** *(both runtimes)*: Run `/mcp` in Claude Code or sign in when prompted in VS Code. Zero tokens or env vars needed. |
| **`github`** | **GitHub** (repos, PRs) & **GitHub Issues** | **HTTP** — `https://api.githubcopilot.com/mcp/` | **VS Code / Copilot**: **Built-in Browser OAuth** (automatic — no token needed).<br>**Claude Code**: Set `GITHUB_TOKEN` in your local OS environment outside chat *(GitHub's remote endpoint blocks third-party OAuth registration outside VS Code)*. |
| **`azure-devops`** | **Azure Boards**, **Azure Repos**, & **Azure Wiki** | **stdio** — `npx -y @azure-devops/mcp <org>` | **Interactive Browser Sign-In** *(both runtimes)*: Opens a Microsoft account login window in your browser on first connection — **no PAT required** (`az login` is also supported). |
| *(No MCP needed)* | **`repo-docs`** (local repository Markdown docs) | Local filesystem | Reads Markdown files directly inside the repository — no external MCP server is added. |

### MCP Sign-In Guide

#### 1. Atlassian (Jira & Confluence) — Browser OAuth
- **In Claude Code**: Type `/mcp` in Claude Code → select **`atlassian`** → choose **Authenticate** → complete sign-in in the browser tab that opens.
- **In VS Code (GitHub Copilot)**: Click **Allow / Sign In** when VS Code prompts for `atlassian` (or press `Cmd/Ctrl + Shift + P` → **`MCP: List Servers`** → select **`atlassian`** → **Start / Authenticate**) and finish signing in via your browser.

#### 2. GitHub (Repositories, Pull Requests & GitHub Issues)
- **In VS Code (GitHub Copilot)** — **Browser / Built-In Account (No Token)**:
  - Click **Allow** when VS Code asks to authenticate `https://api.githubcopilot.com/mcp/` with your GitHub account.
- **In Claude Code** — **Local `GITHUB_TOKEN` Environment Variable (Set Outside Chat)**:
  1. Open GitHub in your browser → **Settings → Developer settings → Personal access tokens → Fine-grained tokens** (or *Tokens (classic)*) and create a token scoped to the target repositories with **Contents**, **Pull requests**, and **Issues** permissions.
  2. Save it in **your own local OS terminal** (never paste the token into Claude chat):
     - **macOS / Linux (`zsh` / `bash`)**:
       ```bash
       # Add to ~/.zshrc (or ~/.bashrc), then reload your terminal before launching claude:
       export GITHUB_TOKEN="your_token_here"
       ```
     - **Windows (PowerShell)**:
       ```powershell
       # Run in your own PowerShell window, then reopen your terminal / Claude Code:
       [Environment]::SetEnvironmentVariable("GITHUB_TOKEN", "your_token_here", "User")
       ```
  3. Reopen Claude Code (or run `/mcp` to verify **`github`** shows connected).

#### 3. Azure DevOps (Boards, Repos & Wiki) — Interactive Browser Sign-In
- **In Claude Code & VS Code**: Ensure Node.js (`npx`) is installed. When the `azure-devops` MCP server starts, it automatically opens a **Microsoft account sign-in window** in your browser — sign in with your work account (no PAT needed).
- *Optional Azure CLI alternative*: If you prefer reusing `az login`, run `az login` in your own terminal and add `"--authentication", "azcli"` to the `azure-devops` `args` array in `.mcp.json` / `.vscode/mcp.json`.

---

### How to Find Your Project & Space Keys

When MCPs connect in `Q12`, setup fetches your projects and documentation spaces automatically so you just pick from a list. You only need this lookup table if you configure offline or skip an MCP during setup:

| System | What Setup Needs | Where to Find It in Your Browser | Example |
|---|---|---|---|
| **Jira** | **Project Key** | Open any ticket on your board and take the uppercase prefix before `-` (or check the URL `https://<site>.atlassian.net/jira/software/projects/<KEY>/...`). | Ticket `ADF-42` → **`ADF`** |
| **Confluence** | **Space Key** | Open your space in Confluence and check the URL `https://<site>.atlassian.net/wiki/spaces/<SPACE_KEY>/...` (or **Space settings → Space details → Key**). | `.../wiki/spaces/ENG/overview` → **`ENG`** |
| **Azure DevOps** | **Organization** & **Project** | Check your Azure DevOps URL `https://dev.azure.com/<ORG>/<PROJECT>` (or `https://<ORG>.visualstudio.com/<PROJECT>`). | `dev.azure.com/contoso/WebPortal` → Org **`contoso`**, Project **`WebPortal`** |
| **GitHub Issues** | **Repository** (`owner/repo`) | Check the repository URL `https://github.com/<OWNER>/<REPO>`. | `github.com/acme/payments-api` → **`acme/payments-api`** |

---

## Daily Usage Workflow

Once setup reports **`framework ready`**, you don't need to invoke helper scripts manually — **`orchestration`** routes across all phases seamlessly while keeping your planner, branch/worktree, and context aligned.

Example working on ticket **`US-201`**:

1. **Pick, Create, Resume, or Switch Tasks (`orchestration`)**:
   > *"Show my tasks"* / *"Start a task"* — or *"Use `orchestration` to work on US-201."*
   - **Interactive Ticket Picker & Story Creator**: If you don't pass a task ID, lists **(1) Tasks Assigned to You** (marking any saved local progress), **(2) Current Sprint Tasks**, and **(3) Create a New User Story** (inspects your planner's nomenclature & template — asking if unclear — refines scope & Definition of Done, shares links to related docs and asks before attaching any, creates the story assigned to you in `To Do`, and asks whether you want to start it right away).
   - Offers once to open the live **Web Dashboard** if it isn't already running.
   - **Zero duplicates & task-switch guard**: Re-running `US-201` always resumes its single `.adf/context/tasks/US-201/spec.md` and worktree. If another unfinished task is currently active, asks whether to **(1) Park & Switch**, **(2) Run in Parallel via Subagent**, or **(3) Stay**.
2. **Phase 2 — `understand-and-plan`**:
   - Moves the planner ticket to **`In Progress`**, fetches the latest `origin/main` (unless you specify `--base-branch`), and creates an upfront [Conventional Branch](https://conventionalbranch.org/) (`feature/US-201`, `bugfix/US-201`, etc.) + **runtime-neutral isolated Git worktree** (`<workspace>/.adf/worktrees/<repo>/US-201`).
   - Reads the ticket, Epic, linked issues, configured docs, and the repo's uploaded `<docs-or-context>/repo-context.md` into `.adf/context/tasks/US-201/context.md`.
   - **Outcome-only readiness gate**: Flags missing info **only** if it changes the functional/technical outcome. When waiting on answers, updates `spec.md` (`WAITING_FOR_INFO`), comments on the planner **tagging the task owner/PM**, and sets the planner to **`Blocked` / `Waiting`** (verifying answers automatically on resume before switching back to `In Progress`).
   - Completes `.adf/context/tasks/US-201/spec.md` and **stops at Approval Gate 1** — approving Gate 1 immediately chains into `develop-and-validate`.
3. **Phase 3 — `develop-and-validate`**:
   - Enters the task's isolated worktree, implements `spec.md` and tests, and runs configured `lint` / `test` / `build` checks.
   - **Autonomous 5-attempt fix loop + user bypass**: Fixes failures **autonomously up to `5` attempts** (logging root causes in `progress.md`). If `5/5` is reached, asks whether to bypass the limit (`fix_loop_bypassed: true`) and keep fixing.
   - Verifies alignment with `context.md`, creates clean local Conventional Commits, pauses for manual user testing only when required, passes `check-evidence.sh`, and chains straight into `deliver`.
4. **Phase 4 — `deliver`**:
   - Runs a selective **9-point documentation review**: if an important change would leave repo docs, `repo-context.md`, Confluence, or Azure Wiki out of date, asks for **explicit user approval** before editing (and reconciles/erases or re-updates docs with user approval if post-deliver changes happen later).
   - Task specs stay strictly local inside gitignored `.adf/context/` (never uploaded as files into the repo); instead, `render_pr_spec_comment.py` compiles the **full sanitized spec, findings, autonomous fixes, and things to keep in mind**.
   - **Stops at Approval Gate 2** with the full PR preview, the PR Spec & Findings comment preview, and the verified evidence summary.
   - After your approval, pushes the branch, opens the PR, **posts the full spec & findings as a comment on the PR**, automatically removes the local `.adf/worktrees/<repo>/US-201` checkout (while keeping `.adf/context/` intact), posts the delivery summary to the planner, and moves the ticket to **`Ready for Review`**.
5. **PR Review Feedback Loop**:
   - When reviewers leave comments, prompt: *"Address PR review comments on US-201"* — moves the planner back to `In Progress`, re-attaches a fresh `.adf/worktrees/<repo>/US-201` checkout from `origin/<branch>`, validates fixes, passes Gate 2, pushes follow-up commits, cleans up the worktree again, and moves the planner back to `Ready for Review`.

---

## Live Status Dashboard (`dashboard` Skill)

At any point during development, you can inspect the live state of all tasks, approvals, evidence, repositories, and workspace setup without modifying any files:

- **From Claude Code or Copilot Chat**:
  ```text
  Open the dashboard
  ```
  *(Or ask `"Show me the dashboard summary in chat"` for a plain-text report.)*
- **Directly from your terminal** (using the workspace's `.adf/venv` Python):
  ```bash
  # Launch the local web dashboard on http://127.0.0.1:8765/ (auto-refreshes every 5s)
  .adf/venv/bin/python .agents/skills/dashboard/scripts/serve.py --workspace . --open

  # Or print a one-shot text / JSON summary and exit
  .adf/venv/bin/python .agents/skills/dashboard/scripts/serve.py --workspace . --cli
  ```
  *(On Windows, run `.adf\venv\Scripts\python.exe` instead of `.adf/venv/bin/python`. Pass `--port 0` if port `8765` is already in use.)*

### What the Dashboard Shows
- **Overview & *Needs your attention* queue**: Tasks waiting on **Approval Gate 1**, **Approval Gate 2**, manual user testing, a reached fix-loop retry limit, or **`ON HOLD`** clarification questions.
- **Per-task pipeline & *Left to do***: Visual progress across `Plan` → `Gate 1` → `Develop` → `Gate 2` → `Delivered`, remaining steps, ticket & PR links, commit SHA, and worktree path.
- **Evidence, acceptance criteria & fix-loop budget**: Required/optional evidence items from `config/evidence.yaml`, acceptance-criteria check counts, and `fix_attempts / max_attempts`.
- **Approval & Audit Log + Timeline**: Chronological event trail with elapsed time between milestones.
- **Repositories, Setup, MCPs & Hooks**: Live read-only Git branch/dirty/worktree status for registered repos, `.adf/setup-state.json` readiness, configured MCP server names (never values), hook shim verification, and staleness (`>= 3` days idle) or state-inconsistency flags.

> **Read-only & local-only**: The dashboard server binds strictly to `127.0.0.1`, accepts only `GET` requests (`405` on every other method), validates `Host` headers against DNS rebinding, makes zero external network calls, and redacts any credential-like strings before rendering.

---

## Repository Structure

```text
.
├── AGENTS.md                        # Shared cross-runtime instructions
├── CLAUDE.md                        # Claude Code entrypoint (@AGENTS.md)
├── .claude-plugin/marketplace.json  # Claude Code plugin marketplace catalog
├── .agents/
│   ├── plugin.json                  # Portable agent plugin manifest
│   ├── .claude-plugin/plugin.json   # Claude plugin manifest
│   ├── payload/                     # Generated standalone assets copied during workspace prep
│   └── skills/                      # Core skills (authored source of truth)
│       ├── setup/                   # Phase 1: workspace prep, interview, MCP render, verify
│       ├── understand-and-plan/     # Phase 2: task_session.py, worktree, readiness, spec, Gate 1
│       ├── develop-and-validate/    # Phase 3: code, 5-try autonomous fix loop, evidence check
│       ├── deliver/                 # Phase 4: user-approved doc review, Gate 2, PR + spec comment
│       ├── orchestration/           # Task router, task-switch/parallel guard, multi-repo (repos.sh)
│       └── dashboard/               # Read-only local web & CLI status dashboard (serve.py)
├── .claude/settings.json            # Default Claude Code deny/ask safety rules
├── config/                          # Generic config schemas (repos, providers, execution, evidence)
├── scripts/                         # gate-check.sh, Python gate/YAML helpers, hooks/adf_hooks.py
├── docs/                            # ROADMAP.md, ADRs (docs/decisions/), specs (docs/specs/)
├── .adf/context/                    # Local, gitignored in-flight task state (created on setup)
└── tests/                           # Automated shell & Python self-tests
```

---

## Maintainer Commands & Self-Tests

Run the full automated test suite from the framework root:

```bash
bash tests/run-tests.sh
```

> Until a workspace has `.adf/venv` provisioned, point `ADF_PYTHON` at a Python 3.10+ environment with `PyYAML` installed (`requirements.txt`). All Python-backed gate and setup checks fail closed if the dependency is unavailable.

If you modify shared workspace source files (`AGENTS.md`, `CLAUDE.md`, `.claude/settings.json`, `config/*.yaml`, `requirements.txt`, or `scripts/*`), refresh the bundled plugin payload before committing:

```bash
python3 scripts/build-plugin-payload.py --write
```
*(Running `python3 scripts/build-plugin-payload.py` without `--write` verifies that `.agents/payload/` has no drift. Also bump `"version"` together in `.claude-plugin/marketplace.json`, `.agents/plugin.json`, and `.agents/.claude-plugin/plugin.json` whenever publishing plugin updates so installed clients detect the new release.)*

## Documentation
- Development Roadmap: [docs/ROADMAP.md](docs/ROADMAP.md)
- Architecture Decision Records: [docs/decisions/](docs/decisions/)
- Marketplace Smoke Tests: [docs/marketplace-smoke-tests.md](docs/marketplace-smoke-tests.md)
