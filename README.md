# Agentic DevOps Framework

A reusable, runtime-agnostic DevOps workflow framework for **Claude Code** and **GitHub Copilot**.

It guides engineering work from issue ticket to reviewed pull request through four phase skills — **`setup`**, **`understand-and-plan`**, **`develop-and-validate`**, and **`deliver`** — plus an optional **`orchestration`** coordinator, with deterministic safety gates enforced across runtimes.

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
| **`inside`** *(Layout A)* | Product repos are cloned inside `<framework-workspace>/workspace/<repo>`. | The framework workspace root | `.gitignore` ignores `workspace/`, `context/`, and `.adf/` | Multi-repo stories managed from one self-contained coordinator folder |
| **`alongside`** *(Layout B)* | The framework coordinator folder sits beside existing sibling repos (`../repo-a`, `../repo-b`). | The framework workspace root | `.gitignore` in the coordinator folder *(product repos untouched)* | Teams that already keep sibling repos checked out side by side |
| **`single-repo`** *(Layout C)* | Framework entrypoints live directly inside one existing product repo root. | That product repository | `.git/info/exclude` hides framework files from `git status` without altering the repo's `.gitignore` | Single-repository projects where developers open the repo directly |
| **`custom`** | Any nonstandard folder arrangement you confirm during setup. | Your chosen target folder | `.git/info/exclude` if the target has a `.git` directory, otherwise `.gitignore` | Monorepos or custom directory layouts that don't fit A, B, or C |

### Directory Examples

```text
# Layout A: inside                     # Layout B: alongside                  # Layout C: single-repo
my-devops-workspace/                   parent-folder/                         my-product-repo/
├── AGENTS.md / CLAUDE.md              ├── devops-workspace/  <-- open here   ├── src/
├── .agents/skills/                    │   ├── AGENTS.md / CLAUDE.md          ├── AGENTS.md / CLAUDE.md
├── config/*.yaml                      │   ├── .agents/skills/                ├── .agents/skills/        (excluded via
├── context/          (gitignored)     │   └── config/*.yaml                  ├── config/*.yaml           .git/info/exclude)
└── workspace/        (gitignored)     ├── service-api/                       └── context/
    ├── service-api/                   └── web-frontend/
    └── web-frontend/
```

> **Sibling access in Claude Code (`alongside` / `custom`)**: When product repositories live outside the workspace root, setup asks for explicit permission before adding registered sibling paths to `permissions.additionalDirectories` in `.claude/settings.json`.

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

### Step 3 — Team & Developer Configuration Interview

Immediately after preparation (or whenever you run `setup` in an existing workspace), the interview configures your project and local MCP servers:

