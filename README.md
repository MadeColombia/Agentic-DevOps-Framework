# Agentic DevOps Framework

A reusable, runtime-agnostic DevOps workflow framework for **Claude Code** and **GitHub Copilot**.

It guides tasks from issue ticket to reviewed PR through four phase skills — **`setup`**, **`understand-and-plan`**, **`develop-and-validate`**, and **`deliver`** (plus an optional **`orchestration`** coordinator) — with portable safety gates enforced across runtimes.

> The agent plugin includes workspace preparation, optional per-repository Git hook installation, and a configuration interview with explicit approval. It replaces the removed bootstrap installer; live client validation is still pending.

### Marketplace transition (in progress)

The planned distribution paths are a Git-backed plugin marketplace in [Claude Code](https://code.claude.com/docs/en/plugins/install) and Git-source agent plugins in [VS Code/Copilot](https://code.visualstudio.com/docs/agent-customization/agent-plugins). Client-specific discovery and invocation still require live validation. Use only a trusted repository, check client and organizational policy, and use the client's existing authorized Git access for private repositories; never share credentials in chat.

Plugin setup previews workspace and dependency changes before requesting confirmation. Existing conflicts require manual integration, and refreshes require explicit approval. Existing installer-linked workspaces are not automatically migrated; setup reports legacy links as conflicts for manual integration.

The authored skills live in `.agents/skills/` inside the plugin. When Claude Code is selected, approved preparation copies them into the workspace's `.claude/skills/`; edit the authored source rather than those managed copies. A refresh updates unchanged managed copies only after approval. In the source checkout, use the installed plugin for Claude skill discovery; live verification of that flow is pending.

---

## Quick Start (5 Minutes)

### Step 1 — Add the framework plugin from its repository URL
Installing the plugin does not change any workspace, install hooks, start MCP servers, or grant access to other repositories. Private repositories use your client's existing authorized Git access; never paste credentials into chat. No separate clone or installer script is needed. Add the repository URL only if you trust its source.

- **Claude Code**: add the Git URL as a plugin marketplace, install the `agentic-devops` plugin from it, then invoke its `setup` skill ([Claude Code plugin installation](https://code.claude.com/docs/en/plugins/install)).
- **GitHub Copilot**: a plugin path is a future candidate and is not yet verified. Prepare the workspace from a client that supports the plugin, then open it in Copilot.

Exact discovery and invocation on each live client are still pending verification. If source access or plugin policy blocks installation, there is no silent clone-and-run fallback; resolve access first.

### Step 2 — Choose your layout (the setup skill prepares it)
Open the folder where you will work and run the `setup` skill. It asks for the layout, target folder, runtimes and optional hooks, previews every file change and conflict, and writes only after you confirm.

| Layout | Use when | Open your client in |
|---|---|---|
| `inside` | Product repos are cloned under the framework's `workspace/` folder | The framework workspace |
| `alongside` | The framework folder sits next to existing sibling repos | The framework workspace |
| `single-repo` | The framework attaches to one existing product repo (kept out of `git status` via `.git/info/exclude`) | That product repo |
| `custom` | Any other folder you choose | That folder |

> **Migration and updates**: workspaces created by the removed `scripts/install.sh` are not changed silently; setup reports legacy links or hooks as conflicts. A refresh updates unchanged managed files only after approval, preserves your edited `config/*.yaml`, and never replaces foreign or legacy hooks without an explicit request.

---

### Step 3 — Run the interactive `setup` skill
Once the workspace is prepared, continue in the same session or reopen your AI coding tool (**Claude Code** or **GitHub Copilot**) in the prepared folder.

It will walk you through:
1. **Team config** *(skipped if already populated)*: configures `config/providers.yaml`, auto-detects repo branches/commands into `config/repos.yaml`, and confirms `config/execution.yaml` & `config/evidence.yaml`.
2. **Your local runtime & MCPs**: generates secret-free MCP config(s) for the tool(s) you personally use:
   - Claude Code → `.mcp.json`
   - GitHub Copilot / VS Code → `.vscode/mcp.json`
3. **Verification**: checks local files and configuration, then confirms live provider and requested hook behavior before reporting readiness.

The interview offers one issue tracker and one or more documentation sources. If your team uses Azure Boards, it can suggest Azure Repos and Azure Wiki; you can change either choice. Existing single-documentation-source configurations remain supported. Setup asks before connecting to external services.

For teams editing provider configuration directly, multiple documentation sources use this shape:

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

For an existing single-source configuration, keep `type` and `space_key` with `sources` empty or absent. Do not populate both forms; use `type: none` with an empty list when no documentation source is selected.

An existing compatible Python 3.10 or later can be used without an automatic upgrade. Python 3.10 has reached the end of upstream security support, so setup warns before proceeding. When installation is needed, setup recommends a tested, supported version and asks for approval.

### Step 4 — Authenticate your local tools *(never commit secrets)*
- **Atlassian (Jira + Confluence)**: authenticate via browser OAuth in your runtime (e.g. `/mcp` in Claude Code).
- **GitHub**: export `GITHUB_TOKEN` in your local shell profile (`~/.zshrc` / `~/.bashrc`).
- **Azure DevOps**: export `AZURE_DEVOPS_ORG` and `AZURE_DEVOPS_EXT_PAT` (or sign in with `az login`).

---

## Daily Usage Example

Once `setup` reports **framework ready**, you don't need to run any helper scripts by hand — the skills and Git hooks handle them automatically.

Example starting a ticket (`US-201`) in your AI tool:
1. **Start**: *"Use `orchestration` (or `understand-and-plan`) to work on US-201."*
2. **Understand & Plan**: The agent gathers ticket/docs context into `context/tasks/US-201/context.md`.
   - If critical info is missing, it asks you — or posts questions to the tracker and puts the task `ON HOLD`.
   - Once ready, it writes `context/tasks/US-201/spec.md` and **stops at Approval Gate 1** (no code edits allowed until you approve).
3. **Develop & Validate**: After you approve the plan, the agent creates a task branch/worktree, implements and tests the change, pauses for manual testing if needed, records evidence in `context/tasks/US-201/progress.md`, and verifies `config/evidence.yaml`.
4. **Deliver**: The agent runs the 9-point documentation review, promotes the spec to `docs/specs/` (if enabled), and **stops at Approval Gate 2** with the full PR preview and evidence. Once you approve, it opens the PR and updates the ticket.
5. **PR Feedback**: If reviewers leave comments later, say *"Use `deliver` to address PR review comments on US-201"* to loop cleanly back through validation and Gate 2.

---

## Repository Structure

```text
.
├── AGENTS.md                        # Shared cross-runtime instructions
├── CLAUDE.md                        # Claude Code entrypoint (@AGENTS.md)
├── .agents/skills/                  # Core skills (universal across runtimes)
│   ├── setup/                       # Phase 1: interview, MCP catalog, repo detection, verify
│   ├── understand-and-plan/         # Phase 2: context, readiness/ON HOLD, spec, Gate 1
│   ├── develop-and-validate/        # Phase 3: branch/worktree, code, fix loop, evidence check
│   ├── deliver/                     # Phase 4: 9-point doc review, Gate 2, PR, tracker, feedback
│   └── orchestration/               # Optional end-to-end & multi-repo coordinator
├── .claude/                         # Claude Code settings; prepared workspaces may contain skill copies
├── config/                          # Generic config schemas (repos, providers, execution, evidence)
├── scripts/                         # gate-check.sh, Python Git & Claude hooks (hooks/adf_hooks.py)
├── docs/                            # Roadmap, ADRs (docs/decisions/), promoted specs (docs/specs/)
├── context/                         # Local, gitignored task context & evidence
└── tests/                           # Automated framework self-tests
```

## Running Framework Self-Tests

From the root of the framework repository:
```bash
./tests/run-tests.sh
```

The Python-backed gate, evidence checks, setup verifier, repo detection, MCP rendering, orchestration helper, and optional Claude hook require Python with the pinned PyYAML dependency in `requirements.txt`. Until a workspace has a managed environment, point `ADF_PYTHON` at an isolated Python environment containing that dependency. These checks fail closed if the environment is unavailable.

Ruby is not required anywhere in the framework.

The plugin's preparation preview requires Python 3.10 or later and explicit confirmation. It can copy bundled assets into a workspace and provision hash-locked PyYAML in `.adf/venv`, while preserving conflicting or incomplete environments. The configuration interview and readiness checks have not yet been validated end-to-end.

The discovery plugin bundles generated copies of shared workspace assets under `.agents/payload/`. After changing those source files, run `python scripts/build-plugin-payload.py --write` and review the generated changes. Running the command without `--write` checks for missing or stale files without changing them.

## Documentation
- Roadmap: [docs/ROADMAP.md](docs/ROADMAP.md)
- Architecture Decision Records: [docs/decisions/](docs/decisions/)
