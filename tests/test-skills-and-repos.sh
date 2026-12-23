#!/usr/bin/env bash
# Contract tests for all 6 skills, internal references/templates/scripts links,
# shell syntax checks across the entire repo, and orchestration/repos.sh commands.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

REPOS_SH="$ROOT_DIR/.agents/skills/orchestration/repos.sh"
RUN_PYTHON="$ROOT_DIR/scripts/run-python.sh"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

failures=0

assert_pass() {
  local label="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    echo "  PASS: $label"
  else
    echo "  FAIL (expected pass): $label"
    failures=$((failures + 1))
  fi
}

echo "1. Verifying all 6 SKILL.md files are complete (no TODO stubs) and reference real files"
bash "$RUN_PYTHON" -c '
import re
import sys
from pathlib import Path

errors = []
def check(condition, message):
    """Report one contract check and collect failures."""
    status = "PASS" if condition else "FAIL"
    print(f"  {status}: {message}")
    if not condition:
        errors.append(message)

skills = ("setup", "understand-and-plan", "develop-and-validate", "deliver", "orchestration", "dashboard")
for skill in skills:
    directory = Path(".agents") / "skills" / skill
    path = directory / "SKILL.md"
    content = path.read_text(encoding="utf-8")
    check(not re.search(r"\bTODO\b", content, re.I), f"{path} contains no TODO stubs")
    check(len(content.splitlines()) >= 25, f"{path} has full procedure ({len(content.splitlines())} lines)")
    for reference in set(re.findall(r"(?:\.agents/skills/[a-z-]+/)?(?:references|templates|scripts)/[A-Za-z0-9._/-]+", content)):
        if not reference.endswith("/"):
            check((directory / reference).exists() or Path(reference).exists(), f"{path} reference {reference} exists")
for reference in (
    ".agents/skills/setup/references/mcp-catalog.yaml",
    ".agents/skills/setup/references/layouts-and-runtimes.md",
    ".agents/skills/understand-and-plan/references/readiness-and-on-hold.md",
    ".agents/skills/understand-and-plan/references/provider-operations.md",
    ".agents/skills/understand-and-plan/references/ticket-picker-and-story-creation.md",
    ".agents/skills/deliver/references/doc-impact-checklist.md",
    ".agents/skills/deliver/references/provider-delivery.md",
    ".agents/skills/dashboard/assets/index.html",
    ".agents/skills/dashboard/assets/app.css",
    ".agents/skills/dashboard/assets/app.js",
):
    path = Path(reference)
    check(path.is_file() and bool(path.read_text(encoding="utf-8").strip()), f"{path} exists and is non-empty")
sys.exit(bool(errors))
' || failures=$((failures + 1))

echo "2. Running bash -n (and shellcheck if installed) on all framework shell scripts"
while IFS= read -r sh_file; do
  assert_pass "bash -n $sh_file" bash -n "$sh_file"
  if command -v shellcheck >/dev/null 2>&1; then
    assert_pass "shellcheck $sh_file" shellcheck -x "$sh_file"
  fi
done < <(find scripts tests .agents -type f \( -name '*.sh' -o -name 'pre-commit' -o -name 'pre-push' \) | sort)

echo "3. Testing orchestration/repos.sh (list, status, pull, sync-settings)"
WS_DIR="$TMP_DIR/workspace"
mkdir -p "$WS_DIR/config" "$WS_DIR/.claude"

REMOTE_A="$TMP_DIR/remote-a.git"
REPO_A="$TMP_DIR/repo-a"
REPO_B="$TMP_DIR/repo-b"

git init --bare -b main "$REMOTE_A" >/dev/null 2>&1
git init -b main "$REPO_A" >/dev/null 2>&1
git -C "$REPO_A" config user.email "test@example.com"
git -C "$REPO_A" config user.name "Test User"
git -C "$REPO_A" remote add origin "$REMOTE_A"
echo "v1" > "$REPO_A/file.txt"
git -C "$REPO_A" add file.txt
git -C "$REPO_A" commit -m "chore: init a" >/dev/null 2>&1
git -C "$REPO_A" push -u origin main >/dev/null 2>&1

