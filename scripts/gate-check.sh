#!/usr/bin/env bash
# Deterministic gate checker enforced across all runtimes (Claude Code, Copilot, Codex).
#
# Usage:
#   scripts/gate-check.sh gate1 <task-id> [--context-dir <dir>] [--config-dir <dir>]
#   scripts/gate-check.sh gate2 <task-id> [--context-dir <dir>] [--config-dir <dir>]
#   scripts/gate-check.sh branch [--branch <name>] [--default-branch <name>] [--config-dir <dir>]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAMEWORK_DIR="${ADF_FRAMEWORK_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"

usage() {
  cat >&2 <<'EOF'
Usage:
  gate-check.sh gate1 <task-id> [--context-dir <dir>] [--config-dir <dir>]
  gate-check.sh gate2 <task-id> [--context-dir <dir>] [--config-dir <dir>]
  gate-check.sh branch [--branch <name>] [--default-branch <name>] [--config-dir <dir>]
EOF
  exit 2
}

[ $# -ge 1 ] || usage
MODE="$1"
shift

TASK_ID=""
CONTEXT_DIR="${ADF_CONTEXT_DIR:-$FRAMEWORK_DIR/context}"
CONFIG_DIR="${ADF_CONFIG_DIR:-$FRAMEWORK_DIR/config}"
BRANCH_NAME=""
DEFAULT_BRANCH="${ADF_DEFAULT_BRANCH:-}"

if [ "$MODE" = "gate1" ] || [ "$MODE" = "gate2" ]; then
  [ $# -ge 1 ] || usage
  TASK_ID="$1"
  shift
fi

while [ $# -gt 0 ]; do
  case "$1" in
    --context-dir)
      [ $# -ge 2 ] || usage
      CONTEXT_DIR="$2"
      shift 2
      ;;
    --config-dir)
      [ $# -ge 2 ] || usage
      CONFIG_DIR="$2"
      shift 2
      ;;
    --branch)
      [ $# -ge 2 ] || usage
      BRANCH_NAME="$2"
      shift 2
      ;;
    --default-branch)
      [ $# -ge 2 ] || usage
      DEFAULT_BRANCH="$2"
      shift 2
      ;;
    *)
      echo "ERROR: Unknown argument: $1" >&2
      usage
      ;;
  esac
done

if ! command -v ruby >/dev/null 2>&1; then
  echo "ERROR: ruby is required to parse YAML configs and frontmatter." >&2
  exit 1
fi

case "$MODE" in
  branch)
    if [ -z "$BRANCH_NAME" ]; then
      BRANCH_NAME="$(git symbolic-ref --quiet --short HEAD 2>/dev/null || echo "")"
    fi
    if [ -z "$BRANCH_NAME" ]; then
      echo "GATE PASS (branch): detached HEAD, skipping default-branch check."
      exit 0
    fi
    ruby -ryaml -e '
      config_dir, branch, default_branch = ARGV
      exec_path = File.join(config_dir, "execution.yaml")
      protect = true
      if File.exist?(exec_path)
        cfg = YAML.safe_load(File.read(exec_path)) || {}
        val = cfg.dig("git", "protect_default_branch")
        protect = val unless val.nil?
      end

      unless protect
        puts "GATE PASS (branch): protect_default_branch is disabled."
        exit 0
      end

      protected_branches = %w[main master]
      protected_branches << default_branch unless default_branch.empty?

      repos_path = File.join(config_dir, "repos.yaml")
      if File.exist?(repos_path)
        rcfg = YAML.safe_load(File.read(repos_path)) || {}
        if rcfg["repos"].is_a?(Array)
          rcfg["repos"].each do |r|
            db = r.is_a?(Hash) ? r["default_branch"].to_s.strip : ""
            protected_branches << db unless db.empty?
          end
        end
      end

      protected_branches.uniq!
      if protected_branches.include?(branch)
        warn "GATE BLOCKED (branch): direct work on protected branch \"#{branch}\" is forbidden. Create a task branch first."
        exit 1
      end
      puts "GATE PASS (branch): branch \"#{branch}\" is allowed."
    ' "$CONFIG_DIR" "$BRANCH_NAME" "$DEFAULT_BRANCH"
    ;;

  gate1)
    ruby -ryaml -e '
      config_dir, context_dir, task_id = ARGV
      exec_path = File.join(config_dir, "execution.yaml")
      require_gate1 = true
      if File.exist?(exec_path)
        cfg = YAML.safe_load(File.read(exec_path)) || {}
        val = cfg.dig("approvals", "plan_before_code")
        require_gate1 = val unless val.nil?
      end

      unless require_gate1
        puts "GATE 1 PASS: plan_before_code is disabled in execution.yaml."
        exit 0
      end

      def read_fm(path)
        return [nil, "file not found: #{path}"] unless File.exist?(path)
        raw = File.read(path)
        fm = raw[/\A---\n(.*?)\n---/m, 1]
        return [nil, "missing YAML frontmatter in #{path}"] unless fm
        data = YAML.safe_load(fm)
        return [nil, "invalid YAML frontmatter in #{path}"] unless data.is_a?(Hash)
        [data, nil]
      rescue => e
        [nil, "YAML parse error in #{path}: #{e.message}"]
      end

      task_dir = File.join(context_dir, "tasks", task_id)
      ctx, ctx_err = read_fm(File.join(task_dir, "context.md"))
      spec, spec_err = read_fm(File.join(task_dir, "spec.md"))

      errors = []
      if ctx_err
        errors << ctx_err
      else
        readiness = ctx["readiness"].to_s.strip
        if readiness != "READY"
          errors << "context.md readiness is #{readiness.inspect} (must be \"READY\" before coding)"
        end
      end

      if spec_err
        errors << spec_err
      else
        gate1 = spec["approval_gate_1"].to_s.strip
        approved_by = spec["approved_by"].to_s.strip
        if gate1 != "APPROVED"
          errors << "spec.md approval_gate_1 is #{gate1.inspect} (must be \"APPROVED\")"
        end
        if approved_by.empty?
          errors << "spec.md approved_by is empty (record who approved Gate 1)"
        end
      end

      if errors.any?
        warn "GATE 1 BLOCKED for task #{task_id}:"
        errors.each { |e| warn "  - #{e}" }
        exit 1
      end
      puts "GATE 1 PASS: task #{task_id} is READY and plan is APPROVED by #{spec["approved_by"]}."
    ' "$CONFIG_DIR" "$CONTEXT_DIR" "$TASK_ID"
    ;;

  gate2)
    CHECK_EVIDENCE="$FRAMEWORK_DIR/.agents/skills/develop-and-validate/scripts/check-evidence.sh"
    if [ ! -f "$CHECK_EVIDENCE" ]; then
      echo "ERROR: check-evidence.sh not found at $CHECK_EVIDENCE" >&2
      exit 1
    fi

    # Evidence must pass before Gate 2 can pass.
    bash "$CHECK_EVIDENCE" "$TASK_ID" --context-dir "$CONTEXT_DIR" --config-dir "$CONFIG_DIR"

    ruby -ryaml -e '
      config_dir, context_dir, task_id = ARGV
      exec_path = File.join(config_dir, "execution.yaml")
      require_gate2 = true
      if File.exist?(exec_path)
        cfg = YAML.safe_load(File.read(exec_path)) || {}
        val = cfg.dig("approvals", "before_pr")
        require_gate2 = val unless val.nil?
      end

      unless require_gate2
        puts "GATE 2 PASS: before_pr approval is disabled in execution.yaml."
        exit 0
      end

      prog_path = File.join(context_dir, "tasks", task_id, "progress.md")
      unless File.exist?(prog_path)
        warn "GATE 2 BLOCKED for task #{task_id}: file not found: #{prog_path}"
        exit 1
      end

      raw = File.read(prog_path)
      fm = raw[/\A---\n(.*?)\n---/m, 1]
      unless fm
        warn "GATE 2 BLOCKED for task #{task_id}: missing YAML frontmatter in #{prog_path}"
        exit 1
      end

      prog = YAML.safe_load(fm)
      errors = []
      gate2 = prog["approval_gate_2"].to_s.strip
      approved_by = prog["gate_2_approved_by"].to_s.strip
      errors << "progress.md approval_gate_2 is #{gate2.inspect} (must be \"APPROVED\")" unless gate2 == "APPROVED"
      errors << "progress.md gate_2_approved_by is empty (record who approved Gate 2)" if approved_by.empty?

      if errors.any?
        warn "GATE 2 BLOCKED for task #{task_id}:"
        errors.each { |e| warn "  - #{e}" }
        exit 1
      end
      puts "GATE 2 PASS: task #{task_id} evidence verified and PR APPROVED by #{approved_by}."
    ' "$CONFIG_DIR" "$CONTEXT_DIR" "$TASK_ID"
    ;;

  *)
    echo "ERROR: Unknown mode: $MODE" >&2
    usage
    ;;
esac
