# Agentic DevOps Framework: Development Roadmap

Last updated: 2026-12-18.

Status: This repository is the **reusable framework product** (not a live single-project workspace). The 4+1 skills, configuration schemas, scripts, automated tests, and cross-platform CI are complete, with architectural decisions in `docs/decisions/` and hosted marketplace-first setup verified on GitHub.

**Marketplace transition (completed):** Under [ADR-0005](decisions/0005-marketplace-first-workspace-setup.md), plugin-based preparation replaces the removed bootstrap installer and framework helpers use managed Python rather than Ruby. Codex support was retired during ADF-1. The setup interview offers plain-language explanations, evidence-based layout and runtime recommendations, multiple documentation sources, an Azure DevOps shortcut, and browser-first MCP sign-in (`OAuth` / interactive login wherever supported, with `--azure-org` support).

**Validation snapshot:**
- Cross-platform GitHub Actions CI (`.github/workflows/ci.yml`) runs on every push and PR across **`ubuntu-latest`**, **`macos-latest`**, and **`windows-latest`**: all 74 Python unit tests (with 0 skipped on Linux/macOS, covering both directory-symlink safety checks, and cross-drive NTFS junction resolution on Windows) and all 6 shell/contract test scripts (`shellcheck` included) pass.
- Hosted GitHub URL smoke tests passed on macOS on `2026-12-18` ([marketplace-smoke-tests.md](marketplace-smoke-tests.md)): `claude plugin validate .` passed with 0 warnings; **Claude Code 2.1.348** installed `agentic-devops@agentic-devops-framework` from `https://github.com/MadeColombia/Agentic-DevOps-Framework.git` and verified the revised setup interview (cancellation left `/tmp/adf smoke test` untouched; approval materialized `.agents/skills`, `.claude/skills`, `.github/copilot-instructions.md`, and `.adf/venv`, reporting `workspace prepared` without premature readiness claims; unreachable URLs reported a clear blocker). **VS Code 1.150.0 (GitHub Copilot)** opened the prepared workspace and discovered `.github/copilot-instructions.md`, `AGENTS.md`, and all 5 skills.
- Private-repository org/access policies, live external provider routing (including multi-source documentation lookup), and real-project adoption remain scheduled for the **M5 Beta Pilot**.

Sources used: `UserFlow-Setup Build.png`, `UserFlow-Skill-based.png`, `docs/decisions/`, and the current scaffold. Tool behavior (Claude Code, GitHub Copilot, Codex, MCP servers) changes often — verify current specs when implementing adapters and MCP catalog entries.

---

## Architecture Principles

Recorded in `docs/decisions/`:
- **Reusable & adaptable** ([ADR-0001](decisions/0001-reusable-framework-and-bootstrap-install.md)): no hardcoded client keys, paths, or secrets in this repo; supports Layouts A (inside), B (alongside), C (single repo), and custom paths via workspace-root linking and upgrade-safe configs.
- **4 main skills + optional orchestrator** ([ADR-0002](decisions/0002-four-phase-skill-architecture.md)): `setup`, `understand-and-plan`, `develop-and-validate`, `deliver`, plus optional `orchestration`, each modularized internally (`templates/`, `references/`, `scripts/`) with hard stop-gates and provider-neutral steps.
- **Per-user multi-runtime & layered gates** ([ADR-0003](decisions/0003-multi-runtime-and-layered-enforcement.md)): supports Claude Code and GitHub Copilot on the same team; bundles an MCP catalog tailored via an interactive `setup` interview; enforces safety gates via portable scripts + Git hooks plus optional native hooks.
- **Automated self-tests now, Beta Pilot on first project** ([ADR-0004](decisions/0004-verification-and-beta-pilot-strategy.md)): deterministic plumbing is tested in `tests/` during build; live MCP + real-project runs happen in M5.

---

## M0. Decisions, Repo Hygiene & Folder Structure

**Goal:** Core architectural decisions are written down, the repo structure matches the 4+1 skill model, and Git ignore rules protect local context.

