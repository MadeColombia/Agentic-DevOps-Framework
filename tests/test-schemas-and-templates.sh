#!/usr/bin/env bash
# Validates config/*.yaml schemas, secret hygiene, skill templates, frontmatter, and symlinks.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

if ! command -v ruby >/dev/null 2>&1; then
  echo "FAIL: ruby is required to parse YAML in this test."
  exit 1
fi

ruby -ryaml -e '
errors = []

def check(errors, cond, msg)
  if cond
    puts "  PASS: #{msg}"
  else
    puts "  FAIL: #{msg}"
    errors << msg
  end
end

def load_yaml_file(errors, path)
  unless File.exist?(path)
    check(errors, false, "#{path} exists")
    return nil
  end
  data = YAML.safe_load(File.read(path))
  check(errors, data.is_a?(Hash), "#{path} parses as a YAML mapping")
  data
rescue => e
  check(errors, false, "#{path} YAML parse error: #{e.message}")
  nil
end

def load_frontmatter(errors, path)
  unless File.exist?(path)
    check(errors, false, "#{path} exists")
    return nil
  end
  content = File.read(path)
  fm = content[/\A---\n(.*?)\n---/m, 1]
  unless fm
    check(errors, false, "#{path} has YAML frontmatter")
    return nil
  end
  data = YAML.safe_load(fm)
  check(errors, data.is_a?(Hash), "#{path} frontmatter parses cleanly")
  data
rescue => e
  check(errors, false, "#{path} frontmatter parse error: #{e.message}")
  nil
end

puts "1. Validating config/*.yaml schemas"

evidence = load_yaml_file(errors, "config/evidence.yaml")
if evidence
  check(errors, evidence["required"].is_a?(Array) && !evidence["required"].empty?, "evidence.yaml has non-empty required list")
  check(errors, evidence["required"].all? { |x| x.is_a?(String) && !x.empty? }, "evidence.yaml required items are non-empty strings")
  check(errors, evidence["optional"].is_a?(Array), "evidence.yaml has optional list")
end

providers = load_yaml_file(errors, "config/providers.yaml")
if providers
  check(errors, !providers.key?("runtime"), "providers.yaml does not lock a single team runtime (ADR-0003)")
  it = providers["issue_tracker"]
  check(errors, it.is_a?(Hash) && it.key?("type") && it.key?("project_key") && it["statuses"].is_a?(Hash), "providers.yaml has issue_tracker schema")
  if it.is_a?(Hash) && it["statuses"].is_a?(Hash)
    %w[on_hold in_progress ready_for_review].each do |st|
      check(errors, it["statuses"].key?(st) && it["statuses"][st].is_a?(String), "providers.yaml issue_tracker.statuses.#{st} is string")
    end
  end
  docs = providers["docs"]
  check(errors, docs.is_a?(Hash) && docs.key?("type") && docs.key?("space_key"), "providers.yaml has docs schema")
  git_cfg = providers["git"]
  check(errors, git_cfg.is_a?(Hash) && git_cfg.key?("type") && git_cfg.key?("org") && [true, false].include?(git_cfg["pr_draft_default"]), "providers.yaml has git schema")
end

execution = load_yaml_file(errors, "config/execution.yaml")
if execution
  approvals = execution["approvals"]
  check(errors, approvals.is_a?(Hash) && approvals["plan_before_code"] == true && approvals["before_pr"] == true, "execution.yaml enforces plan_before_code and before_pr")
  check(errors, execution["deploy"].is_a?(Hash) && execution["deploy"]["automatic"] == false, "execution.yaml disables automatic deployments")
  git_pol = execution["git"]
  check(errors, git_pol.is_a?(Hash) && [true, false].include?(git_pol["protect_default_branch"]) && [true, false].include?(git_pol["use_worktrees"]), "execution.yaml has git policies")
  fix_loop = execution["fix_loop"]
  check(errors, fix_loop.is_a?(Hash) && fix_loop["max_attempts"].is_a?(Integer) && fix_loop["max_attempts"] > 0, "execution.yaml fix_loop.max_attempts is positive integer")
  specs = execution["specs"]
  check(errors, specs.is_a?(Hash) && [true, false].include?(specs["promote_on_deliver"]) && specs["directory"].is_a?(String) && !specs["directory"].empty?, "execution.yaml has specs config")
  ctx = execution["context"]
  check(errors, ctx.is_a?(Hash) && ctx["directory"].is_a?(String) && !ctx["directory"].empty?, "execution.yaml has context.directory")
