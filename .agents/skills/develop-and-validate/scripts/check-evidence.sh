#!/usr/bin/env bash
# Validates context/tasks/<task-id>/progress.md against config/evidence.yaml and config/execution.yaml.
#
# Usage:
#   check-evidence.sh <task-id> [--context-dir <dir>] [--config-dir <dir>]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAMEWORK_DIR="${ADF_FRAMEWORK_DIR:-$(cd "$SCRIPT_DIR/../../../.." && pwd)}"

usage() {
  echo "Usage: check-evidence.sh <task-id> [--context-dir <dir>] [--config-dir <dir>]" >&2
  exit 2
}

[ $# -ge 1 ] || usage
TASK_ID="$1"
shift

CONTEXT_DIR="${ADF_CONTEXT_DIR:-$FRAMEWORK_DIR/context}"
CONFIG_DIR="${ADF_CONFIG_DIR:-$FRAMEWORK_DIR/config}"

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

ruby -ryaml -e '
  config_dir, context_dir, task_id = ARGV

  ev_cfg_path = File.join(config_dir, "evidence.yaml")
  unless File.exist?(ev_cfg_path)
    warn "EVIDENCE CHECK FAILED: missing #{ev_cfg_path}"
    exit 1
  end
  ev_cfg = YAML.safe_load(File.read(ev_cfg_path)) || {}
  required_items = ev_cfg["required"]
  unless required_items.is_a?(Array) && !required_items.empty?
    warn "EVIDENCE CHECK FAILED: config/evidence.yaml must define a non-empty required list."
    exit 1
  end

  max_attempts = 3
  exec_cfg_path = File.join(config_dir, "execution.yaml")
  if File.exist?(exec_cfg_path)
    exec_cfg = YAML.safe_load(File.read(exec_cfg_path)) || {}
    ma = exec_cfg.dig("fix_loop", "max_attempts")
    max_attempts = ma if ma.is_a?(Integer) && ma > 0
  end

  prog_path = File.join(context_dir, "tasks", task_id, "progress.md")
  unless File.exist?(prog_path)
    warn "EVIDENCE CHECK FAILED for task #{task_id}: file not found: #{prog_path}"
    exit 1
  end

  raw = File.read(prog_path)
  fm = raw[/\A---\n(.*?)\n---/m, 1]
  unless fm
    warn "EVIDENCE CHECK FAILED for task #{task_id}: missing YAML frontmatter in #{prog_path}"
    exit 1
  end

  prog = YAML.safe_load(fm)
  unless prog.is_a?(Hash)
    warn "EVIDENCE CHECK FAILED for task #{task_id}: invalid YAML frontmatter in #{prog_path}"
    exit 1
  end

  errors = []

  if prog["approval_gate_1"].to_s.strip != "APPROVED"
    errors << "approval_gate_1 is #{prog["approval_gate_1"].inspect} (must be \"APPROVED\")"
  end

  if prog["user_testing_required"] == true
    ut = prog["user_testing_status"].to_s.strip
    if ut != "PASSED"
      errors << "user_testing_required is true, but user_testing_status is #{ut.inspect} (must be \"PASSED\")"
    end
  end

  evidence_map = prog["evidence"]
  unless evidence_map.is_a?(Hash)
    errors << "progress.md frontmatter is missing the evidence mapping"
    evidence_map = {}
  end

  missing_evidence = []
  required_items.each do |item|
    if evidence_map[item] != true
      missing_evidence << item
      errors << "required evidence \"#{item}\" is #{evidence_map[item].inspect} (must be true)"
    end
  end

  fix_attempts = prog["fix_attempts"]
  if fix_attempts.is_a?(Integer) && fix_attempts >= max_attempts && !missing_evidence.empty?
    errors << "fix_attempts (#{fix_attempts}) reached fix_loop.max_attempts (#{max_attempts}) with unresolved evidence — stop and escalate to a human"
  end

  if errors.any?
    warn "EVIDENCE CHECK FAILED for task #{task_id}:"
    errors.each { |e| warn "  - #{e}" }
    exit 1
  end

  puts "EVIDENCE CHECK PASS: task #{task_id} satisfies all required evidence (#{required_items.join(", ")})."
' "$CONFIG_DIR" "$CONTEXT_DIR" "$TASK_ID"
