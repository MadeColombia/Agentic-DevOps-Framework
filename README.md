# Agentic DevOps Framework

A reusable DevOps workflow plugin for **Claude Code** and **GitHub Copilot (VS Code)** that takes engineering work from ticket to reviewed pull request — safely, consistently, and across one or multiple repositories.

- **Same workflow across runtimes**: Teammates can use Claude Code, GitHub Copilot, or both over the same shared `AGENTS.md`, `.agents/skills/`, and `config/*.yaml` contracts.
- **Preview before every write**: Installing the plugin changes **zero files**. Every workspace file, hook, and doc update requires your approval first.
- **Built-in human gates**: Plan approval before any code edits (**Gate 1**), automated validation + 5-try root-cause fix loop, selective user-approved doc updates, and PR approval (**Gate 2**) — never automatic deployments.
- **Zero credentials in chat or files**: Authentication uses browser sign-in (or local OS environment variables set outside chat). No tokens are ever stored in `config/`, `.adf/`, or MCP files.

---

## Prerequisites

- **Git** installed locally, with access to your target repositories.
- **Python 3.10+** (`3.11+` recommended) — no manual `pip install` needed; `setup` creates an isolated `<workspace>/.adf/venv` automatically after your confirmation.
- **Node.js / `npx`** *(only if you connect to Azure DevOps MCP)*.

---

## Step-by-Step Setup

### Step 1 — Install the Plugin

Installing the plugin only makes the `setup` skill available in your AI tool — it does not touch your workspace until you run `setup`.

**Option A — Claude Code** *(v2.1.275+)*:
```text
/plugin install agentic-devops --marketplace MadeColombia/Agentic-DevOps-Framework
```
*(Or run `/plugin marketplace add https://github.com/MadeColombia/Agentic-DevOps-Framework.git`, then `/plugin` → install **`agentic-devops`**.)*