end

repos = load_yaml_file(errors, "config/repos.yaml")
if repos
  allowed_layouts = ["", "inside", "alongside", "single-repo", "custom"]
  check(errors, allowed_layouts.include?(repos["layout"]), "repos.yaml layout is valid (#{repos["layout"].inspect})")
  check(errors, repos["repos"].is_a?(Array), "repos.yaml repos is an Array")
  if repos["repos"].is_a?(Array)
    repos["repos"].each_with_index do |r, idx|
      check(errors, r.is_a?(Hash) && r["name"].is_a?(String) && r["path"].is_a?(String) && r["default_branch"].is_a?(String), "repos.yaml entry #{idx} has name/path/default_branch")
    end
  end
end

puts "2. Checking config/*.yaml secret hygiene"
secret_patterns = [/ghp_[A-Za-z0-9]+/, /github_pat_[A-Za-z0-9_]+/, /ATATT[A-Za-z0-9_\-=]+/, /sk-[A-Za-z0-9]{16,}/, /Bearer\s+[A-Za-z0-9._\-]{10,}/]
Dir.glob("config/*.yaml").sort.each do |path|
  raw = File.read(path)
  matched = secret_patterns.any? { |re| raw.match?(re) }
  check(errors, !matched, "#{path} contains no committed secrets")
end

puts "3. Validating skill handoff templates & cross-file contracts"
ctx_tpl = load_frontmatter(errors, ".agents/skills/understand-and-plan/templates/context.md")
if ctx_tpl
  %w[task_id title tracker_url tracker_updated_at gathered_at repo base_commit_sha readiness].each do |k|
    check(errors, ctx_tpl.key?(k), "context.md template has frontmatter key #{k}")
  end
  check(errors, ctx_tpl["readiness"] == "PENDING", "context.md template defaults readiness to PENDING")
end

spec_tpl = load_frontmatter(errors, ".agents/skills/understand-and-plan/templates/spec.md")
if spec_tpl
  %w[task_id title repo base_branch branch_name approval_gate_1 approved_by approved_at].each do |k|
    check(errors, spec_tpl.key?(k), "spec.md template has frontmatter key #{k}")
  end
  check(errors, spec_tpl["approval_gate_1"] == "PENDING", "spec.md template defaults approval_gate_1 to PENDING")
end

prog_tpl = load_frontmatter(errors, ".agents/skills/develop-and-validate/templates/progress.md")
if prog_tpl
  %w[task_id repo branch worktree_path current_phase fix_attempts user_testing_required user_testing_status approval_gate_1 approval_gate_2 evidence].each do |k|
    check(errors, prog_tpl.key?(k), "progress.md template has frontmatter key #{k}")
  end
  check(errors, prog_tpl["approval_gate_1"] == "PENDING" && prog_tpl["approval_gate_2"] == "PENDING", "progress.md template defaults both approval gates to PENDING")
  if evidence && evidence["required"].is_a?(Array) && prog_tpl["evidence"].is_a?(Hash)
    evidence["required"].each do |req_key|
      check(errors, prog_tpl["evidence"].key?(req_key), "progress.md evidence tracks required key #{req_key} from config/evidence.yaml")
    end
  end
end

%w[
  .agents/skills/deliver/templates/pr-description.md
  .agents/skills/deliver/templates/tracker-update.md
].each do |tpl|
  check(errors, File.exist?(tpl) && !File.read(tpl).strip.empty?, "#{tpl} exists and is non-empty")
end

puts "4. Validating skills and .claude/skills symlinks"
%w[setup understand-and-plan develop-and-validate deliver orchestration].each do |skill|
  skill_md = ".agents/skills/#{skill}/SKILL.md"
  fm = load_frontmatter(errors, skill_md)
  if fm
    check(errors, fm["name"] == skill && fm["description"].is_a?(String) && !fm["description"].strip.empty?, "#{skill_md} has matching name and description")
  end
  link = ".claude/skills/#{skill}"
  check(errors, File.symlink?(link) && File.exist?("#{link}/SKILL.md"), "#{link} is a valid symlink resolving to SKILL.md")
end

if errors.any?
  puts "\nFAILED with #{errors.length} error(s)."
  exit 1
else
  puts "\nALL SCHEMA & TEMPLATE CHECKS PASSED."
end
'
