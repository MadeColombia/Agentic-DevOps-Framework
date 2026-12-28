#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FRAMEWORK_DIR="${ADF_FRAMEWORK_DIR:-$(cd "$SCRIPT_DIR/../../../.." && pwd)}"
exec bash "$FRAMEWORK_DIR/scripts/run-python.sh" "$FRAMEWORK_DIR/scripts/gate_checks.py" evidence "$@"
