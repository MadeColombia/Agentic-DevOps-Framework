# Agentic DevOps Framework: development roadmap

Date: 2026-12-01. Status of the framework when this was written: Layout B scaffold exists (AGENTS.md, CLAUDE.md, five skill stubs, four config YAMLs, docs/specs, context/), but every skill is a `TODO`, `repos.yaml` is empty, no MCP servers are configured and the folder is not a Git repo yet.

Sources used: `../agentic-framework-context.md`, the diagram exports `UserFlow-Skill-based.png` and `UserFlow-Setup Build.png`, and the current scaffold. `WAYU.drawio` itself was not found inside the Accenture folder, so the PNG exports were used instead.

Tool behavior (Claude Code, Copilot, MCP servers) changes often. Before building a milestone, check the current docs linked in the context file.

---

## How to read this roadmap

The work follows the same four phases as the diagram: **Setup**, **Understand and plan**, **Develop and validate**, **Deliver**. Before those there is a short **Phase 0** to close the decisions that block everything else, and after them a **Pilot** phase where the framework is used on real tasks.

Each phase lists:

- **Goal**: what is true when the phase is done.
- **Deliverables**: the files or changes to produce.
- **Done when**: a check you can run to prove it works.
- **Depends on**: which earlier phases must be finished.

The rule of thumb: build one thin path end to end first (one repo, one Jira story, one PR), then widen it. Do not write all five skills in full before any of them has run on a real task.

---

## Phase 0. Decisions and repo hygiene

**Goal:** the choices that every later phase depends on are written down.

**Deliverables**

1. Confirm **Layout B** (framework next to product repos). It is assumed by the scaffold but not confirmed.
2. Choose the **day-one runtime**: Claude Code only, or Claude Code plus GitHub Copilot. Recommendation: Claude Code first, Copilot parity in Phase 6, because approvals can be enforced with Claude Code settings and hooks, while Copilot access to sibling repos is still unverified.
3. Choose **one pilot product repo** and one or two real, small Jira stories to test with.
4. Check whether the client or Accenture restricts tools (allowed MCP servers, allowed models, data rules for Jira and Confluence content).
5. Run `git init` in the framework folder, make a first commit, and push to the team's Git host.
6. Add `docs/decisions/` with one short file per decision (Architecture Decision Records), starting with the layout and runtime choices.

**Done when:** the decisions are in `docs/decisions/`, and `git check-ignore -v context/test.md` prints the `.gitignore` rule.

**Depends on:** nothing.

---

## Phase 1. Setup works end to end

**Goal:** a developer can clone the framework, connect tools and see the skills, Jira and the pilot repo from inside the agent. This matches the "Setup" column of the diagram.

**Deliverables**

1. **Register the pilot repo**
   - Fill `config/repos.yaml` (name, path, default branch, branch naming convention).
   - Add the same path to `permissions.additionalDirectories` in `.claude/settings.json`.
   - Decide which file is the source of truth. Recommendation: `repos.yaml`, with a small script that writes `additionalDirectories` from it, so the list is never kept in two places by hand.
2. **Connect tools**
   - Add a project `.mcp.json` (committed, no secrets) for the Atlassian MCP server (Jira and Confluence) and the Git host (GitHub or Azure DevOps).
   - Credentials stay in each developer's own login or environment, never in the repo.
   - Fill `config/providers.yaml` with the real values (Jira project key, Confluence space, Git org).
3. **Apply policies and permissions**
   - Turn `config/execution.yaml` rules into real permission settings in `.claude/settings.json` (for example deny `git push` to the default branch, deny deploy commands, ask before `gh pr create`).
   - Remember the limit from the context file: a rule written in YAML or Markdown is only advice. Only permissions, hooks and scripts actually block an action.
4. **Verify setup**
   - Add `scripts/verify-setup.sh` (or a `verify` section inside the orchestration skill) that checks: skills load, YAML files parse, every repo in `repos.yaml` exists, MCP servers respond, `context/` is ignored.
5. **README.md** with a five-minute install guide for a new developer.

**Done when:** in Claude Code, `/skills` lists all five skills, `/mcp` shows the Atlassian and Git servers connected, the agent can read a file from the pilot repo, and it can fetch a known Jira story. The verify script exits with code 0.

**Depends on:** Phase 0.

---

## Phase 2. Understand and plan

**Goal:** given a Jira key, the agent gathers context, decides if the task is ready, writes a plan and stops for approval. This matches the "Understand and plan" column.

**Deliverables**

1. **`tasks-knowledge` skill**
   - Read the story, its epic and linked issues, relevant Confluence pages, and (optional) meeting transcripts.
   - Save results in `context/tasks/<task-id>/context.md` with source, date, Jira "last updated" and Git commit, as described in section 8 of the context file.
   - Reuse saved context and refresh only what changed.
