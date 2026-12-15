"""Exercise security-sensitive framework YAML loading."""

import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from yaml_config import load_mapping


class YamlConfigTests(unittest.TestCase):
    """Ensure policy files are interpreted safely and unambiguously."""

    def test_existing_framework_configurations(self):
        """Load the four existing framework configuration files."""
        config = Path(__file__).resolve().parent.parent / "config"
        for name in ("execution.yaml", "evidence.yaml", "providers.yaml", "repos.yaml"):
            with self.subTest(name=name):
                self.assertIsInstance(load_mapping(config / name), dict)

    def test_reads_policy_and_crlf_frontmatter(self):
        """Read ordinary config and task metadata without altering values."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "policy.yaml"
            path.write_text("approvals:\n  plan_before_code: true\n", encoding="utf-8")
            self.assertIs(load_mapping(path)["approvals"]["plan_before_code"], True)
            path.write_bytes(b"---\r\nreadiness: READY\r\n---\r\n# Context\r\n")
            self.assertEqual(load_mapping(path, frontmatter=True)["readiness"], "READY")

    def test_rejects_duplicate_policy_and_unsafe_tags(self):
        """Do not accept ambiguous policy or arbitrary object construction."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "policy.yaml"
            for content in (
                "approvals:\n  plan_before_code: true\n  plan_before_code: false\n",
                "value: !!python/object/apply:os.system ['echo unsafe']\n",
            ):
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaises(yaml.YAMLError):
                        load_mapping(path)

    def test_rejects_missing_frontmatter_and_non_mapping(self):
        """Malformed task metadata must not become an approved state."""
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "context.md"
            for content in ("readiness: READY\n", "---\nreadiness: READY\n"):
                with self.subTest(content=content):
                    path.write_text(content, encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_mapping(path, frontmatter=True)
            path.write_text("- item\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_mapping(path)


if __name__ == "__main__":
    unittest.main()