**Deliverables**
1. Git repository initialized and published to GitHub with `.gitignore` covering `context/`, `.adf/`, and local worktree/settings files, plus cross-platform GitHub Actions CI.
2. `.agents/skills/` restructured into `setup`, `understand-and-plan`, `develop-and-validate`, `deliver`, and `orchestration` (with `templates/`, `references/`, `scripts/` subfolders). Plugin preparation creates Claude copies without symlinks.
3. Top-level `scripts/`, `tests/`, and `docs/decisions/` directories created.
4. ADRs recorded in `docs/decisions/` (`0001`–`0004`) and `docs/ROADMAP.md` aligned with them.

**Done when:** ADRs exist in `docs/decisions/`, the plugin contains the skills and prepared Claude workspaces have discovery copies, and `git check-ignore -v context/test.md` prints the `.gitignore` rule.

**Depends on:** nothing.

---

## M1. Contracts, Config Schemas & Artifact Templates

**Goal:** Define the exact YAML config contracts and Markdown handoff templates that connect all four skills so every skill and script agrees on the same data shapes.

**Deliverables**
1. **Finalize `config/*.yaml` schemas (generic templates/defaults, zero secrets)**:
   - `config/repos.yaml`: repo entries (`name`, `path`, `default_branch`, `branch_pattern`, `commands: {test, lint, build}`).
   - `config/providers.yaml`: team platforms only (`issue_tracker`, `docs`, `git` with placeholder fields — no single `runtime:` lock).
   - `config/execution.yaml`: approval gates (`plan_before_code`, `before_pr`), `deploy.automatic: false`, protected branch rules, `fix_loop.max_attempts: 3`.
   - `config/evidence.yaml`: valid YAML defining `required` and `optional` evidence items.
2. **Task & delivery artifact templates** inside each skill's `templates/` folder:
   - `understand-and-plan/templates/context.md` (sources, dates, Jira updated timestamp, Git SHA, readiness status, assumptions).
   - `understand-and-plan/templates/spec.md` (what, why, affected files, implementation plan, testing approach, branch name, Approval Gate 1 marker).
   - `develop-and-validate/templates/progress.md` (phase state, AC-to-evidence mapping, test results, user testing, fix attempts, Approval Gate 2 marker).
   - `deliver/templates/pr-description.md` and Jira delivery summary format.
3. **Automated schema validation test** in `tests/` verifying all `config/*.yaml` files parse cleanly and match expected keys.

**Done when:** All four `config/*.yaml` files are valid, all templates exist in their skill folders, and the schema validation test exits with code 0.

**Depends on:** M0.

---

## M2. Portable Gates, Evidence Checks & Enforcement Hooks

**Goal:** Enforce core safety policies (`plan_before_code`, `before_pr`, protected branches, required evidence) deterministically across Claude Code and GitHub Copilot.

**Deliverables**
1. **Portable gate scripts** in `scripts/` (and `develop-and-validate/scripts/`):
   - `scripts/gate-check.sh`: verifies Approval Gate 1 marker in `context/tasks/<id>/` before code/commit and Approval Gate 2 marker before PR creation.
   - `develop-and-validate/scripts/check-evidence.sh`: validates `progress.md` against `config/evidence.yaml`.
2. **Portable Git hook templates** (`pre-commit`, `pre-push`):
   - Block direct commits/pushes to default/protected branches.
   - Verify plan approval before committing task code.
3. **Optional runtime-native enforcement adapter**:
   - Claude Code `.claude/settings.json` deny/ask rules (deny push to default branch, deny deploy commands, ask before PR creation) + optional `PreToolUse` hook template.
4. **Automated gate tests** in `tests/` simulating unapproved edits/commits, missing evidence, and direct pushes to `main` to verify every gate blocks as expected.

**Done when:** Automated tests prove that unapproved commits, direct default-branch pushes, and missing required evidence are blocked, while approved/valid states pass.

**Depends on:** M1.

---

## M3. Bootstrap Installer, MCP Catalog & `setup` Skill

**Goal:** Any developer can bootstrap the framework into Layouts A, B, C, or a custom path, run an interactive setup interview tailored to their runtime and providers, and verify readiness.

