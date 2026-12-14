#!/usr/bin/env bash
# Inspects a target repository and outputs a candidate config/repos.yaml entry for user confirmation.
#
# Usage:
#   detect-repo.sh <repo-path> [--display-path <relative-or-custom-path>]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUN_PYTHON="$SCRIPT_DIR/../../../../scripts/run-python.sh"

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

if [ -f "$ABS_REPO/package.json" ]; then
  PKG_MGR="npm"
  if [ -f "$ABS_REPO/pnpm-lock.yaml" ]; then
    PKG_MGR="pnpm"
  elif [ -f "$ABS_REPO/yarn.lock" ]; then
    PKG_MGR="yarn"
  fi
  CMD_INSTALL="$PKG_MGR install"
  PARSED_CMDS="$(bash "$RUN_PYTHON" -c '
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(newline="\n")
try:
    package = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8-sig"))
    if not isinstance(package, dict) or not isinstance(package.get("scripts", {}), dict):
        raise ValueError("package.json and its scripts must be objects")
except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
    print(f"ERROR: Cannot read package.json: {exc}", file=sys.stderr)
    sys.exit(1)
scripts = package.get("scripts", {})
manager = sys.argv[2]
prefix = "npm run" if manager == "npm" else manager
print(f"{prefix} lint" if "lint" in scripts else "")
print(("npm test" if manager == "npm" else f"{manager} test") if "test" in scripts else "")
print(f"{prefix} build" if "build" in scripts else "")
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

bash "$RUN_PYTHON" -c '
import sys
import yaml

name, path, branch, template, install, lint, test, build = sys.argv[1:]
entry = {
    "name": name,
    "path": path,
    "default_branch": branch,
    "branch_pattern": "feature/{task_id}-{slug}",
    "pr_template": template,
    "commands": {"install": install, "lint": lint, "test": test, "build": build},
}
sys.stdout.write(yaml.safe_dump([entry], sort_keys=False, allow_unicode=True))
' "$REPO_NAME" "$DISPLAY_PATH" "$DEFAULT_BRANCH" "$PR_TEMPLATE" "$CMD_INSTALL" "$CMD_LINT" "$CMD_TEST" "$CMD_BUILD"
