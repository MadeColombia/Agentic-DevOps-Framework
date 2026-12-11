#!/usr/bin/env bash
# Verifies that an installed workspace is properly configured and ready to use.
#
# Usage:
#   verify-setup.sh [--workspace <dir>] [--config-dir <dir>]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_WORKSPACE="$(cd "$SCRIPT_DIR/../../../.." && pwd)"

WORKSPACE="$DEFAULT_WORKSPACE"
CONFIG_DIR=""

usage() {
  echo "Usage: verify-setup.sh [--workspace <dir>] [--config-dir <dir>]" >&2
  exit 2
}

while [ $# -gt 0 ]; do
  case "$1" in
    --workspace)
      [ $# -ge 2 ] || usage
      WORKSPACE="$2"
      shift 2
      ;;
    --config-dir)
      [ $# -ge 2 ] || usage
      CONFIG_DIR="$2"
      shift 2
      ;;
    *)
      echo "ERROR: Unknown argument: $1" >&2
      usage
      ;;
  esac
done

WORKSPACE="$(cd "$WORKSPACE" && pwd)"
[ -n "$CONFIG_DIR" ] || CONFIG_DIR="$WORKSPACE/config"

if ! command -v ruby >/dev/null 2>&1; then
  echo "FAIL: ruby is required to run verify-setup.sh." >&2
  exit 1
fi

ruby -ryaml -rjson -e '
  workspace, config_dir = ARGV
  errors = []

  def check(errors, cond, msg)
    if cond
      puts "  PASS: #{msg}"
    else
      puts "  FAIL: #{msg}"
      errors << msg
    end
  end

  puts "Verifying Agentic DevOps Framework workspace: #{workspace}"

  # 1. Core instructions & skills
  check(errors, File.exist?(File.join(workspace, "AGENTS.md")), "AGENTS.md exists at workspace root")

  skills = %w[setup understand-and-plan develop-and-validate deliver orchestration]
  skills.each do |s|
    skill_md = File.join(workspace, ".agents", "skills", s, "SKILL.md")
    ok = File.exist?(skill_md) && !File.read(skill_md)[/\A---\n(.*?)\n---/m, 1].nil?
    check(errors, ok, ".agents/skills/#{s}/SKILL.md exists with valid frontmatter")
  end

  # 2. Optional Claude adapter checks
  claude_skills_dir = File.join(workspace, ".claude", "skills")
  if Dir.exist?(claude_skills_dir)
    skills.each do |s|
      link_md = File.join(claude_skills_dir, s, "SKILL.md")
      check(errors, File.exist?(link_md), ".claude/skills/#{s} resolves to SKILL.md")
    end
  end

  claude_settings = File.join(workspace, ".claude", "settings.json")
  if File.exist?(claude_settings)
    begin
      JSON.parse(File.read(claude_settings))
      check(errors, true, ".claude/settings.json parses as valid JSON")
    rescue => e
      check(errors, false, ".claude/settings.json JSON error: #{e.message}")
    end
  end

  # 3. Config YAML schemas & secret hygiene
  secret_patterns = [
    /gh[pousr]_[A-Za-z0-9]+/, # ghp_ PAT, gho_ from `gh auth token`, ghu_/ghs_/ghr_ app tokens
    /github_pat_[A-Za-z0-9_]+/,
    /ATATT[A-Za-z0-9_\-=]+/,
    /sk-[A-Za-z0-9]{16,}/,
    /Bearer\s+(?!\$\{)[A-Za-z0-9._\-]{10,}/
  ]

  %w[repos.yaml providers.yaml execution.yaml evidence.yaml].each do |fname|
    fpath = File.join(config_dir, fname)
    unless File.exist?(fpath)
      check(errors, false, "config/#{fname} exists")
      next
    end
    raw = File.read(fpath)
    begin
      data = YAML.safe_load(raw)
      check(errors, data.is_a?(Hash), "config/#{fname} parses as YAML mapping")
      if fname == "providers.yaml" && data.is_a?(Hash)
        check(errors, !data.key?("runtime"), "config/providers.yaml has no team-wide runtime lock")
      end
      if fname == "repos.yaml" && data.is_a?(Hash) && data["repos"].is_a?(Array)
        data["repos"].each do |r|
          next unless r.is_a?(Hash) && r["path"].is_a?(String) && !r["path"].empty?
          resolved = File.expand_path(r["path"], workspace)
          is_git = Dir.exist?(resolved) && system("git", "-C", resolved, "rev-parse", "--git-dir", out: File::NULL, err: File::NULL)
          check(errors, is_git, "registered repo #{r["name"]} exists as a Git repo at #{r["path"]}")
        end
      end
    rescue => e
      check(errors, false, "config/#{fname} YAML error: #{e.message}")
    end
    has_secret = secret_patterns.any? { |re| raw.match?(re) }
    check(errors, !has_secret, "config/#{fname} contains no hardcoded secrets")
  end

  # 4. context/ gitignore / git-exclude check (when workspace is a git repo)
  in_git = system("git", "-C", workspace, "rev-parse", "--git-dir", out: File::NULL, err: File::NULL)
  if in_git
    ignored = system("git", "-C", workspace, "check-ignore", "-q", "context/test.md", out: File::NULL, err: File::NULL)
    check(errors, ignored, "context/ is ignored by Git (.gitignore or .git/info/exclude)")
  else
    puts "  NOTE: workspace is not a Git repository; skipping git check-ignore."
  end

  # 5. MCP config JSON & secret checks (if generated)
  [".mcp.json", ".vscode/mcp.json"].each do |rel|
    mcp_path = File.join(workspace, rel)
    next unless File.exist?(mcp_path)
    raw = File.read(mcp_path)
    begin
      JSON.parse(raw)
      check(errors, true, "#{rel} parses as valid JSON")
    rescue => e
      check(errors, false, "#{rel} JSON error: #{e.message}")
    end
    has_secret = secret_patterns.any? { |re| raw.match?(re) }
    check(errors, !has_secret, "#{rel} contains no hardcoded tokens")
  end

  codex_toml = File.join(workspace, ".codex", "config.toml")
  if File.exist?(codex_toml)
    raw = File.read(codex_toml)
    has_secret = secret_patterns.any? { |re| raw.match?(re) }
    check(errors, !has_secret, ".codex/config.toml contains no hardcoded tokens")
  end

  if errors.any?
    puts "\nVERIFY SETUP FAILED with #{errors.length} error(s)."
    exit 1
  end
  puts "\nREADY TO USE: all setup verification checks passed."
' "$WORKSPACE" "$CONFIG_DIR"