**Deliverables**
1. **Bootstrap** (superseded by the plugin-based setup in [ADR-0005](decisions/0005-marketplace-first-workspace-setup.md); the original `scripts/install.sh` has been removed):
   - Supports Layouts A (inside), B (alongside), C (single repo), and custom paths.
   - Links or places runtime discovery files (`AGENTS.md`, `CLAUDE.md`, `.agents/skills/`, `.claude/skills/`, `.github/`) at the workspace root where the developer opens their session.
   - Configures `.git/info/exclude` (or `.gitignore`) when target repos should stay clean.
   - Upgrade-safe: updates framework files without overwriting customized `config/*.yaml`.
2. **Bundled MCP Catalog** in `.agents/skills/setup/references/` and `templates/`:
   - Provider definitions for Atlassian (Jira + Confluence), GitHub, and Azure DevOps.
   - Runtime output templates for Claude Code (`.mcp.json`) and GitHub Copilot/VS Code (`.vscode/mcp.json`) preferring browser OAuth / interactive sign-in wherever supported and falling back to env-var placeholders only where required (never hardcoded secrets).
3. **`setup` skill** (`.agents/skills/setup/SKILL.md`):
   - Runs a two-part interactive questionnaire:
     - *Team/project*: issue tracker, docs, git host, repos (with auto-detection of stack, test/lint/build commands, default branch, PR template), policies, and evidence.
     - *Developer-local*: runtime(s) (Claude Code / Copilot), install layout/path, MCP config generation, and auth/env-var check.
   - Runs `setup/scripts/verify-setup.sh` for local file and configuration checks. Live client discovery, provider access, and hook enforcement require separate verification.
4. **`README.md`** with a quick-start guide for adopting teams and developers.
5. **Automated installer & verify tests** in `tests/` running against temporary simulated A, B, C, and custom-path repositories.

**Done when:** Automated tests pass across all four preparation layouts (A, B, C, custom path), verify-setup exits 0, and repeating preparation preserves customized `config/*.yaml`.

**Depends on:** M2.

---

## M4. Core Delivery Skills (`2`, `3`, `4`) & `orchestration`

**Goal:** Implement the complete, provider-neutral procedures for Phases 2–4 and optional multi-repo orchestration, aligned with the flow diagrams and internal stop-gates.

**Deliverables**
1. **`understand-and-plan` skill**:
   - Gather context (ticket, epic, linked issues, docs/Confluence, optional transcripts) → write/refresh `context/tasks/<id>/context.md`.
   - Readiness gate: detect gaps, propose questions, record explicitly user-approved assumptions, or post clarification to the tracker, transition to blocked/pending, assign PM/PO, and stop (`ON HOLD`).
   - Technical planning: inspect target repo guidelines/conventions, pick branch name, write `spec.md`, present plan summary, and stop at **Approval Gate 1**.
2. **`develop-and-validate` skill**:
   - Create branch/worktree using `repos.yaml` convention while pointing back to shared `context/`.
   - Implement changes, add/update tests, run configured lint/test/build commands, write implementation summary to `progress.md`.
   - Handle manual **User Testing** handoff when required.
   - Run root-cause **Fix Loop** on failures, stopping at `max_fix_attempts` from `execution.yaml`.
   - Validate all required items in `config/evidence.yaml` via `check-evidence.sh`.
3. **`deliver` skill**:
   - Run the **9-point documentation impact review** (Architecture, User behavior, APIs, Configuration, Business rules, Security, Deployment, Developer instructions, Operations) and promote approved spec to `docs/specs/` when configured.
   - Present PR preview, doc changes, and evidence for **Approval Gate 2**.
   - Create PR (using repo template when present, else `deliver/templates/pr-description.md`).
   - Update issue tracker (branch, commit SHA, PR link, summary, AC, test results, environment, evidence, doc links, limitations).
   - Support **PR review feedback loop**: read review comments and re-enter `develop-and-validate` → re-validate → Approval Gate 2.
4. **`orchestration` skill & `repos.sh`**:
   - Chain phases 2 → 3 → 4, resume from `progress.md` across sessions, and coordinate multi-repo stories (linked branches/PRs, single tracker update).
   - Implement `.agents/skills/orchestration/repos.sh` (`list`, `status`, `pull`, `sync-settings`), validated with `bash -n` and `shellcheck`.
