#!/usr/bin/env bash
# Automated tests for bootstrap install (Layouts A, B, C, custom), upgrade safety,
# repo auto-detection, MCP config rendering, and verify-setup.sh.
set -euo pipefail

source "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

INSTALL_SH="$ROOT_DIR/scripts/install.sh"
VERIFY_SH="$ROOT_DIR/.agents/skills/setup/scripts/verify-setup.sh"
DETECT_SH="$ROOT_DIR/.agents/skills/setup/scripts/detect-repo.sh"
MCP_SH="$ROOT_DIR/.agents/skills/setup/scripts/mcp.sh"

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
  scripts/install.sh \
  .agents/skills/setup/scripts/verify-setup.sh \
  .agents/skills/setup/scripts/detect-repo.sh \
  .agents/skills/setup/scripts/mcp.sh; do
  assert_pass "bash -n $script" bash -n "$script"
done

assert_pass "mcp-catalog.yaml parses with atlassian, github, azure-devops" ruby -ryaml -e '
  c = YAML.safe_load(File.read(".agents/skills/setup/references/mcp-catalog.yaml"))
  %w[atlassian github azure-devops].each { |p| raise "missing #{p}" unless c.dig("providers", p) }
'

echo "2. Testing Layout A (inside)"
LAYOUT_A="$TMP_DIR/layout-a"
init_sample_repo "$LAYOUT_A" main
assert_pass "install.sh --layout inside succeeds" bash "$INSTALL_SH" --layout inside --target "$LAYOUT_A"
assert_pass "Layout A creates workspace/ and docs/specs/" test -d "$LAYOUT_A/workspace" -a -d "$LAYOUT_A/docs/specs"
assert_pass "Layout A ignores workspace/ in .gitignore" git -C "$LAYOUT_A" check-ignore -q workspace/repo-a/file.txt
assert_pass "Layout A stamps layout: inside in repos.yaml" grep -q '^layout: "inside"' "$LAYOUT_A/config/repos.yaml"
assert_pass "Layout A passes verify-setup.sh" bash "$VERIFY_SH" --workspace "$LAYOUT_A"

echo "3. Testing Layout B (alongside)"
PARENT_B="$TMP_DIR/parent-b"
LAYOUT_B="$PARENT_B/framework"
SIBLING_REPO="$PARENT_B/repo-a"
init_sample_repo "$LAYOUT_B" main
init_sample_repo "$SIBLING_REPO" main
assert_pass "install.sh --layout alongside succeeds" bash "$INSTALL_SH" --layout alongside --target "$LAYOUT_B"
cat > "$LAYOUT_B/config/repos.yaml" <<'EOF'
layout: "alongside"
repos:
  - name: "repo-a"
    path: "../repo-a"
    default_branch: "main"
    branch_pattern: "feature/{task_id}-{slug}"
    pr_template: ""
    commands:
      install: ""
      lint: ""
      test: ""
      build: ""
EOF
assert_pass "Layout B with registered sibling repo passes verify-setup.sh" bash "$VERIFY_SH" --workspace "$LAYOUT_B"

echo "4. Testing Layout C (single-repo) with git-exclude & hooks"
LAYOUT_C="$TMP_DIR/product-repo"
init_sample_repo "$LAYOUT_C" main
assert_pass "install.sh --layout single-repo --install-hooks succeeds" \
  bash "$INSTALL_SH" --layout single-repo --target "$LAYOUT_C" --install-hooks
assert_pass "Layout C keeps git status completely clean via .git/info/exclude" \
  test -z "$(git -C "$LAYOUT_C" status --porcelain)"
assert_pass "Layout C creates .github/copilot-instructions.md and .claude/skills/setup" \
  test -f "$LAYOUT_C/.github/copilot-instructions.md" -a -f "$LAYOUT_C/.claude/skills/setup/SKILL.md"
assert_pass "Layout C installs executable pre-commit and pre-push hook shims" \
  test -x "$LAYOUT_C/.git/hooks/pre-commit" -a -x "$LAYOUT_C/.git/hooks/pre-push"
assert_pass "Layout C passes verify-setup.sh" bash "$VERIFY_SH" --workspace "$LAYOUT_C"

echo "5. Testing Custom Path & Upgrade Safety"
CUSTOM_WS="$TMP_DIR/arbitrary/nested/custom-app"
init_sample_repo "$CUSTOM_WS" main
assert_pass "install.sh --layout custom succeeds" \
  bash "$INSTALL_SH" --layout custom --target "$CUSTOM_WS" --runtimes claude-code,github-copilot,codex
assert_pass "Custom path passes verify-setup.sh" bash "$VERIFY_SH" --workspace "$CUSTOM_WS"

