#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DEFAULT_WORKSPACE="$(cd "$SCRIPT_DIR/../../../.." && pwd)"
FRAMEWORK_DIR="$(cd -P "$SCRIPT_DIR" && cd ../../../.. && pwd -P)"
exec bash "$FRAMEWORK_DIR/scripts/run-python.sh" "$SCRIPT_DIR/verify_setup.py" --workspace "$DEFAULT_WORKSPACE" "$@"