5. **Provider reference guides** (`references/providers/` for Jira+Confluence, GitHub, Azure DevOps) so skills stay tool-agnostic.
6. **Automated contract tests** in `tests/` checking all `SKILL.md` frontmatter, plugin and prepared-workspace discovery files, template references, and `bash -n` / `shellcheck` on all scripts.
7. **Update flow diagrams** (`WAYU.drawio` / exports) to reflect doc review before PR, Approval Gate 2, PR feedback loop, and the 4+1 skill structure.

**Done when:** All 5 skills, provider references, templates, and `repos.sh` are complete and all automated framework tests pass in CI.

**Depends on:** M3.

---

## M5. Beta Pilot & Hardening (First Real Project)

**Goal:** Validate live MCP connections, multi-runtime execution, and end-to-end delivery on a real adopting project, then harden any gaps discovered.

> [!NOTE]
> Because live MCP and real-project testing are intentionally deferred during M1–M4 ([ADR-0004](decisions/0004-verification-and-beta-pilot-strategy.md)), treat this first adoption explicitly as a **Beta Pilot**.

**Deliverables**
1. Prepare one pilot project using the completed marketplace plugin + `setup` flow (verifying client/company tool and data policies first).
2. Run 2–3 developers (covering Claude Code and/or GitHub Copilot) over 1–2 sprints on real stories, including:
   - One deliberately incomplete story (verify `ON HOLD` path).
   - One normal story end-to-end (verify Gate 1, worktree, evidence check, docs review, Gate 2, PR, tracker update).
   - One PR review feedback round.
   - One two-repo story (if applicable).
3. Track simple pilot metrics (stories attempted vs. delivered, missing-info stops, review rework, gate bypasses).
4. Harden: convert any ignored text instruction into a deterministic script/hook, fix MCP catalog quirks, and add an approval audit trail to `progress.md`.
5. Evaluate the marketplace distribution and migration experience against pilot feedback.

**Done when:** A developer outside the core framework authors installs the framework from `README.md` alone and delivers a real story end-to-end.

**Depends on:** M4.

---

## Dependency Overview

```text
M0  Decisions, repo hygiene & 4+1 folder structure
 |
M1  Config schemas & artifact templates (+ schema tests)
 |
M2  Portable gates, evidence checks & hooks (+ gate tests)
 |
M3  Bootstrap installer, MCP catalog & setup skill (+ layout tests)
 |
M4  Delivery skills (2, 3, 4), orchestration & repos.sh (+ contract tests)
 |
M5  Beta Pilot on first real project & hardening
```

---

## Decisions Status

| Decision | Status | Reference |
|---|---|---|
| Distribution model & Layouts A/B/C/custom | Decided & verified (hosted GitHub URL) | [ADR-0005](decisions/0005-marketplace-first-workspace-setup.md) |
| 4 main skills + optional orchestration & Deliver order | Decided | [ADR-0002](decisions/0002-four-phase-skill-architecture.md) |
| Per-user multi-runtime (Claude / Copilot), MCP catalog & layered gates | Decided; Codex retired | [ADR-0003](decisions/0003-multi-runtime-and-layered-enforcement.md) |
| Automated framework self-tests now, Beta Pilot on first project | Decided | [ADR-0004](decisions/0004-verification-and-beta-pilot-strategy.md) |
| Client/company MCP & data restrictions | Open (needed at M5) | Verify with adopting project before connecting client MCPs |
| Marketplace adoption experience | Open (needed at M5) | Evaluate during Beta Pilot |

---

## Milestone Checklist

- [x] M0: ADRs recorded, 4+1 skill structure in place, roadmap aligned, `context/` gitignored
- [x] M1: `config/*.yaml` schemas & skill templates finalized, schema validation test passes
- [x] M2: Portable gate/evidence scripts & Git hooks (+ optional Claude adapter) verified by automated tests
- [x] M3: Earlier bootstrap milestone completed; plugin-based preparation replaces the installer and is verified via hosted GitHub marketplace + cross-platform layout tests
- [x] M4: Skills, orchestration, `repos.sh`, and contract checks complete and passing in GitHub Actions CI (Ubuntu, macOS, Windows); optional `WAYU.drawio` diagram export refresh remains
- [ ] M5: Beta Pilot completed on first real project across runtimes; framework hardened
