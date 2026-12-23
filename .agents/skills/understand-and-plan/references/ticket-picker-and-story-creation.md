# Ticket Picker & Guided New User Story Creation Reference

Use this procedure whenever the developer invokes `orchestration` or `understand-and-plan` **without specifying a `<task-id>`** (e.g., *"Start a task"*, *"Show my tasks"*, *"What's in the sprint?"*), or asks to **create a new User Story / Task** directly.

---

## 1. Upfront Ticket Picker Menu

1. Run `task_session.py list` to inspect local active, parked, parallel, and `WAITING_FOR_INFO` tasks in `.adf/context/`:
   ```text
   <workspace>/.adf/venv/bin/python .agents/skills/understand-and-plan/scripts/task_session.py list --workspace <workspace>
   ```
2. Query the configured `issue_tracker` (`config/providers.yaml` → `project_key`) using `references/provider-operations.md` to fetch **both** lists right away:
   - **Assigned to the current user**: All non-completed tickets assigned to the signed-in user (`currentUser()` / `@Me`).
   - **Current sprint tasks**: Other non-completed tickets in the **active sprint** of `<project_key>` (showing `Unassigned` or current assignee, issue type, priority, status, and title). *(For GitHub Issues where sprints are not used, list open current-milestone or recent open issues.)*
3. Present one clear, numbered selection menu upfront:
   - **Section 1 — Assigned to You** *(annotating any ticket that already has saved local state in `.adf/context/`, e.g. `[Resume: IN_DEVELOPMENT]` or `[WAITING_FOR_INFO]`)*
   - **Section 2 — Other Current Sprint Tasks** *(clearly showing `Unassigned` vs. current assignee)*
   - **Section 3 — Create a New User Story / Task** *(start guided creation right here)*
4. **Never auto-pick a ticket silently.** Wait for the user's choice:
   - If the user picks an existing ticket from Section 1 or Section 2: assign it to the current user if it was unassigned, and hand `<task-id>` directly into Step 1 kickoff (`In Progress` + Conventional Branch + isolated worktree).
   - If the planner MCP is disconnected/offline: still display local `.adf/context/` unfinished tasks and offer either entering a `<task-id>` directly or running `setup` to reconnect the MCP.

---

## 2. Guided New User Story / Task Creation Flow

When the user selects **Create a New User Story / Task**:

### Step A — Inspect Existing Planner Nomenclature & Template First
1. Inspect recent/current-sprint stories and tasks in `<project_key>` (`references/provider-operations.md`) to learn:
   - **Title nomenclature** (prefixes like `[Area]`, user-story phrasing, component tags, or naming style).
   - **Issue type & hierarchy** (`Story` / `User Story` / `Bug` / `Task`, parent Epic conventions, active sprint placement).
   - **Description template** (headings, User Story format, Acceptance Criteria / Definition of Done structure).
2. **Ask if unsure**: If existing tickets in the planner have inconsistent naming/templates or any nomenclature rule is unclear, **ask the user for clarification** before finalizing the draft rather than guessing.

### Step B — Think Through Scope & Definition of Done (DoD) With the User
1. Work interactively with the user to clarify **what needs to be accomplished**, target user/system outcome, boundaries/constraints, and a concrete, testable **Definition of Done (DoD) / Acceptance Criteria**.
2. Draft the story using the planner's exact nomenclature and template.

### Step C — Search Related Context & Docs → Share Links & Ask Permission
1. Search for relevant existing documentation across:
   - Each target repo's `<context_dir>/` (`repo-context.md`, repo Markdown `docs/`, ADRs in `docs/decisions/`).
   - Configured external documentation sources (`Confluence`, `Azure Wiki`).
2. **Show clickable links / file paths first**: Present every candidate document found to the user with its **clickable URL or repo file path** and a 1-line note on why it is relevant so the user can open and check the documents first.
3. **Explicit permission gate — DO NOT add without approval**:
   - Ask the user which (if any) of those documents should be added to **(a)** the new planner ticket's description and **(b)** the task's context (`.adf/context/tasks/<new-id>/context.md` / repo context references).
   - **Hard rule**: **Never** add any document link or reference to the planner description or task context unless the user explicitly tells you to include it.

### Step D — Preview, Create & Assign to User (Keep Initial Status — NOT `In Progress`)
1. Show the complete preview of the new ticket:
   - Project (`<project_key>`), Issue Type, Sprint (if applicable), Assignee (**signed-in user**), Title (matching planner nomenclature), Description + DoD (matching planner template), and **only** the user-approved document links.
2. Ask the user to confirm creating the ticket.
3. After confirmation:
   - Create the ticket in the planner (`references/provider-operations.md`) and **assign it to the user**.
   - **Do NOT transition the ticket to `In Progress`** and **do NOT create a branch or worktree yet** — leave it in the planner's initial open / `To Do` stage.
   - If the user approved related documents for the task context, record those approved references ready for `.adf/context/tasks/<new-id>/context.md`.

### Step E — Ask Whether to Start Developing the New Task Now
1. Report the newly created `<TASK-ID>` and clickable ticket link.
2. Ask the user:
   > *"Created **`<TASK-ID>`** and assigned it to you. Would you like to start working on **`<TASK-ID>`** now (which will move it to `In Progress` and create its branch and isolated worktree), or leave it in the planner for later?"*
3. **Only if the user explicitly tells you to start that task**: proceed into Step 1 kickoff (`In Progress` + branch + isolated worktree + `spec.md`). Otherwise stop cleanly.
