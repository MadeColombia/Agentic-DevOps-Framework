"""Validate framework configuration, template contracts, and skill discovery."""

import re
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from yaml_config import load_mapping


class SchemaAndTemplateTests(unittest.TestCase):
    """Check configuration and handoff contracts without requiring Ruby."""

    def test_evidence_configuration(self):
        """Require nonempty evidence names, visual capture rules, and an optional evidence list."""
        evidence = load_mapping(ROOT / "config" / "evidence.yaml")
        self.assertIsInstance(evidence.get("required"), list)
        self.assertTrue(evidence["required"])
        self.assertTrue(all(isinstance(value, str) and value for value in evidence["required"]))
        self.assertIsInstance(evidence.get("optional"), list)
        self.assertIsInstance(evidence.get("visual"), dict)
        self.assertIs(evidence["visual"].get("enforce_when_visual_change"), True)
        self.assertIn(".png", evidence["visual"].get("image_extensions", []))
        self.assertIn(".mp4", evidence["visual"].get("motion_extensions", []))

    def test_provider_configuration(self):
        """Validate provider keys without imposing a team-wide runtime."""
        providers = load_mapping(ROOT / "config" / "providers.yaml")
        self.assertNotIn("runtime", providers)
        tracker = providers["issue_tracker"]
        self.assertIsInstance(tracker, dict)
        self.assertTrue({"type", "project_key", "statuses"} <= tracker.keys())
        self.assertIsInstance(tracker["statuses"], dict)
        for key in ("on_hold", "in_progress", "ready_for_review"):
            self.assertIsInstance(tracker["statuses"].get(key), str)
        docs = providers["docs"]
        self.assertIsInstance(docs, dict)
        self.assertEqual(set(docs.keys()), {"sources"})
        self.assertIsInstance(docs["sources"], list)
        git = providers["git"]
        self.assertIsInstance(git, dict)
        self.assertTrue({"type", "org", "pr_draft_default"} <= git.keys())
        self.assertIsInstance(git["pr_draft_default"], bool)

    def test_execution_configuration(self):
        """Validate required approval, deployment, and execution policies."""
        execution = load_mapping(ROOT / "config" / "execution.yaml")
        self.assertIs(execution["approvals"]["plan_before_code"], True)
        self.assertIs(execution["approvals"]["before_pr"], True)
        self.assertIs(execution["deploy"]["automatic"], False)
        for key in ("protect_default_branch", "use_worktrees"):
            self.assertIsInstance(execution["git"][key], bool)
        attempts = execution["fix_loop"]["max_attempts"]
        self.assertIs(type(attempts), int)
        self.assertGreater(attempts, 0)
        self.assertIsInstance(execution["specs"]["post_pr_comment"], bool)
        self.assertEqual(execution["specs"]["local_retention_days"], 180)
        self.assertEqual(execution["context"]["directory"], ".adf/context")

    def test_repository_configuration(self):
        """Validate supported layouts and registered repository entries."""
        config = load_mapping(ROOT / "config" / "repos.yaml")
        self.assertIn(config["layout"], ("", "inside", "alongside", "single-repo", "custom"))
        self.assertIsInstance(config["repos"], list)
        for entry in config["repos"]:
            self.assertIsInstance(entry, dict)
            for key in ("name", "path", "default_branch"):
                self.assertIsInstance(entry.get(key), str)

    def test_configuration_contains_no_known_secrets(self):
        """Reject known literal token formats without echoing their contents."""
        patterns = tuple(
            re.compile(value)
            for value in (
                r"ghp_[A-Za-z0-9]+", r"github_pat_[A-Za-z0-9_]+",
                r"ATATT[A-Za-z0-9_\-=]+", r"sk-[A-Za-z0-9]{16,}",
                r"Bearer\s+[A-Za-z0-9._\-]{10,}",
            )
        )
        for path in (ROOT / "config").glob("*.yaml"):
            with self.subTest(path=path.name):
                content = path.read_text(encoding="utf-8-sig")
                self.assertFalse(any(pattern.search(content) for pattern in patterns))

    def test_handoff_templates(self):
        """Check required metadata and evidence across handoff templates."""
        base = ROOT / ".agents" / "skills"
        context = load_mapping(base / "understand-and-plan" / "templates" / "context.md", frontmatter=True)
        self.assertTrue({
            "task_id", "title", "tracker_url", "tracker_updated_at", "gathered_at",
            "repo", "base_commit_sha", "readiness",
        } <= context.keys())
        self.assertEqual(context["readiness"], "PENDING")
        spec = load_mapping(base / "understand-and-plan" / "templates" / "spec.md", frontmatter=True)
        self.assertTrue({
            "task_id", "title", "repo", "base_branch", "branch_name",
            "visual_change", "visual_change_kind",
            "approval_gate_1", "approved_by", "approved_at",
        } <= spec.keys())
        self.assertEqual(spec["approval_gate_1"], "PENDING")
        self.assertIs(spec["visual_change"], False)
        progress = load_mapping(base / "develop-and-validate" / "templates" / "progress.md", frontmatter=True)
        self.assertTrue({
            "task_id", "repo", "branch", "worktree_path", "current_phase", "fix_attempts",
            "user_testing_required", "user_testing_status",
            "visual_change", "visual_change_kind", "visual_evidence",
            "approval_gate_1", "approval_gate_2",
            "pr_url", "head_commit_sha", "evidence",
        } <= progress.keys())
        self.assertIs(progress["visual_change"], False)
        self.assertIsInstance(progress["visual_evidence"], dict)
        self.assertEqual(progress["approval_gate_1"], "PENDING")
        self.assertEqual(progress["approval_gate_2"], "PENDING")
        evidence = load_mapping(ROOT / "config" / "evidence.yaml")
        self.assertIsInstance(progress["evidence"], dict)
        self.assertTrue(set(evidence["required"]) <= progress["evidence"].keys())
        for name in ("pr-description.md", "tracker-update.md"):
            path = base / "deliver" / "templates" / name
            self.assertTrue(path.is_file() and path.read_text(encoding="utf-8").strip())

    def test_skill_frontmatter(self):
        """Require named skills with nonempty descriptions."""
        for skill in (
            "setup",
            "understand-and-plan",
            "develop-and-validate",
            "deliver",
            "orchestration",
            "dashboard",
        ):
            with self.subTest(skill=skill):
                path = ROOT / ".agents" / "skills" / skill / "SKILL.md"
                frontmatter = load_mapping(path, frontmatter=True)
                self.assertEqual(frontmatter.get("name"), skill)
                self.assertIsInstance(frontmatter.get("description"), str)
                self.assertTrue(frontmatter["description"].strip())

    def test_setup_skill_requires_confirmation_and_safe_recommendation(self):
        """Pin the setup procedure's consent, layout, Python and hook safeguards."""
        text = " ".join((ROOT / ".agents" / "skills" / "setup" / "SKILL.md").read_text(encoding="utf-8").split())
        required = (
            "recommend a target folder based on what you see",
            "scripts/select_folder.py",
            "scripts/setup_state.py",
            "scripts/uninstall_workspace.py",
            "Continue setup",
            "Start all over",
            "Make changes",
            "Delete the framework",
            "--keep-runtimes",
            "contains **zero Git repositories**, **do not ask the hooks question**",
            "Do not create a missing target",
            "Always offer **Inside**, **Alongside**, **Single repo**, and **Custom**",
            "Do not enumerate unopened siblings",
            "Never register discovered repos or grant access based on a recommendation",
            "If the target changes, discard prior observations",
            "If it conflicts, explain the conflict and do not recommend a migration",
            "An empty target or missing evidence does not establish a custom layout",
            "stop without making further changes",
            "never infer targets from the layout",
            "obtain separate explicit confirmation before installing it",
            "report the blocker and stop",
            "Never install Python silently",
            "if declined, stop without changing the workspace",
            "Before running a command or other action, briefly say what it will do and why",
            "recommend the active client only when reliably known",
            "never register a candidate automatically, inspect unopened siblings, or grant access without explicit confirmation",
            "no external service is contacted until the developer confirms the selected services are permitted",
        )
        for phrase in required:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, text)

    def test_setup_skill_mcp_commands_pass_required_providers(self):
        """Keep every documented MCP render command runnable with its required flag."""
        text = (ROOT / ".agents" / "skills" / "setup" / "SKILL.md").read_text(encoding="utf-8")
        for runtime in ("claude-code", "github-copilot"):
            with self.subTest(runtime=runtime):
                self.assertIn(f"--runtime {runtime} --providers <list> --output", text)

    def test_setup_skill_enforces_strict_q1_to_q15_order_and_zero_credential_rules(self):
        """Verify Q1..Q16 appear in strict ascending order alongside single-MCP-signin and README guides."""
        skill_text = (ROOT / ".agents" / "skills" / "setup" / "SKILL.md").read_text(encoding="utf-8")
        positions = []
        for number in range(1, 17):
            heading = f"### `Q{number}` —"
            pos = skill_text.find(heading)
            self.assertNotEqual(pos, -1, f"missing {heading} in setup/SKILL.md")
            positions.append(pos)
        self.assertEqual(positions, sorted(positions), "Q1..Q16 headings are out of order")

        for rule in (
            "Zero credentials in chat or files",
            "Sign into and verify **all** selected MCP servers together in `Q12`",
            "do **not** offer bundled stack presets upfront",
            "add extra documentation sources",
            "do **not** bundle documentation space selection into `Q13`",
            "pending_mcps",
            "https://conventionalbranch.org/",
            "do not ask about branch names or `branch_pattern`",
        ):
            with self.subTest(rule=rule):
                self.assertIn(rule, skill_text)

        readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
        for section in ("### MCP Sign-In Guide", "### How to Find Your Project & Space Keys", "Never share credentials with the AI"):
            with self.subTest(section=section):
                self.assertIn(section, readme_text)

    def test_multiple_documentation_sources_are_used_and_failures_reported(self):
        """Require planning to cover every selected source without hiding failures."""
        base = ROOT / ".agents" / "skills" / "understand-and-plan"
        skill = (base / "SKILL.md").read_text(encoding="utf-8")
        reference = (base / "references" / "provider-operations.md").read_text(encoding="utf-8")
        self.assertIn("Search every selected, authorized", skill)
        self.assertIn("never claim it was searched or silently omit it", skill)
        self.assertIn("using that source's `space_key`", reference)

    def test_deliver_requires_user_approval_for_doc_updates_and_post_deliver_reconciliation(self):
        """Pin user-approved selective doc updates and post-deliver erase/re-update rules."""
        deliver_dir = ROOT / ".agents" / "skills" / "deliver"
        skill = (deliver_dir / "SKILL.md").read_text(encoding="utf-8")
        checklist = (deliver_dir / "references" / "doc-impact-checklist.md").read_text(encoding="utf-8")
        provider_delivery = (deliver_dir / "references" / "provider-delivery.md").read_text(encoding="utf-8")
        progress_tpl = (
            ROOT / ".agents" / "skills" / "develop-and-validate" / "templates" / "progress.md"
        ).read_text(encoding="utf-8")

        for phrase in (
            "Specs never upload into the repository",
            "render_pr_spec_comment.py",
            "Every documentation change requires explicit user approval",
            "Not all tasks require doc updates",
            "Ask the user if they want to update the doc(s) so they stay up to date",
            "Approved Documentation Updates",
            "Erase / Revert",
            "Re-Update",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, skill)
        self.assertIn("Materiality & User-Approval Rules for All Document Changes", checklist)
        self.assertIn("User-Approved Documentation Updates & Post-Deliver Rollback / Re-Update", provider_delivery)
        self.assertIn("## Approved Documentation Updates", progress_tpl)

    def test_ticket_picker_and_guided_story_creation_rules(self):
        """Verify upfront assigned + current-sprint picker and user-approved story creation rules."""
        plan_dir = ROOT / ".agents" / "skills" / "understand-and-plan"
        orch_skill = (ROOT / ".agents" / "skills" / "orchestration" / "SKILL.md").read_text(encoding="utf-8")
        plan_skill = (plan_dir / "SKILL.md").read_text(encoding="utf-8")
        picker_ref = (plan_dir / "references" / "ticket-picker-and-story-creation.md").read_text(encoding="utf-8")
        provider_ops = (plan_dir / "references" / "provider-operations.md").read_text(encoding="utf-8")

        for text in (orch_skill, plan_skill):
            self.assertIn("Tasks Assigned to You", text)
            self.assertIn("Current Sprint Tasks", text)
            self.assertIn("Create a New User Story", text)
            self.assertIn("do NOT move", text)

        for phrase in (
            "ask the user for clarification",
            "Definition of Done (DoD)",
            "clickable URL or repo file path",
            "Never** add any document link or reference to the planner description or task context unless the user explicitly tells you to include it",
            "assign it to the user",
            "Do NOT transition the ticket to `In Progress`",
            "Would you like to start working on",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, picker_ref)

        for op in (
            "List user's assigned tasks",
            "List current sprint tasks",
            "Inspect planner nomenclature & template",
            "Create & assign new story",
        ):
            with self.subTest(operation=op):
                self.assertIn(op, provider_ops)

if __name__ == "__main__":
    unittest.main()
