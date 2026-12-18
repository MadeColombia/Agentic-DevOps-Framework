#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_WORKSPACE="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
FRAMEWORK_DIR="$(cd -P "$SCRIPT_DIR" && cd ../../../.. && pwd -P)"
if [ ! -f "$FRAMEWORK_DIR/scripts/run-python.sh" ]; then
  RESOLVED_INPUT="$SCRIPT_DIR"
  if command -v cygpath >/dev/null 2>&1; then
    RESOLVED_INPUT="$(cygpath -w "$SCRIPT_DIR")"
  fi
  for py in "${ADF_PYTHON:-}" python3 python; do
    if [ -n "$py" ] && command -v "$py" >/dev/null 2>&1; then
      FRAMEWORK_DIR="$("$py" -c 'import sys; from pathlib import Path; print(Path(sys.argv[1]).resolve().parents[3].as_posix())' "$RESOLVED_INPUT")"
      break
    fi
  done
fi
exec bash "$FRAMEWORK_DIR/scripts/run-python.sh" "$SCRIPT_DIR/verify_setup.py" --workspace "$DEFAULT_WORKSPACE" "$@"
