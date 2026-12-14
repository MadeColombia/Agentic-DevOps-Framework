#!/usr/bin/env bash
# Automated tests for gate-check.sh, check-evidence.sh, portable Git hooks, and Claude PreToolUse adapter.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

GATE_CHECK="$ROOT_DIR/scripts/gate-check.sh"
CHECK_EVIDENCE="$ROOT_DIR/.agents/skills/develop-and-validate/scripts/check-evidence.sh"
CLAUDE_HOOK="$ROOT_DIR/scripts/hooks/claude-pre-tool-use.sh"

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

assert_fail() {
  local label="$1"
  shift
  if "$@" >/dev/null 2>&1; then
    echo "  FAIL (expected block/fail): $label"
    failures=$((failures + 1))
  else
    echo "  PASS (blocked as expected): $label"
  fi
}

assert_exit_code() {
  local expected="$1"
  local label="$2"
  shift 2
  local rc=0
  "$@" >/dev/null 2>&1 || rc=$?
  if [ "$rc" -eq "$expected" ]; then
    echo "  PASS (exit $rc): $label"
  else
    echo "  FAIL (expected exit $expected, got $rc): $label"
    failures=$((failures + 1))
  fi
}

echo "1. Syntax & settings JSON checks"
for script in \
  scripts/gate-check.sh \
  .agents/skills/develop-and-validate/scripts/check-evidence.sh \
  scripts/hooks/pre-commit \
  scripts/hooks/pre-push \
  scripts/hooks/claude-pre-tool-use.sh; do
  assert_pass "bash -n $script" bash -n "$script"
done

assert_pass ".claude/settings.json is valid JSON with deny/ask rules" bash "$ROOT_DIR/scripts/run-python.sh" -c '
import json
from pathlib import Path
config = json.loads(Path(".claude/settings.json").read_text(encoding="utf-8"))
permissions = config["permissions"]
assert isinstance(permissions["deny"], list) and permissions["deny"]
assert isinstance(permissions["ask"], list) and permissions["ask"]
'

CTX_DIR="$TMP_DIR/context"
TASK_DIR="$CTX_DIR/tasks/US-201"
mkdir -p "$TASK_DIR"

echo "2. Testing gate-check.sh (branch & Gate 1)"
assert_fail "branch check blocks main" bash "$GATE_CHECK" branch --branch main --config-dir "$ROOT_DIR/config"
assert_fail "branch check blocks master" bash "$GATE_CHECK" branch --branch master --config-dir "$ROOT_DIR/config"
assert_pass "branch check allows feature/US-201-demo" bash "$GATE_CHECK" branch --branch feature/US-201-demo --config-dir "$ROOT_DIR/config"

assert_fail "Gate 1 blocks missing task files" bash "$GATE_CHECK" gate1 US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

cat > "$TASK_DIR/context.md" <<'EOF'
---
task_id: "US-201"
readiness: ON_HOLD
---
# Context
EOF

cat > "$TASK_DIR/spec.md" <<'EOF'
---
task_id: "US-201"
approval_gate_1: PENDING
approved_by: ""
---
# Spec
EOF

assert_fail "Gate 1 blocks ON_HOLD context and PENDING spec" bash "$GATE_CHECK" gate1 US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

cat > "$TASK_DIR/context.md" <<'EOF'
---
task_id: "US-201"
readiness: READY
---
# Context
EOF

assert_fail "Gate 1 blocks READY context when spec is still PENDING" bash "$GATE_CHECK" gate1 US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

cat > "$TASK_DIR/spec.md" <<'EOF'
---
task_id: "US-201"
approval_gate_1: APPROVED
approved_by: ""
---
# Spec
EOF

assert_fail "Gate 1 blocks APPROVED spec when approved_by is empty" bash "$GATE_CHECK" gate1 US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

cat > "$TASK_DIR/spec.md" <<'EOF'
---
task_id: "US-201"
approval_gate_1: APPROVED
approved_by: "alice"
approved_at: "2026-12-03T09:00:00Z"
---
# Spec
EOF

assert_pass "Gate 1 passes when context is READY and spec is APPROVED by alice" bash "$GATE_CHECK" gate1 US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

echo "3. Testing check-evidence.sh & Gate 2"
cat > "$TASK_DIR/progress.md" <<'EOF'
---
task_id: "US-201"
fix_attempts: 5
user_testing_required: false
user_testing_status: NOT_REQUIRED
approval_gate_1: APPROVED
approval_gate_2: APPROVED
gate_2_approved_by: "alice"
evidence:
  tests_passed: false
  lint_passed: true
  acceptance_criteria_checked: true
