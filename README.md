# Agentic DevOps Framework

A reusable, runtime-agnostic DevOps workflow framework for **Claude Code**, **GitHub Copilot**, and **Codex**.

It guides tasks from issue ticket to reviewed PR through four phase skills — **`setup`**, **`understand-and-plan`**, **`develop-and-validate`**, and **`deliver`** (plus an optional **`orchestration`** coordinator) — with portable safety gates enforced across runtimes.

> The agent plugin includes workspace preparation, optional per-repository Git hook installation, and a configuration interview with explicit approval. It does not yet replace the bootstrap installer.

### Marketplace transition (in progress)

The planned distribution paths are a Git-backed plugin marketplace in [Claude Code](https://code.claude.com/docs/en/plugins/install), Git-source agent plugins in [VS Code/Copilot](https://code.visualstudio.com/docs/agent-customization/agent-plugins), and a Git-backed marketplace in [Codex CLI](https://developers.openai.com/plugins/build/plugins). Client-specific discovery and invocation still require live validation. Use only a trusted repository, check client and organizational policy, and use the client's existing authorized Git access for private repositories; never share credentials in chat.

Plugin setup previews workspace and dependency changes before requesting confirmation. Existing conflicts require manual integration, and refreshes require explicit approval. Existing installer-linked workspaces are not automatically migrated; retain the legacy installation until a safe migration is verified.

The authored skills live in `.agents/skills/` inside the plugin. When Claude Code is selected, approved preparation copies them into the workspace's `.claude/skills/`; edit the authored source rather than those managed copies. A refresh updates unchanged managed copies only after approval. In the source checkout, use the installed plugin for Claude skill discovery; live verification of that flow is pending.

---

## Quick Start (5 Minutes)

### Step 1 — Clone the framework once
Clone this repository somewhere convenient on your machine (for example `~/tools/agentic-devops-framework`, or inside your projects folder for Layouts A/B):

```bash
git clone <framework-repo-url> ~/tools/agentic-devops-framework
```

### Step 2 — Bootstrap your workspace (`scripts/install.sh`)
`scripts/install.sh` is the **only** script you run manually. You can invoke it from any directory — just pass `--target` pointing to **the folder where you will open Claude Code, GitHub Copilot, or Codex**.

Pick the layout that matches how your repositories are organized:

#### Option A — Repos inside the framework (`inside`)
```text
~/projects/agentic-devops-framework/   ← clone framework here
  └── workspace/
        ├── repo-a/                    ← clone product repos here
        └── repo-b/
```
```bash
cd ~/projects/agentic-devops-framework
./scripts/install.sh --layout inside --target .
```
**Then open Claude Code / Copilot / Codex in**: `~/projects/agentic-devops-framework`

#### Option B — Framework alongside sibling repos (`alongside`)
```text
~/projects/
  ├── agentic-devops-framework/        ← clone framework here
  ├── repo-a/                          ← existing product repo
  └── repo-b/                          ← existing product repo
```
```bash
cd ~/projects/agentic-devops-framework
./scripts/install.sh --layout alongside --target .
```
**Then open Claude Code / Copilot / Codex in**: `~/projects/agentic-devops-framework`

#### Option C — Single existing product repo (`single-repo`)
```text
~/tools/agentic-devops-framework/      ← cloned once anywhere on disk
~/projects/my-app/                     ← your existing product repo
```
```bash
cd ~/projects/my-app
~/tools/agentic-devops-framework/scripts/install.sh \
  --layout single-repo \
  --target . \
  --install-hooks
```
**Then open Claude Code / Copilot / Codex in**: `~/projects/my-app`
*(Framework links are automatically hidden from `git status` via `.git/info/exclude`, keeping your repo clean.)*

#### Option D — Custom path (`custom`)
Link the framework from any path on disk into any workspace folder you choose:
```bash
~/tools/agentic-devops-framework/scripts/install.sh \
  --layout custom \
  --target ~/work/client-x \
  --runtimes claude-code,github-copilot,codex
```
**Then open Claude Code / Copilot / Codex in**: `~/work/client-x`

> **Upgrading later**: re-running `scripts/install.sh ... --force` refreshes managed symlinks and hook shims **without overwriting** your customized `config/*.yaml` files.

---

### Step 3 — Run the interactive `setup` skill
Open your AI coding tool (**Claude Code**, **GitHub Copilot**, or **Codex**) in the `--target` folder from Step 2 and ask it to run the **`setup`** skill (for example: *"Run the setup skill"*).

It will walk you through:
1. **Team config** *(skipped if already populated)*: configures `config/providers.yaml`, auto-detects repo branches/commands into `config/repos.yaml`, and confirms `config/execution.yaml` & `config/evidence.yaml`.
2. **Your local runtime & MCPs**: generates secret-free MCP config(s) for the tool(s) you personally use:
   - Claude Code → `.mcp.json`
   - GitHub Copilot / VS Code → `.vscode/mcp.json`
   - Codex → `.codex/config.toml`
3. **Verification**: checks local files and configuration, then confirms live provider and requested hook behavior before reporting readiness.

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
├── scripts/                         # Bootstrap installer, gate-check.sh, Python Git & Claude hooks (hooks/adf_hooks.py)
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

The legacy installer still uses Ruby to stamp the selected layout; its replacement is not yet complete.

The plugin's preparation preview requires Python 3.10 or later and explicit confirmation. It can copy bundled assets into a workspace and provision hash-locked PyYAML in `.adf/venv`, while preserving conflicting or incomplete environments. The configuration interview and readiness checks have not yet been validated end-to-end.

The discovery plugin bundles generated copies of shared workspace assets under `.agents/payload/`. After changing those source files, run `python scripts/build-plugin-payload.py --write` and review the generated changes. Running the command without `--write` checks for missing or stale files without changing them. The legacy installer is included temporarily for compatibility; the plugin preview does not execute it.

## Documentation
- Roadmap: [docs/ROADMAP.md](docs/ROADMAP.md)
- Architecture Decision Records: [docs/decisions/](docs/decisions/)
