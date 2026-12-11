#!/usr/bin/env bash
# Optional Claude Code PreToolUse hook adapter.
# Reads Claude Code tool event JSON from stdin and exits with code 2 to block policy violations.
set -euo pipefail

HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAMEWORK_DIR="${ADF_FRAMEWORK_DIR:-$(cd "$HOOK_DIR/../.." && pwd)}"
GATE_CHECK="$FRAMEWORK_DIR/scripts/gate-check.sh"
CONTEXT_DIR="${ADF_CONTEXT_DIR:-$FRAMEWORK_DIR/context}"
CONFIG_DIR="${ADF_CONFIG_DIR:-$FRAMEWORK_DIR/config}"

if ! command -v ruby >/dev/null 2>&1; then
  exit 0
fi

PAYLOAD="$(cat)"
[ -n "$PAYLOAD" ] || exit 0

PARSED="$(ruby -rjson -e '
  data = JSON.parse(STDIN.read) rescue {}
  tool = data["tool_name"].to_s.gsub(/[\r\n]+/, " ").strip
  input = data["tool_input"].is_a?(Hash) ? data["tool_input"] : {}
  cmd = input["command"].to_s.gsub(/\s+/, " ").strip
  path = (input["file_path"] || input["path"] || "").to_s.gsub(/[\r\n]+/, " ").strip
  puts tool
  puts cmd
  puts path
' <<< "$PAYLOAD")"

{
  IFS= read -r TOOL_NAME || true
  IFS= read -r TOOL_CMD || true
  IFS= read -r TOOL_PATH || true
} <<< "$PARSED"

detect_task_id() {
  if [ -n "${ADF_TASK_ID:-}" ]; then
    echo "$ADF_TASK_ID"
    return
  fi
  local branch
  branch="$(git symbolic-ref --quiet --short HEAD 2>/dev/null || echo "")"
  if [ -n "$branch" ]; then
    printf '%s' "$branch" | grep -Eo '[A-Z][A-Z0-9]+-[0-9]+' | head -n 1 || true
  fi
}

case "$TOOL_NAME" in
  Bash)
    # Block automatic deployments and direct/force pushes to protected branches.
    if printf '%s' "$TOOL_CMD" | grep -Eiq '(^|[;&|]\s*)(terraform\s+apply|kubectl\s+apply|firebase\s+deploy|helm\s+upgrade|gh\s+release\s+create)\b'; then
      echo "POLICY BLOCKED: automatic deployments are disabled by config/execution.yaml." >&2
      exit 2
    fi

    if printf '%s' "$TOOL_CMD" | grep -Eiq 'git\s+push\s+.*(--force\b|-f\b|\bmain\b|\bmaster\b)'; then
      echo "POLICY BLOCKED: direct or force pushes to protected branches are forbidden." >&2
      exit 2
    fi

    # Enforce Approval Gate 2 (+ evidence check) before creating a PR.
    if printf '%s' "$TOOL_CMD" | grep -Eiq '(^|[;&|]\s*)(gh\s+pr\s+create|az\s+repos\s+pr\s+create)\b'; then
      TASK_ID="$(detect_task_id)"
      if [ -n "$TASK_ID" ]; then
        if ! bash "$GATE_CHECK" gate2 "$TASK_ID" --context-dir "$CONTEXT_DIR" --config-dir "$CONFIG_DIR" >&2; then
          exit 2
        fi
      elif [ "${ADF_REQUIRE_GATE2:-0}" = "1" ]; then
        echo "GATE 2 BLOCKED: set ADF_TASK_ID or work on a task branch with approved Gate 2 before opening a PR." >&2
        exit 2
      fi
    fi
    ;;

  Edit|Write|MultiEdit)
    # Always allow writing task context/specs/docs during Understand & Plan.
    case "$TOOL_PATH" in
      *"/context/"*|context/*|*"/docs/"*|docs/*)
        exit 0
        ;;
    esac

    TASK_ID="$(detect_task_id)"
    if [ -n "$TASK_ID" ]; then
      if [ -n "${ADF_TASK_ID:-}" ] || [ -d "$CONTEXT_DIR/tasks/$TASK_ID" ]; then
        if ! bash "$GATE_CHECK" gate1 "$TASK_ID" --context-dir "$CONTEXT_DIR" --config-dir "$CONFIG_DIR" >&2; then
          exit 2
        fi
      fi
    fi
    ;;
esac

exit 0