2. **`project-planning` skill**
   - Analyze and summarize: requirements, acceptance criteria (Definition of Done), dependencies, what needs to change.
   - **"Is the task ready?" branch**: when information is missing, list exactly what is missing and why, propose questions, and record explicit assumptions only when the user approves them.
   - **On hold path**: when the gap is not covered, write the question on the Jira task, change its status to the blocked status your Jira uses, and stop.
   - Prepare development: identify repo, read repo instructions and contribution guide, choose branch name, write the plan in `context/tasks/<task-id>/spec.md`.
3. **Approval gate 1 (plan before code)**
   - Present the plan in the format from the diagram (what, why, files, testing approach, branch name).
   - Enforce it, do not only ask for it. Options to compare: start sessions in plan mode, or a `PreToolUse` hook that blocks file edits until an approval marker exists in `context/tasks/<task-id>/`. Confirm hook behavior in the current Claude Code docs before relying on it.
4. **Templates** for `context.md`, `spec.md` and `progress.md`, stored inside the skill folders so the agent always uses the same shape.

**Done when:** on a pilot story, the agent produces `context.md` and `spec.md`, refuses to edit code before approval (test this on purpose), and on a deliberately incomplete story it asks clear questions instead of guessing.

**Depends on:** Phase 1.

---

## Phase 3. Develop and validate

**Goal:** after approval, the agent creates a branch, implements, tests and checks the acceptance criteria, looping on failures. This matches the "Develop and validate" column.

**Deliverables**

1. **`development-quality` skill**
   - Create the branch using the convention from `repos.yaml`. Use a worktree under `<repo>/.claude/worktrees/` so parallel tasks do not collide.
   - Point the worktree back to the original `context/` folder, because ignored files are not copied into new worktrees.
   - Implement following repo standards; add or update tests; run the repo's own lint and test commands.
   - Write the "Implementation complete" summary into `progress.md` (changes, files, tests run, results, known limitations, what could not be validated).
2. **User testing branch**: when the task needs manual testing, the agent stops with clear test steps and waits for the result.
3. **Fix loop** ("Gather information and fix"): on failure, review, find the cause, propose changes, apply only approved changes, re-run tests. Add a **retry limit** in `execution.yaml` (for example 3 attempts) after which the agent stops and asks for help.
4. **`config/evidence.yaml`** filled with what must exist before delivery (for example `tests_passed`, `acceptance_criteria_checked`, `lint_passed`), and a small check script that reads it.
5. Per-repo commands (test, lint, build) recorded in `repos.yaml` so the skill does not guess them.

**Done when:** on the pilot story, the agent creates the branch in a worktree, the tests run and pass, `progress.md` maps each acceptance criterion to evidence, and a forced test failure triggers the fix loop and then the retry limit.

**Depends on:** Phase 2.

---

## Phase 4. Deliver, plus the two missing pieces of the flow

**Goal:** the agent opens a PR, documents the change and updates Jira, with a second human approval before the PR. This matches the "Deliver" column and closes the known gap in the diagram.

**Deliverables**

1. **Approval gate 2 (before PR)**: show the PR title, description and evidence, and wait for approval. `execution.yaml` already has `before_pr: true`; enforce it with an `ask` permission on the PR-creation command or a hook.
2. **`delivery-documentation` skill**
   - Create the PR with the fields from the diagram (title, description, Jira link, summary, acceptance criteria covered, testing performed and evidence, known limitations, technical notes). Use the repo's PR template when one exists.
   - Review and documentation: check if the change affects architecture, user behavior, APIs, configuration, business rules, security, deployment, developer instructions or operations, and update the docs that need it.
   - Promote the approved spec from `context/` to `docs/specs/` when the team wants to keep it.
   - Update the Jira task (branch, commit SHA, PR link, summary, criteria, test results, environment, evidence, doc links, limitations).
3. **Feedback loop**: when reviewers comment on the PR, the agent reads the comments, goes back to "Develop solution" with them as input, and repeats validation and approval 2. Decide how it is triggered (developer runs a command, or a scheduled check).
4. **Update the diagram** (User Flow and Skill-based pages in `WAYU.drawio`) with approval 2 and the feedback loop, and with the new structure, since both pages are out of date.

**Done when:** the pilot story reaches "Task delivered and ready for review": a PR exists with all fields, Jira shows the links and evidence, the agent did not open the PR before approval 2, and one round of review comments was handled through the feedback loop.

**Depends on:** Phase 3.

---

## Phase 5. Orchestration and multi-repo

