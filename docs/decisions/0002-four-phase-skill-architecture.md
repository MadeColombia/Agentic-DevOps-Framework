# 0002: Four-Phase Skill Architecture with Internal Gates

- **Date**: 2026-12-02
- **Status**: Accepted

## Context
The initial scaffold defined five skills (`tasks-knowledge`, `project-planning`, `development-quality`, `delivery-documentation`, `orchestration`) that did not align with the four main blocks of the framework workflow (`Setup`, `Understand and Plan`, `Develop and Validate`, `Deliver`). `Setup` had no skill at all, while `Understand and Plan` was split across two skills.

At the same time, putting an entire phase into one long unstructured prompt risks agents rushing past critical stop points (such as putting incomplete tickets `ON HOLD` or self-grading acceptance criteria).

## Decision
1. **Align main skills 1-to-1 with the four workflow blocks**, plus an optional coordinator:
   - `setup`
   - `understand-and-plan`
   - `develop-and-validate`
   - `deliver`
   - `orchestration` *(optional, for chaining phases 2–4 and multi-repo coordination)*
2. **Modularize inside each skill folder**: keep `SKILL.md` concise and place heavy checklists, templates, provider references, and deterministic scripts in `templates/`, `references/`, and `scripts/` subdirectories.
3. **Enforce hard internal gates**:
   - `understand-and-plan`: readiness check must pass before writing `spec.md`; otherwise route to `ON HOLD` in the issue tracker; stop at **Approval Gate 1** before code edits.
   - `develop-and-validate`: enforce retry limits on the fix loop and deterministic validation against `config/evidence.yaml`.
   - `deliver`: run the 9-point documentation review (and optional `docs/specs/` promotion) **before** showing the PR preview for **Approval Gate 2**, then open the PR, update the tracker, and support re-entry into `develop-and-validate` on PR review feedback.
4. **Keep skills provider-neutral**: skills describe logical operations (fetch issue, post comment, transition status, create PR, read PR comments) mapped to the user's configured tools via `config/providers.yaml` and provider reference guides.

## Consequences
- Developers have four clear, memorable phase skills matching the visual workflow diagrams.
- Each `SKILL.md` stays short while templates, checklists, and scripts enforce consistency and stop-gates.
- The `WAYU.drawio` Deliver diagram will need a small update so documentation review and Approval Gate 2 appear before PR creation, alongside the PR feedback loop.
