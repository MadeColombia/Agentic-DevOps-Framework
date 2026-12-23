# Provider Delivery Reference (PRs, Review Comments & Tracker Updates)

Use the configured values in `config/providers.yaml` (`git.type` and `issue_tracker.type`) to map logical delivery steps to concrete MCP tools or CLIs.

## Git Hosting Operations

| Logical Operation | GitHub (`github`) | Azure DevOps (`azure-devops`) |
|---|---|---|
| **Create PR** | GitHub MCP (`create_pull_request`) or `gh pr create --base <base> --head <branch> --title ... --body ...` (add `--draft` if `pr_draft_default: true`) | Azure DevOps MCP or `az repos pr create --source-branch <branch> --target-branch <base> --title ... --description ...` (add `--draft` if `pr_draft_default: true`) |
| **Post PR comment (e.g. >6-month spec cleanup notice)** | GitHub MCP (add issue/PR comment) or `gh pr comment <num> --body ...` | Azure DevOps MCP (create PR thread) or `az repos pr update` / PR threads API |
| **Fetch PR review comments** | GitHub MCP (get PR review comments / threads) or `gh pr view <num> --comments` + `gh api repos/{owner}/{repo}/pulls/<num>/comments` | Azure DevOps MCP (list PR threads) or `az repos pr show --id <id>` / REST threads API |
| **Push follow-up commits** | `git push origin <branch>` (never `--force` on shared branches, never default branch) | `git push origin <branch>` |

## Issue Tracker Delivery Operations

| Logical Operation | Jira (`jira`) | Azure Boards (`azure-boards`) | GitHub Issues (`github-issues`) |
|---|---|---|---|
| **Post delivery update** | Atlassian MCP: add comment rendered from `templates/tracker-update.md` | Azure DevOps MCP / `az boards work-item update` add comment | GitHub MCP / `gh issue comment <num>` |
| **Transition to `ready_for_review`** | Transition Jira issue to `issue_tracker.statuses.ready_for_review` | Update work item state to `issue_tracker.statuses.ready_for_review` | Add label matching `issue_tracker.statuses.ready_for_review` and link PR (`Closes #<num>` or reference) |
