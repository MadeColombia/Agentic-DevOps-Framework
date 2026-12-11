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

## Spec Promotion (`context/` → `docs/specs/`)

When `specs.promote_on_deliver: true` in `config/execution.yaml`:
1. Copy `context/tasks/<task-id>/spec.md` to `<specs.directory>/<task-id>-<slug>.md`.
2. Ensure no local secrets, temporary paths, or `PENDING` gate warnings remain in the promoted spec.
3. Commit the promoted spec alongside the task changes so reviewers see the approved design right inside the PR, and link it in the issue tracker update.