**Goal:** one command or one prompt runs the whole flow, and tasks can touch more than one repo.

**Deliverables**

1. **`orchestration` skill**: the "conductor" that calls the other four skills in order, decides when to read and write `context/`, and tracks state in `progress.md` so a task can be resumed in a new session.
2. **`repos.sh`**: helpers such as `list`, `status`, `pull` and `sync-settings` (writes `additionalDirectories` from `repos.yaml`). Validate with `bash -n` and `shellcheck`.
3. Register the remaining product repos and test a story that spans two repos (two branches, two linked PRs, one Jira update).
4. Optional: a slash command or short alias that starts the flow from a Jira key, for example "work on US-201".

**Done when:** starting from only a Jira key, a new session completes the full flow, and a two-repo story produces two linked PRs.

**Depends on:** Phase 4.

---

## Phase 6. Pilot, harden and package

**Goal:** the team uses it on real work, and other teams can install it.

**Deliverables**

1. **Pilot**: two or three developers use it for two sprints. Track simple numbers: stories attempted, stories delivered, how often the agent stopped for missing information, review rework.
2. **Hardening**: move any rule that was ignored during the pilot from text to a hook or permission. Add an audit log (for example a hook that appends each approval to `progress.md`).
3. **Tests for the framework itself**: a script that runs the verify checks and validates the YAML against a small schema; run it in CI on the framework repo.
4. **GitHub Copilot parity** (if chosen in Phase 0): check that skills load from `.agents/skills/`, add `.github/copilot-instructions.md` or rely on `AGENTS.md`, and test access to sibling repos.
5. **Layouts A and C**: document how to install into those layouts once B is stable.
6. **Installer**: evaluate `ceeai/STO_agentic-tooling` (`sto`) for installing skills and MCP servers instead of building a new installer.
7. **Optional Pi adapter**: following the earlier Pi review, keep the formats aligned (SKILL.md, AGENTS.md, standard MCP JSON), offer a Pi package only if someone asks for it, and skip Pi's experimental parts.

**Done when:** a developer outside the core team installs the framework from the README alone and delivers a story with it.

**Depends on:** Phase 5.

---

## Dependency overview

```text
Phase 0  Decisions
   |
Phase 1  Setup (repos, MCP, permissions, verify)
   |
Phase 2  Understand and plan  (+ approval gate 1)
   |
Phase 3  Develop and validate (+ evidence, retry limit)
   |
Phase 4  Deliver (+ approval gate 2, feedback loop, diagram update)
   |
Phase 5  Orchestration and multi-repo
   |
Phase 6  Pilot, harden, package (Copilot, layouts A/C, installer, Pi)
```

Work that can run in parallel:

- Templates (`context.md`, `spec.md`, `progress.md`, PR body) can be written during Phase 1.
- The diagram update can start as soon as approval 2 and the feedback loop are agreed, before Phase 4 is built.
- The `repos.sh` script can be written any time after Phase 1.

---

## Open decisions

| Decision | Needed by | Recommendation |
|---|---|---|
| Confirm Layout B | Phase 0 | B, matches `ceeai/home` |
| Day-one runtime | Phase 0 | Claude Code first, Copilot in Phase 6 |
| Which product repos to connect, and which is the pilot | Phase 0 | One small, well-tested repo with an active backlog |
| Client or company tool restrictions | Phase 0 | Ask before connecting MCP servers to client Jira or Confluence |
| Git host: GitHub or Azure DevOps | Phase 1 | Whatever the pilot repo uses |
| Source of truth for the repo list | Phase 1 | `repos.yaml`, generate `additionalDirectories` from it |
| How approval gates are enforced | Phase 2 | Hooks or permissions, not only instructions |
| Jira status names for "on hold" and "ready for review" | Phase 2 | Read them from the real Jira workflow |
| Retry limit in the fix loop | Phase 3 | 3 attempts, then stop and ask |
| How the feedback loop is triggered | Phase 4 | Developer starts it manually first; automate later |
| Is `Project-Wayu` related to this framework | Phase 6 | Keep it separate unless the team says otherwise |
| Installer: build or reuse `sto` | Phase 6 | Evaluate `sto` first |

---

## Milestone checklist

- [ ] M0: decisions recorded, Git repo created
- [ ] M1: `/skills` and `/mcp` work, pilot repo and Jira readable, verify script passes
- [ ] M2: plan produced for a real story, code edits blocked before approval
- [ ] M3: branch, implementation and tests in a worktree, evidence recorded
- [ ] M4: PR opened after approval 2, Jira updated, one feedback round handled, diagram updated
- [ ] M5: full flow from a Jira key, two-repo story works
- [ ] M6: pilot finished, framework installable by another developer