**Option B — GitHub Copilot (VS Code)**:
1. Enable `chat.plugins.enabled` (`true`) in VS Code settings ([VS Code Agent Plugins docs](https://code.visualstudio.com/docs/agent-customization/agent-plugins)).
2. Open the Command Palette → **`Chat: Install Plugin from Source`** → enter:
   ```text
   https://github.com/MadeColombia/Agentic-DevOps-Framework.git
   ```
*(Once one teammate prepares a workspace with `github-copilot`, anyone opening that workspace in VS Code gets the skills, instructions, and `.vscode/mcp.json` automatically.)*

---

### Step 2 — Prepare Your Workspace (`Q1` – `Q6`)

Open your target folder in Claude Code or VS Code and prompt:

```text
Run the setup skill
```

Setup asks **one plain-language question at a time** and saves every answer automatically:
1. **Pick Target Folder (`Q1`)**: Recommends a folder based on what is open, opens the **native OS folder picker** whenever browsing for paths, and checks if an incomplete or completed setup already exists.
2. **Choose Layout & Runtime (`Q2` – `Q3`)**: Pick your [workspace layout](#workspace-layouts) and **Claude Code**, **GitHub Copilot**, or **both**.
3. **Optional Git Hooks & Python Check (`Q4` – `Q5`)**: Optionally attach `pre-commit` / `pre-push` branch & Gate 1 protection hooks to existing product Git repos, and verify Python 3.10+.
4. **Approve Dry-Run Preview (`Q6`)**: Review every planned file, ignore rule, and hook before anything is written. On approval, setup writes workspace files and provisions `<workspace>/.adf/venv` (**`workspace prepared`**).

---

### Step 3 — Connect Your Tools & Sign In Once (`Q7` – `Q16`)

1. **Pick Each Tool (`Q7` – `Q10`)**: Choose your issue tracker (`Jira`, `Azure Boards`, or `GitHub Issues`), Git host (`GitHub` or `Azure DevOps`), documentation source(s) (`Confluence`, `Repository docs`, `Azure Wiki`, or `None`), and confirm company/client permission.
2. **Register Repositories (`Q11`)**: Select your product repo(s) via candidates or the native folder picker. Setup auto-detects `default_branch`, `install`/`lint`/`test`/`build` commands, PR templates, and sets [Conventional Branch](https://conventionalbranch.org/) (`feature/{task_id}`) automatically.
3. **Sign In Once Per Needed MCP (`Q12`)**: Setup deduplicates your tools into the minimal MCP set (e.g. *Jira + Confluence* = just `atlassian`), writes secret-free `.mcp.json` / `.vscode/mcp.json`, and verifies browser sign-in right here. *(If an MCP fails, you can retry immediately or continue and finish connecting it later via `setup`.)*
4. **Pick Project & Doc Spaces Live (`Q13` – `Q16`)**: Select your project and doc spaces directly from lists fetched via your signed-in MCPs (auto-pulling workflow statuses and Git org/owner), confirm execution/evidence defaults, pass `verify_setup.py`, and reach **`framework ready`**.

<details>
<summary><strong>Check Setup Status, Resume, Refresh, or Uninstall the Framework</strong></summary>

- **Check current setup & readiness status anytime**:
  ```bash
  # Inspect saved setup progress (fresh / incomplete / complete, next Q#, pending MCPs)
  python3 .agents/skills/setup/scripts/setup_state.py inspect --workspace .

  # Verify local workspace files, YAML/JSON configs, Git ignores, and zero hardcoded secrets
  .adf/venv/bin/python .agents/skills/setup/scripts/verify_setup.py --workspace .
  ```
  *(On Windows, replace `.adf/venv/bin/python` with `.adf\venv\Scripts\python.exe`.)*
- **Resume an interrupted setup**: Run `setup` again — it shows completed steps and lets you **Continue setup** from the exact `next_question` or **Start all over**.
- **Refresh after a plugin update**: Run `setup` → **Make changes** (or preview `--refresh`) to update unmodified framework files while keeping your customized `config/*.yaml`.
- **Uninstall / Delete the framework**: Run `setup` on a completed workspace → **Delete the framework**:
  - Choose whether to remove or **keep** your Claude Code / GitHub Copilot runtime & MCP files (`--keep-runtimes`).
  - Surgically removes **only** framework-owned files and strips framework blocks from shared configs (`.gitignore`, `.git/info/exclude`, `.mcp.json`, `.vscode/mcp.json`, `.claude/settings.json`, `<workspace>.code-workspace`), leaving **100% of your project source and docs untouched**.
  - Enforced by an **out-of-band human confirmation gate** (native OS dialog defaulting to *Cancel*, or `/dev/tty` one-time code on SSH) so an AI agent can never self-approve deletion.
</details>

---

## Workspace Layouts

During `Q2`, setup scans only your open folder and recommends the layout that fits how your repositories are organized:

| Layout | When to Pick It | Where Framework Files Live | How Product Git Stays Clean |
|---|---|---|---|
| **`single-repo`** | Working on **1 product repository** | Directly inside your product repo root | Hidden via `.git/info/exclude` (repo `.gitignore` untouched) |
| **`inside`** | **Multiple repos** kept inside one self-contained folder | A coordinator folder; product repos live in `workspace/<repo>` | Coordinator `.gitignore` ignores `.adf/` and `workspace/` |
| **`alongside`** | **Multiple repos** already checked out side by side (`../repo-a`, `../repo-b`) | A sibling coordinator folder next to your repos | Coordinator `.gitignore` (product repos untouched) |
| **`custom`** | Monorepo sub-paths or custom folder locations | Your chosen folder (pick repo paths via native folder picker) | `.git/info/exclude` if Git root, else `.gitignore` |

```text
single-repo                    inside                           alongside
my-product-repo/               devops-workspace/                parent-folder/
├── src/ & docs/               ├── config/ & .agents/skills/    ├── devops-workspace/  <-- open here
├── config/ & .agents/skills/  ├── .adf/ (venv, context,        │   ├── config/ & .agents/skills/
└── .adf/ (hidden via          │          worktrees)            │   └── .adf/
    .git/info/exclude)         └── workspace/                   ├── backend-api/
                                   ├── backend-api/             └── web-frontend/
                                   └── web-frontend/
```

> **Multi-repo visibility (`alongside` / `custom`)**: After you confirm external repo access in `Q12`, `repos.sh sync-settings` adds sibling paths to `.claude/settings.json` (`additionalDirectories`) for **Claude Code**, and generates `<workspace>.code-workspace` **only** when **GitHub Copilot** (or **both**) is selected so VS Code opens the coordinator and all external repos together in one window.

---

## MCP Servers & Setup Reference

> **Security rule — Never share credentials with the AI**: Setup and runtime skills **never** ask you to paste a password, Personal Access Token (PAT), or API key in chat, and **never** write secrets into files. Sign in via your browser or configure environment variables in your own local OS terminal outside chat.

| MCP Server | Powers | Transport | Authentication |
|---|---|---|---|
| **`atlassian`** | **Jira** & **Confluence** | HTTP (`https://mcp.atlassian.com/v2/mcp`) | **Browser OAuth** in both Claude Code & VS Code (no token needed) |
| **`github`** | **GitHub** & **GitHub Issues** | HTTP (`https://api.githubcopilot.com/mcp/`) | **VS Code**: Built-in Browser OAuth · **Claude Code**: Local `GITHUB_TOKEN` env var |
| **`azure-devops`** | **Azure Boards**, **Repos** & **Wiki** | stdio (`npx -y @azure-devops/mcp <org>`) | **Interactive Microsoft Browser Sign-In** (or `az login` — no PAT needed) |
| *(None needed)* | **`repo-docs`** (local repo Markdown) | Local filesystem | Reads files directly in the repository |

### MCP Sign-In Guide

<details>
<summary><strong>1. Atlassian (Jira & Confluence) — Browser OAuth</strong></summary>

- **Claude Code**: Run `/mcp` → select **`atlassian`** → **Authenticate** → complete sign-in in your browser.
- **VS Code (GitHub Copilot)**: Click **Allow / Sign In** when prompted (or `Cmd/Ctrl + Shift + P` → **`MCP: List Servers`** → **`atlassian`** → **Start / Authenticate**) and finish in your browser.
</details>

<details>
<summary><strong>2. GitHub (Repositories, Pull Requests & GitHub Issues)</strong></summary>

- **VS Code (GitHub Copilot)**: Click **Allow** when VS Code prompts to sign in with your GitHub account (zero tokens needed).
- **Claude Code** *(set `GITHUB_TOKEN` in your own OS terminal outside chat)*:
  1. In GitHub → **Settings → Developer settings → Personal access tokens**, create a token scoped to your target repo(s) with **Contents**, **Pull requests**, and **Issues** permissions.
  2. Export it in your local shell profile (never paste it into Claude chat):
     - **macOS / Linux (`~/.zshrc` or `~/.bashrc`)**:
       ```bash
       export GITHUB_TOKEN="your_token_here"
       ```
     - **Windows (PowerShell)**:
       ```powershell
       [Environment]::SetEnvironmentVariable("GITHUB_TOKEN", "your_token_here", "User")
       ```
  3. Restart your terminal / Claude Code and run `/mcp` to confirm **`github`** is connected.
</details>

<details>
<summary><strong>3. Azure DevOps (Boards, Repos & Wiki) — Interactive Browser Sign-In</strong></summary>

- **Claude Code & VS Code**: Ensure Node.js (`npx`) is installed. When `azure-devops` starts, it opens a **Microsoft account sign-in window** in your browser automatically — sign in with your work account (no PAT required).
- *Optional Azure CLI reuse*: Run `az login` in your terminal and add `"--authentication", "azcli"` to the `azure-devops` `args` array in `.mcp.json` / `.vscode/mcp.json`.
</details>

### How to Find Your Project & Space Keys

<details>
<summary><strong>Required Setup Info (Offline / Manual Lookup & <code>docs.sources</code> Config)</strong></summary>

When MCPs connect in `Q12`, setup lists your projects, workflow statuses, Git org, and doc spaces automatically so you pick from a menu. You only need these keys if configuring offline or deferring an MCP:

| Platform | Required Key | Where to Find It in Your Browser | Example |
|---|---|---|---|
| **Jira** | **Project Key** | Ticket prefix before `-` (or URL `.../jira/software/projects/<KEY>/...`) | `ADF-42` → **`ADF`** |
| **Confluence** | **Space Key** | Space URL `.../wiki/spaces/<SPACE_KEY>/...` | `.../spaces/ENG/...` → **`ENG`** |
| **Azure DevOps** | **Org** & **Project** | URL `https://dev.azure.com/<ORG>/<PROJECT>` | Org **`contoso`**, Project **`WebPortal`** |
| **GitHub Issues** | **`owner/repo`** | Repository URL `https://github.com/<OWNER>/<REPO>` | **`acme/payments-api`** |

Configured documentation sources are saved in `config/providers.yaml` under `docs.sources` (`[]` when `None` is selected):
```yaml
docs:
  sources:
    - type: repo-docs
      space_key: docs
    - type: confluence
      space_key: ENG
```
</details>

---

## End-to-End Workflow

Once setup reaches **`framework ready`**, start or resume work from a single prompt (e.g. `"Show my tasks"` or `"Use orchestration to work on US-201"`). GitHub renders the interactive flow below with pan and zoom controls:

```mermaid
flowchart TD
    Start(["Start: 'Show my tasks' or 'Work on TASK-ID'"]) --> Picker["Ticket Picker & Session Guard
1. Assigned to You · 2. Current Sprint · 3. Create New Story
(Offers Web Dashboard once if not running)"]
    Picker --> Plan["Phase 2 · understand-and-plan
Planner -> In Progress · Fetch origin/main
Create Conventional Branch + .adf/worktrees/repo/TASK-ID
Gather ticket, linked issues & docs -> .adf/context/"]
    Plan --> Ready{"Outcome-changing
info missing?"}
    Ready -- "Yes (wait on PM/owner)" --> Hold["WAITING_FOR_INFO (Blocked / Waiting)
Tag owner in planner comment & save questions in spec.md"]
    Hold -. "Resume when answered" .-> Plan
    Ready -- "No (READY)" --> Gate1{{"Approval Gate 1 (Human)
Review & approve spec.md before any code edits"}}
    Gate1 -- "Approved" --> Dev["Phase 3 · develop-and-validate
Implement spec & tests inside isolated worktree
Run configured lint / test / build checks"]
    Dev --> Checks{"All checks
passing?"}
    Checks -- "Fail (up to 5 tries)" --> Fix["Autonomous Root-Cause Fix Loop
(At 5/5, asks user whether to bypass cap & keep fixing)"]
    Fix --> Dev
    Checks -- "Pass" --> UTest{"Manual user
testing needed?"}
    UTest -- "Yes" --> Manual["Pause for hands-on user check"] --> Deliver
    UTest -- "No" --> Deliver["Phase 4 · deliver
Selective 9-point doc review
(Asks explicit user approval before any doc edit)"]
    Deliver --> Gate2{{"Approval Gate 2 (Human)
Review PR preview, PR Spec & Findings comment, and evidence"}}
    Gate2 -- "Approved" --> Ship(["Push branch -> Open PR -> Post full Spec & Findings PR comment
Clean up .adf/worktrees/ checkout -> Planner Ready for Review"])
    Ship -. "Reviewer requests changes (re-attaches worktree & reconciles docs)" .-> Dev

    classDef stage fill:#eef6ff,stroke:#2563eb,stroke-width:1.5px,color:#0f172a
    classDef gate fill:#fff7ed,stroke:#d97706,stroke-width:2px,color:#0f172a
    classDef detour fill:#fef2f2,stroke:#dc2626,stroke-width:1.5px,stroke-dasharray: 4 3,color:#0f172a
    classDef terminal fill:#ecfdf5,stroke:#059669,stroke-width:1.5px,color:#0f172a

    class Picker,Plan,Dev,Deliver stage
    class Gate1,Gate2 gate
    class Hold,Fix,Manual detour
    class Start,Ship terminal
```

### Phase Highlights
1. **Ticket Picker, Story Creator & Task-Switch Guard (`orchestration`)**:
   - Without a task ID, lists **Tasks Assigned to You** (marking saved local `.adf/context/` progress), **Current Sprint Tasks**, and **Create a New User Story** (matches your planner's nomenclature & template, refines scope & Definition of Done, shares links to related docs and **never** attaches them without your approval, creates assigned to you in `To Do`, and asks before starting).
   - Switching away from an unfinished task always asks whether to **(1) Park & Switch**, **(2) Run in Parallel via Subagent**, or **(3) Stay**.
2. **Understand & Plan (`understand-and-plan`)**:
   - Moves the ticket to `In Progress`, fetches `origin/main` (`--base-branch` override supported), creates one Conventional Branch (`feature/<id>`, `bugfix/<id>`, `hotfix/<id>`, `release/<id>`, `chore/<id>`) and one isolated worktree at `.adf/worktrees/<repo>/<id>`, only blocks on **outcome-changing** missing info (tagging the owner/PM), and stops at **Approval Gate 1**.
3. **Develop & Validate (`develop-and-validate`)**:
   - Implements `spec.md` inside the worktree, runs up to **5 autonomous root-cause fix attempts** (asking you at `5/5` whether to bypass the limit), verifies alignment with `context.md`, creates clean local commits, and verifies `config/evidence.yaml`.
4. **Deliver & PR Feedback Loop (`deliver`)**:
   - Keeps specs strictly local in gitignored `.adf/context/` (never uploaded as repo files). Proposes doc updates **only** when important changes would leave docs out of date (always requiring your explicit approval, including erasing/re-updating docs if post-deliver changes happen).
   - After **Approval Gate 2**, opens the PR, **posts the full sanitized spec, findings, autonomous fixes, and things to keep in mind as a PR comment**, removes the clean `.adf/worktrees/<repo>/<id>` checkout (re-attaching from `origin/<branch>` whenever PR review comments arrive), and moves the ticket to `Ready for Review`.

---

## Live Status Dashboard (`dashboard` Skill)

Inspect the live state of setup, services, repositories, worktrees, tasks, approvals, and evidence at any time — 100% read-only:

```bash
# Open the live Web Dashboard on http://127.0.0.1:8765/ (auto-refreshes every 5s)
.adf/venv/bin/python .agents/skills/dashboard/scripts/serve.py --workspace . --open

# Print a one-shot terminal summary (or --json for structured output)
.adf/venv/bin/python .agents/skills/dashboard/scripts/serve.py --workspace . --cli
```
*(Or simply ask in Claude Code / Copilot Chat: `"Open the dashboard"` or `"Show the dashboard summary in chat"`. Pass `--port 0` if port `8765` is busy.)*

### What the Dashboard Shows (Verified Across Web & `--cli`)
- **Watched Workspace Bar & 3-Card Brief**: Full workspace path (with 1-click copy), **Workspace Setup** (`Framework Ready` / `next Q#`, layout, runtimes, active Git hooks & missing-shim alerts, policy badges), **Connected Services & MCPs** (tracker, Git host, doc sources, configured MCP server names, pending sign-ins, and invalid MCP JSON alerts), and **Active Repository Spotlight** + task KPI counts.
- **Interactive Repository & Stage Filters**: Focus the entire view on one repository (in multi-repo workspaces) or click any stage/detour on the road to filter tasks.
- **Needs Your Attention Queue**: Tasks waiting on **Gate 1**, **Gate 2**, manual user testing, a reached fix-loop limit, or **`ON HOLD`** questions — each with a 1-click **Copy prompt** button for your AI chat.
- **The DevOps Road (6-Stage Stepper + Detours)**: Live task pills across `1. Setup & MCPs` → `2. Understand & Plan` (*`ON HOLD` detour*) → `G1. Approve Plan` → `3. Develop & Validate` (*`Manual User Testing` & `Root-Cause Fix Loop` detours*) → `G2. Approve PR` → `4. Delivered`.
- **Workspace & Git Worktree Map**: Visual tree linking your watched workspace to each registered repository, primary checkout, active `.adf/worktrees/<repo>/<id>` task worktrees, branches, and PR links.
- **Task Journey Cards & Audit Drawer**: `★ Active task` / `Parallel task` / `Parked` session badges, progress bars for **Required Evidence**, **Acceptance Criteria**, and **Fix-Loop Budget** (including user-approved cap bypasses), *Road Ahead (Left to Do)* checklist, Gate 1/2 approvers, expandable **Timeline, Autonomous Fix Log & Approval Audit Trail** tables, and **Stale (`>= 3` days) / Consistency Alerts**.

> **Local & read-only by design**: Binds strictly to `127.0.0.1`, accepts `GET` only (`405` on all other methods), checks `Host` headers against DNS rebinding, enforces a strict `Content-Security-Policy`, makes zero external network calls, and redacts credential-like strings.

---

## Workspace & Repository Structure

### 1. For End Users — What `setup` Creates in Your Prepared Workspace

```text
<your-workspace>/
├── AGENTS.md                        # Shared workflow rules & human gates
├── CLAUDE.md                        # Claude Code entrypoint (only if Claude selected)
├── .github/copilot-instructions.md  # Copilot entrypoint (only if Copilot selected)
├── <workspace>.code-workspace       # VS Code multi-root file (only if Copilot + external repos)
├── .mcp.json / .vscode/mcp.json     # Secret-free deduplicated MCP config for your runtime(s)
├── .agents/skills/                  # Portable skills (copied to .claude/skills/ when Claude selected)
│   ├── setup/                       # Workspace prep, Q1-Q16 setup, status & surgical uninstall
│   ├── understand-and-plan/         # Ticket picker, story creator, worktree, readiness & Gate 1
│   ├── develop-and-validate/        # Implementation, 5-try autonomous fix loop & evidence check
│   ├── deliver/                     # User-approved doc review, Gate 2, PR + spec comment & cleanup
│   ├── orchestration/               # Seamless phase router, task-switch guard & multi-repo sync
│   └── dashboard/                   # Read-only local web & CLI status dashboard
├── config/                          # Project configs (repos, providers, execution, evidence)
├── scripts/                         # Deterministic gate, YAML & portable Git hook helpers
└── .adf/                            # Gitignored local framework runtime data (never committed)
    ├── venv/                        # Isolated Python environment (hash-verified PyYAML)
    ├── context/                     # Active session & local per-task context.md, spec.md, progress.md
    ├── worktrees/                   # Isolated task checkouts (<repo>/<TASK-ID>, auto-cleaned after PR)
    ├── setup-state.json             # Saved Q1-Q16 setup progress & pending MCPs
    └── managed-files.json           # Fingerprints used for safe refresh & surgical uninstall
```

### 2. For Maintainers — Framework Source Repo & Helper Commands

```text
Agentic-DevOps-Framework/
├── AGENTS.md & CLAUDE.md            # Root shared instructions
├── .claude-plugin/marketplace.json  # Claude Code plugin marketplace catalog
├── .agents/
│   ├── plugin.json                  # Portable agent plugin manifest
│   ├── .claude-plugin/plugin.json   # Claude plugin manifest
│   ├── payload/                     # Generated standalone bundle copied during workspace prep
│   └── skills/                      # Authored source of truth for all 6 skills
├── config/ & scripts/               # Default YAML schemas, gate_checks.py, hooks & payload builder
├── docs/                            # ROADMAP.md, ADRs (docs/decisions/), marketplace-smoke-tests.md
└── tests/                           # Cross-platform Python unit suites & shell/contract tests
```

#### Status Helpers & Maintainer Commands

```bash
# 1. Inspect current setup state & readiness of any workspace (fresh / incomplete / complete, next Q#, pending MCPs)
python3 .agents/skills/setup/scripts/setup_state.py inspect --workspace <workspace-path>

# 2. Run local readiness, schema, Git-ignore & secret hygiene verification
.adf/venv/bin/python .agents/skills/setup/scripts/verify_setup.py --workspace <workspace-path>

# 3. Print live framework, service, repo, worktree & task status in the terminal
.adf/venv/bin/python .agents/skills/dashboard/scripts/serve.py --workspace <workspace-path> --cli

# 4. Refresh bundled .agents/payload/ after editing AGENTS.md, CLAUDE.md, .claude/settings.json, config/*, or scripts/*
.adf/venv/bin/python scripts/build-plugin-payload.py --write

# 5. Run the full automated Python + shell/contract test suite
bash tests/run-tests.sh
```
*(When publishing a plugin update, bump `"version"` together in `.claude-plugin/marketplace.json`, `.agents/plugin.json`, and `.agents/.claude-plugin/plugin.json` so installed clients detect the new release.)*

## Documentation
- Development Roadmap: [docs/ROADMAP.md](docs/ROADMAP.md)
- Architecture Decision Records: [docs/decisions/](docs/decisions/)
- Marketplace Smoke Tests: [docs/marketplace-smoke-tests.md](docs/marketplace-smoke-tests.md)
