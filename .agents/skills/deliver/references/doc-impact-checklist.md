# 9-Point Documentation Impact Checklist & Spec Promotion

Run this review during Step 2 of `deliver` **before** Approval Gate 2 and PR creation.

## The 9 Impact Areas

Review `git diff <base-branch>...HEAD` against each category:

| # | Area | Check | Typical Docs to Update |
|---|---|---|---|
| 1 | **Architecture** | New components, services, data flows, or boundaries introduced? | Architecture docs, diagrams, ADRs (`docs/decisions/`) |
| 2 | **User behavior** | Changed UI flows, CLI flags, error messages, or visible defaults? | User guide, `README.md`, release notes |
| 3 | **APIs** | Added, modified, or deprecated endpoints, schemas, events, or public interfaces? | OpenAPI/GraphQL specs, API docs, SDK references |
| 4 | **Configuration** | New env vars, YAML keys, feature flags, or changed defaults? | `.env.example`, config docs, `README.md` |
| 5 | **Business rules** | Changed domain logic, calculations, validations, or state transitions? | Domain/functional docs, Confluence/Wiki spec pages |
| 6 | **Security behavior** | Changed auth, RBAC, secrets handling, rate limits, or data privacy? | Security docs, threat model, compliance notes |
| 7 | **Deployment process** | New migrations, build steps, infra resources, or rollout order? | Deployment runbook, CI/CD docs |
| 8 | **Developer instructions** | Changed local setup, test commands, scripts, or conventions? | `README.md`, `CONTRIBUTING.md`, `AGENTS.md` |
| 9 | **Operational procedures** | New logs, metrics, alerts, dashboards, or troubleshooting steps? | Ops runbooks, on-call playbooks |

## Materiality & User-Approval Rules for All Document Changes

1. **Not every task updates docs**: Skip doc and `repo-context.md` edits on routine fixes or internal changes that do not make existing documentation inaccurate or omit important new system behavior.
2. **Ask before touching any doc**: Whenever a change is important or would leave `repo-context.md`, repo Markdown docs, Confluence, or Azure Wiki out of date, show the user which doc(s) are affected and the proposed update, and **get explicit user approval** before editing.
3. **Record baselines for post-`deliver` reconciliation**: Log every approved doc update (including its pre-edit Git commit SHA or Confluence/Wiki page version) in `progress.md` (`## Approved Documentation Updates`).
4. **Changes past the `deliver` phase (Erase or Re-Update)**: If follow-up PR feedback or scope changes alter or remove something already documented, review `## Approved Documentation Updates`, propose either **erasing/reverting** the earlier doc edits or **applying another update**, and **obtain explicit user approval** before executing it.

## Local-Only Specs (`.adf/context/`) & Full Spec PR Comment

1. **Specs are never uploaded as files into the product repository**: Keep `.adf/context/tasks/<task-id>/spec.md` strictly local (gitignored). Do not create or commit a `specs/` folder inside the product repo.
2. **Post full spec, findings & things to keep in mind on the PR (`scripts/render_pr_spec_comment.py`)**: Render the sanitized spec, autonomous fix-loop findings, approved assumptions, known limitations, and reviewer notes, preview it at Approval Gate 2, and post it as a comment directly on the Pull Request once opened.
3. **Local retention cleanup (`specs.local_retention_days`, default `180`)**: Clean up completed local `.adf/context/tasks/<old-id>/` folders older than `local_retention_days` on disk so `.adf/context/` stays tidy.
