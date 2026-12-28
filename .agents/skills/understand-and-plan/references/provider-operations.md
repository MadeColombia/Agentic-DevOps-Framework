# Provider Operations Reference (Understand & Plan)

Skills use **logical operations** so the workflow stays identical regardless of the team's tools in `config/providers.yaml`.

## Issue Tracker Operations

| Logical Operation | Jira (`jira`) | Azure Boards (`azure-boards`) | GitHub Issues (`github-issues`) |
|---|---|---|---|
| **List user's assigned tasks** | Atlassian MCP (`searchJiraIssuesUsingJql`): `project = <project_key> AND assignee = currentUser() AND statusCategory != Done ORDER BY priority DESC, updated DESC` | Azure DevOps MCP / WIQL: `[System.TeamProject] = '<project_key>' AND [System.AssignedTo] = @Me AND [System.State] NOT IN ('Done','Closed','Removed')` | GitHub MCP / `gh issue list --repo <project_key> --assignee @me --state open` |
| **List current sprint tasks** | Atlassian MCP (`searchJiraIssuesUsingJql`): `project = <project_key> AND sprint in openSprints() AND statusCategory != Done ORDER BY assignee ASC, priority DESC` | Azure DevOps MCP / WIQL: `[System.TeamProject] = '<project_key>' AND [System.IterationPath] = @CurrentIteration AND [System.State] NOT IN ('Done','Closed','Removed')` | GitHub MCP / `gh issue list --repo <project_key> --state open --limit 15` (group by open milestone if present) |
| **Inspect planner nomenclature & template** | Read 3–5 recent Stories/Tasks in `<project_key>` via Atlassian MCP to inspect title naming pattern, issue type names, Epic/Sprint fields, and description/DoD headings | Read 3–5 recent work items in `<project_key>` via Azure DevOps MCP to inspect title convention, work item type (`User Story`/`Product Backlog Item`), and description/Acceptance Criteria fields | Read recent issues and `.github/ISSUE_TEMPLATE/*` in `<project_key>` to inspect title prefixes, labels, and body/DoD sections |
| **Create & assign new story (keep initial `To Do` status)** | Atlassian MCP (`createJiraIssue`): create in `<project_key>` with matched issue type, nomenclature title, template description + DoD + **only** user-approved doc links, assigned to current user (do **not** transition to `in_progress` unless user confirms starting) | Azure DevOps MCP / `az boards work-item create`: create in `<project_key>` assigned to `@Me` with matched template, DoD, and user-approved doc links in initial `New`/`To Do` state | GitHub MCP / `gh issue create --repo <project_key> --assignee @me`: create with matched title/template, DoD, and user-approved doc links |
| **Fetch task, owner & comments** | Atlassian MCP: read issue by key (`project_key`), reporter/creator/assignee, parent/epic, description, comments, `updated` timestamp | Azure DevOps MCP / `az boards work-item show --id <id>` (read `System.CreatedBy` / `System.AssignedTo`, parent relation, discussion comments) | GitHub MCP / `gh issue view <num> --json title,body,author,assignees,comments,labels,updatedAt` |
| **Fetch linked issues** | Read `issuelinks` and fetch linked keys | Read work-item relations (`System.LinkTypes.*`) | Parse cross-references / linked issues from body & timeline |
| **Transition to `in_progress`** | Transition Jira issue to `issue_tracker.statuses.in_progress` when starting, resuming from blocked, or addressing PR feedback | Update work item state to `issue_tracker.statuses.in_progress` | Apply label / project status matching `issue_tracker.statuses.in_progress` (and remove `on_hold` label if present) |
| **Post missing-info comment & tag owner/PM** | Atlassian MCP: add comment mentioning the task owner/reporter/PM (Atlassian account mention / `@name`) with numbered questions | Azure DevOps MCP / `az boards work-item update`: add discussion comment mentioning `@<owner>` with numbered questions | GitHub MCP / `gh issue comment <num>`: post comment tagging `@<username>` with numbered questions |
| **Transition to `on_hold` (`Blocked` / `Waiting`)** | Transition Jira issue to `issue_tracker.statuses.on_hold` (e.g. `Blocked` / `Waiting` / `On Hold`) and assign to PM/PO if appropriate | Update work item state to `issue_tracker.statuses.on_hold` (e.g. `Blocked` / `Waiting`) | Apply label matching `issue_tracker.statuses.on_hold` (e.g. `blocked` / `waiting-for-info`) |

## Documentation Operations

`docs.sources` is a list of `{type, space_key}` mappings (`[]` means no documentation source). Search every selected, authorized source using that source's `space_key`, and record each source separately. If a selected source is unavailable or access is not authorized, report it and follow the readiness process rather than silently treating it as searched.

| Logical Operation | Confluence (`confluence`) | Azure Wiki (`azure-wiki`) | Repo Docs (`repo-docs`) |
|---|---|---|---|
| **Search project docs** | Atlassian MCP: search pages in the selected source's `space_key` matching epic/domain keywords | Azure DevOps MCP / `az devops wiki page` search in the selected source's `space_key` | Search Markdown/ADR files under the selected source's `space_key` (e.g. `docs/`) |
| **Read page & timestamp** | Fetch page body + last modified date for `context.md` Sources table | Fetch wiki page + revision info | Read file + `git log -1 --format=%cI -- <path>` |
