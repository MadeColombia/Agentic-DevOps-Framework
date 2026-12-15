"""Strict YAML loading for framework policy and task metadata."""

from pathlib import Path

import yaml
from yaml.constructor import ConstructorError
from yaml.nodes import MappingNode


class UniqueSafeLoader(yaml.SafeLoader):
    """Reject duplicate keys instead of silently choosing a policy value."""

    def construct_mapping(self, node: MappingNode, deep: bool = False) -> dict:
        """Construct a mapping only when each key is unique."""
        self.flatten_mapping(node)
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                exists = key in mapping
            except TypeError as exc:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    "found an unhashable key",
                    key_node.start_mark,
                ) from exc
            if exists:
                raise ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"duplicate key: {key!r}",
                    key_node.start_mark,
                )
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def load_mapping(path: Path, *, frontmatter: bool = False) -> dict:
    """Load a YAML mapping, rejecting unsafe tags and ambiguous keys."""
    text = path.read_text(encoding="utf-8-sig")
    if frontmatter:
        lines = text.splitlines()
        if not lines or lines[0].strip() != "---":
            raise ValueError(f"{path}: missing YAML frontmatter")
        try:
            end = lines.index("---", 1)
        except ValueError as exc:
            raise ValueError(f"{path}: missing YAML frontmatter closing delimiter") from exc
        text = "\n".join(lines[1:end])
    data = yaml.load(text, Loader=UniqueSafeLoader)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a YAML mapping")
    return data