# Customize providers.yaml and re-run with --force to verify upgrade safety
printf '\n# CUSTOM_PROJECT_MARKER\n' >> "$CUSTOM_WS/config/providers.yaml"
assert_pass "Re-running install.sh --force succeeds" \
  bash "$INSTALL_SH" --layout custom --target "$CUSTOM_WS" --force
assert_pass "Upgrade preserves customized config/providers.yaml" \
  grep -q "CUSTOM_PROJECT_MARKER" "$CUSTOM_WS/config/providers.yaml"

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
assert_pass "detect-repo.sh outputs valid YAML with detected commands and PR template" ruby -ryaml -e '
  arr = YAML.safe_load(File.read(ARGV[0]))
  r = arr.first
  raise "name" unless r["name"] == "node-app"
  raise "branch" unless r["default_branch"] == "main"
  raise "pr_template" unless r["pr_template"] == ".github/pull_request_template.md"
  raise "lint" unless r.dig("commands", "lint") == "npm run lint"
  raise "test" unless r.dig("commands", "test") == "npm test"
  raise "build" unless r.dig("commands", "build") == "npm run build"
' "$DETECTED_YAML"

echo "7. Testing mcp.sh render across all 3 runtimes"
CLAUDE_MCP="$CUSTOM_WS/.mcp.json"
COPILOT_MCP="$CUSTOM_WS/.vscode/mcp.json"
CODEX_MCP="$CUSTOM_WS/.codex/config.toml"

assert_pass "Render Claude Code .mcp.json" \
  bash "$MCP_SH" render --runtime claude-code --providers atlassian,github,azure-devops --output "$CLAUDE_MCP"
assert_pass "Render GitHub Copilot .vscode/mcp.json" \
  bash "$MCP_SH" render --runtime github-copilot --providers atlassian,github,azure-devops --output "$COPILOT_MCP"
assert_pass "Render Codex .codex/config.toml" \
  bash "$MCP_SH" render --runtime codex --providers atlassian,github,azure-devops --output "$CODEX_MCP"

assert_pass "Claude .mcp.json has mcpServers with env placeholders" ruby -rjson -e '
  d = JSON.parse(File.read(ARGV[0]))
  raise "missing atlassian" unless d.dig("mcpServers", "atlassian", "url")
  raise "github should use gh headersHelper" unless d.dig("mcpServers", "github", "headersHelper").to_s.include?("$(gh auth token)")
  raise "github should have no static header" if d.dig("mcpServers", "github", "headers")
  raise "missing ado" unless d.dig("mcpServers", "azure-devops", "command") == "npx"
' "$CLAUDE_MCP"

mkdir -p "$TMP_DIR/fake-bin"
printf '#!/bin/sh\necho gho_stubtoken\n' > "$TMP_DIR/fake-bin/gh"
chmod +x "$TMP_DIR/fake-bin/gh"
assert_pass "Claude github headersHelper prints a valid Authorization JSON" bash -c '
  helper="$(ruby -rjson -e "print JSON.parse(File.read(ARGV[0])).dig(\"mcpServers\", \"github\", \"headersHelper\")" "$1")"
  out="$(PATH="$2:$PATH" sh -c "$helper")"
  ruby -rjson -e "raise ARGV[0] unless JSON.parse(ARGV[0]) == {\"Authorization\" => \"Bearer gho_stubtoken\"}" "$out"
' _ "$CLAUDE_MCP" "$TMP_DIR/fake-bin"

assert_pass "Copilot .vscode/mcp.json uses native GitHub OAuth and \${env:...} placeholders" ruby -rjson -e '
  d = JSON.parse(File.read(ARGV[0]))
  raise "missing atlassian" unless d.dig("servers", "atlassian", "url")
  raise "github should have no token header" if d.dig("servers", "github", "headers")
  raise "missing ado env" unless d.dig("servers", "azure-devops", "env", "AZURE_DEVOPS_EXT_PAT") == "${env:AZURE_DEVOPS_EXT_PAT}"
' "$COPILOT_MCP"

assert_pass "Codex config.toml has all three [mcp_servers.*] tables" ruby -e '
  s = File.read(ARGV[0])
  raise "atlassian" unless s.include?("[mcp_servers.atlassian]")
  raise "github" unless s.include?("[mcp_servers.github]") && s.include?("bearer_token_env_var = \"GITHUB_TOKEN\"")
  raise "ado" unless s.include?("[mcp_servers.azure_devops]")
' "$CODEX_MCP"

assert_pass "verify-setup.sh passes with all 3 rendered MCP configs present" \
  bash "$VERIFY_SH" --workspace "$CUSTOM_WS"

echo "8. Testing --from-config mapping and merge into existing MCP configs"
MCP_TMP="$TMP_DIR/mcp-merge"
mkdir -p "$MCP_TMP"
printf 'issue_tracker:\n  type: jira\ndocs:\n  type: confluence\ngit:\n  type: github\n' > "$MCP_TMP/providers.yaml"
printf 'issue_tracker:\n  type: ""\ndocs:\n  type: none\ngit:\n  type: ""\n' > "$MCP_TMP/empty-providers.yaml"

