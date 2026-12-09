# Provider Operations Reference (Understand & Plan)

Skills use **logical operations** so the workflow stays identical regardless of the team's tools in `config/providers.yaml`.

## Issue Tracker Operations

| Logical Operation | Jira (`jira`) | Azure Boards (`azure-boards`) | GitHub Issues (`github-issues`) |
|---|---|---|---|
| **Fetch task & epic** | Atlassian MCP: read issue by key (`project_key`), parent/epic field, description, comments, `updated` timestamp | Azure DevOps MCP / `az boards work-item show --id <id>` (+ parent relation) | GitHub MCP / `gh issue view <num> --json title,body,comments,labels,updatedAt` |
| **Fetch linked issues** | Read `issuelinks` and fetch linked keys | Read work-item relations (`System.LinkTypes.*`) | Parse cross-references / linked issues from body & timeline |
| **Post clarification comment** | Add comment to Jira issue | `az boards work-item update` / MCP add comment | GitHub MCP / `gh issue comment <num>` |
| **Transition to `on_hold`** | Transition issue to `issue_tracker.statuses.on_hold` | Update work item state to `issue_tracker.statuses.on_hold` | Add label matching `issue_tracker.statuses.on_hold` (e.g. `blocked`) |
| **Assign to PM / PO** | Update Jira `assignee` field | Update `System.AssignedTo` | Update issue assignee (`gh issue edit --add-assignee`) |

## Documentation Operations

| Logical Operation | Confluence (`confluence`) | Azure Wiki (`azure-wiki`) | Repo Docs (`repo-docs`) |
|---|---|---|---|
| **Search project docs** | Atlassian MCP: search pages in `docs.space_key` matching epic/domain keywords | Azure DevOps MCP / `az devops wiki page` search in `docs.space_key` | Search Markdown/ADR files under `docs.space_key` (default `docs/`) |
| **Read page & timestamp** | Fetch page body + last modified date for `context.md` Sources table | Fetch wiki page + revision info | Read file + `git log -1 --format=%cI -- <path>` |