1. **External Providers (`config/providers.yaml`)** *(skipped if already configured)*:
   - **Issue tracker** *(pick one)*: `Jira`, `Azure Boards`, or `GitHub Issues` (plus your team's exact status names for *blocked*, *in progress*, and *ready for review*).
   - **Documentation sources** *(pick one, multiple, or `none`)*: `Confluence`, `repo-docs` (in-repo Markdown), and/or `Azure Wiki`.
     - *Azure DevOps shortcut*: If you select Azure Boards, setup offers to preselect Azure Repos and Azure Wiki together while letting you adjust either choice.
   - **Git host**: `GitHub` or `Azure DevOps` (plus org/project and whether PRs open as drafts by default).
   - *External access policy*: Setup never contacts an external service until you confirm it is permitted by your organization.
2. **Repositories (`config/repos.yaml`)**:
   - Auto-detects `default_branch`, PR templates, and `install` / `lint` / `test` / `build` commands for each repository you choose to register, showing the YAML snippet for confirmation before saving.
3. **Policies & Evidence (`config/execution.yaml`, `config/evidence.yaml`)**:
   - Confirms Approval Gates 1 & 2, `deploy.automatic: false`, default-branch protection, `fix_loop.max_attempts` (default `3`), and required vs. optional validation evidence.
4. **MCP Configuration Generation**:
   - Previews and writes secret-free MCP configs (`.mcp.json` for Claude Code, `.vscode/mcp.json` for VS Code / Copilot) tailored strictly to your selected providers.

<details>
<summary><strong>Example: Configuring multiple documentation sources in <code>config/providers.yaml</code></strong></summary>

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

### Step 4 — Authenticate MCPs & Verify Readiness

1. **Authenticate your selected providers** locally (see the [Available MCP Servers](#available-mcp-servers) table below).
2. **Local verification**: Setup runs `verify_setup.py` until it outputs **`LOCAL SETUP CHECK PASS`** (validating files, schemas, ignore rules, and registered repo paths).
3. **Live readiness confirmation**: Once your MCP servers respond in your client (for example via `/mcp` in Claude Code) and any requested Git hooks are confirmed active, setup reports **`framework ready`**.

---

## Available MCP Servers

The framework ships a secret-free MCP catalog ([`.agents/skills/setup/references/mcp-catalog.yaml`](.agents/skills/setup/references/mcp-catalog.yaml)). Setup automatically maps your chosen issue tracker, documentation sources, and Git host to the required MCP server(s):

| Catalog Entry | Used For | Transport & Endpoint / Command | How You Authenticate Locally (Browser-First) |
|---|---|---|---|
| **`atlassian`** | **Jira** (issues) & **Confluence** (docs) | **HTTP** — `https://mcp.atlassian.com/v2/mcp` | **Browser OAuth** *(both runtimes)*: Run `/mcp` in Claude Code or sign in when prompted in VS Code. Zero tokens or env vars needed. |
| **`github`** | **GitHub** (repos, PRs) & **GitHub Issues** | **HTTP** — `https://api.githubcopilot.com/mcp/` | **VS Code / Copilot**: **Built-in Browser OAuth** (automatic — no token needed).<br>**Claude Code**: Export `GITHUB_TOKEN` (PAT with repo / PR scope) in `~/.zshrc` or `~/.bashrc` *(GitHub's remote endpoint blocks third-party OAuth registration outside VS Code)*. |
| **`azure-devops`** | **Azure Boards**, **Azure Repos**, & **Azure Wiki** | **stdio** — `npx -y @azure-devops/mcp <org>` | **Interactive Browser Sign-In** *(both runtimes)*: Opens a Microsoft account login window in your browser on first tool call — **no PAT required** (`az login` via `--authentication azcli` is also supported). Setup plugs in your Azure DevOps org via `--azure-org` (or uses `${AZURE_DEVOPS_ORG}` if omitted). |
| *(No MCP needed)* | **`repo-docs`** (local repository Markdown docs) | Local filesystem | Reads Markdown files directly inside the repository — no external MCP server is added. |

---

## Daily Usage Workflow

Once setup reports **`framework ready`**, you don't need to invoke helper scripts manually — the phase skills and hooks enforce the workflow automatically.

Example working on ticket **`US-201`**:

1. **Start a task**:
   > *"Use `orchestration` (or `understand-and-plan`) to work on US-201."*
2. **Phase 2 — `understand-and-plan`**:
   - Gathers ticket, linked issue, and documentation context into `context/tasks/US-201/context.md`.
   - **Readiness gate**: If critical requirements are missing, asks you to clarify (or posts questions to the issue tracker and places the task **`ON HOLD`**).
   - Drafts the technical implementation plan in `context/tasks/US-201/spec.md` and **stops at Approval Gate 1** — no code changes are allowed until you approve.
3. **Phase 3 — `develop-and-validate`**:
   - Creates a task branch/worktree following `config/repos.yaml`, implements changes and tests, runs configured lint/test/build checks, pauses for manual user testing if needed, loops on root-cause fixes up to `fix_loop.max_attempts`, and validates `context/tasks/US-201/progress.md` against `config/evidence.yaml`.
4. **Phase 4 — `deliver`**:
   - Runs a **9-point documentation impact review**, promotes the approved spec to `docs/specs/` when enabled, and **stops at Approval Gate 2** with the full PR preview and evidence summary.
   - After your approval, opens the PR and updates the issue tracker with branch, commit SHA, PR link, test results, and evidence.
5. **PR Review Feedback Loop**:
   - When reviewers leave comments, prompt: *"Use `deliver` to address PR review comments on US-201"* to cycle cleanly back through validation and Gate 2.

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
│       ├── understand-and-plan/     # Phase 2: context, readiness/ON HOLD, spec, Gate 1
│       ├── develop-and-validate/    # Phase 3: branch/worktree, code, fix loop, evidence check
│       ├── deliver/                 # Phase 4: 9-point doc review, Gate 2, PR, tracker, feedback
│       └── orchestration/           # Optional end-to-end & multi-repo coordinator (repos.sh)
├── .claude/settings.json            # Default Claude Code deny/ask safety rules
├── config/                          # Generic config schemas (repos, providers, execution, evidence)
├── scripts/                         # gate-check.sh, Python gate/YAML helpers, hooks/adf_hooks.py
├── docs/                            # ROADMAP.md, ADRs (docs/decisions/), specs (docs/specs/)
├── context/                         # Local, gitignored task context & validation evidence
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
*(Running `python3 scripts/build-plugin-payload.py` without `--write` verifies that `.agents/payload/` has no drift.)*

## Documentation
- Development Roadmap: [docs/ROADMAP.md](docs/ROADMAP.md)
- Architecture Decision Records: [docs/decisions/](docs/decisions/)
- Marketplace Smoke Tests: [docs/marketplace-smoke-tests.md](docs/marketplace-smoke-tests.md)
