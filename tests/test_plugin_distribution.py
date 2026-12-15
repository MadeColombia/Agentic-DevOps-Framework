"""Verify that each marketplace points to the same portable setup skill."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent


class PluginDistributionTests(unittest.TestCase):
    """Check packaging without installing plugins or changing user settings."""

    def test_marketplaces_resolve_the_same_setup_skill(self):
        """Resolve the Claude and Codex catalogs to the same skill directory."""
        claude_catalog = json.loads(
            (ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8")
        )
        codex_catalog = json.loads(
            (ROOT / ".agents" / "plugins" / "marketplace.json").read_text(
                encoding="utf-8"
            )
        )
        claude_entry = claude_catalog["plugins"][0]
        codex_entry = codex_catalog["plugins"][0]
        claude_root = (ROOT / claude_entry["source"]).resolve(strict=True)
        codex_source = codex_entry["source"]
        self.assertEqual(codex_source["source"], "local")
        codex_root = (ROOT / codex_source["path"]).resolve(strict=True)
        self.assertEqual(claude_root, codex_root)
        self.assertTrue(claude_root.is_relative_to(ROOT))

        portable = json.loads((claude_root / "plugin.json").read_text(encoding="utf-8"))
        claude = json.loads(
            (claude_root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(claude_entry["name"], claude["name"])
        self.assertEqual(codex_entry["name"], portable["name"])
        self.assertEqual(claude["name"], portable["name"])
        self.assertEqual(
            portable["$schema"],
            "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
        )

        skill = claude_root / "skills" / "setup" / "SKILL.md"
        self.assertTrue(skill.is_file())
        self.assertTrue(skill.resolve(strict=True).is_relative_to(claude_root))
        self.assertIn("name: setup", skill.read_text(encoding="utf-8"))
        for name in ("setup", "understand-and-plan", "develop-and-validate", "deliver", "orchestration"):
            with self.subTest(skill=name):
                entry = claude_root / "skills" / name / "SKILL.md"
                self.assertTrue(entry.is_file())
                self.assertFalse(entry.is_symlink())
                self.assertTrue(entry.resolve(strict=True).is_relative_to(claude_root))

    def test_preview_does_not_activate_hooks_or_servers(self):
        """Ensure discovery does not configure hooks or MCP servers."""
        plugin_root = ROOT / ".agents"
        for manifest_path in (
            plugin_root / "plugin.json",
            plugin_root / ".claude-plugin" / "plugin.json",
        ):
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertNotIn("hooks", manifest)
            self.assertNotIn("mcpServers", manifest)
        for path in ("mcp.json", ".mcp.json", "hooks/hooks.json"):
            self.assertFalse((plugin_root / path).exists(), path)

    def test_plugin_includes_current_standalone_payload(self):
        """Check generated assets are current, complete, and inside the plugin."""
        check = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "build-plugin-payload.py")],
            capture_output=True, text=True, check=False,
        )
        self.assertEqual(check.returncode, 0, check.stderr)
        payload = ROOT / ".agents" / "payload"
        required = (
            "AGENTS.md", "CLAUDE.md", ".claude/settings.json", "requirements.txt",
            "config/evidence.yaml", "config/execution.yaml", "config/providers.yaml",
            "config/repos.yaml", "scripts/gate-check.sh", "scripts/gate_checks.py",
            "scripts/run-python.sh", "scripts/run-gate-python.sh", "scripts/yaml_config.py",
            "scripts/hooks/adf_hooks.py",
        )
        for name in required:
            with self.subTest(asset=name):
                self.assertTrue((payload / name).is_file())
                self.assertTrue((payload / name).resolve().is_relative_to(payload.resolve()))
        for source in (ROOT / "scripts").rglob("*"):
            if source.is_file() and "__pycache__" not in source.parts and source.name != "build-plugin-payload.py":
                with self.subTest(source=source):
                    self.assertTrue((payload / source.relative_to(ROOT)).is_file())

    def test_payload_check_rejects_source_drift(self):
        """Detect changed source assets without silently updating the bundle."""
        with tempfile.TemporaryDirectory() as temp:
            temporary_root = Path(temp)
            builder = ROOT / "scripts" / "build-plugin-payload.py"
            generator = temporary_root / "scripts" / builder.name
            generator.parent.mkdir()
            generator.write_bytes(builder.read_bytes())
            payload = ROOT / ".agents" / "payload"
            shutil.copytree(payload, temporary_root / ".agents" / "payload")
            for asset in payload.rglob("*"):
                if asset.is_file():
                    source = temporary_root / asset.relative_to(payload)
                    source.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(asset, source)
            changed = temporary_root / "AGENTS.md"
            changed.write_text("changed source", encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(generator)], capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("AGENTS.md", result.stderr)
            self.assertNotEqual(changed.read_bytes(), (temporary_root / ".agents" / "payload" / "AGENTS.md").read_bytes())


if __name__ == "__main__":
    unittest.main()
