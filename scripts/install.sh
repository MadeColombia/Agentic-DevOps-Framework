#!/usr/bin/env bash
# Upgrade-safe bootstrap installer for the Agentic DevOps Framework.
# Supports Layouts A (inside), B (alongside), C (single-repo), and custom paths
# across Claude Code, GitHub Copilot, and Codex.
#
# Usage:
#   scripts/install.sh --layout <inside|alongside|single-repo|custom> --target <dir> [options]
#
# Options:
#   --framework-dir <dir>         Framework source repo (default: parent of scripts/)
#   --runtimes <csv>              Comma-separated: claude-code,github-copilot,codex,all (default: all)
#   --exclude-mode <mode>         git-exclude | gitignore | none (default: auto by layout)
#   --install-hooks               Install portable Git pre-commit/pre-push hook shims in target repo
#   --force                       Refresh framework symlinks and hook shims (never overwrites config/*.yaml)
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAMEWORK_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
LAYOUT=""
TARGET_DIR=""
RUNTIMES="all"
EXCLUDE_MODE="auto"
INSTALL_HOOKS=0
FORCE=0

usage() {
  cat >&2 <<'EOF'
Usage:
  scripts/install.sh --layout <inside|alongside|single-repo|custom> --target <dir> [options]

Options:
  --framework-dir <dir>         Framework source directory (default: repo containing this script)
  --runtimes <csv>              claude-code,github-copilot,codex,all (default: all)
  --exclude-mode <mode>         git-exclude | gitignore | none (default: auto)
  --install-hooks               Install portable Git pre-commit/pre-push hook shims
  --force                       Refresh managed symlinks/shims (preserves customized config/*.yaml)
EOF
  exit 2
}

while [ $# -gt 0 ]; do
  case "$1" in
    --layout)
      [ $# -ge 2 ] || usage
      LAYOUT="$2"
      shift 2
      ;;
    --target)
      [ $# -ge 2 ] || usage
      TARGET_DIR="$2"
      shift 2
      ;;
    --framework-dir)
      [ $# -ge 2 ] || usage
      FRAMEWORK_DIR="$2"
      shift 2
      ;;
    --runtimes)
      [ $# -ge 2 ] || usage
      RUNTIMES="$2"
      shift 2
      ;;
    --exclude-mode)
      [ $# -ge 2 ] || usage
      EXCLUDE_MODE="$2"
      shift 2
      ;;
    --install-hooks)
      INSTALL_HOOKS=1
      shift
      ;;
    --force)
      FORCE=1
      shift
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

case "$LAYOUT" in
  inside|alongside|single-repo|custom) ;;
  *)
    echo "ERROR: --layout must be one of: inside, alongside, single-repo, custom" >&2
    usage
    ;;
esac

[ -n "$TARGET_DIR" ] || { echo "ERROR: --target is required" >&2; usage; }

FRAMEWORK_DIR="$(cd "$FRAMEWORK_DIR" && pwd)"
mkdir -p "$TARGET_DIR"
TARGET_DIR="$(cd "$TARGET_DIR" && pwd)"

if [ ! -d "$FRAMEWORK_DIR/.agents/skills" ] || [ ! -f "$FRAMEWORK_DIR/AGENTS.md" ]; then
  echo "ERROR: Invalid framework directory: $FRAMEWORK_DIR" >&2
  exit 1
fi

SAME_DIR=0
if [ "$FRAMEWORK_DIR" = "$TARGET_DIR" ]; then
  SAME_DIR=1
fi

if [ "$EXCLUDE_MODE" = "auto" ]; then
  if [ "$LAYOUT" = "single-repo" ] || [ "$LAYOUT" = "custom" ]; then
    if [ -d "$TARGET_DIR/.git" ] || git -C "$TARGET_DIR" rev-parse --git-dir >/dev/null 2>&1; then
      EXCLUDE_MODE="git-exclude"
    else
      EXCLUDE_MODE="gitignore"
    fi
  else
    EXCLUDE_MODE="gitignore"
  fi
fi

has_runtime() {
  local rt="$1"
  if [ "$RUNTIMES" = "all" ]; then
    return 0
  fi
  case ",$RUNTIMES," in
    *",$rt,"*) return 0 ;;
    *) return 1 ;;
  esac
}

link_or_refresh() {
  local src="$1"
  local dst="$2"
  mkdir -p "$(dirname "$dst")"
  if [ -L "$dst" ]; then
    if [ "$FORCE" -eq 1 ] || [ "$(readlink "$dst")" != "$src" ]; then
      rm -f "$dst"
      ln -s "$src" "$dst"
    fi
  elif [ ! -e "$dst" ]; then
    ln -s "$src" "$dst"
  else
    echo "NOTE: Preserving existing non-symlink file/dir: $dst"
  fi
}

append_managed_block() {
  local file="$1"
  local block="$2"
  mkdir -p "$(dirname "$file")"
  touch "$file"
  local start_marker="# BEGIN Agentic DevOps Framework"
  local end_marker="# END Agentic DevOps Framework"
  if grep -Fq "$start_marker" "$file"; then
    # Replace existing managed block cleanly
    local tmp
    tmp="$(mktemp)"
    awk -v s="$start_marker" -v e="$end_marker" '
      $0 == s { skip=1; next }
      $0 == e { skip=0; next }
      !skip { print }
    ' "$file" > "$tmp"
    mv "$tmp" "$file"
  fi
  {
    printf '%s\n' "$start_marker"
    printf '%s\n' "$block"
    printf '%s\n' "$end_marker"
  } >> "$file"
}

echo "Installing Agentic DevOps Framework (layout=$LAYOUT, runtimes=$RUNTIMES)"
echo "  Framework source: $FRAMEWORK_DIR"
echo "  Workspace target: $TARGET_DIR"

# 1. Workspace-root discovery files (universal: Codex, Copilot, Claude Code)
if [ "$SAME_DIR" -eq 0 ]; then
  link_or_refresh "$FRAMEWORK_DIR/AGENTS.md" "$TARGET_DIR/AGENTS.md"

  mkdir -p "$TARGET_DIR/.agents/skills"
  for skill_dir in "$FRAMEWORK_DIR/.agents/skills"/*; do
    [ -d "$skill_dir" ] || continue
    skill_name="$(basename "$skill_dir")"
    link_or_refresh "$skill_dir" "$TARGET_DIR/.agents/skills/$skill_name"
  done
fi

# 2. Runtime adapters
if has_runtime "claude-code"; then
  if [ "$SAME_DIR" -eq 0 ]; then
    if [ ! -e "$TARGET_DIR/CLAUDE.md" ]; then
      printf '@AGENTS.md\n' > "$TARGET_DIR/CLAUDE.md"
    fi
    mkdir -p "$TARGET_DIR/.claude/skills"
    for skill_dir in "$FRAMEWORK_DIR/.agents/skills"/*; do
      [ -d "$skill_dir" ] || continue
      skill_name="$(basename "$skill_dir")"
      link_or_refresh "$skill_dir" "$TARGET_DIR/.claude/skills/$skill_name"
    done
    if [ ! -f "$TARGET_DIR/.claude/settings.json" ]; then
      cp "$FRAMEWORK_DIR/.claude/settings.json" "$TARGET_DIR/.claude/settings.json"
    fi
  fi
fi

if has_runtime "github-copilot"; then
  mkdir -p "$TARGET_DIR/.github"
  if [ ! -f "$TARGET_DIR/.github/copilot-instructions.md" ]; then
    cat > "$TARGET_DIR/.github/copilot-instructions.md" <<'EOF'
# GitHub Copilot Instructions

Follow the shared workflow, rules, and approval gates defined in `AGENTS.md` and the skills in `.agents/skills/`.
EOF
  fi
fi

if has_runtime "codex"; then
  mkdir -p "$TARGET_DIR/.codex"
fi

# 3. Upgrade-safe config/*.yaml, context/, docs/specs/, and workspace/ (for Layout A)
mkdir -p "$TARGET_DIR/config" "$TARGET_DIR/context"
for cfg_file in repos.yaml providers.yaml execution.yaml evidence.yaml; do
  if [ ! -f "$TARGET_DIR/config/$cfg_file" ]; then
    cp "$FRAMEWORK_DIR/config/$cfg_file" "$TARGET_DIR/config/$cfg_file"
  else
    echo "  Preserving existing config/$cfg_file"
  fi
done

# Stamp layout into config/repos.yaml ONLY if currently empty (`layout: ""`).
if command -v ruby >/dev/null 2>&1; then
  ruby -e '
    path, layout = ARGV
    content = File.read(path)
    if content.match?(/^layout:\s*""/)
      content.sub!(/^layout:\s*""/, "layout: \"#{layout}\"")
      File.write(path, content)
    end
  ' "$TARGET_DIR/config/repos.yaml" "$LAYOUT"
fi

if [ "$LAYOUT" = "inside" ]; then
  mkdir -p "$TARGET_DIR/workspace" "$TARGET_DIR/docs/specs"
elif [ "$LAYOUT" = "alongside" ]; then
  mkdir -p "$TARGET_DIR/docs/specs"
fi

# 4. Ignore / Exclude rules
EXCLUDE_LINES=$'context/\n.claude/worktrees/\n.claude/settings.local.json'
if [ "$LAYOUT" = "inside" ]; then
  EXCLUDE_LINES="${EXCLUDE_LINES}"$'\nworkspace/'
fi
if [ "$SAME_DIR" -eq 0 ] && [ "$EXCLUDE_MODE" = "git-exclude" ]; then
  EXCLUDE_LINES="${EXCLUDE_LINES}"$'\nAGENTS.md\nCLAUDE.md\n.agents/\n.claude/\n.github/copilot-instructions.md\n.codex/\nconfig/\n.mcp.json\n.vscode/mcp.json'
fi

case "$EXCLUDE_MODE" in
  git-exclude)
    GIT_DIR_PATH="$(git -C "$TARGET_DIR" rev-parse --git-dir 2>/dev/null || echo "")"
    if [ -n "$GIT_DIR_PATH" ]; then
      case "$GIT_DIR_PATH" in
        /*) ;;
        *) GIT_DIR_PATH="$TARGET_DIR/$GIT_DIR_PATH" ;;
      esac
      append_managed_block "$GIT_DIR_PATH/info/exclude" "$EXCLUDE_LINES"
    else
      echo "NOTE: $TARGET_DIR is not a Git repo; skipping git-exclude."
    fi
    ;;
  gitignore)
    append_managed_block "$TARGET_DIR/.gitignore" "$EXCLUDE_LINES"
    ;;
  none)
    ;;
  *)
    echo "ERROR: Invalid --exclude-mode: $EXCLUDE_MODE" >&2
    exit 2
    ;;
esac

# 5. Optional portable Git hook shims (works across Claude Code, Copilot, Codex, CLI)
if [ "$INSTALL_HOOKS" -eq 1 ]; then
  GIT_DIR_PATH="$(git -C "$TARGET_DIR" rev-parse --git-dir 2>/dev/null || echo "")"
  if [ -z "$GIT_DIR_PATH" ]; then
    echo "ERROR: --install-hooks requires $TARGET_DIR to be a Git repository." >&2
    exit 1
  fi
  case "$GIT_DIR_PATH" in
    /*) ;;
    *) GIT_DIR_PATH="$TARGET_DIR/$GIT_DIR_PATH" ;;
  esac
  mkdir -p "$GIT_DIR_PATH/hooks"
  for hook_name in pre-commit pre-push; do
    hook_dst="$GIT_DIR_PATH/hooks/$hook_name"
    if [ -f "$hook_dst" ] && [ "$FORCE" -ne 1 ] && ! grep -q "Agentic DevOps Framework hook shim" "$hook_dst"; then
      echo "NOTE: Existing $hook_dst found; skipping (pass --force to overwrite)."
      continue
    fi
    cat > "$hook_dst" <<EOF
#!/usr/bin/env bash
# Agentic DevOps Framework hook shim ($hook_name)
set -euo pipefail
export ADF_FRAMEWORK_DIR="$FRAMEWORK_DIR"
export ADF_CONTEXT_DIR="$TARGET_DIR/context"
export ADF_CONFIG_DIR="$TARGET_DIR/config"
exec bash "$FRAMEWORK_DIR/scripts/run-python.sh" "$FRAMEWORK_DIR/scripts/hooks/adf_hooks.py" $hook_name "\$@"
EOF
    chmod +x "$hook_dst"
  done
fi

echo "Install complete. Next: open your AI runtime in $TARGET_DIR and run the 'setup' skill (or run verify-setup.sh)."
