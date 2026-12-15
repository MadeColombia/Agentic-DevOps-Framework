#!/usr/bin/env bash
# Automated tests for repo auto-detection, MCP config rendering, and verify-setup.sh.
# Layout, hook and upgrade coverage lives in tests/test_prepare_workspace.py and tests/test_hooks.py.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

VERIFY_SH="$ROOT_DIR/.agents/skills/setup/scripts/verify-setup.sh"
DETECT_SH="$ROOT_DIR/.agents/skills/setup/scripts/detect-repo.sh"
RENDER_MCP="$ROOT_DIR/.agents/skills/setup/scripts/render-mcp-config.sh"
RUN_PYTHON="$ROOT_DIR/scripts/run-python.sh"

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

failures=0

assert_pass() {
  local label="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    echo "  PASS: $label"
  else
    echo "  FAIL (expected pass): $label"
    failures=$((failures + 1))
  fi
}

assert_fail() {
  local label="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    echo "  FAIL (expected fail): $label"
    failures=$((failures + 1))
  else
    echo "  PASS (failed as expected): $label"
  fi
}

init_sample_repo() {
  local dir="$1"
  local branch="${2:-main}"
  mkdir -p "$dir"
  git init -b "$branch" "$dir" >/dev/null 2>&1
  git -C "$dir" config user.email "test@example.com"
  git -C "$dir" config user.name "Test User"
  echo "# Sample Repo" > "$dir/README.md"
  git -C "$dir" add README.md
  git -C "$dir" commit -m "chore: init" >/dev/null 2>&1
}

echo "1. Syntax & catalog checks"
for script in \
  .agents/skills/setup/scripts/verify-setup.sh \
  .agents/skills/setup/scripts/detect-repo.sh \
  .agents/skills/setup/scripts/render-mcp-config.sh; do
  assert_pass "bash -n $script" bash -n "$script"
done

assert_pass "mcp-catalog.yaml parses with atlassian, github, azure-devops" bash "$RUN_PYTHON" -c '
from pathlib import Path
import yaml
catalog = yaml.safe_load(Path(".agents/skills/setup/references/mcp-catalog.yaml").read_text(encoding="utf-8"))
assert all(name in catalog["providers"] for name in ("atlassian", "github", "azure-devops"))
'

echo "2. Preparing a workspace through the plugin helper (layout, hooks and upgrades are covered by tests/test_prepare_workspace.py)"
PREPARE_PY="$ROOT_DIR/.agents/skills/setup/scripts/prepare_workspace.py"
CUSTOM_WS="$TMP_DIR/arbitrary/nested/custom-app"
init_sample_repo "$CUSTOM_WS" main
PREPARE_ARGS=(--workspace "$CUSTOM_WS" --layout custom --runtimes claude-code github-copilot codex)
PREVIEW_HASH="$(bash "$RUN_PYTHON" "$PREPARE_PY" "${PREPARE_ARGS[@]}" | bash "$RUN_PYTHON" -c 'import json,sys; print(json.load(sys.stdin)["preview_hash"])')"
assert_pass "prepare_workspace.py applies the approved custom-layout preview" \
  bash "$RUN_PYTHON" "$PREPARE_PY" "${PREPARE_ARGS[@]}" --apply "$PREVIEW_HASH"
assert_pass "Custom path passes verify-setup.sh" bash "$VERIFY_SH" --workspace "$CUSTOM_WS"

echo "6. Testing detect-repo.sh auto-detection"
NODE_REPO="$TMP_DIR/node-app"
init_sample_repo "$NODE_REPO" main
mkdir -p "$NODE_REPO/.github"
echo "## PR" > "$NODE_REPO/.github/pull_request_template.md"
cat > "$NODE_REPO/package.json" <<'EOF'
{
  "name": "node-app",
  "scripts": {
    "lint": "eslint .",
    "test": "vitest run",
    "build": "tsc"
  }
}
EOF
DETECTED_YAML="$TMP_DIR/detected.yaml"
assert_pass "detect-repo.sh runs on Node repo" bash "$DETECT_SH" "$NODE_REPO" --display-path "../node-app"
bash "$DETECT_SH" "$NODE_REPO" --display-path "../node-app" > "$DETECTED_YAML"
assert_pass "detect-repo.sh outputs valid YAML with detected commands and PR template" bash "$RUN_PYTHON" -c '
from pathlib import Path
import sys
import yaml
repo = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))[0]
assert repo["name"] == "node-app"
assert repo["default_branch"] == "main"
assert repo["pr_template"] == ".github/pull_request_template.md"
assert repo["commands"]["lint"] == "npm run lint"
assert repo["commands"]["test"] == "npm test"
assert repo["commands"]["build"] == "npm run build"
' "$DETECTED_YAML"

echo "7. Testing render-mcp-config.sh across all 3 runtimes"
CLAUDE_MCP="$CUSTOM_WS/.mcp.json"
COPILOT_MCP="$CUSTOM_WS/.vscode/mcp.json"
CODEX_MCP="$CUSTOM_WS/.codex/config.toml"

assert_pass "Render Claude Code .mcp.json" \
  bash "$RENDER_MCP" --runtime claude-code --providers atlassian,github,azure-devops --output "$CLAUDE_MCP"
assert_pass "Render GitHub Copilot .vscode/mcp.json" \
  bash "$RENDER_MCP" --runtime github-copilot --providers atlassian,github,azure-devops --output "$COPILOT_MCP"
assert_pass "Render Codex .codex/config.toml" \
  bash "$RENDER_MCP" --runtime codex --providers atlassian,github,azure-devops --output "$CODEX_MCP"

assert_pass "Claude .mcp.json has mcpServers with env placeholders" bash "$RUN_PYTHON" -c '
import json
import sys
from pathlib import Path
servers = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["mcpServers"]
assert servers["atlassian"]["url"]
assert servers["github"]["headers"]["Authorization"] == "Bearer ${GITHUB_TOKEN}"
assert servers["azure-devops"]["command"] == "npx"
' "$CLAUDE_MCP"

assert_pass "Copilot .vscode/mcp.json has servers with \${env:...} placeholders" bash "$RUN_PYTHON" -c '
import json
import sys
from pathlib import Path
servers = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))["servers"]
assert servers["atlassian"]["url"]
assert servers["github"]["headers"]["Authorization"] == "Bearer ${env:GITHUB_TOKEN}"
' "$COPILOT_MCP"

assert_pass "Codex config.toml has all three [mcp_servers.*] tables" bash "$RUN_PYTHON" -c '
import sys
from pathlib import Path
content = Path(sys.argv[1]).read_text(encoding="utf-8")
assert "[mcp_servers.atlassian]" in content
assert "[mcp_servers.github]" in content and "bearer_token_env_var = \"GITHUB_TOKEN\"" in content
assert "[mcp_servers.azure_devops]" in content
' "$CODEX_MCP"

assert_pass "verify-setup.sh passes with all 3 rendered MCP configs present" \
  bash "$VERIFY_SH" --workspace "$CUSTOM_WS"

# Negative test: verify-setup.sh must reject a hardcoded GitHub token in .mcp.json
printf '{"mcpServers":{"github":{"headers":{"Authorization":"Bearer ghp_1234567890abcdef"}}}}\n' > "$CLAUDE_MCP"
assert_fail "verify-setup.sh rejects hardcoded token in .mcp.json" \
  bash "$VERIFY_SH" --workspace "$CUSTOM_WS"

if [ "$failures" -gt 0 ]; then
  echo ""
  echo "FAILED with $failures failure(s)."
  exit 1
fi

echo ""
echo "ALL INSTALL & SETUP CHECKS PASSED."
