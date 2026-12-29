#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [ -n "${ADF_PYTHON:-}" ]; then
  PYTHON="$ADF_PYTHON"
elif [ -x "$ROOT_DIR/.adf/venv/bin/python" ]; then
  PYTHON="$ROOT_DIR/.adf/venv/bin/python"
elif [ -x "$ROOT_DIR/.adf/venv/Scripts/python.exe" ]; then
  PYTHON="$ROOT_DIR/.adf/venv/Scripts/python.exe"
else
  echo "ERROR: framework Python environment not found; complete setup or set ADF_PYTHON." >&2
  exit 1
fi

"$PYTHON" "$ROOT_DIR/tests/test_yaml_config.py"
"$PYTHON" "$ROOT_DIR/tests/test_gate_checks.py"
"$PYTHON" "$ROOT_DIR/tests/test_verify_setup.py"
"$PYTHON" "$ROOT_DIR/tests/test_detect_repo.py"
"$PYTHON" "$ROOT_DIR/tests/test_render_mcp_config.py"
"$PYTHON" "$ROOT_DIR/tests/test_select_folder.py"
"$PYTHON" "$ROOT_DIR/tests/test_setup_state.py"
"$PYTHON" "$ROOT_DIR/tests/test_uninstall_workspace.py"
"$PYTHON" "$ROOT_DIR/tests/test_orchestration_repos.py"
"$PYTHON" "$ROOT_DIR/tests/test_task_session.py"
"$PYTHON" "$ROOT_DIR/tests/test_render_pr_spec_comment.py"
"$PYTHON" "$ROOT_DIR/tests/test_attach_pr_visual_evidence.py"
"$PYTHON" "$ROOT_DIR/tests/test_dashboard.py"
exec "$PYTHON" "$ROOT_DIR/tests/test_provision_python.py"
