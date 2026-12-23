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

## Adaptive Spec Upload & 6-Month Retention Cleanup (`.adf/context/` → `<repo>/<specs_dir>/`)

When `specs.promote_on_deliver: true` in `config/execution.yaml`:
1. **Adaptive folder selection**: If the product repo already has a docs folder (`docs/`, `documentation/`, or `repos.yaml` `context_dir`), reuse it (`<docs>/repo-context.md` + `<docs>/specs/<task-id>.md`, reusing `specs/` if already present). Only create `<repo>/context/` + `<repo>/context/specs/` when the repo has no existing docs folder.
2. **Publish completed spec (`scripts/prune_specs.py`)**: Publish `.adf/context/tasks/<task-id>/spec.md` into `<worktree>/<specs_dir>/<task-id>.md` with `task_stage: COMPLETED` and `completed_at` (stripping local machine paths and temporary gate/blocking notes).
3. **6-month retention cleanup (`specs.retention_days`, default `180`)**: Delete any `COMPLETED` specs in `<worktree>/<specs_dir>/` older than `retention_days` via `git rm`. Do **not** save any archive file in the repo — instead, post the generated summary as a comment on the Pull Request once opened.
