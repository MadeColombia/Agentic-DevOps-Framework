#!/usr/bin/env bash
# Runs all automated framework self-tests in tests/test-*.sh.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

passed=0
failed=0

for test_file in tests/test-*.sh; do
  if [ ! -f "$test_file" ]; then
    echo "No test files found matching tests/test-*.sh"
    exit 1
  fi
  echo "=== Running $test_file ==="
  if bash "$test_file"; then
    passed=$((passed + 1))
  else
    failed=$((failed + 1))
  fi
done

echo ""
echo "Summary: ${passed} passed, ${failed} failed"
if [ "$failed" -gt 0 ]; then
  exit 1
fi