# Push a second commit to remote-a via a temporary clone so repo-a can fast-forward pull
CLONE_A="$TMP_DIR/clone-a"
git clone "$REMOTE_A" "$CLONE_A" >/dev/null 2>&1
git -C "$CLONE_A" config user.email "test@example.com"
git -C "$CLONE_A" config user.name "Test User"
echo "v2" >> "$CLONE_A/file.txt"
git -C "$CLONE_A" add file.txt
git -C "$CLONE_A" commit -m "feat: upstream update" >/dev/null 2>&1
git -C "$CLONE_A" push origin main >/dev/null 2>&1

# Repo B is dirty on a feature branch (must be skipped safely by pull)
git init -b main "$REPO_B" >/dev/null 2>&1
git -C "$REPO_B" config user.email "test@example.com"
git -C "$REPO_B" config user.name "Test User"
echo "b1" > "$REPO_B/b.txt"
git -C "$REPO_B" add b.txt
git -C "$REPO_B" commit -m "chore: init b" >/dev/null 2>&1
git -C "$REPO_B" checkout -b feature/US-201-wip >/dev/null 2>&1
echo "dirty" >> "$REPO_B/b.txt"

cat > "$WS_DIR/config/repos.yaml" <<'EOF'
layout: "alongside"
repos:
  - name: "repo-a"
    path: "../repo-a"
    default_branch: "main"
  - name: "repo-b"
    path: "../repo-b"
    default_branch: "main"
EOF

cp "$ROOT_DIR/.claude/settings.json" "$WS_DIR/.claude/settings.json"

LIST_OUT="$(bash "$REPOS_SH" list --workspace "$WS_DIR")"
assert_pass "repos.sh list reports repo-a and repo-b as OK" \
  bash "$RUN_PYTHON" -c 'import sys; s = sys.argv[1]; assert "repo-a\t../repo-a\tmain\tOK" in s and "repo-b\t../repo-b\tmain\tOK" in s' "$LIST_OUT"

STATUS_OUT="$(bash "$REPOS_SH" status --workspace "$WS_DIR")"
assert_pass "repos.sh status reports clean repo-a and dirty feature branch on repo-b" \
  bash "$RUN_PYTHON" -c 'import sys; s = sys.argv[1]; assert "repo-a (../repo-a): branch=main clean" in s and "repo-b (../repo-b): branch=feature/US-201-wip dirty" in s' "$STATUS_OUT"

PULL_OUT="$(bash "$REPOS_SH" pull --workspace "$WS_DIR")"
assert_pass "repos.sh pull fast-forwards clean default repo-a and skips feature branch repo-b" \
  bash "$RUN_PYTHON" -c 'import sys; s = sys.argv[1]; assert "repo-a: PULLED (main)" in s and "repo-b: SKIPPED" in s' "$PULL_OUT"
assert_pass "repo-a received upstream commit v2 after pull" grep -q "^v2$" "$REPO_A/file.txt"

assert_pass "repos.sh sync-settings succeeds" bash "$REPOS_SH" sync-settings --workspace "$WS_DIR"
assert_pass "sync-settings skips .code-workspace for Claude-only workspace" test ! -f "$WS_DIR/workspace.code-workspace"
assert_pass "sync-settings updates additionalDirectories while preserving deny/ask/env" bash "$RUN_PYTHON" -c '
import json
import sys
from pathlib import Path
s = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
permissions = s["permissions"]
assert permissions["additionalDirectories"] == ["../repo-a", "../repo-b"]
assert isinstance(permissions["deny"], list) and permissions["deny"]
assert isinstance(permissions["ask"], list) and permissions["ask"]
assert s["env"]["CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD"] == "1"
' "$WS_DIR/.claude/settings.json"

mkdir -p "$WS_DIR/.github"
echo "# Copilot" > "$WS_DIR/.github/copilot-instructions.md"
assert_pass "repos.sh sync-settings generates .code-workspace when Copilot is enabled with external repos" \
  bash "$REPOS_SH" sync-settings --workspace "$WS_DIR"
assert_pass ".code-workspace includes workspace root and both external repos" bash "$RUN_PYTHON" -c '
import json
import sys
from pathlib import Path
cw = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
paths = [item["path"] for item in cw["folders"]]
assert paths == [".", "../repo-a", "../repo-b"], paths
' "$WS_DIR/workspace.code-workspace"

if [ "$failures" -gt 0 ]; then
  echo ""
  echo "FAILED with $failures failure(s)."
  exit 1
fi

echo ""
echo "ALL SKILL CONTRACT & REPOS.SH CHECKS PASSED."