---
# Progress
EOF

assert_fail "check-evidence blocks missing tests_passed (and reports retry limit)" bash "$CHECK_EVIDENCE" US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"
assert_fail "Gate 2 blocks when required evidence is incomplete even if gate2 APPROVED" bash "$GATE_CHECK" gate2 US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

cat > "$TASK_DIR/progress.md" <<'EOF'
---
task_id: "US-201"
fix_attempts: 1
user_testing_required: true
user_testing_status: PENDING
approval_gate_1: APPROVED
approval_gate_2: PENDING
gate_2_approved_by: ""
evidence:
  tests_passed: true
  lint_passed: true
  acceptance_criteria_checked: true
---
# Progress
EOF

assert_fail "check-evidence blocks when user_testing_required is true but status is PENDING" bash "$CHECK_EVIDENCE" US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

cat > "$TASK_DIR/progress.md" <<'EOF'
---
task_id: "US-201"
fix_attempts: 1
user_testing_required: true
user_testing_status: PASSED
approval_gate_1: APPROVED
approval_gate_2: PENDING
gate_2_approved_by: ""
evidence:
  tests_passed: true
  lint_passed: true
  acceptance_criteria_checked: true
---
# Progress
EOF

assert_pass "check-evidence passes when all required evidence and user testing pass" bash "$CHECK_EVIDENCE" US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"
assert_fail "Gate 2 blocks when evidence passes but approval_gate_2 is PENDING" bash "$GATE_CHECK" gate2 US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

cat > "$TASK_DIR/progress.md" <<'EOF'
---
task_id: "US-201"
fix_attempts: 1
user_testing_required: true
user_testing_status: PASSED
approval_gate_1: APPROVED
approval_gate_2: APPROVED
gate_2_approved_by: "alice"
gate_2_approved_at: "2026-12-03T09:15:00Z"
evidence:
  tests_passed: true
  lint_passed: true
  acceptance_criteria_checked: true
---
# Progress
EOF

assert_pass "Gate 2 passes when evidence is valid and approval_gate_2 is APPROVED" bash "$GATE_CHECK" gate2 US-201 --context-dir "$CTX_DIR" --config-dir "$ROOT_DIR/config"

echo "4. Testing portable Git hooks in a temporary repository"
# Generated by GitHub Copilot - Dec-14-2026
ORPHAN_REPO="$TMP_DIR/orphan-repo"
ORPHAN_HOOKS="$TMP_DIR/orphan-hooks"
mkdir -p "$ORPHAN_HOOKS"
git init -b main "$ORPHAN_REPO" >/dev/null 2>&1
cp scripts/hooks/pre-commit scripts/hooks/pre-push "$ORPHAN_HOOKS/"
for hook in pre-commit pre-push; do
  assert_fail "$hook blocks when the framework gate is missing" \
    env -u ADF_FRAMEWORK_DIR bash -c 'cd "$1" && bash "$2"' _ "$ORPHAN_REPO" "$ORPHAN_HOOKS/$hook"
done

BARE_REMOTE="$TMP_DIR/remote.git"
WORK_REPO="$TMP_DIR/work-repo"
git init --bare -b main "$BARE_REMOTE" >/dev/null 2>&1
git init -b main "$WORK_REPO" >/dev/null 2>&1
git -C "$WORK_REPO" config user.email "test@example.com"
git -C "$WORK_REPO" config user.name "Test User"
git -C "$WORK_REPO" remote add origin "$BARE_REMOTE"

echo "init" > "$WORK_REPO/README.md"
git -C "$WORK_REPO" add README.md
git -C "$WORK_REPO" commit -m "chore: init" >/dev/null 2>&1

cp "$ROOT_DIR/scripts/hooks/pre-commit" "$WORK_REPO/.git/hooks/pre-commit"
cp "$ROOT_DIR/scripts/hooks/pre-push" "$WORK_REPO/.git/hooks/pre-push"
chmod +x "$WORK_REPO/.git/hooks/pre-commit" "$WORK_REPO/.git/hooks/pre-push"

echo "direct edit" >> "$WORK_REPO/README.md"
git -C "$WORK_REPO" add README.md
assert_fail "pre-commit blocks direct commit on main" \
  env ADF_FRAMEWORK_DIR="$ROOT_DIR" ADF_CONTEXT_DIR="$CTX_DIR" ADF_CONFIG_DIR="$ROOT_DIR/config" \
  git -C "$WORK_REPO" commit -m "bad: commit on main"

