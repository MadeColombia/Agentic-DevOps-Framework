#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

for candidate in \
  "${ADF_PYTHON:-}" \
  "$ROOT_DIR/.adf/venv/bin/python" \
  "$ROOT_DIR/.adf/venv/Scripts/python.exe" \
  python3 \
  python; do
  if [ -n "$candidate" ] && { [ -x "$candidate" ] || command -v "$candidate" >/dev/null 2>&1; } &&
    "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
    "$candidate" "$ROOT_DIR/tests/test_plugin_distribution.py"
    exec "$candidate" "$ROOT_DIR/tests/test_prepare_workspace.py"
  fi
done

echo "ERROR: Python 3.9 or newer is required for plugin distribution tests." >&2
exit 1
