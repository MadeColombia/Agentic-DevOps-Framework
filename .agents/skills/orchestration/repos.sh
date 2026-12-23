#!/usr/bin/env bash
# Helper for managing multiple repositories registered in config/repos.yaml.
#
# Usage:
#   repos.sh list          [--workspace <dir>] [--config-dir <dir>]
#   repos.sh status        [--workspace <dir>] [--config-dir <dir>]
#   repos.sh pull          [--workspace <dir>] [--config-dir <dir>]
#   repos.sh sync-settings [--workspace <dir>] [--config-dir <dir>] [--settings <path>]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE="$(cd "$SCRIPT_DIR/../../.." && pwd)"
FRAMEWORK_DIR="$(cd -P "$SCRIPT_DIR" && cd ../../.. && pwd -P)"
if [ ! -f "$FRAMEWORK_DIR/scripts/run-python.sh" ]; then
  RESOLVED_INPUT="$SCRIPT_DIR"
  if command -v cygpath >/dev/null 2>&1; then
    RESOLVED_INPUT="$(cygpath -w "$SCRIPT_DIR")"
  fi
  for py in "${ADF_PYTHON:-}" python3 python; do
    if [ -n "$py" ] && command -v "$py" >/dev/null 2>&1; then
      FRAMEWORK_DIR="$("$py" -c 'import sys; from pathlib import Path; print(Path(sys.argv[1]).resolve().parents[2].as_posix())' "$RESOLVED_INPUT")"
      break
    fi
  done
fi
RUN_PYTHON="$FRAMEWORK_DIR/scripts/run-python.sh"
CONFIG_DIR=""
SETTINGS_PATH=""
SETTINGS_EXPLICIT="0"
CODE_WORKSPACE_PATH=""

usage() {
  cat >&2 <<'EOF'
Usage:
  repos.sh list          [--workspace <dir>] [--config-dir <dir>]
  repos.sh status        [--workspace <dir>] [--config-dir <dir>]
  repos.sh pull          [--workspace <dir>] [--config-dir <dir>]
  repos.sh sync-settings [--workspace <dir>] [--config-dir <dir>] [--settings <path>] [--code-workspace <path>]
EOF
  exit 2
}

[ $# -ge 1 ] || usage
CMD="$1"
shift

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
    --settings)
      [ $# -ge 2 ] || usage
      SETTINGS_PATH="$2"
      SETTINGS_EXPLICIT="1"
      shift 2
      ;;
    --code-workspace)
      [ $# -ge 2 ] || usage
      CODE_WORKSPACE_PATH="$2"
      shift 2
      ;;
    -h|--help)
      usage
      ;;
    *)
      echo "ERROR: Unknown argument: $1" >&2
      usage
      ;;
  esac
done

WORKSPACE="$(cd "$WORKSPACE" && pwd)"
[ -n "$CONFIG_DIR" ] || CONFIG_DIR="$WORKSPACE/config"
[ -n "$SETTINGS_PATH" ] || SETTINGS_PATH="$WORKSPACE/.claude/settings.json"
REPOS_YAML="$CONFIG_DIR/repos.yaml"

if [ ! -f "$REPOS_YAML" ]; then
  echo "ERROR: repos.yaml not found at $REPOS_YAML" >&2
  exit 1
fi

