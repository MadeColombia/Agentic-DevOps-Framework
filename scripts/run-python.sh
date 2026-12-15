#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAMEWORK_DIR="${ADF_FRAMEWORK_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"

if [ -n "${ADF_PYTHON:-}" ]; then
  PYTHON="$ADF_PYTHON"
elif [ -x "$FRAMEWORK_DIR/.adf/venv/bin/python" ]; then
  PYTHON="$FRAMEWORK_DIR/.adf/venv/bin/python"
elif [ -x "$FRAMEWORK_DIR/.adf/venv/Scripts/python.exe" ]; then
  PYTHON="$FRAMEWORK_DIR/.adf/venv/Scripts/python.exe"
else
  echo "GATE BLOCKED: framework Python environment not found; complete setup or set ADF_PYTHON." >&2
  exit 1
fi

if ! "$PYTHON" -c 'import yaml' >/dev/null 2>&1; then
  echo "GATE BLOCKED: framework Python or PyYAML is unavailable; complete setup." >&2
  exit 1
fi
exec "$PYTHON" "$@"
