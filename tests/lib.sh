# Shared helpers for tests/test-*.sh. Source it; it is not a test suite itself.
# Sets ROOT_DIR (and cds into it), a self-cleaning TMP_DIR, and the assert_* helpers.

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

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
    echo "  FAIL (expected fail/block): $label"
    failures=$((failures + 1))
  else
    echo "  PASS (failed/blocked as expected): $label"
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

# finish "<SUITE NAME>": print the result and exit non-zero if any assertion failed.
finish() {
  echo ""
  if [ "$failures" -gt 0 ]; then
    echo "FAILED with $failures failure(s)."
    exit 1
  fi
  echo "ALL $1 CHECKS PASSED."
}