git -C "$WORK_REPO" reset --hard HEAD >/dev/null 2>&1
assert_fail "pre-push blocks direct push to main" \
  env ADF_FRAMEWORK_DIR="$ROOT_DIR" ADF_CONTEXT_DIR="$CTX_DIR" ADF_CONFIG_DIR="$ROOT_DIR/config" \
  git -C "$WORK_REPO" push origin main

# Create task branch for unapproved task US-999
git -C "$WORK_REPO" checkout -b feature/US-999-unapproved >/dev/null 2>&1
echo "unapproved code" > "$WORK_REPO/app.txt"
git -C "$WORK_REPO" add app.txt
assert_fail "pre-commit blocks commit on feature/US-999-unapproved without Gate 1 approval" \
  env ADF_FRAMEWORK_DIR="$ROOT_DIR" ADF_CONTEXT_DIR="$CTX_DIR" ADF_CONFIG_DIR="$ROOT_DIR/config" \
  git -C "$WORK_REPO" commit -m "feat: unapproved"

# Switch to approved task US-201
git -C "$WORK_REPO" reset --hard HEAD >/dev/null 2>&1
git -C "$WORK_REPO" checkout -b feature/US-201-approved main >/dev/null 2>&1
echo "approved code" > "$WORK_REPO/app.txt"
git -C "$WORK_REPO" add app.txt
assert_pass "pre-commit allows commit on feature/US-201-approved after Gate 1 approval" \
  env ADF_FRAMEWORK_DIR="$ROOT_DIR" ADF_CONTEXT_DIR="$CTX_DIR" ADF_CONFIG_DIR="$ROOT_DIR/config" \
  git -C "$WORK_REPO" commit -m "feat: approved task"

assert_pass "pre-push allows push of approved feature/US-201-approved" \
  env ADF_FRAMEWORK_DIR="$ROOT_DIR" ADF_CONTEXT_DIR="$CTX_DIR" ADF_CONFIG_DIR="$ROOT_DIR/config" ADF_REQUIRE_EVIDENCE_ON_PUSH=1 \
  git -C "$WORK_REPO" push origin feature/US-201-approved

echo "5. Testing optional Claude Code PreToolUse adapter"
run_claude_hook() {
  local json="$1"
  shift
  printf '%s' "$json" | env ADF_FRAMEWORK_DIR="$ROOT_DIR" ADF_CONTEXT_DIR="$CTX_DIR" ADF_CONFIG_DIR="$ROOT_DIR/config" "$@" bash "$CLAUDE_HOOK"
}

assert_exit_code 2 "Claude hook blocks terraform apply" \
  run_claude_hook '{"tool_name":"Bash","tool_input":{"command":"terraform apply -auto-approve"}}'

assert_exit_code 2 "Claude hook blocks git push origin main" \
  run_claude_hook '{"tool_name":"Bash","tool_input":{"command":"git push origin main"}}'

assert_exit_code 2 "Claude hook blocks Edit on product file when Gate 1 is unapproved (US-999)" \
  run_claude_hook '{"tool_name":"Edit","tool_input":{"file_path":"src/index.ts"}}' ADF_TASK_ID=US-999

assert_exit_code 0 "Claude hook allows Edit on context/ files even before Gate 1 (US-999)" \
  run_claude_hook '{"tool_name":"Write","tool_input":{"file_path":"context/tasks/US-999/spec.md"}}' ADF_TASK_ID=US-999

assert_exit_code 0 "Claude hook allows Edit on product file when Gate 1 is approved (US-201)" \
  run_claude_hook '{"tool_name":"Edit","tool_input":{"file_path":"src/index.ts"}}' ADF_TASK_ID=US-201

assert_exit_code 2 "Claude hook blocks gh pr create when Gate 2 is unapproved (US-999)" \
  run_claude_hook '{"tool_name":"Bash","tool_input":{"command":"gh pr create --title test"}}' ADF_TASK_ID=US-999

assert_exit_code 0 "Claude hook allows gh pr create when Gate 2 and evidence are approved (US-201)" \
  run_claude_hook '{"tool_name":"Bash","tool_input":{"command":"gh pr create --title test"}}' ADF_TASK_ID=US-201

if [ "$failures" -gt 0 ]; then
  echo ""
  echo "FAILED with $failures failure(s)."
  exit 1
fi

echo ""
echo "ALL GATE & HOOK CHECKS PASSED."
