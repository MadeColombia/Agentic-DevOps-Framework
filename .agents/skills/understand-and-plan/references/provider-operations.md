# Provider Operations Reference (Understand & Plan)

Skills use **logical operations** so the workflow stays identical regardless of the team's tools in `config/providers.yaml`.

## Issue Tracker Operations

| Logical Operation | Jira (`jira`) | Azure Boards (`azure-boards`) | GitHub Issues (`github-issues`) |
|---|---|---|---|
| **Fetch task, owner & comments** | Atlassian MCP: read issue by key (`project_key`), reporter/creator/assignee, parent/epic, description, comments, `updated` timestamp | Azure DevOps MCP / `az boards work-item show --id <id>` (read `System.CreatedBy` / `System.AssignedTo`, parent relation, discussion comments) | GitHub MCP / `gh issue view <num> --json title,body,author,assignees,comments,labels,updatedAt` |
| **Fetch linked issues** | Read `issuelinks` and fetch linked keys | Read work-item relations (`System.LinkTypes.*`) | Parse cross-references / linked issues from body & timeline |
| **Transition to `in_progress`** | Transition Jira issue to `issue_tracker.statuses.in_progress` when starting, resuming from blocked, or addressing PR feedback | Update work item state to `issue_tracker.statuses.in_progress` | Apply label / project status matching `issue_tracker.statuses.in_progress` (and remove `on_hold` label if present) |
| **Post missing-info comment & tag owner/PM** | Atlassian MCP: add comment mentioning the task owner/reporter/PM (Atlassian account mention / `@name`) with numbered questions | Azure DevOps MCP / `az boards work-item update`: add discussion comment mentioning `@<owner>` with numbered questions | GitHub MCP / `gh issue comment <num>`: post comment tagging `@<username>` with numbered questions |
| **Transition to `on_hold` (`Blocked` / `Waiting`)** | Transition Jira issue to `issue_tracker.statuses.on_hold` (e.g. `Blocked` / `Waiting` / `On Hold`) and assign to PM/PO if appropriate | Update work item state to `issue_tracker.statuses.on_hold` (e.g. `Blocked` / `Waiting`) | Apply label matching `issue_tracker.statuses.on_hold` (e.g. `blocked` / `waiting-for-info`) |

## Documentation Operations

`docs.sources` is a list of `{type, space_key}` mappings. Search every selected, authorized source using that source's `space_key`, and record each source separately. An empty or absent list falls back to the legacy `docs.type` and `docs.space_key`; `type: none` means no documentation source. Do not mix populated legacy and list forms. If a selected source is unavailable or access is not authorized, report it and follow the readiness process rather than silently treating it as searched.

| Logical Operation | Confluence (`confluence`) | Azure Wiki (`azure-wiki`) | Repo Docs (`repo-docs`) |
|---|---|---|---|
| **Search project docs** | Atlassian MCP: search pages in the selected source's `space_key` matching epic/domain keywords | Azure DevOps MCP / `az devops wiki page` search in the selected source's `space_key` | Search Markdown/ADR files under the selected source's `space_key` (legacy default `docs/`) |
| **Read page & timestamp** | Fetch page body + last modified date for `context.md` Sources table | Fetch wiki page + revision info | Read file + `git log -1 --format=%cI -- <path>` |
