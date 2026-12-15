#!/usr/bin/env bash
# Automated tests for gate-check.sh, check-evidence.sh, portable Git hooks, and Claude PreToolUse adapter.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

GATE_CHECK="$ROOT_DIR/scripts/gate-check.sh"
CHECK_EVIDENCE="$ROOT_DIR/.agents/skills/develop-and-validate/scripts/check-evidence.sh"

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
  .agents/skills/develop-and-validate/scripts/check-evidence.sh; do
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

if [ "$failures" -gt 0 ]; then
  echo ""
  echo "FAILED with $failures failure(s)."
  exit 1
fi

echo ""
echo "ALL GATE & HOOK CHECKS PASSED."
