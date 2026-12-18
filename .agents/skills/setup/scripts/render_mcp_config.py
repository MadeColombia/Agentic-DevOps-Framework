"""Render secret-free MCP configuration without overwriting existing files."""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Optional

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "scripts"))
from yaml_config import load_mapping


ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
ENV_PLACEHOLDER = re.compile(r"\$\{([A-Z0-9_]+)\}")
ORG_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")


def env_name(value: object) -> str:
    """Validate an environment variable name before rendering a reference."""
    if not isinstance(value, str) or not ENV_NAME.fullmatch(value):
        raise ValueError("provider environment variable name is invalid")
    return value


def valid_azure_org(value: Optional[str]) -> Optional[str]:
    """Validate an optional Azure DevOps organization slug."""
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned or not ORG_SLUG.fullmatch(cleaned):
        raise ValueError("invalid Azure DevOps organization name")
    return cleaned


def required_string(mapping: dict, key: str) -> str:
    """Require a nonempty string from a provider definition."""
    value = mapping.get(key)
    if not isinstance(value, str) or not value:
        raise ValueError(f"provider {key} must be a nonempty string")
    return value


def resolve_auth(provider: dict, runtime: str) -> dict:
    """Resolve provider auth metadata with any runtime-specific override."""
    raw_auth = provider.get("auth", {})
    if not isinstance(raw_auth, dict):
        raise ValueError("provider auth must be a mapping")
    runtime_overrides = raw_auth.get("runtimes", {})
    if runtime_overrides is not None and not isinstance(runtime_overrides, dict):
        raise ValueError("provider auth.runtimes must be a mapping")
    override = (runtime_overrides or {}).get(runtime, {})
    if not isinstance(override, dict):
        raise ValueError(f"provider auth override for {runtime} must be a mapping")
    return {**raw_auth, **override}


def render_provider(provider: object, runtime: str, azure_org: Optional[str] = None) -> dict:
    """Build one server entry with browser-first defaults and zero literal tokens."""
    if not isinstance(provider, dict):
        raise ValueError("provider definition must be a mapping")
    transport = required_string(provider, "transport")
    auth = resolve_auth(provider, runtime)
    entry = {"type": transport}
    if transport == "http":
        entry["url"] = required_string(provider, "url")
        auth_type = auth.get("type")
        if auth_type == "env_bearer":
            variable = env_name(auth.get("env_var"))
            expression = f"${{env:{variable}}}" if runtime == "github-copilot" else f"${{{variable}}}"
            entry["headers"] = {"Authorization": f"Bearer {expression}"}
        elif auth_type not in (None, "oauth"):
            raise ValueError("unsupported HTTP provider authentication")
    elif transport == "stdio":
        entry["command"] = required_string(provider, "command")
        arguments = provider.get("args", [])
        if not isinstance(arguments, list) or not all(isinstance(item, str) for item in arguments):
            raise ValueError("provider args must be a list of strings")
        if azure_org:
            arguments = [azure_org if item == "${AZURE_DEVOPS_ORG}" else item for item in arguments]
        if runtime == "github-copilot":
            arguments = [ENV_PLACEHOLDER.sub(r"${env:\1}", item) for item in arguments]
        entry["args"] = arguments
        variables = auth.get("env_vars", [])
        if not isinstance(variables, list):
            raise ValueError("provider env_vars must be a list")
        names = [env_name(value) for value in variables]
        if names:
            entry["env"] = {
                name: f"${{env:{name}}}" if runtime == "github-copilot" else f"${{{name}}}"
                for name in names
            }
    else:
        raise ValueError(f"unsupported provider transport: {transport}")
    return entry


def render(catalog: dict, runtime: str, names: list, azure_org: Optional[str] = None) -> str:
    """Render selected providers in the chosen client's configuration format."""
    providers = catalog.get("providers")
    if not isinstance(providers, dict) or not all(isinstance(key, str) for key in providers):
        raise ValueError("catalog providers must be a mapping with string names")
    unknown = [name for name in names if name not in providers]
    if unknown:
        raise ValueError(f"unknown provider(s): {', '.join(unknown)}")
    entries = {name: render_provider(providers[name], runtime, azure_org=azure_org) for name in names}
    key = "mcpServers" if runtime == "claude-code" else "servers"
    return json.dumps({key: entries}, indent=2, ensure_ascii=False) + "\n"


def write_output(path: Path, content: str) -> str:
    """Create a configuration file or preserve an identical existing file."""
    if path.is_symlink():
        raise ValueError(f"refusing linked output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8", newline="\n") as output:
            output.write(content)
    except FileExistsError:
        if not path.is_file() or path.read_text(encoding="utf-8") != content:
            raise ValueError(f"output already exists and differs; resolve manually: {path}") from None
        return "Preserved identical"
    return "Generated"


def main() -> int:
    """Validate the request and render its configuration or explicit error."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", required=True, choices=("claude-code", "github-copilot"))
    parser.add_argument("--providers", required=True)
    parser.add_argument("--azure-org", help="optional Azure DevOps organization slug")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    names = list(dict.fromkeys(name.strip() for name in args.providers.split(",") if name.strip()))
    if not names:
        print("ERROR: at least one provider is required", file=sys.stderr)
        return 2
    catalog = Path(os.environ.get("ADF_MCP_CATALOG", Path(__file__).resolve().parent.parent / "references" / "mcp-catalog.yaml"))
    try:
        azure_org = valid_azure_org(args.azure_org)
        content = render(load_mapping(catalog), args.runtime, names, azure_org=azure_org)
        if args.output:
            action = write_output(args.output, content)
            print(f"{action} {args.runtime} MCP config at {args.output}")
        else:
            sys.stdout.write(content)
    except (OSError, UnicodeError, yaml.YAMLError, ValueError) as exc:
        message = "invalid or ambiguous catalog YAML" if isinstance(exc, yaml.YAMLError) else str(exc)
        print(f"ERROR: {message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