resolve_repo_path() {
  local raw="$1"
  case "$raw" in
    /*|[A-Za-z]:[\\/]*) echo "$raw" ;;
    *) echo "$WORKSPACE/$raw" ;;
  esac
}

case "$CMD" in
  list)
    REPOS="$(bash "$RUN_PYTHON" "$SCRIPT_DIR/repos_config.py" list --repos "$REPOS_YAML")"
    count=0
    while IFS=$'\t' read -r name path default_branch; do
      [ -z "${name:-}" ] && continue
      count=$((count + 1))
      abs_path="$(resolve_repo_path "$path")"
      if [ ! -d "$abs_path" ]; then
        state="MISSING"
      elif ! git -C "$abs_path" rev-parse --git-dir >/dev/null 2>&1; then
        state="NOT_GIT"
      else
        state="OK"
      fi
      printf '%s\t%s\t%s\t%s\n' "$name" "$path" "$default_branch" "$state"
    done <<< "$REPOS"
    if [ "$count" -eq 0 ]; then
      echo "No repositories registered in $REPOS_YAML."
    fi
    ;;

  status)
    REPOS="$(bash "$RUN_PYTHON" "$SCRIPT_DIR/repos_config.py" list --repos "$REPOS_YAML")"
    count=0
    while IFS=$'\t' read -r name path default_branch; do
      [ -z "${name:-}" ] && continue
      count=$((count + 1))
      abs_path="$(resolve_repo_path "$path")"
      if [ ! -d "$abs_path" ] || ! git -C "$abs_path" rev-parse --git-dir >/dev/null 2>&1; then
        printf '%s: NOT A GIT REPO (%s)\n' "$name" "$path"
        continue
      fi
      cur_branch="$(git -C "$abs_path" symbolic-ref --quiet --short HEAD 2>/dev/null || echo "DETACHED")"
      dirty_count="$(git -C "$abs_path" status --porcelain | wc -l | tr -d ' ')"
      if [ "$dirty_count" -eq 0 ]; then
        printf '%s (%s): branch=%s clean\n' "$name" "$path" "$cur_branch"
      else
        printf '%s (%s): branch=%s dirty (%s changed)\n' "$name" "$path" "$cur_branch" "$dirty_count"
      fi
    done <<< "$REPOS"
    if [ "$count" -eq 0 ]; then
      echo "No repositories registered in $REPOS_YAML."
    fi
    ;;

  pull)
    REPOS="$(bash "$RUN_PYTHON" "$SCRIPT_DIR/repos_config.py" list --repos "$REPOS_YAML")"
    count=0
    while IFS=$'\t' read -r name path default_branch; do
      [ -z "${name:-}" ] && continue
      count=$((count + 1))
      abs_path="$(resolve_repo_path "$path")"
      if [ ! -d "$abs_path" ] || ! git -C "$abs_path" rev-parse --git-dir >/dev/null 2>&1; then
        printf '%s: SKIPPED (not a git repo at %s)\n' "$name" "$path"
        continue
      fi
      cur_branch="$(git -C "$abs_path" symbolic-ref --quiet --short HEAD 2>/dev/null || echo "")"
      dirty_count="$(git -C "$abs_path" status --porcelain | wc -l | tr -d ' ')"
      if [ "$cur_branch" != "$default_branch" ]; then
        printf '%s: SKIPPED (on branch %s, expected default %s)\n' "$name" "$cur_branch" "$default_branch"
        continue
      fi
      if [ "$dirty_count" -ne 0 ]; then
        printf '%s: SKIPPED (working tree has %s uncommitted change(s))\n' "$name" "$dirty_count"
        continue
      fi
      if git -C "$abs_path" pull --ff-only >/dev/null 2>&1; then
        printf '%s: PULLED (%s)\n' "$name" "$default_branch"
      else
        printf '%s: PULL FAILED (check remote/upstream on %s)\n' "$name" "$default_branch" >&2
        exit 1
      fi
    done <<< "$REPOS"
    if [ "$count" -eq 0 ]; then
      echo "No repositories registered in $REPOS_YAML."
    fi
    ;;

  sync-settings)
    SYNC_ARGS=(sync-settings --repos "$REPOS_YAML" --workspace "$WORKSPACE" --settings "$SETTINGS_PATH")
    if [ "$SETTINGS_EXPLICIT" = "1" ]; then
      SYNC_ARGS+=(--settings-explicit)
    fi
    if [ -n "$CODE_WORKSPACE_PATH" ]; then
      SYNC_ARGS+=(--code-workspace "$CODE_WORKSPACE_PATH")
    fi
    bash "$RUN_PYTHON" "$SCRIPT_DIR/repos_config.py" "${SYNC_ARGS[@]}"
    ;;

  *)
    echo "ERROR: Unknown command: $CMD" >&2
    usage
    ;;
esac