assert_pass "--from-config maps jira+confluence+github to atlassian,github only" bash -c '
  out="$(bash "$1" render --runtime claude-code --from-config "$2")"
  ruby -rjson -e "s = JSON.parse(ARGV[0])[\"mcpServers\"].keys.sort; raise s.inspect unless s == %w[atlassian github]" "$out"
' _ "$MCP_SH" "$MCP_TMP/providers.yaml"
assert_fail "--from-config with no provider types fails" \
  bash "$MCP_SH" render --runtime claude-code --from-config "$MCP_TMP/empty-providers.yaml"

printf '{"mcpServers":{"mine":{"type":"http","url":"https://example.test"},"github":{"type":"http","url":"https://old"}}}\n' > "$MCP_TMP/.mcp.json"
bash "$MCP_SH" render --runtime claude-code --from-config "$MCP_TMP/providers.yaml" --output "$MCP_TMP/.mcp.json" >/dev/null
assert_pass "JSON merge keeps the developer's own server and replaces catalog ones" ruby -rjson -e '
  s = JSON.parse(File.read(ARGV[0]))["mcpServers"]
  raise "lost mine" unless s.dig("mine", "url") == "https://example.test"
  raise "github not refreshed" unless s.dig("github", "url") == "https://api.githubcopilot.com/mcp/"
  raise "atlassian missing" unless s["atlassian"]
' "$MCP_TMP/.mcp.json"

printf '{ not json' > "$MCP_TMP/broken.json"
assert_fail "invalid existing JSON is refused, not overwritten" \
  bash "$MCP_SH" render --runtime claude-code --providers github --output "$MCP_TMP/broken.json"
assert_pass "invalid existing JSON is left untouched" grep -q '{ not json' "$MCP_TMP/broken.json"

printf '[mcp_servers.mine]\nurl = "https://example.test"\n\n[mcp_servers.github]\nurl = "https://old"\n\n[mcp_servers.github.env]\nA = "b"\n' > "$MCP_TMP/config.toml"
bash "$MCP_SH" render --runtime codex --from-config "$MCP_TMP/providers.yaml" --output "$MCP_TMP/config.toml" >/dev/null
assert_pass "TOML merge keeps the developer's own table and rewrites catalog ones once" ruby -e '
  s = File.read(ARGV[0])
  raise "lost mine" unless s.include?("[mcp_servers.mine]\nurl = \"https://example.test\"")
  raise "old github kept" if s.include?("https://old") || s.include?("[mcp_servers.github.env]")
  raise "github count" unless s.scan("[mcp_servers.github]").size == 1
  raise "atlassian missing" unless s.include?("[mcp_servers.atlassian]")
' "$MCP_TMP/config.toml"

echo "9. Testing mcp.sh check failure paths (offline)"
printf 'providers:\n  local:\n    display_name: Local\n    transport: http\n    url: "http://127.0.0.1:9/mcp"\n    auth:\n      type: oauth\n' > "$MCP_TMP/unreachable-catalog.yaml"
assert_fail "mcp.sh check fails when a server is unreachable" \
  env ADF_MCP_CATALOG="$MCP_TMP/unreachable-catalog.yaml" bash "$MCP_SH" check --providers local
sed 's/token_command: "gh auth token"/token_command: "true"/' .agents/skills/setup/references/mcp-catalog.yaml > "$MCP_TMP/no-token-catalog.yaml"
assert_fail "mcp.sh check fails when GITHUB_TOKEN is missing and token_command gives nothing" \
  env -u GITHUB_TOKEN ADF_MCP_CATALOG="$MCP_TMP/no-token-catalog.yaml" bash "$MCP_SH" check --providers github
assert_pass "mcp.sh check never prints the token value" bash -c '
  ! env GITHUB_TOKEN=adf_secret_marker_123 bash "$1" check --providers github 2>&1 | grep -q adf_secret_marker_123
' _ "$MCP_SH"

# Negative test: verify-setup.sh must reject a hardcoded GitHub token in .mcp.json
printf '{"mcpServers":{"github":{"headers":{"Authorization":"Bearer ghp_1234567890abcdef"}}}}\n' > "$CLAUDE_MCP"
assert_fail "verify-setup.sh rejects hardcoded token in .mcp.json" \
  bash "$VERIFY_SH" --workspace "$CUSTOM_WS"
printf '{"mcpServers":{"github":{"headers":{"Authorization":"Bearer gho_1234567890abcdef"}}}}\n' > "$CLAUDE_MCP"
assert_fail "verify-setup.sh rejects a pasted gh OAuth token (gho_) in .mcp.json" \
  bash "$VERIFY_SH" --workspace "$CUSTOM_WS"

finish "INSTALL & SETUP"
