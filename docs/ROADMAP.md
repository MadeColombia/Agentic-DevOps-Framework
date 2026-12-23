# Agentic DevOps Framework: Development Roadmap

Last updated: 2026-12-24.

Status: This repository is the **reusable framework product** (`v0.6.0`, not a live single-project workspace). All **6 skills** (`setup`, `understand-and-plan`, `develop-and-validate`, `deliver`, `orchestration`, and `dashboard`), configuration schemas, Python/shell helpers, automated tests, and cross-platform CI are complete, with architectural decisions in `docs/decisions/` and hosted marketplace-first setup verified on GitHub.

**Marketplace & workflow hardening (completed through `v0.6.0`):**
- Under [ADR-0005](decisions/0005-marketplace-first-workspace-setup.md), plugin-based preparation replaces the removed bootstrap installer and framework helpers use managed Python (`.adf/venv`) rather than Ruby (Codex support was retired during ADF-1).
- **`setup` (`Q1` → `Q16`)**: Enforces strict one-question-at-a-time ordering, native OS folder selection (`select_folder.py`), automatic step-by-step save/resume (`setup_state.py`), surgical framework uninstall behind a native OS / `/dev/tty` out-of-band human confirmation gate (`uninstall_workspace.py`), individual tool selection with deduplicated browser-first MCP sign-in (`Q12`), live project/status/space discovery (`Q13`–`Q14`), and multi-repo external directory sync (`repos.sh sync-settings`: `.claude/settings.json` `additionalDirectories` for Claude Code and `<workspace>.code-workspace` for GitHub Copilot when external repos exist).
- **`dashboard`**: Read-only local web (`127.0.0.1`, `GET`-only, strict CSP, zero external calls) and `--cli` / `--json` status dashboard showing the watched workspace path, a 3-card Workspace / Services / Active-Repo brief, repository focus filters, a 6-stage DevOps Road stepper + detour branches, visual Git worktree hierarchy, evidence & fix-loop budget, and audit timeline (offered once at task kickoff only when not already running).
- **End-to-end task lifecycle (`orchestration` → `understand-and-plan` → `develop-and-validate` → `deliver`)**:
  - Upfront **Ticket Picker** (`Assigned to You`, `Current Sprint`, and guided **Create a New User Story** matching planner nomenclature/template with user-approved related doc links).
  - Deduplicated `task_session.py` session management with a **3-option task-switch / parallel subagent guard** (`Park & Switch`, `Run in Parallel`, `Stay`), upfront [Conventional Branch](https://conventionalbranch.org/) creation from latest `origin/main` (`--base-branch` override), and runtime-neutral isolated Git worktrees at **`<workspace>/.adf/worktrees/<repo>/<TASK-ID>`** (automatically cleaned up via `cleanup-worktree` once pushed and commented on the PR, and re-attached from `origin/<branch>` on PR review feedback).
  - Outcome-only `WAITING_FOR_INFO` readiness gate tagging the task owner/PM in the planner and moving planner status to `Blocked` / `Waiting`.
  - **Autonomous 5-attempt fix loop** (`fix_loop.max_attempts: 5`) with user-approved cap bypass (`fix_loop_bypassed: true` + `fix_loop_bypass_approved_by`).
  - Gitignored **`.adf/context/`** local working state (specs never upload as files into product repos), **`render_pr_spec_comment.py`** posting the full sanitized spec, findings, autonomous fixes, and things to keep in mind as a comment on the PR (plus 180-day local completed-task pruning), and **selective user-approved documentation updates** with post-deliver erase/re-update reconciliation.

**Validation snapshot:**
- Cross-platform GitHub Actions CI (`.github/workflows/ci.yml`) runs on every push and PR across **`ubuntu-latest`**, **`macos-latest`**, and **`windows-latest`**: all Python unit test suites (covering workspace prep, surgical uninstall, setup state, folder picker, repo detection, MCP rendering, task sessions & worktree cleanup, dashboard, gates/hooks, PR spec comments, and plugin distribution) and all 6 shell/contract test scripts (`shellcheck` included) pass.
- Hosted GitHub URL smoke tests passed on macOS ([marketplace-smoke-tests.md](marketplace-smoke-tests.md)): `claude plugin validate .` passed with 0 warnings; **Claude Code** installed `agentic-devops@agentic-devops-framework` from `https://github.com/MadeColombia/Agentic-DevOps-Framework.git` and verified workspace preparation; **VS Code (GitHub Copilot)** discovered `.github/copilot-instructions.md`, `AGENTS.md`, and `.agents/skills/*`.
- Private-repository org/access policies, live external provider routing (including multi-source documentation lookup), and real-project adoption remain scheduled for the **M5 Beta Pilot**.

Sources used: `UserFlow-Setup Build.png`, `UserFlow-Skill-based.png`, `docs/decisions/`, and the current scaffold. Tool behavior (Claude Code, GitHub Copilot, MCP servers) changes often — verify current specs when implementing adapters and MCP catalog entries.

---

## Architecture Principles

Recorded in `docs/decisions/`:
- **Reusable & adaptable** ([ADR-0001](decisions/0001-reusable-framework-and-bootstrap-install.md)): no hardcoded client keys, paths, or secrets in this repo; supports Layouts A (`inside`), B (`alongside`), C (`single-repo`), and `custom` paths via workspace-root entrypoints and upgrade-safe configs.
- **4 phase skills + orchestrator + read-only dashboard** ([ADR-0002](decisions/0002-four-phase-skill-architecture.md)): `setup`, `understand-and-plan`, `develop-and-validate`, `deliver`, `orchestration`, and `dashboard`, each modularized internally (`templates/`, `references/`, `scripts/`, `assets/`) with hard stop-gates and provider-neutral steps.
- **Per-user multi-runtime & layered gates** ([ADR-0003](decisions/0003-multi-runtime-and-layered-enforcement.md)): supports Claude Code and GitHub Copilot on the same team; bundles a secret-free MCP catalog tailored via an interactive `setup` interview; enforces safety gates via portable scripts + Git hooks plus optional native hooks.
- **Automated self-tests now, Beta Pilot on first project** ([ADR-0004](decisions/0004-verification-and-beta-pilot-strategy.md)): deterministic plumbing is tested in `tests/` during build; live MCP + real-project runs happen in M5.

---

## M0. Decisions, Repo Hygiene & Folder Structure

**Goal:** Core architectural decisions are written down, the repo structure matches the modular skill model, and Git ignore rules protect local `.adf/` task state and worktrees.

**Deliverables**
1. Git repository initialized and published to GitHub with `.gitignore` / `.git/info/exclude` covering `.adf/` (`.adf/context/`, `.adf/worktrees/`, `.adf/venv/`, managed manifests) and local settings files, plus cross-platform GitHub Actions CI.
2. `.agents/skills/` structured into `setup`, `understand-and-plan`, `develop-and-validate`, `deliver`, `orchestration`, and `dashboard`. Plugin preparation creates Claude discovery copies without symlinks.
3. Top-level `scripts/`, `tests/`, and `docs/decisions/` directories created.
4. ADRs recorded in `docs/decisions/` (`0001`–`0005`) and `docs/ROADMAP.md` aligned with them.

**Done when:** ADRs exist in `docs/decisions/`, the plugin contains all skills and prepared Claude workspaces have discovery copies, and `.adf/context/` is ignored by Git across every layout.

**Depends on:** nothing.

---

## M1. Contracts, Config Schemas & Artifact Templates

**Goal:** Define the exact YAML config contracts and Markdown handoff templates that connect all skills so every skill and script agrees on the same data shapes.

**Deliverables**
1. **Finalize `config/*.yaml` schemas (generic templates/defaults, zero secrets)**:
   - `config/repos.yaml`: `layout` + repo entries (`name`, `path`, `default_branch`, `branch_pattern`, `commands: {install, test, lint, build}`).
   - `config/providers.yaml`: team platforms only (`issue_tracker`, `docs`, `git` with placeholder fields — no single `runtime:` lock).
   - `config/execution.yaml`: approval gates (`plan_before_code`, `before_pr`), `deploy.automatic: false`, protected branch rules, `fix_loop.max_attempts: 5`.
   - `config/evidence.yaml`: valid YAML defining `required` and `optional` evidence items.
2. **Task & delivery artifact templates** inside each skill's `templates/` folder (stored per task in gitignored `.adf/context/tasks/<id>/`):
   - `understand-and-plan/templates/context.md` (sources, dates, tracker updated timestamp, Git SHA, outcome-only readiness status, assumptions).
   - `understand-and-plan/templates/spec.md` (`task_stage`, `blocking_questions`, `tagged_owner`, what, why, affected files, implementation plan, testing approach, Conventional Branch, worktree path, Approval Gate 1 marker).
   - `develop-and-validate/templates/progress.md` (phase state, AC-to-evidence mapping, test results, user testing, autonomous fix attempts & bypass attribution, approved doc update baselines, Approval Gate 2 marker).
   - `deliver/templates/pr-description.md` and tracker delivery summary format.
3. **Automated schema validation test** in `tests/` verifying all `config/*.yaml` files and templates parse cleanly and match expected keys.

**Done when:** All four `config/*.yaml` files are valid, all templates exist in their skill folders, and the schema validation test exits with code 0.

**Depends on:** M0.

---

## M2. Portable Gates, Evidence Checks & Enforcement Hooks

**Goal:** Enforce core safety policies (`plan_before_code`, `before_pr`, protected branches, required evidence, fix-loop cap + user-approved bypass) deterministically across Claude Code and GitHub Copilot.

**Deliverables**
1. **Portable gate scripts** in `scripts/` (and `develop-and-validate/scripts/`):
   - `scripts/gate-check.sh` / `scripts/gate_checks.py`: verifies Approval Gate 1 marker in `.adf/context/tasks/<id>/` before code/commit and Approval Gate 2 marker (plus fix-loop cap or attributed `fix_loop_bypassed: true`) before PR creation.
   - `develop-and-validate/scripts/check-evidence.sh`: validates `progress.md` against `config/evidence.yaml`.
2. **Portable Git hook templates** (`pre-commit`, `pre-push` via `scripts/hooks/adf_hooks.py`):
   - Block direct commits/pushes to default/protected branches.
   - Verify plan approval before committing task code across main checkouts and `.adf/worktrees/` worktrees.
3. **Optional runtime-native enforcement adapter**:
   - Claude Code `.claude/settings.json` deny/ask rules (deny push to default branch, deny deploy commands, ask before PR creation) + optional `PreToolUse` hook.
4. **Automated gate tests** in `tests/` simulating unapproved edits/commits, missing evidence, fix-loop cap/bypass, and direct pushes to `main` to verify every gate blocks as expected.

**Done when:** Automated tests prove that unapproved commits, direct default-branch pushes, and missing required evidence are blocked, while approved/valid states pass.

**Depends on:** M1.

---

## M3. Marketplace Plugin, MCP Catalog & `setup` Skill

**Goal:** Any developer can install the plugin from GitHub, prepare Layouts A, B, C, or a custom path with dry-run previews, authenticate deduplicated MCPs via browser-first sign-in, resume interrupted setups, or surgically uninstall behind a human gate.

**Deliverables**
1. **Plugin-based workspace preparation** (`prepare_workspace.py`, `provision_python.py`, `setup_state.py`, `select_folder.py`, `uninstall_workspace.py` — superseding the retired `scripts/install.sh` per [ADR-0005](decisions/0005-marketplace-first-workspace-setup.md)):
   - Supports Layouts A (`inside`), B (`alongside`), C (`single-repo`), and `custom` paths with native OS folder picker dialogs first.
   - Places runtime discovery files (`AGENTS.md`, `CLAUDE.md`, `.agents/skills/`, `.claude/skills/`, `.github/copilot-instructions.md`) and `.git/info/exclude` or `.gitignore` rules after dry-run preview approval.
   - Saves progress after every step (`Continue` vs `Start all over` on incomplete workspaces; `Make changes` vs `Delete the framework` with `--keep-runtimes` and a native OS / `/dev/tty` human gate on completed workspaces).
2. **Bundled MCP Catalog** in `.agents/skills/setup/references/mcp-catalog.yaml` (`render_mcp_config.py`):
   - Deduplicated provider definitions for Atlassian (Jira + Confluence), GitHub, and Azure DevOps.
   - Secret-free runtime outputs for Claude Code (`.mcp.json`) and GitHub Copilot/VS Code (`.vscode/mcp.json`) using browser OAuth / interactive sign-in wherever supported (zero credentials in chat or files).
3. **`setup` skill** (`.agents/skills/setup/SKILL.md`):
   - Sequential `Q1`–`Q16` interview with individual tool selection, additive Azure DevOps stack shortcut, single `Q12` MCP auth gate (with retry or deferred `pending_mcps`), live MCP project/status/space selection (`Q13`–`Q14`), Conventional Branch defaults, external multi-repo sync (`.claude/settings.json` + Copilot `<workspace>.code-workspace`), and `verify_setup.py` readiness verification.
4. **`README.md`** with quick-start, layout examples, browser/OS MCP sign-in instructions, project/space key lookup table, daily workflow, and dashboard usage.

**Done when:** Automated tests pass across all four preparation layouts (`inside`, `alongside`, `single-repo`, `custom`), `verify_setup.py` exits 0, surgical uninstall preserves 100% of project files behind the human gate, and repeating preparation preserves customized `config/*.yaml`.

**Depends on:** M2.

---

## M4. Core Delivery Skills (`2`, `3`, `4`), `orchestration` & `dashboard`

**Goal:** Implement the complete, provider-neutral procedures for Phases 2–4, multi-repo/task-switch orchestration, and the read-only local status dashboard.

**Deliverables**
1. **`understand-and-plan` skill** (`task_session.py`):
   - Upfront **Ticket Picker** (`Assigned to You`, `Current Sprint`, and guided **Create a New User Story** matching planner nomenclature/template with user-approved related doc links).
   - Moves planner to `In Progress`, fetches `origin/<default_branch>` (`main` unless `--base-branch` is specified), and creates/reuses one Conventional Branch, one isolated `.adf/worktrees/<repo>/<id>` worktree, and one `.adf/context/tasks/<id>/spec.md`.
   - Outcome-only readiness gate: when waiting on missing info, updates `spec.md` (`WAITING_FOR_INFO`), comments on the planner tagging the task owner/PM, and moves the planner to `Blocked` / `Waiting` (checking answers on resume before returning to `In Progress`).
   - Stops at **Approval Gate 1** before any product code changes.
2. **`develop-and-validate` skill**:
   - Works strictly inside `.adf/worktrees/<repo>/<id>`, implements `spec.md` and tests, and runs configured `lint` / `test` / `build` checks.
   - Runs an **autonomous 5-attempt root-cause fix loop** (`fix_loop.max_attempts: 5`), asking the user at `5/5` whether to bypass the cap and continue fixing.
   - Verifies alignment with `context.md`, creates clean local Conventional Commits, handles manual **User Testing** when required, and validates required items in `config/evidence.yaml` via `check-evidence.sh`.
3. **`deliver` skill** (`render_pr_spec_comment.py`):
   - Runs a selective **9-point documentation impact review**: proposes updates to repo docs, `repo-context.md`, Confluence, or Azure Wiki only when important changes would leave docs out of date, requiring explicit user approval for every doc edit (and reconciling post-deliver doc erasure/re-updates with user approval).
   - Keeps working specs local in `.adf/context/` (never uploaded as repo files), presents the PR preview + compiled **PR Spec & Findings comment** at **Approval Gate 2**, pushes, opens the PR, posts the full sanitized spec/findings/fixes comment on the PR, auto-cleans `.adf/worktrees/<repo>/<id>` (`cleanup-worktree`), prunes completed local task folders older than 180 days, updates the planner (`Ready for Review`), and supports the **PR review feedback loop** (re-attaching the worktree from `origin/<branch>`).
4. **`orchestration` skill & `repos.sh`**:
   - Routes from the Ticket Picker, offers the live Web Dashboard once at task kickoff when not already running, guards active task switches (`Park & Switch`, `Run in Parallel`, `Stay`), synchronizes planner roadmap stages, chains phases 2 → 3 → 4 seamlessly, and coordinates multi-repo stories (`repos.sh list|status|pull|sync-settings`).
5. **`dashboard` skill** (`dashboard_data.py`, `serve.py`, `assets/`):
   - Strictly read-only local web (`127.0.0.1`, `GET`-only, strict CSP, Host check, secret redaction) and `--cli` / `--json` dashboard displaying workspace/services/repo brief, 6-stage DevOps Road + detours, visual Git worktrees, evidence/fix-loop budgets, and audit timeline.
6. **Provider reference guides & contract tests**:
   - Provider guides (`understand-and-plan/references/provider-operations.md`, `deliver/references/provider-delivery.md`) and automated contract tests verifying all 6 `SKILL.md` files, references, templates, assets, and `bash -n` / `shellcheck`.

**Done when:** All 6 skills, provider references, templates, `task_session.py`, `render_pr_spec_comment.py`, `dashboard`, and `repos.sh` are complete and all automated framework tests pass in CI.

**Depends on:** M3.

---

## M5. Beta Pilot & Hardening (First Real Project)

**Goal:** Validate live MCP connections, multi-runtime execution, and end-to-end delivery on a real adopting project, then harden any gaps discovered.

> [!NOTE]
> Because live MCP and real-project testing are intentionally deferred during M1–M4 ([ADR-0004](decisions/0004-verification-and-beta-pilot-strategy.md)), treat this first adoption explicitly as a **Beta Pilot**.

**Deliverables**
1. Prepare one pilot project using the completed marketplace plugin + `setup` flow (verifying client/company tool and data policies first).
2. Run 2–3 developers (covering Claude Code and/or GitHub Copilot) over 1–2 sprints on real stories, including:
   - Ticket Picker + one newly created user story (verify planner template/nomenclature & user-approved doc links).
   - One deliberately incomplete story (verify `WAITING_FOR_INFO` owner-tagged comment, `Blocked`/`Waiting` transition, and resume check).
   - One normal story end-to-end (verify live dashboard, Gate 1, `.adf/worktrees/` isolation, autonomous fix loop, selective user-approved doc review, Gate 2, PR + spec/findings comment, worktree cleanup, and tracker update).
   - One PR review feedback round (verify worktree re-attach from `origin/<branch>` and post-deliver doc reconciliation).
   - One two-repo story (verify `.claude/settings.json` `additionalDirectories` and Copilot `<workspace>.code-workspace`).
3. Track simple pilot metrics (stories attempted vs. delivered, missing-info stops, autonomous fixes, review rework, gate bypasses).
4. Harden: convert any ignored text instruction into a deterministic script/hook and refine MCP catalog edge cases based on live client feedback.

**Done when:** A developer outside the core framework authors installs the framework from `README.md` alone and delivers a real story end-to-end.

**Depends on:** M4.

---

## Dependency Overview

```text
M0  Decisions, repo hygiene & modular skill structure
 |
M1  Config schemas & .adf/context artifact templates (+ schema tests)
 |
M2  Portable gates, evidence checks & hooks (+ gate tests)
 |
M3  Marketplace plugin, MCP catalog, setup interview & surgical uninstall (+ layout tests)
 |
M4  Delivery skills (2, 3, 4), orchestration, worktree lifecycle & read-only dashboard (+ contract tests)
 |
M5  Beta Pilot on first real project & hardening
```

---

## Decisions Status

| Decision | Status | Reference |
|---|---|---|
| Distribution model & Layouts A/B/C/custom | Decided & verified (hosted GitHub URL) | [ADR-0005](decisions/0005-marketplace-first-workspace-setup.md) |
| 4 phase skills + orchestration + read-only dashboard & Deliver order | Decided | [ADR-0002](decisions/0002-four-phase-skill-architecture.md) |
| Per-user multi-runtime (Claude / Copilot + `.code-workspace`), MCP catalog & layered gates | Decided; Codex retired | [ADR-0003](decisions/0003-multi-runtime-and-layered-enforcement.md) |
| Automated framework self-tests now, Beta Pilot on first project | Decided | [ADR-0004](decisions/0004-verification-and-beta-pilot-strategy.md) |
| Client/company MCP & data restrictions | Open (needed at M5) | Verify with adopting project before connecting client MCPs |
| Marketplace adoption experience | Open (needed at M5) | Evaluate during Beta Pilot |

---

## Milestone Checklist

- [x] M0: ADRs recorded, 6-skill structure in place, roadmap aligned, `.adf/` gitignored
- [x] M1: `config/*.yaml` schemas & `.adf/context/` skill templates finalized, schema validation test passes
- [x] M2: Portable gate/evidence scripts & Git hooks (+ Claude adapter & 5-try fix-loop bypass gate) verified by automated tests
- [x] M3: Marketplace plugin preparation, `Q1`–`Q16` setup interview, browser-first MCP sign-in, step-by-step resume, Copilot `.code-workspace` sync, and human-gated surgical uninstall verified
- [x] M4: Skills, ticket picker & story creator, `.adf/worktrees/` lifecycle & auto-cleanup, PR spec/findings comments, selective user-approved doc reconciliation, `orchestration`, `repos.sh`, and `dashboard` complete and passing in GitHub Actions CI (Ubuntu, macOS, Windows); optional `WAYU.drawio` diagram export refresh remains
- [ ] M5: Beta Pilot completed on first real project across runtimes; framework hardened
