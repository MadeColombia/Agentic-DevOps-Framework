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
CONFIG_DIR=""
SETTINGS_PATH=""

usage() {
  cat >&2 <<'EOF'
Usage:
  repos.sh list          [--workspace <dir>] [--config-dir <dir>]
  repos.sh status        [--workspace <dir>] [--config-dir <dir>]
  repos.sh pull          [--workspace <dir>] [--config-dir <dir>]
  repos.sh sync-settings [--workspace <dir>] [--config-dir <dir>] [--settings <path>]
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

if ! command -v ruby >/dev/null 2>&1; then
  echo "ERROR: ruby is required to parse config/repos.yaml." >&2
  exit 1
fi

emit_repos() {
  ruby -ryaml -e '
    cfg = YAML.safe_load(File.read(ARGV[0])) || {}
    repos = cfg["repos"].is_a?(Array) ? cfg["repos"] : []
    repos.each do |r|
      next unless r.is_a?(Hash)
      name = r["name"].to_s.strip
      path = r["path"].to_s.strip
      branch = r["default_branch"].to_s.strip
      next if name.empty? || path.empty?
      puts "#{name}\t#{path}\t#{branch.empty? ? "main" : branch}"
    end
  ' "$REPOS_YAML"
}

resolve_repo_path() {
  local raw="$1"
  case "$raw" in
    /*) echo "$raw" ;;
    *) echo "$WORKSPACE/$raw" ;;
  esac
}

case "$CMD" in
  list)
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
    done < <(emit_repos)
    if [ "$count" -eq 0 ]; then
      echo "No repositories registered in $REPOS_YAML."
    fi
    ;;

  status)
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
    done < <(emit_repos)
    if [ "$count" -eq 0 ]; then
      echo "No repositories registered in $REPOS_YAML."
    fi
    ;;

  pull)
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
    done < <(emit_repos)
    if [ "$count" -eq 0 ]; then
      echo "No repositories registered in $REPOS_YAML."
    fi
    ;;

  sync-settings)
    mkdir -p "$(dirname "$SETTINGS_PATH")"
    ruby -ryaml -rjson -e '
      repos_yaml, settings_path = ARGV
      rcfg = YAML.safe_load(File.read(repos_yaml)) || {}
      repos = rcfg["repos"].is_a?(Array) ? rcfg["repos"] : []
      dirs = repos.map { |r| r.is_a?(Hash) ? r["path"].to_s.strip : "" }.reject(&:empty?).uniq

      settings = if File.exist?(settings_path)
                   JSON.parse(File.read(settings_path))
                 else
                   {}
                 end
      settings["permissions"] = {} unless settings["permissions"].is_a?(Hash)
      settings["permissions"]["additionalDirectories"] = dirs

      File.write(settings_path, JSON.pretty_generate(settings) + "\n")
      puts "Synced #{dirs.length} repo path(s) to #{settings_path}"
    ' "$REPOS_YAML" "$SETTINGS_PATH"
    ;;

  *)
    echo "ERROR: Unknown command: $CMD" >&2
    usage
    ;;
esac
