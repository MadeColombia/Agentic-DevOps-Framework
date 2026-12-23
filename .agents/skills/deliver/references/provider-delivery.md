# Provider Delivery Reference (PRs, Review Comments & Tracker Updates)

Use the configured values in `config/providers.yaml` (`git.type` and `issue_tracker.type`) to map logical delivery steps to concrete MCP tools or CLIs.

## Git Hosting Operations

| Logical Operation | GitHub (`github`) | Azure DevOps (`azure-devops`) |
|---|---|---|
| **Create PR** | GitHub MCP (`create_pull_request`) or `gh pr create --base <base> --head <branch> --title ... --body ...` (add `--draft` if `pr_draft_default: true`) | Azure DevOps MCP or `az repos pr create --source-branch <branch> --target-branch <base> --title ... --description ...` (add `--draft` if `pr_draft_default: true`) |
| **Post PR comment (full spec, findings & things to keep in mind)** | GitHub MCP (add issue/PR comment) or `gh pr comment <num> --body ...` using output of `scripts/render_pr_spec_comment.py` | Azure DevOps MCP (create PR thread) or `az repos pr update` / PR threads API using output of `scripts/render_pr_spec_comment.py` |
| **Fetch PR review comments** | GitHub MCP (get PR review comments / threads) or `gh pr view <num> --comments` + `gh api repos/{owner}/{repo}/pulls/<num>/comments` | Azure DevOps MCP (list PR threads) or `az repos pr show --id <id>` / REST threads API |
| **Push follow-up commits** | `git push origin <branch>` (never `--force` on shared branches, never default branch) | `git push origin <branch>` |

## Issue Tracker Delivery Operations

| Logical Operation | Jira (`jira`) | Azure Boards (`azure-boards`) | GitHub Issues (`github-issues`) |
|---|---|---|---|
| **Post delivery update** | Atlassian MCP: add comment rendered from `templates/tracker-update.md` | Azure DevOps MCP / `az boards work-item update` add comment | GitHub MCP / `gh issue comment <num>` |
| **Transition to `ready_for_review`** | Transition Jira issue to `issue_tracker.statuses.ready_for_review` | Update work item state to `issue_tracker.statuses.ready_for_review` | Add label matching `issue_tracker.statuses.ready_for_review` and link PR (`Closes #<num>` or reference) |

## User-Approved Documentation Updates & Post-Deliver Rollback / Re-Update

All operations below require **explicit user approval** before writing or reverting:

| Logical Operation | Repo Docs & `repo-context.md` | Confluence (`confluence`) | Azure Wiki (`azure-wiki`) |
|---|---|---|---|
| **Record baseline before edit** | Record `<base-commit-sha>` and file path in `progress.md` (`## Approved Documentation Updates`) | Read current Confluence page `id` + `version.number` via Atlassian MCP and record in `progress.md` | Read current Wiki page `path` + `eTag`/version via Azure DevOps MCP / CLI and record in `progress.md` |
| **Apply user-approved update** | Edit Markdown file inside the task's isolated worktree and commit onto task branch | Update Confluence page via Atlassian MCP only after user approves the exact draft | Update Azure Wiki page via Azure DevOps MCP / `az devops wiki page update` only after user approves |
| **Erase / revert after post-`deliver` change** | After user approval, restore file or section from recorded baseline commit (`git checkout <baseline-sha> -- <path>` or surgical revert) and commit | After user approval, restore prior Confluence page version/content recorded in `progress.md` via Atlassian MCP | After user approval, restore prior Wiki page content/version via Azure DevOps MCP / CLI |
| **Re-update after post-`deliver` change** | After user approval, update Markdown file in worktree to match the new implementation and commit | After user approval, publish revised Confluence draft and record new `version.number` in `progress.md` | After user approval, publish revised Wiki draft and record new `eTag`/version in `progress.md` |
