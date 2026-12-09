#!/usr/bin/env bash
# Inspects a target repository and outputs a candidate config/repos.yaml entry for user confirmation.
#
# Usage:
#   detect-repo.sh <repo-path> [--display-path <relative-or-custom-path>]
set -euo pipefail

usage() {
  echo "Usage: detect-repo.sh <repo-path> [--display-path <path>]" >&2
  exit 2
}

[ $# -ge 1 ] || usage
REPO_PATH="$1"
shift
DISPLAY_PATH="$REPO_PATH"

while [ $# -gt 0 ]; do
  case "$1" in
    --display-path)
      [ $# -ge 2 ] || usage
      DISPLAY_PATH="$2"
      shift 2
      ;;
    *)
      echo "ERROR: Unknown argument: $1" >&2
      usage
      ;;
  esac
done

if [ ! -d "$REPO_PATH" ]; then
  echo "ERROR: Directory does not exist: $REPO_PATH" >&2
  exit 1
fi

ABS_REPO="$(cd "$REPO_PATH" && pwd)"
if ! git -C "$ABS_REPO" rev-parse --git-dir >/dev/null 2>&1; then
  echo "ERROR: Not a Git repository: $ABS_REPO" >&2
  exit 1
fi

REPO_NAME="$(basename "$ABS_REPO")"

# Detect default branch
DEFAULT_BRANCH="$(git -C "$ABS_REPO" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null | sed 's|^origin/||' || true)"
if [ -z "$DEFAULT_BRANCH" ]; then
  if git -C "$ABS_REPO" show-ref --verify --quiet refs/heads/main; then
    DEFAULT_BRANCH="main"
  elif git -C "$ABS_REPO" show-ref --verify --quiet refs/heads/master; then
    DEFAULT_BRANCH="master"
  else
    DEFAULT_BRANCH="$(git -C "$ABS_REPO" symbolic-ref --quiet --short HEAD 2>/dev/null || echo "main")"
  fi
fi

# Detect PR template
PR_TEMPLATE=""
for candidate in \
  .github/pull_request_template.md \
  .github/PULL_REQUEST_TEMPLATE.md \
  docs/pull_request_template.md \
  .azuredevops/pull_request_template.md \
  pull_request_template.md; do
  if [ -f "$ABS_REPO/$candidate" ]; then
    PR_TEMPLATE="$candidate"
    break
  fi
done

# Detect install/lint/test/build commands
CMD_INSTALL=""
CMD_LINT=""
CMD_TEST=""
CMD_BUILD=""

if [ -f "$ABS_REPO/package.json" ] && command -v ruby >/dev/null 2>&1; then
  PKG_MGR="npm"
  if [ -f "$ABS_REPO/pnpm-lock.yaml" ]; then
    PKG_MGR="pnpm"
  elif [ -f "$ABS_REPO/yarn.lock" ]; then
    PKG_MGR="yarn"
  fi
  CMD_INSTALL="$PKG_MGR install"
  PARSED_CMDS="$(ruby -rjson -e '
    pkg = JSON.parse(File.read(ARGV[0])) rescue {}
    scripts = pkg["scripts"].is_a?(Hash) ? pkg["scripts"] : {}
    mgr = ARGV[1]
    run_prefix = mgr == "npm" ? "npm run" : mgr
    puts scripts.key?("lint") ? "#{run_prefix} lint" : ""
    puts scripts.key?("test") ? (mgr == "npm" ? "npm test" : "#{mgr} test") : ""
    puts scripts.key?("build") ? "#{run_prefix} build" : ""
  ' "$ABS_REPO/package.json" "$PKG_MGR")"
  {
    IFS= read -r CMD_LINT || true
    IFS= read -r CMD_TEST || true
    IFS= read -r CMD_BUILD || true
  } <<< "$PARSED_CMDS"
elif [ -f "$ABS_REPO/pyproject.toml" ] || [ -f "$ABS_REPO/requirements.txt" ]; then
  CMD_TEST="pytest"
  if [ -f "$ABS_REPO/pyproject.toml" ] && grep -qi "ruff" "$ABS_REPO/pyproject.toml"; then
    CMD_LINT="ruff check ."
  fi
elif [ -f "$ABS_REPO/go.mod" ]; then
  CMD_TEST="go test ./..."
  CMD_BUILD="go build ./..."
  CMD_LINT="go vet ./..."
elif [ -f "$ABS_REPO/pom.xml" ]; then
  CMD_TEST="mvn test"
  CMD_BUILD="mvn package -DskipTests"
elif [ -f "$ABS_REPO/build.gradle" ] || [ -f "$ABS_REPO/build.gradle.kts" ]; then
  CMD_TEST="./gradlew test"
  CMD_BUILD="./gradlew build"
elif [ -f "$ABS_REPO/Makefile" ]; then
  grep -Eq '^lint:' "$ABS_REPO/Makefile" && CMD_LINT="make lint"
  grep -Eq '^test:' "$ABS_REPO/Makefile" && CMD_TEST="make test"
  grep -Eq '^build:' "$ABS_REPO/Makefile" && CMD_BUILD="make build"
fi

cat <<EOF
- name: "$REPO_NAME"
  path: "$DISPLAY_PATH"
  default_branch: "$DEFAULT_BRANCH"
  branch_pattern: "feature/{task_id}-{slug}"
  pr_template: "$PR_TEMPLATE"
  commands:
    install: "$CMD_INSTALL"
    lint: "$CMD_LINT"
    test: "$CMD_TEST"
    build: "$CMD_BUILD"
EOF
